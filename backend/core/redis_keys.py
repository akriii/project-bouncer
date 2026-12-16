"""Canonical Redis key grammar for Project Bouncer.

Every key is built here so a ``client_id`` or ``event_id`` can never inject a
colon, wildcard or space into a key. Both the event namespacing work (Step 1.7)
and the scaling work (Step 1.8) depend on this single module.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

EVENT_DEFAULT = "default"

# Client ids follow the provisioning slug rule; event ids are tenant-scoped
# labels and get the same conservative charset.
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Projection / registry keys
CONFIG_PREFIX = "config"
CONFIG_MISSING_PREFIX = "config:missing"
REGISTERED_CLIENTS_KEY = "registered_clients"


def safe_segment(value: str, field: str) -> str:
    if not isinstance(value, str) or not _SAFE_SEGMENT.match(value):
        raise ValueError(f"{field} must match {_SAFE_SEGMENT.pattern}")
    return value


def event_scope(client_id: str, event_id: Optional[str] = None) -> str:
    """``client:event`` segment used by every event-scoped key."""
    return (
        f"{safe_segment(client_id, 'client_id')}:"
        f"{safe_segment(event_id or EVENT_DEFAULT, 'event_id')}"
    )


def config_key(client_id: str) -> str:
    return f"{CONFIG_PREFIX}:{safe_segment(client_id, 'client_id')}"


def config_missing_key(client_id: str) -> str:
    return f"{CONFIG_MISSING_PREFIX}:{safe_segment(client_id, 'client_id')}"


def drop_config_key(client_id: str, event_id: Optional[str] = None) -> str:
    return f"drop:{event_scope(client_id, event_id)}"


def lottery_pool(client_id: str, event_id: Optional[str] = None) -> str:
    return f"lottery_pool:{event_scope(client_id, event_id)}"


def event_active(client_id: str, event_id: Optional[str] = None) -> str:
    return f"event_active:{event_scope(client_id, event_id)}"


def queue(client_id: str, event_id: Optional[str], lane: str) -> str:
    return f"queue:{event_scope(client_id, event_id)}:{lane}"


def session(session_id: str) -> str:
    return f"session:{session_id}"


def ticket(session_id: str) -> str:
    return f"ticket:{session_id}"


def admission_window(client_id: str, event_id: Optional[str], lane: str) -> str:
    return f"admit:{event_scope(client_id, event_id)}:{lane}"


def active_sessions(client_id: str) -> str:
    return f"active_sessions:{safe_segment(client_id, 'client_id')}"


def go_live_lock(client_id: str, event_id: Optional[str] = None) -> str:
    return f"go_live_lock:{event_scope(client_id, event_id)}"


def metric(client_id: str, event_id: Optional[str], name: str) -> str:
    return f"metrics:{event_scope(client_id, event_id)}:{safe_segment(name, 'metric')}"


def client_metric(client_id: str, name: str) -> str:
    """Metrics that are client-wide (e.g. WAF rejections) rather than per event."""
    return f"metrics:{safe_segment(client_id, 'client_id')}:{safe_segment(name, 'metric')}"


def intent_jti(jti: str) -> str:
    return f"intent_jti:{jti}"


def ticket_redemption(nonce: str) -> str:
    """Single-use marker for an entry-ticket ``jti`` (Step 1.9)."""
    return f"ticket_redeemed:{nonce}"


def worker_heartbeat() -> str:
    """Sorted set of live dispatcher processes, scored by last beat (epoch)."""
    return "ops:worker_heartbeat"



def login_rate(scope: str, client_ip: str, bucket: int) -> str:
    return f"login_rate:{safe_segment(scope, 'scope')}:{client_ip}:{bucket}"


def rate_limit(scope: str, client_ip: str, bucket: int) -> str:
    return f"rate_limit:{safe_segment(scope, 'scope')}:{client_ip}:{bucket}"


def unconfigured_warning(key: str) -> bool:
    """True when a Redis key is a pre-1.7 (unscoped) queue or pool key."""
    parts = key.split(":")
    if parts[0] in ("lottery_pool", "event_active") and len(parts) == 2:
        return True
    if parts[0] == "queue" and len(parts) == 3:
        return True
    return False


def join_segments(segments: Iterable[str]) -> str:
    return ",".join(sorted({segment for segment in segments if segment}))
