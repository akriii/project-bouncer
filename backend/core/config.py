# backend/core/config.py
import logging
import os
from dotenv import load_dotenv
from pathlib import Path

from core.utils import normalize_database_url, parse_bool, parse_int

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

logger = logging.getLogger("uvicorn.error")

ENVIRONMENT = (os.environ.get("BOUNCER_ENV") or "development").strip().lower() or "development"
IS_PRODUCTION = ENVIRONMENT in {"production", "staging"}

DEFAULT_SECRET_KEY = "super_secret_jwt_key_bouncer_2026"
DEFAULT_INTENT_SECRET_KEY = "bouncer-shared-intent-secret-key-2026"
DEFAULT_ADMIN_PASSWORD = "admin"

SECRET_KEY = os.environ.get("SECRET_KEY", DEFAULT_SECRET_KEY)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD).strip()
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
# Bound every connection attempt and command so a slow/unreachable Redis cannot
# hang startup, health checks, or requests on platforms like Render.
REDIS_CONNECT_TIMEOUT = parse_int(os.environ.get("REDIS_CONNECT_TIMEOUT"), 3)
REDIS_SOCKET_TIMEOUT = parse_int(os.environ.get("REDIS_SOCKET_TIMEOUT"), 5)
DATABASE_URL = normalize_database_url(os.environ.get("DATABASE_URL", ""))
BOUNCER_ENCRYPTION_KEY = os.environ.get("BOUNCER_ENCRYPTION_KEY", "").strip()

VALID_LANES = {"fast_lane", "auth_queue", "holding_pool"}
DEV_USERS = {"test_user": "pwd"}

INTENT_SECRET_KEY = os.environ.get("INTENT_SECRET_KEY", DEFAULT_INTENT_SECRET_KEY)

# Only these peers may supply caller IP headers (X-Forwarded-For / X-Real-IP).
# Defaults to loopback so a public client can never spoof its own address.
# docker-compose and production must add the load balancer / compose subnet.
DEFAULT_TRUSTED_PROXY_CIDRS = "127.0.0.1/32,::1/128"
TRUSTED_PROXY_CIDRS = os.environ.get("TRUSTED_PROXY_CIDRS", DEFAULT_TRUSTED_PROXY_CIDRS)

# Optional edge-set client IP header to prefer over X-Forwarded-For when the
# peer is a trusted proxy. Render sits behind Cloudflare, which overwrites
# CF-Connecting-IP at the edge; without this, walking X-Forwarded-For
# right-to-left picks Cloudflare's edge IP and collapses every shopper into one
# rate-limit bucket. Leave empty for local/Compose or non-Cloudflare proxies.
PLATFORM_CLIENT_IP_HEADER = (os.environ.get("PLATFORM_CLIENT_IP_HEADER") or "").strip().lower()

# Extra browser origins allowed to call the API (client storefronts, dashboards).
CORS_ORIGINS = [
    origin.strip()
    for origin in (os.environ.get("CORS_ORIGINS") or "").split(",")
    if origin.strip()
]

# --------------------------------------------------------------------- logging
# JSON logs are required to ship request ids and latency through Render's log
# drain. Local development keeps the human-readable uvicorn output.
LOG_FORMAT = (os.environ.get("LOG_FORMAT") or "").strip().lower() or (
    "json" if IS_PRODUCTION else "text"
)
LOG_LEVEL = (os.environ.get("LOG_LEVEL") or "INFO").strip().upper()
REQUEST_ID_HEADER = (os.environ.get("REQUEST_ID_HEADER") or "X-Request-ID").strip()

# Prometheus scrape protection. Empty means /metrics is public (acceptable on a
# private network) -- set it in production if the endpoint is internet-facing.
METRICS_TOKEN = (os.environ.get("METRICS_TOKEN") or "").strip()

# ------------------------------------------------------------------- database
# Connection budget: replicas x (DB_POOL_SIZE + DB_MAX_OVERFLOW). Supabase's
# transaction pooler multiplexes, so keep the per-replica pool small.
DB_POOL_SIZE = parse_int(os.environ.get("DB_POOL_SIZE"), 5)
DB_MAX_OVERFLOW = parse_int(os.environ.get("DB_MAX_OVERFLOW"), 5)
DB_POOL_TIMEOUT = parse_int(os.environ.get("DB_POOL_TIMEOUT"), 10)
DB_POOL_RECYCLE = parse_int(os.environ.get("DB_POOL_RECYCLE"), 1800)
DB_CONNECT_TIMEOUT = parse_int(os.environ.get("DB_CONNECT_TIMEOUT"), 10)
# Force NullPool even on a direct/session-pooler connection (useful for serverless
# or when an external pooler is doing the multiplexing).
DB_FORCE_NULL_POOL = parse_bool(os.environ.get("DB_FORCE_NULL_POOL"), default=False)

