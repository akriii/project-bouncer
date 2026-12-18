"""Bouncer waiting-room load, spike and performance test runner.

Scenarios
---------
``load``
    Ramped cohort of ``--users`` virtual visitors (``--ramp`` seconds to launch
    them all), each completing the full join -> WebSocket wait -> entry ticket
    (optional ticket redemption) lifecycle.

``spike``
    Sudden thundering-herd burst: all ``--users`` visitors launch at once, then
    ``GET /health`` is polled for ``--recovery-window`` seconds to measure how
    quickly the deployment recovers (time to first OK, time to two consecutive
    OK probes).

``performance``
    Stepwise capacity test: simultaneous cohorts of ``--start-users``,
    ``--start-users + --step-users``, ... run one after another. Stops at the
    first step that exceeds the error-rate / cleared-rate thresholds so the
    highest passing cohort is reported as the observed capacity ceiling.

Targets
-------
``--target local``  -> ``http://localhost:8000`` (override: ``BOUNCER_LOCAL_URL``)
``--target cloud``  -> ``https://bouncer-api.onrender.com`` (override: ``BOUNCER_CLOUD_URL``)
``--base-url URL``  -> any explicit API base URL (wins over ``--target``)

Usage (run from ``backend/``)::

    python tests/load/bouncer_loadtest.py --scenario load --target local --users 100 --ramp 10
    python tests/load/bouncer_loadtest.py --scenario spike --target cloud --users 200
    python tests/load/bouncer_loadtest.py --scenario performance --target local \
        --start-users 10 --step-users 20 --steps 5

See ``tests/load/README.md`` for provisioning, Tier 2/3 caveats and
interpreting the results. Full JSON reports can be written with ``--json-out``.
"""

from __future__ import annotations

import argparse
import asyncio
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Allow both `python -m tests.load.bouncer_loadtest` and direct execution
# (`python tests/load/bouncer_loadtest.py`) from backend/ or the repo root.
if __package__ in (None, ""):
    backend_dir = Path(__file__).resolve().parents[2]
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))
    __package__ = "tests.load"

try:
    import httpx
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit(
        f"Missing load-test dependency '{exc.name}'. "
        "Install with: pip install httpx websockets pyjwt"
    ) from exc

from tests.load.provision import (  # noqa: E402
    DEFAULT_REDIRECT_URL,
    create_loadtest_client,
    fetch_client_metrics,
    flush_client_lanes,
    resolve_admin_credentials,
    resolve_base_url,
    set_client_status,
    wait_for_health,
)
from tests.load.report import format_summary, summarize, write_json_report  # noqa: E402
from tests.load.vuser import http_to_ws, simulate_vuser  # noqa: E402


