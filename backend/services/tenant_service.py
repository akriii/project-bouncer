"""Tenant service: durable registry + write-through Redis projection.

Routers and background workers must go through this module instead of reading
``config:{client_id}`` directly. The hot path stays a single Redis hash read;
Postgres is only touched on a cache miss or a mutation.
"""

from __future__ import annotations

import logging
from typing import Optional
from urllib.parse import urlparse

from core.crypto import generate_secret, secret_prefix
from core.origins import normalize_allowed_origins
from core.redis_utils import decode_hash
from core.tiers import TIER_FLAGS, is_known_tier
from core.time_utils import to_utc_datetime
from repositories.base import TenantExistsError, TenantNotFoundError, TenantRepository

logger = logging.getLogger("uvicorn.error")

DEFAULT_PROCESS_RATE = 20.0
MAX_PROCESS_RATE = 10_000.0
DEFAULT_PRE_AUTH_HOURS = 48
CACHE_TTL_SECONDS = 300
MISSING_TTL_SECONDS = 30
ACTIVE_SET_KEY = "registered_clients"
SECRET_GRACE_HOURS = 24


def _default_drop() -> dict:
    return {
        "redirect_url": "",
        "allowed_origins": "",
        "start_time": None,
        "auto_start": False,
        "process_rate": DEFAULT_PROCESS_RATE,
        "pre_auth_window_hours": DEFAULT_PRE_AUTH_HOURS,
    }