# ------------------------------------------------------------------- Supabase
# Step 1.10: real shopper identity. Supabase Auth issues access tokens; Bouncer
# verifies them and never stores shopper PII. Provide either a JWKS URL (new
# asymmetric signing keys, preferred) or the legacy project JWT secret.
SUPABASE_URL = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
SUPABASE_JWKS_URL = (os.environ.get("SUPABASE_JWKS_URL") or "").strip()
SUPABASE_JWT_SECRET = (os.environ.get("SUPABASE_JWT_SECRET") or "").strip()
# Service-role key is used only by the backend for private Supabase Storage
# (payment proof uploads and short-lived signed URLs). Never expose it to the
# frontend or commit it to source control.
SUPABASE_SERVICE_ROLE_KEY = (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
PAYMENT_PROOF_BUCKET = (os.environ.get("PAYMENT_PROOF_BUCKET") or "bouncer-payment-proofs").strip()
PAYMENT_PROOF_MAX_BYTES = parse_int(os.environ.get("PAYMENT_PROOF_MAX_BYTES"), 5 * 1024 * 1024)
PAYMENT_PROOF_SIGNED_URL_TTL_SECONDS = parse_int(
    os.environ.get("PAYMENT_PROOF_SIGNED_URL_TTL_SECONDS"), 300
)
SUPABASE_AUDIENCE = (os.environ.get("SUPABASE_AUDIENCE") or "authenticated").strip()
SUPABASE_ISSUER = (os.environ.get("SUPABASE_ISSUER") or "").strip() or (
    f"{SUPABASE_URL}/auth/v1" if SUPABASE_URL else ""
)
SUPABASE_LEEWAY_SECONDS = parse_int(os.environ.get("SUPABASE_LEEWAY_SECONDS"), 30)
# Deployments that do not sell pre-auth/fast-pass can run Tier 1 without shopper
# identity. Flip this on to make missing Supabase config a startup failure.
REQUIRE_SHOPPER_AUTH = parse_bool(os.environ.get("BOUNCER_REQUIRE_SHOPPER_AUTH"), default=False)

# --------------------------------------------------------------- billing/email
# Step 5 manual subscription billing. Emails are sent through Resend when
# configured; missing email config is logged and skipped rather than breaking
# payment review.
RESEND_API_KEY = (os.environ.get("RESEND_API_KEY") or "").strip()
EMAIL_FROM = (os.environ.get("EMAIL_FROM") or "").strip()
EMAIL_REPLY_TO = (os.environ.get("EMAIL_REPLY_TO") or "").strip()
PUBLIC_APP_URL = (os.environ.get("PUBLIC_APP_URL") or "http://localhost:5174").strip().rstrip("/")
PAYMENT_DUITNOW_QR_URL = (os.environ.get("PAYMENT_DUITNOW_QR_URL") or "").strip()
PAYMENT_DUITNOW_ID = (os.environ.get("PAYMENT_DUITNOW_ID") or "").strip()
PAYMENT_BANK_NAME = (os.environ.get("PAYMENT_BANK_NAME") or "").strip()
PAYMENT_BANK_ACCOUNT_NAME = (os.environ.get("PAYMENT_BANK_ACCOUNT_NAME") or "").strip()
PAYMENT_BANK_ACCOUNT_NUMBER = (os.environ.get("PAYMENT_BANK_ACCOUNT_NUMBER") or "").strip()
PAYMENT_SUPPORT_EMAIL = (os.environ.get("PAYMENT_SUPPORT_EMAIL") or EMAIL_FROM or "").strip()

VERSION = (
    os.environ.get("BOUNCER_VERSION")
    or os.environ.get("RENDER_GIT_COMMIT")
    or os.environ.get("GIT_COMMIT")
    or "dev"
).strip()



def demo_mode_enabled() -> bool:
    return parse_bool(os.environ.get("BOUNCER_DEMO_MODE"), default=False)


def validate_runtime_secrets() -> None:
    """Refuse to boot with known placeholder secrets outside demo mode.

    Failing fast at startup is safer than silently signing production tickets
    with a secret that is published in the README and source tree.
    """
    if demo_mode_enabled():
        logger.warning(
            "BOUNCER_DEMO_MODE is enabled: default_client shortcuts and dev users are active"
        )
        return

    problems = []
    if not SECRET_KEY or SECRET_KEY == DEFAULT_SECRET_KEY:
        problems.append("SECRET_KEY must be set to a unique value")
    if not ADMIN_PASSWORD or ADMIN_PASSWORD == DEFAULT_ADMIN_PASSWORD:
        problems.append("ADMIN_PASSWORD must be set to a non-default value")
    if not INTENT_SECRET_KEY or INTENT_SECRET_KEY == DEFAULT_INTENT_SECRET_KEY:
        problems.append("INTENT_SECRET_KEY must be set to a unique value")
    if not DATABASE_URL:
        problems.append("DATABASE_URL must point at Postgres/Supabase")
    if not BOUNCER_ENCRYPTION_KEY:
        problems.append("BOUNCER_ENCRYPTION_KEY must be set to encrypt tenant secrets at rest")

    if problems:
        raise RuntimeError(
            "Insecure backend configuration (set BOUNCER_DEMO_MODE=true only for local demos): "
            + "; ".join(problems)
        )

    if not (SUPABASE_JWKS_URL or SUPABASE_URL or SUPABASE_JWT_SECRET):
        logger.warning(
            "Supabase Auth is not configured: POST /login accepts client-signed pre-auth "
            "assertions only. Set SUPABASE_URL (recommended) or SUPABASE_JWKS_URL / "
            "SUPABASE_JWT_SECRET to also accept Supabase access tokens."
        )
