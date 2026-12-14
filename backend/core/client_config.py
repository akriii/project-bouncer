"""Typed access to a tenant's config projection.

All routers/services should go through these helpers instead of reaching into
raw hash dicts. This is the single place that decides how missing secrets,
rotation grace, suspension and malformed numeric fields are handled.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from core.config import INTENT_SECRET_KEY, SECRET_KEY
from core.tiers import DEFAULT_CLIENT_ID, demo_mode_enabled
from core.time_utils import parse_start_time
from core.utils import parse_bool, parse_float, parse_int

logger = logging.getLogger("uvicorn.error")

DEFAULT_PROCESS_RATE = 20.0
MAX_PROCESS_RATE = 10_000.0
DEFAULT_PRE_AUTH_HOURS = 48


def tenant_secret(config: dict, client_id: str, *, purpose: str = "jwt") -> Optional[str]:
    """Return the tenant's signing secret, or ``None`` if it is not configured.

    A global fallback is only allowed for the demo ``default_client`` while
    ``BOUNCER_DEMO_MODE`` is on. Real tenants must provision their own secret.
    """
    secret = (config or {}).get("secret_key")
    if secret:
        return secret

    if client_id == DEFAULT_CLIENT_ID and demo_mode_enabled():
        logger.warning(
            "Demo mode is using the global %s fallback for %s; do not use in production",
            purpose,
            client_id,
        )
        return SECRET_KEY if purpose == "jwt" else INTENT_SECRET_KEY

    return None


def client_login_secret(config: dict, client_id: str) -> Optional[str]:
    """Secret expected by ``POST /client/login``.

    In demo mode the public ``default_client`` keeps the historical global
    secret so the local waiting room still works. All real clients must have an
    explicit ``secret_key`` in their config.
    """
    return tenant_secret(config, client_id, purpose="jwt")


def tenant_secret_candidates(
    config: dict, client_id: str, *, purpose: str = "jwt", now_ts: Optional[float] = None
) -> list[str]:
    """Secrets that may verify an in-flight token.

    Rotation keeps the previous secret valid for a grace window so intent
    tokens issued just before a rotation are not rejected mid-drop.
    """
    config = config or {}
    candidates: list[str] = []

    current = config.get("secret_key")
    if current:
        candidates.append(current)

    previous = config.get("previous_secret_key")
    valid_until = config.get("previous_secret_valid_until")
    if previous and valid_until:
        try:
            if (now_ts or datetime.now(timezone.utc).timestamp()) < parse_start_time(valid_until):
                candidates.append(previous)
        except Exception:
            logger.warning("Ignoring malformed previous_secret_valid_until for %s", client_id)

    if not candidates:
        fallback = tenant_secret(config, client_id, purpose=purpose)
        if fallback:
            candidates.append(fallback)

    return candidates


def is_suspended(config: dict) -> bool:
    return ((config or {}).get("status") or "active").strip().lower() == "suspended"


def process_rate(config: dict, default: float = DEFAULT_PROCESS_RATE) -> float:
    """Return a sane, bounded clearance rate (users per second)."""
    rate = parse_float((config or {}).get("process_rate"), default)
    if rate <= 0:
        logger.warning("Invalid process_rate %r; using %s", rate, default)
        return default
    if rate > MAX_PROCESS_RATE:
        logger.warning("process_rate %r exceeds maximum; clamping to %s", rate, MAX_PROCESS_RATE)
        return MAX_PROCESS_RATE
    return rate


def pre_auth_window_hours(config: dict, default: int = DEFAULT_PRE_AUTH_HOURS) -> int:
    hours = parse_int((config or {}).get("pre_auth_window_hours"), default)
    return min(max(hours, 1), 120)


def auto_start_enabled(config: dict) -> bool:
    return parse_bool((config or {}).get("auto_start"), default=False)


def is_live_value(value) -> bool:
    """Redis stores live state as the string ``"true"``; accept common variants."""
    return parse_bool(value, default=False)
