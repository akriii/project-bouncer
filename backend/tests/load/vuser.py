"""Virtual-user (VU) simulation for Bouncer waiting-room load tests.

Each VU walks the exact path a real visitor takes:

    1. ``POST /join`` with a tenant ``client_id`` (Tier 2 browser headers are
       always sent, and a tenant-signed Tier 3 ``X-Intent-Token`` is attached
       when a client secret is available).
    2. If the API answers with an ``entry_ticket`` directly (direct admission),
       the VU is cleared immediately.
    3. Otherwise it opens the waiting-room WebSocket
       ``/ws/waiting-room/{lane}/{session_id}`` and listens until the server
       sends ``{"status": "cleared", "entry_ticket": ...}``. When the VU hits
       its ``max_wait`` budget it is recorded as ``queued`` (still waiting, not
       an error).
    4. Optionally redeems the entry ticket at ``POST /tickets/redeem`` to
       exercise the single-use replay path.

Dependencies are ``httpx``, ``websockets`` and ``pyjwt`` - already present in
the backend runtime / test environment.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass
from typing import Optional

import httpx
import jwt
import websockets
import websockets.exceptions as ws_exceptions

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

OUTCOME_CLEARED = "cleared"
OUTCOME_QUEUED = "queued"
OUTCOME_JOIN_FAILED = "join_failed"
OUTCOME_WS_FAILED = "ws_failed"
OUTCOME_WS_ERROR = "ws_error"


@dataclass(slots=True)
class VUResult:
    """Outcome and timings for one simulated visitor."""

    index: int
    outcome: str
    lane: str = ""
    join_ms: Optional[float] = None
    ws_connect_ms: Optional[float] = None
    wait_s: Optional[float] = None
    join_status: Optional[int] = None
    cleared: bool = False
    error: Optional[str] = None
    error_detail: str = ""
    redeemed: Optional[bool] = None
    redeem_status: Optional[int] = None
    redeem_ms: Optional[float] = None


def http_to_ws(base_url: str) -> str:
    """Convert ``http(s)://host`` to ``ws(s)://host`` for WebSocket URLs."""
    url = base_url.rstrip("/")
    if url.startswith("https://"):
        return "wss://" + url[len("https://") :]
    if url.startswith("http://"):
        return "ws://" + url[len("http://") :]
    return url


