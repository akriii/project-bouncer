"""Regression tests for reliability/security fixes #1–#4.

Covers session TTL refresh and fail-closed metadata, worker batch delivery,
atomic Tier 3 holding-pool join / Go-Live resume, and intent-token expiry.
"""

import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core import redis_keys as keys  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services import sessions  # noqa: E402
from services.connection_manager import ConnectionManager  # noqa: E402
from services.holding_pool import join_holding_pool  # noqa: E402
from services.shuffle import execute_grand_shuffle  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from services.tickets import (  # noqa: E402
    SessionNotFoundError,
    TicketSigningError,
    publish_entry_ticket,
)
from services.worker import _drain_lane  # noqa: E402
from tests.support import FakeRedis  # noqa: E402


class TestSessionLifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_connection_touch_refreshes_session_hash_ttl(self):
        redis = FakeRedis()
        sid = "sess-ttl"
        await redis.hset(
            keys.session(sid),
            mapping={
                "client_id": "org_ttl",
                "event_id": "default",
                "lane": "holding_pool",
            },
        )
        await redis.expire(keys.session(sid), 10)

        manager = ConnectionManager()
        manager.set_redis(redis)
        manager.active_connections[sid] = {
            "ws": object(),
            "lane": "holding_pool",
            "client_id": "org_ttl",
            "event_id": "default",
        }

        await manager.touch(sid)

        self.assertEqual(redis.expirations[keys.session(sid)], sessions.SESSION_TTL_SECONDS)
        self.assertIn(sid, redis.zsets[keys.active_sessions("org_ttl")])

    async def test_publish_entry_ticket_rejects_missing_session_and_missing_tenant(self):
        redis = FakeRedis()

        with self.assertRaises(SessionNotFoundError):
            await publish_entry_ticket(redis, "missing-session")

        await redis.hset(keys.session("no-tenant"), mapping={"lane": "auth_queue"})
        with self.assertRaises(SessionNotFoundError):
            await publish_entry_ticket(redis, "no-tenant")

        self.assertNotIn(keys.ticket("missing-session"), redis.kv)
        self.assertNotIn(keys.ticket("no-tenant"), redis.kv)
        self.assertEqual(redis.published, [])

    async def test_websocket_rejects_session_without_client_id(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import waiting_room
        from services.connection_manager import manager

        redis = FakeRedis()
        await redis.hset(
            keys.session("sess-no-tenant"),
            mapping={"lane": "holding_pool"},
        )

        app = FastAPI()
        app.include_router(waiting_room.router)
        previous_redis = manager.redis
        manager.set_redis(redis)
        try:
            client = TestClient(app)
            rejected = False
            try:
                with client.websocket_connect(
                    "/ws/waiting-room/holding_pool/sess-no-tenant"
                ) as ws:
                    ws.receive_json()
            except Exception:
                rejected = True
            self.assertTrue(rejected)
        finally:
            manager.set_redis(previous_redis)


class TestWorkerBatchSafety(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed("org_worker", tiers=["tier1_queue"], secret_key="worker-secret")
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_worker")
        self.queue_key = keys.queue("org_worker", "default", "auth_queue")
        self.window_key = keys.admission_window("org_worker", "default", "auth_queue")

    async def _add_session(self, session_id: str):
        await self.redis.hset(
            keys.session(session_id),
            mapping={
                "client_id": "org_worker",
                "event_id": "default",
                "lane": "auth_queue",
                "return_to": "http://localhost:8001/checkout",
            },
        )

    async def test_signing_failure_requeues_failed_and_remaining_in_order(self):
        for sid in ("u1", "u2", "u3"):
            await self._add_session(sid)
        await self.redis.rpush(self.queue_key, "u1", "u2", "u3")

        calls = []

        async def fake_publish(redis_client, session_id, tenant_service=None):
            calls.append(session_id)
            if session_id == "u2":
                raise TicketSigningError("tenant secret missing")
            return "ticket"

        with patch("services.worker.publish_entry_ticket", side_effect=fake_publish):
            delivered = await _drain_lane(
                self.redis, self.service, "org_worker", "default", "auth_queue", 10
            )

        self.assertEqual(delivered, 1)
        self.assertEqual(calls, ["u1", "u2"])
        self.assertEqual(self.redis.lists[self.queue_key], ["u2", "u3"])
        # Only the delivered shopper may occupy the admission window.
        self.assertEqual(set(self.redis.zsets[self.window_key]), {"u1"})
        self.assertEqual(
            self.redis.kv[keys.metric("org_worker", "default", "admitted_users")],
            "1",
        )
        progress = json.loads(self.redis.published[-1][1])
        self.assertEqual(progress["type"], "queue_progress")
        self.assertEqual(progress["cleared_count"], 1)

    async def test_expired_session_is_skipped_without_blocking_batch(self):
        await self._add_session("u1")
        # u2 has no session hash (expired/vanished).
        await self._add_session("u3")
        await self.redis.rpush(self.queue_key, "u1", "u2", "u3")

        delivered = await _drain_lane(
            self.redis, self.service, "org_worker", "default", "auth_queue", 10
        )

        self.assertEqual(delivered, 2)
        self.assertEqual(self.redis.lists.get(self.queue_key, []), [])
        self.assertEqual(set(self.redis.zsets[self.window_key]), {"u1", "u3"})
        self.assertIn(keys.ticket("u1"), self.redis.kv)
        self.assertNotIn(keys.ticket("u2"), self.redis.kv)
        self.assertIn(keys.ticket("u3"), self.redis.kv)
        self.assertEqual(
            self.redis.kv[keys.metric("org_worker", "default", "admitted_users")],
            "2",
        )

    async def test_unexpected_failure_requeues_all_remaining_and_releases_window(self):
        for sid in ("u1", "u2"):
            await self._add_session(sid)
        await self.redis.rpush(self.queue_key, "u1", "u2")

        async def boom(redis_client, session_id, tenant_service=None):
            raise RuntimeError("redis hiccup")

        with patch("services.worker.publish_entry_ticket", side_effect=boom):
            delivered = await _drain_lane(
                self.redis, self.service, "org_worker", "default", "auth_queue", 10
            )

        self.assertEqual(delivered, 0)
        self.assertEqual(self.redis.lists[self.queue_key], ["u1", "u2"])
        self.assertEqual(self.redis.zsets.get(self.window_key, {}), {})
        self.assertNotIn(
            keys.metric("org_worker", "default", "admitted_users"),
            self.redis.kv,
        )


class TestHoldingPoolAndShuffle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed(
            "org_hold",
            tiers=["tier1_queue", "tier3_lottery"],
            secret_key="hold-secret",
        )
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_hold")

    async def _add_pool_member(self, client_id, event_id, sid, *, with_session=True):
        await self.redis.sadd(keys.lottery_pool(client_id, event_id), sid)
        if with_session:
            await self.redis.hset(
                keys.session(sid),
                mapping={
                    "client_id": client_id,
                    "event_id": event_id,
                    "lane": "holding_pool",
                    "return_to": "http://localhost:8001/checkout",
                },
            )

    async def test_atomic_join_sets_pool_session_and_ttl(self):
        held = await join_holding_pool(
            self.redis,
            client_id="org_hold",
            event_id="default",
            session_id="sid-join",
            fields={
                "client_id": "org_hold",
                "event_id": "default",
                "lane": "holding_pool",
            },
            ttl=3600,
        )
        self.assertTrue(held)
        self.assertIn("sid-join", self.redis.sets[keys.lottery_pool("org_hold", "default")])
        session = self.redis.hashes[keys.session("sid-join")]
        self.assertEqual(session["client_id"], "org_hold")
        self.assertEqual(session["event_id"], "default")
        self.assertEqual(session["lane"], "holding_pool")
        self.assertEqual(self.redis.expirations[keys.session("sid-join")], 3600)

    async def test_join_after_go_live_does_not_enter_holding_pool(self):
        await self.redis.set(keys.event_active("org_hold", "default"), "true", ex=3600)

        held = await join_holding_pool(
            self.redis,
            client_id="org_hold",
            event_id="default",
            session_id="sid-late",
            fields={"client_id": "org_hold", "event_id": "default", "lane": "holding_pool"},
            ttl=3600,
        )

        self.assertFalse(held)
        self.assertNotIn(
            "sid-late",
            self.redis.sets.get(keys.lottery_pool("org_hold", "default"), set()),
        )
        self.assertNotIn(keys.session("sid-late"), self.redis.hashes)

    async def test_shuffle_skips_expired_member_without_resurrecting_session(self):
        await self._add_pool_member("org_hold", "default", "live")
        await self._add_pool_member("org_hold", "default", "stale", with_session=False)

        result = await execute_grand_shuffle(
            self.redis, "org_hold", "default", tenant_service=self.service
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["users_shuffled"], 1)
        self.assertEqual(result["users_queued"], 1)
        self.assertEqual(
            self.redis.lists[keys.queue("org_hold", "default", "auth_queue")],
            ["live"],
        )
        self.assertEqual(
            self.redis.sets.get(keys.lottery_pool("org_hold", "default"), set()),
            set(),
        )
        self.assertNotIn(keys.session("stale"), self.redis.hashes)
        session = self.redis.hashes[keys.session("live")]
        self.assertEqual(session["lane"], "auth_queue")
        self.assertEqual(session["client_id"], "org_hold")
        self.assertEqual(
            self.redis.expirations[keys.session("live")],
            sessions.SESSION_TTL_SECONDS,
        )
        live_messages = [
            json.loads(payload)
            for _, payload in self.redis.published
            if '"event_live"' in payload
        ]
        self.assertEqual(live_messages[-1]["lane"], "auth_queue")

    async def test_second_go_live_reports_already_live_and_does_not_duplicate(self):
        await self._add_pool_member("org_hold", "default", "only")

        first = await execute_grand_shuffle(
            self.redis, "org_hold", "default", tenant_service=self.service
        )
        second = await execute_grand_shuffle(
            self.redis, "org_hold", "default", tenant_service=self.service
        )

        self.assertEqual(first["status"], "success")
        self.assertEqual(second["status"], "already_live")
        queue_key = keys.queue("org_hold", "default", "auth_queue")
        self.assertEqual(self.redis.lists[queue_key], ["only"])

    async def test_manual_retry_resumes_partially_drained_live_pool(self):
        await self.redis.set(keys.event_active("org_hold", "default"), "true", ex=3600)
        await self._add_pool_member("org_hold", "default", "pending")

        result = await execute_grand_shuffle(
            self.redis, "org_hold", "default", tenant_service=self.service
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["users_queued"], 1)
        self.assertIn("resumed", result["message"].lower())
        self.assertEqual(
            self.redis.lists[keys.queue("org_hold", "default", "auth_queue")],
            ["pending"],
        )
        self.assertEqual(
            self.redis.sets.get(keys.lottery_pool("org_hold", "default"), set()),
            set(),
        )

    async def test_direct_release_failure_keeps_member_for_retry(self):
        self.repo.seed("org_direct", tiers=["tier3_lottery"], secret_key="direct-secret")
        await self.service.refresh("org_direct")
        await self._add_pool_member("org_direct", "default", "direct-sid")
        pool_key = keys.lottery_pool("org_direct", "default")

        with patch(
            "services.shuffle.publish_entry_ticket",
            side_effect=TicketSigningError("temporary signing failure"),
        ):
            failed = await execute_grand_shuffle(
                self.redis, "org_direct", "default", tenant_service=self.service
            )

        self.assertEqual(failed["users_released"], 0)
        self.assertEqual(self.redis.sets[pool_key], {"direct-sid"})

        retried = await execute_grand_shuffle(
            self.redis, "org_direct", "default", tenant_service=self.service
        )
        self.assertEqual(retried["status"], "success")
        self.assertEqual(retried["users_released"], 1)
        self.assertEqual(self.redis.sets.get(pool_key, set()), set())
        self.assertIn(keys.ticket("direct-sid"), self.redis.kv)


class TestIntentTokenExpiry(unittest.IsolatedAsyncioTestCase):
    SECRET = "intent-secret"

    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed("org_intent", tiers=["tier3_lottery"], secret_key=self.SECRET)
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_intent")

        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers import queue

        app = FastAPI()
        app.include_router(queue.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service
        self.client = TestClient(app)

    def _token(self, jti, *, exp=None, include_exp=True):
        payload = {
            "type": "pre_cart_intent",
            "client_id": "org_intent",
            "event_id": "default",
            "jti": jti,
        }
        if include_exp:
            payload["exp"] = exp if exp is not None else int(time.time()) + 300
        return jwt.encode(payload, self.SECRET, algorithm="HS256")

    def _join(self, token):
        return self.client.post(
            "/join",
            json={
                "client_id": "org_intent",
                "return_to": "http://localhost:8001/checkout",
            },
            headers={"X-Intent-Token": token},
        )

    async def test_token_without_exp_is_rejected_and_nonce_not_consumed(self):
        token = self._token("no-exp", include_exp=False)

        response = self._join(token)

        self.assertEqual(response.status_code, 401)
        self.assertIn("exp", response.json()["detail"].lower())
        self.assertNotIn(keys.intent_jti("no-exp"), self.redis.kv)

    async def test_expired_token_is_rejected(self):
        token = self._token("expired", exp=int(time.time()) - 10)

        response = self._join(token)

        self.assertEqual(response.status_code, 401)
        self.assertIn("expired", response.json()["detail"].lower())

    async def test_token_lifetime_longer_than_max_is_rejected(self):
        token = self._token("too-long", exp=int(time.time()) + 901)

        response = self._join(token)

        self.assertEqual(response.status_code, 401)
        self.assertIn("maximum", response.json()["detail"].lower())
        self.assertNotIn(keys.intent_jti("too-long"), self.redis.kv)

    async def test_valid_token_nonce_ttl_matches_token_expiry(self):
        exp = int(time.time()) + 300
        token = self._token("short-lived", exp=exp)

        response = self._join(token)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["lane"], "holding_pool")
        session_id = response.json()["session_id"]
        self.assertIn(session_id, self.redis.sets[keys.lottery_pool("org_intent", "default")])
        session = self.redis.hashes[keys.session(session_id)]
        self.assertEqual(session["client_id"], "org_intent")
        self.assertEqual(session["lane"], "holding_pool")

        ttl = self.redis.expirations[keys.intent_jti("short-lived")]
        self.assertGreater(ttl, 250)
        self.assertLessEqual(ttl, 300)

        replay = self._join(token)
        self.assertEqual(replay.status_code, 403)
        self.assertIn("already been used", replay.json()["detail"].lower())


if __name__ == "__main__":
    unittest.main()
