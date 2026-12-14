import asyncio
import logging
from contextlib import asynccontextmanager
import redis.asyncio as aioredis
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.config import DATABASE_URL, REDIS_URL, validate_runtime_secrets
from core.crypto import validate_encryption_key
from core.tiers import demo_mode_enabled
from db.session import dispose as dispose_database, init_engine, ping as ping_database, session_factory
from repositories.postgres import PostgresTenantRepository
from repositories.redis_backend import RedisTenantRepository
from services.tenant_service import TenantService, ensure_demo_client
from services.worker import run_multi_tenant_dispatcher
from services.scheduler import run_auto_start_scheduler
from services.connection_manager import manager
from routers import shopper_auth, queue, waiting_room, admin, client

logger = logging.getLogger("uvicorn.error")


async def _connect_redis(app: FastAPI):
    app.state.redis = aioredis.from_url(REDIS_URL, decode_responses=True)

    for attempt in range(15):
        try:
            await app.state.redis.ping()
            print("Connected to Redis successfully.")
            return
        except Exception as e:
            print(f"Waiting for Redis... ({attempt + 1}/15): {e}")
            await asyncio.sleep(1)

    raise RuntimeError("Could not connect to Redis after multiple attempts.")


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


async def _connect_database() -> None:
    for attempt in range(15):
        try:
            await ping_database()
            print("Connected to Postgres successfully.")
            return
        except Exception as e:
            print(f"Waiting for Postgres... ({attempt + 1}/15): {e}")
            await asyncio.sleep(1)

    raise RuntimeError("Could not connect to Postgres after multiple attempts.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast in production if placeholder secrets are still in use.
    validate_runtime_secrets()
    validate_encryption_key()

    await _connect_redis(app)

    if DATABASE_URL:
        init_engine(DATABASE_URL)
        await _connect_database()

    repository = _build_tenant_repository(app)
    tenant_service = TenantService(app.state.redis, repository)
    app.state.tenant_service = tenant_service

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

    dispatcher_task = asyncio.create_task(run_multi_tenant_dispatcher(tenant_service))
    scheduler_task = asyncio.create_task(run_auto_start_scheduler(app.state.redis, tenant_service))
    listener_task = asyncio.create_task(manager.listen_to_redis())

    yield

    listener_task.cancel()
    dispatcher_task.cancel()
    scheduler_task.cancel()
    await asyncio.gather(dispatcher_task, scheduler_task, listener_task, return_exceptions=True)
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


@app.get("/health")
async def health(request: Request):
    payload = {"status": "ok", "redis": "up"}
    try:
        await request.app.state.redis.ping()
    except Exception as exc:
        logger.error("Health check failed: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "redis": "down", "database": "unknown"},
        )

    if DATABASE_URL:
        try:
            await ping_database()
            payload["database"] = "up"
        except Exception as exc:
            logger.error("Database health check failed: %s", exc)
            return JSONResponse(
                status_code=503,
                content={"status": "unhealthy", "redis": "up", "database": "down"},
            )

    return payload


app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://localhost:8001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Connect all the separated routing files to the main app
app.include_router(shopper_auth.router)
app.include_router(queue.router)
app.include_router(waiting_room.router)
app.include_router(admin.router)
app.include_router(client.router)
