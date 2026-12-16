"""Supabase Auth token verification (Step 1.10).

Bouncer does not own shopper identities. The client's storefront signs the
shopper in with Supabase Auth (Google, magic link, password, ...) and forwards
the resulting access token. Bouncer verifies it here and issues its own
short-lived fast-pass token bound to the tenant.

Two verification modes:

  * **JWKS (preferred)** -- Supabase's asymmetric signing keys. Set
    ``SUPABASE_URL``; the JWKS URL is derived. Keys are cached by PyJWT.
  * **HS256 (legacy)** -- the project's JWT secret in ``SUPABASE_JWT_SECRET``.

Identity is deliberately stateless: only the opaque ``sub`` claim is carried
into queue sessions. No shopper PII is written to Bouncer's database, so there
are no user rows to protect with RLS -- those live in Supabase's own ``auth``
schema, which already enforces RLS.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import jwt
from jwt import PyJWKClient

from core.config import (
    SUPABASE_AUDIENCE,
    SUPABASE_ISSUER,
    SUPABASE_JWKS_URL,
    SUPABASE_JWT_SECRET,
    SUPABASE_LEEWAY_SECONDS,
    SUPABASE_URL,
)

logger = logging.getLogger("uvicorn.error")

_ASYMMETRIC_ALGORITHMS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"}
_jwks_client: Optional[PyJWKClient] = None


class ShopperAuthError(RuntimeError):
    """Raised when a shopper identity token cannot be trusted."""


@dataclass(frozen=True)
class ShopperIdentity:
    subject: str
    email: Optional[str] = None
    provider: str = "supabase"
    claims: dict = field(default_factory=dict)


def jwks_url() -> str:
    """Return the JWKS endpoint to use, or ``""`` for legacy HS256 mode.

    Precedence: an explicit ``SUPABASE_JWKS_URL`` always wins. Otherwise the URL
    is derived from ``SUPABASE_URL`` -- unless an explicit
    ``SUPABASE_JWT_SECRET`` is also set, which means the project still signs
    tokens with the legacy shared secret.
    """
    if SUPABASE_JWKS_URL:
        return SUPABASE_JWKS_URL
    if SUPABASE_URL and not SUPABASE_JWT_SECRET:
        return f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json"
    return ""


def supabase_configured() -> bool:
    return bool(jwks_url() or SUPABASE_JWT_SECRET or SUPABASE_URL)


def _get_jwks_client() -> PyJWKClient:
    global _jwks_client
    url = jwks_url()
    if not url:
        raise ShopperAuthError("Supabase JWKS URL is not configured")
    if _jwks_client is None or getattr(_jwks_client, "uri", None) != url:
        _jwks_client = PyJWKClient(url, cache_keys=True)
    return _jwks_client


def _decode_options() -> dict:
    return {
        "require": ["sub", "exp"],
        "leeway": SUPABASE_LEEWAY_SECONDS,
    }


def verify_supabase_token(token: str) -> ShopperIdentity:
    """Verify a Supabase access token and return its identity."""
    if not token:
        raise ShopperAuthError("Missing identity token")
    if not supabase_configured():
        raise ShopperAuthError("Shopper authentication is not configured")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise ShopperAuthError("Malformed identity token") from exc

    algorithm = header.get("alg") or ""
    decode_kwargs = {
        "algorithms": [algorithm],
        "audience": SUPABASE_AUDIENCE or None,
        "options": _decode_options(),
    }
    if SUPABASE_ISSUER:
        decode_kwargs["issuer"] = SUPABASE_ISSUER

    try:
        if jwks_url():
            if algorithm not in _ASYMMETRIC_ALGORITHMS and algorithm != "HS256":
                raise ShopperAuthError(f"Unsupported identity token algorithm: {algorithm}")
            signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
            payload = jwt.decode(token, signing_key.key, **decode_kwargs)
        else:
            # Legacy shared-secret mode is HS256 only.
            if algorithm != "HS256":
                raise ShopperAuthError("Unsupported identity token algorithm")
            payload = jwt.decode(token, SUPABASE_JWT_SECRET, **decode_kwargs)
    except ShopperAuthError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise ShopperAuthError("Identity token has expired") from exc
    except jwt.PyJWTError as exc:
        raise ShopperAuthError("Invalid identity token") from exc
    except Exception as exc:  # JWKS fetch / network failures
        logger.error("Supabase JWKS verification failed: %s", exc)
        raise ShopperAuthError("Identity provider is temporarily unavailable") from exc

    subject = payload.get("sub")
    if not subject:
        raise ShopperAuthError("Identity token is missing a subject")

    app_metadata = payload.get("app_metadata") or {}
    provider = payload.get("provider") or app_metadata.get("provider") or "supabase"

    return ShopperIdentity(
        subject=str(subject),
        email=payload.get("email"),
        provider=str(provider),
        claims=payload,
    )
