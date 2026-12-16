import asyncio
import logging
from typing import Optional
from datetime import datetime, timezone
from core import redis_keys as keys
from core.client_config import auto_start_enabled, pre_auth_window_hours
from core.time_utils import parse_start_time
from core.utils import parse_bool
from services.shuffle import execute_grand_shuffle

logger = logging.getLogger("uvicorn.error")

__all__ = ["parse_start_time", "compute_drop_stage", "run_auto_start_scheduler"]


def compute_drop_stage(client_config: dict, is_live: bool, now_ts: Optional[float] = None) -> dict:
    """Compute the current lifecycle stage for a client drop."""
    if now_ts is None:
        now_ts = datetime.now(timezone.utc).timestamp()

    start_time_val = client_config.get("start_time")
    pre_auth_hours = pre_auth_window_hours(client_config)

    if is_live:
        return {
            "stage": "Live",
            "pre_auth_window_hours": pre_auth_hours,
            "pre_auth_opens_at": None,
            "start_time_ts": None,
        }

    if not start_time_val:
        return {
            "stage": "Idle",
            "pre_auth_window_hours": pre_auth_hours,
            "pre_auth_opens_at": None,
            "start_time_ts": None,
        }

    try:
        start_ts = parse_start_time(start_time_val)
        opens_at_ts = start_ts - (pre_auth_hours * 3600)
        opens_at_iso = datetime.fromtimestamp(opens_at_ts, tz=timezone.utc).isoformat()

        if now_ts < opens_at_ts:
            stage = "Scheduled (Pre-Auth Closed)"
        elif opens_at_ts <= now_ts < start_ts:
            stage = "Pre-Auth Open"
        else:
            stage = "Ready (Pending Go-Live)"

        return {
            "stage": stage,
            "pre_auth_window_hours": pre_auth_hours,
            "pre_auth_opens_at": opens_at_iso,
            "start_time_ts": start_ts,
        }
    except Exception:
        return {
            "stage": "Scheduled",
            "pre_auth_window_hours": pre_auth_hours,
            "pre_auth_opens_at": None,
            "start_time_ts": None,
        }


async def run_auto_start_scheduler(redis_client, tenant_service, sync_interval_seconds: float = 60.0):
    """Background task running every 1 second to trigger scheduled drops."""
    print("⏰ AUTO-START DROP SCHEDULER STARTED", flush=True)

    loop = asyncio.get_running_loop()
    last_sync = 0.0

    while True:
        try:
            if loop.time() - last_sync >= sync_interval_seconds:
                await tenant_service.sync_active_clients()
                last_sync = loop.time()

            client_set = await tenant_service.active_client_ids()
            now_ts = datetime.now(timezone.utc).timestamp()

            for client_id in client_set:
                cfg = await tenant_service.get_config(client_id) or {}

                # Only the client's active drop can auto-start. A stale live flag
                # on a different event can no longer suppress this drop forever.
                event_id = cfg.get("event_id") or keys.EVENT_DEFAULT
                is_live = await redis_client.get(keys.event_active(client_id, event_id))
                if parse_bool(is_live, default=False):
                    continue

                if not auto_start_enabled(cfg):
                    continue

                start_time_val = cfg.get("start_time")
                if not start_time_val:
                    continue

                try:
                    target_ts = parse_start_time(start_time_val)
                    if now_ts >= target_ts:
                        print(
                            f"🎯 AUTO-TRIGGERING GRAND SHUFFLE FOR CLIENT: {client_id}/{event_id}",
                            flush=True,
                        )
                        await execute_grand_shuffle(
                            redis_client, client_id, event_id, tenant_service=tenant_service
                        )
                except Exception as e:
                    logger.error(f"Failed to evaluate schedule for client {client_id}: {e}")

        except Exception as e:
            logger.error(f"Scheduler loop error: {e}")

        await asyncio.sleep(1.0)
