"""Repository contract for manual subscription billing (Step 5)."""

from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable


class BillingNotFoundError(RuntimeError):
    """Raised when a subscription or payment does not exist."""


class BillingConflictError(RuntimeError):
    """Raised when a billing write would violate a lifecycle invariant."""


@runtime_checkable
class BillingRepository(Protocol):
    durable: bool

    async def create_subscription(self, record: dict) -> dict: ...

    async def update_subscription(self, subscription_id: str, fields: dict) -> dict: ...

    async def get_subscription(self, subscription_id: str) -> Optional[dict]: ...

    async def get_latest_subscription_for_account(self, account_id: str) -> Optional[dict]: ...

    async def get_latest_subscription_for_client(self, client_id: str) -> Optional[dict]: ...

    async def list_subscriptions(self) -> list[dict]: ...

    async def create_payment(self, record: dict) -> dict: ...

    async def update_payment(self, payment_id: str, fields: dict) -> dict: ...

    async def get_payment(self, payment_id: str) -> Optional[dict]: ...

    async def list_payments(
        self,
        *,
        subscription_id: Optional[str] = None,
        client_id: Optional[str] = None,
        account_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]: ...

    async def add_event(
        self,
        subscription_id: str,
        *,
        payment_id: Optional[str] = None,
        actor_type: str,
        actor_id: str,
        action: str,
        details: Optional[dict] = None,
    ) -> None: ...

    async def list_events(self, subscription_id: str, limit: int = 100) -> list[dict]: ...
