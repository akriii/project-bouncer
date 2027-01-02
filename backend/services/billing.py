"""Manual subscription billing service (Step 5).

Lifecycle overview
------------------
1. A signed-in account creates a checkout with client details (``pending_payment``).
2. The account uploads a payment proof for DuitNow QR or bank transfer
   (``pending_review``).
3. An admin approves or rejects the payment.
4. After approval the account clicks **Create workspace**; the tenant is
   provisioned and the one-time plaintext secret is returned only by that call
   (``active`` for 30 days).
5. Renewals submit another proof against the existing workspace. Approval
   extends the period by 30 days and reactivates a suspended client.
6. A scheduler sends 3-day/1-day reminders, enters a 3-day grace period after
   ``current_period_end``, and auto-suspends the tenant after ``grace_ends_at``.
"""

from __future__ import annotations

import logging
import math
import re
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from core import config as cfg
from core import plans
from core.origins import normalize_allowed_origins
from core.schemas import CLIENT_ID_PATTERN
from core.time_utils import parse_start_time
from repositories.base import TenantExistsError, TenantNotFoundError
from repositories.billing_base import BillingRepository
from services import email as email_service
from services import payment_storage as storage_mod
from services.tenant_service import TenantService

logger = logging.getLogger("uvicorn.error")

SUBSCRIPTION_PENDING_PAYMENT = "pending_payment"
SUBSCRIPTION_PENDING_REVIEW = "pending_review"
SUBSCRIPTION_APPROVED = "approved"
SUBSCRIPTION_ACTIVE = "active"
SUBSCRIPTION_GRACE = "grace"
SUBSCRIPTION_SUSPENDED = "suspended"
SUBSCRIPTION_REJECTED = "rejected"
SUBSCRIPTION_RESTRICTED = {SUBSCRIPTION_ACTIVE, SUBSCRIPTION_GRACE, SUBSCRIPTION_SUSPENDED}

PAYMENT_PENDING_REVIEW = "pending_review"
PAYMENT_APPROVED = "approved"
PAYMENT_REJECTED = "rejected"

_EXTENSION_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_ALLOWED_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}


