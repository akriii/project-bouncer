import asyncio
import json
import logging
import random
from typing import Optional

from core import redis_keys as keys
from core.client_config import is_live_value
from core.events import event_ids_from_config, resolve_event_id
from core.redis_utils import decode_hash
from core.tiers import has_tier, resolve_tiers
from services.sessions import SESSION_TTL_SECONDS
from services.tickets import SessionNotFoundError, publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

_shuffle_rng = random.SystemRandom()
GO_LIVE_LOCK_TTL_SECONDS = 30
EVENT_ACTIVE_TTL_SECONDS = 24 * 3600
SHUFFLE_BATCH_SIZE = 500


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
    live event at a time; a second Go-Live returns ``already_live`` once the
    live event's pool is empty.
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
    active_key = keys.event_active(client_id, event)

    already_live = await redis_client.get(active_key)
    already_live = is_live_value(already_live)
    if already_live:
        # A live event with an empty pool is a completed Go-Live. A non-empty
        # pool means a previous drain failed partway; resume it below.
        existing_members = await redis_client.smembers(pool_key)
        if not existing_members:
            return {
                "status": "already_live",
                "message": f"Drop {client_id}/{event} is already live.",
                "event_id": event,
                "users_shuffled": 0,
                "users_queued": 0,
                "users_released": 0,
            }
    else:
        # Set the live flag BEFORE reading/draining the pool. Atomic join
        # scripts check this flag before adding to the pool, so no join can
        # enter after this point and every member read below is a complete
        # pre-live visitor with a full session hash.
        await redis_client.set(active_key, "true", ex=EVENT_ACTIVE_TTL_SECONDS)

    members = await redis_client.smembers(pool_key)
    waiting_users = [_decode(member) for member in members]

    if not waiting_users:
        if not already_live:
            await redis_client.publish(
                "bouncer_channel",
                json.dumps({"type": "event_live", "client_id": client_id, "event_id": event}),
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
    queued_enabled = has_tier(tiers, "tier1_queue")

    # 3. Validate tenant metadata. Expired or mismatched sessions are removed
    # from the pool instead of being resurrected with only a lane field.
    valid = []
    stale = []
    for session_id in waiting_users:
        session_info = sessions.get(session_id) or {}
        if not session_info or session_info.get("client_id") != client_id:
            stale.append(session_id)
            continue
        session_event = session_info.get("event_id")
        if session_event and session_event != event:
            stale.append(session_id)
            continue
        if session_info.get("lane") not in (None, "", "holding_pool"):
            stale.append(session_id)
            continue
        valid.append(session_id)

    if stale:
        logger.info(
            "Removing %s expired/stale holding-pool sessions for %s/%s",
            len(stale),
            client_id,
            event,
        )
        await redis_client.srem(pool_key, *stale)

    queued_count = 0
    released = 0

    if queued_enabled:
        queue_key = keys.queue(client_id, event, "auth_queue")
        for start in range(0, len(valid), SHUFFLE_BATCH_SIZE):
            chunk = valid[start : start + SHUFFLE_BATCH_SIZE]
            pipeline = redis_client.pipeline()
            for session_id in chunk:
                pipeline.rpush(queue_key, session_id)
                # The waiting-room WebSocket validates the lane stored in the
                # session hash, so it must move from holding_pool to auth_queue
                # in the same transaction that enqueues the session.
                pipeline.hset(keys.session(session_id), mapping={"lane": "auth_queue"})
                pipeline.expire(keys.session(session_id), SESSION_TTL_SECONDS)
                # Remove only after the queue/lane/expire writes are in the same
                # atomic pipeline. A crash leaves unprocessed members in the pool
                # so a retry can resume them.
                pipeline.srem(pool_key, session_id)
            await pipeline.execute()
            queued_count += len(chunk)

        await redis_client.delete(pool_key)

        # Broadcast only after queued sessions are actually in the queue and
        # their session lane has moved to auth_queue.
        if not already_live or queued_count:
            live_message = {
                "type": "event_live",
                "client_id": client_id,
                "event_id": event,
            }
            if queued_count:
                live_message["lane"] = "auth_queue"
            await redis_client.publish("bouncer_channel", json.dumps(live_message))
    else:
        # Direct-release clients do not switch lanes; they stay on their socket
        # until their targeted entry ticket arrives.
        if not already_live:
            await redis_client.publish(
                "bouncer_channel",
                json.dumps({"type": "event_live", "client_id": client_id, "event_id": event}),
            )

        failed = 0
        for session_id in valid:
            try:
                await publish_entry_ticket(redis_client, session_id, tenant_service)
            except SessionNotFoundError as exc:
                logger.info("Skipping expired direct-release session %s: %s", session_id, exc)
                await redis_client.srem(pool_key, session_id)
                continue
            except Exception as exc:
                # Keep the member in the pool so a manual Go-Live retry can
                # resume direct release instead of silently losing the visitor.
                logger.error(
                    "Direct release failed for %s in %s/%s; keeping in pool for retry: %s",
                    session_id,
                    client_id,
                    event,
                    exc,
                )
                failed += 1
                continue

            released += 1
            await redis_client.incr(keys.metric(client_id, event, "admitted_users"))
            await redis_client.srem(pool_key, session_id)

        if failed == 0:
            await redis_client.delete(pool_key)

    return {
        "status": "success",
        "message": (
            f"Drop {client_id}/{event} resumed live."
            if already_live
            else f"Drop {client_id}/{event} is now LIVE."
        ),
        "event_id": event,
        "users_shuffled": len(valid),
        "users_queued": queued_count,
        "users_released": released,
    }
