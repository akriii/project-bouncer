"""Bounded retry helper for transient database connection resets during migrations.

Supabase's pooler can occasionally close a TCP connection while it is being
established. Alembic then fails before running any SQL. Retrying the short-lived
migration connection a few times with backoff avoids noisy manual reruns without
masking real SQL, schema, or authentication errors.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, TypeVar

from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError

logger = logging.getLogger("alembic.runtime.migration")

T = TypeVar("T")

TRANSIENT_ERRORS = (
    OperationalError,
    InterfaceError,
    DisconnectionError,
    TimeoutError,
    OSError,
)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 1.0


async def run_with_retry(
    operation: Callable[[], Awaitable[T]],
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    base_delay: float = DEFAULT_BASE_DELAY,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run ``operation`` and retry only transient connection errors.

    Attempt delays grow exponentially (1s, 2s, ...) by default. Non-transient
    errors such as invalid SQL or validation failures are raised immediately.
    """

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    for attempt in range(1, max_attempts + 1):
        try:
            return await operation()
        except TRANSIENT_ERRORS as exc:
            if attempt >= max_attempts:
                raise
            delay = max(0.0, base_delay) * (2 ** (attempt - 1))
            summary = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
            logger.warning(
                "Database connection failed during migration (attempt %s/%s): %s. "
                "Retrying in %.1fs.",
                attempt,
                max_attempts,
                summary[:240],
                delay,
            )
            await sleep(delay)

    raise RuntimeError("unreachable")
