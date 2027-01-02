"""Replica-safe queue admission rate limiter (Step 1.8a).

The old dispatcher computed a per-tick integer budget, so every replica admitted
the full ``process_rate`` and the effective rate was ``rate x replicas`` (and
``max(1, ...)`` made anything slower than 20/sec impossible).

Admission now uses one shared sliding window per ``(client, event, lane)`` in
Redis. The Lua script is atomic, so a burst cannot be admitted twice by two
replicas, and a fractional ``process_rate`` is honoured.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

logger = logging.getLogger("uvicorn.error")

# Admission window per lane. One second is the natural unit for
# "users per second"; sub-1/sec rates use a ten second window so that a
# configured 0.5/sec can still admit one user per two seconds.
FAST_WINDOW_MS = 1_000
SLOW_WINDOW_MS = 10_000
DEFAULT_MAX_OUT = 500

ADMISSION_LUA = """
local key = KEYS[1]
local queue = KEYS[2]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local capacity = tonumber(ARGV[3])
local max_out = tonumber(ARGV[4])

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local used = redis.call('ZCARD', key)
local allow = capacity - used
if allow < 1 then return {} end

local queued = redis.call('LLEN', queue)
if queued < allow then allow = queued end
if allow > max_out then allow = max_out end

local out = {}
for i = 1, allow do
  local item = redis.call('LPOP', queue)
  if not item then break end
  table.insert(out, item)
  redis.call('ZADD', key, now, item)
end

redis.call('PEXPIRE', key, window)
return out
"""


def admission_params(process_rate: float) -> tuple[int, int]:
    """Return ``(window_ms, capacity)`` for a configured users/second rate."""
    try:
        rate = float(process_rate)
    except (TypeError, ValueError):
        rate = 20.0
    if rate <= 0:
        return FAST_WINDOW_MS, 0
    window = SLOW_WINDOW_MS if rate < 1 else FAST_WINDOW_MS
    capacity = max(1, int(round(rate * (window / 1000.0))))
    return window, capacity


def _decode(value) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


async def admit_batch(
    redis_client,
    *,
    window_key: str,
    queue_key: str,
    process_rate: float,
    max_out: int = DEFAULT_MAX_OUT,
    now_ms: Optional[int] = None,
) -> list[str]:
    """Pop at most the tenant's remaining per-window allowance from ``queue_key``."""
    window, capacity = admission_params(process_rate)
    if capacity <= 0:
        return []

    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    result = await redis_client.eval(
        ADMISSION_LUA, 2, window_key, queue_key, now_ms, window, capacity, max_out
    )
    if not result:
        return []
    return [_decode(item) for item in result]


async def release_admitted(redis_client, window_key: str, session_ids: list[str]) -> int:
    """Return reserved window slots for sessions that were not delivered.

    ``admit_batch`` removes sessions from the queue atomically with occupying
    the sliding window. If ticket issuance fails or the session expired, those
    slots must be released so the failure does not throttle every other visitor.
    """
    if not session_ids:
        return 0
    try:
        return int(await redis_client.zrem(window_key, *session_ids))
    except Exception as exc:
        logger.warning("Failed to release admission slots for %s: %s", window_key, exc)
        return 0
