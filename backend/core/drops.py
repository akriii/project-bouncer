"""Active-drop selection.

A client can have many drops over time (history, one scheduled, one running) but
only one may be live. Because we only store ``start_time`` (no end time), a drop
is considered the active one for a bounded window after it starts, then the
nearest upcoming drop takes over. This keeps ``/join`` deterministic without
requiring a per-drop status column.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

ACTIVITY_WINDOW_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _field(drop: Any, name: str, default=None):
    if isinstance(drop, dict):
        return drop.get(name, default)
    return getattr(drop, name, default)


def select_active_drop(drops: Iterable[Any], now: Optional[datetime] = None) -> Optional[Any]:
    """Return the drop that is currently in focus, or ``None``."""
    candidates = list(drops or ())
    if not candidates:
        return None

    now = now or _now()
    window_start = now - timedelta(hours=ACTIVITY_WINDOW_HOURS)

    running: list[Any] = []
    upcoming: list[Any] = []
    unscheduled: list[Any] = []

    for drop in candidates:
        start = _aware(_field(drop, "start_time"))
        if start is None:
            unscheduled.append(drop)
        elif start <= now:
            if start >= window_start:
                running.append(drop)
        else:
            upcoming.append(drop)

    if running:
        return max(running, key=lambda d: _aware(_field(d, "start_time")))

    if upcoming:
        return min(upcoming, key=lambda d: _aware(_field(d, "start_time")))

    newest = sorted(
        candidates,
        key=lambda d: _aware(_field(d, "created_at")) or datetime.min.replace(tzinfo=timezone.utc),
    )
    return newest[-1]


def event_ids_of(drops: Iterable[Any]) -> list[str]:
    ids = []
    for drop in drops or ():
        event_id = _field(drop, "event_id") or "default"
        if event_id not in ids:
            ids.append(event_id)
    return ids


def drop_id_for(client_id: str, event_id: str) -> str:
    return f"{client_id}:{event_id or 'default'}"
