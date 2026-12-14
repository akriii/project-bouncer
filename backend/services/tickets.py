import json
import time
import jwt

from core.client_config import tenant_secret
from core.redis_utils import decode_hash


class TicketSigningError(RuntimeError):
    """Raised when a tenant has no configured signing secret."""


async def publish_entry_ticket(redis_client, session_id: str, tenant_service=None) -> str:
    session_info = decode_hash(await redis_client.hgetall(f"session:{session_id}"))
    client_id = session_info.get("client_id") or "default_client"

    if tenant_service is not None:
        client_config = await tenant_service.get_config(client_id) or {}
    else:
        # Direct-Redis fallback for callers/tests without the registry wired.
        client_config = decode_hash(await redis_client.hgetall(f"config:{client_id}"))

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
        "iss": "bouncer",
        "iat": issued_at,
        "exp": issued_at + 300,
    }
    event_id = session_info.get("event_id")
    if event_id:
        payload["event_id"] = event_id

    entry_ticket = jwt.encode(payload, client_secret, algorithm="HS256")
    message_json = json.dumps({
        "session_id": session_id,
        "status": "cleared",
        "entry_ticket": entry_ticket,
    })
    await redis_client.setex(f"ticket:{session_id}", 60, message_json)
    await redis_client.publish("bouncer_channel", message_json)
    return entry_ticket
