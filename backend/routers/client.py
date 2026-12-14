import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from core.config import SECRET_KEY, VALID_LANES
from core.client_config import (
    auto_start_enabled,
    client_login_secret,
    is_suspended,
    pre_auth_window_hours,
    process_rate,
)
from core.crypto import secret_prefix
from core.tiers import resolve_tiers, TIER_FLAGS
from core.utils import parse_bool
from core.schemas import ClientLoginRequest, ClientConfigUpdateRequest
from middleware.bot_protection import resolve_client_ip
from middleware.rate_limit import enforce_login_rate_limit
from services.scheduler import compute_drop_stage
from services.shuffle import execute_grand_shuffle
from services.tenant_context import get_tenant_service

router = APIRouter(prefix="/client")
security = HTTPBearer()


async def require_client(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> dict:
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=["HS256"])
        if payload.get("type") != "client" or not payload.get("client_id"):
            raise HTTPException(status_code=403, detail="Forbidden: Client credentials required")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired client session")

    # Suspension takes effect immediately for dashboard calls as well as /join.
    cfg = await get_tenant_service(request).get_config(payload["client_id"])
    if cfg is None:
        raise HTTPException(status_code=403, detail="Client not found")
    if is_suspended(cfg):
        raise HTTPException(status_code=403, detail="Client account is suspended")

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

    payload = {
        "sub": req.client_id,
        "client_id": req.client_id,
        "type": "client",
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
    }
    return {
        "access_token": jwt.encode(payload, SECRET_KEY, algorithm="HS256"),
        "client_id": req.client_id,
    }


@router.get("/config")
async def get_client_config(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    tenant_service = get_tenant_service(request)

    cfg = await tenant_service.get_config(client_id) or {}
    is_live = parse_bool(await request.app.state.redis.get(f"event_active:{client_id}"), default=False)
    tiers = resolve_tiers(client_id, cfg)
    stage_info = compute_drop_stage(cfg, is_live)

    return {
        "client_id": client_id,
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

    fields = {
        key: value
        for key, value in update_data.model_dump(exclude_unset=True).items()
        if value is not None
    }

    try:
        await tenant_service.update_drop(
            client_id,
            fields,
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
async def trigger_client_go_live(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    tenant_service = get_tenant_service(request)
    result = await execute_grand_shuffle(
        request.app.state.redis, client_id, tenant_service=tenant_service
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
async def emergency_client_flush(lane: str, request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    if lane not in VALID_LANES:
        raise HTTPException(status_code=400, detail="Invalid lane")

    redis = request.app.state.redis
    if lane == "holding_pool":
        await redis.delete(f"lottery_pool:{client_id}")
    else:
        # Flush only this client's queue
        await redis.delete(f"queue:{client_id}:{lane}")

    return {"message": f"Successfully cleared {lane} for client {client_id}"}


@router.get("/metrics")
async def get_client_metrics(request: Request, client_data: dict = Depends(require_client)):
    client_id = client_data["client_id"]
    redis = request.app.state.redis
    tenant_service = get_tenant_service(request)

    cfg = await tenant_service.get_config(client_id) or {}
    is_live = parse_bool(await redis.get(f"event_active:{client_id}"), default=False)
    stage_info = compute_drop_stage(cfg, is_live)

    holding_pool_count = await redis.scard(f"lottery_pool:{client_id}")
    auth_queue_count = await redis.llen(f"queue:{client_id}:auth_queue")
    fast_lane_count = await redis.llen(f"queue:{client_id}:fast_lane")

    def safe_int(v, default=0):
        try:
            return int(v)
        except (ValueError, TypeError):
            return default

    rejected_bots = safe_int(await redis.get(f"metrics:{client_id}:rejected_bots"))
    admitted_users = safe_int(await redis.get(f"metrics:{client_id}:admitted_users"))
    active_sessions = await redis.scard(f"bouncer_active_sessions:{client_id}")

    return {
        "client_id": client_id,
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
