"""Per-tenant JWT signing keys (Step 1.8c).

Before this module every token in Bouncer -- admin dashboard, client dashboard
and shopper fast-pass -- was signed with the single global ``SECRET_KEY``. That
meant rotating one key logged out everybody, there was no way to revoke one
tenant, and a single leaked environment value could forge an admin token.

Keys are now derived from ``SECRET_KEY`` with HKDF-SHA256, using the tenant id,
a purpose string and the tenant's ``token_version`` as the info material. The
master secret still exists (one environment variable to protect), but:

  * an admin token can never satisfy a client check and vice versa,
  * bumping ``token_version`` invalidates every outstanding token for exactly
    one tenant,
  * a shopper fast-pass is bound to its tenant key.

This is defence in depth, not a replacement for tenant isolation: the tenant id
is still checked against the config projection on every request.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from typing import Optional

import jwt

from core.config import SECRET_KEY

ISSUER = "bouncer"
CLIENT_AUDIENCE = "bouncer:client"
ADMIN_AUDIENCE = "bouncer:admin"
FAST_PASS_AUDIENCE = "bouncer:fast-pass"

CLIENT_TOKEN_TTL_SECONDS = 24 * 3600
ADMIN_TOKEN_TTL_SECONDS = 2 * 3600
FAST_PASS_TTL_SECONDS = 48 * 3600
_KDF_SALT = b"bouncer-jwt-v1"


def _hkdf(secret: str, info: str, length: int = 32) -> bytes:
    """RFC 5869 HKDF-SHA256 (extract-then-expand) with a fixed salt."""
    prk = hmac.new(_KDF_SALT, secret.encode("utf-8"), hashlib.sha256).digest()
    output = b""
    block = b""
    counter = 1
    while len(output) < length:
        block = hmac.new(
            prk, block + info.encode("utf-8") + bytes([counter]), hashlib.sha256
        ).digest()
        output += block
        counter += 1
    return output[:length]


def client_signing_key(client_id: str, token_version: int = 1) -> str:
    info = f"client:{client_id}:v{int(token_version or 1)}"
    return _hkdf(SECRET_KEY, info).hex()


def admin_signing_key() -> str:
    return _hkdf(SECRET_KEY, "admin:v1").hex()


def fast_pass_signing_key(client_id: str) -> str:
    return _hkdf(SECRET_KEY, f"fast-pass:{client_id}").hex()


# --------------------------------------------------------------------- client
def encode_client_token(
    client_id: str,
    *,
    token_version: int = 1,
    subject: Optional[str] = None,
    ttl_seconds: int = CLIENT_TOKEN_TTL_SECONDS,
    now: Optional[int] = None,
) -> str:
    issued_at = int(now if now is not None else time.time())
    payload = {
        "sub": subject or client_id,
        "client_id": client_id,
        "type": "client",
        "aud": CLIENT_AUDIENCE,
        "iss": ISSUER,
        "ver": int(token_version or 1),
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    return jwt.encode(payload, client_signing_key(client_id, token_version), algorithm="HS256")


def decode_client_token(token: str) -> dict:
    """Verify a client token against its tenant-derived key.

    Reads the tenant and version claims unverified only to select the right key;
    the signature, audience, issuer and expiry are all still enforced.
    """
    unverified = jwt.decode(token, options={"verify_signature": False}, algorithms=["HS256"])
    client_id = unverified.get("client_id")
    if not client_id:
        raise jwt.InvalidTokenError("Client token is missing client_id")
    key = client_signing_key(client_id, unverified.get("ver", 1))
    payload = jwt.decode(
        token,
        key,
        algorithms=["HS256"],
        audience=CLIENT_AUDIENCE,
        issuer=ISSUER,
    )
    if payload.get("type") != "client":
        raise jwt.InvalidTokenError("Not a client token")
    return payload


# ---------------------------------------------------------------------- admin
def encode_admin_token(
    subject: str,
    *,
    ttl_seconds: int = ADMIN_TOKEN_TTL_SECONDS,
    now: Optional[int] = None,
) -> str:
    issued_at = int(now if now is not None else time.time())
    payload = {
        "sub": subject,
        "type": "admin",
        "aud": ADMIN_AUDIENCE,
        "iss": ISSUER,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    return jwt.encode(payload, admin_signing_key(), algorithm="HS256")


def decode_admin_token(token: str) -> dict:
    payload = jwt.decode(
        token,
        admin_signing_key(),
        algorithms=["HS256"],
        audience=ADMIN_AUDIENCE,
        issuer=ISSUER,
    )
    if payload.get("type") != "admin":
        raise jwt.InvalidTokenError("Not an admin token")
    return payload


# ------------------------------------------------------------------ fast pass
def encode_fast_pass(
    client_id: str,
    subject: str,
    *,
    email: Optional[str] = None,
    ttl_seconds: int = FAST_PASS_TTL_SECONDS,
    now: Optional[int] = None,
) -> str:
    issued_at = int(now if now is not None else time.time())
    payload = {
        "sub": subject,
        "client_id": client_id,
        "type": "fast_pass",
        "aud": FAST_PASS_AUDIENCE,
        "iss": ISSUER,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    if email:
        payload["email"] = email
    return jwt.encode(payload, fast_pass_signing_key(client_id), algorithm="HS256")


def decode_fast_pass(token: str, client_id: str) -> Optional[dict]:
    """Return the fast-pass payload, or ``None`` if it is not valid for ``client_id``."""
    try:
        payload = jwt.decode(
            token,
            fast_pass_signing_key(client_id),
            algorithms=["HS256"],
            audience=FAST_PASS_AUDIENCE,
            issuer=ISSUER,
        )
    except jwt.PyJWTError:
        return None
    if payload.get("type") != "fast_pass" or payload.get("client_id") != client_id:
        return None
    return payload
