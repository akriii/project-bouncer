"""Regression tests for Render-safe startup (bind first, connect dependencies later)."""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from tests.support import FakeRedis  # noqa: E402


class _HangingRedis(FakeRedis):
    async def ping(self):
        await asyncio.sleep(3600)

    async def aclose(self):
        return None


class TestStartupBinding(unittest.IsolatedAsyncioTestCase):
    def test_describe_target_strips_credentials(self):
        import main

        self.assertEqual(
            main._describe_target("redis://:super-secret@redis.internal:6380/0", 6379),
            "redis.internal:6380",
        )
        self.assertEqual(
            main._describe_target(
                "postgresql+asyncpg://postgres.ref:pw@aws-0-region.pooler.supabase.com:5432/postgres",
                5432,
            ),
            "aws-0-region.pooler.supabase.com:5432",
        )
        self.assertEqual(main._describe_target("not a url", 6379), "configured")

    def test_lifespan_yields_while_dependency_is_unreachable(self):
        """Lifespan must return immediately so uvicorn binds before Redis answers."""
        import main
        from fastapi.testclient import TestClient

        with patch.object(main, "DATABASE_URL", ""), patch.object(
            main, "REDIS_URL", "redis://unreachable.invalid:6379/0"
        ), patch.object(main.aioredis, "from_url", return_value=_HangingRedis()), patch.dict(
            os.environ, {"BOUNCER_DEMO_MODE": "true"}
        ):
            with TestClient(main.app) as client:
                response = client.get("/health")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["status"], "starting")
                self.assertFalse(main.app.state.startup_complete)


if __name__ == "__main__":
    unittest.main()
