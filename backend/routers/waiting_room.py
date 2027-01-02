import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from core import redis_keys as keys
from core.config import VALID_LANES
from core.redis_utils import decode_hash
from services.connection_manager import manager

logger = logging.getLogger("uvicorn.error")

router = APIRouter()

HEARTBEAT_SECONDS = 25


@router.websocket("/ws/waiting-room/{lane}/{session_id}")
async def waiting_room_ws(websocket: WebSocket, lane: str, session_id: str):
    # Lookup session info from Redis to determine tenant client_id and event.
    raw_session = await manager.redis.hgetall(keys.session(session_id))
    session_info = decode_hash(raw_session)

    # Reject unknown/expired sessions, missing tenant metadata and lane spoofing
    # before accepting. Never fall back to another tenant like default_client.
    if (
        not session_info
        or not session_info.get("client_id")
        or lane not in VALID_LANES
        or session_info.get("lane") != lane
    ):
        await websocket.close(code=1008)
        return

    client_id = session_info["client_id"]
    event_id = session_info.get("event_id") or keys.EVENT_DEFAULT

    await manager.connect(session_id, websocket, lane, client_id=client_id, event_id=event_id)
    print(
        f"🔌 WEBSOCKET CONNECTED FOR: {session_id} "
        f"(client: {client_id}, event: {event_id}, lane: {lane})",
        flush=True,
    )

    try:
        # 1. Check if an entry ticket was already generated
        missed_message = await manager.redis.get(keys.ticket(session_id))
        if missed_message:
            if isinstance(missed_message, bytes):
                missed_message = missed_message.decode("utf-8")
            await websocket.send_text(missed_message)
        else:
            # 2. Send current position on initial connection
            if lane == "holding_pool":
                await websocket.send_json({
                    "status": "waiting",
                    "position": "Pending Lottery",
                    "lane": "holding_pool",
                    "client_id": client_id,
                    "event_id": event_id,
                })
            else:
                # Event-scoped FIFO. The legacy global ``lpos(lane, ...)``
                # fallback was removed: it made every tenant's position lookup
                # race against every other tenant's queue.
                pos = await manager.redis.lpos(
                    keys.queue(client_id, event_id, lane), session_id
                )
                initial_pos = (pos + 1) if pos is not None else 1
                await websocket.send_json({
                    "status": "waiting",
                    "position": initial_pos,
                    "lane": lane,
                    "client_id": client_id,
                    "event_id": event_id,
                })

        while True:
            try:
                # Keep socket open and accept any client pings. The timeout is
                # how we learn that a silent peer is gone; a dead replica then
                # lets the session reconciler clean up the heartbeat entry.
                await asyncio.wait_for(websocket.receive_text(), timeout=HEARTBEAT_SECONDS)
                # Refresh on client messages too: a chatty client must not be
                # able to reset the receive timeout and let its session expire.
                await manager.touch(session_id)
            except asyncio.TimeoutError:
                await manager.touch(session_id)
                await websocket.send_json({"status": "ping"})

    except WebSocketDisconnect:
        await manager.disconnect(session_id, websocket=websocket)
    except Exception as e:
        print(f"WEBSOCKET ERROR FOR {session_id}: {str(e)}", flush=True)
        await manager.disconnect(session_id, websocket=websocket)
