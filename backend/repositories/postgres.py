"""Postgres/Supabase tenant repository (source of truth)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

from core.crypto import decrypt_secret, encrypt_secret, secret_prefix
from core.drops import drop_id_for, event_ids_of, select_active_drop
from core.tenant_projection import build_config_projection, isoformat
from db.models import AuditLog, Client, ClientCredential, ClientTier, Drop
from repositories.base import TenantExistsError, TenantNotFoundError

SECRET_GRACE_HOURS = 24


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aws(value: Optional[datetime]) -> Optional[datetime]:
    """Normalise DB datetimes to timezone-aware UTC for comparisons."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class PostgresTenantRepository:
    durable = True

    def __init__(self, session_factory):
        self._session_factory = session_factory

    # ------------------------------------------------------------------ reads
    async def _load(self, session, client_id: str) -> Optional[Client]:
        result = await session.execute(select(Client).where(Client.client_id == client_id))
        return result.scalar_one_or_none()

    @staticmethod
    def _config_from_client(client: Client) -> dict:
        creds = client.credentials
        secret = decrypt_secret(creds.secret_encrypted) if creds and creds.secret_encrypted else None

        previous_secret = None
        previous_valid_until = _aws(creds.previous_valid_until) if creds else None
        if previous_valid_until is not None:
            if previous_valid_until > _now():
                if creds and creds.previous_secret_encrypted:
                    previous_secret = decrypt_secret(creds.previous_secret_encrypted)
            else:
                previous_valid_until = None

        drop = select_active_drop(client.drops)
        return build_config_projection(
            tiers=[t.tier for t in client.tiers],
            name=client.name or "",
            status=client.status,
            redirect_url=drop.redirect_url if drop else "",
            allowed_origins=drop.allowed_origins if drop else "",
            start_time=drop.start_time if drop else None,
            auto_start=drop.auto_start if drop else False,
            process_rate=float(drop.process_rate) if drop else 20.0,
            pre_auth_window_hours=drop.pre_auth_window_hours if drop else 48,
            secret_key=secret,
            previous_secret_key=previous_secret,
            previous_valid_until=previous_valid_until,
            cached_at=int(_now().timestamp()),
            drop_id=drop.drop_id if drop else "",
            event_id=(drop.event_id if drop else "default"),
            event_ids=event_ids_of(client.drops),
            token_version=(creds.token_version if creds else 1),
        )

    @classmethod
    def _detail_from_client(cls, client: Client) -> dict:
        detail = cls._config_from_client(client)
        for key in ("secret_key", "previous_secret_key", "previous_secret_valid_until", "cached_at"):
            detail.pop(key, None)

        creds = client.credentials
        drop = select_active_drop(client.drops)
        detail.update(
            {
                "client_id": client.client_id,
                "name": client.name or "",
                "status": client.status,
                "tiers": sorted(t.tier for t in client.tiers),
                "key_prefix": creds.secret_prefix if creds else "",
                "has_secret": bool(creds and creds.secret_encrypted),
                "rotated_at": isoformat(creds.rotated_at) if creds else "",
                "previous_valid_until": isoformat(creds.previous_valid_until) if creds else "",
                "created_at": isoformat(client.created_at),
                "updated_at": isoformat(client.updated_at),
                "drop_id": drop.drop_id if drop else "",
                "event_ids": event_ids_of(client.drops),
            }
        )
        return detail

    async def get_config(self, client_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            return self._config_from_client(client) if client else None

    async def get_detail(self, client_id: str) -> Optional[dict]:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            return self._detail_from_client(client) if client else None

    async def list_client_ids(self) -> list[str]:
        async with self._session_factory() as session:
            result = await session.execute(select(Client.client_id).order_by(Client.client_id))
            return list(result.scalars().all())

    async def list_active_client_ids(self) -> list[str]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(Client.client_id)
                .where(Client.status == "active")
                .order_by(Client.client_id)
            )
            return list(result.scalars().all())

    # --------------------------------------------------------------- writes
    async def create_client(
        self,
        *,
        client_id: str,
        name: str,
        tiers: list[str],
        secret_key: Optional[str],
        drop: dict,
    ) -> dict:
        async with self._session_factory() as session:
            existing = await self._load(session, client_id)
            if existing is not None:
                raise TenantExistsError(f"Client {client_id!r} already exists")

            event_id = (drop.get("event_id") or "default").strip() or "default"
            drop_fields = {k: v for k, v in drop.items() if k != "event_id"}

            client = Client(client_id=client_id, name=name or "", status="active")
            client.tiers = [ClientTier(tier=tier) for tier in sorted(set(tiers))]
            client.credentials = ClientCredential(
                secret_encrypted=encrypt_secret(secret_key) if secret_key else None,
                secret_prefix=secret_prefix(secret_key),
            )
            client.drops = [
                Drop(
                    drop_id=drop_id_for(client_id, event_id),
                    event_id=event_id,
                    **drop_fields,
                )
            ]
            session.add(client)
            await session.commit()

            client = await self._load(session, client_id)
            return self._detail_from_client(client)

    async def update_profile(
        self, client_id: str, *, name: Optional[str] = None, status: Optional[str] = None
    ) -> dict:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            if client is None:
                raise TenantNotFoundError(client_id)
            if name is not None:
                client.name = name
            if status is not None:
                client.status = status
            await session.commit()
            client = await self._load(session, client_id)
            return self._detail_from_client(client)

    async def set_tiers(self, client_id: str, tiers: list[str]) -> dict:
        wanted = set(tiers)
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            if client is None:
                raise TenantNotFoundError(client_id)

            current = {row.tier: row for row in client.tiers}
            for tier in sorted(wanted - set(current)):
                client.tiers.append(ClientTier(tier=tier))
            for tier, row in current.items():
                if tier not in wanted:
                    client.tiers.remove(row)

            await session.commit()
            client = await self._load(session, client_id)
            return self._detail_from_client(client)

    async def update_drop(
        self, client_id: str, fields: dict, event_id: Optional[str] = None
    ) -> dict:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            if client is None:
                raise TenantNotFoundError(client_id)

            fields = {k: v for k, v in fields.items() if k != "event_id"}

            if event_id:
                drop = next((d for d in client.drops if d.event_id == event_id), None)
                if drop is None:
                    drop = Drop(drop_id=drop_id_for(client_id, event_id), event_id=event_id)
                    client.drops.append(drop)
            else:
                drop = select_active_drop(client.drops)
                if drop is None:
                    drop = Drop(
                        drop_id=drop_id_for(client_id, "default"), event_id="default"
                    )
                    client.drops.append(drop)

            for key, value in fields.items():
                setattr(drop, key, value)

            await session.commit()
            client = await self._load(session, client_id)
            return self._detail_from_client(client)

    async def rotate_secret(self, client_id: str, new_secret: str) -> dict:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            if client is None:
                raise TenantNotFoundError(client_id)

            creds = client.credentials
            if creds is None:
                creds = ClientCredential(client_id=client_id)
                client.credentials = creds

            now = _now()
            if creds.secret_encrypted:
                creds.previous_secret_encrypted = creds.secret_encrypted
                creds.previous_valid_until = now + timedelta(hours=SECRET_GRACE_HOURS)
            creds.secret_encrypted = encrypt_secret(new_secret)
            creds.secret_prefix = secret_prefix(new_secret)
            creds.rotated_at = now

            await session.commit()
            client = await self._load(session, client_id)
            return self._detail_from_client(client)

    async def bump_token_version(self, client_id: str) -> int:
        async with self._session_factory() as session:
            client = await self._load(session, client_id)
            if client is None:
                raise TenantNotFoundError(client_id)
            creds = client.credentials
            if creds is None:
                creds = ClientCredential(client_id=client_id)
                client.credentials = creds
            creds.token_version = int(creds.token_version or 1) + 1
            await session.commit()
            return creds.token_version

    # ---------------------------------------------------------------- audit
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
        async with self._session_factory() as session:
            session.add(
                AuditLog(
                    actor_type=actor_type,
                    actor_id=actor_id or "",
                    action=action,
                    client_id=client_id,
                    details=details or {},
                    ip=ip,
                )
            )
            await session.commit()

    async def list_audit(self, client_id: Optional[str], limit: int = 50) -> list[dict]:
        async with self._session_factory() as session:
            query = select(AuditLog).order_by(AuditLog.at.desc()).limit(limit)
            if client_id:
                query = query.where(AuditLog.client_id == client_id)
            result = await session.execute(query)
            rows = result.scalars().all()
            return [
                {
                    "id": row.id,
                    "at": isoformat(row.at),
                    "actor_type": row.actor_type,
                    "actor_id": row.actor_id,
                    "action": row.action,
                    "client_id": row.client_id,
                    "details": row.details or {},
                    "ip": row.ip or "",
                }
                for row in rows
            ]
