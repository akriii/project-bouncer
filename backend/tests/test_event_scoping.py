"""Step 1.7 regressions: tenant-scoped event namespacing."""

import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import jwt  # noqa: E402

from core import redis_keys as keys  # noqa: E402
from core.drops import select_active_drop  # noqa: E402
from core.events import resolve_event_id  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.shuffle import execute_grand_shuffle  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from tests.support import FakeRedis  # noqa: E402


class TestKeyGrammar(unittest.TestCase):
    def test_event_keys_are_client_scoped(self):
        self.assertEqual(
            keys.lottery_pool("org_a", "black_friday"),
            "lottery_pool:org_a:black_friday",
        )
        self.assertEqual(
            keys.queue("org_a", "black_friday", "auth_queue"),
            "queue:org_a:black_friday:auth_queue",
        )
        self.assertEqual(
            keys.event_active("org_a", "black_friday"),
            "event_active:org_a:black_friday",
        )
        # Two tenants with the same event label can never share a key.
        self.assertNotEqual(
            keys.lottery_pool("org_a", "black_friday"),
            keys.lottery_pool("org_b", "black_friday"),
        )

    def test_colon_injection_is_rejected(self):
        for bad in ("org:a", "org a", "", "org*", "a" * 65):
            with self.assertRaises(ValueError):
                keys.queue(bad, "default", "auth_queue")
        with self.assertRaises(ValueError):
            keys.lottery_pool("org_a", "drop:1")


class TestEventResolution(unittest.TestCase):
    def test_active_drop_selection_order(self):
        now = datetime.now(timezone.utc)
        drops = [
            {"event_id": "old", "start_time": now - timedelta(days=10)},
            {"event_id": "running", "start_time": now - timedelta(hours=1)},
            {"event_id": "next", "start_time": now + timedelta(hours=2)},
        ]
        self.assertEqual(select_active_drop(drops)["event_id"], "running")

        upcoming_only = [
            {"event_id": "later", "start_time": now + timedelta(days=3)},
            {"event_id": "sooner", "start_time": now + timedelta(hours=1)},
        ]
        self.assertEqual(select_active_drop(upcoming_only)["event_id"], "sooner")

    def test_foreign_event_is_rejected(self):
        config = {"event_ids": "drop_a,drop_b", "event_id": "drop_a"}
        self.assertEqual(resolve_event_id(config, "drop_b"), "drop_b")
        with self.assertRaises(ValueError):
            resolve_event_id(config, "someone_elses_drop")

    def test_legacy_projection_accepts_requested_event(self):
        # Config hashes that predate the registry cannot validate events.
        self.assertEqual(resolve_event_id({}, "drop_123"), "drop_123")
        self.assertEqual(resolve_event_id({}), "default")


