"""Dispatcher liveness heartbeat (Step 1.9).

``/health`` can report HTTP and Redis as healthy while the queue dispatcher is
wedged, which is exactly the failure that silently traps shoppers in line. Each
dispatcher registers itself in a sorted set every few seconds; health then
reports how many replicas are still beating.
"""

from __future__ import annotations

import os
import socket
import time
from typing import Optional

from core import redis_keys as keys

WORKER_BEAT_INTERVAL_SECONDS = 5
WORKER_STALE_SECONDS = 30

_boot_id = os.urandom(4).hex()


def replica_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{_boot_id}"


async def beat(redis_client, replica: Optional[str] = None, now: Optional[float] = None) -> None:
    try:
        await redis_client.zadd(
            keys.worker_heartbeat(), {replica or replica_id(): now or time.time()}
        )
    except Exception:
        # Liveness reporting must never take the dispatcher down.
        pass


async def live_replicas(redis_client, now: Optional[float] = None) -> int:
    cutoff = (now or time.time()) - WORKER_STALE_SECONDS
    try:
        return int(await redis_client.zcount(keys.worker_heartbeat(), cutoff, "+inf"))
    except Exception:
        return 0


async def prune(redis_client, now: Optional[float] = None) -> int:
    cutoff = (now or time.time()) - WORKER_STALE_SECONDS
    try:
        return int(await redis_client.zremrangebyscore(keys.worker_heartbeat(), "-inf", cutoff))
    except Exception:
        return 0
