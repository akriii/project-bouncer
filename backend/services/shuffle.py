import json
import logging
import random
import asyncio
from typing import Optional

from core import redis_keys as keys
from core.client_config import is_live_value
from core.events import event_ids_from_config, resolve_event_id
from core.redis_utils import decode_hash
from core.tiers import has_tier, resolve_tiers
from services.tickets import TicketSigningError, publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

_shuffle_rng = random.SystemRandom()
GO_LIVE_LOCK_TTL_SECONDS = 30
EVENT_ACTIVE_TTL_SECONDS = 24 * 3600
QUEUED_SESSION_TTL_SECONDS = 3600


def _decode(value) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


async def _load_config(redis_client, client_id: str, tenant_service) -> dict:
    if tenant_service is not None:
        return await tenant_service.get_config(client_id) or {}
    return decode_hash(await redis_client.hgetall(keys.config_key(client_id)))


async def execute_grand_shuffle(
    redis_client, client_id: str, event_id: Optional[str] = None, tenant_service=None
) -> dict:
    """Scramble one event's pre-drop holding pool and transition its users.

    Keys are scoped to ``(client_id, event_id)`` so two tenants (or two events)
    can never drain or admit each other's shoppers. A client may only have one
    live event at a time; a second Go-Live returns ``already_live``.
    """
    cfg = await _load_config(redis_client, client_id, tenant_service)

    try:
        event = resolve_event_id(cfg, event_id)
    except ValueError as exc:
        return {
            "status": "invalid_event",
            "message": str(exc),
            "event_id": event_id or "",
            "users_shuffled": 0,
            "users_queued": 0,
            "users_released": 0,
        }

    # One live event per client, enforced across events.
    for other in event_ids_from_config(cfg):
        if other == event:
            continue
        if is_live_value(await redis_client.get(keys.event_active(client_id, other))):
            return {
                "status": "already_live",
                "message": f"Event {other!r} is already live for {client_id}.",
                "event_id": other,
                "users_shuffled": 0,
                "users_queued": 0,
                "users_released": 0,
            }

    lock_key = keys.go_live_lock(client_id, event)
    acquired = await redis_client.set(lock_key, "1", nx=True, ex=GO_LIVE_LOCK_TTL_SECONDS)
    if not acquired:
        return {
            "status": "already_running",
            "message": f"Go-Live for {client_id}/{event} is already in progress.",
            "event_id": event,
            "users_shuffled": 0,
            "users_queued": 0,
            "users_released": 0,
        }

    try:
        return await _execute_shuffle(redis_client, client_id, event, cfg, tenant_service)
    finally:
        try:
            await redis_client.delete(lock_key)
        except Exception as exc:
            logger.warning("Failed to release go-live lock for %s/%s: %s", client_id, event, exc)


async def _execute_shuffle(
    redis_client, client_id: str, event: str, cfg: dict, tenant_service
) -> dict:
    pool_key = keys.lottery_pool(client_id, event)

    members = await redis_client.smembers(pool_key)
    waiting_users = [_decode(member) for member in members]

    # Mark this event live. The flag expires so a finished drop cannot make the
    # next campaign skip the lottery.
    await redis_client.set(
        keys.event_active(client_id, event), "true", ex=EVENT_ACTIVE_TTL_SECONDS
    )

    if not waiting_users:
        await redis_client.publish(
            "bouncer_channel",
            json.dumps(
                {"type": "event_live", "client_id": client_id, "event_id": event}
            ),
        )
        return {
            "status": "success",
            "message": f"Drop {client_id}/{event} is live (0 users in pool).",
            "event_id": event,
            "users_shuffled": 0,
            "users_queued": 0,
            "users_released": 0,
        }

    # 1. THE SHUFFLE: cryptographic scramble neutralises bot camping
    _shuffle_rng.shuffle(waiting_users)

    # 2. Batch-read sessions (one round-trip instead of N serial round-trips)
    raw_sessions = await asyncio.gather(
        *(redis_client.hgetall(keys.session(session_id)) for session_id in waiting_users)
    )
    sessions = {
        session_id: decode_hash(raw)
        for session_id, raw in zip(waiting_users, raw_sessions)
    }

    tiers = resolve_tiers(client_id, cfg)

    # 3. Separate into Tier 1 (FIFO queue) vs Direct (Instant Ticket)
    queued = []
    direct = []
    pipeline = redis_client.pipeline()

    for session_id in waiting_users:
        if has_tier(tiers, "tier1_queue"):
            queued.append(session_id)
            pipeline.rpush(keys.queue(client_id, event, "auth_queue"), session_id)
            # The waiting-room WebSocket validates the lane stored in the
            # session hash, so it must move from holding_pool to auth_queue in
            # the same transaction that enqueues the session.
            pipeline.hset(
                keys.session(session_id), mapping={"lane": "auth_queue"}
            )
            pipeline.expire(keys.session(session_id), QUEUED_SESSION_TTL_SECONDS)
        else:
            direct.append(session_id)

    pipeline.delete(pool_key)
    await pipeline.execute()

    # 4. Broadcast to WebSockets that the event is live. Only queued clients
    # get a lane transition; direct-release clients stay on their socket until
    # their entry ticket arrives.
    live_message = {
        "type": "event_live",
        "client_id": client_id,
        "event_id": event,
    }
    if queued:
        live_message["lane"] = "auth_queue"
    await redis_client.publish("bouncer_channel", json.dumps(live_message))

    # 5. Release direct ticket holders
    released = 0
    for session_id in direct:
        try:
            await publish_entry_ticket(redis_client, session_id, tenant_service)
        except TicketSigningError as exc:
            logger.error("Skipping direct release for %s: %s", session_id, exc)
            continue
        released += 1
        await redis_client.incr(keys.metric(client_id, event, "admitted_users"))

    return {
        "status": "success",
        "message": f"Drop {client_id}/{event} is now LIVE.",
        "event_id": event,
        "users_shuffled": len(waiting_users),
        "users_queued": len(queued),
        "users_released": released,
    }
