import logging
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Request, HTTPException, Query, UploadFile
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from core import redis_keys as keys
from core.client_config import (
    auto_start_enabled,
    client_login_secret,
    is_live_value,
    is_suspended,
    pre_auth_window_hours,
    process_rate,
)
from core import config as cfg
from core.config import VALID_LANES
from core.crypto import secret_prefix
from core.events import event_ids_from_config
from core.jwt_keys import decode_client_token, encode_client_token
from core.tiers import resolve_tiers, TIER_FLAGS
from core.utils import parse_bool
from core.schemas import ClientLoginRequest, ClientConfigUpdateRequest
from middleware.bot_protection import resolve_client_ip
from middleware.rate_limit import enforce_login_rate_limit
from services import sessions
from services.billing import BillingError
from services.billing_context import get_billing_service
from services.scheduler import compute_drop_stage
from services.shuffle import execute_grand_shuffle
from services.tenant_context import get_tenant_service

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/client")
security = HTTPBearer()


def _active_event(cfg: dict) -> str:
    return (cfg or {}).get("event_id") or keys.EVENT_DEFAULT


async def require_client(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    try:
        # Verified against a key derived from this tenant's id + token version,
        # so a token for another tenant (or one signed with the global key)
        # cannot be replayed here.
        payload = decode_client_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired client session")

    client_id = payload.get("client_id")
    if not client_id:
        raise HTTPException(status_code=403, detail="Forbidden: Client credentials required")

    # Suspension takes effect immediately for dashboard calls as well as /join.
    cfg = await get_tenant_service(request).get_config(client_id)
    if cfg is None:
        raise HTTPException(status_code=403, detail="Client not found")
    if is_suspended(cfg):
        raise HTTPException(status_code=403, detail="Client account is suspended")

    # Revocation: bumping token_version invalidates every outstanding token for
    # this tenant without touching anyone else.
    current_version = int(cfg.get("token_version") or 1)
    if int(payload.get("ver") or 1) != current_version:
        raise HTTPException(status_code=401, detail="Client session has been revoked")

    return payload


async def require_client_billing(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    """Client session for subscription billing.

    A suspended tenant must still be able to inspect its subscription and
    submit a renewal proof, so this dependency deliberately does not reject
    suspended accounts. Every other dashboard endpoint keeps ``require_client``.
    """
    try:
        payload = decode_client_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired client session")

    client_id = payload.get("client_id")
    if not client_id:
        raise HTTPException(status_code=403, detail="Forbidden: Client credentials required")

    cfg_row = await get_tenant_service(request).get_config(client_id)
    if cfg_row is None:
        raise HTTPException(status_code=403, detail="Client not found")
    current_version = int(cfg_row.get("token_version") or 1)
    if int(payload.get("ver") or 1) != current_version:
        raise HTTPException(status_code=401, detail="Client session has been revoked")
    return payload


@router.post("/login")
async def client_login(req: ClientLoginRequest, request: Request):
    tenant_service = get_tenant_service(request)
    await enforce_login_rate_limit(request.app.state.redis, request, scope="client")

    cfg = await tenant_service.get_config(req.client_id)
    if cfg is None and req.client_id != "default_client":
        raise HTTPException(status_code=404, detail="Client not found")
    cfg = cfg or {}

    if is_suspended(cfg):
        raise HTTPException(status_code=403, detail="Client account is suspended")

    expected_secret = client_login_secret(cfg, req.client_id)

    if not expected_secret or not secrets.compare_digest(req.secret_key, expected_secret):
        raise HTTPException(status_code=401, detail="Invalid client secret key")

    token = encode_client_token(
        req.client_id, token_version=int(cfg.get("token_version") or 1)
    )
    return {"access_token": token, "client_id": req.client_id}


@router.get("/config")
async def get_client_config(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    tenant_service = get_tenant_service(request)

    cfg = await tenant_service.get_config(client_id) or {}
    event_id = _active_event(cfg)
    is_live = is_live_value(await request.app.state.redis.get(keys.event_active(client_id, event_id)))
    tiers = resolve_tiers(client_id, cfg)
    stage_info = compute_drop_stage(cfg, is_live)

    return {
        "client_id": client_id,
        "name": cfg.get("name", ""),
        "event_id": event_id,
        "event_ids": event_ids_from_config(cfg),
        "redirect_url": cfg.get("redirect_url", "http://localhost:8001/checkout"),
        "allowed_origins": cfg.get("allowed_origins", ""),
        "start_time": cfg.get("start_time", ""),
        "auto_start": auto_start_enabled(cfg),
        "process_rate": process_rate(cfg),
        "pre_auth_window_hours": pre_auth_window_hours(cfg, stage_info["pre_auth_window_hours"]),
        "pre_auth_opens_at": stage_info["pre_auth_opens_at"],
        "drop_stage": stage_info["stage"],
        "is_live": is_live,
        "status": cfg.get("status", "active"),
        "tiers": tiers,
        "tier_flags": {f: parse_bool(cfg.get(f), default=False) for f in TIER_FLAGS},
    }


@router.put("/config")
async def update_client_config(
    update_data: ClientConfigUpdateRequest,
    request: Request,
    client_data: dict = Depends(require_client),
):
    client_id = client_data["client_id"]
    tenant_service = get_tenant_service(request)

    raw = update_data.model_dump(exclude_unset=True)
    event_id = raw.pop("event_id", None)
    fields = {key: value for key, value in raw.items() if value is not None}

    try:
        await tenant_service.update_drop(
            client_id,
            fields,
            event_id=event_id,
            actor_type="client",
            actor_id=client_id,
            ip=resolve_client_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    return await get_client_config(request, {"client_id": client_id})


@router.get("/credentials")
async def get_client_credentials(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    cfg = await get_tenant_service(request).get_config(client_id) or {}

    secret = cfg.get("secret_key") or ""
    if not secret:
        raise HTTPException(status_code=404, detail="No signing secret is configured for this client")

    return {
        "client_id": client_id,
        "secret_key": secret,
        "key_prefix": secret_prefix(secret),
        "rotated_at": cfg.get("rotated_at", ""),
        "previous_valid_until": cfg.get("previous_secret_valid_until", ""),
    }


@router.post("/go-live")
async def trigger_client_go_live(
    request: Request,
    event_id: Optional[str] = Query(default=None),
    client_data: dict = Depends(require_client),
):
    client_id = client_data["client_id"]
    tenant_service = get_tenant_service(request)

    if event_id is None:
        cfg = await tenant_service.get_config(client_id) or {}
        event_id = _active_event(cfg)

    result = await execute_grand_shuffle(
        request.app.state.redis, client_id, event_id, tenant_service=tenant_service
    )
    await tenant_service.record_go_live(
        client_id,
        actor_type="client",
        actor_id=client_id,
        ip=resolve_client_ip(request),
        result=result,
    )
    return result


@router.post("/flush/{lane}")
async def emergency_client_flush(
    lane: str,
    request: Request,
    event_id: Optional[str] = Query(default=None),
    client_data: dict = Depends(require_client),
):
    client_id = client_data["client_id"]
    if lane not in VALID_LANES:
        raise HTTPException(status_code=400, detail="Invalid lane")

    tenant_service = get_tenant_service(request)
    if event_id is None:
        cfg = await tenant_service.get_config(client_id) or {}
        event_id = _active_event(cfg)

    redis = request.app.state.redis
    if lane == "holding_pool":
        await redis.delete(keys.lottery_pool(client_id, event_id))
    else:
        # Flush only this client's event queue.
        await redis.delete(keys.queue(client_id, event_id, lane))

    return {
        "message": f"Successfully cleared {lane} for client {client_id}/{event_id}",
        "client_id": client_id,
        "event_id": event_id,
    }


@router.get("/metrics")
async def get_client_metrics(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    redis = request.app.state.redis
    tenant_service = get_tenant_service(request)

    cfg = await tenant_service.get_config(client_id) or {}
    event_id = _active_event(cfg)
    is_live = is_live_value(await redis.get(keys.event_active(client_id, event_id)))
    stage_info = compute_drop_stage(cfg, is_live)

    holding_pool_count = await redis.scard(keys.lottery_pool(client_id, event_id))
    auth_queue_count = await redis.llen(keys.queue(client_id, event_id, "auth_queue"))
    fast_lane_count = await redis.llen(keys.queue(client_id, event_id, "fast_lane"))

    def safe_int(v, default=0):
        try:
            return int(v)
        except (ValueError, TypeError):
            return default

    rejected_bots = safe_int(await redis.get(keys.client_metric(client_id, "rejected_bots")))
    admitted_users = safe_int(await redis.get(keys.metric(client_id, event_id, "admitted_users")))
    active_sessions = await sessions.count_active(redis, client_id)

    return {
        "client_id": client_id,
        "event_id": event_id,
        "holding_pool_count": holding_pool_count,
        "auth_queue_count": auth_queue_count,
        "fast_lane_count": fast_lane_count,
        "queue_count": auth_queue_count + fast_lane_count,
        "rejected_bots": rejected_bots,
        "admitted_users": admitted_users,
        "active_sessions": active_sessions,
        "is_live": is_live,
        "drop_stage": stage_info["stage"],
        "pre_auth_window_hours": stage_info["pre_auth_window_hours"],
        "pre_auth_opens_at": stage_info["pre_auth_opens_at"],
    }


@router.get("/subscription")
async def get_client_subscription(
    request: Request, client_data: dict = Depends(require_client_billing)
):
    client_id = client_data["client_id"]
    return await get_billing_service(request).get_client_subscription(client_id)


@router.get("/payments")
async def get_client_payments(
    request: Request, client_data: dict = Depends(require_client_billing)
):
    client_id = client_data["client_id"]
    payments = await get_billing_service(request).get_client_payments(client_id)
    return {"payments": payments}


@router.post("/subscription/payments")
async def submit_client_renewal_payment(
    request: Request,
    method: str = Form(...),
    reference: str = Form(default=""),
    notes: str = Form(default=""),
    proof_file: UploadFile = File(...),
    client_data: dict = Depends(require_client_billing),
):
    client_id = client_data["client_id"]
    service = get_billing_service(request)
    try:
        data = await proof_file.read(cfg.PAYMENT_PROOF_MAX_BYTES + 1)
    finally:
        await proof_file.close()
    try:
        return await service.submit_payment_proof(
            client_id=client_id,
            method=method,
            reference=reference,
            notes=notes,
            file_name=proof_file.filename or "",
            content_type=proof_file.content_type or "",
            data=data,
        )
    except BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
