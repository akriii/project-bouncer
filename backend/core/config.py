# backend/core/config.py
import logging
import os
from dotenv import load_dotenv
from pathlib import Path

from core.utils import parse_bool

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

logger = logging.getLogger("uvicorn.error")

DEFAULT_SECRET_KEY = "super_secret_jwt_key_bouncer_2026"
DEFAULT_INTENT_SECRET_KEY = "bouncer-shared-intent-secret-key-2026"
DEFAULT_ADMIN_PASSWORD = "admin"

SECRET_KEY = os.environ.get("SECRET_KEY", DEFAULT_SECRET_KEY)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin").strip()
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", DEFAULT_ADMIN_PASSWORD).strip()
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379")
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
BOUNCER_ENCRYPTION_KEY = os.environ.get("BOUNCER_ENCRYPTION_KEY", "").strip()

VALID_LANES = {"fast_lane", "auth_queue", "holding_pool"}
DEV_USERS = {"test_user": "pwd"}

INTENT_SECRET_KEY = os.environ.get("INTENT_SECRET_KEY", DEFAULT_INTENT_SECRET_KEY)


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
