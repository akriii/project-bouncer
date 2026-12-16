"""Tier 2 anti-bot checks: scraper signatures, browser context, IP rate limits."""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import Optional

from fastapi import HTTPException, Request, status
import redis.asyncio as redis

from core.config import PLATFORM_CLIENT_IP_HEADER, TRUSTED_PROXY_CIDRS
from core import redis_keys as keys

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


def _parse_networks(raw: str) -> list:
    networks = []
    for chunk in (raw or "").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            networks.append(ipaddress.ip_network(chunk, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXY_CIDRS entry: %r", chunk)
    return networks


# Parsed once at import: the allow-list is deployment configuration, not per-request state.
_TRUSTED_NETWORKS = _parse_networks(TRUSTED_PROXY_CIDRS)


def is_trusted_proxy(ip_str: str) -> bool:
    """Whether ``ip_str`` is an explicitly configured proxy/load balancer."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(ip in network for network in _TRUSTED_NETWORKS)


def _parse_forwarded_chain(value: str) -> list[str]:
    hops = []
    for chunk in (value or "").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        # X-Forwarded-For may be "ip:port" (rare) or "[v6]:port"; tolerate both.
        if chunk.startswith("[") and "]" in chunk:
            chunk = chunk[1 : chunk.index("]")]
        elif chunk.count(":") == 1:
            chunk = chunk.split(":", 1)[0]
        hops.append(chunk)
    return hops


def resolve_client_ip(request: Request) -> str:
    """Resolve the caller IP without trusting spoofable headers from the public.

    Only peers in ``TRUSTED_PROXY_CIDRS`` may supply forwarding headers. Behind a
    chain of proxies, ``X-Forwarded-For`` is walked right-to-left and the first
    hop that is not itself a trusted proxy is the real client -- the leftmost
    entry is attacker-controlled and must never be returned. ``X-Real-IP``
    (nginx / Render style) is used as a fallback under the same trust rule.
    """
    peer_ip = request.client.host if request.client else "unknown"

    if not is_trusted_proxy(peer_ip):
        return peer_ip

    # On Render, Cloudflare overwrites this header with the true client IP and
    # appends its own edge IP to X-Forwarded-For. Only honour it when explicitly
    # configured (so arbitrary proxies cannot let clients spoof it).
    platform_header = PLATFORM_CLIENT_IP_HEADER
    if platform_header:
        edge_ip = request.headers.get(platform_header)
        if edge_ip:
            try:
                return str(ipaddress.ip_address(edge_ip.strip()))
            except ValueError:
                logger.warning(
                    "Ignored invalid %s header from trusted proxy: %r",
                    platform_header,
                    edge_ip,
                )

    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        hops = _parse_forwarded_chain(forwarded_for)
        for hop in reversed(hops):
            if not is_trusted_proxy(hop):
                try:
                    return str(ipaddress.ip_address(hop))
                except ValueError:
                    logger.warning("Ignored invalid X-Forwarded-For hop: %r", hop)
                    return peer_ip
        # Every hop was a trusted proxy: fall through to the immediate peer.

    forwarded = request.headers.get("x-real-ip")
    if forwarded:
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
                # Rejections are a tenant-level WAF metric, not per event.
                await self.redis.incr(keys.client_metric(client_id, "rejected_bots"))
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
        key = keys.rate_limit(scope, client_ip, current_time // self.window_seconds)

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
