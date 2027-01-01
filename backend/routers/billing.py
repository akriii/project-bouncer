"""Public account billing endpoints for manual subscriptions (Step 5).

Every account-scoped route requires a valid Supabase access token. Preview
mode in the frontend never calls these endpoints.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core import config as cfg
from core import plans
from core import supabase_auth
from core.schemas import BillingCheckoutRequest
from services.billing import BillingError
from services.billing_context import get_billing_service

router = APIRouter(prefix="/billing")
security = HTTPBearer(auto_error=False)


def _map_auth_error(exc: Exception) -> HTTPException:
    message = str(exc) or "Invalid or expired session"
    lowered = message.lower()
    if "not configured" in lowered or "temporarily unavailable" in lowered:
        return HTTPException(status_code=503, detail=message)
    return HTTPException(status_code=401, detail=message)


async def require_account(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Sign in with your Bouncer account to continue",
        )
    try:
        identity = supabase_auth.verify_supabase_token(credentials.credentials)
    except supabase_auth.ShopperAuthError as exc:
        raise _map_auth_error(exc) from exc
    return {
        "account_id": identity.subject,
        "email": identity.email or "",
        "provider": identity.provider,
    }


def _billing_http_error(exc: BillingError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/plans")
async def list_billing_plans():
    return {
        "plans": plans.list_plans(),
        "currency": plans.CURRENCY,
        "billing_cycle": plans.BILLING_CYCLE,
        "period_days": plans.PERIOD_DAYS,
        "grace_days": plans.GRACE_DAYS,
    }


@router.get("/payment-instructions")
async def get_payment_instructions(request: Request):
    return {
        "payment_instructions": get_billing_service(request).payment_instructions(),
        "currency": plans.CURRENCY,
        "billing_cycle": plans.BILLING_CYCLE,
    }


@router.post("/checkout")
async def create_billing_checkout(
    payload: BillingCheckoutRequest,
    request: Request,
    account: dict = Depends(require_account),
):
    service = get_billing_service(request)
    try:
        return await service.create_checkout(
            account_id=account["account_id"],
            account_email=account.get("email", ""),
            plan_id=payload.plan_id,
            details=payload.details.model_dump(),
        )
    except BillingError as exc:
        raise _billing_http_error(exc) from exc


@router.get("/subscription")
async def get_billing_subscription(
    request: Request,
    subscription_id: Optional[str] = Query(default=None),
    account: dict = Depends(require_account),
):
    service = get_billing_service(request)
    try:
        return await service.get_subscription_for_account(
            account["account_id"], subscription_id=subscription_id
        )
    except BillingError as exc:
        raise _billing_http_error(exc) from exc


@router.post("/subscription/{subscription_id}/payment-proof")
async def upload_billing_payment_proof(
    subscription_id: str,
    request: Request,
    method: str = Form(...),
    reference: str = Form(default=""),
    notes: str = Form(default=""),
    proof_file: UploadFile = File(...),
    account: dict = Depends(require_account),
):
    service = get_billing_service(request)
    try:
        data = await proof_file.read(cfg.PAYMENT_PROOF_MAX_BYTES + 1)
    finally:
        await proof_file.close()
    try:
        return await service.submit_payment_proof(
            account_id=account["account_id"],
            subscription_id=subscription_id,
            method=method,
            reference=reference,
            notes=notes,
            file_name=proof_file.filename or "",
            content_type=proof_file.content_type or "",
            data=data,
        )
    except BillingError as exc:
        raise _billing_http_error(exc) from exc


@router.post("/subscription/{subscription_id}/create-workspace")
async def create_billing_workspace(
    subscription_id: str,
    request: Request,
    account: dict = Depends(require_account),
):
    service = get_billing_service(request)
    try:
        return await service.create_workspace(account["account_id"], subscription_id)
    except BillingError as exc:
        raise _billing_http_error(exc) from exc


@router.get("/subscription/{subscription_id}/payments")
async def list_billing_subscription_payments(
    subscription_id: str,
    request: Request,
    account: dict = Depends(require_account),
):
    service = get_billing_service(request)
    try:
        data = await service.get_subscription_for_account(
            account["account_id"], subscription_id=subscription_id
        )
    except BillingError as exc:
        raise _billing_http_error(exc) from exc
    return {"payments": data["payments"]}
