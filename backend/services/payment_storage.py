"""Private payment-proof storage (Supabase Storage with local demo fallback).

Real deployments store proof files in the private Supabase Storage bucket
``bouncer-payment-proofs`` using the backend-only service-role key. The bucket
is never public; admin proof previews are streamed through the authenticated
admin API or served via short-lived signed URLs.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import httpx

from core import config as cfg
from core.tiers import demo_mode_enabled

logger = logging.getLogger("uvicorn.error")


class ProofStorageError(RuntimeError):
    pass


class ProofStorageUnavailable(ProofStorageError):
    pass


class ProofNotFoundError(ProofStorageError):
    pass


class ProofStorage:
    name = "base"

    async def save(self, path: str, data: bytes, content_type: str) -> str:
        raise NotImplementedError

    async def read(self, path: str) -> bytes:
        raise NotImplementedError

    async def signed_url(self, path: str, expires_in: int) -> Optional[str]:
        return None


class UnavailableProofStorage(ProofStorage):
    name = "unavailable"

    async def save(self, path: str, data: bytes, content_type: str) -> str:
        raise ProofStorageUnavailable(
            "Payment proof storage is not configured. Set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY and create the private bouncer-payment-proofs bucket."
        )

    async def read(self, path: str) -> bytes:
        raise ProofStorageUnavailable("Payment proof storage is not configured.")

    async def signed_url(self, path: str, expires_in: int) -> Optional[str]:
        raise ProofStorageUnavailable("Payment proof storage is not configured.")


class MemoryProofStorage(ProofStorage):
    """In-memory storage used by unit tests."""

    name = "memory"

    def __init__(self):
        self.files: dict[str, tuple[bytes, str]] = {}

    async def save(self, path: str, data: bytes, content_type: str) -> str:
        self.files[path] = (bytes(data), content_type)
        return path

    async def read(self, path: str) -> bytes:
        if path not in self.files:
            raise ProofNotFoundError(path)
        return self.files[path][0]

    async def signed_url(self, path: str, expires_in: int) -> Optional[str]:
        return f"memory://payment-proofs/{path}"


class LocalProofStorage(ProofStorage):
    """Filesystem fallback for local demo mode when Supabase is not configured."""

    name = "local"

    def __init__(self, directory: Path):
        self.directory = Path(directory).resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def _resolve(self, path: str) -> Path:
        candidate = (self.directory / path.lstrip("/")).resolve()
        if self.directory not in candidate.parents and candidate != self.directory:
            raise ProofStorageError("Invalid proof storage path")
        return candidate

    async def save(self, path: str, data: bytes, content_type: str) -> str:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return path

    async def read(self, path: str) -> bytes:
        target = self._resolve(path)
        if not target.is_file():
            raise ProofNotFoundError(path)
        return target.read_bytes()

    async def signed_url(self, path: str, expires_in: int) -> Optional[str]:
        return None


class SupabaseProofStorage(ProofStorage):
    name = "supabase"

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str,
        *,
        timeout: float = 20.0,
    ):
        self.supabase_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key
        self.bucket = bucket
        self.timeout = timeout

    def _headers(self, content_type: Optional[str] = None) -> dict:
        headers = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _object_url(self, path: str) -> str:
        encoded = quote(path.lstrip("/"), safe="/")
        return f"{self.supabase_url}/storage/v1/object/{quote(self.bucket, safe='')}/{encoded}"

    async def save(self, path: str, data: bytes, content_type: str) -> str:
        url = self._object_url(path)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url,
                    content=data,
                    headers={**self._headers(content_type), "x-upsert": "false"},
                )
        except httpx.HTTPError as exc:
            logger.error("Supabase Storage upload failed: %s", exc)
            raise ProofStorageError("Payment proof storage is temporarily unavailable") from exc

        if response.status_code not in (200, 201):
            logger.error(
                "Supabase Storage upload rejected (%s): %s",
                response.status_code,
                response.text[:300],
            )
            raise ProofStorageError(
                "Could not upload the payment proof. Confirm the private "
                f"{self.bucket!r} storage bucket exists."
            )
        return path

    async def read(self, path: str) -> bytes:
        url = self._object_url(path)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(url, headers=self._headers())
        except httpx.HTTPError as exc:
            logger.error("Supabase Storage download failed: %s", exc)
            raise ProofStorageError("Payment proof storage is temporarily unavailable") from exc

        if response.status_code == 404:
            raise ProofNotFoundError(path)
        if response.status_code != 200:
            logger.error(
                "Supabase Storage download rejected (%s): %s",
                response.status_code,
                response.text[:300],
            )
            raise ProofStorageError("Could not load the payment proof")
        return response.content

    async def signed_url(self, path: str, expires_in: int) -> Optional[str]:
        encoded = quote(path.lstrip("/"), safe="/")
        url = (
            f"{self.supabase_url}/storage/v1/object/sign/"
            f"{quote(self.bucket, safe='')}/{encoded}"
        )
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url,
                    json={"expiresIn": int(expires_in)},
                    headers=self._headers("application/json"),
                )
        except httpx.HTTPError as exc:
            logger.error("Supabase Storage signing failed: %s", exc)
            return None
        if response.status_code != 200:
            logger.warning(
                "Supabase Storage sign rejected (%s): %s",
                response.status_code,
                response.text[:200],
            )
            return None
        signed = response.json().get("signedURL") or response.json().get("signedUrl")
        if not signed:
            return None
        if signed.startswith("http://") or signed.startswith("https://"):
            return signed
        return f"{self.supabase_url}/storage/v1/{signed.lstrip('/')}"


def build_proof_storage() -> ProofStorage:
    if cfg.SUPABASE_URL and cfg.SUPABASE_SERVICE_ROLE_KEY:
        return SupabaseProofStorage(
            cfg.SUPABASE_URL,
            cfg.SUPABASE_SERVICE_ROLE_KEY,
            cfg.PAYMENT_PROOF_BUCKET,
        )
    if demo_mode_enabled():
        logger.warning(
            "Supabase Storage is not configured: using local demo proof storage at %s",
            cfg.BASE_DIR / ".payment_proofs",
        )
        return LocalProofStorage(cfg.BASE_DIR / ".payment_proofs")
    logger.warning(
        "Payment proof storage is not configured: set SUPABASE_URL and "
        "SUPABASE_SERVICE_ROLE_KEY to enable proof uploads"
    )
    return UnavailableProofStorage()
