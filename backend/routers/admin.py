import secrets
import logging
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from core.config import SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD
from core.schemas import (
    AdminClientCreateRequest,
    AdminClientUpdateRequest,
    AdminLoginRequest,
    TierUpdateRequest,
)
from core.tiers import resolve_tiers
from core.utils import parse_bool
from middleware.bot_protection import resolve_client_ip
from middleware.rate_limit import enforce_login_rate_limit
from repositories.base import TenantExistsError, TenantNotFoundError
from services.connection_manager import manager
from services.shuffle import execute_grand_shuffle
from services.tenant_context import get_tenant_service

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/admin")
security = HTTPBearer()


async def require_admin(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=["HS256"])
        if payload.get("type") != "admin":
            raise HTTPException(status_code=403, detail="Forbidden: Admin privileges required")
        return payload
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired session")


def _actor(admin_data: dict) -> str:
    return admin_data.get("sub") or "admin"


@router.post("/login")
async def admin_login(request: AdminLoginRequest, http_request: Request):
    await enforce_login_rate_limit(http_request.app.state.redis, http_request, scope="admin")
    valid_user = secrets.compare_digest(request.username, ADMIN_USERNAME)
    valid_pass = secrets.compare_digest(request.password, ADMIN_PASSWORD)
    
    if not (valid_user and valid_pass):
        raise HTTPException(status_code=401, detail="Invalid admin credentials")
    
    payload = {
        "sub": request.username,
        "type": "admin",
        "exp": datetime.now(timezone.utc) + timedelta(hours=2),
    }
    return {"access_token": jwt.encode(payload, SECRET_KEY, algorithm="HS256")}


@router.get("/metrics")
async def get_admin_metrics(request: Request, admin_data: dict = Depends(require_admin)):
    redis = request.app.state.redis
    tenant_service = get_tenant_service(request)
    client_ids = await tenant_service.list_client_ids()

    tier_counts = {"tier1": 0, "tier2": 0, "tier3": 0}
    active_live_drops = 0
    suspended_clients = 0

    for cid in client_ids:
        cfg = await tenant_service.get_config(cid) or {}
        if (cfg.get("status") or "active") == "suspended":
            suspended_clients += 1

        tiers = resolve_tiers(cid, cfg)
        if "tier1_queue" in tiers:
            tier_counts["tier1"] += 1
        if "tier2_waf" in tiers:
            tier_counts["tier2"] += 1
        if "tier3_lottery" in tiers:
            tier_counts["tier3"] += 1

        is_live = parse_bool(await redis.get(f"event_active:{cid}"), default=False)
        if is_live:
            active_live_drops += 1

    cluster_active = await redis.scard("bouncer_active_sessions")
    local_active = len(manager.active_connections)

    return {
        "total_clients": len(client_ids),
        "suspended_clients": suspended_clients,
        "tier_counts": tier_counts,
        "active_live_drops": active_live_drops,
        "active_sessions": cluster_active if cluster_active > 0 else local_active,
    }


@router.get("/clients")
async def get_admin_clients(request: Request, admin_data: dict = Depends(require_admin)):
    redis = request.app.state.redis
    tenant_service = get_tenant_service(request)
    client_ids = await tenant_service.list_client_ids()
    clients_list = []

    for cid in client_ids:
        detail = await tenant_service.get_detail(cid)
        if detail is None:
            continue

        is_live = parse_bool(await redis.get(f"event_active:{cid}"), default=False)
        start_time = detail.get("start_time", "")

        if is_live:
            drop_status = "Live"
        elif start_time:
            drop_status = "Scheduled"
        else:
            drop_status = "Idle"

        active_users = await redis.scard(f"bouncer_active_sessions:{cid}")
        auth_count = await redis.llen(f"queue:{cid}:auth_queue")
        fast_count = await redis.llen(f"queue:{cid}:fast_lane")
        pool_count = await redis.scard(f"lottery_pool:{cid}")

        clients_list.append(
            {
                **detail,
                "drop_status": drop_status,
                "active_users": active_users,
                "queue_count": auth_count + fast_count,
                "holding_pool_count": pool_count,
            }
        )

    return {"clients": clients_list}


