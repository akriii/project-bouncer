"""Regression tests for handoff contracts (origins, shuffle lanes, pre-auth)."""

import json
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core import redis_keys as keys  # noqa: E402
from core.jwt_keys import decode_fast_pass  # noqa: E402
from core.origins import normalize_allowed_origins  # noqa: E402
from core.pre_auth import (  # noqa: E402
    PRE_AUTH_AUDIENCE,
    PRE_AUTH_TYPE,
    encode_pre_auth_assertion,
)
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.shuffle import execute_grand_shuffle  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from tests.conftest import make_client_token  # noqa: E402
from tests.support import FakeRedis  # noqa: E402


class TestAllowedOrigins(unittest.TestCase):
    def test_normalizes_trailing_slash_case_and_duplicates(self):
        self.assertEqual(
            normalize_allowed_origins(
                " HTTPS://Store.Example/ , https://store.example, http://localhost:3000 "
            ),
            "https://store.example, http://localhost:3000",
        )
        self.assertEqual(normalize_allowed_origins(""), "")
        self.assertEqual(normalize_allowed_origins(None), "")

    def test_rejects_paths_wildcards_credentials_and_non_http(self):
        for bad in (
            "https://github.com/akriii",
            "https://store.example/checkout",
            "https://store.example?x=1",
            "https://store.example#frag",
            "https://user:pass@store.example",
            "https://*.store.example",
            "javascript:alert(1)",
            "store.example",
        ):
            with self.assertRaises(ValueError, msg=bad):
                normalize_allowed_origins(bad)

    def test_return_url_compares_exact_origin_only(self):
        from routers.queue import is_safe_return_url

        allowed = "https://github.com"
        self.assertTrue(is_safe_return_url("https://github.com/akriii", allowed))
        self.assertTrue(is_safe_return_url("https://github.com/akriii?tab=repos", allowed))
        self.assertTrue(
            is_safe_return_url("https://github.com:443/akriii", "https://github.com")
        )
        self.assertFalse(is_safe_return_url("https://github.com.evil.test/", allowed))
        self.assertFalse(
            is_safe_return_url("https://github.com/akriii", "https://github.com/akriii")
        )

    def test_default_ports_are_normalized(self):
        self.assertEqual(normalize_allowed_origins("https://store.example:443"), "https://store.example")
        self.assertEqual(normalize_allowed_origins("http://localhost:80"), "http://localhost")
        self.assertEqual(normalize_allowed_origins("http://localhost:3000"), "http://localhost:3000")


