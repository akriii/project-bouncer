"""Provisioning and admin helpers for the Bouncer load-test scripts.

A load-test run needs a tenant to send virtual visitors to. These helpers use
the public admin API (``POST /admin/login`` + ``POST /admin/clients``) to
create a throwaway client with a known signing secret, so the same workflow
works against local Docker and a cloud deployment with no manual setup.

Secrets are only printed/returned for test tenants; never hard-code a real
tenant's secret here.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import httpx

DEFAULT_LOCAL_URL = "http://localhost:8000"
DEFAULT_CLOUD_URL = "https://bouncer-api.onrender.com"
DEFAULT_REDIRECT_URL = "http://localhost:8001/checkout"
DEFAULT_TIERS = ["tier1_queue"]
ALL_LANES = ("auth_queue", "fast_lane", "holding_pool")


def resolve_base_url(target: str, base_url: Optional[str]) -> str:
    if base_url:
        return base_url.rstrip("/")
    if target == "cloud":
        return (os.environ.get("BOUNCER_CLOUD_URL") or DEFAULT_CLOUD_URL).rstrip("/")
    return (os.environ.get("BOUNCER_LOCAL_URL") or DEFAULT_LOCAL_URL).rstrip("/")


def _read_env_file(path: Path) -> dict:
    values: dict = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def resolve_admin_credentials(
    base_url: str, username: Optional[str], password: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """CLI flags > process env > backend/.env (only for a local target)."""
    user = username or os.environ.get("BOUNCER_ADMIN_USERNAME") or os.environ.get("ADMIN_USERNAME")
    pwd = password or os.environ.get("BOUNCER_ADMIN_PASSWORD") or os.environ.get("ADMIN_PASSWORD")

    host = (urlparse(base_url).hostname or "").lower()
    is_local = host in ("localhost", "127.0.0.1", "::1")
    if is_local and (not user or not pwd):
        env_file = Path(__file__).resolve().parents[2] / ".env"
        values = _read_env_file(env_file)
        user = user or values.get("ADMIN_USERNAME")
        pwd = pwd or values.get("ADMIN_PASSWORD")

    return user, pwd


async def wait_for_health(
    client: httpx.AsyncClient, base_url: str, timeout_s: float = 120.0, interval_s: float = 5.0
) -> dict:
    """Poll ``GET /health`` until the target answers 200 (handles Render cold start)."""
    started = time.perf_counter()
    attempts = 0
    last_error = ""
    last_status: Optional[int] = None
    last_body: dict = {}

    while True:
        attempts += 1
        try:
            response = await client.get(f"{base_url}/health", timeout=20.0)
            last_status = response.status_code
            try:
                last_body = response.json()
            except Exception:
                last_body = {}
            if response.status_code == 200:
                return {
                    "ok": True,
                    "attempts": attempts,
                    "elapsed_s": round(time.perf_counter() - started, 2),
                    "status_code": response.status_code,
                    "status": last_body.get("status"),
                    "checks": last_body.get("checks", {}),
                }
            last_error = f"HTTP {response.status_code}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"

        if time.perf_counter() - started >= timeout_s:
            return {
                "ok": False,
                "attempts": attempts,
                "elapsed_s": round(time.perf_counter() - started, 2),
                "status_code": last_status,
                "status": last_body.get("status"),
                "checks": last_body.get("checks", {}),
                "error": last_error,
            }
        await asyncio.sleep(interval_s)


async def admin_login(
    client: httpx.AsyncClient, base_url: str, credentials: tuple[str, str]
) -> str:
    body = {"username": credentials[0]}
    body["password"] = credentials[1]
    response = await client.post(f"{base_url}/admin/login", json=body)
    if response.status_code != 200:
        raise RuntimeError(
            f"Admin login failed (HTTP {response.status_code}): {response.text[:200]}"
        )
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Admin login returned no access_token")
    return token


def _generate_client_id() -> str:
    stamp = time.strftime("%m%d%H%M%S")
    return f"lt_{stamp}_{secrets.token_hex(2)}"


async def create_loadtest_client(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    credentials: tuple[str, str],
    client_id: Optional[str] = None,
    tiers: Optional[list[str]] = None,
    process_rate: float = 1000.0,
    redirect_url: str = DEFAULT_REDIRECT_URL,
    allowed_origins: str = "",
    name: str = "",
    go_live_tier3: bool = True,
) -> dict:
    """Create a throwaway tenant and return ``{client_id, secret_key, tiers, ...}``."""
    tiers = list(tiers or DEFAULT_TIERS)
    client_id = client_id or _generate_client_id()

    admin_token = await admin_login(client, base_url, credentials)
    headers = {"Authorization": f"Bearer {admin_token}"}

    payload = {
        "client_id": client_id,
        "name": name or f"Load test {client_id}",
        "tiers": tiers,
        "drop": {
            "redirect_url": redirect_url,
            "allowed_origins": allowed_origins,
            "start_time": None,
            "auto_start": False,
            "process_rate": process_rate,
            "pre_auth_window_hours": 48,
        },
    }

    response = await client.post(f"{base_url}/admin/clients", json=payload, headers=headers)
    if response.status_code != 201:
        raise RuntimeError(
            f"Provisioning {client_id} failed (HTTP {response.status_code}): {response.text[:300]}"
        )

    detail = response.json()
    event_id = detail.get("event_id") or "default"
    secret_key = detail.get("secret_key")
    if not secret_key:
        raise RuntimeError("Provisioning succeeded but no secret_key was returned")

    go_live_result = None
    if go_live_tier3 and "tier3_lottery" in tiers:
        # Without Go-Live, Tier 3 visitors stay in the holding pool forever.
        go_live = await client.post(
            f"{base_url}/admin/clients/{client_id}/go-live",
            params={"event_id": event_id},
            headers=headers,
        )
        try:
            go_live_result = go_live.json()
        except Exception:
            go_live_result = {"status_code": go_live.status_code, "text": go_live.text[:200]}
        status = (go_live_result or {}).get("status")
        if go_live.status_code != 200 or status not in ("success", "already_live"):
            raise RuntimeError(
                f"Go-Live for {client_id}/{event_id} failed (HTTP {go_live.status_code}): "
                f"{go_live.text[:300]}"
            )

    return {
        "client_id": client_id,
        "secret_key": secret_key,
        "tiers": detail.get("tiers", tiers),
        "event_id": event_id,
        "process_rate": process_rate,
        "go_live": go_live_result,
    }


async def client_login(
    client: httpx.AsyncClient, base_url: str, client_id: str, secret_key: str
) -> Optional[str]:
    try:
        response = await client.post(
            f"{base_url}/client/login", json={"client_id": client_id, "secret_key": secret_key}
        )
    except Exception:
        return None
    if response.status_code != 200:
        return None
    return response.json().get("access_token")


async def fetch_client_metrics(
    client: httpx.AsyncClient, base_url: str, client_id: str, secret_key: str
) -> Optional[dict]:
    token = await client_login(client, base_url, client_id, secret_key)
    if not token:
        return None
    try:
        response = await client.get(
            f"{base_url}/client/metrics", headers={"Authorization": f"Bearer {token}"}
        )
    except Exception:
        return None
    if response.status_code != 200:
        return None
    return response.json()


async def flush_client_lanes(
    client: httpx.AsyncClient,
    base_url: str,
    client_id: str,
    secret_key: str,
    event_id: str = "default",
) -> dict:
    """Flush auth queue, fast lane and holding pool for the test tenant."""
    token = await client_login(client, base_url, client_id, secret_key)
    if not token:
        return {"ok": False, "error": "client login failed"}
    headers = {"Authorization": f"Bearer {token}"}
    results = {}
    for lane in ALL_LANES:
        try:
            response = await client.post(
                f"{base_url}/client/flush/{lane}",
                params={"event_id": event_id},
                headers=headers,
            )
            results[lane] = response.status_code
        except Exception as exc:
            results[lane] = f"error:{type(exc).__name__}"
    return {"ok": all(code == 200 for code in results.values()), "lanes": results}


async def set_client_status(
    client: httpx.AsyncClient,
    *,
    base_url: str,
    credentials: tuple[str, str],
    client_id: str,
    status: str = "suspended",
) -> bool:
    """Suspend/activate a provisioned test tenant so it stops showing as active."""
    try:
        token = await admin_login(client, base_url, credentials)
        response = await client.patch(
            f"{base_url}/admin/clients/{client_id}",
            json={"status": status},
            headers={"Authorization": f"Bearer {token}"},
        )
        return response.status_code == 200
    except Exception:
        return False


def _parse_tiers(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


async def _provision_cli(args) -> int:
    base_url = resolve_base_url(args.target, args.base_url)
    creds = resolve_admin_credentials(base_url, args.admin_username, args.admin_password)
    if not creds[0] or not creds[1]:
        print(
            "Admin credentials are required. Pass --admin-username/--admin-password "
            "(or set BOUNCER_ADMIN_USERNAME / BOUNCER_ADMIN_PASSWORD).\n"
            "For a cloud target, backend/.env is NOT used automatically because the "
            "deployment normally has a different admin password.",
            file=sys.stderr,
        )
        return 2

    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        health = await wait_for_health(client, base_url, timeout_s=args.warmup_timeout)
        if not health.get("ok"):
            print(f"Target {base_url} is not healthy: {health.get('error')}", file=sys.stderr)
            return 2
        try:
            created = await create_loadtest_client(
                client,
                base_url=base_url,
                credentials=creds,
                client_id=args.client_id or None,
                tiers=_parse_tiers(args.tiers),
                process_rate=args.process_rate,
                redirect_url=args.redirect_url,
                allowed_origins=args.allowed_origins,
            )
        except Exception as exc:
            print(f"Provisioning failed: {exc}", file=sys.stderr)
            return 2

    output = {
        "base_url": base_url,
        "client_id": created["client_id"],
        "secret_key": created["secret_key"],
        "tiers": created["tiers"],
        "event_id": created["event_id"],
        "process_rate": created["process_rate"],
    }
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(f"Wrote client credentials to {path}")
    print(json.dumps(output, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision (or prepare) a throwaway Bouncer tenant for load testing."
    )
    parser.add_argument("--target", choices=("local", "cloud"), default="local")
    parser.add_argument("--base-url", default=None, help="Custom API base URL (overrides --target)")
    parser.add_argument("--admin-username", default=None)
    parser.add_argument("--admin-password", default=None)
    parser.add_argument("--client-id", default=None, help="Optional explicit client_id (default lt_<stamp>_<hex>)")
    parser.add_argument(
        "--tiers",
        default="tier1_queue",
        help="Comma-separated tiers (default tier1_queue; tier2_waf has a 5 req/10s per-IP limit)",
    )
    parser.add_argument("--process-rate", type=float, default=1000.0, help="Visitors / second (default 1000)")
    parser.add_argument("--redirect-url", default=DEFAULT_REDIRECT_URL)
    parser.add_argument("--allowed-origins", default="")
    parser.add_argument("--warmup-timeout", type=float, default=120.0)
    parser.add_argument("--json-out", default=None, help="Save credentials JSON to this file")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_provision_cli(args))


if __name__ == "__main__":
    raise SystemExit(main())
