import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from core.config import DEV_USERS, demo_mode_enabled
from core.client_config import (
    is_suspended,
    pre_auth_window_hours,
    tenant_secret_candidates,
)
from core.jwt_keys import FAST_PASS_TTL_SECONDS, encode_fast_pass
from core.pre_auth import (
    PreAuthAssertionError,
    peek_pre_auth_assertion,
    verify_pre_auth_assertion,
)
from core.schemas import LoginRequest
from core.supabase_auth import (
    ShopperAuthError,
    ShopperIdentity,
    supabase_configured,
    verify_supabase_token,
)
from core.tiers import resolve_tiers
from middleware.rate_limit import enforce_login_rate_limit
from services.scheduler import parse_start_time
from services.tenant_context import get_tenant_service

logger = logging.getLogger("uvicorn.error")

router = APIRouter()
security = HTTPBearer(auto_error=False)


def verify_credentials(student_id: Optional[str], password: Optional[str]) -> bool:
    """Local-demo-only password check. Never active outside demo mode."""
    if not demo_mode_enabled() or not student_id or not password:
        return False
    expected = DEV_USERS.get(student_id)
    return expected is not None and secrets.compare_digest(expected, password)


def _resolve_client_id(
    body: Optional[LoginRequest],
    credentials: Optional[HTTPAuthorizationCredentials],
) -> str:
    """Resolve the tenant, allowing an assertion to name its own client_id."""
    if body is not None and "client_id" in getattr(body, "model_fields_set", set()):
        if body.client_id:
            return body.client_id
    if credentials and credentials.credentials:
        claims = peek_pre_auth_assertion(credentials.credentials)
        if claims and isinstance(claims.get("client_id"), str) and claims["client_id"]:
            return claims["client_id"]
    if body and body.client_id:
        return body.client_id
    return "default_client"


def _resolve_identity(
    request: Request,
    body: Optional[LoginRequest],
    credentials: Optional[HTTPAuthorizationCredentials],
    *,
    client_id: str,
    cfg: dict,
) -> ShopperIdentity:
    """Verify a client-signed assertion or a real Supabase access token.

    Demo username/password credentials remain a demo-mode-only fallback.
    """
    if credentials and credentials.credentials:
        token = credentials.credentials
        if peek_pre_auth_assertion(token) is not None:
            secrets = tenant_secret_candidates(cfg, client_id, purpose="pre_auth")
            try:
                payload = verify_pre_auth_assertion(
                    token, client_id=client_id, secrets=secrets
                )
            except PreAuthAssertionError as exc:
                raise HTTPException(status_code=exc.status_code, detail=str(exc))
            return ShopperIdentity(
                subject=str(payload["sub"]),
                email=payload.get("email"),
                provider="client_assertion",
                claims=payload,
            )
        try:
            return verify_supabase_token(token)
        except ShopperAuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc))

    if demo_mode_enabled():
        if not body or not verify_credentials(body.student_id, body.password):
            raise HTTPException(status_code=401, detail="Invalid credentials")
        return ShopperIdentity(
            subject=str(body.student_id),
            email=None,
            provider="demo",
            claims={"sub": body.student_id},
        )

    if not supabase_configured():
        raise HTTPException(
            status_code=503,
            detail="Shopper authentication is not configured for this deployment.",
        )
    raise HTTPException(
        status_code=401,
        detail=(
            "Sign in required: send a client-signed pre-auth assertion or a "
            "Supabase access token as a Bearer credential."
        ),
    )


@router.post("/login")
async def pre_warm_login(
    request: Request,
    body: Optional[LoginRequest] = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
):
    """Exchange a verified visitor identity for a tenant-bound fast-pass token.

    Preferred paths (``Authorization: Bearer``):

    * a tenant-signed ``pre_auth_assertion`` JWT (client backend → Bouncer), or
    * a Supabase access token (backward-compatible deployment option).

    The JSON username/password body is only accepted in demo mode
    (``BOUNCER_DEMO_MODE=true``).
    """
    client_id = _resolve_client_id(body, credentials)
    redis = request.app.state.redis

    await enforce_login_rate_limit(
        redis, request, "shopper", max_attempts=20, window_seconds=60
    )

    tenant_service = get_tenant_service(request)
    cfg = await tenant_service.get_config(client_id) or {}

    if not cfg and client_id != "default_client":
        raise HTTPException(status_code=404, detail="Invalid or unregistered client_id")
    if is_suspended(cfg):
        raise HTTPException(status_code=403, detail="This client's drop is currently suspended.")

    tiers = resolve_tiers(client_id, cfg)
    identity = _resolve_identity(
        request, body, credentials, client_id=client_id, cfg=cfg
    )

    # If the client subscribed to Tier 1, enforce the pre-auth collection window.
    if "tier1_queue" in tiers:
        start_time_val = cfg.get("start_time")
        if start_time_val:
            try:
                start_ts = parse_start_time(start_time_val)
                pre_auth_hours = pre_auth_window_hours(cfg)
                window_opens_ts = start_ts - (pre_auth_hours * 3600)
                now_ts = datetime.now(timezone.utc).timestamp()

                if now_ts < window_opens_ts:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Pre-authentication window is not open yet. It opens {pre_auth_hours} hours before drop start.",
                    )
            except HTTPException:
                raise
            except Exception:
                pass

    # Fast-pass tokens are signed with a per-tenant derived key, so a token
    # issued for one store can never grant fast-lane access at another. The
    # Supabase subject is carried through untouched as an opaque reference.
    token = encode_fast_pass(client_id, identity.subject, email=identity.email)
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": FAST_PASS_TTL_SECONDS,
        "client_id": client_id,
        "subject": identity.subject,
        "email": identity.email,
        "provider": identity.provider,
    }
