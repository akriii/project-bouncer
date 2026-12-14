"""Tenant secret generation and encryption-at-rest helpers.

Bouncer must keep tenant signing secrets recoverable (they are HMAC keys used to
sign entry tickets and verify intent tokens), so they cannot be hashed. They are
encrypted with a Fernet key supplied through ``BOUNCER_ENCRYPTION_KEY``.

Demo mode is the only place where a deterministic development key is allowed, so
``docker compose up`` and the local test suite work without provisioning a key.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets as _secrets

from cryptography.fernet import Fernet, InvalidToken

from core.config import BOUNCER_ENCRYPTION_KEY
from core.tiers import demo_mode_enabled

logger = logging.getLogger("uvicorn.error")

_DEMO_KEY_SEED = b"project-bouncer-demo-encryption-key-v1"


def _key_material() -> bytes:
    configured = (os.environ.get("BOUNCER_ENCRYPTION_KEY") or BOUNCER_ENCRYPTION_KEY or "").strip()
    if configured:
        # Fail loudly on a malformed key instead of encrypting with junk.
        try:
            Fernet(configured.encode("ascii"))
        except (ValueError, TypeError) as exc:
            raise RuntimeError("BOUNCER_ENCRYPTION_KEY is not a valid Fernet key") from exc
        return configured.encode("ascii")

    if demo_mode_enabled():
        return base64.urlsafe_b64encode(hashlib.sha256(_DEMO_KEY_SEED).digest())

    raise RuntimeError(
        "BOUNCER_ENCRYPTION_KEY is required outside demo mode to encrypt tenant secrets"
    )


def _cipher() -> Fernet:
    return Fernet(_key_material())


def validate_encryption_key() -> None:
    """Fail fast at startup when the configured key is malformed."""
    _cipher()


def generate_secret() -> str:
    """Generate a tenant signing secret (URL-safe, 256 bits of entropy)."""
    return _secrets.token_urlsafe(32)


def encrypt_secret(plaintext: str) -> str:
    return _cipher().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    try:
        return _cipher().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError("Stored tenant secret could not be decrypted") from exc


def secret_prefix(secret: str | None) -> str:
    """Short, non-sensitive identifier shown in dashboards."""
    if not secret:
        return ""
    return secret[:8]


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left or "", right or "")
