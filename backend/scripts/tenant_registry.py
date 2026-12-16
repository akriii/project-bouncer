"""Tenant registry CLI.

Usage (from ``backend/``):

    python scripts/tenant_registry.py migrate
    python scripts/tenant_registry.py seed-from-redis
    python scripts/tenant_registry.py rebuild-cache
    python scripts/tenant_registry.py create-client --client-id org_demo --tiers tier1_queue
    python scripts/tenant_registry.py list
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import redis.asyncio as aioredis  # noqa: E402

from core.config import DATABASE_URL, REDIS_URL  # noqa: E402
from core.redis_utils import decode_hash  # noqa: E402
from core.tiers import resolve_tiers  # noqa: E402
from core.time_utils import to_utc_datetime  # noqa: E402
from core.utils import parse_bool, parse_float, parse_int  # noqa: E402
from db.session import dispose as dispose_database, init_engine, session_factory  # noqa: E402
from repositories.postgres import PostgresTenantRepository  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402


def _require_database() -> None:
    if not DATABASE_URL:
        raise SystemExit("DATABASE_URL is not set; refusing to touch the durable registry")


def migrate() -> None:
    _require_database()
    from alembic import command
    from alembic.config import Config

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "db" / "migrations"))
    command.upgrade(config, "head")
    print("Database migrated to head.")


def _drop_from_config(cfg: dict) -> dict:
    start_time = cfg.get("start_time") or None
    return {
        "event_id": (cfg.get("event_id") or "default").strip() or "default",
        "redirect_url": cfg.get("redirect_url", "") or "",
        "allowed_origins": cfg.get("allowed_origins", "") or "",
        "start_time": to_utc_datetime(start_time) if start_time else None,
        "auto_start": parse_bool(cfg.get("auto_start"), default=False),
        "process_rate": parse_float(cfg.get("process_rate"), 20.0),
        "pre_auth_window_hours": parse_int(cfg.get("pre_auth_window_hours"), 48),
    }


async def seed_from_redis() -> None:
    _require_database()
    init_engine(DATABASE_URL)
    repository = PostgresTenantRepository(session_factory())
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)

    try:
        raw_ids = await redis_client.smembers("registered_clients")
        client_ids = set(raw_ids)
        async for key in redis_client.scan_iter("config:*"):
            client_ids.add(str(key).split("config:", 1)[1])

        created = 0
        skipped = 0
        for client_id in sorted(client_ids):
            cfg = decode_hash(await redis_client.hgetall(f"config:{client_id}"))
            if not cfg:
                continue

            if await repository.get_detail(client_id) is not None:
                skipped += 1
                continue

            secret = cfg.get("secret_key") or None
            await repository.create_client(
                client_id=client_id,
                name=cfg.get("name", ""),
                tiers=resolve_tiers(client_id, cfg),
                secret_key=secret,
                drop=_drop_from_config(cfg),
            )
            await repository.record_audit(
                actor_type="system",
                actor_id="seed-from-redis",
                action="client.seeded",
                client_id=client_id,
                details={"source": "redis"},
            )
            created += 1

        print(f"Seed complete: {created} created, {skipped} already present.")
    finally:
        await redis_client.aclose()
        await dispose_database()


async def rebuild_cache() -> None:
    _require_database()
    init_engine(DATABASE_URL)
    repository = PostgresTenantRepository(session_factory())
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)

    try:
        deleted = 0
        async for key in redis_client.scan_iter("config:*"):
            await redis_client.delete(key)
            deleted += 1
        await redis_client.delete("registered_clients")

        service = TenantService(redis_client, repository)
        for client_id in await repository.list_client_ids():
            await service.refresh(client_id)
        active = await service.sync_active_clients()

        print(f"Cache rebuilt: {deleted} keys cleared, {len(active)} active clients.")
    finally:
        await redis_client.aclose()
        await dispose_database()


async def create_client(args: argparse.Namespace) -> None:
    _require_database()
    init_engine(DATABASE_URL)
    repository = PostgresTenantRepository(session_factory())
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)

    try:
        service = TenantService(redis_client, repository)
        tiers = [tier.strip() for tier in (args.tiers or "").split(",") if tier.strip()]
        drop = {}
        if args.redirect_url:
            drop["redirect_url"] = args.redirect_url
        if args.start_time:
            drop["start_time"] = args.start_time
        if args.process_rate is not None:
            drop["process_rate"] = args.process_rate
        if args.auto_start:
            drop["auto_start"] = True

        detail = await service.create_client(
            client_id=args.client_id,
            name=args.name or "",
            tiers=tiers,
            secret_key=args.secret,
            drop=drop,
            actor_type="system",
            actor_id="cli",
        )
        print("Client created. Store this secret now; it is only printed once:")
        print(f"  client_id : {detail['client_id']}")
        print(f"  secret_key: {detail['secret_key']}")
    finally:
        await redis_client.aclose()
        await dispose_database()


async def list_clients() -> None:
    _require_database()
    init_engine(DATABASE_URL)
    repository = PostgresTenantRepository(session_factory())
    try:
        for client_id in await repository.list_client_ids():
            detail = await repository.get_detail(client_id)
            print(
                f"{detail['client_id']:<32} {detail['status']:<10} "
                f"tiers={','.join(detail['tiers']) or '-':<40} "
                f"redirect={detail.get('redirect_url') or '-'}"
            )
    finally:
        await dispose_database()


def main() -> None:
    parser = argparse.ArgumentParser(description="Project Bouncer tenant registry tools")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("migrate", help="apply Alembic migrations")
    subparsers.add_parser("seed-from-redis", help="copy legacy Redis tenants into Postgres")
    subparsers.add_parser("rebuild-cache", help="rebuild config:* and registered_clients from Postgres")
    subparsers.add_parser("list", help="list provisioned clients")

    create = subparsers.add_parser("create-client", help="provision a client")
    create.add_argument("--client-id", required=True)
    create.add_argument("--name", default="")
    create.add_argument("--tiers", default="tier1_queue", help="comma-separated tier flags")
    create.add_argument("--secret")
    create.add_argument("--redirect-url")
    create.add_argument("--start-time")
    create.add_argument("--process-rate", type=float)
    create.add_argument("--auto-start", action="store_true")

    args = parser.parse_args()

    if args.command == "migrate":
        migrate()
    elif args.command == "seed-from-redis":
        asyncio.run(seed_from_redis())
    elif args.command == "rebuild-cache":
        asyncio.run(rebuild_cache())
    elif args.command == "create-client":
        asyncio.run(create_client(args))
    elif args.command == "list":
        asyncio.run(list_clients())


if __name__ == "__main__":
    main()
