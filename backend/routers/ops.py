"""Operational endpoints: health, metrics, single-use ticket redemption (Step 1.9)."""

from __future__ import annotations

import logging
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from core.config import DATABASE_URL, METRICS_TOKEN, VERSION
from core.observability import (
    record_ticket_redeemed,
    record_ticket_rejected,
    render_prometheus,
)
from db.session import ping as ping_database
from services import heartbeat
from services.tenant_context import get_tenant_service
from services.tickets import TicketRedemptionError, redeem_entry_ticket

logger = logging.getLogger("uvicorn.error")

router = APIRouter()
security = HTTPBearer(auto_error=False)


class TicketRedeemRequest(BaseModel):
    ticket: str = Field(min_length=1, max_length=8192)


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)


@router.get("/health")
async def health(request: Request):
    """Liveness/readiness for Render, compose and uptime alerts.

    Redis or Postgres being down is a 503. A dead dispatcher is reported as
    ``degraded`` (HTTP stays 200 so a slow first heartbeat does not restart a
    healthy container) and should page separately.
    """
    checks: dict[str, dict] = {}

    if getattr(request.app.state, "startup_complete", True) is False:
        # Dependencies are still being contacted after the port bound. Report
        # unavailable so Render keeps waiting for readiness instead of routing.
        return JSONResponse(
            status_code=503,
            content={
                "status": "starting",
                "version": VERSION,
                "checks": {
                    "startup": {"status": "pending"},
                    "redis": {"status": "pending", "latency_ms": None},
                    "database": {"status": "pending", "latency_ms": None},
                    "worker": {"status": "degraded", "active_replicas": 0},
                },
            },
        )

    unhealthy = False

    redis_started = time.perf_counter()
    try:
        await request.app.state.redis.ping()
        checks["redis"] = {"status": "up", "latency_ms": _ms(redis_started)}
    except Exception as exc:
        logger.error("Health check failed for Redis: %s", exc)
        checks["redis"] = {"status": "down", "latency_ms": _ms(redis_started)}
        unhealthy = True

    if DATABASE_URL:
        db_started = time.perf_counter()
        try:
            await ping_database()
            checks["database"] = {"status": "up", "latency_ms": _ms(db_started)}
        except Exception as exc:
            logger.error("Health check failed for Postgres: %s", exc)
            checks["database"] = {"status": "down", "latency_ms": _ms(db_started)}
            unhealthy = True
    else:
        checks["database"] = {"status": "not_configured", "latency_ms": None}

    try:
        await heartbeat.prune(request.app.state.redis)
        replicas = await heartbeat.live_replicas(request.app.state.redis)
    except Exception:
        replicas = 0
    checks["worker"] = {
        "status": "up" if replicas > 0 else "degraded",
        "active_replicas": replicas,
    }

    status = "unhealthy" if unhealthy else ("degraded" if replicas == 0 else "ok")
    payload = {"status": status, "version": VERSION, "checks": checks}
    return JSONResponse(status_code=503 if unhealthy else 200, content=payload)


@router.get("/metrics")
async def metrics(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
):
    if METRICS_TOKEN:
        if credentials is None or credentials.credentials != METRICS_TOKEN:
            raise HTTPException(status_code=401, detail="Metrics token required")
    return PlainTextResponse(render_prometheus(), media_type="text/plain; version=0.0.4")


@router.post("/tickets/redeem")
async def redeem_ticket(
    request: Request,
    body: Optional[TicketRedeemRequest] = None,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
):
    """Consume an entry ticket exactly once.

    The store backend can also verify the ticket locally with its own secret;
    calling this endpoint is what makes redemption single-use across every
    storefront replica.
    """
    token = credentials.credentials if credentials else (body.ticket if body else "")
    try:
        payload = await redeem_entry_ticket(
            request.app.state.redis,
            token,
            get_tenant_service(request),
        )
    except TicketRedemptionError as exc:
        record_ticket_rejected()
        raise HTTPException(status_code=exc.status_code, detail=str(exc))

    record_ticket_redeemed()
    return {
        "valid": True,
        "client_id": payload.get("client_id"),
        "session_id": payload.get("session_id"),
        "event_id": payload.get("event_id"),
        "user_id": payload.get("user_id"),
        "expires_at": payload.get("exp"),
    }
