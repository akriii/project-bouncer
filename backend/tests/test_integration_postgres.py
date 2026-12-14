"""Opt-in integration tests against a real Postgres database.

Run with::

    DATABASE_URL_TEST=postgresql+asyncpg://bouncer:bouncer@localhost:5432/bouncer_test \
        python -m unittest tests.test_integration_postgres -v

The suite creates and drops the registry tables, so use a dedicated database.
"""

import os
import sys
import unittest
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from db.models import Base  # noqa: E402
from repositories.base import TenantExistsError  # noqa: E402
from repositories.postgres import PostgresTenantRepository  # noqa: E402

TEST_DATABASE_URL = os.environ.get("DATABASE_URL_TEST", "").strip()


@unittest.skipUnless(TEST_DATABASE_URL, "set DATABASE_URL_TEST to run Postgres integration tests")
class TestPostgresTenantRepository(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(TEST_DATABASE_URL, pool_pre_ping=True)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)
        self.repo = PostgresTenantRepository(self.session_factory)

    async def asyncTearDown(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
        await self.engine.dispose()

    async def test_full_client_lifecycle(self):
        created = await self.repo.create_client(
            client_id="org_pg",
            name="Postgres Tenant",
            tiers=["tier1_queue", "tier3_lottery"],
            secret_key="postgres-secret-value",
            drop={
                "redirect_url": "https://pg.example/checkout",
                "allowed_origins": "https://pg.example",
                "start_time": None,
                "auto_start": True,
                "process_rate": 33.5,
                "pre_auth_window_hours": 72,
            },
        )
        self.assertEqual(created["tiers"], ["tier1_queue", "tier3_lottery"])
        self.assertTrue(created["has_secret"])
        self.assertNotIn("secret_key", created)

        cfg = await self.repo.get_config("org_pg")
        self.assertEqual(cfg["tier1_queue"], "true")
        self.assertEqual(cfg["process_rate"], "33.5")
        self.assertEqual(cfg["secret_key"], "postgres-secret-value")

        with self.assertRaises(TenantExistsError):
            await self.repo.create_client(
                client_id="org_pg",
                name="dup",
                tiers=["tier1_queue"],
                secret_key="x" * 24,
                drop={},
            )

        await self.repo.set_tiers("org_pg", ["tier2_waf"])
        cfg = await self.repo.get_config("org_pg")
        self.assertEqual(cfg["tier1_queue"], "false")
        self.assertEqual(cfg["tier2_waf"], "true")

        await self.repo.update_drop("org_pg", {"process_rate": 5.0, "auto_start": False})
        cfg = await self.repo.get_config("org_pg")
        self.assertEqual(cfg["process_rate"], "5.0")
        self.assertEqual(cfg["auto_start"], "false")

        rotated = await self.repo.rotate_secret("org_pg", "rotated-secret-value")
        self.assertTrue(rotated["rotated_at"])
        self.assertTrue(rotated["previous_valid_until"])
        cfg = await self.repo.get_config("org_pg")
        self.assertEqual(cfg["secret_key"], "rotated-secret-value")
        self.assertEqual(cfg["previous_secret_key"], "postgres-secret-value")

        await self.repo.update_profile("org_pg", status="suspended")
        self.assertEqual(await self.repo.list_active_client_ids(), [])

        audit_before = await self.repo.list_audit("org_pg")
        await self.repo.record_audit(
            actor_type="admin",
            actor_id="tester",
            action="client.created",
            client_id="org_pg",
            details={"note": "integration"},
            ip="127.0.0.1",
        )
        audit_after = await self.repo.list_audit("org_pg")
        self.assertEqual(len(audit_after), len(audit_before) + 1)
        self.assertEqual(audit_after[0]["action"], "client.created")


if __name__ == "__main__":
    unittest.main()
