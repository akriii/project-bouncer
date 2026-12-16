"""Structured logging setup (Step 1.9).

Render captures stdout, so logs must be one JSON object per line to be
searchable and to carry the request id / latency fields emitted by
``middleware.observability``. Local development keeps uvicorn's readable
output, controlled by ``LOG_FORMAT``.
"""

from __future__ import annotations

import json
import logging
import sys

from core.config import ENVIRONMENT, LOG_FORMAT, LOG_LEVEL
from core.observability import get_request_id

_RESERVED = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
    "taskName",
}

_configured = False


class JsonFormatter(logging.Formatter):
    """Render a log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "environment": ENVIRONMENT,
        }

        request_id = get_request_id()
        if request_id:
            payload["request_id"] = request_id

        for key, value in record.__dict__.items():
            if key in _RESERVED or key.startswith("_"):
                continue
            if isinstance(value, (str, int, float, bool)) or value is None:
                payload[key] = value
            else:
                payload[key] = repr(value)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=True, default=str)


def configure_logging() -> None:
    """Attach the JSON formatter once. Uvicorn owns the handlers."""
    global _configured
    if _configured or LOG_FORMAT != "json":
        _configured = True
        return

    formatter = JsonFormatter()
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", ""):
        logger = logging.getLogger(name) if name else logging.getLogger()
        for handler in logger.handlers or []:
            handler.setFormatter(formatter)
        if not logger.handlers:
            handler = logging.StreamHandler(sys.stdout)
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        logger.setLevel(LOG_LEVEL)

    _configured = True


def log_level() -> int:
    return getattr(logging, LOG_LEVEL, logging.INFO)
