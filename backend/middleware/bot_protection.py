"""Tier 2 anti-bot checks: scraper signatures, browser context, IP rate limits."""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import Optional

from fastapi import HTTPException, Request, status
import redis.asyncio as redis

logger = logging.getLogger("uvicorn.error")

# Known headless scraper / bot user-agents
BLOCKED_USER_AGENTS = [
    "python-requests",
    "aiohttp",
    "curl",
    "postmanruntime",
    "go-http-client",
    "scrapy",
    "headlesschrome",
    "puppeteer",
    "selenium",
    "playwright",
]

# Fetch metadata values a real browser can produce for a queue join request.
ALLOWED_FETCH_MODES = {"navigate", "cors", "same-origin", "no-cors"}


def is_trusted_proxy(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def resolve_client_ip(request: Request) -> str:
    """Resolve the caller IP without trusting spoofable headers from the public.

    ``X-Real-IP`` is only honoured when the direct peer is an internal proxy.
    The header itself is validated as an IP address; an invalid value is ignored
    and the peer address is used instead.
    """
    peer_ip = request.client.host if request.client else "unknown"

    if not is_trusted_proxy(peer_ip):
        return peer_ip

    forwarded = request.headers.get("x-real-ip")
    if not forwarded:
        return peer_ip

    try:
        return str(ipaddress.ip_address(forwarded.strip()))
    except ValueError:
        logger.warning("Ignored invalid X-Real-IP header from trusted proxy: %r", forwarded)
        return peer_ip


class BotProtection:
    def __init__(self, redis_client: redis.Redis, max_requests: int = 5, window_seconds: int = 10):
        self.redis = redis_client
        self.max_requests = max_requests
        self.window_seconds = window_seconds

    async def _reject(self, client_id: Optional[str], detail: str, status_code: int, headers=None):
        if client_id:
            try:
                await self.redis.incr(f"metrics:{client_id}:rejected_bots")
            except Exception as exc:  # metrics must never mask the real rejection
                logger.warning("Failed to increment rejected_bots for %s: %s", client_id, exc)
        raise HTTPException(status_code=status_code, detail=detail, headers=headers)

    async def verify_request(self, request: Request, client_id: Optional[str] = None):
        # 1. Header Validation (Scraper Check)
        user_agent = request.headers.get("user-agent", "").lower()
        if not user_agent or any(bot in user_agent for bot in BLOCKED_USER_AGENTS):
            await self._reject(
                client_id,
                "Bot signature detected. Access denied.",
                status.HTTP_403_FORBIDDEN,
            )

        # 2. Browser context validation. Missing metadata is treated as invalid
        # so a script cannot bypass the check by simply omitting the header.
        sec_fetch_mode = request.headers.get("sec-fetch-mode", "").lower()
        if sec_fetch_mode not in ALLOWED_FETCH_MODES:
            await self._reject(
                client_id,
                "Invalid request context.",
                status.HTTP_403_FORBIDDEN,
            )

        # 3. IP Resolution (Prevent header spoofing by untrusted direct clients)
        client_ip = resolve_client_ip(request)

        # 4. IP Rate Limiting (Atomic pipeline execution). Scope the key per
        # client so one tenant's traffic cannot exhaust another tenant's bucket
        # for shoppers behind the same NAT/proxy.
        current_time = int(time.time())
        scope = client_id or "global"
        key = f"rate_limit:{scope}:{client_ip}:{current_time // self.window_seconds}"

        pipeline = self.redis.pipeline()
        pipeline.incr(key)
        pipeline.expire(key, self.window_seconds * 2)
        res = await pipeline.execute()
        request_count = res[0] if res else 0

        if request_count > self.max_requests:
            await self._reject(
                client_id,
                "Too many request attempts. Scalper rate-limit triggered.",
                status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(self.window_seconds)},
            )