def parse_tiers(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def max_planned_users(args) -> int:
    if args.scenario == "performance":
        return args.start_users + max(args.steps - 1, 0) * args.step_users
    return args.users


async def probe_health(
    client: httpx.AsyncClient, base_url: str, timeout: float = 15.0
) -> dict:
    started = time.perf_counter()
    try:
        response = await client.get(f"{base_url}/health", timeout=timeout)
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        try:
            body = response.json()
        except Exception:
            body = {}
        return {
            "ok": response.status_code == 200,
            "status_code": response.status_code,
            "status": body.get("status"),
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        return {
            "ok": False,
            "status_code": None,
            "status": f"error:{type(exc).__name__}",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }


async def run_cohort(
    users: int,
    ramp_s: float,
    vuser_kwargs: dict,
) -> tuple[list, float]:
    """Run ``users`` virtual visitors.

    ``ramp_s <= 0`` releases everyone through a shared start gate for a
    simultaneous burst (spike / performance steps). ``ramp_s > 0`` staggers
    task creation evenly across the ramp window.
    """
    if ramp_s <= 0:
        gate = asyncio.Event()
        tasks = [
            asyncio.create_task(simulate_vuser(i, start_event=gate, **vuser_kwargs))
            for i in range(users)
        ]
        await asyncio.sleep(0)
        started = time.perf_counter()
        gate.set()
        results = await asyncio.gather(*tasks)
        return list(results), time.perf_counter() - started

    started = time.perf_counter()
    delay = ramp_s / max(users, 1)
    tasks = []
    for index in range(users):
        tasks.append(asyncio.create_task(simulate_vuser(index, **vuser_kwargs)))
        if index < users - 1:
            await asyncio.sleep(delay)
    results = await asyncio.gather(*tasks)
    return list(results), time.perf_counter() - started


async def run_recovery_probes(
    client: httpx.AsyncClient,
    base_url: str,
    *,
    burst_started: float,
    burst_done_at: list,
    window_s: float,
    interval_s: float,
) -> dict:
    """Poll ``GET /health`` during the burst and until it recovers afterwards.

    Probes start alongside the burst. They are classed ``during_burst`` until
    the caller records the burst completion time in ``burst_done_at[0]``; from
    then on the loop waits for two consecutive OK probes (or ``window_s``).
    """
    timeline = []
    consecutive_after_ok = 0
    first_ok_after_burst: Optional[float] = None
    recovered_at: Optional[float] = None

    while True:
        probe = await probe_health(client, base_url)
        now = time.perf_counter()
        done_ts = burst_done_at[0]
        phase = "after_burst" if done_ts is not None else "during_burst"
        elapsed = now - burst_started
        timeline.append({"t_s": round(elapsed, 2), "phase": phase, **probe})

        if phase == "after_burst":
            since_done = now - done_ts
            if probe["ok"]:
                consecutive_after_ok += 1
                if first_ok_after_burst is None:
                    first_ok_after_burst = round(since_done, 2)
                if consecutive_after_ok >= 2:
                    recovered_at = round(since_done, 2)
                    break
            else:
                consecutive_after_ok = 0
            if since_done >= window_s:
                break

        await asyncio.sleep(interval_s)

    during = [p for p in timeline if p["phase"] == "during_burst"]
    after = [p for p in timeline if p["phase"] == "after_burst"]
    ok_probes = [p for p in timeline if p["ok"]]
    return {
        "probe_interval_s": interval_s,
        "window_s": window_s,
        "probes": len(timeline),
        "probes_during_burst": len(during),
        "probes_after_burst": len(after),
        "failed_probes": sum(1 for p in timeline if not p["ok"]),
        "failed_probes_during_burst": sum(1 for p in during if not p["ok"]),
        "failed_probes_after_burst": sum(1 for p in after if not p["ok"]),
        "time_to_first_ok_after_burst_s": first_ok_after_burst,
        "time_to_recovered_after_burst_s": recovered_at,
        "recovered": recovered_at is not None,
        "max_ok_latency_ms": max((p["latency_ms"] for p in ok_probes), default=None),
        "timeline": timeline,
    }


def evaluate(summary: dict, args) -> dict:
    reasons = []
    if summary["error_rate"] > args.max_error_rate:
        reasons.append(
            f"error_rate {summary['error_rate'] * 100:.1f}% > {args.max_error_rate * 100:.1f}%"
        )
    if summary["cleared_rate"] < args.min_cleared_rate:
        reasons.append(
            f"cleared_rate {summary['cleared_rate'] * 100:.1f}% < {args.min_cleared_rate * 100:.1f}%"
        )
    redeem = summary.get("redeem") or {}
    redeem_failed = redeem.get("failed", 0)
    redeem_total = redeem.get("ok", 0) + redeem_failed
    if redeem_total and redeem_failed / redeem_total > args.max_error_rate:
        reasons.append(
            f"redeem_failure_rate {redeem_failed / redeem_total * 100:.1f}% > "
            f"{args.max_error_rate * 100:.1f}%"
        )
    return {"passed": not reasons, "reasons": reasons}


def format_step_line(step: int, users: int, summary: dict, verdict: dict) -> str:
    latency = summary["join"]["latency_ms"] or {}
    status = "PASS"
    if not verdict["passed"]:
        status = "FAIL (" + "; ".join(verdict["reasons"]) + ")"
    return (
        f"Step {step}: users={users}  "
        f"cleared={summary['outcomes']['cleared']}/{users} ({summary['cleared_rate'] * 100:.1f}%)  "
        f"queued={summary['outcomes']['queued']}  failed={summary['outcomes']['failed']}  "
        f"join p50={latency.get('p50', 'n/a')}ms p95={latency.get('p95', 'n/a')}ms "
        f"p99={latency.get('p99', 'n/a')}ms  joins/s={summary['throughput']['joins_ok_per_s']}  "
        f"wall={summary['wall_s']}s  {status}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Bouncer virtual-user load / spike / performance tester. "
            "See tests/load/README.md for details."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--scenario", choices=("load", "spike", "performance"), default="load")
    parser.add_argument("--target", choices=("local", "cloud"), default="local")
    parser.add_argument("--base-url", default=None, help="Explicit API base URL (overrides --target)")
    parser.add_argument("--label", default="", help="Optional label stored in the JSON report")

    # Tenant selection / provisioning
    parser.add_argument("--client-id", default=None, help="Use an existing client instead of provisioning")
    parser.add_argument("--client-secret", default=None, help="Client signing secret (required for Tier 3 intent tokens)")
    parser.add_argument("--tiers", default="tier1_queue", help="Tiers for auto-provisioned client (comma separated)")
    parser.add_argument("--process-rate", type=float, default=1000.0, help="process_rate for auto-provisioned client (visitors/sec)")
    parser.add_argument("--redirect-url", default=DEFAULT_REDIRECT_URL)
    parser.add_argument("--allowed-origins", default="")
    parser.add_argument("--event-id", default="default", help="Event id used inside signed Tier 3 intent tokens")
    parser.add_argument("--return-to", default=None, help="Optional return_to URL sent in /join (must be allowed by the client)")
    parser.add_argument("--admin-username", default=None)
    parser.add_argument("--admin-password", default=None)

    # Load / spike sizing
    parser.add_argument("--users", type=int, default=100, help="Virtual users for load/spike scenarios")
    parser.add_argument("--ramp", type=float, default=10.0, help="Load scenario: seconds over which to launch VUs")

    # Spike recovery
    parser.add_argument("--recovery-window", type=float, default=60.0, help="Spike scenario: seconds to keep probing /health after the burst ends")
    parser.add_argument("--recovery-interval", type=float, default=2.0, help="Spike scenario: seconds between /health probes")

    # Performance step test
    parser.add_argument("--start-users", type=int, default=10, help="Performance: first cohort size")
    parser.add_argument("--step-users", type=int, default=20, help="Performance: VUs added per step")
    parser.add_argument("--steps", type=int, default=5, help="Performance: maximum number of steps")
    parser.add_argument("--step-pause", type=float, default=3.0, help="Performance: pause between steps (seconds)")

    # Behaviour / thresholds
    parser.add_argument("--max-wait", type=float, default=300.0, help="Per-VU seconds to wait for an entry ticket before recording queued")
    parser.add_argument("--http-timeout", type=float, default=30.0, help="HTTP request timeout (seconds)")
    parser.add_argument("--connect-timeout", type=float, default=30.0, help="WebSocket handshake timeout (seconds)")
    parser.add_argument("--client-concurrency", type=int, default=0, help="Cap simultaneous HTTP requests from the generator (0 = unlimited)")
    parser.add_argument("--redeem", action="store_true", help="Call POST /tickets/redeem with each issued entry ticket")
    parser.add_argument("--flush", action="store_true", help="Flush the test client's lanes after the run (requires secret)")
    parser.add_argument("--flush-between-steps", action="store_true", help="Performance: flush lanes after each step")
    parser.add_argument("--suspend-after", action="store_true", help="Suspend an auto-provisioned test client after the run")
    parser.add_argument("--warmup-timeout", type=float, default=120.0, help="Seconds to wait for GET /health (Render cold start)")
    parser.add_argument("--max-error-rate", type=float, default=0.05, help="Allowed failed-VU fraction before a step/run fails")
    parser.add_argument("--min-cleared-rate", type=float, default=0.95, help="Required cleared-VU fraction for a passing run/step")
    parser.add_argument("--json-out", default=None, help="Write the full JSON report to this path")

    return parser


async def async_main(args) -> int:
    for name in ("users", "start_users", "step_users", "steps"):
        if getattr(args, name) < 1:
            print(f"--{name.replace('_', '-')} must be >= 1", file=sys.stderr)
            return 2

    base_url = resolve_base_url(args.target, args.base_url)
    ws_base = http_to_ws(base_url)
    max_users = max_planned_users(args)
    max_connections = max(max_users + 100, 200)
    limits = httpx.Limits(
        max_connections=max_connections,
        max_keepalive_connections=min(max_connections, max_users + 20),
    )
    timeout = httpx.Timeout(args.http_timeout)

    started_at = datetime.now(timezone.utc)
    print(f"Bouncer load test - scenario={args.scenario} target={args.target} url={base_url}")
    print(
        f"Planned max VUs: {max_users}  max_wait={args.max_wait}s  "
        f"http_timeout={args.http_timeout}s  cleared_min={args.min_cleared_rate * 100:.0f}%  "
        f"error_max={args.max_error_rate * 100:.0f}%"
    )

    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        print("Warming up target via GET /health ...", flush=True)
        warmup = await wait_for_health(client, base_url, timeout_s=args.warmup_timeout)
        if not warmup.get("ok"):
            print(
                f"Target {base_url} is not healthy after {args.warmup_timeout:.0f}s: "
                f"{warmup.get('error') or warmup.get('status_code')}",
                file=sys.stderr,
            )
            return 2
        print(
            f"Target healthy: status={warmup['status']} attempts={warmup['attempts']} "
            f"warmup={warmup['elapsed_s']}s",
            flush=True,
        )

        admin_creds = resolve_admin_credentials(
            base_url, args.admin_username, args.admin_password
        )
        client_id = args.client_id
        secret = args.client_secret
        provisioned = None

        if not client_id:
            if not admin_creds[0] or not admin_creds[1]:
                print(
                    "No --client-id provided and no admin credentials found.\n"
                    "Pass --client-id/--client-secret for an existing client, or provide "
                    "--admin-username/--admin-password (or BOUNCER_ADMIN_USERNAME / "
                    "BOUNCER_ADMIN_PASSWORD). For cloud targets backend/.env is not read "
                    "automatically because the deployment's admin password differs.",
                    file=sys.stderr,
                )
                return 2
            tiers = parse_tiers(args.tiers)
            print(
                f"Provisioning throwaway client (tiers={tiers}, process_rate={args.process_rate}/s) ...",
                flush=True,
            )
            try:
                provisioned = await create_loadtest_client(
                    client,
                    base_url=base_url,
                    credentials=admin_creds,
                    tiers=tiers,
                    process_rate=args.process_rate,
                    redirect_url=args.redirect_url,
                    allowed_origins=args.allowed_origins,
                )
            except Exception as exc:
                print(f"Provisioning failed: {exc}", file=sys.stderr)
                return 2
            client_id = provisioned["client_id"]
            secret = provisioned["secret_key"]
            print(
                f"Using client {client_id} (secret {secret[:8]}..., tiers={provisioned['tiers']}, "
                f"event={provisioned['event_id']})"
            )
        else:
            print(
                f"Using existing client {client_id}"
                + (" with intent-signing secret" if secret else " (no secret; Tier 3 needs --client-secret)")
            )

        client_event_id = provisioned["event_id"] if provisioned else args.event_id
        metrics_before = (
            await fetch_client_metrics(client, base_url, client_id, secret) if secret else None
        )
        health_before = await probe_health(client, base_url)

        http_semaphore = (
            asyncio.Semaphore(args.client_concurrency) if args.client_concurrency > 0 else None
        )
        vuser_kwargs = {
            "client": client,
            "base_url": base_url,
            "ws_base": ws_base,
            "client_id": client_id,
            "return_to": args.return_to,
            "event_id": None,
            "intent_secret": secret,
            "intent_event_id": args.event_id,
            "max_wait_s": args.max_wait,
            "connect_timeout_s": args.connect_timeout,
            "redeem": args.redeem,
            "http_semaphore": http_semaphore,
        }

        report = {
            "meta": {
                "label": args.label,
                "scenario": args.scenario,
                "target": args.target,
                "base_url": base_url,
                "started_at": started_at.isoformat(),
                "finished_at": None,
                "python": platform.python_version(),
                "config": {
                    "users": args.users if args.scenario != "performance" else None,
                    "ramp_s": args.ramp if args.scenario == "load" else None,
                    "start_users": args.start_users if args.scenario == "performance" else None,
                    "step_users": args.step_users if args.scenario == "performance" else None,
                    "steps": args.steps if args.scenario == "performance" else None,
                    "max_wait_s": args.max_wait,
                    "http_timeout_s": args.http_timeout,
                    "connect_timeout_s": args.connect_timeout,
                    "redeem": args.redeem,
                    "max_error_rate": args.max_error_rate,
                    "min_cleared_rate": args.min_cleared_rate,
                    "event_id": args.event_id,
                },
            },
            "warmup": warmup,
            "health_before": health_before,
            "client": {
                "client_id": client_id,
                "provisioned": provisioned is not None,
                "tiers": provisioned["tiers"] if provisioned else None,
                "process_rate": provisioned["process_rate"] if provisioned else None,
            },
            "client_metrics_before": metrics_before,
        }

        exit_code = 0

        if args.scenario == "load":
            results, wall_s = await run_cohort(args.users, args.ramp, vuser_kwargs)
            summary = summarize(results, wall_s)
            verdict = evaluate(summary, args)
            print()
            print(format_summary(summary, heading=f"Load test - {args.users} VUs"))
            report["summary"] = summary
            report["verdict"] = verdict
            exit_code = 0 if verdict["passed"] else 1

        elif args.scenario == "spike":
            gate = asyncio.Event()
            tasks = [
                asyncio.create_task(simulate_vuser(i, start_event=gate, **vuser_kwargs))
                for i in range(args.users)
            ]
            await asyncio.sleep(0)

            burst_done_at: list = [None]
            burst_started = time.perf_counter()
            print(
                f"Releasing {args.users} VUs simultaneously; polling GET /health every "
                f"{args.recovery_interval}s (recovery window {args.recovery_window}s after burst) ...",
                flush=True,
            )
            prober = asyncio.create_task(
                run_recovery_probes(
                    client,
                    base_url,
                    burst_started=burst_started,
                    burst_done_at=burst_done_at,
                    window_s=args.recovery_window,
                    interval_s=args.recovery_interval,
                )
            )
            gate.set()
            results = list(await asyncio.gather(*tasks))
            burst_ended = time.perf_counter()
            burst_done_at[0] = burst_ended
            wall_s = burst_ended - burst_started

            summary = summarize(results, wall_s)
            recovery = await prober
            print()
            print(format_summary(summary, heading=f"Spike burst - {args.users} VUs at once"))
            print(
                f"Recovery: probes={recovery['probes']} "
                f"failed_during_burst={recovery['failed_probes_during_burst']} "
                f"failed_after_burst={recovery['failed_probes_after_burst']} "
                f"first_ok_after_burst={recovery['time_to_first_ok_after_burst_s']}s "
                f"recovered(2x OK after burst)={recovery['time_to_recovered_after_burst_s']}s "
                f"max_ok_latency={recovery['max_ok_latency_ms']}ms"
            )
            verdict = evaluate(summary, args)
            if not recovery["recovered"]:
                verdict["passed"] = False
                verdict["reasons"].append(
                    f"health did not return to 2 consecutive OK probes within "
                    f"{args.recovery_window:.0f}s after the burst"
                )
            report["summary"] = summary
            report["recovery"] = recovery
            report["verdict"] = verdict
            exit_code = 0 if verdict["passed"] else 1

        else:  # performance
            steps_out = []
            any_passed = False
            for step in range(1, args.steps + 1):
                users = args.start_users + (step - 1) * args.step_users
                results, wall_s = await run_cohort(users, 0.0, vuser_kwargs)
                summary = summarize(results, wall_s)
                verdict = evaluate(summary, args)
                steps_out.append(
                    {"step": step, "users": users, "summary": summary, "verdict": verdict}
                )
                print(format_step_line(step, users, summary, verdict), flush=True)
                if verdict["passed"]:
                    any_passed = True
                if args.flush_between_steps and secret:
                    await flush_client_lanes(
                        client, base_url, client_id, secret, event_id=client_event_id
                    )
                if not verdict["passed"]:
                    break
                if step < args.steps and args.step_pause > 0:
                    await asyncio.sleep(args.step_pause)

            max_passing = max(
                (s["users"] for s in steps_out if s["verdict"]["passed"]), default=0
            )
            first_failing = next((s for s in steps_out if not s["verdict"]["passed"]), None)
            capacity = {
                "max_passing_users": max_passing,
                "first_failing_step": first_failing["step"] if first_failing else None,
                "first_failing_users": first_failing["users"] if first_failing else None,
            }
            report["steps"] = steps_out
            report["capacity"] = capacity
            if not any_passed:
                verdict = {
                    "passed": False,
                    "reasons": ["no performance step met the error/cleared thresholds"],
                }
            else:
                verdict = {"passed": True, "reasons": []}
            report["verdict"] = verdict
            print()
            print(
                f"Capacity verdict: highest passing cohort = {max_passing} VUs"
                + (
                    f"; first failing cohort = {first_failing['users']} VUs "
                    f"(step {first_failing['step']})"
                    if first_failing
                    else "; all steps passed"
                )
            )
            exit_code = 0 if any_passed else 1

        report["health_after"] = await probe_health(client, base_url)
        report["client_metrics_after"] = (
            await fetch_client_metrics(client, base_url, client_id, secret) if secret else None
        )

        before_admitted = (metrics_before or {}).get("admitted_users")
        after_metrics = report["client_metrics_after"] or {}
        if before_admitted is not None and "admitted_users" in after_metrics:
            print(
                f"Server-side admitted_users delta: "
                f"{after_metrics['admitted_users'] - before_admitted} "
                f"(queue now {after_metrics.get('queue_count')}, "
                f"holding pool {after_metrics.get('holding_pool_count')})"
            )

        if args.flush:
            if secret:
                report["flush"] = await flush_client_lanes(
                    client, base_url, client_id, secret, event_id=client_event_id
                )
                print(f"Flushed test lanes: {report['flush']}")
            else:
                print("--flush requested but no client secret is available; skipping.", file=sys.stderr)

        if args.suspend_after:
            if provisioned is None:
                print(
                    "--suspend-after only applies to clients provisioned by this run; skipping.",
                    file=sys.stderr,
                )
            elif admin_creds[0] and admin_creds[1]:
                suspended = await set_client_status(
                    client,
                    base_url=base_url,
                    credentials=admin_creds,
                    client_id=client_id,
                    status="suspended",
                )
                print(f"Suspend test client {client_id}: {'ok' if suspended else 'failed'}")
                report["suspended_after"] = suspended

        report["meta"]["finished_at"] = datetime.now(timezone.utc).isoformat()
        verdict = report.get("verdict") or {}
        print(f"\nVerdict: {'PASS' if verdict.get('passed') else 'FAIL'}")
        for reason in verdict.get("reasons", []):
            print(f"  - {reason}")

        if args.json_out:
            path = write_json_report(args.json_out, report)
            print(f"JSON report written to {path}")

        return exit_code


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(async_main(args))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
