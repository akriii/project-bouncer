import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core.client_config import tenant_secret_candidates  # noqa: E402
from repositories.base import TenantExistsError  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.tenant_service import TenantService, ensure_demo_client  # noqa: E402
from tests.support import CountingMemoryRepository, FakeRedis  # noqa: E402


class TestTenantService(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.service = TenantService(self.redis, self.repo)

    async def _create(self, client_id="org_demo", **kwargs):
        return await self.service.create_client(
            client_id=client_id,
            name=kwargs.get("name", "Demo Tenant"),
            tiers=kwargs.get("tiers", ["tier1_queue"]),
            secret_key=kwargs.get("secret_key"),
            drop=kwargs.get("drop", {}),
        )

    async def test_create_writes_cache_projection_and_audit(self):
        detail = await self._create(
            drop={"redirect_url": "https://shop.example/checkout", "process_rate": 42},
        )

        self.assertTrue(detail["secret_key"])
        self.assertEqual(detail["tiers"], ["tier1_queue"])
        self.assertTrue(detail["has_secret"])

        cfg = await self.service.get_config("org_demo")
        self.assertEqual(cfg["tier1_queue"], "true")
        self.assertEqual(cfg["tier2_waf"], "false")
        self.assertEqual(cfg["redirect_url"], "https://shop.example/checkout")
        self.assertEqual(cfg["process_rate"], "42.0")
        self.assertEqual(cfg["secret_key"], detail["secret_key"])
        self.assertEqual(cfg["status"], "active")
        self.assertIn("cached_at", cfg)

        self.assertEqual(await self.redis.smembers("registered_clients"), {"org_demo"})

        audit = await self.repo.list_audit("org_demo")
        self.assertEqual(audit[0]["action"], "client.created")
        self.assertNotIn("secret", str(audit[0]["details"]).lower())

    async def test_cache_hit_skips_the_repository(self):
        repo = CountingMemoryRepository(InMemoryTenantRepository())
        repo.inner.seed(
            "org_cached",
            tiers=["tier1_queue"],
            secret_key="cached-secret-123456",
            drop={"redirect_url": "https://cached.example"},
        )
        service = TenantService(self.redis, repo)

        first = await service.get_config("org_cached")
        self.assertEqual(first["redirect_url"], "https://cached.example")
        self.assertEqual(repo.config_reads, 1)

        for _ in range(3):
            await service.get_config("org_cached")
        self.assertEqual(repo.config_reads, 1)

    async def test_unknown_client_is_negative_cached(self):
        repo = CountingMemoryRepository(InMemoryTenantRepository())
        service = TenantService(self.redis, repo)

        self.assertIsNone(await service.get_config("ghost_client"))
        self.assertIsNone(await service.get_config("ghost_client"))
        self.assertEqual(repo.config_reads, 1)
        self.assertEqual(self.redis.kv.get("config:missing:ghost_client"), "1")

    async def test_suspension_removes_active_client_and_updates_cache(self):
        await self._create()
        self.assertEqual(await self.service.sync_active_clients(), {"org_demo"})

        await self.service.update_profile("org_demo", status="suspended")

        cfg = await self.service.get_config("org_demo")
        self.assertEqual(cfg["status"], "suspended")
        self.assertEqual(await self.redis.smembers("registered_clients"), set())
        self.assertEqual(await self.service.sync_active_clients(), set())

        await self.service.update_profile("org_demo", status="active")
        self.assertEqual(await self.redis.smembers("registered_clients"), {"org_demo"})

    async def test_rotation_keeps_previous_secret_for_grace_period(self):
        detail = await self._create(secret_key="old-secret-value-123456")
        old_secret = detail["secret_key"]

        rotated = await self.service.rotate_secret("org_demo")
        new_secret = rotated["secret_key"]
        self.assertNotEqual(new_secret, old_secret)
        self.assertEqual(rotated["key_prefix"], new_secret[:8])

        cfg = await self.service.get_config("org_demo")
        self.assertEqual(cfg["secret_key"], new_secret)
        self.assertEqual(cfg["previous_secret_key"], old_secret)
        self.assertTrue(cfg["previous_secret_valid_until"])
        self.assertEqual(
            tenant_secret_candidates(cfg, "org_demo"),
            [new_secret, old_secret],
        )

        # Force the grace window closed: only the current secret remains valid.
        self.repo._clients["org_demo"]["previous_valid_until"] = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
        )
        await self.service.refresh("org_demo")
        cfg = await self.service.get_config("org_demo")
        self.assertEqual(tenant_secret_candidates(cfg, "org_demo"), [new_secret])

    async def test_drop_updates_are_validated_and_written_through(self):
        await self._create()

        detail = await self.service.update_drop(
            "org_demo",
            {
                "redirect_url": "https://new.example/checkout",
                "auto_start": True,
                "process_rate": 12.5,
                "pre_auth_window_hours": 96,
                "start_time": "2027-01-01T10:00:00Z",
            },
        )
        self.assertEqual(detail["redirect_url"], "https://new.example/checkout")
        self.assertIn("2027-01-01", detail["start_time"])

        cfg = await self.service.get_config("org_demo")
        self.assertEqual(cfg["auto_start"], "true")
        self.assertEqual(cfg["process_rate"], "12.5")
        self.assertEqual(cfg["pre_auth_window_hours"], "96")

        with self.assertRaises(ValueError):
            await self.service.update_drop("org_demo", {"process_rate": 0})
        with self.assertRaises(ValueError):
            await self.service.update_drop("org_demo", {"redirect_url": "javascript:alert(1)"})
        with self.assertRaises(ValueError):
            await self.service.update_drop("org_demo", {"start_time": "not-a-time"})
        with self.assertRaises(ValueError):
            await self.service.update_drop("org_demo", {"pre_auth_window_hours": 121})

    async def test_unknown_tiers_and_duplicate_clients_are_rejected(self):
        with self.assertRaises(ValueError):
            await self.service.create_client(client_id="org_bad", tiers=["tier9_unknown"])

        await self._create()
        with self.assertRaises(TenantExistsError):
            await self._create()

    async def test_demo_client_is_seeded_once(self):
        await ensure_demo_client(self.service)
        await ensure_demo_client(self.service)

        cfg = await self.service.get_config("default_client")
        self.assertEqual(cfg["tier1_queue"], "true")
        self.assertEqual(cfg["secret_key"], "")  # keeps the demo global fallback
        self.assertEqual(await self.service.list_client_ids(), ["default_client"])
        self.assertEqual(await self.redis.smembers("registered_clients"), {"default_client"})


if __name__ == "__main__":
    unittest.main()