class TestCrossTenantShuffle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.service = TenantService(self.redis, self.repo)

        self.repo.seed(
            "org_a",
            tiers=["tier3_lottery"],
            secret_key="a-secret",
            drop={"event_id": "black_friday"},
        )
        self.repo.seed(
            "org_b",
            tiers=["tier3_lottery"],
            secret_key="b-secret",
            drop={"event_id": "black_friday"},
        )
        await self.service.refresh("org_a")
        await self.service.refresh("org_b")

    async def test_same_event_label_on_two_tenants_stays_disjoint(self):
        await self.redis.sadd(keys.lottery_pool("org_a", "black_friday"), "sess-a")
        await self.redis.sadd(keys.lottery_pool("org_b", "black_friday"), "sess-b")
        await self.redis.hset(
            keys.session("sess-a"), mapping={"client_id": "org_a", "event_id": "black_friday"}
        )
        await self.redis.hset(
            keys.session("sess-b"), mapping={"client_id": "org_b", "event_id": "black_friday"}
        )

        result = await execute_grand_shuffle(
            self.redis, "org_a", "black_friday", tenant_service=self.service
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["users_shuffled"], 1)

        # Tenant A's click drained only A's pool.
        self.assertEqual(
            await self.redis.smembers(keys.lottery_pool("org_a", "black_friday")), set()
        )
        self.assertEqual(
            await self.redis.smembers(keys.lottery_pool("org_b", "black_friday")),
            {"sess-b"},
        )

        # Tenant B's shoppers were not admitted by A's Go-Live.
        self.assertEqual(await self.redis.get(keys.metric("org_a", "black_friday", "admitted_users")), "1")
        self.assertIsNone(await self.redis.get(keys.metric("org_b", "black_friday", "admitted_users")))

    async def test_event_live_flag_expires(self):
        await execute_grand_shuffle(
            self.redis, "org_a", "black_friday", tenant_service=self.service
        )
        active_key = keys.event_active("org_a", "black_friday")
        self.assertEqual(await self.redis.get(active_key), "true")
        self.assertEqual(self.redis.expirations[active_key], 24 * 3600)

    async def test_second_event_cannot_go_live_while_one_is_live(self):
        self.repo.add_drop("org_a", "summer_sale")
        await self.service.refresh("org_a")

        await self.redis.set(keys.event_active("org_a", "black_friday"), "true")
        result = await execute_grand_shuffle(
            self.redis, "org_a", "summer_sale", tenant_service=self.service
        )
        self.assertEqual(result["status"], "already_live")
        self.assertEqual(result["event_id"], "black_friday")


class TestJoinEventScoping(unittest.IsolatedAsyncioTestCase):
    def _app(self, config):
        from fastapi import FastAPI
        from routers import queue

        app = FastAPI()
        app.include_router(queue.router)
        mock_redis = AsyncMock()

        async def hgetall(key):
            if str(key).startswith("config:"):
                return config
            return {}

        mock_redis.hgetall = AsyncMock(side_effect=hgetall)
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.set = AsyncMock(return_value=True)
        mock_redis.eval = AsyncMock(return_value=1)
        mock_redis.sadd = AsyncMock()
        mock_redis.hset = AsyncMock()
        mock_redis.expire = AsyncMock()
        app.state.redis = mock_redis
        return app

    async def test_foreign_intent_event_is_rejected(self):
        from fastapi.testclient import TestClient

        config = {
            "tier3_lottery": "true",
            "secret_key": "tenant-secret",
            "event_ids": "drop_a",
            "event_id": "drop_a",
        }
        app = self._app(config)
        client = TestClient(app)

        token = jwt.encode(
            {
                "type": "pre_cart_intent",
                "client_id": "org_t",
                "event_id": "drop_b",
                "jti": "foreign-1",
                "exp": int(time.time()) + 300,
            },
            "tenant-secret",
            algorithm="HS256",
        )
        res = client.post(
            "/join",
            json={"client_id": "org_t", "return_to": "http://localhost:8001/checkout"},
            headers={"X-Intent-Token": token},
        )
        self.assertEqual(res.status_code, 403)
        app.state.redis.sadd.assert_not_awaited()

    async def test_own_event_enters_event_scoped_pool(self):
        from fastapi.testclient import TestClient

        config = {
            "tier3_lottery": "true",
            "secret_key": "tenant-secret",
            "event_ids": "drop_a,drop_b",
            "event_id": "drop_a",
        }
        app = self._app(config)
        client = TestClient(app)

        token = jwt.encode(
            {
                "type": "pre_cart_intent",
                "client_id": "org_t",
                "event_id": "drop_b",
                "jti": "own-1",
                "exp": int(time.time()) + 300,
            },
            "tenant-secret",
            algorithm="HS256",
        )
        res = client.post(
            "/join",
            json={"client_id": "org_t", "return_to": "http://localhost:8001/checkout"},
            headers={"X-Intent-Token": token},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["event_id"], "drop_b")
        app.state.redis.eval.assert_awaited()
        eval_args = app.state.redis.eval.await_args.args
        self.assertEqual(eval_args[3], "lottery_pool:org_t:drop_b")
        self.assertEqual(eval_args[5], res.json()["session_id"])


if __name__ == "__main__":
    unittest.main()
