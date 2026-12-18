"""Single source of truth for the ``config:{client_id}`` Redis projection.

Both durable backends (Postgres, in-memory) and the legacy Redis adapter build
the same hash shape. ``resolve_tiers`` and the ``core.client_config`` helpers are
unchanged because they keep consuming this dict.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from core.tiers import TIER_FLAGS


def isoformat(value: Optional[datetime]) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def build_config_projection(
    *,
    tiers,
    name: str = "",
    status: str = "active",
    redirect_url: str = "",
    allowed_origins: str = "",
    start_time: Optional[datetime] = None,
    auto_start: bool = False,
    process_rate: float = 20.0,
    pre_auth_window_hours: int = 48,
    secret_key: Optional[str] = None,
    previous_secret_key: Optional[str] = None,
    previous_valid_until: Optional[datetime] = None,
    cached_at: Optional[int] = None,
    drop_id: str = "",
    event_id: str = "default",
    event_ids: Optional[list[str]] = None,
    token_version: int = 1,
) -> dict[str, str]:
    selected = set(tiers or ())
    projection: dict[str, str] = {
        flag: ("true" if flag in selected else "false") for flag in TIER_FLAGS
    }
    projection.update(
        {
            "name": name or "",
            "status": status or "active",
            "redirect_url": redirect_url or "",
            "allowed_origins": allowed_origins or "",
            "start_time": isoformat(start_time),
            "auto_start": "true" if auto_start else "false",
            "process_rate": str(float(Decimal(str(process_rate)))),
            "pre_auth_window_hours": str(int(pre_auth_window_hours)),
            "secret_key": secret_key or "",
            "previous_secret_key": previous_secret_key or "",
            "previous_secret_valid_until": isoformat(previous_valid_until),
            "drop_id": drop_id or "",
            "event_id": event_id or "default",
            "event_ids": ",".join(event_ids or [event_id or "default"]),
            "token_version": str(int(token_version or 1)),
        }
    )
    if cached_at is not None:
        projection["cached_at"] = str(int(cached_at))
    return projection
