"""Request context and in-process Prometheus metrics (Step 1.9).

Bouncer's hot path is Redis, so the useful platform signals are request rate,
latency, status codes, ticket issuance/redemption and worker liveness. These
counters are per-replica and intentionally cheap; the shared Redis admission
window remains the authoritative queue metric.
"""

from __future__ import annotations

import re
import threading
import time
from contextvars import ContextVar
from typing import Dict, Tuple

from core.config import VERSION

_REQUEST_ID: ContextVar[str] = ContextVar("bouncer_request_id", default="")

_STARTED_AT = time.time()
_lock = threading.Lock()

# (method, path, status) -> count
_http_requests: Dict[Tuple[str, str, str], int] = {}
# (method, path) -> (total_seconds, count)
_http_duration: Dict[Tuple[str, str], list] = {}

_ticket_issued = 0
_ticket_redeemed = 0
_ticket_rejected = 0

_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEX_ID_RE = re.compile(r"\b[0-9a-fA-F]{16,}\b")
_NUMERIC_RE = re.compile(r"/\d+(?=/|$)")


def get_request_id() -> str:
    return _REQUEST_ID.get()


def set_request_id(value: str):
    return _REQUEST_ID.set(value)


def reset_request_id(token) -> None:
    _REQUEST_ID.reset(token)


def normalize_path(path: str) -> str:
    """Collapse high-cardinality path segments so Prometheus labels stay bounded."""
    normalized = _UUID_RE.sub(":id", path or "/")
    normalized = _HEX_ID_RE.sub(":id", normalized)
    normalized = _NUMERIC_RE.sub("/:id", normalized)
    return normalized[:120]


def record_http_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    method = (method or "GET").upper()
    path = normalize_path(path)
    with _lock:
        key = (method, path, str(status))
        _http_requests[key] = _http_requests.get(key, 0) + 1
        bucket = _http_duration.setdefault((method, path), [0.0, 0])
        bucket[0] += duration_seconds
        bucket[1] += 1


def record_ticket_issued() -> None:
    global _ticket_issued
    with _lock:
        _ticket_issued += 1


def record_ticket_redeemed() -> None:
    global _ticket_redeemed
    with _lock:
        _ticket_redeemed += 1


def record_ticket_rejected() -> None:
    global _ticket_rejected
    with _lock:
        _ticket_rejected += 1


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus() -> str:
    """Prometheus text exposition format (version 0.0.4)."""
    lines = []
    with _lock:
        requests = dict(_http_requests)
        durations = {key: tuple(value) for key, value in _http_duration.items()}
        issued, redeemed, rejected = _ticket_issued, _ticket_redeemed, _ticket_rejected

    lines.append("# HELP bouncer_up Always 1 while the process is serving metrics.")
    lines.append("# TYPE bouncer_up gauge")
    lines.append("bouncer_up 1")

    lines.append("# HELP bouncer_build_info Build metadata.")
    lines.append("# TYPE bouncer_build_info gauge")
    lines.append(f'bouncer_build_info{{version="{_escape(VERSION)}"}} 1')

    lines.append("# HELP bouncer_http_requests_total HTTP requests by method, path and status.")
    lines.append("# TYPE bouncer_http_requests_total counter")
    for (method, path, status), count in sorted(requests.items()):
        lines.append(
            "bouncer_http_requests_total"
            f'{{method="{_escape(method)}",path="{_escape(path)}",status="{status}"}} {count}'
        )

    lines.append("# HELP bouncer_http_request_duration_seconds_sum Total request time.")
    lines.append("# TYPE bouncer_http_request_duration_seconds_sum counter")
    for (method, path), (total, _count) in sorted(durations.items()):
        lines.append(
            "bouncer_http_request_duration_seconds_sum"
            f'{{method="{_escape(method)}",path="{_escape(path)}"}} {total:.6f}'
        )

    lines.append("# HELP bouncer_http_request_duration_seconds_count Request count.")
    lines.append("# TYPE bouncer_http_request_duration_seconds_count counter")
    for (method, path), (_total, count) in sorted(durations.items()):
        lines.append(
            "bouncer_http_request_duration_seconds_count"
            f'{{method="{_escape(method)}",path="{_escape(path)}"}} {count}'
        )

    lines.append("# HELP bouncer_tickets_issued_total Entry tickets signed by this replica.")
    lines.append("# TYPE bouncer_tickets_issued_total counter")
    lines.append(f"bouncer_tickets_issued_total {issued}")

    lines.append("# HELP bouncer_tickets_redeemed_total Entry tickets redeemed once.")
    lines.append("# TYPE bouncer_tickets_redeemed_total counter")
    lines.append(f"bouncer_tickets_redeemed_total {redeemed}")

    lines.append("# HELP bouncer_tickets_rejected_total Redemption attempts refused.")
    lines.append("# TYPE bouncer_tickets_rejected_total counter")
    lines.append(f"bouncer_tickets_rejected_total {rejected}")

    lines.append("# HELP bouncer_process_start_time_seconds Unix start time.")
    lines.append("# TYPE bouncer_process_start_time_seconds gauge")
    lines.append(f"bouncer_process_start_time_seconds {_STARTED_AT:.0f}")

    return "\n".join(lines) + "\n"


def reset_metrics() -> None:
    """Test helper."""
    global _ticket_issued, _ticket_redeemed, _ticket_rejected
    with _lock:
        _http_requests.clear()
        _http_duration.clear()
        _ticket_issued = 0
        _ticket_redeemed = 0
        _ticket_rejected = 0
