import logging
import math
import time
import uuid
from typing import Optional
from urllib.parse import urlparse
from fastapi import APIRouter, Depends, Request, HTTPException, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from core import redis_keys as keys
from core.client_config import is_suspended, tenant_secret, tenant_secret_candidates
from core.events import resolve_event_id
from core.jwt_keys import decode_fast_pass
from core.origins import normalize_origin, url_origin
from core.tiers import has_tier, resolve_tiers
from core.schemas import JoinRequest
from middleware.bot_protection import BotProtection
from services.holding_pool import join_holding_pool
from services.sessions import SESSION_TTL_SECONDS
from services.tenant_context import get_tenant_service
from services.tickets import publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

router = APIRouter()
security = HTTPBearer(auto_error=False)

# Tier 3 intent tokens are short-lived handoff proof. Any token that asks for
# more than 15 minutes from now is rejected so the single-use jti TTL is bounded.
INTENT_TOKEN_MAX_TTL_SECONDS = 900


def is_safe_return_url(return_url: str, allowed_origins_str: Optional[str]) -> bool:
    try:
        parsed = urlparse(return_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False

        # Local development defaults
        if not allowed_origins_str:
            hostname = parsed.hostname or ""
            return hostname in ("localhost", "127.0.0.1")

        target_origin = url_origin(return_url)
        if not target_origin:
            return False

        for item in allowed_origins_str.split(","):
            raw = item.strip()
            if not raw:
                continue
            try:
                allowed = normalize_origin(raw)
            except ValueError:
                # Legacy malformed entries can never match a valid origin.
                allowed = raw.lower().rstrip("/")
            if allowed == target_origin:
                return True
        return False
    except Exception:
        return False


@router.post("/join")
async def join_queue(
    request: Request,
    body: Optional[JoinRequest] = None,
    x_intent_token: str = Header(None, alias="X-Intent-Token"),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    redis = request.app.state.redis

    # 1. PARSE REQUEST DATA
    if body is None:
        try:
            raw_body = await request.json()
            body = JoinRequest(**raw_body)
        except Exception:
            body = JoinRequest()

    client_id = body.client_id
    session_id = str(uuid.uuid4())
    tenant_service = get_tenant_service(request)

    # 2. FETCH CLIENT SUBSCRIPTION CONFIGURATION (Redis projection; Postgres on miss)
    client_config = await tenant_service.get_config(client_id) or {}
    if not client_config and client_id != "default_client":
        raise HTTPException(status_code=404, detail="Invalid or unregistered client_id")

    if is_suspended(client_config):
        raise HTTPException(status_code=403, detail="This client's drop is currently suspended.")

    # 3. VALIDATE RETURN URL (Prevent Open Redirect / Ticket Theft)
    return_to = body.return_to or client_config.get("redirect_url") or "http://localhost:8001/checkout"
    allowed_origins = client_config.get("allowed_origins")
    if not is_safe_return_url(return_to, allowed_origins):
        raise HTTPException(status_code=400, detail="Invalid or unauthorized return_to URL")

    tiers = resolve_tiers(client_id, client_config)
    if not tiers:
        raise HTTPException(status_code=403, detail="Client has no active subscription tiers.")

    # A queued shopper can never be released without a signing secret. Fail at
    # admission rather than silently trapping them in the queue forever.
    if has_tier(tiers, "tier1_queue") and not tenant_secret(client_config, client_id, purpose="jwt"):
        raise HTTPException(
            status_code=503,
            detail="Client signing secret is not configured for ticket issuance.",
        )

    # 4. TIER 2: RUN ANTI-BOT WAF (If Subscribed)
    if has_tier(tiers, "tier2_waf"):
        bot_guard = BotProtection(redis_client=redis, max_requests=5, window_seconds=10)
        await bot_guard.verify_request(request, client_id=client_id)

    # 5. TIER 3: JWT INTENT & LOTTERY (If Subscribed)
    requested_event: Optional[str] = body.event_id
    user_id: Optional[str] = None

    if has_tier(tiers, "tier3_lottery"):
        if not x_intent_token:
            raise HTTPException(status_code=401, detail="Missing Pre-Cart Intent Token.")

        intent_secrets = tenant_secret_candidates(client_config, client_id, purpose="intent")
        if not intent_secrets:
            # Misconfiguration: never fall back to a shared/global key.
            raise HTTPException(
                status_code=503,
                detail="Client signing secret is not configured for intent verification.",
            )

        intent_payload = None
        for secret in intent_secrets:
            try:
                intent_payload = jwt.decode(
                    x_intent_token,
                    secret,
                    algorithms=["HS256"],
                    options={"require": ["exp"]},
                )
                break
            except jwt.ExpiredSignatureError:
                raise HTTPException(status_code=401, detail="Intent Token expired.")
            except jwt.MissingRequiredClaimError:
                raise HTTPException(
                    status_code=401,
                    detail="Intent Token is missing an expiry (exp).",
                )
            except jwt.PyJWTError:
                continue

        if intent_payload is None:
            raise HTTPException(status_code=403, detail="Forged Token.")

        if intent_payload.get("type") != "pre_cart_intent":
            raise HTTPException(status_code=403, detail="Invalid token type.")

        # Bound the requested lifetime from server time. This both rejects
        # multi-day tokens and bounds how long the single-use jti must live.
        exp = intent_payload.get("exp")
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            raise HTTPException(status_code=401, detail="Intent Token has an invalid expiry (exp).")
        remaining_ttl = exp - time.time()
        if remaining_ttl <= 0:
            raise HTTPException(status_code=401, detail="Intent Token expired.")
        if remaining_ttl > INTENT_TOKEN_MAX_TTL_SECONDS:
            raise HTTPException(
                status_code=401,
                detail=(
                    "Intent Token expiry exceeds the maximum allowed lifetime "
                    f"of {INTENT_TOKEN_MAX_TTL_SECONDS} seconds."
                ),
            )

        # The store's own authenticated user reference travels with the intent.
        user_id = intent_payload.get("sub") or intent_payload.get("user_id")

        # Tenant binding is mandatory. A token without client_id must never
        # be accepted on behalf of an arbitrary tenant.
        if intent_payload.get("client_id") != client_id:
            raise HTTPException(status_code=403, detail="Intent Token does not match client_id.")

        # Single-use Nonce (jti) check to prevent replay attacks. jti is
        # required so replay defense cannot be skipped by omitting it. The
        # nonce only needs to live until the token itself expires.
        jti = intent_payload.get("jti")
        if not jti:
            raise HTTPException(status_code=403, detail="Intent Token is missing a nonce (jti).")
        jti_ttl = max(min(math.ceil(remaining_ttl), INTENT_TOKEN_MAX_TTL_SECONDS), 1)
        is_fresh = await redis.set(keys.intent_jti(jti), "1", ex=jti_ttl, nx=True)
        if not is_fresh:
            raise HTTPException(status_code=403, detail="Intent Token has already been used.")

        # The token names the drop it was issued for. Without this check any
        # tenant could inject shoppers into another tenant's pool by signing an
        # arbitrary event label (Step 1.7 cross-tenant fix).
        requested_event = intent_payload.get("event_id") or requested_event

    # 5a. EVENT RESOLUTION. An event_id is tenant-scoped: it must be one of this
    # client's own drops (or the implicit ``default``).
    try:
        event_id = resolve_event_id(client_config, requested_event)
    except ValueError:
        raise HTTPException(status_code=403, detail="Intent Token names an event that is not yours.")

    session_fields = {
        "client_id": client_id,
        "event_id": event_id,
        "return_to": return_to,
    }
    if user_id:
        session_fields["user_id"] = user_id

    # 6. LOTTERY vs LIVE QUEUE for Tier 3 shoppers who arrived before Go-Live.
    # The live check, pool membership and session hash are one atomic Lua call
    # so Go-Live can never snapshot/delete the pool between separate commands.
    if has_tier(tiers, "tier3_lottery"):
        held = await join_holding_pool(
            redis,
            client_id=client_id,
            event_id=event_id,
            session_id=session_id,
            fields={**session_fields, "lane": "holding_pool"},
            ttl=SESSION_TTL_SECONDS,
        )
        if held:
            return {
                "session_id": session_id,
                "lane": "holding_pool",
                "access": "holding_pool",
                "initial_position": "Pending Lottery",
                "event_id": event_id,
                "client_id": client_id,
                "validated_return_to": return_to,
                "tiers": tiers,
            }

    # 7. TIER 1: WAITING ROOM. Fast pass is part of this queue, not a separate product.
    if has_tier(tiers, "tier1_queue"):
        lane = "auth_queue"
        if credentials:
            # Fast-pass JWTs are signed with a tenant-derived key, so a token
            # from another tenant can never place a shopper in this lane.
            fast_pass = decode_fast_pass(credentials.credentials, client_id)
            if fast_pass:
                lane = "fast_lane"
                # Carry the shopper's verified identity through the session so
                # the entry ticket can name it without storing PII in Postgres.
                user_id = fast_pass.get("sub") or user_id
                session_fields["user_id"] = user_id

        await redis.hset(
            keys.session(session_id),
            mapping={**session_fields, "lane": lane},
        )
        await redis.expire(keys.session(session_id), SESSION_TTL_SECONDS)
        position = await redis.rpush(keys.queue(client_id, event_id, lane), session_id)
        return {
            "session_id": session_id,
            "lane": lane,
            "access": "queue",
            "initial_position": position,
            "event_id": event_id,
            "client_id": client_id,
            "validated_return_to": return_to,
            "tiers": tiers,
        }

    # 8. SUBSCRIPTION WITHOUT THE WAITING ROOM. Shield and/or a live lottery already ran.
    if not tenant_secret(client_config, client_id, purpose="jwt"):
        raise HTTPException(
            status_code=503,
            detail="Client signing secret is not configured for ticket issuance.",
        )

    await redis.hset(
        keys.session(session_id),
        mapping={**session_fields, "lane": "direct"},
    )
    await redis.expire(keys.session(session_id), SESSION_TTL_SECONDS)
    entry_ticket = await publish_entry_ticket(redis, session_id, tenant_service)
    return {
        "session_id": session_id,
        "lane": "direct",
        "access": "direct",
        "entry_ticket": entry_ticket,
        "event_id": event_id,
        "client_id": client_id,
        "validated_return_to": return_to,
        "tiers": tiers,
    }
