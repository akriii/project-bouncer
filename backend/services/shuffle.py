import asyncio
import json
import logging
import random
from typing import Optional

from core.redis_utils import decode_hash
from core.tiers import has_tier, resolve_tiers
from services.tickets import TicketSigningError, publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

_shuffle_rng = random.SystemRandom()
GO_LIVE_LOCK_TTL_SECONDS = 30


async def execute_grand_shuffle(
    redis_client, client_id: str, event_id: Optional[str] = None, tenant_service=None
) -> dict:
    """Scramble the pre-drop holding pool and transition users.

    Users with tier1_queue are pushed to queue:{session_client}:auth_queue in randomized order.
    Users without tier1_queue are directly issued signed entry tickets.
    Future shoppers bypass the holding pool.

    A short Redis lock makes the transition idempotent when the scheduler and a
    manual Go-Live call race each other.
    """
    lock_key = f"go_live_lock:{client_id}"
    acquired = await redis_client.set(lock_key, "1", nx=True, ex=GO_LIVE_LOCK_TTL_SECONDS)
    if not acquired:
        return {
            "status": "already_running",
            "message": f"Go-Live for {client_id} is already in progress.",
            "users_shuffled": 0,
            "users_queued": 0,
            "users_released": 0,
        }

    try:
        return await _execute_shuffle(redis_client, client_id, event_id, tenant_service)
    finally:
        try:
            await redis_client.delete(lock_key)
        except Exception as exc:
            logger.warning("Failed to release go-live lock for %s: %s", client_id, exc)


async def _execute_shuffle(
    redis_client, client_id: str, event_id: Optional[str], tenant_service=None
) -> dict:
    pool_keys = [f"lottery_pool:{client_id}"]
    if event_id and event_id != client_id:
        pool_keys.append(f"lottery_pool:{event_id}")

    waiting_users_set = set()
    for pk in pool_keys:
        members = await redis_client.smembers(pk)
        for m in members:
            waiting_users_set.add(m.decode("utf-8") if isinstance(m, bytes) else m)

    waiting_users = list(waiting_users_set)

    # Mark client and event drops as live
    await redis_client.set(f"event_active:{client_id}", "true")
    if event_id:
        await redis_client.set(f"event_active:{event_id}", "true")

    if not waiting_users:
        # Broadcast event live even if pool is empty
        await redis_client.publish(
            "bouncer_channel",
            json.dumps({"type": "event_live", "client_id": client_id, "event_id": event_id or client_id}),
        )
        return {
            "status": "success",
            "message": f"Drop {client_id} is live (0 users in pool).",
            "users_shuffled": 0,
            "users_queued": 0,
            "users_released": 0,
        }

    # 1. THE SHUFFLE: cryptographically-seeded scramble neutralises bot camping
    _shuffle_rng.shuffle(waiting_users)

    # 2. Batch-read sessions (one round-trip instead of N serial round-trips)
    raw_sessions = await asyncio.gather(
        *(redis_client.hgetall(f"session:{session_id}") for session_id in waiting_users)
    )
    sessions = {
        session_id: decode_hash(raw)
        for session_id, raw in zip(waiting_users, raw_sessions)
    }

    # 3. Resolve each involved tenant's subscription (cache-first via registry)
    session_clients = {
        session.get("client_id") or client_id for session in sessions.values()
    }
    if tenant_service is not None:
        configs = {}
        for session_client in session_clients:
            configs[session_client] = await tenant_service.get_config(session_client) or {}
    else:
        raw_configs = await asyncio.gather(
            *(redis_client.hgetall(f"config:{session_client}") for session_client in session_clients)
        )
        configs = {
            session_client: decode_hash(raw)
            for session_client, raw in zip(session_clients, raw_configs)
        }

    # 4. Separate into Tier 1 (FIFO queue) vs Direct (Instant Ticket)
    queued = []
    direct = []

    pipeline = redis_client.pipeline()

    for session_id in waiting_users:
        session = sessions.get(session_id, {})
        session_client = session.get("client_id") or client_id
        s_tiers = resolve_tiers(session_client, configs.get(session_client, {}))

        if has_tier(s_tiers, "tier1_queue"):
            queued.append(session_id)
            pipeline.rpush(f"queue:{session_client}:auth_queue", session_id)
        else:
            direct.append(session_id)

    for pk in pool_keys:
        pipeline.delete(pk)

    await pipeline.execute()

    # 5. Broadcast to WebSockets that event is live
    await redis_client.publish(
        "bouncer_channel",
        json.dumps({
            "type": "event_live",
            "client_id": client_id,
            "event_id": event_id or client_id,
        }),
    )

    # 6. Release direct ticket holders
    released = 0
    for session_id in direct:
        session = sessions.get(session_id, {})
        session_client = session.get("client_id") or client_id
        try:
            await publish_entry_ticket(redis_client, session_id, tenant_service)
        except TicketSigningError as exc:
            logger.error("Skipping direct release for %s: %s", session_id, exc)
            continue
        released += 1
        await redis_client.incr(f"metrics:{session_client}:admitted_users")

    return {
        "status": "success",
        "message": f"Drop {client_id} is now LIVE.",
        "users_shuffled": len(waiting_users),
        "users_queued": len(queued),
        "users_released": released,
    }
