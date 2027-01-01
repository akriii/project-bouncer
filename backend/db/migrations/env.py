"""Alembic environment (async engine, DATABASE_URL aware)."""

from __future__ import annotations

import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import DATABASE_URL  # noqa: E402  (loads .env and normalizes driver)
from db.migration_retry import run_with_retry  # noqa: E402
from db.models import Base  # noqa: E402
from db.session import pool_config  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

database_url = DATABASE_URL
if database_url:
    config.set_main_option("sqlalchemy.url", database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def _migrate_once() -> None:
    # Reuse the app's connection settings. The important one is
    # `statement_cache_size=0` when DATABASE_URL points at a transaction pooler
    # (:6543): without it, asyncpg re-uses a prepared statement that the pooler
    # hands to a different backend and the migration dies mid-way. Migrations
    # always use NullPool because they run once, as a short-lived process.
    connect_args = pool_config(database_url).get("engine_kwargs", {}).get("connect_args", {})
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


async def run_async_migrations() -> None:
    await run_with_retry(_migrate_once)


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
