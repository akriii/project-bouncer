"""Repository contract for durable tenant state.

Implementations:
  * ``PostgresTenantRepository`` — production source of truth.
  * ``InMemoryTenantRepository`` — fast, DB-free unit tests.
  * ``RedisTenantRepository`` — legacy/demo adapter used when ``DATABASE_URL``
    is unset in demo mode (or by tests that only mock Redis).
"""

from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable


class TenantExistsError(RuntimeError):
    """Raised when provisioning a duplicate ``client_id``."""


class TenantNotFoundError(RuntimeError):
    """Raised when a mutation targets an unknown tenant."""


@runtime_checkable
class TenantRepository(Protocol):
    durable: bool

    async def get_config(self, client_id: str) -> Optional[dict]:
        """Return the ``config:{client_id}`` projection, or ``None``."""

    async def get_detail(self, client_id: str) -> Optional[dict]:
        """Return dashboard metadata without secret material."""

    async def list_client_ids(self) -> list[str]:
        """All provisioned client ids, sorted."""

    async def list_active_client_ids(self) -> list[str]:
        """Only clients whose status is ``active``."""

    async def create_client(
        self,
        *,
        client_id: str,
        name: str,
        tiers: list[str],
        secret_key: Optional[str],
        drop: dict,
    ) -> dict:
        """Insert a client, tiers, credentials and default drop."""

    async def update_profile(
        self, client_id: str, *, name: Optional[str] = None, status: Optional[str] = None
    ) -> dict: ...

    async def set_tiers(self, client_id: str, tiers: list[str]) -> dict: ...

    async def update_drop(
        self, client_id: str, fields: dict, event_id: Optional[str] = None
    ) -> dict:
        """Update one event's drop config (the active drop when ``event_id`` is None)."""

    async def rotate_secret(self, client_id: str, new_secret: str) -> dict: ...

    async def bump_token_version(self, client_id: str) -> int:
        """Invalidate every outstanding dashboard JWT for this tenant."""

    async def record_audit(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        client_id: Optional[str],
        details: Optional[dict] = None,
        ip: Optional[str] = None,
    ) -> None: ...

    async def list_audit(self, client_id: Optional[str], limit: int = 50) -> list[dict]: ...