def build_intent_token(
    secret: str,
    client_id: str,
    event_id: str = "default",
    subject: str = "loadtest-vu",
    ttl_s: int = 300,
) -> str:
    """Sign a single-use Tier 3 pre-cart intent token for one VU.

    Mirrors the claims consumed by ``POST /join``: ``type=pre_cart_intent``,
    exact ``client_id``, tenant-scoped ``event_id`` and a unique ``jti`` nonce.
    """
    now = int(time.time())
    payload = {
        "type": "pre_cart_intent",
        "client_id": client_id,
        "event_id": event_id or "default",
        "jti": uuid.uuid4().hex,
        "sub": subject,
        "iat": now,
        "exp": now + ttl_s,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _short(text: str, limit: int = 200) -> str:
    return (text or "").replace("\n", " ")[:limit]


async def simulate_vuser(
    index: int,
    *,
    client: httpx.AsyncClient,
    base_url: str,
    ws_base: str,
    client_id: str,
    return_to: Optional[str] = None,
    event_id: Optional[str] = None,
    intent_secret: Optional[str] = None,
    intent_event_id: str = "default",
    max_wait_s: float = 300.0,
    connect_timeout_s: float = 30.0,
    redeem: bool = False,
    start_event: Optional[asyncio.Event] = None,
    http_semaphore: Optional[asyncio.Semaphore] = None,
) -> VUResult:
    """Run one visitor lifecycle from ``/join`` to entry ticket."""
    result = VUResult(index=index, outcome=OUTCOME_JOIN_FAILED)

    if start_event is not None:
        await start_event.wait()

    headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Sec-Fetch-Mode": "cors",
    }
    if intent_secret:
        headers["X-Intent-Token"] = build_intent_token(
            intent_secret,
            client_id,
            event_id=intent_event_id,
            subject=f"loadtest-{index}",
        )

    body: dict = {"client_id": client_id}
    if return_to:
        body["return_to"] = return_to
    if event_id:
        body["event_id"] = event_id

    async def post_json(path: str, payload: dict, req_headers: dict) -> httpx.Response:
        if http_semaphore is not None:
            await http_semaphore.acquire()
        try:
            return await client.post(f"{base_url}{path}", json=payload, headers=req_headers)
        finally:
            if http_semaphore is not None:
                http_semaphore.release()

    # 1. Enter the queue -----------------------------------------------------
    join_started = time.perf_counter()
    try:
        response = await post_json("/join", body, headers)
    except Exception as exc:  # network / timeout / DNS / TLS
        result.join_ms = round((time.perf_counter() - join_started) * 1000, 2)
        result.outcome = OUTCOME_JOIN_FAILED
        result.error = f"join_network:{type(exc).__name__}"
        result.error_detail = _short(str(exc))
        return result

    result.join_ms = round((time.perf_counter() - join_started) * 1000, 2)
    result.join_status = response.status_code
    if response.status_code != 200:
        result.outcome = OUTCOME_JOIN_FAILED
        result.error = f"join_http_{response.status_code}"
        result.error_detail = _short(response.text)
        return result

    try:
        data = response.json()
    except Exception:
        result.outcome = OUTCOME_JOIN_FAILED
        result.error = "join_invalid_json"
        result.error_detail = _short(response.text)
        return result

    session_id = data.get("session_id")
    lane = data.get("lane") or ""
    result.lane = lane

    # Direct admission (client bought Tier 2/Tier 3 without the waiting room).
    ticket = data.get("entry_ticket")
    if ticket:
        result.outcome = OUTCOME_CLEARED
        result.cleared = True
        result.wait_s = 0.0
        await _maybe_redeem(result, ticket, post_json, headers, redeem)
        return result

    if not session_id or not lane:
        result.outcome = OUTCOME_JOIN_FAILED
        result.error = "join_missing_session"
        result.error_detail = _short(response.text)
        return result

    # 2. Wait in the room over WebSocket ------------------------------------
    ws_url = f"{ws_base}/ws/waiting-room/{lane}/{session_id}"
    deadline = time.monotonic() + max_wait_s
    ws_started = time.perf_counter()

    try:
        async with websockets.connect(
            ws_url,
            open_timeout=connect_timeout_s,
            close_timeout=2,
            ping_interval=None,
            max_size=2 * 1024 * 1024,
        ) as ws:
            result.ws_connect_ms = round((time.perf_counter() - ws_started) * 1000, 2)

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    result.outcome = OUTCOME_QUEUED
                    result.wait_s = round(time.perf_counter() - join_started, 3)
                    return result

                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=remaining)
                except asyncio.TimeoutError:
                    result.outcome = OUTCOME_QUEUED
                    result.wait_s = round(time.perf_counter() - join_started, 3)
                    return result
                except ws_exceptions.ConnectionClosed as exc:
                    result.outcome = OUTCOME_WS_ERROR
                    result.error = "ws_closed_before_clear"
                    result.error_detail = _short(str(exc))
                    return result

                try:
                    message = json.loads(raw)
                except Exception:
                    continue

                status = message.get("status")
                if status == "cleared":
                    result.cleared = True
                    result.outcome = OUTCOME_CLEARED
                    result.wait_s = round(time.perf_counter() - join_started, 3)
                    await _maybe_redeem(
                        result, message.get("entry_ticket"), post_json, headers, redeem
                    )
                    return result

                if status == "error":
                    result.outcome = OUTCOME_WS_ERROR
                    result.error = "ws_server_error"
                    result.error_detail = _short(str(message.get("message", "")))
                    return result

                # "waiting" (position/progress) and "ping" keep the loop open.
    except asyncio.TimeoutError:
        result.ws_connect_ms = None
        result.outcome = OUTCOME_WS_FAILED
        result.error = "ws_connect_timeout"
        result.error_detail = f"no WebSocket handshake within {connect_timeout_s}s"
        return result
    except Exception as exc:
        if result.ws_connect_ms is None:
            result.outcome = OUTCOME_WS_FAILED
            result.error = f"ws_connect:{type(exc).__name__}"
            result.error_detail = _short(str(exc))
        else:
            result.outcome = OUTCOME_WS_ERROR
            result.error = f"ws_read:{type(exc).__name__}"
            result.error_detail = _short(str(exc))
        return result


async def _maybe_redeem(
    result: VUResult,
    ticket: Optional[str],
    post_json,
    headers: dict,
    enabled: bool,
) -> None:
    if not enabled:
        return
    if not ticket:
        result.redeemed = False
        result.error = "redeem_missing_ticket"
        return
    started = time.perf_counter()
    try:
        response = await post_json(
            "/tickets/redeem",
            {"ticket": ticket},
            {"User-Agent": headers["User-Agent"]},
        )
        result.redeem_ms = round((time.perf_counter() - started) * 1000, 2)
        result.redeem_status = response.status_code
        result.redeemed = response.status_code == 200
        if not result.redeemed and not result.error:
            result.error = f"redeem_http_{response.status_code}"
            result.error_detail = _short(response.text)
    except Exception as exc:
        result.redeem_ms = round((time.perf_counter() - started) * 1000, 2)
        result.redeemed = False
        if not result.error:
            result.error = f"redeem_network:{type(exc).__name__}"
            result.error_detail = _short(str(exc))
