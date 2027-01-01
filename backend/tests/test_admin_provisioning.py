import sys
import time
import unittest
from pathlib import Path

import jwt

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core.config import SECRET_KEY  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from tests.conftest import make_admin_token, make_client_token  # noqa: E402
from tests.support import FakeRedis  # noqa: E402


class TestAdminProvisioning(unittest.IsolatedAsyncioTestCase):
    def _build_app(self, repo=None):
        from fastapi import FastAPI
        from routers import admin, client, queue

        app = FastAPI()
        app.include_router(admin.router)
        app.include_router(client.router)
        app.include_router(queue.router)

        redis = FakeRedis()
        repo = repo or InMemoryTenantRepository()
        app.state.redis = redis
        app.state.tenant_service = TenantService(redis, repo)
        return app, redis, repo

    def _admin_headers(self):
        return {"Authorization": f"Bearer {make_admin_token()}"}

    def _client_headers(self, client_id):
        return {"Authorization": f"Bearer {make_client_token(client_id)}"}

    async def test_create_client_provisions_tiers_drop_and_credentials(self):
        from fastapi.testclient import TestClient

        app, _, repo = self._build_app()
        tc = TestClient(app)

        response = tc.post(
            "/admin/clients",
            json={
                "client_id": "org_flash_tix",
                "name": "Flash Tix",
                "tiers": ["tier1_queue", "tier2_waf", "tier3_lottery"],
                "drop": {
                    "redirect_url": "https://flash.example/checkout",
                    "allowed_origins": "https://flash.example",
                    "auto_start": True,
                    "process_rate": 50,
                },
            },
            headers=self._admin_headers(),
        )
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        secret = body["secret_key"]
        self.assertTrue(secret)
        self.assertEqual(body["tiers"], ["tier1_queue", "tier2_waf", "tier3_lottery"])

        # The secret is never returned by detail/list endpoints.
        detail = tc.get("/admin/clients/org_flash_tix", headers=self._admin_headers())
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("secret_key", detail.json())
        self.assertEqual(detail.json()["key_prefix"], secret[:8])

        listing = tc.get("/admin/clients", headers=self._admin_headers())
        self.assertEqual(listing.json()["clients"][0]["client_id"], "org_flash_tix")

        # The client dashboard can reveal its own secret for SDK snippets.
        own = tc.get("/client/credentials", headers=self._client_headers("org_flash_tix"))
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own.json()["secret_key"], secret)

        # Login works with the current secret only.
        ok = tc.post("/client/login", json={"client_id": "org_flash_tix", "secret_key": secret})
        self.assertEqual(ok.status_code, 200)
        bad = tc.post("/client/login", json={"client_id": "org_flash_tix", "secret_key": "wrong-secret"})
        self.assertEqual(bad.status_code, 401)

        # The client dashboard config exposes the display name.
        own_cfg = tc.get("/client/config", headers=self._client_headers("org_flash_tix"))
        self.assertEqual(own_cfg.status_code, 200)
        self.assertEqual(own_cfg.json()["name"], "Flash Tix")

        audit = await repo.list_audit("org_flash_tix")
        self.assertEqual(audit[0]["action"], "client.created")

    async def test_create_client_validation_and_conflicts(self):
        from fastapi.testclient import TestClient

        app, _, _ = self._build_app()
        tc = TestClient(app)
        headers = self._admin_headers()

        self.assertEqual(
            tc.post("/admin/clients", json={"client_id": "bad id!"}, headers=headers).status_code,
            422,
        )
        self.assertEqual(
            tc.post(
                "/admin/clients",
                json={"client_id": "org_valid", "tiers": ["tier9_unknown"]},
                headers=headers,
            ).status_code,
            422,
        )

        payload = {"client_id": "org_valid", "tiers": ["tier1_queue"]}
        self.assertEqual(tc.post("/admin/clients", json=payload, headers=headers).status_code, 201)
        self.assertEqual(tc.post("/admin/clients", json=payload, headers=headers).status_code, 409)

    async def test_suspend_blocks_login_join_and_dashboard(self):
        from fastapi.testclient import TestClient

        app, redis, repo = self._build_app()
        tc = TestClient(app)
        headers = self._admin_headers()

        created = tc.post(
            "/admin/clients",
            json={"client_id": "org_suspend", "tiers": ["tier1_queue"]},
            headers=headers,
        )
        secret = created.json()["secret_key"]

        paused = tc.patch(
            "/admin/clients/org_suspend", json={"status": "suspended"}, headers=headers
        )
        self.assertEqual(paused.status_code, 200, paused.text)
        self.assertEqual(paused.json()["status"], "suspended")
        self.assertNotIn("org_suspend", await redis.smembers("registered_clients"))

        login = tc.post(
            "/client/login", json={"client_id": "org_suspend", "secret_key": secret}
        )
        self.assertEqual(login.status_code, 403)

        join = tc.post("/join", json={"client_id": "org_suspend"})
        self.assertEqual(join.status_code, 403)

        dashboard = tc.get("/client/config", headers=self._client_headers("org_suspend"))
        self.assertEqual(dashboard.status_code, 403)

        resumed = tc.patch(
            "/admin/clients/org_suspend", json={"status": "active"}, headers=headers
        )
        self.assertEqual(resumed.status_code, 200)
        self.assertIn("org_suspend", await redis.smembers("registered_clients"))

        actions = [row["action"] for row in await repo.list_audit("org_suspend")]
        self.assertIn("client.suspended", actions)
        self.assertIn("client.activated", actions)

    async def test_rotation_grace_accepts_previous_intent_secret(self):
        from fastapi.testclient import TestClient

        app, _, _ = self._build_app()
        tc = TestClient(app)
        headers = self._admin_headers()

        created = tc.post(
            "/admin/clients",
            json={"client_id": "org_rotate", "tiers": ["tier3_lottery"]},
            headers=headers,
        )
        old_secret = created.json()["secret_key"]

        rotated = tc.post("/admin/clients/org_rotate/rotate-secret", headers=headers)
        self.assertEqual(rotated.status_code, 200, rotated.text)
        new_secret = rotated.json()["secret_key"]
        self.assertNotEqual(new_secret, old_secret)

        self.assertEqual(
            tc.post("/client/login", json={"client_id": "org_rotate", "secret_key": old_secret}).status_code,
            401,
        )
        self.assertEqual(
            tc.post("/client/login", json={"client_id": "org_rotate", "secret_key": new_secret}).status_code,
            200,
        )

        intent = jwt.encode(
            {
                "type": "pre_cart_intent",
                "client_id": "org_rotate",
                "event_id": "default",
                "jti": "grace-nonce",
                "exp": int(time.time()) + 300,
            },
            old_secret,
            algorithm="HS256",
        )
        join = tc.post(
            "/join",
            json={"client_id": "org_rotate", "return_to": "http://localhost:8001/checkout"},
            headers={"X-Intent-Token": intent},
        )
        self.assertEqual(join.status_code, 200, join.text)
        self.assertEqual(join.json()["access"], "holding_pool")

    async def test_tier_replacement_and_audit_endpoint(self):
        from fastapi.testclient import TestClient

        app, _, _ = self._build_app()
        tc = TestClient(app)
        headers = self._admin_headers()

        tc.post(
            "/admin/clients",
            json={"client_id": "org_tiers", "tiers": ["tier1_queue"]},
            headers=headers,
        )

        updated = tc.put(
            "/admin/clients/org_tiers/tiers",
            json={"tiers": ["tier2_waf", "tier3_lottery"]},
            headers=headers,
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["tiers"], ["tier2_waf", "tier3_lottery"])

        invalid = tc.put(
            "/admin/clients/org_tiers/tiers",
            json={"tiers": ["tier9_unknown"]},
            headers=headers,
        )
        self.assertEqual(invalid.status_code, 422)

        audit = tc.get("/admin/clients/org_tiers/audit", headers=headers)
        self.assertEqual(audit.status_code, 200)
        actions = [row["action"] for row in audit.json()["audit"]]
        self.assertIn("client.tiers_changed", actions)

    async def test_admin_endpoints_require_admin_token(self):
        from fastapi.testclient import TestClient

        app, _, _ = self._build_app()
        tc = TestClient(app)
        self.assertIn(tc.get("/admin/clients").status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()
