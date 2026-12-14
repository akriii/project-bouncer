import asyncio
import json
import logging

from core.client_config import is_suspended, process_rate
from core.tiers import has_tier, resolve_tiers
from services.tickets import TicketSigningError, publish_entry_ticket

logger = logging.getLogger("uvicorn.error")

TICK_SECONDS = 0.05
MAX_POPS_PER_TICK = 2_000


async def run_multi_tenant_dispatcher(tenant_service):
    """Dynamic multi-tenant queue dispatcher.

    Pops users from isolated per-client queues at the tenant's configured
    ``process_rate`` (users/second):

      - queue:{client_id}:fast_lane
      - queue:{client_id}:auth_queue

    Increments metrics:{client_id}:admitted_users and emits scoped progress
    broadcasts. Legacy unpartitioned queues are intentionally no longer drained.
    Config is read through the tenant registry, so Postgres is only touched on a
    cache miss.
    """
    print("🚀 MULTI-TENANT QUEUE DISPATCHER STARTED", flush=True)

    redis_client = tenant_service.redis

    while True:
        try:
            client_set = await tenant_service.active_client_ids()

            for client_id in client_set:
                cfg = await tenant_service.get_config(client_id) or {}
                if is_suspended(cfg):
                    continue

                tiers = resolve_tiers(client_id, cfg)

                if not has_tier(tiers, "tier1_queue"):
                    continue

                # Convert users/second into a per-tick budget. At the default
                # 20/sec this pops one user per lane per 50ms tick.
                budget = max(1, int(process_rate(cfg) * TICK_SECONDS))
                budget = min(budget, MAX_POPS_PER_TICK)

                # Fast lane takes priority over standard auth queue
                for lane in ("fast_lane", "auth_queue"):
                    queue_key = f"queue:{client_id}:{lane}"
                    popped = []

                    for _ in range(budget):
                        next_user = await redis_client.lpop(queue_key)
                        if not next_user:
                            break

                        session_id = next_user.decode("utf-8") if isinstance(next_user, bytes) else next_user
                        try:
                            await publish_entry_ticket(redis_client, session_id, tenant_service)
                        except TicketSigningError as exc:
                            # Do not lose the shopper: put them back at the head
                            # of their lane and stop draining this lane for now.
                            logger.error(
                                "Ticket signing failed for %s in %s; requeueing: %s",
                                session_id,
                                queue_key,
                                exc,
                            )
                            await redis_client.lpush(queue_key, session_id)
                            break

                        popped.append(session_id)

                    if popped:
                        await redis_client.incr(f"metrics:{client_id}:admitted_users", len(popped))
                        await redis_client.publish(
                            "bouncer_channel",
                            json.dumps({
                                "type": "queue_progress",
                                "client_id": client_id,
                                "lane": lane,
                                "cleared_count": len(popped),
                            }),
                        )

        except Exception as e:
            logger.error(f"Multi-tenant dispatcher error: {e}")

        await asyncio.sleep(TICK_SECONDS)
