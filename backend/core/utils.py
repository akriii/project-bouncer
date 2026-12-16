"""Small, dependency-free parsing helpers shared across the backend.

Redis hashes always contain strings, but config may be seeded by hand, by an
admin tool, or by tests. Centralising coercion here prevents every caller from
inventing its own (and subtly different) truth/float parsing rules.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("uvicorn.error")

_TRUE_VALUES = {"true", "1", "yes", "on", "enabled"}
_FALSE_VALUES = {"false", "0", "no", "off", "disabled", ""}


def parse_bool(value: Any, default: bool = False) -> bool:
    """Parse a loosely-typed config value as a boolean.

    Accepts real booleans, numbers, and the common string spellings. Unknown
    values fall back to ``default`` (and are logged) instead of being treated as
    truthy, so a typo cannot silently grant access.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
    logger.warning("Unrecognised boolean config value %r; using default=%s", value, default)
    return default


def parse_float(value: Any, default: float) -> float:
    """Parse a float while treating blank/invalid values as ``default``."""
    if value is None:
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        logger.warning("Unrecognised float config value %r; using default=%s", value, default)
        return default
    return parsed


def parse_int(value: Any, default: int) -> int:
    """Parse an int while treating blank/invalid values as ``default``."""
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        logger.warning("Unrecognised int config value %r; using default=%s", value, default)
        return default


def normalize_database_url(value: Any) -> str:
    """Normalize a Postgres URL for SQLAlchemy's asyncpg driver.

    Supabase's "Connect" dialog and most hosting dashboards hand out URLs with
    the plain ``postgresql://`` (or legacy ``postgres://``) scheme. SQLAlchemy
    would then look for a synchronous driver, so normalize to the asyncpg
    dialect automatically. Already-normalized URLs pass through unchanged.
    """
    if not isinstance(value, str):
        return ""
    raw = value.strip()
    if raw.startswith("postgresql://"):
        return "postgresql+asyncpg://" + raw[len("postgresql://") :]
    if raw.startswith("postgres://"):
        return "postgresql+asyncpg://" + raw[len("postgres://") :]
    return raw
