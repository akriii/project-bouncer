"""Step 1.8 regressions: shared admission rate, sessions, JWT keys, proxies."""

import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import jwt  # noqa: E402

from core import redis_keys as keys  # noqa: E402
from core.jwt_keys import (  # noqa: E402
    decode_admin_token,
    decode_client_token,
    encode_admin_token,
    encode_client_token,
)
from core.config import SECRET_KEY  # noqa: E402
from services import sessions  # noqa: E402
from services.admission import admission_params, admit_batch  # noqa: E402
from tests.support import FakeRedis  # noqa: E402


class TestAdmissionRate(unittest.IsolatedAsyncioTestCase):
    def test_rate_to_window_conversion(self):
        self.assertEqual(admission_params(5), (1_000, 5))
        self.assertEqual(admission_params(400), (1_000, 400))
        # Sub-1/sec rates use a 10s window so they remain expressible.
        self.assertEqual(admission_params(0.5), (10_000, 5))
        self.assertEqual(admission_params(0), (1_000, 0))
        self.assertEqual(admission_params("nonsense"), (1_000, 20))

    async def test_three_replicas_share_one_budget(self):
        redis = FakeRedis()
        queue_key = keys.queue("org_a", "default", "auth_queue")
        await redis.rpush(queue_key, *[f"user-{i}" for i in range(100)])

        window_key = keys.admission_window("org_a", "default", "auth_queue")
        admitted = []
        # Three replicas tick against the same window; total must stay <= rate.
        for _ in range(3):
            admitted.extend(
                await admit_batch(
                    redis,
                    window_key=window_key,
                    queue_key=queue_key,
                    process_rate=10,
                    now_ms=1_000_000,
                )
            )

        self.assertEqual(len(admitted), 10)
        self.assertEqual(len(set(admitted)), 10)
        self.assertEqual(await redis.llen(queue_key), 90)

    async def test_low_rate_admits_exact_number(self):
        redis = FakeRedis()
        queue_key = keys.queue("org_b", "default", "fast_lane")
        await redis.rpush(queue_key, *[f"user-{i}" for i in range(10)])

        admitted = await admit_batch(
            redis,
            window_key=keys.admission_window("org_b", "default", "fast_lane"),
            queue_key=queue_key,
            process_rate=5,
            now_ms=2_000_000,
        )
        self.assertEqual(len(admitted), 5)

    async def test_window_refills_after_idle(self):
        redis = FakeRedis()
        queue_key = keys.queue("org_c", "default", "auth_queue")
        await redis.rpush(queue_key, *[f"user-{i}" for i in range(10)])
        window_key = keys.admission_window("org_c", "default", "auth_queue")

        first = await admit_batch(
            redis, window_key=window_key, queue_key=queue_key, process_rate=5, now_ms=1_000
        )
        self.assertEqual(len(first), 5)
        # One millisecond later the window is still full.
        blocked = await admit_batch(
            redis, window_key=window_key, queue_key=queue_key, process_rate=5, now_ms=1_100
        )
        self.assertEqual(blocked, [])
        # A full window later it refills.
        refill = await admit_batch(
            redis, window_key=window_key, queue_key=queue_key, process_rate=5, now_ms=2_500
        )
        self.assertEqual(len(refill), 5)


class TestSessionReconciliation(unittest.IsolatedAsyncioTestCase):
    async def test_crashed_replica_ghosts_are_expired(self):
        redis = FakeRedis()
        await sessions.heartbeat(redis, "org_a", "alive", now=1_000)
        await sessions.heartbeat(redis, "org_a", "ghost", now=100)

        self.assertEqual(await sessions.count_active(redis, "org_a", ttl=10_000, now=1_005), 2)
        await sessions.reconcile_client(redis, "org_a", now=1_005)
        self.assertEqual(await sessions.count_active(redis, "org_a", ttl=10_000, now=1_005), 1)
        self.assertIn("alive", redis.zsets[keys.active_sessions("org_a")])

    async def test_graceful_disconnect_removes_session(self):
        redis = FakeRedis()
        await sessions.heartbeat(redis, "org_b", "sess-1", now=1_000)
        await sessions.forget(redis, "org_b", "sess-1")
        self.assertEqual(await sessions.count_active(redis, "org_b", now=1_000), 0)


