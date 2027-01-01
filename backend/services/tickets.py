import json
import time
import uuid
from typing import Optional

import jwt

from core import redis_keys as keys
from core.client_config import tenant_secret, tenant_secret_candidates
from core.observability import record_ticket_issued
from core.redis_utils import decode_hash

ENTRY_TICKET_TTL_SECONDS = 300


class TicketSigningError(RuntimeError):
    """Raised when a tenant has no configured signing secret."""


class SessionNotFoundError(RuntimeError):
    """Raised when a session hash is missing or has no tenant binding."""


class TicketRedemptionError(RuntimeError):
    """Raised when an entry ticket is missing, forged, expired or replayed."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


async def _config_for(redis_client, client_id: str, tenant_service) -> dict:
    if tenant_service is not None:
        return await tenant_service.get_config(client_id) or {}
    return decode_hash(await redis_client.hgetall(keys.config_key(client_id)))


async def publish_entry_ticket(redis_client, session_id: str, tenant_service=None) -> str:
    session_info = decode_hash(await redis_client.hgetall(keys.session(session_id)))
    client_id = session_info.get("client_id")
    if not session_info or not client_id:
        raise SessionNotFoundError(
            f"Session {session_id!r} is missing or has no client_id; refusing to issue a ticket."
        )

    client_config = await _config_for(redis_client, client_id, tenant_service)

    # Never fall back to a global key outside explicit demo mode: that would let
    # anyone forge an entry ticket for an unconfigured tenant.
    client_secret = tenant_secret(client_config, client_id, purpose="jwt")
    if not client_secret:
        raise TicketSigningError(
            f"Tenant {client_id!r} has no secret_key configured; refusing to sign an entry ticket."
        )

    issued_at = int(time.time())
    payload = {
        "session_id": session_id,
        "client_id": client_id,
        "type": "entry_ticket",
        # jti makes the ticket single-use: the client backend (or Bouncer's
        # /tickets/redeem endpoint) can refuse a replay of the same ticket.
        "jti": uuid.uuid4().hex,
        "iss": "bouncer",
        "iat": issued_at,
        "exp": issued_at + ENTRY_TICKET_TTL_SECONDS,
    }
    event_id = session_info.get("event_id")
    if event_id:
        payload["event_id"] = event_id
    user_id = session_info.get("user_id")
    if user_id:
        payload["user_id"] = user_id

    entry_ticket = jwt.encode(payload, client_secret, algorithm="HS256")
    message_json = json.dumps({
        "session_id": session_id,
        "status": "cleared",
        "entry_ticket": entry_ticket,
    })
    await redis_client.setex(keys.ticket(session_id), 60, message_json)
    await redis_client.publish("bouncer_channel", message_json)
    record_ticket_issued()
    return entry_ticket


async def redeem_entry_ticket(
    redis_client,
    token: str,
    tenant_service=None,
    *,
    now: Optional[int] = None,
) -> dict:
    """Verify an entry ticket and consume its single-use nonce.

    Ticket verification itself is stateless (the client backend can do it with
    its own secret), but replay defence needs shared state. This function marks
    the ticket's ``jti`` in Redis with an NX write, so exactly one redemption
    succeeds across every replica.
    """
    if not token:
        raise TicketRedemptionError("Missing entry ticket", 401)

    try:
        unverified = jwt.decode(
            token,
            options={"verify_signature": False, "verify_exp": False},
            algorithms=["HS256"],
        )
    except jwt.PyJWTError:
        raise TicketRedemptionError("Malformed entry ticket", 401)

    client_id = unverified.get("client_id")
    if not client_id:
        raise TicketRedemptionError("Entry ticket is missing client_id", 403)

    config = await _config_for(redis_client, client_id, tenant_service)
    secrets = tenant_secret_candidates(config, client_id, purpose="jwt")
    if not secrets:
        raise TicketRedemptionError("Unknown or unconfigured client", 403)

    payload = None
    for secret in secrets:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
            break
        except jwt.ExpiredSignatureError:
            raise TicketRedemptionError("Entry ticket has expired", 401)
        except jwt.PyJWTError:
            continue

    if payload is None:
        raise TicketRedemptionError("Invalid entry ticket signature", 403)
    if payload.get("type") != "entry_ticket":
        raise TicketRedemptionError("Not an entry ticket", 403)

    # Tickets issued before Step 1.9 have no jti; fall back to the session id so
    # they are still single-use instead of being silently replayable.
    nonce = payload.get("jti") or payload.get("session_id")
    if not nonce:
        raise TicketRedemptionError("Entry ticket has no redemption nonce", 403)

    current_time = int(now if now is not None else time.time())
    ttl = max(int(payload.get("exp") or current_time + 60) - current_time, 1)
    try:
        fresh = await redis_client.set(keys.ticket_redemption(nonce), "1", ex=ttl, nx=True)
    except Exception as exc:
        raise TicketRedemptionError(f"Redemption store unavailable: {exc}", 503)

    if not fresh:
        raise TicketRedemptionError("Entry ticket has already been redeemed", 409)

    return payload
