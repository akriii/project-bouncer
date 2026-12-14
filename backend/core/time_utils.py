"""Time parsing shared by config validation, the scheduler and the registry."""

from __future__ import annotations

from datetime import datetime, timezone


def parse_start_time(start_time_str: str) -> float:
    """Parse ``start_time`` (ISO-8601 or unix seconds) into epoch seconds."""
    try:
        return float(start_time_str)
    except (TypeError, ValueError):
        clean_str = str(start_time_str).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()


def to_utc_datetime(value) -> datetime | None:
    """Normalise a start_time value into an aware UTC datetime (or ``None``)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    return datetime.fromtimestamp(parse_start_time(value), tz=timezone.utc)
