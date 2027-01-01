import asyncio
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.config import (
    CORS_ORIGINS,
    DATABASE_URL,
    REDIS_CONNECT_TIMEOUT,
    REDIS_SOCKET_TIMEOUT,
    REDIS_URL,
    validate_runtime_secrets,
)
from core.crypto import validate_encryption_key
from core.logging_config import configure_logging
from core.tiers import demo_mode_enabled
from db.session import dispose as dispose_database, init_engine, ping as ping_database, session_factory
from middleware.observability import RequestContextMiddleware
from repositories.postgres import PostgresTenantRepository
from repositories.redis_backend import RedisTenantRepository
from services.billing import run_billing_scheduler
from services.billing_context import build_billing_service
from services.tenant_service import TenantService, ensure_demo_client
from services.worker import run_multi_tenant_dispatcher
from services.scheduler import run_auto_start_scheduler
from services.connection_manager import manager
from services.sessions import run_session_reconciler
from routers import shopper_auth, queue, waiting_room, admin, admin_billing, billing, client, ops

configure_logging()

logger = logging.getLogger("uvicorn.error")


def _describe_target(url: str, default_port: int) -> str:
    """Host:port only -- never log credentials embedded in connection strings."""
    try:
        parts = urlsplit(url)
        if not parts.hostname:
            return "configured"
        return f"{parts.hostname}:{parts.port or default_port}"
    except Exception:
        return "configured"


def _error_summary(exc: Exception) -> str:
    line = str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__
    return line[:240]


async def _wait_for_redis(redis) -> None:
    attempt = 0
    while True:
        attempt += 1
        try:
            await redis.ping()
            print("Connected to Redis successfully.")
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if attempt == 1 or attempt % 5 == 0:
                print(f"Waiting for Redis... (attempt {attempt}): {_error_summary(exc)}")
            await asyncio.sleep(1)


async def _wait_for_database() -> None:
    attempt = 0
    while True:
        attempt += 1
        try:
            await ping_database()
            print("Connected to Postgres successfully.")
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if attempt == 1 or attempt % 5 == 0:
                print(f"Waiting for Postgres... (attempt {attempt}): {_error_summary(exc)}")
            await asyncio.sleep(1)


def _build_tenant_repository(app: FastAPI):
    """Postgres is the source of truth; Redis-only storage is a demo fallback."""
    if DATABASE_URL:
        return PostgresTenantRepository(session_factory())

    if not demo_mode_enabled():
        raise RuntimeError(
            "DATABASE_URL is required outside demo mode: the durable tenant registry needs Postgres"
        )

    logger.warning(
        "DATABASE_URL is not set: using Redis-only tenant storage. "
        "Tenants will not survive a Redis flush. Set DATABASE_URL for durability."
    )
    return RedisTenantRepository(app.state.redis)


async def _background_startup(app: FastAPI, tenant_service: TenantService) -> None:
    """Connect dependencies and start workers *after* uvicorn binds the port.

    Uvicorn runs lifespan startup before it opens the listening socket, and
    Render's port scanner requires a listener within its timeout. Blocking this
    coroutine on Redis/Postgres retries (or anything slow) can therefore fail the
    deploy with "no open ports detected". The server is reachable immediately;
    /health answers 503 "starting" until this task marks startup complete.
    """
    try:
        await _wait_for_redis(app.state.redis)
        if DATABASE_URL:
            await _wait_for_database()

        try:
            await tenant_service.sync_active_clients()
        except Exception as exc:
            logger.error("Failed to rebuild the active-client projection: %s", exc)

        if demo_mode_enabled():
            try:
                await ensure_demo_client(tenant_service)
            except Exception as exc:
                logger.error("Failed to seed the demo tenant: %s", exc)

        # Wire shared Redis connection to WebSocket manager
        manager.set_redis(app.state.redis)

        app.state.background_tasks = [
            asyncio.create_task(run_multi_tenant_dispatcher(tenant_service)),
            asyncio.create_task(run_auto_start_scheduler(app.state.redis, tenant_service)),
            asyncio.create_task(manager.listen_to_redis()),
            asyncio.create_task(run_session_reconciler(app.state.redis, tenant_service)),
            asyncio.create_task(run_billing_scheduler(app.state.redis, app.state.billing_service)),
        ]
        app.state.startup_complete = True
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        app.state.startup_error = _error_summary(exc)
        logger.error("Background startup failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast in production if placeholder secrets are still in use.
    validate_runtime_secrets()
    validate_encryption_key()

    app.state.startup_complete = False
    app.state.startup_error = None
    app.state.background_tasks = []

    # Client/engine construction is lazy (no network I/O until used), so the
    # port can bind before Redis and Postgres are contacted.
    app.state.redis = aioredis.from_url(
        REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=REDIS_CONNECT_TIMEOUT,
        socket_timeout=REDIS_SOCKET_TIMEOUT,
        health_check_interval=30,
    )
    if DATABASE_URL:
        init_engine(DATABASE_URL)

    repository = _build_tenant_repository(app)
    tenant_service = TenantService(app.state.redis, repository)
    app.state.tenant_service = tenant_service
    app.state.billing_service = build_billing_service(tenant_service)

    logger.info(
        "Startup targets: redis=%s database=%s",
        _describe_target(REDIS_URL, 6379),
        _describe_target(DATABASE_URL, 5432) if DATABASE_URL else "none",
    )

    startup_task = asyncio.create_task(_background_startup(app, tenant_service))

    yield

    startup_task.cancel()
    tasks = [startup_task, *app.state.background_tasks]
    await asyncio.gather(*tasks, return_exceptions=True)
    await app.state.redis.aclose()
    if DATABASE_URL:
        await dispose_database()


app = FastAPI(title="Project Bouncer", lifespan=lifespan)


@app.exception_handler(RedisError)
async def redis_exception_handler(request: Request, exc: RedisError):
    """Return a clean 503 instead of leaking Redis details to shoppers."""
    logger.error("Redis error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Queue backend temporarily unavailable. Please retry shortly."},
    )


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError):
    """Keep database failures opaque and retryable."""
    logger.error("Database error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "Tenant registry temporarily unavailable. Please retry shortly."},
    )


app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:8001",
        *CORS_ORIGINS,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Added last so it wraps CORS and exception handling: every response (including
# 500s) carries a request id and is counted exactly once.
app.add_middleware(RequestContextMiddleware)

# Connect all the separated routing files to the main app
app.include_router(shopper_auth.router)
app.include_router(queue.router)
app.include_router(waiting_room.router)
app.include_router(admin.router)
app.include_router(admin_billing.router)
app.include_router(billing.router)
app.include_router(client.router)
app.include_router(ops.router)
