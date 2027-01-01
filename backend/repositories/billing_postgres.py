"""Postgres/Supabase billing repository (source of truth)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select

from db.models import BillingEvent, BillingPayment, BillingSubscription
from repositories.billing_base import BillingNotFoundError


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


_SUBSCRIPTION_COLUMNS = {
    "account_email",
    "plan_id",
    "client_id",
    "status",
    "billing_cycle",
    "amount_myr",
    "amount_usd_estimate",
    "details",
    "current_period_start",
    "current_period_end",
    "grace_ends_at",
    "reminder_3d_sent_at",
    "reminder_1d_sent_at",
    "grace_notice_sent_at",
    "suspension_notice_sent_at",
}

_PAYMENT_COLUMNS = {
    "client_id",
    "plan_id",
    "amount_myr",
    "method",
    "reference",
    "notes",
    "proof_path",
    "proof_file_name",
    "proof_content_type",
    "proof_size",
    "status",
    "reviewed_at",
    "reviewed_by",
    "rejection_reason",
    "period_start",
    "period_end",
}


def _subscription_dict(row: BillingSubscription) -> dict:
    return {
        "subscription_id": row.subscription_id,
        "account_id": row.account_id,
        "account_email": row.account_email or "",
        "plan_id": row.plan_id,
        "client_id": row.client_id,
        "status": row.status,
        "billing_cycle": row.billing_cycle,
        "amount_myr": row.amount_myr,
        "amount_usd_estimate": row.amount_usd_estimate,
        "details": dict(row.details or {}),
        "current_period_start": _aware(row.current_period_start),
        "current_period_end": _aware(row.current_period_end),
        "grace_ends_at": _aware(row.grace_ends_at),
        "reminder_3d_sent_at": _aware(row.reminder_3d_sent_at),
        "reminder_1d_sent_at": _aware(row.reminder_1d_sent_at),
        "grace_notice_sent_at": _aware(row.grace_notice_sent_at),
        "suspension_notice_sent_at": _aware(row.suspension_notice_sent_at),
        "created_at": _aware(row.created_at),
        "updated_at": _aware(row.updated_at),
    }


def _payment_dict(row: BillingPayment) -> dict:
    return {
        "payment_id": row.payment_id,
        "subscription_id": row.subscription_id,
        "account_id": row.account_id,
        "client_id": row.client_id,
        "plan_id": row.plan_id,
        "amount_myr": row.amount_myr,
        "method": row.method,
        "reference": row.reference or "",
        "notes": row.notes or "",
        "proof_path": row.proof_path,
        "proof_file_name": row.proof_file_name or "",
        "proof_content_type": row.proof_content_type or "",
        "proof_size": row.proof_size or 0,
        "status": row.status,
        "submitted_at": _aware(row.submitted_at),
        "reviewed_at": _aware(row.reviewed_at),
        "reviewed_by": row.reviewed_by or "",
        "rejection_reason": row.rejection_reason or "",
        "period_start": _aware(row.period_start),
        "period_end": _aware(row.period_end),
    }


class PostgresBillingRepository:
    durable = True

    def __init__(self, session_factory):
        self._session_factory = session_factory

    @staticmethod
    def _apply(row, fields: dict, allowed: set[str]) -> None:
        for key, value in fields.items():
            if key in allowed:
                if key == "details":
                    value = dict(value or {})
                setattr(row, key, value)

    async def create_subscription(self, record: dict) -> dict:
        async with self._session_factory() as session:
            row = BillingSubscription(
                subscription_id=record["subscription_id"],
                account_id=record["account_id"],
                account_email=record.get("account_email") or "",
                plan_id=record["plan_id"],
                client_id=record.get("client_id"),
                status=record.get("status") or "pending_payment",
                billing_cycle=record.get("billing_cycle") or "monthly",
                amount_myr=record["amount_myr"],
                amount_usd_estimate=record.get("amount_usd_estimate") or 0,
                details=dict(record.get("details") or {}),
                current_period_start=record.get("current_period_start"),
                current_period_end=record.get("current_period_end"),
                grace_ends_at=record.get("grace_ends_at"),
                reminder_3d_sent_at=record.get("reminder_3d_sent_at"),
                reminder_1d_sent_at=record.get("reminder_1d_sent_at"),
                grace_notice_sent_at=record.get("grace_notice_sent_at"),
                suspension_notice_sent_at=record.get("suspension_notice_sent_at"),
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _subscription_dict(row)

    async def update_subscription(self, subscription_id: str, fields: dict) -> dict:
        async with self._session_factory() as session:
            row = await session.get(BillingSubscription, subscription_id)
            if row is None:
                raise BillingNotFoundError(subscription_id)
            self._apply(row, fields, _SUBSCRIPTION_COLUMNS)
            row.updated_at = _now()
            await session.commit()
            await session.refresh(row)
            return _subscription_dict(row)

    async def get_subscription(self, subscription_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            row = await session.get(BillingSubscription, subscription_id)
            return _subscription_dict(row) if row else None

    async def get_latest_subscription_for_account(self, account_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(BillingSubscription)
                .where(BillingSubscription.account_id == account_id)
                .order_by(
                    BillingSubscription.created_at.desc(),
                    BillingSubscription.subscription_id.desc(),
                )
                .limit(1)
            )
            row = result.scalar_one_or_none()
            return _subscription_dict(row) if row else None

    async def get_latest_subscription_for_client(self, client_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(BillingSubscription)
                .where(BillingSubscription.client_id == client_id)
                .order_by(
                    BillingSubscription.created_at.desc(),
                    BillingSubscription.subscription_id.desc(),
                )
                .limit(1)
            )
            row = result.scalar_one_or_none()
            return _subscription_dict(row) if row else None

    async def list_subscriptions(self) -> list[dict]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(BillingSubscription).order_by(
                    BillingSubscription.created_at.desc(),
                    BillingSubscription.subscription_id.desc(),
                )
            )
            return [_subscription_dict(row) for row in result.scalars().all()]

    async def create_payment(self, record: dict) -> dict:
        async with self._session_factory() as session:
            row = BillingPayment(
                payment_id=record["payment_id"],
                subscription_id=record["subscription_id"],
                account_id=record["account_id"],
                client_id=record.get("client_id"),
                plan_id=record["plan_id"],
                amount_myr=record["amount_myr"],
                method=record["method"],
                reference=record.get("reference") or "",
                notes=record.get("notes") or "",
                proof_path=record["proof_path"],
                proof_file_name=record.get("proof_file_name") or "",
                proof_content_type=record.get("proof_content_type") or "",
                proof_size=record.get("proof_size") or 0,
                status=record.get("status") or "pending_review",
                reviewed_at=record.get("reviewed_at"),
                reviewed_by=record.get("reviewed_by") or "",
                rejection_reason=record.get("rejection_reason") or "",
                period_start=record.get("period_start"),
                period_end=record.get("period_end"),
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)
            return _payment_dict(row)

    async def update_payment(self, payment_id: str, fields: dict) -> dict:
        async with self._session_factory() as session:
            row = await session.get(BillingPayment, payment_id)
            if row is None:
                raise BillingNotFoundError(payment_id)
            self._apply(row, fields, _PAYMENT_COLUMNS)
            await session.commit()
            await session.refresh(row)
            return _payment_dict(row)

    async def get_payment(self, payment_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            row = await session.get(BillingPayment, payment_id)
            return _payment_dict(row) if row else None

    async def list_payments(
        self,
        *,
        subscription_id: Optional[str] = None,
        client_id: Optional[str] = None,
        account_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        async with self._session_factory() as session:
            query = select(BillingPayment)
            if subscription_id:
                query = query.where(BillingPayment.subscription_id == subscription_id)
            if client_id:
                query = query.where(BillingPayment.client_id == client_id)
            if account_id:
                query = query.where(BillingPayment.account_id == account_id)
            if status:
                query = query.where(BillingPayment.status == status)
            query = query.order_by(
                BillingPayment.submitted_at.desc(), BillingPayment.payment_id.desc()
            ).limit(limit)
            result = await session.execute(query)
            return [_payment_dict(row) for row in result.scalars().all()]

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
        async with self._session_factory() as session:
            session.add(
                BillingEvent(
                    subscription_id=subscription_id,
                    payment_id=payment_id,
                    actor_type=actor_type,
                    actor_id=actor_id or "",
                    action=action,
                    details=dict(details or {}),
                )
            )
            await session.commit()

    async def list_events(self, subscription_id: str, limit: int = 100) -> list[dict]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(BillingEvent)
                .where(BillingEvent.subscription_id == subscription_id)
                .order_by(BillingEvent.at.desc(), BillingEvent.id.desc())
                .limit(limit)
            )
            rows = result.scalars().all()
            return [
                {
                    "id": row.id,
                    "subscription_id": row.subscription_id,
                    "payment_id": row.payment_id,
                    "at": _aware(row.at),
                    "actor_type": row.actor_type,
                    "actor_id": row.actor_id or "",
                    "action": row.action,
                    "details": dict(row.details or {}),
                }
                for row in rows
            ]
