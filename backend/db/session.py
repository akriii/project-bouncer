"""Async SQLAlchemy engine/session lifecycle.

The engine is created during application startup (never at import time) so the
test suite does not need a database. Background workers and routers share the
same ``async_sessionmaker``.
"""

from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

logger = logging.getLogger("uvicorn.error")

_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def init_engine(database_url: str) -> AsyncEngine:
    """Create the process-wide engine. Idempotent for repeated startup calls."""
    global _engine, _session_factory

    if _engine is not None:
        return _engine

    connect_args = {}
    # Supabase's transaction-mode pooler (pgbouncer) cannot reuse prepared
    # statements across backends; disable asyncpg's statement cache there.
    if "pooler.supabase.com" in database_url:
        connect_args["statement_cache_size"] = 0

    _engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args=connect_args,
    )
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        raise RuntimeError("Database engine has not been initialised")
    return _session_factory


async def ping() -> None:
    engine = _engine
    if engine is None:
        raise RuntimeError("Database engine has not been initialised")
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def dispose() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
