"""Atomic Tier 3 pre-drop holding-pool entry.

``/join`` used to check ``event_active`` and then add to the holding pool in
separate Redis calls. A concurrent Go-Live could set the live flag, snapshot
the pool, and delete it between those calls, losing or stranding the visitor.
The Lua script below makes the live check, pool membership and full session
hash write one atomic Redis operation, so every pool member always has its
tenant metadata and no post-live join can enter the pool.
"""

from __future__ import annotations

JOIN_HOLDING_LUA = """
-- BQ_HOLDING_JOIN
local active = KEYS[1]
local pool = KEYS[2]
local session = KEYS[3]
local session_id = ARGV[1]
local ttl = tonumber(ARGV[2])
if redis.call('EXISTS', active) == 1 then
  return 0
end
redis.call('SADD', pool, session_id)
local i = 3
while i <= #ARGV do
  redis.call('HSET', session, ARGV[i], ARGV[i + 1])
  i = i + 2
end
redis.call('EXPIRE', session, ttl)
return 1
"""


async def join_holding_pool(
    redis_client,
    *,
    client_id: str,
    event_id: str,
    session_id: str,
    fields: dict,
    ttl: int,
) -> bool:
    """Atomically join the holding pool when the event is not live.

    Returns ``True`` when the session was placed in the pool, or ``False`` when
    Go-Live already marked the event live (the caller should use the live queue
    or direct-release path).
    """
    from core import redis_keys as keys

    args: list = [session_id, int(ttl)]
    for field, value in fields.items():
        if value is None:
            continue
        args.extend([field, str(value)])

    result = await redis_client.eval(
        JOIN_HOLDING_LUA,
        3,
        keys.event_active(client_id, event_id),
        keys.lottery_pool(client_id, event_id),
        keys.session(session_id),
        *args,
    )
    try:
        return int(result or 0) == 1
    except (TypeError, ValueError):
        return bool(result)
