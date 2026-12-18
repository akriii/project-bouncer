"""Step 1.9 regressions: health, metrics, request ids, ticket redemption."""

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import jwt  # noqa: E402

from core import redis_keys as keys  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services import heartbeat  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from services.tickets import (  # noqa: E402
    TicketRedemptionError,
    publish_entry_ticket,
    redeem_entry_ticket,
)
from tests.support import FakeRedis  # noqa: E402


class TestHealth(unittest.IsolatedAsyncioTestCase):
    def _app(self, redis):
        from fastapi import FastAPI
        from routers import ops

        app = FastAPI()
        app.include_router(ops.router)
        app.state.redis = redis
        return app

    async def test_health_reports_latency_and_live_workers(self):
        from fastapi.testclient import TestClient
        from routers import ops

        redis = FakeRedis()
        await heartbeat.beat(redis, "replica-a", now=time.time())

        with patch.object(ops, "DATABASE_URL", ""):
            response = TestClient(self._app(redis)).get("/health")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["checks"]["redis"]["status"], "up")
        self.assertGreaterEqual(body["checks"]["redis"]["latency_ms"], 0)
        self.assertEqual(body["checks"]["database"]["status"], "not_configured")
        self.assertEqual(body["checks"]["worker"]["active_replicas"], 1)
        self.assertIn("version", body)

    async def test_health_is_degraded_without_a_dispatcher(self):
        from fastapi.testclient import TestClient
        from routers import ops

        with patch.object(ops, "DATABASE_URL", ""):
            response = TestClient(self._app(FakeRedis())).get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "degraded")
        self.assertEqual(response.json()["checks"]["worker"]["status"], "degraded")

    async def test_health_returns_503_when_redis_is_down(self):
        from fastapi.testclient import TestClient
        from routers import ops

        class BrokenRedis(FakeRedis):
            async def ping(self):
                raise ConnectionError("redis down")

        with patch.object(ops, "DATABASE_URL", ""):
            response = TestClient(self._app(BrokenRedis())).get("/health")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["status"], "unhealthy")
        self.assertEqual(response.json()["checks"]["redis"]["status"], "down")

    async def test_health_reports_starting_until_dependencies_ready(self):
        from fastapi.testclient import TestClient
        from routers import ops

        class StartingBrokenRedis(FakeRedis):
            async def ping(self):
                raise AssertionError("health must not block on Redis while starting")

        app = self._app(StartingBrokenRedis())
        app.state.startup_complete = False

        with patch.object(ops, "DATABASE_URL", ""):
            response = TestClient(app).get("/health")

        self.assertEqual(response.status_code, 503)
        body = response.json()
        self.assertEqual(body["status"], "starting")
        self.assertEqual(body["checks"]["startup"]["status"], "pending")


class TestMetricsEndpoint(unittest.IsolatedAsyncioTestCase):
    def _client(self, redis=None):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import ops

        app = FastAPI()
        app.include_router(ops.router)
        app.state.redis = redis or FakeRedis()
        return TestClient(app)

    async def test_metrics_render_prometheus_text(self):
        response = self._client().get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("bouncer_up 1", response.text)
        self.assertIn("bouncer_build_info", response.text)

    async def test_metrics_token_is_enforced_when_configured(self):
        from routers import ops

        with patch.object(ops, "METRICS_TOKEN", "scrape-secret"):
            anonymous = self._client().get("/metrics")
            self.assertEqual(anonymous.status_code, 401)

            authorized = self._client().get(
                "/metrics", headers={"Authorization": "Bearer scrape-secret"}
            )
            self.assertEqual(authorized.status_code, 200)


class TestRequestContext(unittest.IsolatedAsyncioTestCase):
    def _client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from middleware.observability import RequestContextMiddleware

        app = FastAPI()

        @app.get("/ping")
        async def ping():
            return {"ok": True}

        app.add_middleware(RequestContextMiddleware)
        return TestClient(app)

    async def test_inbound_request_id_is_preserved(self):
        response = self._client().get("/ping", headers={"X-Request-ID": "support.ticket-42"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-request-id"], "support.ticket-42")

    async def test_invalid_request_id_is_replaced(self):
        response = self._client().get("/ping", headers={"X-Request-ID": "not a valid id"})
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.headers["x-request-id"], "not a valid id")
        self.assertEqual(len(response.headers["x-request-id"]), 32)

    async def test_request_id_is_generated_when_absent(self):
        response = self._client().get("/ping")
        self.assertEqual(len(response.headers["x-request-id"]), 32)


class TestTicketRedemption(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed("org_t", tiers=["tier1_queue"], secret_key="tenant-secret")
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_t")

    async def _issue(self, session_id="sess-1", user_id="user-1"):
        await self.redis.hset(
            keys.session(session_id),
            mapping={
                "client_id": "org_t",
                "event_id": "default",
                "lane": "auth_queue",
                "user_id": user_id,
            },
        )
        return await publish_entry_ticket(self.redis, session_id, self.service)

    async def test_ticket_is_single_use(self):
        ticket = await self._issue()
        payload = await redeem_entry_ticket(self.redis, ticket, self.service)
        self.assertEqual(payload["client_id"], "org_t")
        self.assertEqual(payload["user_id"], "user-1")
        self.assertIn("jti", payload)

        with self.assertRaises(TicketRedemptionError) as ctx:
            await redeem_entry_ticket(self.redis, ticket, self.service)
        self.assertEqual(ctx.exception.status_code, 409)

    async def test_legacy_ticket_without_jti_uses_session_nonce(self):
        now = int(time.time())
        legacy = jwt.encode(
            {
                "session_id": "legacy-session",
                "client_id": "org_t",
                "type": "entry_ticket",
                "exp": now + 300,
            },
            "tenant-secret",
            algorithm="HS256",
        )
        await redeem_entry_ticket(self.redis, legacy, self.service)
        with self.assertRaises(TicketRedemptionError):
            await redeem_entry_ticket(self.redis, legacy, self.service)

    async def test_forged_ticket_is_rejected(self):
        now = int(time.time())
        forged = jwt.encode(
            {
                "session_id": "sess-x",
                "client_id": "org_t",
                "type": "entry_ticket",
                "jti": "forged",
                "exp": now + 300,
            },
            "wrong-secret",
            algorithm="HS256",
        )
        with self.assertRaises(TicketRedemptionError) as ctx:
            await redeem_entry_ticket(self.redis, forged, self.service)
        self.assertEqual(ctx.exception.status_code, 403)

    async def test_redeem_endpoint_returns_409_on_replay(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import ops

        ticket = await self._issue()

        app = FastAPI()
        app.include_router(ops.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service
        client = TestClient(app)

        first = client.post("/tickets/redeem", json={"ticket": ticket})
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json()["valid"])

        replay = client.post("/tickets/redeem", json={"ticket": ticket})
        self.assertEqual(replay.status_code, 409)

    async def test_redeem_endpoint_accepts_bearer_header(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import ops

        ticket = await self._issue()
        app = FastAPI()
        app.include_router(ops.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service

        response = TestClient(app).post(
            "/tickets/redeem", headers={"Authorization": f"Bearer {ticket}"}
        )
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
