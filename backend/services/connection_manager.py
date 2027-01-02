import asyncio
import json
import logging
from fastapi import WebSocket
import redis.asyncio as redis
from core.config import REDIS_URL
from core import redis_keys as keys
from services import sessions

logger = logging.getLogger("uvicorn.error")


class ConnectionManager:
    def __init__(self):
        self.active_connections = {}
        self.redis = redis.from_url(REDIS_URL, decode_responses=True)

    def set_redis(self, redis_client):
        self.redis = redis_client

    async def connect(
        self,
        session_id: str,
        websocket: WebSocket,
        lane: str,
        client_id: str,
        event_id: str = keys.EVENT_DEFAULT,
    ):
        await websocket.accept()
        self.active_connections[session_id] = {
            "ws": websocket,
            "lane": lane,
            "client_id": client_id,
            "event_id": event_id,
        }
        # Liveness is a heartbeat score, not a set membership: a crashed replica
        # can no longer leave permanent ghost shoppers in the dashboards.
        await sessions.refresh_session(self.redis, client_id, session_id)

    async def touch(self, session_id: str):
        """Refresh a connection's heartbeat and session hash TTL while open."""
        conn = self.active_connections.get(session_id)
        client_id = conn.get("client_id") if conn else None
        if conn and client_id:
            await sessions.refresh_session(self.redis, client_id, session_id)

    async def disconnect(self, session_id: str, websocket=None):
        conn = self.active_connections.get(session_id)
        client_id = None
        if conn is not None:
            # A lane transition closes the old socket and immediately opens a
            # new one for the same session. The old handler must not evict the
            # replacement connection when its close event arrives.
            if websocket is not None and conn.get("ws") is not websocket:
                return
            client_id = conn.get("client_id")
            del self.active_connections[session_id]
        if client_id:
            await sessions.forget(self.redis, client_id, session_id)

    async def listen_to_redis(self):
        """Fan out Redis pub/sub messages to connected WebSockets.

        Reconnects with a short backoff because a dropped pub/sub connection
        would otherwise silently stop all queue position updates.
        """
        while True:
            try:
                pubsub = self.redis.pubsub()
                await pubsub.subscribe("bouncer_channel")
                async for message in pubsub.listen():
                    if message.get("type") != "message":
                        continue
                    try:
                        data = json.loads(message["data"])
                    except Exception:
                        logger.warning("Ignoring malformed pub/sub payload")
                        continue
                    await self._dispatch(data)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Redis pub/sub listener error; reconnecting in 1s: %s", exc)
                await asyncio.sleep(1)

    async def _dispatch(self, data: dict):
        msg_type = data.get("type")
        target_session = data.get("session_id")

        # Direct session message (e.g. clearance ticket)
        if target_session and target_session in self.active_connections:
            ws = self.active_connections[target_session]["ws"]
            try:
                await ws.send_json(data)
            except Exception:
                await self.disconnect(target_session, websocket=ws)

        # Queue progress broadcast: decrement position for waiting users in the
        # matching client, event and lane. Event scoping matters: two tenants (or
        # two drops) can share a lane label but never a queue.
        elif msg_type == "queue_progress":
            msg_client = data.get("client_id")
            msg_event = data.get("event_id")
            lane = data.get("lane")
            progress = data.get("cleared_count", 1)
            stale_sessions = []
            for s_id, conn in list(self.active_connections.items()):
                if conn.get("lane") != lane:
                    continue
                if msg_client and conn.get("client_id") != msg_client:
                    continue
                if msg_event and conn.get("event_id", keys.EVENT_DEFAULT) != msg_event:
                    continue
                try:
                    await conn["ws"].send_json({
                        "status": "waiting",
                        "progress": progress,
                    })
                except Exception:
                    stale_sessions.append(s_id)
            for s_id in stale_sessions:
                await self.disconnect(s_id)

        # Event live notification for holding pool users
        elif msg_type == "event_live":
            msg_client = data.get("client_id")
            event_id = data.get("event_id") or keys.EVENT_DEFAULT
            stale_sessions = []
            for s_id, conn in list(self.active_connections.items()):
                if conn.get("lane") != "holding_pool":
                    continue
                if msg_client and conn.get("client_id") != msg_client:
                    continue
                if conn.get("event_id", keys.EVENT_DEFAULT) != event_id:
                    continue
                payload = {
                    "status": "waiting",
                    "message": f"Event {event_id} is now live! Entering queue...",
                }
                if data.get("lane"):
                    payload["lane"] = data["lane"]
                try:
                    await conn["ws"].send_json(payload)
                except Exception:
                    stale_sessions.append(s_id)
            for s_id in stale_sessions:
                await self.disconnect(s_id)


manager = ConnectionManager()
