"""Event resolution and validation for a tenant.

An ``event_id`` is a tenant-scoped label for one drop. It is never a global
identifier: two clients may both run an event called ``black_friday`` without
their pools, queues or live flags colliding.

The config projection carries the tenant's known events (``event_ids``) and the
currently selected drop (``event_id``), so the hot ``/join`` path needs no extra
database round-trip to validate them.
"""

from __future__ import annotations

from typing import Optional

from core.redis_keys import EVENT_DEFAULT, safe_segment


def event_ids_from_config(config: dict | None) -> list[str]:
    """All event ids this tenant is known to have, defaulting to ``default``."""
    config = config or {}
    raw = config.get("event_ids") or ""
    ids = [part.strip() for part in str(raw).split(",") if part.strip()]
    active = (config.get("event_id") or "").strip()
    if active:
        ids.append(active)
    if not ids:
        ids = [EVENT_DEFAULT]
    # Preserve order while removing duplicates.
    seen: set[str] = set()
    ordered: list[str] = []
    for event_id in ids:
        if event_id not in seen:
            seen.add(event_id)
            ordered.append(event_id)
    return ordered


def has_event_registry(config: dict | None) -> bool:
    """Whether the tenant's config actually declares events.

    Legacy/demo config hashes (and test doubles) predate the registry. In that
    case we accept the requested event rather than rejecting every join.
    """
    config = config or {}
    return bool(config.get("event_ids")) or bool(config.get("event_id"))


def resolve_event_id(config: dict | None, requested: Optional[str] = None) -> str:
    """Pick the event for this request, or raise ``ValueError`` if it is foreign."""
    config = config or {}
    requested = (requested or "").strip() or None

    if requested is None:
        active = (config.get("event_id") or "").strip()
        return active or EVENT_DEFAULT

    safe_segment(requested, "event_id")

    if not has_event_registry(config):
        # Legacy/demo projection: nothing to validate against.
        return requested

    if requested in event_ids_from_config(config):
        return requested

    raise ValueError(f"event_id {requested!r} does not belong to this client")


def event_is_live_value(raw) -> bool:
    from core.client_config import is_live_value

    return is_live_value(raw)
