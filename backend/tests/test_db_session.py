"""Step 1.9 regressions: database pool selection."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from sqlalchemy.pool import NullPool  # noqa: E402

from core.utils import normalize_database_url  # noqa: E402
from db import session  # noqa: E402
from db.session import is_transaction_pooler, pool_config  # noqa: E402


class TestDatabaseUrlNormalization(unittest.TestCase):
    def test_supabase_plain_url_gets_asyncpg_driver(self):
        self.assertEqual(
            normalize_database_url("postgresql://u:p@host:5432/postgres?ssl=require"),
            "postgresql+asyncpg://u:p@host:5432/postgres?ssl=require",
        )
        self.assertEqual(
            normalize_database_url("postgres://u:p@host:5432/postgres"),
            "postgresql+asyncpg://u:p@host:5432/postgres",
        )

    def test_already_normalized_and_blank_values(self):
        url = "postgresql+asyncpg://u:p@host:5432/postgres"
        self.assertEqual(normalize_database_url(url), url)
        self.assertEqual(normalize_database_url(""), "")
        self.assertEqual(normalize_database_url(None), "")


class TestPoolConfig(unittest.TestCase):
    def test_transaction_pooler_is_detected(self):
        self.assertTrue(
            is_transaction_pooler(
                "postgresql+asyncpg://u:p@aws-0-eu.pooler.supabase.com:6543/postgres?ssl=require"
            )
        )
        self.assertTrue(
            is_transaction_pooler("postgresql+asyncpg://u:p@db:6432/postgres?pgbouncer=true")
        )
        self.assertFalse(
            is_transaction_pooler(
                "postgresql+asyncpg://u:p@aws-0-eu.pooler.supabase.com:5432/postgres?ssl=require"
            )
        )

    def test_transaction_pooler_disables_statements_and_pooling(self):
        config = pool_config(
            "postgresql+asyncpg://u:p@aws-0-eu.pooler.supabase.com:6543/postgres?ssl=require"
        )
        self.assertTrue(config["transaction_pooler"])
        self.assertTrue(config["null_pool"])
        self.assertIs(config["engine_kwargs"]["poolclass"], NullPool)
        self.assertEqual(config["engine_kwargs"]["connect_args"]["statement_cache_size"], 0)

    def test_session_mode_keeps_a_sized_pool(self):
        config = pool_config(
            "postgresql+asyncpg://u:p@aws-0-eu.pooler.supabase.com:5432/postgres?ssl=require"
        )
        self.assertFalse(config["transaction_pooler"])
        kwargs = config["engine_kwargs"]
        self.assertNotIn("poolclass", kwargs)
        self.assertEqual(kwargs["pool_size"], session.DB_POOL_SIZE)
        self.assertEqual(kwargs["max_overflow"], session.DB_MAX_OVERFLOW)
        self.assertTrue(kwargs["pool_pre_ping"])

    def test_null_pool_can_be_forced(self):
        with patch.object(session, "DB_FORCE_NULL_POOL", True):
            config = pool_config("postgresql+asyncpg://u:p@localhost:5432/postgres")
        self.assertTrue(config["null_pool"])
        self.assertIs(config["engine_kwargs"]["poolclass"], NullPool)


class TestEngineCreation(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await session.dispose()

    async def asyncTearDown(self):
        await session.dispose()

    async def test_pooler_engine_uses_null_pool(self):
        engine = session.init_engine(
            "postgresql+asyncpg://u:p@aws-0-eu.pooler.supabase.com:6543/postgres?ssl=require"
        )
        self.assertIsInstance(engine.pool, NullPool)

    async def test_session_engine_uses_queue_pool(self):
        engine = session.init_engine(
            "postgresql+asyncpg://u:p@db.internal:5432/postgres?ssl=require"
        )
        self.assertEqual(engine.pool.size(), session.DB_POOL_SIZE)


if __name__ == "__main__":
    unittest.main()
