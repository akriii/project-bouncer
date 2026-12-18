"""In-memory tenant repository for fast, database-free unit tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from core.drops import drop_id_for, event_ids_of, select_active_drop
from core.redis_keys import EVENT_DEFAULT
from core.tenant_projection import build_config_projection, isoformat
from repositories.base import TenantExistsError, TenantNotFoundError

SECRET_GRACE_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _default_drop(event_id: str = EVENT_DEFAULT) -> dict:
    return {
        "drop_id": "",
        "event_id": event_id,
        "redirect_url": "",
        "allowed_origins": "",
        "start_time": None,
        "auto_start": False,
        "process_rate": 20.0,
        "pre_auth_window_hours": 48,
        "created_at": _now(),
    }


class InMemoryTenantRepository:
    durable = True

    def __init__(self):
        self._clients: dict[str, dict] = {}
        self._audit: list[dict] = []
        self._next_audit_id = 1

    # ------------------------------------------------------------- test seed
    def seed(
        self,
        client_id: str,
        *,
        name: str = "",
        status: str = "active",
        tiers=(),
        secret_key: Optional[str] = None,
        previous_secret_key: Optional[str] = None,
        previous_valid_until: Optional[datetime] = None,
        rotated_at: Optional[datetime] = None,
        drop: Optional[dict] = None,
        token_version: int = 1,
    ) -> dict:
        self._clients[client_id] = {
            "client_id": client_id,
            "name": name,
            "status": status,
            "tiers": set(tiers),
            "secret": secret_key,
            "previous_secret": previous_secret_key,
            "previous_valid_until": _aware(previous_valid_until),
            "rotated_at": _aware(rotated_at),
            "token_version": int(token_version or 1),
            "created_at": _now(),
            "updated_at": _now(),
            "drops": {},
        }
        record = self._clients[client_id]
        drop_fields = dict(drop or {})
        event_id = (drop_fields.pop("event_id", None) or EVENT_DEFAULT)
        self._upsert_drop(record, event_id, drop_fields)
        return self._detail(record)

    def add_drop(self, client_id: str, event_id: str, **fields) -> dict:
        """Test helper: attach an extra drop/event to a seeded client."""
        record = self._get(client_id)
        self._upsert_drop(record, event_id, fields)
        return self._detail(record)

    # ---------------------------------------------------------------- helpers
    def _upsert_drop(self, record: dict, event_id: str, fields: dict) -> dict:
        drop = record["drops"].get(event_id)
        if drop is None:
            drop = _default_drop(event_id)
            record["drops"][event_id] = drop
        drop["drop_id"] = drop_id_for(record["client_id"], event_id)
        drop.update({k: v for k, v in fields.items() if k != "event_id"})
        return drop

    def _active_drop(self, record: dict):
        return select_active_drop(record["drops"].values())

    def _config(self, record: dict) -> dict:
        drop = self._active_drop(record)
        previous_valid_until = record["previous_valid_until"]
        previous_secret = record["previous_secret"]
        if previous_valid_until is not None and previous_valid_until <= _now():
            previous_valid_until = None
            previous_secret = None
        return build_config_projection(
            tiers=record["tiers"],
            name=record.get("name", ""),
            status=record["status"],
            redirect_url=drop["redirect_url"] if drop else "",
            allowed_origins=drop["allowed_origins"] if drop else "",
            start_time=drop["start_time"] if drop else None,
            auto_start=drop["auto_start"] if drop else False,
            process_rate=drop["process_rate"] if drop else 20.0,
            pre_auth_window_hours=drop["pre_auth_window_hours"] if drop else 48,
            secret_key=record["secret"],
            previous_secret_key=previous_secret,
            previous_valid_until=previous_valid_until,
            cached_at=int(_now().timestamp()),
            drop_id=drop["drop_id"] if drop else "",
            event_id=drop["event_id"] if drop else EVENT_DEFAULT,
            event_ids=event_ids_of(record["drops"].values()),
            token_version=record["token_version"],
        )

    def _detail(self, record: dict) -> dict:
        detail = self._config(record)
        for key in ("secret_key", "previous_secret_key", "previous_secret_valid_until", "cached_at"):
            detail.pop(key, None)
        secret = record["secret"] or ""
        drop = self._active_drop(record)
        detail.update(
            {
                "client_id": record["client_id"],
                "name": record["name"],
                "status": record["status"],
                "tiers": sorted(record["tiers"]),
                "key_prefix": secret[:8],
                "has_secret": bool(secret),
                "rotated_at": isoformat(record["rotated_at"]),
                "previous_valid_until": isoformat(record["previous_valid_until"]),
                "created_at": isoformat(record["created_at"]),
                "updated_at": isoformat(record["updated_at"]),
                "drop_id": drop["drop_id"] if drop else "",
                "event_id": drop["event_id"] if drop else EVENT_DEFAULT,
                "event_ids": event_ids_of(record["drops"].values()),
            }
        )
        return detail

    def _get(self, client_id: str) -> dict:
        try:
            return self._clients[client_id]
        except KeyError as exc:
            raise TenantNotFoundError(client_id) from exc

    # ----------------------------------------------------------------- reads
    async def get_config(self, client_id: str) -> Optional[dict]:
        record = self._clients.get(client_id)
        return self._config(record) if record else None

    async def get_detail(self, client_id: str) -> Optional[dict]:
        record = self._clients.get(client_id)
        return self._detail(record) if record else None

    async def list_client_ids(self) -> list[str]:
        return sorted(self._clients)

    async def list_active_client_ids(self) -> list[str]:
        return sorted(cid for cid, rec in self._clients.items() if rec["status"] == "active")

    # ---------------------------------------------------------------- writes
    async def create_client(
        self,
        *,
        client_id: str,
        name: str,
        tiers: list[str],
        secret_key: Optional[str],
        drop: dict,
    ) -> dict:
        if client_id in self._clients:
            raise TenantExistsError(f"Client {client_id!r} already exists")
        return self.seed(
            client_id,
            name=name or "",
            tiers=tiers,
            secret_key=secret_key,
            drop=drop,
        )

    async def update_profile(
        self, client_id: str, *, name: Optional[str] = None, status: Optional[str] = None
    ) -> dict:
        record = self._get(client_id)
        if name is not None:
            record["name"] = name
        if status is not None:
            record["status"] = status
        record["updated_at"] = _now()
        return self._detail(record)

    async def set_tiers(self, client_id: str, tiers: list[str]) -> dict:
        record = self._get(client_id)
        record["tiers"] = set(tiers)
        record["updated_at"] = _now()
        return self._detail(record)

    async def update_drop(
        self, client_id: str, fields: dict, event_id: Optional[str] = None
    ) -> dict:
        record = self._get(client_id)
        fields = {k: v for k, v in fields.items() if k != "event_id"}
        if event_id:
            self._upsert_drop(record, event_id, fields)
        else:
            drop = self._active_drop(record)
            target = drop["event_id"] if drop else EVENT_DEFAULT
            self._upsert_drop(record, target, fields)
        record["updated_at"] = _now()
        return self._detail(record)

    async def rotate_secret(self, client_id: str, new_secret: str) -> dict:
        record = self._get(client_id)
        now = _now()
        if record["secret"]:
            record["previous_secret"] = record["secret"]
            record["previous_valid_until"] = now + timedelta(hours=SECRET_GRACE_HOURS)
        record["secret"] = new_secret
        record["rotated_at"] = now
        record["updated_at"] = now
        return self._detail(record)

    async def bump_token_version(self, client_id: str) -> int:
        record = self._get(client_id)
        record["token_version"] = int(record.get("token_version") or 1) + 1
        record["updated_at"] = _now()
        return record["token_version"]

    # ----------------------------------------------------------------- audit
    async def record_audit(
        self,
        *,
        actor_type: str,
        actor_id: str,
        action: str,
        client_id: Optional[str],
        details: Optional[dict] = None,
        ip: Optional[str] = None,
    ) -> None:
        self._audit.append(
            {
                "id": self._next_audit_id,
                "at": isoformat(_now()),
                "actor_type": actor_type,
                "actor_id": actor_id or "",
                "action": action,
                "client_id": client_id,
                "details": dict(details or {}),
                "ip": ip or "",
            }
        )
        self._next_audit_id += 1

    async def list_audit(self, client_id: Optional[str], limit: int = 50) -> list[dict]:
        rows = [
            row
            for row in reversed(self._audit)
            if not client_id or row["client_id"] == client_id
        ]
        return rows[:limit]
