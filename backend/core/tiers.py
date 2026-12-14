"""Tier resolution for a client subscription.

Tier flags are independent add-ons, not a ladder. Resolution is intentionally
fail-closed: only an explicit truthy flag enables a tier. The legacy
``default_client`` demo fallback is opt-in through ``BOUNCER_DEMO_MODE`` so it
cannot accidentally grant access in production.
"""

from __future__ import annotations

import logging
import os
from enum import StrEnum
from typing import Any

from core.utils import parse_bool

logger = logging.getLogger("uvicorn.error")


class Tier(StrEnum):
    QUEUE = "tier1_queue"
    WAF = "tier2_waf"
    LOTTERY = "tier3_lottery"


TIER_FLAGS: tuple[str, ...] = tuple(tier.value for tier in Tier)
DEFAULT_CLIENT_ID = "default_client"


def demo_mode_enabled() -> bool:
    """Whether local demo shortcuts (default_client, dev users) are enabled."""
    return parse_bool(os.environ.get("BOUNCER_DEMO_MODE"), default=False)


def resolve_tiers(client_id: str, client_config: dict | None) -> list[str]:
    """Return the tier flags this client actually subscribed to.

    Every flag is normalised through :func:`parse_bool`, so ``"true"``,
    ``"TRUE"``, ``"1"`` and ``True`` behave identically. Unknown flags are
    ignored. A registered client with no truthy flags has no access.

    The historic ``default_client`` -> Tier 1 fallback is only applied when
    ``BOUNCER_DEMO_MODE`` is enabled, and only if the config does not mention
    any tier flag at all.
    """
    config: dict = client_config or {}
    selected = [flag for flag in TIER_FLAGS if parse_bool(config.get(flag), default=False)]
    explicit = any(flag in config for flag in TIER_FLAGS)

    if (
        not selected
        and not explicit
        and client_id == DEFAULT_CLIENT_ID
        and demo_mode_enabled()
    ):
        logger.warning(
            "BOUNCER_DEMO_MODE granted tier1_queue to %s with no subscription config",
            client_id,
        )
        return [Tier.QUEUE.value]

    return selected


def has_tier(tiers: list[str], tier: Tier | str) -> bool:
    """Membership helper that keeps call sites readable."""
    return (tier.value if isinstance(tier, Tier) else tier) in tiers


def is_known_tier(flag: Any) -> bool:
    return isinstance(flag, str) and flag in TIER_FLAGS
