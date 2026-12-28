"""Client-signed visitor pre-authentication assertions.

A tenant's backend authenticates its own visitor (with any identity system it
likes) and signs a short-lived HS256 JWT with its Bouncer tenant ``secret_key``.
The visitor exchanges that assertion at ``POST /login`` for a tenant-bound
Bouncer fast-pass token, which is then presented to ``POST /join``.
"""

from __future__ import annotations

import time
import uuid
from typing import Optional

import jwt

PRE_AUTH_TYPE = "pre_auth_assertion"
PRE_AUTH_AUDIENCE = "bouncer:pre-auth"
DEFAULT_TTL_SECONDS = 300


class PreAuthAssertionError(RuntimeError):
    """Raised when a client-signed pre-auth assertion is not acceptable."""

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


def encode_pre_auth_assertion(
    secret: str,
    client_id: str,
    subject: str,
    *,
    email: Optional[str] = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: Optional[int] = None,
) -> str:
    """Helper used by tests and reference implementations."""
    issued_at = int(now if now is not None else time.time())
    payload = {
        "type": PRE_AUTH_TYPE,
        "client_id": client_id,
        "sub": subject,
        "aud": PRE_AUTH_AUDIENCE,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    if email:
        payload["email"] = email
    return jwt.encode(payload, secret, algorithm="HS256")


def peek_pre_auth_assertion(token: Optional[str]) -> Optional[dict]:
    """Return unverified claims when a bearer token is assertion-shaped."""
    if not token:
        return None
    try:
        claims = jwt.decode(
            token,
            options={
                "verify_signature": False,
                "verify_exp": False,
                "verify_aud": False,
            },
            algorithms=["HS256"],
        )
    except jwt.PyJWTError:
        return None
    if claims.get("type") == PRE_AUTH_TYPE or claims.get("aud") == PRE_AUTH_AUDIENCE:
        return claims
    return None


def verify_pre_auth_assertion(
    token: str,
    *,
    client_id: str,
    secrets: list[str],
) -> dict:
    """Verify a client-signed assertion against the tenant's candidate secrets."""
    if not secrets:
        raise PreAuthAssertionError(
            "Client signing secret is not configured for pre-auth verification.",
            status_code=503,
        )

    claims = peek_pre_auth_assertion(token)
    if claims is None:
        raise PreAuthAssertionError("Malformed pre-auth assertion")
    if claims.get("client_id") != client_id:
        raise PreAuthAssertionError(
            "Pre-auth assertion does not match client_id.", status_code=403
        )

    payload = None
    for secret in secrets:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                audience=PRE_AUTH_AUDIENCE,
                options={"require": ["sub", "exp", "aud"]},
            )
            break
        except jwt.ExpiredSignatureError as exc:
            raise PreAuthAssertionError("Pre-auth assertion has expired") from exc
        except jwt.InvalidAudienceError as exc:
            raise PreAuthAssertionError("Invalid pre-auth assertion audience") from exc
        except jwt.PyJWTError:
            continue

    if payload is None:
        raise PreAuthAssertionError("Invalid pre-auth assertion signature")
    if payload.get("type") != PRE_AUTH_TYPE:
        raise PreAuthAssertionError("Not a pre-auth assertion")
    if payload.get("client_id") != client_id:
        raise PreAuthAssertionError(
            "Pre-auth assertion does not match client_id.", status_code=403
        )
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise PreAuthAssertionError("Pre-auth assertion is missing a subject")
    return payload
