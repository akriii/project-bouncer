"""Origin validation for tenant return URL allow-lists.

``allowed_origins`` is a comma-separated list of browser origins
(``scheme://host[:port]``). ``redirect_url`` may include a path, but the
allow-list must contain origins only: ``https://github.com/akriii`` is a URL
with a path, not an origin, and can never match an origin comparison.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import SplitResult, urlsplit


def _origin_from_parts(parsed: SplitResult, *, lower_host: bool = True) -> str:
    host = parsed.hostname or ""
    if lower_host:
        host = host.lower()
    if ":" in host:
        host = f"[{host}]"
    scheme = parsed.scheme.lower()
    port = parsed.port
    default_port = 443 if scheme == "https" else 80
    port_suffix = f":{port}" if port and port != default_port else ""
    return f"{scheme}://{host}{port_suffix}"


def normalize_origin(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("allowed_origins contains an empty origin")
    if "*" in raw:
        raise ValueError(
            f"allowed_origins must list explicit origins (scheme://host[:port]), not wildcards: {raw!r}"
        )
    parsed = urlsplit(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise ValueError(
            f"allowed_origins entries must be absolute origins like https://store.example: {raw!r}"
        )
    if parsed.username or parsed.password:
        raise ValueError(
            f"allowed_origins entries must not include credentials: {raw!r}"
        )
    try:
        parsed.port
    except ValueError as exc:
        raise ValueError(f"allowed_origins entry has an invalid port: {raw!r}") from exc
    if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        origin = _origin_from_parts(parsed)
        raise ValueError(
            "allowed_origins must contain origins only (scheme://host[:port]) with no path, "
            f"query, or fragment: {raw!r}. Use {origin!r} instead."
        )
    return _origin_from_parts(parsed)


def url_origin(value: str) -> Optional[str]:
    """Return the canonical origin for an http(s) URL, or ``None`` if invalid."""
    try:
        parsed = urlsplit((value or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
            return None
        # Touch .port so invalid ports raise ValueError.
        parsed.port
        return _origin_from_parts(parsed)
    except ValueError:
        return None


def normalize_allowed_origins(value: Optional[str]) -> str:
    """Validate and canonicalize a comma-separated origin allow-list."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("allowed_origins must be a comma-separated string of origins")
    origins: list[str] = []
    seen: set[str] = set()
    for part in value.split(","):
        item = part.strip()
        if not item:
            continue
        origin = normalize_origin(item)
        if origin not in seen:
            seen.add(origin)
            origins.append(origin)
    return ", ".join(origins)