@router.get("/clients/{client_id}")
async def get_admin_client(
    client_id: str, request: Request, admin_data: dict = Depends(require_admin)
):
    detail = await get_tenant_service(request).get_detail(client_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Client not found")
    return detail


@router.post("/clients", status_code=201)
async def create_admin_client(
    payload: AdminClientCreateRequest,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    tenant_service = get_tenant_service(request)
    try:
        detail = await tenant_service.create_client(
            client_id=payload.client_id,
            name=payload.name,
            tiers=payload.tiers,
            secret_key=payload.secret_key,
            drop=payload.drop.model_dump(),
            actor_type="admin",
            actor_id=_actor(admin_data),
            ip=resolve_client_ip(request),
        )
    except TenantExistsError:
        raise HTTPException(status_code=409, detail="Client already exists")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return detail


@router.patch("/clients/{client_id}")
async def update_admin_client(
    client_id: str,
    payload: AdminClientUpdateRequest,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    if payload.name is None and payload.status is None:
        raise HTTPException(status_code=422, detail="No fields to update")

    try:
        return await get_tenant_service(request).update_profile(
            client_id,
            name=payload.name,
            status=payload.status,
            actor_type="admin",
            actor_id=_actor(admin_data),
            ip=resolve_client_ip(request),
        )
    except TenantNotFoundError:
        raise HTTPException(status_code=404, detail="Client not found")


@router.put("/clients/{client_id}/tiers")
async def set_admin_client_tiers(
    client_id: str,
    payload: TierUpdateRequest,
    request: Request,
    admin_data: dict = Depends(require_admin),
):
    try:
        return await get_tenant_service(request).set_tiers(
            client_id,
            payload.tiers,
            actor_type="admin",
            actor_id=_actor(admin_data),
            ip=resolve_client_ip(request),
        )
    except TenantNotFoundError:
        raise HTTPException(status_code=404, detail="Client not found")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/clients/{client_id}/rotate-secret")
async def rotate_admin_client_secret(
    client_id: str, request: Request, admin_data: dict = Depends(require_admin)
):
    try:
        return await get_tenant_service(request).rotate_secret(
            client_id,
            actor_type="admin",
            actor_id=_actor(admin_data),
            ip=resolve_client_ip(request),
        )
    except TenantNotFoundError:
        raise HTTPException(status_code=404, detail="Client not found")


@router.get("/clients/{client_id}/audit")
async def get_admin_client_audit(
    client_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    admin_data: dict = Depends(require_admin),
):
    rows = await get_tenant_service(request).repository.list_audit(client_id, limit=limit)
    return {"audit": rows}


@router.post("/clients/{client_id}/go-live")
async def trigger_client_go_live_admin(
    client_id: str, request: Request, admin_data: dict = Depends(require_admin)
):
    tenant_service = get_tenant_service(request)
    result = await execute_grand_shuffle(
        request.app.state.redis, client_id, tenant_service=tenant_service
    )
    await tenant_service.record_go_live(
        client_id,
        actor_type="admin",
        actor_id=_actor(admin_data),
        ip=resolve_client_ip(request),
        result=result,
    )
    return result


@router.post("/events/{event_id}/go-live")
async def trigger_event_go_live_admin(
    event_id: str, request: Request, admin_data: dict = Depends(require_admin)
):
    tenant_service = get_tenant_service(request)
    result = await execute_grand_shuffle(
        request.app.state.redis, event_id, event_id=event_id, tenant_service=tenant_service
    )
    await tenant_service.record_go_live(
        event_id,
        actor_type="admin",
        actor_id=_actor(admin_data),
        ip=resolve_client_ip(request),
        result=result,
    )
    return result
