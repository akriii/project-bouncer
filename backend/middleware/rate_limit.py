"""Simple Redis-backed brute-force protection for credential endpoints."""

from __future__ import annotations

import logging
import time

from fastapi import HTTPException, Request, status

from middleware.bot_protection import resolve_client_ip
from core import redis_keys as keys

logger = logging.getLogger("uvicorn.error")


async def enforce_login_rate_limit(
    redis_client,
    request: Request,
    scope: str,
    *,
    max_attempts: int = 10,
    window_seconds: int = 60,
) -> None:
    """Limit login attempts per source IP and scope.

    Uses a fixed-window counter shared across all backend replicas. The counter
    is incremented before credential verification, so failed attempts count
    toward the limit.
    """
    client_ip = resolve_client_ip(request)
    bucket = int(time.time()) // window_seconds
    key = keys.login_rate(scope, client_ip, bucket)

    try:
        count = await redis_client.incr(key)
        if count == 1:
            await redis_client.expire(key, window_seconds * 2)
    except Exception as exc:
        # Never lock everyone out because the Redis counter failed.
        logger.warning("Login rate limiter unavailable for %s: %s", scope, exc)
        return

    try:
        attempts = int(count)
    except (TypeError, ValueError):
        return

    if attempts > max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
            headers={"Retry-After": str(window_seconds)},
        )