class TestTenantJwt(unittest.IsolatedAsyncioTestCase):
    def test_global_key_cannot_forge_client_token(self):
        forged = jwt.encode(
            {
                "sub": "org_a",
                "client_id": "org_a",
                "type": "client",
                "aud": "bouncer:client",
                "iss": "bouncer",
                "ver": 1,
            },
            SECRET_KEY,
            algorithm="HS256",
        )
        with self.assertRaises(jwt.PyJWTError):
            decode_client_token(forged)

    def test_admin_and_client_tokens_are_not_interchangeable(self):
        client_token = encode_client_token("org_a", token_version=1)
        admin_token = encode_admin_token("admin")

        self.assertEqual(decode_client_token(client_token)["client_id"], "org_a")
        self.assertEqual(decode_admin_token(admin_token)["type"], "admin")

        with self.assertRaises(jwt.PyJWTError):
            decode_admin_token(client_token)
        with self.assertRaises(jwt.PyJWTError):
            decode_client_token(admin_token)

    def test_token_version_is_embedded_for_revocation(self):
        token = encode_client_token("org_a", token_version=3)
        self.assertEqual(decode_client_token(token)["ver"], 3)

    async def test_bumping_token_version_force_logs_out_one_tenant(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from repositories.memory import InMemoryTenantRepository
        from routers import admin, client
        from services.tenant_service import TenantService

        app = FastAPI()
        app.include_router(client.router)
        app.include_router(admin.router)

        redis = FakeRedis()
        repo = InMemoryTenantRepository()
        repo.seed("org_a", tiers=["tier1_queue"], secret_key="a-secret")
        service = TenantService(redis, repo)
        await service.refresh("org_a")

        app.state.redis = redis
        app.state.tenant_service = service
        tc = TestClient(app)

        login = tc.post("/client/login", json={"client_id": "org_a", "secret_key": "a-secret"})
        self.assertEqual(login.status_code, 200)
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        self.assertEqual(tc.get("/client/config", headers=headers).status_code, 200)

        revoked = tc.post(
            "/admin/clients/org_a/revoke-sessions",
            headers={"Authorization": f"Bearer {encode_admin_token('admin')}"},
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(revoked.json()["token_version"], 2)

        after = tc.get("/client/config", headers=headers)
        self.assertEqual(after.status_code, 401)
        self.assertIn("revoked", after.json()["detail"].lower())


class TestProxyTrust(unittest.TestCase):
    def test_unlisted_rfc1918_peer_cannot_spoof(self):
        from unittest.mock import MagicMock, patch
        from middleware import bot_protection

        networks = bot_protection._parse_networks("10.0.0.0/8")
        with patch.object(bot_protection, "_TRUSTED_NETWORKS", networks):
            spoofed = MagicMock()
            spoofed.client = MagicMock(host="192.168.1.50")
            spoofed.headers = {
                "x-forwarded-for": "1.2.3.4",
                "x-real-ip": "1.2.3.4",
            }
            self.assertEqual(bot_protection.resolve_client_ip(spoofed), "192.168.1.50")

    def test_listed_load_balancer_is_honoured(self):
        from unittest.mock import MagicMock, patch
        from middleware import bot_protection

        networks = bot_protection._parse_networks("10.0.0.0/8")
        with patch.object(bot_protection, "_TRUSTED_NETWORKS", networks):
            request = MagicMock()
            request.client = MagicMock(host="10.0.0.9")
            request.headers = {"x-forwarded-for": "198.51.100.7"}
            self.assertEqual(bot_protection.resolve_client_ip(request), "198.51.100.7")

    def test_render_cloudflare_client_ip_header_wins_over_edge_xff(self):
        from unittest.mock import MagicMock, patch
        from middleware import bot_protection

        networks = bot_protection._parse_networks("10.0.0.0/8")
        with patch.object(bot_protection, "_TRUSTED_NETWORKS", networks), patch.object(
            bot_protection, "PLATFORM_CLIENT_IP_HEADER", "cf-connecting-ip"
        ):
            # Render/Cloudflare: X-Forwarded-For ends with Cloudflare's edge IP;
            # CF-Connecting-IP carries the real shopper IP.
            request = MagicMock()
            request.client = MagicMock(host="10.0.0.9")
            request.headers = {
                "cf-connecting-ip": "198.51.100.7",
                "x-forwarded-for": "1.2.3.4, 104.22.17.40",
            }
            self.assertEqual(bot_protection.resolve_client_ip(request), "198.51.100.7")

            # Untrusted peers cannot use the edge header to spoof an IP.
            direct = MagicMock()
            direct.client = MagicMock(host="203.0.113.9")
            direct.headers = {"cf-connecting-ip": "198.51.100.7"}
            self.assertEqual(bot_protection.resolve_client_ip(direct), "203.0.113.9")

            # Invalid edge values fall through to the standard proxy chain.
            invalid = MagicMock()
            invalid.client = MagicMock(host="10.0.0.9")
            invalid.headers = {
                "cf-connecting-ip": "not-an-ip",
                "x-forwarded-for": "198.51.100.8",
            }
            self.assertEqual(bot_protection.resolve_client_ip(invalid), "198.51.100.8")


if __name__ == "__main__":
    unittest.main()
