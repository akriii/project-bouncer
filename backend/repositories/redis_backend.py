"""Legacy/demo tenant repository backed by ``config:{client_id}`` hashes.

Used when ``DATABASE_URL`` is unset in demo mode, and as the implicit fallback
for unit tests that only mock Redis. It implements the same contract as the
Postgres repository so routers never branch on the backend.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from core.redis_utils import decode_hash
from core.tenant_projection import build_config_projection, isoformat
from core.tiers import resolve_tiers
from repositories.base import TenantExistsError, TenantNotFoundError

logger = logging.getLogger("uvicorn.error")

SECRET_FIELDS = ("secret_key", "previous_secret_key", "previous_secret_valid_until")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _bool_str(value) -> str:
    return "true" if value else "false"


class RedisTenantRepository:
    durable = False

    def __init__(self, redis_client):
        self.redis = redis_client

    # ----------------------------------------------------------------- reads
    async def get_config(self, client_id: str) -> Optional[dict]:
        cfg = decode_hash(await self.redis.hgetall(f"config:{client_id}"))
        if not cfg:
            return None
        cfg.setdefault("status", "active")
        return cfg

    async def get_detail(self, client_id: str) -> Optional[dict]:
        cfg = await self.get_config(client_id)
        if cfg is None:
            return None
        detail = {key: value for key, value in cfg.items() if key not in SECRET_FIELDS}
        secret = cfg.get("secret_key") or ""
        detail.update(
            {
                "client_id": client_id,
                "name": cfg.get("name", ""),
                "status": cfg.get("status") or "active",
                "tiers": resolve_tiers(client_id, cfg),
                "key_prefix": secret[:8],
                "has_secret": bool(secret),
                "rotated_at": cfg.get("rotated_at", ""),
                "previous_valid_until": cfg.get("previous_secret_valid_until", ""),
                "created_at": cfg.get("created_at", ""),
                "updated_at": cfg.get("updated_at", ""),
                "drop_id": cfg.get("drop_id", client_id),
                "event_id": cfg.get("event_id") or "default",
                "event_ids": [
                    part
                    for part in (cfg.get("event_ids") or "default").split(",")
                    if part
                ],
            }
        )
        return detail

    async def list_client_ids(self) -> list[str]:
        raw_members = await self.redis.smembers("registered_clients")
        client_ids = {
            m.decode("utf-8") if isinstance(m, bytes) else m for m in raw_members
        }

        if not client_ids:
            try:
                async for key in self.redis.scan_iter("config:*"):
                    key_str = key.decode("utf-8") if isinstance(key, bytes) else key
                    client_ids.add(key_str.split("config:", 1)[1])
                if client_ids:
                    await self.redis.sadd("registered_clients", *client_ids)
            except Exception as exc:
                logger.warning("Failed to scan Redis for registered clients: %s", exc)

        return sorted(client_ids)

    async def list_active_client_ids(self) -> list[str]:
        active: list[str] = []
        for client_id in await self.list_client_ids():
            cfg = await self.get_config(client_id)
            if cfg is not None and (cfg.get("status") or "active") == "active":
                active.append(client_id)
        return active

    # ---------------------------------------------------------------- writes
    async def _write(self, client_id: str, mapping: dict) -> None:
        mapping["updated_at"] = _now_iso()
        await self.redis.hset(f"config:{client_id}", mapping=mapping)

    async def create_client(
        self,
        *,
        client_id: str,
        name: str,
        tiers: list[str],
        secret_key: Optional[str],
        drop: dict,
    ) -> dict:
        if await self.get_config(client_id) is not None:
            raise TenantExistsError(f"Client {client_id!r} already exists")

        event_id = (drop.get("event_id") or "default").strip() or "default"

        mapping = build_config_projection(
            tiers=tiers,
            name=name or "",
            status="active",
            redirect_url=drop.get("redirect_url", ""),
            allowed_origins=drop.get("allowed_origins", ""),
            start_time=drop.get("start_time"),
            auto_start=drop.get("auto_start", False),
            process_rate=drop.get("process_rate", 20.0),
            pre_auth_window_hours=drop.get("pre_auth_window_hours", 48),
            secret_key=secret_key,
            drop_id=drop.get("drop_id") or f"{client_id}:{event_id}",
            event_id=event_id,
            event_ids=[event_id],
            token_version=1,
        )
        mapping.update(
            {
                "name": name or "",
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
        )
        await self.redis.hset(f"config:{client_id}", mapping=mapping)
        await self.redis.sadd("registered_clients", client_id)
        return await self.get_detail(client_id)

    async def update_profile(
        self, client_id: str, *, name: Optional[str] = None, status: Optional[str] = None
    ) -> dict:
        if await self.get_config(client_id) is None:
            raise TenantNotFoundError(client_id)
        mapping = {}
        if name is not None:
            mapping["name"] = name
        if status is not None:
            mapping["status"] = status
        await self._write(client_id, mapping)
        if status == "suspended":
            await self.redis.srem("registered_clients", client_id)
        elif status == "active":
            await self.redis.sadd("registered_clients", client_id)
        return await self.get_detail(client_id)

    async def set_tiers(self, client_id: str, tiers: list[str]) -> dict:
        if await self.get_config(client_id) is None:
            raise TenantNotFoundError(client_id)
        selected = set(tiers)
        mapping = {
            flag: _bool_str(flag in selected)
            for flag in ("tier1_queue", "tier2_waf", "tier3_lottery")
        }
        await self._write(client_id, mapping)
        return await self.get_detail(client_id)

    async def update_drop(
        self, client_id: str, fields: dict, event_id: Optional[str] = None
    ) -> dict:
        cfg = await self.get_config(client_id)
        if cfg is None:
            raise TenantNotFoundError(client_id)

        mapping = {}
        if event_id:
            mapping["event_id"] = event_id
            known = [part for part in (cfg.get("event_ids") or "").split(",") if part]
            if event_id not in known:
                known.append(event_id)
                mapping["event_ids"] = ",".join(known)

        for key, value in fields.items():
            if key == "event_id":
                continue
            if key == "start_time":
                mapping[key] = isoformat(value) if isinstance(value, datetime) else (value or "")
            elif key == "auto_start":
                mapping[key] = _bool_str(value)
            else:
                mapping[key] = str(value)
        await self._write(client_id, mapping)
        return await self.get_detail(client_id)

    async def bump_token_version(self, client_id: str) -> int:
        if await self.get_config(client_id) is None:
            raise TenantNotFoundError(client_id)
        try:
            return int(await self.redis.hincrby(f"config:{client_id}", "token_version", 1))
        except Exception:
            current = int((await self.get_config(client_id)).get("token_version") or 1) + 1
            await self._write(client_id, {"token_version": str(current)})
            return current

    async def rotate_secret(self, client_id: str, new_secret: str) -> dict:
        cfg = await self.get_config(client_id)
        if cfg is None:
            raise TenantNotFoundError(client_id)

        now = datetime.now(timezone.utc)
        mapping = {
            "secret_key": new_secret,
            "rotated_at": now.isoformat(),
        }
        if cfg.get("secret_key"):
            from datetime import timedelta

            mapping["previous_secret_key"] = cfg["secret_key"]
            mapping["previous_secret_valid_until"] = (now + timedelta(hours=24)).isoformat()
        await self._write(client_id, mapping)
        return await self.get_detail(client_id)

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
        logger.info(
            "audit actor=%s/%s action=%s client=%s ip=%s details=%s",
            actor_type,
            actor_id,
            action,
            client_id,
            ip or "-",
            details or {},
        )

    async def list_audit(self, client_id: Optional[str], limit: int = 50) -> list[dict]:
        return []
