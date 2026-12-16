"""Async SQLAlchemy engine/session lifecycle.

The engine is created during application startup (never at import time) so the
test suite does not need a database. Background workers and routers share the
same ``async_sessionmaker``.

Pooling (Step 1.9)
------------------
Supabase offers two connection modes:

  * **Session pooler** (port ``5432``) -- one backend per client. Safe with
    prepared statements; use a small SQLAlchemy pool per replica.
  * **Transaction pooler** (port ``6543``) -- multiplexes transactions across
    backends, so prepared statements cannot be reused. Connecting through it
    with a client-side pool wastes pooler capacity and can hand a connection to
    a different backend mid-session, so we switch to ``NullPool`` and disable
    asyncpg's statement cache.

Budget: ``replicas x (DB_POOL_SIZE + DB_MAX_OVERFLOW)`` must stay below the
pooler's client limit.
"""

from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.config import (
    DB_CONNECT_TIMEOUT,
    DB_FORCE_NULL_POOL,
    DB_MAX_OVERFLOW,
    DB_POOL_RECYCLE,
    DB_POOL_SIZE,
    DB_POOL_TIMEOUT,
)
from core.utils import normalize_database_url

logger = logging.getLogger("uvicorn.error")

_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None


def is_transaction_pooler(database_url: str) -> bool:
    """Detect a pgbouncer/Supabase transaction-mode pooler URL."""
    lowered = (database_url or "").lower()
    if "pgbouncer=true" in lowered or "pool_mode=transaction" in lowered:
        return True
    # Supabase's transaction pooler listens on 6543; session pooler on 5432.
    return ":6543" in lowered


def pool_config(database_url: str) -> dict:
    """Return engine kwargs for this URL. Exposed for diagnostics/tests."""
    connect_args: dict = {"timeout": DB_CONNECT_TIMEOUT}
    transaction_pooler = is_transaction_pooler(database_url)
    use_null_pool = DB_FORCE_NULL_POOL or transaction_pooler

    if transaction_pooler:
        # pgbouncer cannot keep prepared statements across backends.
        connect_args["statement_cache_size"] = 0

    kwargs: dict = {"connect_args": connect_args}
    if use_null_pool:
        kwargs["poolclass"] = NullPool
    else:
        kwargs.update(
            pool_pre_ping=True,
            pool_size=DB_POOL_SIZE,
            max_overflow=DB_MAX_OVERFLOW,
            pool_timeout=DB_POOL_TIMEOUT,
            pool_recycle=DB_POOL_RECYCLE,
        )

    return {
        "transaction_pooler": transaction_pooler,
        "null_pool": use_null_pool,
        "engine_kwargs": kwargs,
    }


def init_engine(database_url: str) -> AsyncEngine:
    """Create the process-wide engine. Idempotent for repeated startup calls."""
    global _engine, _session_factory

    if _engine is not None:
        return _engine

    database_url = normalize_database_url(database_url)
    config = pool_config(database_url)
    if config["transaction_pooler"]:
        logger.info(
            "Connecting through a transaction pooler: NullPool + statement cache disabled"
        )

    _engine = create_async_engine(database_url, **config["engine_kwargs"])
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
