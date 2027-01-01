"""Bouncer server-side SDK for Python.

The tenant's backend uses this SDK to:

* sign short-lived ``pre_auth_assertion`` JWTs so Bouncer can verify visitors
  authenticated by any storefront identity system (Option A),
* sign Tier 3 ``pre_cart_intent`` JWTs,
* verify and redeem Bouncer entry tickets,
* build waiting-room handoff URLs.

Only the server-side functions need the tenant ``secret_key``. Never expose the
secret in browser code.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any, Iterable, Optional, Sequence, Union
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

import jwt

DEFAULT_TTL_SECONDS = 300
INTENT_MAX_TTL_SECONDS = 900
PRE_AUTH_TYPE = "pre_auth_assertion"
PRE_AUTH_AUDIENCE = "bouncer:pre-auth"
INTENT_TYPE = "pre_cart_intent"
ENTRY_TICKET_TYPE = "entry_ticket"


class BouncerSdkError(RuntimeError):
    """Base class for SDK errors."""


class EntryTicketError(BouncerSdkError):
    """Raised when an entry ticket is malformed, expired, or invalid."""


class BouncerApiError(BouncerSdkError):
    """Raised when a Bouncer HTTP endpoint returns a non-2xx response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        payload: Any = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


def _require_text(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def sign_pre_auth_assertion(
    secret: str,
    client_id: str,
    subject: str,
    *,
    email: Optional[str] = None,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: Optional[int] = None,
) -> str:
    """Sign a short-lived visitor assertion with the tenant ``secret_key``.

    The visitor (or the waiting room) exchanges this JWT at ``POST /login`` for
    a tenant-bound Bouncer fast-pass token.
    """
    _require_text(secret, "secret")
    _require_text(client_id, "client_id")
    _require_text(subject, "subject")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive")
    issued_at = int(now if now is not None else time.time())
    payload: dict[str, Any] = {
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


def sign_intent_token(
    secret: str,
    client_id: str,
    subject: str,
    *,
    event_id: str = "default",
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: Optional[int] = None,
    jti: Optional[str] = None,
) -> str:
    """Sign a Tier 3 ``pre_cart_intent`` token for ``X-Intent-Token``.

    Each call mints a fresh single-use nonce (``jti``) unless one is supplied.
    Bouncer rejects intent tokens whose remaining lifetime exceeds 900 seconds.
    """
    _require_text(secret, "secret")
    _require_text(client_id, "client_id")
    _require_text(subject, "subject")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive")
    if ttl_seconds > INTENT_MAX_TTL_SECONDS:
        raise ValueError(
            f"ttl_seconds must not exceed {INTENT_MAX_TTL_SECONDS} seconds"
        )
    issued_at = int(now if now is not None else time.time())
    payload = {
        "type": INTENT_TYPE,
        "client_id": client_id,
        "sub": subject,
        "event_id": event_id or "default",
        "jti": jti or uuid.uuid4().hex,
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def verify_entry_ticket(
    token: str,
    secret: Union[str, Sequence[str]],
    *,
    client_id: Optional[str] = None,
    now: Optional[int] = None,
) -> dict:
    """Verify a Bouncer entry ticket locally with the tenant secret.

    ``secret`` may be a single secret or a sequence (to support the rotation
    grace window). Verification is stateless; use :func:`redeem_entry_ticket`
    (or Bouncer's ``POST /tickets/redeem``) for single-use replay defence.
    """
    if not token:
        raise EntryTicketError("Missing entry ticket")
    secrets: Iterable[str] = [secret] if isinstance(secret, str) else list(secret)
    if not secrets:
        raise EntryTicketError("No tenant secret configured")

    payload = None
    last_error: Optional[Exception] = None
    for candidate in secrets:
        options = {"verify_aud": False}
        if now is not None:
            # Compare against the supplied timestamp below instead of wall time.
            options["verify_exp"] = False
            options["verify_iat"] = False
        try:
            payload = jwt.decode(
                token,
                candidate,
                algorithms=["HS256"],
                options=options,
            )
            break
        except jwt.ExpiredSignatureError as exc:
            raise EntryTicketError("Entry ticket has expired") from exc
        except jwt.PyJWTError as exc:
            last_error = exc
            continue

    if payload is None:
        raise EntryTicketError("Invalid entry ticket signature") from last_error

    current_time = int(now if now is not None else time.time())
    expires_at = payload.get("exp")
    if expires_at is not None and int(expires_at) <= current_time:
        raise EntryTicketError("Entry ticket has expired")
    if payload.get("type") != ENTRY_TICKET_TYPE:
        raise EntryTicketError("Not an entry ticket")
    if client_id is not None and payload.get("client_id") != client_id:
        raise EntryTicketError("Entry ticket does not match client_id")
    return payload


def _request_json(
    method: str,
    url: str,
    *,
    payload: Optional[dict] = None,
    headers: Optional[dict] = None,
    timeout: float = 10,
) -> dict:
    body = None
    request_headers = {"Accept": "application/json", **(headers or {})}
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = urlrequest.Request(
        url, data=body, headers=request_headers, method=method
    )
    try:
        with urlrequest.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urlerror.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
            detail = parsed.get("detail", raw) if isinstance(parsed, dict) else raw
        except ValueError:
            parsed = raw
            detail = raw
        message = detail if isinstance(detail, str) else json.dumps(detail)
        raise BouncerApiError(
            message or f"Bouncer API returned {exc.code}",
            status_code=exc.code,
            payload=parsed,
        ) from exc
    except urlerror.URLError as exc:
        raise BouncerApiError(f"Could not reach Bouncer at {url}: {exc.reason}") from exc


def exchange_pre_auth_assertion(
    api_base: str,
    client_id: str,
    assertion: str,
    *,
    timeout: float = 10,
) -> dict:
    """Exchange a client-signed assertion for a tenant-bound fast-pass token."""
    _require_text(api_base, "api_base")
    _require_text(client_id, "client_id")
    _require_text(assertion, "assertion")
    base = api_base.rstrip("/")
    return _request_json(
        "POST",
        f"{base}/login",
        payload={"client_id": client_id},
        headers={"Authorization": f"Bearer {assertion}"},
        timeout=timeout,
    )


def redeem_entry_ticket(
    api_base: str,
    ticket: str,
    *,
    timeout: float = 10,
) -> dict:
    """Consume an entry ticket exactly once via Bouncer's redemption endpoint."""
    _require_text(api_base, "api_base")
    _require_text(ticket, "ticket")
    base = api_base.rstrip("/")
    return _request_json(
        "POST",
        f"{base}/tickets/redeem",
        payload={"ticket": ticket},
        timeout=timeout,
    )


def build_waiting_room_url(
    base_url: str,
    *,
    client_id: str,
    event_id: Optional[str] = None,
    return_to: Optional[str] = None,
    pre_auth_token: Optional[str] = None,
    pre_auth_assertion: Optional[str] = None,
    intent_token: Optional[str] = None,
) -> str:
    """Build a waiting-room entry URL with the signed handoff parameters."""
    _require_text(base_url, "base_url")
    _require_text(client_id, "client_id")
    parts = urlparse.urlsplit(base_url)
    query = urlparse.parse_qsl(parts.query, keep_blank_values=True)
    params = {
        "client_id": client_id,
        "event_id": event_id,
        "return_to": return_to,
        "pre_auth_token": pre_auth_token,
        "pre_auth_assertion": pre_auth_assertion,
        "intent_token": intent_token,
    }
    query.extend((key, value) for key, value in params.items() if value)
    return urlparse.urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            parts.path,
            urlparse.urlencode(query),
            parts.fragment,
        )
    )


__all__ = [
    "BouncerApiError",
    "BouncerSdkError",
    "DEFAULT_TTL_SECONDS",
    "ENTRY_TICKET_TYPE",
    "EntryTicketError",
    "INTENT_TYPE",
    "PRE_AUTH_AUDIENCE",
    "PRE_AUTH_TYPE",
    "build_waiting_room_url",
    "exchange_pre_auth_assertion",
    "redeem_entry_ticket",
    "sign_intent_token",
    "sign_pre_auth_assertion",
    "verify_entry_ticket",
]