class TenantService:
    def __init__(
        self,
        redis_client,
        repository: TenantRepository,
        *,
        cache_ttl: int = CACHE_TTL_SECONDS,
        missing_ttl: int = MISSING_TTL_SECONDS,
    ):
        self.redis = redis_client
        self.repository = repository
        self.cache_ttl = cache_ttl
        self.missing_ttl = missing_ttl

    @property
    def durable(self) -> bool:
        return bool(getattr(self.repository, "durable", False))

    # ------------------------------------------------------------------ reads
    async def get_config(self, client_id: str) -> Optional[dict]:
        """Return the projection for ``client_id`` (cache-first when durable)."""
        if not self.durable:
            return await self.repository.get_config(client_id)

        cache_key = f"config:{client_id}"
        raw = await self.redis.hgetall(cache_key)
        if raw:
            return decode_hash(raw)

        missing_key = f"config:missing:{client_id}"
        if await self.redis.get(missing_key):
            return None

        config = await self.repository.get_config(client_id)
        if config is None:
            await self.redis.set(missing_key, "1", ex=self.missing_ttl)
            return None

        await self._write_cache(client_id, config)
        return config

    async def get_detail(self, client_id: str) -> Optional[dict]:
        return await self.repository.get_detail(client_id)

    async def list_client_ids(self) -> list[str]:
        return await self.repository.list_client_ids()

    async def active_client_ids(self) -> list[str]:
        """Client ids the worker/scheduler should consider this tick."""
        raw = await self.redis.smembers(ACTIVE_SET_KEY)
        ids = {m.decode("utf-8") if isinstance(m, bytes) else m for m in raw}
        if not ids:
            ids = await self.sync_active_clients()
        return sorted(ids)

    async def sync_active_clients(self) -> set[str]:
        """Replace the active-client projection atomically from the source of truth."""
        active = set(await self.repository.list_active_client_ids())
        temp_key = f"{ACTIVE_SET_KEY}:tmp"
        pipeline = self.redis.pipeline()
        pipeline.delete(temp_key)
        if active:
            pipeline.sadd(temp_key, *sorted(active))
            pipeline.rename(temp_key, ACTIVE_SET_KEY)
        else:
            pipeline.delete(ACTIVE_SET_KEY)
        await pipeline.execute()
        return active

    # ---------------------------------------------------------------- writes
    async def create_client(
        self,
        *,
        client_id: str,
        name: str = "",
        tiers: Optional[list[str]] = None,
        secret_key: Optional[str] = None,
        drop: Optional[dict] = None,
        actor_type: str = "admin",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        tiers = self._validate_tiers(tiers or [])
        secret = secret_key or generate_secret()
        drop_fields = _default_drop()
        drop_fields.update(self._normalize_drop(drop or {}))
        drop_fields["event_id"] = ((drop or {}).get("event_id") or "default").strip() or "default"

        detail = await self.repository.create_client(
            client_id=client_id,
            name=name,
            tiers=tiers,
            secret_key=secret,
            drop=drop_fields,
        )
        await self._audit(
            actor_type,
            actor_id,
            "client.created",
            client_id,
            {"tiers": tiers, "key_prefix": secret_prefix(secret), "event_id": drop_fields["event_id"]},
            ip,
        )
        await self.refresh(client_id)
        await self._add_active(client_id)
        detail = dict(detail)
        # The plaintext secret is returned exactly once, at provisioning time.
        detail["secret_key"] = secret
        return detail

    async def update_profile(
        self,
        client_id: str,
        *,
        name: Optional[str] = None,
        status: Optional[str] = None,
        actor_type: str = "admin",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        if status is not None and status not in ("active", "suspended"):
            raise ValueError("status must be 'active' or 'suspended'")

        detail = await self.repository.update_profile(client_id, name=name, status=status)
        action = "client.updated"
        if status == "suspended":
            action = "client.suspended"
        elif status == "active":
            action = "client.activated"
        await self._audit(
            actor_type,
            actor_id,
            action,
            client_id,
            {"name": name, "status": status},
            ip,
        )
        await self.refresh(client_id)
        if detail.get("status") == "active":
            await self._add_active(client_id)
        else:
            await self._remove_active(client_id)
        return detail

    async def set_tiers(
        self,
        client_id: str,
        tiers: list[str],
        *,
        actor_type: str = "admin",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        tiers = self._validate_tiers(tiers)
        detail = await self.repository.set_tiers(client_id, tiers)
        await self._audit(
            actor_type, actor_id, "client.tiers_changed", client_id, {"tiers": tiers}, ip
        )
        await self.refresh(client_id)
        return detail

    async def update_drop(
        self,
        client_id: str,
        fields: dict,
        *,
        event_id: Optional[str] = None,
        actor_type: str = "client",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        normalized = self._normalize_drop(fields)
        if not normalized:
            detail = await self.repository.get_detail(client_id)
            if detail is None:
                raise TenantNotFoundError(client_id)
            return detail

        detail = await self.repository.update_drop(client_id, normalized, event_id=event_id)
        await self._audit(
            actor_type,
            actor_id,
            "client.config_updated",
            client_id,
            {"fields": sorted(normalized), "event_id": event_id or ""},
            ip,
        )
        await self.refresh(client_id)
        return detail

    async def bump_token_version(
        self,
        client_id: str,
        *,
        actor_type: str = "admin",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        version = await self.repository.bump_token_version(client_id)
        await self._audit(
            actor_type,
            actor_id,
            "client.sessions_revoked",
            client_id,
            {"token_version": version},
            ip,
        )
        await self.refresh(client_id)
        return {"client_id": client_id, "token_version": version}

    async def rotate_secret(
        self,
        client_id: str,
        *,
        actor_type: str = "admin",
        actor_id: str = "",
        ip: Optional[str] = None,
    ) -> dict:
        new_secret = generate_secret()
        detail = await self.repository.rotate_secret(client_id, new_secret)
        await self._audit(
            actor_type,
            actor_id,
            "client.secret_rotated",
            client_id,
            {"key_prefix": secret_prefix(new_secret)},
            ip,
        )
        await self.refresh(client_id)
        return {
            "client_id": client_id,
            "secret_key": new_secret,
            "key_prefix": secret_prefix(new_secret),
            "rotated_at": detail.get("rotated_at", ""),
            "previous_valid_until": detail.get("previous_valid_until", ""),
        }

    async def record_go_live(
        self,
        client_id: str,
        *,
        actor_type: str,
        actor_id: str,
        ip: Optional[str] = None,
        result: Optional[dict] = None,
    ) -> None:
        await self._audit(
            actor_type,
            actor_id,
            "drop.go_live",
            client_id,
            {"result": result or {}},
            ip,
        )

    # ---------------------------------------------------------------- helpers
    async def refresh(self, client_id: str) -> Optional[dict]:
        """Rebuild ``config:{client_id}`` from the source of truth."""
        config = await self.repository.get_config(client_id)
        if config is None:
            await self.redis.delete(f"config:{client_id}")
            await self.redis.set(f"config:missing:{client_id}", "1", ex=self.missing_ttl)
            return None
        await self._write_cache(client_id, config)
        return config

    async def _write_cache(self, client_id: str, config: dict) -> None:
        mapping = {str(k): "" if v is None else str(v) for k, v in config.items()}
        await self.redis.hset(f"config:{client_id}", mapping=mapping)
        await self.redis.expire(f"config:{client_id}", self.cache_ttl)
        await self.redis.delete(f"config:missing:{client_id}")

    async def _add_active(self, client_id: str) -> None:
        await self.redis.sadd(ACTIVE_SET_KEY, client_id)

    async def _remove_active(self, client_id: str) -> None:
        await self.redis.srem(ACTIVE_SET_KEY, client_id)

    async def _audit(
        self,
        actor_type: str,
        actor_id: str,
        action: str,
        client_id: Optional[str],
        details: Optional[dict],
        ip: Optional[str],
    ) -> None:
        try:
            await self.repository.record_audit(
                actor_type=actor_type,
                actor_id=actor_id,
                action=action,
                client_id=client_id,
                details=details,
                ip=ip,
            )
        except Exception as exc:  # auditing must never break the mutation
            logger.warning("Failed to record audit %s for %s: %s", action, client_id, exc)

    @staticmethod
    def _validate_tiers(tiers: list[str]) -> list[str]:
        invalid = sorted({tier for tier in tiers if not is_known_tier(tier)})
        if invalid:
            raise ValueError(f"Unknown tier flags: {', '.join(invalid)}")
        return sorted({tier for tier in tiers if tier in TIER_FLAGS})

    @staticmethod
    def _normalize_drop(fields: dict) -> dict:
        normalized: dict = {}

        if "redirect_url" in fields:
            redirect_url = (fields["redirect_url"] or "").strip()
            if redirect_url:
                parsed = urlparse(redirect_url)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise ValueError("redirect_url must be an absolute http(s) URL")
            normalized["redirect_url"] = redirect_url

        if "allowed_origins" in fields:
            normalized["allowed_origins"] = normalize_allowed_origins(
                fields["allowed_origins"] or ""
            )

        if "start_time" in fields:
            try:
                normalized["start_time"] = to_utc_datetime(fields["start_time"])
            except Exception as exc:
                raise ValueError("start_time must be an ISO-8601 timestamp or unix timestamp") from exc

        if "auto_start" in fields:
            normalized["auto_start"] = bool(fields["auto_start"])

        if "process_rate" in fields:
            try:
                rate = float(fields["process_rate"])
            except (TypeError, ValueError) as exc:
                raise ValueError("process_rate must be a number") from exc
            if rate <= 0 or rate > MAX_PROCESS_RATE:
                raise ValueError(f"process_rate must be between 0 and {MAX_PROCESS_RATE}")
            normalized["process_rate"] = rate

        if "pre_auth_window_hours" in fields:
            try:
                hours = int(fields["pre_auth_window_hours"])
            except (TypeError, ValueError) as exc:
                raise ValueError("pre_auth_window_hours must be an integer") from exc
            if hours < 1 or hours > 120:
                raise ValueError("pre_auth_window_hours must be between 1 and 120")
            normalized["pre_auth_window_hours"] = hours

        return normalized


async def ensure_demo_client(service: TenantService) -> None:
    """Create the ``default_client`` demo tenant on first boot (demo mode only)."""
    if await service.get_config("default_client") is not None:
        return

    try:
        await service.repository.create_client(
            client_id="default_client",
            name="Demo Client",
            tiers=["tier1_queue"],
            secret_key=None,
            drop=_default_drop(),
        )
    except TenantExistsError:
        return

    await service.refresh("default_client")
    await service._add_active("default_client")
    await service.repository.record_audit(
        actor_type="system",
        actor_id="startup",
        action="client.demo_seeded",
        client_id="default_client",
        details={},
        ip=None,
    )
    logger.warning("Seeded demo tenant default_client (BOUNCER_DEMO_MODE=true)")