class BillingError(RuntimeError):
    """Domain error mapped to an HTTP response by routers."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    try:
        text = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        return None


def _iso(value) -> str:
    dt = _aware(value)
    return dt.isoformat() if dt else ""


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def _safe_path_segment(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", value or "account")[:64] or "account"


def _safe_filename(file_name: str, fallback_ext: str) -> str:
    name = (file_name or "").replace("\\", "/").split("/")[-1].strip()
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    if not name:
        name = f"payment-proof{fallback_ext}"
    return name[:200]


def _matches_proof_signature(content_type: str, data: bytes) -> bool:
    if content_type == "application/pdf":
        return data.startswith(b"%PDF")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return data[:2] == b"\xff\xd8"
    if content_type == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def _validate_proof_file(file_name: str, content_type: str, data: bytes) -> tuple[str, str, str]:
    if not data:
        raise BillingError(422, "Payment proof file is required")
    if len(data) > cfg.PAYMENT_PROOF_MAX_BYTES:
        max_mb = max(1, cfg.PAYMENT_PROOF_MAX_BYTES // (1024 * 1024))
        raise BillingError(413, f"Payment proof file is too large (maximum {max_mb} MB)")

    declared = (content_type or "").split(";")[0].strip().lower()
    ext = Path(file_name or "").suffix.lower()
    resolved = declared if declared in _ALLOWED_TYPES else _EXTENSION_TYPES.get(ext)
    if resolved not in _ALLOWED_TYPES:
        raise BillingError(422, "Payment proof must be a PDF, PNG, JPEG, or WebP file")
    if not _matches_proof_signature(resolved, data):
        raise BillingError(422, "Payment proof file does not match its file type")

    canonical_ext = _ALLOWED_TYPES[resolved]
    return resolved, canonical_ext, _safe_filename(file_name, canonical_ext)


def _validate_http_url(value: str, label: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise BillingError(422, f"{label} must be an absolute http(s) URL")
    return value


def normalize_client_details(details: dict) -> dict:
    """Validate and normalise the client details collected before payment."""
    if not isinstance(details, dict):
        raise BillingError(422, "Client details are required")

    organization_name = str(details.get("organization_name") or "").strip()
    if len(organization_name) < 2:
        raise BillingError(422, "Organization name is required (at least 2 characters)")
    if len(organization_name) > 120:
        raise BillingError(422, "Organization name must be 120 characters or fewer")

    client_id = str(details.get("client_id") or "").strip()
    if not re.fullmatch(CLIENT_ID_PATTERN, client_id):
        raise BillingError(
            422,
            "client_id must be 3 to 64 characters and use only letters, numbers, hyphens, or underscores",
        )

    contact_name = str(details.get("contact_name") or "").strip()
    if len(contact_name) > 120:
        raise BillingError(422, "Contact name must be 120 characters or fewer")
    phone = str(details.get("phone") or "").strip()
    if len(phone) > 40:
        raise BillingError(422, "Phone number must be 40 characters or fewer")

    website = str(details.get("website") or "").strip()
    if website:
        if len(website) > 255:
            raise BillingError(422, "Website must be 255 characters or fewer")
        _validate_http_url(website, "website")

    redirect_url = str(details.get("redirect_url") or "").strip()
    if redirect_url:
        if len(redirect_url) > 2048:
            raise BillingError(422, "redirect_url must be 2048 characters or fewer")
        _validate_http_url(redirect_url, "redirect_url")

    allowed_origins_raw = str(details.get("allowed_origins") or "").strip()
    try:
        allowed_origins = normalize_allowed_origins(allowed_origins_raw)
    except ValueError as exc:
        raise BillingError(422, str(exc)) from exc

    start_time_raw = details.get("start_time")
    start_time = ""
    if start_time_raw not in (None, ""):
        candidate = str(start_time_raw).strip()
        try:
            parse_start_time(candidate)
        except Exception as exc:
            raise BillingError(422, "start_time must be an ISO-8601 timestamp or unix timestamp") from exc
        start_time = candidate

    auto_start = details.get("auto_start")
    if isinstance(auto_start, str):
        auto_start = auto_start.strip().lower() in ("1", "true", "yes", "on")
    else:
        auto_start = bool(auto_start)

    try:
        process_rate = float(details.get("process_rate", 20.0))
    except (TypeError, ValueError) as exc:
        raise BillingError(422, "process_rate must be a number") from exc
    if process_rate <= 0 or process_rate > 10_000:
        raise BillingError(422, "process_rate must be between 0 and 10000")

    try:
        pre_auth_window_hours = int(details.get("pre_auth_window_hours", 48))
    except (TypeError, ValueError) as exc:
        raise BillingError(422, "pre_auth_window_hours must be an integer") from exc
    if pre_auth_window_hours < 1 or pre_auth_window_hours > 120:
        raise BillingError(422, "pre_auth_window_hours must be between 1 and 120")

    return {
        "organization_name": organization_name,
        "client_id": client_id,
        "contact_name": contact_name,
        "phone": phone,
        "website": website,
        "redirect_url": redirect_url,
        "allowed_origins": allowed_origins,
        "start_time": start_time,
        "auto_start": auto_start,
        "process_rate": process_rate,
        "pre_auth_window_hours": pre_auth_window_hours,
    }


class BillingService:
    def __init__(
        self,
        repository: BillingRepository,
        tenant_service: TenantService,
        *,
        storage: Optional[storage_mod.ProofStorage] = None,
        email_sender: Optional[email_service.EmailSender] = None,
        now_fn=None,
    ):
        self.repository = repository
        self.tenant_service = tenant_service
        self.storage = storage or storage_mod.build_proof_storage()
        self.email_sender = email_sender or email_service.ResendEmailSender()
        self._now_fn = now_fn or _utcnow

    def _now(self) -> datetime:
        return _aware(self._now_fn()) or _utcnow()

    # ----------------------------------------------------------- serializers
    @staticmethod
    def payment_instructions() -> dict:
        return {
            "currency": plans.CURRENCY,
            "billing_cycle": plans.BILLING_CYCLE,
            "methods": list(plans.PAYMENT_METHODS),
            "duitnow_qr_url": cfg.PAYMENT_DUITNOW_QR_URL,
            "duitnow_id": cfg.PAYMENT_DUITNOW_ID,
            "bank_name": cfg.PAYMENT_BANK_NAME,
            "bank_account_name": cfg.PAYMENT_BANK_ACCOUNT_NAME,
            "bank_account_number": cfg.PAYMENT_BANK_ACCOUNT_NUMBER,
            "support_email": cfg.PAYMENT_SUPPORT_EMAIL or cfg.EMAIL_FROM,
            "grace_days": plans.GRACE_DAYS,
            "period_days": plans.PERIOD_DAYS,
        }

    @staticmethod
    def _plan_name(plan_id: str) -> str:
        plan = plans.PLAN_CATALOG.get(plan_id)
        return plan["name"] if plan else plan_id

    def serialize_subscription(self, sub: dict, *, now: Optional[datetime] = None) -> dict:
        now = _aware(now) or self._now()
        plan = plans.PLAN_CATALOG.get(sub.get("plan_id"))
        period_end = _aware(sub.get("current_period_end"))
        status = sub.get("status")
        days_remaining = None
        if period_end and status in (SUBSCRIPTION_ACTIVE, SUBSCRIPTION_GRACE):
            delta = (period_end - now).total_seconds()
            days_remaining = 0 if delta <= 0 else math.ceil(delta / 86400)
        return {
            "subscription_id": sub["subscription_id"],
            "account_id": sub.get("account_id", ""),
            "account_email": sub.get("account_email", ""),
            "plan_id": sub.get("plan_id"),
            "plan": plans.serialize_plan(plan) if plan else None,
            "client_id": sub.get("client_id"),
            "status": status,
            "billing_cycle": sub.get("billing_cycle") or plans.BILLING_CYCLE,
            "amount_myr": float(sub.get("amount_myr") or 0),
            "amount_usd_estimate": float(sub.get("amount_usd_estimate") or 0),
            "currency": plans.CURRENCY,
            "details": dict(sub.get("details") or {}),
            "current_period_start": _iso(sub.get("current_period_start")),
            "current_period_end": _iso(period_end),
            "grace_ends_at": _iso(sub.get("grace_ends_at")),
            "days_remaining": days_remaining,
            "created_at": _iso(sub.get("created_at")),
            "updated_at": _iso(sub.get("updated_at")),
            "workspace_ready": bool(sub.get("client_id")),
        }

    def serialize_payment(self, payment: dict) -> dict:
        return {
            "payment_id": payment["payment_id"],
            "subscription_id": payment["subscription_id"],
            "account_id": payment.get("account_id", ""),
            "client_id": payment.get("client_id"),
            "plan_id": payment.get("plan_id"),
            "plan_name": self._plan_name(payment.get("plan_id") or ""),
            "amount_myr": float(payment.get("amount_myr") or 0),
            "currency": plans.CURRENCY,
            "method": payment.get("method"),
            "reference": payment.get("reference") or "",
            "notes": payment.get("notes") or "",
            "proof_file_name": payment.get("proof_file_name") or "",
            "proof_content_type": payment.get("proof_content_type") or "",
            "proof_size": int(payment.get("proof_size") or 0),
            "has_proof": bool(payment.get("proof_path")),
            "status": payment.get("status"),
            "submitted_at": _iso(payment.get("submitted_at")),
            "reviewed_at": _iso(payment.get("reviewed_at")),
            "reviewed_by": payment.get("reviewed_by") or "",
            "rejection_reason": payment.get("rejection_reason") or "",
            "period_start": _iso(payment.get("period_start")),
            "period_end": _iso(payment.get("period_end")),
        }

    def serialize_event(self, event: dict) -> dict:
        return {
            "id": event.get("id"),
            "subscription_id": event.get("subscription_id"),
            "payment_id": event.get("payment_id"),
            "at": _iso(event.get("at")),
            "actor_type": event.get("actor_type", ""),
            "actor_id": event.get("actor_id", ""),
            "action": event.get("action", ""),
            "details": dict(event.get("details") or {}),
        }

    # -------------------------------------------------------------- internals
    async def _event(
        self,
        subscription_id: str,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        details: Optional[dict] = None,
        payment_id: Optional[str] = None,
    ) -> None:
        try:
            await self.repository.add_event(
                subscription_id,
                payment_id=payment_id,
                actor_type=actor_type,
                actor_id=actor_id or "",
                action=action,
                details=details or {},
            )
        except Exception as exc:
            logger.warning("Failed to record billing event %s: %s", action, exc)

    async def _send_email(self, sender_func, **kwargs) -> bool:
        try:
            return await sender_func(self.email_sender, **kwargs)
        except Exception as exc:
            logger.error("Billing email failed: %s", exc)
            return False

    async def _ensure_client_id_available(
        self, client_id: str, *, ignore_subscription_id: Optional[str] = None
    ) -> None:
        lowered = client_id.lower()
        existing_config = await self.tenant_service.get_config(client_id)
        if existing_config is not None:
            raise BillingError(409, f"Client ID '{client_id}' is already taken")
        subscriptions = await self.repository.list_subscriptions()
        for sub in subscriptions:
            if ignore_subscription_id and sub["subscription_id"] == ignore_subscription_id:
                continue
            if sub.get("client_id") and str(sub["client_id"]).lower() == lowered:
                raise BillingError(409, f"Client ID '{client_id}' is already taken")
            if sub.get("client_id") is None and sub.get("status") in (
                SUBSCRIPTION_PENDING_PAYMENT,
                SUBSCRIPTION_PENDING_REVIEW,
                SUBSCRIPTION_APPROVED,
            ):
                reserved = str((sub.get("details") or {}).get("client_id") or "").lower()
                if reserved == lowered:
                    raise BillingError(409, f"Client ID '{client_id}' is already reserved")

    async def _require_owned_subscription(
        self,
        *,
        account_id: Optional[str],
        subscription_id: Optional[str],
        client_id: Optional[str] = None,
    ) -> dict:
        if subscription_id:
            sub = await self.repository.get_subscription(subscription_id)
            if sub is None:
                raise BillingError(404, "Subscription not found")
            if account_id is not None and sub.get("account_id") != account_id:
                raise BillingError(404, "Subscription not found")
            if client_id is not None and sub.get("client_id") != client_id:
                raise BillingError(403, "Subscription does not belong to this workspace")
            return sub
        if client_id is not None:
            sub = await self.repository.get_latest_subscription_for_client(client_id)
            if sub is None:
                raise BillingError(404, "No subscription found for this workspace")
            return sub
        if account_id is not None:
            sub = await self.repository.get_latest_subscription_for_account(account_id)
            if sub is None:
                raise BillingError(404, "No subscription found for this account")
            return sub
        raise BillingError(401, "Authentication required")

    # ------------------------------------------------------------- checkout
    async def create_checkout(
        self,
        *,
        account_id: str,
        account_email: str,
        plan_id: str,
        details: dict,
    ) -> dict:
        if not account_id:
            raise BillingError(401, "Authentication required")
        try:
            plan = plans.get_plan(plan_id)
        except plans.UnknownPlanError as exc:
            raise BillingError(422, f"Unknown plan: {plan_id}") from exc
        normalized = normalize_client_details(details)
        existing = await self.repository.get_latest_subscription_for_account(account_id)

        if existing is not None:
            if existing.get("client_id"):
                raise BillingError(
                    409,
                    "This account already has a workspace subscription. Renew it from the Subscription page or contact support.",
                )
            if existing.get("status") == SUBSCRIPTION_PENDING_REVIEW:
                raise BillingError(409, "A payment proof is already awaiting review")
            if existing.get("status") == SUBSCRIPTION_APPROVED:
                raise BillingError(
                    409, "Your payment is already approved. Create your workspace from onboarding."
                )

            await self._ensure_client_id_available(
                normalized["client_id"], ignore_subscription_id=existing["subscription_id"]
            )
            updated = await self.repository.update_subscription(
                existing["subscription_id"],
                {
                    "account_email": account_email or existing.get("account_email") or "",
                    "plan_id": plan["id"],
                    "amount_myr": plan["price_myr"],
                    "amount_usd_estimate": plan["usd_estimate"],
                    "details": normalized,
                    "status": SUBSCRIPTION_PENDING_PAYMENT,
                },
            )
            await self._event(
                updated["subscription_id"],
                actor_type="account",
                actor_id=account_id,
                action="subscription.updated",
                details={"plan_id": plan["id"], "client_id": normalized["client_id"]},
            )
            return {
                "subscription": self.serialize_subscription(updated),
                "payment_instructions": self.payment_instructions(),
            }

        await self._ensure_client_id_available(normalized["client_id"])
        record = {
            "subscription_id": _new_id("sub"),
            "account_id": account_id,
            "account_email": account_email or "",
            "plan_id": plan["id"],
            "client_id": None,
            "status": SUBSCRIPTION_PENDING_PAYMENT,
            "billing_cycle": plans.BILLING_CYCLE,
            "amount_myr": plan["price_myr"],
            "amount_usd_estimate": plan["usd_estimate"],
            "details": normalized,
        }
        created = await self.repository.create_subscription(record)
        await self._event(
            created["subscription_id"],
            actor_type="account",
            actor_id=account_id,
            action="subscription.created",
            details={"plan_id": plan["id"], "client_id": normalized["client_id"]},
        )
        return {
            "subscription": self.serialize_subscription(created),
            "payment_instructions": self.payment_instructions(),
        }

    async def get_subscription_for_account(
        self, account_id: str, *, subscription_id: Optional[str] = None
    ) -> dict:
        if subscription_id:
            sub = await self.repository.get_subscription(subscription_id)
            if sub is None or sub.get("account_id") != account_id:
                raise BillingError(404, "Subscription not found")
        else:
            sub = await self.repository.get_latest_subscription_for_account(account_id)
        if sub is None:
            return {
                "subscription": None,
                "payments": [],
                "pending_payment": False,
                "payment_instructions": self.payment_instructions(),
            }
        payments = await self.repository.list_payments(subscription_id=sub["subscription_id"])
        return {
            "subscription": self.serialize_subscription(sub),
            "payments": [self.serialize_payment(p) for p in payments],
            "pending_payment": any(
                p.get("status") == PAYMENT_PENDING_REVIEW for p in payments
            ),
            "payment_instructions": self.payment_instructions(),
        }

    async def get_client_subscription(self, client_id: str) -> dict:
        sub = await self.repository.get_latest_subscription_for_client(client_id)
        if sub is None:
            return {
                "subscription": None,
                "payments": [],
                "pending_payment": False,
                "payment_instructions": self.payment_instructions(),
            }
        payments = await self.repository.list_payments(subscription_id=sub["subscription_id"])
        return {
            "subscription": self.serialize_subscription(sub),
            "payments": [self.serialize_payment(p) for p in payments],
            "pending_payment": any(
                p.get("status") == PAYMENT_PENDING_REVIEW for p in payments
            ),
            "payment_instructions": self.payment_instructions(),
        }

    async def get_client_payments(self, client_id: str) -> list[dict]:
        sub = await self.repository.get_latest_subscription_for_client(client_id)
        if sub is None:
            return []
        payments = await self.repository.list_payments(subscription_id=sub["subscription_id"])
        return [self.serialize_payment(p) for p in payments]

    # ---------------------------------------------------------- payment proof
    async def submit_payment_proof(
        self,
        *,
        account_id: Optional[str] = None,
        client_id: Optional[str] = None,
        subscription_id: Optional[str] = None,
        method: str,
        reference: str,
        notes: str,
        file_name: str,
        content_type: str,
        data: bytes,
    ) -> dict:
        method_clean = (method or "").strip().lower()
        if method_clean not in plans.PAYMENT_METHODS:
            raise BillingError(422, "Payment method must be duitnow_qr or bank_transfer")
        reference_clean = (reference or "").strip()
        if len(reference_clean) > 255:
            raise BillingError(422, "Payment reference must be 255 characters or fewer")
        notes_clean = (notes or "").strip()
        if len(notes_clean) > 1000:
            raise BillingError(422, "Payment notes must be 1000 characters or fewer")

        sub = await self._require_owned_subscription(
            account_id=account_id, subscription_id=subscription_id, client_id=client_id
        )

        is_renewal = bool(sub.get("client_id"))
        status = sub.get("status")
        if is_renewal:
            if status not in SUBSCRIPTION_RESTRICTED:
                raise BillingError(409, "This subscription cannot accept a renewal payment right now")
        else:
            if status == SUBSCRIPTION_APPROVED:
                raise BillingError(409, "Payment is already approved. Create your workspace.")
            if status == SUBSCRIPTION_PENDING_REVIEW:
                raise BillingError(409, "A payment proof is already awaiting review")
            if status not in (SUBSCRIPTION_PENDING_PAYMENT, SUBSCRIPTION_REJECTED):
                raise BillingError(409, "This subscription cannot accept a payment right now")

        pending = await self.repository.list_payments(
            subscription_id=sub["subscription_id"], status=PAYMENT_PENDING_REVIEW, limit=10
        )
        if pending:
            detail = (
                "A renewal payment is already awaiting review"
                if is_renewal
                else "A payment proof is already awaiting review"
            )
            raise BillingError(409, detail)

        clean_type, ext, safe_name = _validate_proof_file(file_name, content_type, data)
        payment_id = _new_id("pay")
        proof_path = (
            f"{_safe_path_segment(sub['account_id'])}/{sub['subscription_id']}/{payment_id}{ext}"
        )

        try:
            saved_path = await self.storage.save(proof_path, data, clean_type)
        except storage_mod.ProofStorageUnavailable as exc:
            raise BillingError(503, str(exc)) from exc
        except storage_mod.ProofStorageError as exc:
            raise BillingError(503, str(exc)) from exc

        payment_record = {
            "payment_id": payment_id,
            "subscription_id": sub["subscription_id"],
            "account_id": sub["account_id"],
            "client_id": sub.get("client_id"),
            "plan_id": sub["plan_id"],
            "amount_myr": sub["amount_myr"],
            "method": method_clean,
            "reference": reference_clean,
            "notes": notes_clean,
            "proof_path": saved_path or proof_path,
            "proof_file_name": safe_name,
            "proof_content_type": clean_type,
            "proof_size": len(data),
            "status": PAYMENT_PENDING_REVIEW,
        }
        payment = await self.repository.create_payment(payment_record)

        if not is_renewal:
            sub = await self.repository.update_subscription(
                sub["subscription_id"], {"status": SUBSCRIPTION_PENDING_REVIEW}
            )

        actor_type = "client" if client_id is not None else "account"
        actor_id = client_id if client_id is not None else (account_id or "")
        await self._event(
            sub["subscription_id"],
            payment_id=payment_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action="payment.submitted",
            details={
                "method": method_clean,
                "plan_id": sub["plan_id"],
                "is_renewal": is_renewal,
            },
        )
        if sub.get("account_email"):
            await self._send_email(
                email_service.send_payment_received,
                to=sub["account_email"],
                plan_name=self._plan_name(sub["plan_id"]),
                amount_myr=sub["amount_myr"],
            )
        return {
            "payment": self.serialize_payment(payment),
            "subscription": self.serialize_subscription(sub),
            "payment_instructions": self.payment_instructions(),
        }

    # ------------------------------------------------------------- workspace
    async def create_workspace(self, account_id: str, subscription_id: str) -> dict:
        sub = await self.repository.get_subscription(subscription_id)
        if sub is None or sub.get("account_id") != account_id:
            raise BillingError(404, "Subscription not found")
        if sub.get("client_id"):
            raise BillingError(409, "Workspace has already been created for this subscription")
        if sub.get("status") != SUBSCRIPTION_APPROVED:
            raise BillingError(409, "Payment must be approved before creating the workspace")

        details = dict(sub.get("details") or {})
        client_id = str(details.get("client_id") or "").strip()
        organization_name = str(details.get("organization_name") or "").strip()
        try:
            tiers = plans.plan_tiers(sub["plan_id"])
        except plans.UnknownPlanError as exc:
            raise BillingError(422, "Subscription plan is no longer valid") from exc

        drop = {
            "redirect_url": details.get("redirect_url") or "",
            "allowed_origins": details.get("allowed_origins") or "",
            "start_time": details.get("start_time") or None,
            "auto_start": bool(details.get("auto_start")),
            "process_rate": details.get("process_rate", 20.0),
            "pre_auth_window_hours": details.get("pre_auth_window_hours", 48),
        }
        try:
            created = await self.tenant_service.create_client(
                client_id=client_id,
                name=organization_name,
                tiers=tiers,
                drop=drop,
                actor_type="client",
                actor_id=account_id,
            )
        except TenantExistsError as exc:
            raise BillingError(409, f"Client ID '{client_id}' is already taken") from exc
        except ValueError as exc:
            raise BillingError(422, str(exc)) from exc

        now = self._now()
        period_end = now + timedelta(days=plans.PERIOD_DAYS)
        grace_ends = period_end + timedelta(days=plans.GRACE_DAYS)
        updated = await self.repository.update_subscription(
            subscription_id,
            {
                "client_id": client_id,
                "status": SUBSCRIPTION_ACTIVE,
                "current_period_start": now,
                "current_period_end": period_end,
                "grace_ends_at": grace_ends,
                "reminder_3d_sent_at": None,
                "reminder_1d_sent_at": None,
                "grace_notice_sent_at": None,
                "suspension_notice_sent_at": None,
            },
        )

        # Attach the new client id to every payment on this subscription so
        # client-facing payment history includes the initial onboarding payment.
        payments = await self.repository.list_payments(subscription_id=subscription_id, limit=500)
        for payment in payments:
            if payment.get("client_id") == client_id:
                continue
            fields: dict = {"client_id": client_id}
            if payment.get("status") == PAYMENT_APPROVED and not payment.get("period_start"):
                fields["period_start"] = now
                fields["period_end"] = period_end
            await self.repository.update_payment(payment["payment_id"], fields)

        await self._event(
            subscription_id,
            actor_type="account",
            actor_id=account_id,
            action="workspace.created",
            details={"client_id": client_id, "plan_id": sub["plan_id"]},
        )

        return {
            "subscription": self.serialize_subscription(updated),
            "client_id": client_id,
            "secret_key": created.get("secret_key", ""),
            "login": {
                "client_id": client_id,
                "secret_key": created.get("secret_key", ""),
            },
        }

    # ---------------------------------------------------------------- admin
    async def approve_payment(
        self, payment_id: str, *, admin_id: str, notes: str = ""
    ) -> dict:
        payment = await self.repository.get_payment(payment_id)
        if payment is None:
            raise BillingError(404, "Payment not found")
        if payment.get("status") != PAYMENT_PENDING_REVIEW:
            status_label = str(payment.get("status") or "").replace("_", " ")
            raise BillingError(409, f"Payment is already {status_label}")
        sub = await self.repository.get_subscription(payment["subscription_id"])
        if sub is None:
            raise BillingError(404, "Subscription not found")

        now = self._now()
        plan_name = self._plan_name(sub["plan_id"])
        payment_fields = {
            "status": PAYMENT_APPROVED,
            "reviewed_at": now,
            "reviewed_by": admin_id or "admin",
        }

        if not sub.get("client_id"):
            if sub.get("status") != SUBSCRIPTION_PENDING_REVIEW:
                raise BillingError(409, "Subscription is not awaiting payment review")
            updated_payment = await self.repository.update_payment(payment_id, payment_fields)
            updated_sub = await self.repository.update_subscription(
                sub["subscription_id"], {"status": SUBSCRIPTION_APPROVED}
            )
            await self._event(
                sub["subscription_id"],
                payment_id=payment_id,
                actor_type="admin",
                actor_id=admin_id,
                action="payment.approved",
                details={"notes": notes or ""},
            )
            if updated_sub.get("account_email"):
                await self._send_email(
                    email_service.send_payment_approved_workspace,
                    to=updated_sub["account_email"],
                    plan_name=plan_name,
                    subscription_id=sub["subscription_id"],
                )
            return {
                "payment": self.serialize_payment(updated_payment),
                "subscription": self.serialize_subscription(updated_sub),
                "renewed": False,
            }

        existing_end = _aware(sub.get("current_period_end"))
        period_start = existing_end if existing_end and existing_end > now else now
        period_end = period_start + timedelta(days=plans.PERIOD_DAYS)
        grace_ends = period_end + timedelta(days=plans.GRACE_DAYS)
        payment_fields.update({"period_start": period_start, "period_end": period_end})

        updated_payment = await self.repository.update_payment(payment_id, payment_fields)
        updated_sub = await self.repository.update_subscription(
            sub["subscription_id"],
            {
                "status": SUBSCRIPTION_ACTIVE,
                "current_period_start": period_start,
                "current_period_end": period_end,
                "grace_ends_at": grace_ends,
                "reminder_3d_sent_at": None,
                "reminder_1d_sent_at": None,
                "grace_notice_sent_at": None,
                "suspension_notice_sent_at": None,
            },
        )

        client_id = updated_sub.get("client_id")
        if client_id:
            try:
                await self.tenant_service.update_profile(
                    client_id,
                    status="active",
                    actor_type="admin",
                    actor_id=admin_id,
                )
            except TenantNotFoundError:
                logger.warning("Renewal approved for missing workspace %s", client_id)

        await self._event(
            sub["subscription_id"],
            payment_id=payment_id,
            actor_type="admin",
            actor_id=admin_id,
            action="payment.approved",
            details={"notes": notes or "", "period_end": _iso(period_end), "renewal": True},
        )
        await self._event(
            sub["subscription_id"],
            payment_id=payment_id,
            actor_type="admin",
            actor_id=admin_id,
            action="subscription.renewed",
            details={"period_start": _iso(period_start), "period_end": _iso(period_end)},
        )
        if updated_sub.get("account_email"):
            await self._send_email(
                email_service.send_renewal_approved,
                to=updated_sub["account_email"],
                plan_name=plan_name,
                period_end=period_end,
            )
        return {
            "payment": self.serialize_payment(updated_payment),
            "subscription": self.serialize_subscription(updated_sub),
            "renewed": True,
        }

    async def reject_payment(
        self, payment_id: str, *, admin_id: str, reason: str
    ) -> dict:
        reason_clean = (reason or "").strip()
        if len(reason_clean) < 2:
            raise BillingError(422, "A rejection reason is required")
        if len(reason_clean) > 1000:
            raise BillingError(422, "Rejection reason must be 1000 characters or fewer")

        payment = await self.repository.get_payment(payment_id)
        if payment is None:
            raise BillingError(404, "Payment not found")
        if payment.get("status") != PAYMENT_PENDING_REVIEW:
            status_label = str(payment.get("status") or "").replace("_", " ")
            raise BillingError(409, f"Payment is already {status_label}")
        sub = await self.repository.get_subscription(payment["subscription_id"])
        if sub is None:
            raise BillingError(404, "Subscription not found")

        now = self._now()
        updated_payment = await self.repository.update_payment(
            payment_id,
            {
                "status": PAYMENT_REJECTED,
                "reviewed_at": now,
                "reviewed_by": admin_id or "admin",
                "rejection_reason": reason_clean,
            },
        )
        updated_sub = sub
        if not sub.get("client_id") and sub.get("status") == SUBSCRIPTION_PENDING_REVIEW:
            updated_sub = await self.repository.update_subscription(
                sub["subscription_id"], {"status": SUBSCRIPTION_REJECTED}
            )
        await self._event(
            sub["subscription_id"],
            payment_id=payment_id,
            actor_type="admin",
            actor_id=admin_id,
            action="payment.rejected",
            details={"reason": reason_clean},
        )
        if updated_sub.get("account_email"):
            await self._send_email(
                email_service.send_payment_rejected,
                to=updated_sub["account_email"],
                plan_name=self._plan_name(sub["plan_id"]),
                reason=reason_clean,
                subscription_id=sub["subscription_id"],
            )
        return {
            "payment": self.serialize_payment(updated_payment),
            "subscription": self.serialize_subscription(updated_sub),
        }

    async def get_payment_proof(self, payment_id: str) -> tuple[bytes, str, str]:
        payment = await self.repository.get_payment(payment_id)
        if payment is None:
            raise BillingError(404, "Payment not found")
        proof_path = payment.get("proof_path")
        if not proof_path:
            raise BillingError(404, "Payment proof file not found")
        try:
            data = await self.storage.read(proof_path)
        except storage_mod.ProofNotFoundError as exc:
            raise BillingError(404, "Payment proof file not found") from exc
        except storage_mod.ProofStorageError as exc:
            raise BillingError(503, str(exc)) from exc
        return (
            data,
            payment.get("proof_content_type") or "application/octet-stream",
            payment.get("proof_file_name") or "payment-proof",
        )

    async def get_payment_proof_url(self, payment_id: str) -> dict:
        payment = await self.repository.get_payment(payment_id)
        if payment is None:
            raise BillingError(404, "Payment not found")
        proof_path = payment.get("proof_path")
        if not proof_path:
            raise BillingError(404, "Payment proof file not found")
        try:
            url = await self.storage.signed_url(
                proof_path, cfg.PAYMENT_PROOF_SIGNED_URL_TTL_SECONDS
            )
        except storage_mod.ProofStorageError as exc:
            raise BillingError(503, str(exc)) from exc
        if not url:
            raise BillingError(404, "Signed proof URL is not available in this storage backend")
        return {"url": url, "expires_in": cfg.PAYMENT_PROOF_SIGNED_URL_TTL_SECONDS}

    async def admin_list_payments(
        self, *, status: Optional[str] = None, limit: int = 200
    ) -> dict:
        if status and status not in (PAYMENT_PENDING_REVIEW, PAYMENT_APPROVED, PAYMENT_REJECTED):
            raise BillingError(422, "Invalid payment status filter")
        payments = await self.repository.list_payments(status=status, limit=limit)
        all_payments = payments if not status else await self.repository.list_payments(limit=1000)
        counts = {
            PAYMENT_PENDING_REVIEW: 0,
            PAYMENT_APPROVED: 0,
            PAYMENT_REJECTED: 0,
            "total": len(all_payments),
        }
        for item in all_payments:
            key = item.get("status")
            if key in counts:
                counts[key] += 1

        subscriptions = {
            s["subscription_id"]: s for s in await self.repository.list_subscriptions()
        }
        rows = []
        for payment in payments:
            sub = subscriptions.get(payment["subscription_id"]) or {}
            details = sub.get("details") or {}
            row = self.serialize_payment(payment)
            row.update(
                {
                    "account_email": sub.get("account_email", ""),
                    "organization_name": details.get("organization_name", ""),
                    "subscription_status": sub.get("status", ""),
                    "subscription_client_id": sub.get("client_id"),
                    "subscription_plan_id": sub.get("plan_id", payment.get("plan_id")),
                    "is_renewal": bool(sub.get("client_id")),
                }
            )
            rows.append(row)
        return {"payments": rows, "counts": counts}

    async def admin_list_subscriptions(self) -> dict:
        subscriptions = await self.repository.list_subscriptions()
        rows = []
        for sub in subscriptions:
            details = sub.get("details") or {}
            pending = await self.repository.list_payments(
                subscription_id=sub["subscription_id"],
                status=PAYMENT_PENDING_REVIEW,
                limit=1,
            )
            row = self.serialize_subscription(sub)
            row.update(
                {
                    "organization_name": details.get("organization_name", ""),
                    "contact_name": details.get("contact_name", ""),
                    "phone": details.get("phone", ""),
                    "website": details.get("website", ""),
                    "pending_payment": bool(pending),
                }
            )
            rows.append(row)
        return {"subscriptions": rows}

    async def admin_get_subscription(self, subscription_id: str) -> dict:
        sub = await self.repository.get_subscription(subscription_id)
        if sub is None:
            raise BillingError(404, "Subscription not found")
        payments = await self.repository.list_payments(subscription_id=subscription_id)
        events = await self.repository.list_events(subscription_id)
        client_detail = None
        if sub.get("client_id"):
            try:
                client_detail = await self.tenant_service.get_detail(sub["client_id"])
            except Exception:
                client_detail = None
        return {
            "subscription": self.serialize_subscription(sub),
            "payments": [self.serialize_payment(p) for p in payments],
            "events": [self.serialize_event(e) for e in events],
            "client": client_detail,
        }

    async def admin_change_plan(
        self, subscription_id: str, plan_id: str, *, admin_id: str
    ) -> dict:
        sub = await self.repository.get_subscription(subscription_id)
        if sub is None:
            raise BillingError(404, "Subscription not found")
        try:
            plan = plans.get_plan(plan_id)
        except plans.UnknownPlanError as exc:
            raise BillingError(422, f"Unknown plan: {plan_id}") from exc
        previous_plan = sub.get("plan_id")
        updated = await self.repository.update_subscription(
            subscription_id,
            {
                "plan_id": plan["id"],
                "amount_myr": plan["price_myr"],
                "amount_usd_estimate": plan["usd_estimate"],
            },
        )
        if sub.get("client_id"):
            try:
                await self.tenant_service.set_tiers(
                    sub["client_id"],
                    plans.plan_tiers(plan["id"]),
                    actor_type="admin",
                    actor_id=admin_id,
                )
            except TenantNotFoundError as exc:
                raise BillingError(404, "Linked workspace not found") from exc

        await self._event(
            subscription_id,
            actor_type="admin",
            actor_id=admin_id,
            action="subscription.plan_changed",
            details={
                "from": previous_plan,
                "to": plan["id"],
                "tiers": plans.plan_tiers(plan["id"]),
            },
        )
        if updated.get("account_email"):
            await self._send_email(
                email_service.send_plan_changed,
                to=updated["account_email"],
                plan_name=plan["name"],
                amount_myr=plan["price_myr"],
            )
        return {"subscription": self.serialize_subscription(updated)}

    async def admin_extend_subscription(
        self, subscription_id: str, *, days: int = 30, admin_id: str
    ) -> dict:
        if not isinstance(days, int) or days < 1 or days > 365:
            raise BillingError(422, "days must be an integer between 1 and 365")
        sub = await self.repository.get_subscription(subscription_id)
        if sub is None:
            raise BillingError(404, "Subscription not found")
        if not sub.get("client_id"):
            raise BillingError(409, "Subscription has no workspace yet")

        now = self._now()
        existing_end = _aware(sub.get("current_period_end"))
        period_start = _aware(sub.get("current_period_start")) or now
        base = existing_end if existing_end and existing_end > now else now
        new_end = base + timedelta(days=days)
        grace_ends = new_end + timedelta(days=plans.GRACE_DAYS)
        updated = await self.repository.update_subscription(
            subscription_id,
            {
                "status": SUBSCRIPTION_ACTIVE,
                "current_period_start": period_start,
                "current_period_end": new_end,
                "grace_ends_at": grace_ends,
                "reminder_3d_sent_at": None,
                "reminder_1d_sent_at": None,
                "grace_notice_sent_at": None,
                "suspension_notice_sent_at": None,
            },
        )
        try:
            await self.tenant_service.update_profile(
                sub["client_id"],
                status="active",
                actor_type="admin",
                actor_id=admin_id,
            )
        except TenantNotFoundError as exc:
            raise BillingError(404, "Linked workspace not found") from exc

        await self._event(
            subscription_id,
            actor_type="admin",
            actor_id=admin_id,
            action="subscription.extended",
            details={
                "days": days,
                "previous_period_end": _iso(existing_end),
                "new_period_end": _iso(new_end),
            },
        )
        if updated.get("account_email"):
            await self._send_email(
                email_service.send_extension_applied,
                to=updated["account_email"],
                plan_name=self._plan_name(updated["plan_id"]),
                period_end=new_end,
                days=days,
            )
        return {"subscription": self.serialize_subscription(updated)}

    # ------------------------------------------------------------ lifecycle
    async def _suspend_due(self, sub: dict, now: datetime, grace_ends) -> None:
        send_notice = not sub.get("suspension_notice_sent_at")
        updates = {"status": SUBSCRIPTION_SUSPENDED}
        if send_notice:
            updates["suspension_notice_sent_at"] = now
        if grace_ends and not sub.get("grace_ends_at"):
            updates["grace_ends_at"] = grace_ends
        await self.repository.update_subscription(sub["subscription_id"], updates)
        await self._event(
            sub["subscription_id"],
            actor_type="system",
            actor_id="billing",
            action="subscription.suspended",
            details={"grace_ends_at": _iso(grace_ends)},
        )
        client_id = sub.get("client_id")
        if client_id:
            try:
                await self.tenant_service.update_profile(
                    client_id,
                    status="suspended",
                    actor_type="system",
                    actor_id="billing",
                )
            except TenantNotFoundError:
                logger.warning("Suspending subscription for missing workspace %s", client_id)
        if send_notice and sub.get("account_email"):
            await self._send_email(
                email_service.send_suspension_notice,
                to=sub["account_email"],
                plan_name=self._plan_name(sub["plan_id"]),
                subscription_id=sub["subscription_id"],
            )

    async def process_lifecycle(self, now: Optional[datetime] = None) -> dict:
        """Send reminders, enter grace, and auto-suspend expired subscriptions."""
        now = _aware(now) or self._now()
        stats = {
            "reminder_3d": 0,
            "reminder_1d": 0,
            "entered_grace": 0,
            "suspended": 0,
        }
        subscriptions = await self.repository.list_subscriptions()
        for sub in subscriptions:
            status = sub.get("status")
            if status not in (SUBSCRIPTION_ACTIVE, SUBSCRIPTION_GRACE):
                continue
            period_end = _aware(sub.get("current_period_end"))
            grace_ends = _aware(sub.get("grace_ends_at"))
            if period_end and grace_ends is None:
                grace_ends = period_end + timedelta(days=plans.GRACE_DAYS)
            plan_name = self._plan_name(sub["plan_id"])
            email_to = sub.get("account_email") or ""

            if status == SUBSCRIPTION_ACTIVE:
                if period_end is None:
                    continue
                if grace_ends and now >= grace_ends:
                    await self._suspend_due(sub, now, grace_ends)
                    stats["suspended"] += 1
                    continue
                if now >= period_end:
                    send_notice = not sub.get("grace_notice_sent_at")
                    updates = {"status": SUBSCRIPTION_GRACE, "grace_ends_at": grace_ends}
                    if send_notice:
                        updates["grace_notice_sent_at"] = now
                    await self.repository.update_subscription(sub["subscription_id"], updates)
                    await self._event(
                        sub["subscription_id"],
                        actor_type="system",
                        actor_id="billing",
                        action="subscription.grace_started",
                        details={"grace_ends_at": _iso(grace_ends)},
                    )
                    if send_notice and email_to:
                        await self._send_email(
                            email_service.send_grace_notice,
                            to=email_to,
                            plan_name=plan_name,
                            grace_ends_at=grace_ends,
                            subscription_id=sub["subscription_id"],
                        )
                    stats["entered_grace"] += 1
                    continue

                time_left = period_end - now
                if time_left <= timedelta(days=1):
                    if not sub.get("reminder_1d_sent_at"):
                        updates = {"reminder_1d_sent_at": now}
                        if not sub.get("reminder_3d_sent_at"):
                            updates["reminder_3d_sent_at"] = now
                        await self.repository.update_subscription(
                            sub["subscription_id"], updates
                        )
                        await self._event(
                            sub["subscription_id"],
                            actor_type="system",
                            actor_id="billing",
                            action="subscription.reminder_1d",
                            details={"period_end": _iso(period_end)},
                        )
                        if email_to:
                            await self._send_email(
                                email_service.send_renewal_reminder,
                                to=email_to,
                                plan_name=plan_name,
                                period_end=period_end,
                                days_left=1,
                            )
                        stats["reminder_1d"] += 1
                elif time_left <= timedelta(days=3):
                    if not sub.get("reminder_3d_sent_at"):
                        await self.repository.update_subscription(
                            sub["subscription_id"], {"reminder_3d_sent_at": now}
                        )
                        await self._event(
                            sub["subscription_id"],
                            actor_type="system",
                            actor_id="billing",
                            action="subscription.reminder_3d",
                            details={"period_end": _iso(period_end)},
                        )
                        if email_to:
                            await self._send_email(
                                email_service.send_renewal_reminder,
                                to=email_to,
                                plan_name=plan_name,
                                period_end=period_end,
                                days_left=3,
                            )
                        stats["reminder_3d"] += 1
                continue

            # status == grace
            if grace_ends and now >= grace_ends:
                await self._suspend_due(sub, now, grace_ends)
                stats["suspended"] += 1
        return stats


async def run_billing_scheduler(
    redis_client, billing_service: BillingService, interval_seconds: float = 60.0
):
    """Periodic reminder/grace/suspension loop with a replica lease."""
    import asyncio

    lock_key = "billing:lifecycle_lock"
    while True:
        try:
            token = secrets.token_hex(8)
            acquired = await redis_client.set(
                lock_key, token, nx=True, ex=max(60, int(interval_seconds * 2))
            )
            if acquired:
                try:
                    await billing_service.process_lifecycle()
                finally:
                    try:
                        if await redis_client.get(lock_key) == token:
                            await redis_client.delete(lock_key)
                    except Exception:
                        pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("Billing scheduler loop error: %s", exc)
        await asyncio.sleep(interval_seconds)