class TestOriginConfigValidation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed(
            "org_origins",
            tiers=["tier1_queue"],
            secret_key="origins-secret",
            drop={
                "redirect_url": "https://github.com/akriii",
                "allowed_origins": "https://github.com",
            },
        )
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_origins")

    def _app(self):
        from fastapi import FastAPI
        from routers import admin, client

        app = FastAPI()
        app.include_router(admin.router)
        app.include_router(client.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service
        return app

    async def test_client_config_put_normalizes_and_rejects_path_in_origins(self):
        from fastapi.testclient import TestClient

        headers = {"Authorization": f"Bearer {make_client_token('org_origins')}"}
        client = TestClient(self._app())

        bad = client.put(
            "/client/config",
            json={"allowed_origins": "https://github.com/akriii"},
            headers=headers,
        )
        self.assertEqual(bad.status_code, 422)
        self.assertIn("origins only", bad.text)

        ok = client.put(
            "/client/config",
            json={"allowed_origins": "HTTPS://GitHub.com/, https://github.com"},
            headers=headers,
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["allowed_origins"], "https://github.com")
        self.assertEqual(ok.json()["redirect_url"], "https://github.com/akriii")

    async def test_admin_provision_rejects_origins_with_path(self):
        from fastapi.testclient import TestClient
        from tests.conftest import make_admin_token

        client = TestClient(self._app())
        response = client.post(
            "/admin/clients",
            json={
                "client_id": "org_new_origins",
                "tiers": ["tier1_queue"],
                "drop": {
                    "redirect_url": "https://github.com/akriii",
                    "allowed_origins": "https://github.com/akriii",
                },
            },
            headers={"Authorization": f"Bearer {make_admin_token()}"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("origins only", response.text)


class TestGrandShuffleLaneTransition(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.service = TenantService(self.redis, self.repo)
        self.repo.seed(
            "org_queue",
            tiers=["tier1_queue", "tier3_lottery"],
            secret_key="queue-secret",
        )
        await self.service.refresh("org_queue")

    async def test_queued_holding_pool_session_moves_to_auth_queue_lane(self):
        sid = "sess-hold"
        await self.redis.sadd(keys.lottery_pool("org_queue", "default"), sid)
        await self.redis.hset(
            keys.session(sid),
            mapping={"client_id": "org_queue", "event_id": "default", "lane": "holding_pool"},
        )

        result = await execute_grand_shuffle(
            self.redis, "org_queue", "default", tenant_service=self.service
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["users_queued"], 1)

        session = await self.redis.hgetall(keys.session(sid))
        self.assertEqual(session["lane"], "auth_queue")
        self.assertEqual(self.redis.lists[keys.queue("org_queue", "default", "auth_queue")], [sid])

        message = json.loads(self.redis.published[-1][1])
        self.assertEqual(message["type"], "event_live")
        self.assertEqual(message["lane"], "auth_queue")

    async def test_direct_release_does_not_announce_lane_transition(self):
        self.repo.seed(
            "org_direct",
            tiers=["tier3_lottery"],
            secret_key="direct-secret",
        )
        await self.service.refresh("org_direct")
        sid = "sess-direct"
        await self.redis.sadd(keys.lottery_pool("org_direct", "default"), sid)
        await self.redis.hset(
            keys.session(sid),
            mapping={"client_id": "org_direct", "event_id": "default", "lane": "holding_pool"},
        )

        result = await execute_grand_shuffle(
            self.redis, "org_direct", "default", tenant_service=self.service
        )
        self.assertEqual(result["users_released"], 1)
        session = await self.redis.hgetall(keys.session(sid))
        self.assertEqual(session["lane"], "holding_pool")

        live_messages = [
            json.loads(payload)
            for _, payload in self.redis.published
            if '"event_live"' in payload
        ]
        self.assertEqual(live_messages[0]["type"], "event_live")
        self.assertNotIn("lane", live_messages[0])


class TestClientPreAuthAssertion(unittest.IsolatedAsyncioTestCase):
    SECRET = "pre-auth-tenant-secret"

    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed("org_shop", tiers=["tier1_queue"], secret_key=self.SECRET)
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_shop")

    def _client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import shopper_auth

        app = FastAPI()
        app.include_router(shopper_auth.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service
        return TestClient(app)

    async def test_valid_client_assertion_issues_tenant_fast_pass(self):
        token = encode_pre_auth_assertion(
            self.SECRET,
            "org_shop",
            "visitor-42",
            email="visitor@example.com",
        )
        response = self._client().post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["provider"], "client_assertion")
        self.assertEqual(body["subject"], "visitor-42")
        self.assertEqual(body["email"], "visitor@example.com")

        payload = decode_fast_pass(body["access_token"], "org_shop")
        self.assertIsNotNone(payload)
        self.assertEqual(payload["sub"], "visitor-42")
        self.assertIsNone(decode_fast_pass(body["access_token"], "org_other"))

    async def test_assertion_can_name_client_when_body_omits_it(self):
        token = encode_pre_auth_assertion(self.SECRET, "org_shop", "visitor-42")
        response = self._client().post(
            "/login", headers={"Authorization": f"Bearer {token}"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["client_id"], "org_shop")

    async def test_wrong_client_expiry_audience_type_and_signature_are_rejected(self):
        client = self._client()

        wrong_client = jwt.encode(
            {
                "type": PRE_AUTH_TYPE,
                "client_id": "org_other",
                "sub": "visitor-42",
                "aud": PRE_AUTH_AUDIENCE,
                "exp": int(time.time()) + 300,
            },
            self.SECRET,
            algorithm="HS256",
        )
        res = client.post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": f"Bearer {wrong_client}"},
        )
        self.assertEqual(res.status_code, 403)

        bad_cases = [
            jwt.encode(
                {
                    "type": PRE_AUTH_TYPE,
                    "client_id": "org_shop",
                    "sub": "visitor-42",
                    "aud": PRE_AUTH_AUDIENCE,
                    "exp": int(time.time()) - 60,
                },
                self.SECRET,
                algorithm="HS256",
            ),
            jwt.encode(
                {
                    "type": PRE_AUTH_TYPE,
                    "client_id": "org_shop",
                    "sub": "visitor-42",
                    "aud": "wrong-audience",
                    "exp": int(time.time()) + 300,
                },
                self.SECRET,
                algorithm="HS256",
            ),
            jwt.encode(
                {
                    "type": "wrong_type",
                    "client_id": "org_shop",
                    "sub": "visitor-42",
                    "aud": PRE_AUTH_AUDIENCE,
                    "exp": int(time.time()) + 300,
                },
                self.SECRET,
                algorithm="HS256",
            ),
            jwt.encode(
                {
                    "type": PRE_AUTH_TYPE,
                    "client_id": "org_shop",
                    "sub": "visitor-42",
                    "aud": PRE_AUTH_AUDIENCE,
                    "exp": int(time.time()) + 300,
                },
                "wrong-secret",
                algorithm="HS256",
            ),
        ]
        for token in bad_cases:
            res = client.post(
                "/login",
                json={"client_id": "org_shop"},
                headers={"Authorization": f"Bearer {token}"},
            )
            self.assertEqual(res.status_code, 401, res.text)

    async def test_rotation_grace_accepts_previous_tenant_secret(self):
        old_secret = self.SECRET
        new_secret = "new-pre-auth-tenant-secret"
        self.repo.seed(
            "org_shop",
            tiers=["tier1_queue"],
            secret_key=new_secret,
            previous_secret_key=old_secret,
            previous_valid_until=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        await self.service.refresh("org_shop")

        token = encode_pre_auth_assertion(old_secret, "org_shop", "visitor-42")
        response = self._client().post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["provider"], "client_assertion")


if __name__ == "__main__":
    unittest.main()
