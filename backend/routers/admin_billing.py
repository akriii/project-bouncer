"""Admin manual-payment and subscription management endpoints (Step 5)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.schemas import (
    AdminPaymentApproveRequest,
    AdminPaymentRejectRequest,
    AdminSubscriptionExtendRequest,
    AdminSubscriptionPlanRequest,
)
from routers.admin import _actor, require_admin
from services.billing import BillingError
from services.billing_context import get_billing_service

router = APIRouter(prefix="/admin")
security = HTTPBearer()


def _http_error(exc: BillingError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _safe_header_filename(name: str) -> str:
    cleaned = "".join(ch for ch in (name or "payment-proof") if ch.isprintable())
    cleaned = cleaned.replace('"', "'").replace("\\", "_").strip()
    return cleaned[:180] or "payment-proof"


@router.get("/payments")
async def admin_list_payments(
    request: Request,
    status: Optional[str] = Query(default=None),
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.admin_list_payments(status=status)
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.get("/payments/{payment_id}/proof")
async def admin_get_payment_proof(
    payment_id: str,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        data, content_type, filename = await service.get_payment_proof(payment_id)
    except BillingError as exc:
        raise _http_error(exc) from exc
    headers = {
        "Content-Disposition": f'inline; filename="{_safe_header_filename(filename)}"',
        "Cache-Control": "private, no-store",
    }
    return Response(content=data, media_type=content_type, headers=headers)


@router.get("/payments/{payment_id}/proof-url")
async def admin_get_payment_proof_url(
    payment_id: str,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.get_payment_proof_url(payment_id)
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.post("/payments/{payment_id}/approve")
async def admin_approve_payment(
    payment_id: str,
    request: Request,
    payload: Optional[AdminPaymentApproveRequest] = None,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.approve_payment(
            payment_id,
            admin_id=_actor(admin_data),
            notes=(payload.notes or "") if payload else "",
        )
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.post("/payments/{payment_id}/reject")
async def admin_reject_payment(
    payment_id: str,
    payload: AdminPaymentRejectRequest,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.reject_payment(
            payment_id,
            admin_id=_actor(admin_data),
            reason=payload.reason,
        )
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.get("/subscriptions")
async def admin_list_subscriptions(
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    return await get_billing_service(request).admin_list_subscriptions()


@router.get("/subscriptions/{subscription_id}")
async def admin_get_subscription(
    subscription_id: str,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.admin_get_subscription(subscription_id)
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.patch("/subscriptions/{subscription_id}/plan")
async def admin_change_subscription_plan(
    subscription_id: str,
    payload: AdminSubscriptionPlanRequest,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.admin_change_plan(
            subscription_id,
            payload.plan_id,
            admin_id=_actor(admin_data),
        )
    except BillingError as exc:
        raise _http_error(exc) from exc


@router.post("/subscriptions/{subscription_id}/extend")
async def admin_extend_subscription(
    subscription_id: str,
    request: Request,
    payload: Optional[AdminSubscriptionExtendRequest] = None,
    admin_data: dict = Depends(require_admin),
):
    service = get_billing_service(request)
    try:
        return await service.admin_extend_subscription(
            subscription_id,
            days=(payload.days if payload else 30),
            admin_id=_actor(admin_data),
        )
    except BillingError as exc:
        raise _http_error(exc) from exc
