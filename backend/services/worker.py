import asyncio
import json
import logging
import time

from core import redis_keys as keys
from core.client_config import is_suspended, process_rate
from core.events import event_ids_from_config
from core.tiers import has_tier, resolve_tiers
from services import heartbeat
from services.admission import admit_batch
from services.tickets import TicketSigningError, publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

TICK_SECONDS = 0.05
MAX_EVENTS_PER_CLIENT = 10


async def _drain_lane(redis_client, tenant_service, client_id: str, event_id: str, lane: str, rate: float):
    """Admit up to this replica's share of the tenant's configured rate."""
    admitted = await admit_batch(
        redis_client,
        window_key=keys.admission_window(client_id, event_id, lane),
        queue_key=keys.queue(client_id, event_id, lane),
        process_rate=rate,
    )
    if not admitted:
        return 0

    delivered = []
    for session_id in admitted:
        try:
            await publish_entry_ticket(redis_client, session_id, tenant_service)
        except TicketSigningError as exc:
            # Do not lose the shopper: put them back at the head of their lane.
            logger.error(
                "Ticket signing failed for %s in %s/%s/%s; requeueing: %s",
                session_id,
                client_id,
                event_id,
                lane,
                exc,
            )
            await redis_client.lpush(keys.queue(client_id, event_id, lane), session_id)
            break
        delivered.append(session_id)

    if delivered:
        await redis_client.incr(keys.metric(client_id, event_id, "admitted_users"), len(delivered))
        await redis_client.publish(
            "bouncer_channel",
            json.dumps(
                {
                    "type": "queue_progress",
                    "client_id": client_id,
                    "event_id": event_id,
                    "lane": lane,
                    "cleared_count": len(delivered),
                }
            ),
        )
    return len(delivered)


async def run_multi_tenant_dispatcher(tenant_service):
    """Dynamic multi-tenant queue dispatcher.

    Pops users from event-scoped queues at the tenant's configured
    ``process_rate`` (users/second):

      - queue:{client_id}:{event_id}:fast_lane
      - queue:{client_id}:{event_id}:auth_queue

    The rate is enforced through a Redis sliding window shared by every
    replica, so three replicas admit the configured rate in total, not 3x it.
    """
    print("🚀 MULTI-TENANT QUEUE DISPATCHER STARTED", flush=True)

    redis_client = tenant_service.redis
    last_beat = 0.0

    while True:
        now = time.monotonic()
        if now - last_beat >= heartbeat.WORKER_BEAT_INTERVAL_SECONDS:
            await heartbeat.beat(redis_client)
            last_beat = now

        try:
            client_set = await tenant_service.active_client_ids()

            for client_id in client_set:
                cfg = await tenant_service.get_config(client_id) or {}
                if is_suspended(cfg):
                    continue

                tiers = resolve_tiers(client_id, cfg)
                if not has_tier(tiers, "tier1_queue"):
                    continue

                rate = process_rate(cfg)

                for event_id in event_ids_from_config(cfg)[:MAX_EVENTS_PER_CLIENT]:
                    # Fast lane takes priority over the standard queue.
                    for lane in ("fast_lane", "auth_queue"):
                        await _drain_lane(redis_client, tenant_service, client_id, event_id, lane, rate)

        except Exception as e:
            logger.error(f"Multi-tenant dispatcher error: {e}")

        await asyncio.sleep(TICK_SECONDS)
