"""In-memory billing repository for tests and Redis-only demo mode."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Optional

from repositories.billing_base import BillingNotFoundError


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InMemoryBillingRepository:
    durable = False

    def __init__(self):
        self._subscriptions: dict[str, dict] = {}
        self._payments: dict[str, dict] = {}
        self._events: list[dict] = []
        self._next_event_id = 1

    @staticmethod
    def _clone(record: Optional[dict]) -> Optional[dict]:
        return copy.deepcopy(record) if record is not None else None

    async def create_subscription(self, record: dict) -> dict:
        stored = copy.deepcopy(record)
        stored.setdefault("created_at", _now())
        stored.setdefault("updated_at", stored["created_at"])
        self._subscriptions[stored["subscription_id"]] = stored
        return self._clone(stored)

    async def update_subscription(self, subscription_id: str, fields: dict) -> dict:
        record = self._subscriptions.get(subscription_id)
        if record is None:
            raise BillingNotFoundError(subscription_id)
        record.update(copy.deepcopy(fields))
        record["updated_at"] = _now()
        return self._clone(record)

    async def get_subscription(self, subscription_id: str) -> Optional[dict]:
        return self._clone(self._subscriptions.get(subscription_id))

    async def get_latest_subscription_for_account(self, account_id: str) -> Optional[dict]:
        rows = [r for r in self._subscriptions.values() if r["account_id"] == account_id]
        if not rows:
            return None
        rows.sort(
            key=lambda r: (r.get("created_at") or _now(), r["subscription_id"]), reverse=True
        )
        return self._clone(rows[0])

    async def get_latest_subscription_for_client(self, client_id: str) -> Optional[dict]:
        rows = [r for r in self._subscriptions.values() if r.get("client_id") == client_id]
        if not rows:
            return None
        rows.sort(
            key=lambda r: (r.get("created_at") or _now(), r["subscription_id"]), reverse=True
        )
        return self._clone(rows[0])

    async def list_subscriptions(self) -> list[dict]:
        rows = sorted(
            self._subscriptions.values(),
            key=lambda r: (r.get("created_at") or _now(), r["subscription_id"]),
            reverse=True,
        )
        return [self._clone(row) for row in rows]

    async def create_payment(self, record: dict) -> dict:
        stored = copy.deepcopy(record)
        stored.setdefault("submitted_at", _now())
        self._payments[stored["payment_id"]] = stored
        return self._clone(stored)

    async def update_payment(self, payment_id: str, fields: dict) -> dict:
        record = self._payments.get(payment_id)
        if record is None:
            raise BillingNotFoundError(payment_id)
        record.update(copy.deepcopy(fields))
        return self._clone(record)

    async def get_payment(self, payment_id: str) -> Optional[dict]:
        return self._clone(self._payments.get(payment_id))

    async def list_payments(
        self,
        *,
        subscription_id: Optional[str] = None,
        client_id: Optional[str] = None,
        account_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        rows = list(self._payments.values())
        if subscription_id:
            rows = [r for r in rows if r["subscription_id"] == subscription_id]
        if client_id:
            rows = [r for r in rows if r.get("client_id") == client_id]
        if account_id:
            rows = [r for r in rows if r["account_id"] == account_id]
        if status:
            rows = [r for r in rows if r["status"] == status]
        rows.sort(
            key=lambda r: (r.get("submitted_at") or _now(), r["payment_id"]), reverse=True
        )
        return [self._clone(row) for row in rows[:limit]]

    async def add_event(
        self,
        subscription_id: str,
        *,
        payment_id: Optional[str] = None,
        actor_type: str,
        actor_id: str,
        action: str,
        details: Optional[dict] = None,
    ) -> None:
        self._events.append(
            {
                "id": self._next_event_id,
                "subscription_id": subscription_id,
                "payment_id": payment_id,
                "at": _now(),
                "actor_type": actor_type,
                "actor_id": actor_id or "",
                "action": action,
                "details": copy.deepcopy(details or {}),
            }
        )
        self._next_event_id += 1

    async def list_events(self, subscription_id: str, limit: int = 100) -> list[dict]:
        rows = [e for e in self._events if e["subscription_id"] == subscription_id]
        rows.sort(key=lambda e: (e["at"], e["id"]), reverse=True)
        return [self._clone(row) for row in rows[:limit]]
