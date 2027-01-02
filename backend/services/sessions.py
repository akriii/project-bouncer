"""Active-session tracking with heartbeats (Step 1.8b).

Sessions used to live in a Redis ``SET`` that only shrank on a graceful
disconnect, so a crashed replica left permanent ghost shoppers in every
dashboard. They now live in a sorted set scored by last-seen timestamp, and a
reconciler drops anything older than ``ACTIVE_TTL_SECONDS``.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

logger = logging.getLogger("uvicorn.error")

ACTIVE_TTL_SECONDS = 90
RECONCILE_INTERVAL_SECONDS = 30
SESSION_TTL_SECONDS = 3600


def _now() -> float:
    return time.time()


async def heartbeat(redis_client, client_id: str, session_id: str, now: Optional[float] = None) -> None:
    """Refresh a session's liveness score."""
    from core.redis_keys import active_sessions

    try:
        await redis_client.zadd(active_sessions(client_id), {session_id: now or _now()})
    except Exception as exc:
        logger.warning("Failed to heartbeat session %s for %s: %s", session_id, client_id, exc)


async def refresh_session(
    redis_client,
    client_id: str,
    session_id: str,
    ttl: int = SESSION_TTL_SECONDS,
    now: Optional[float] = None,
) -> None:
    """Keep a live waiting-room session and its tenant hash alive."""
    from core.redis_keys import session

    await heartbeat(redis_client, client_id, session_id, now=now)
    try:
        await redis_client.expire(session(session_id), ttl)
    except Exception as exc:
        logger.warning("Failed to refresh session TTL %s for %s: %s", session_id, client_id, exc)


async def forget(redis_client, client_id: str, session_id: str) -> None:
    from core.redis_keys import active_sessions

    try:
        await redis_client.zrem(active_sessions(client_id), session_id)
    except Exception as exc:
        logger.warning("Failed to remove session %s for %s: %s", session_id, client_id, exc)


async def count_active(
    redis_client, client_id: str, ttl: int = ACTIVE_TTL_SECONDS, now: Optional[float] = None
) -> int:
    from core.redis_keys import active_sessions

    cutoff = (now or _now()) - ttl
    try:
        return int(await redis_client.zcount(active_sessions(client_id), cutoff, "+inf"))
    except Exception:
        return 0


async def reconcile_client(
    redis_client, client_id: str, ttl: int = ACTIVE_TTL_SECONDS, now: Optional[float] = None
) -> int:
    from core.redis_keys import active_sessions

    cutoff = (now or _now()) - ttl
    try:
        return int(await redis_client.zremrangebyscore(active_sessions(client_id), "-inf", cutoff))
    except Exception:
        return 0


async def reconcile_all(redis_client, client_ids: list[str], ttl: int = ACTIVE_TTL_SECONDS) -> int:
    removed = 0
    for client_id in client_ids:
        removed += await reconcile_client(redis_client, client_id, ttl=ttl)
    return removed


async def run_session_reconciler(
    redis_client,
    tenant_service,
    interval: int = RECONCILE_INTERVAL_SECONDS,
    ttl: int = ACTIVE_TTL_SECONDS,
):
    """Background task that expires sessions from crashed replicas."""
    print("🫀 ACTIVE SESSION RECONCILER STARTED", flush=True)
    while True:
        try:
            client_ids = await tenant_service.list_client_ids()
            removed = await reconcile_all(redis_client, client_ids, ttl=ttl)
            if removed:
                logger.info("Reconciler expired %s stale sessions", removed)
        except Exception as exc:
            logger.error("Session reconciler error: %s", exc)
        await asyncio.sleep(interval)
