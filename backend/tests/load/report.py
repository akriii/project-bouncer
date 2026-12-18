"""Statistics and report formatting for the Bouncer load-test scripts."""

from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

from tests.load.vuser import VUResult


def percentile(sorted_values: list[float], p: float) -> Optional[float]:
    """Nearest-rank percentile over an already sorted list."""
    if not sorted_values:
        return None
    k = max(0, min(len(sorted_values) - 1, math.ceil(p / 100.0 * len(sorted_values)) - 1))
    return sorted_values[k]


def latency_stats(values: Iterable[float], digits: int = 1) -> Optional[dict]:
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    count = len(vals)
    return {
        "count": count,
        "min": round(vals[0], digits),
        "avg": round(sum(vals) / count, digits),
        "p50": round(percentile(vals, 50), digits),
        "p95": round(percentile(vals, 95), digits),
        "p99": round(percentile(vals, 99), digits),
        "max": round(vals[-1], digits),
    }


def summarize(results: list[VUResult], wall_s: float) -> dict:
    total = len(results)
    outcomes = Counter(result.outcome for result in results)
    cleared = outcomes.get("cleared", 0)
    queued = outcomes.get("queued", 0)
    failed = total - cleared - queued

    join_ok = [r for r in results if r.join_status == 200]
    ws_connected = [r for r in results if r.ws_connect_ms is not None]
    wait_cleared = [r.wait_s for r in results if r.outcome == "cleared" and r.wait_s is not None]
    redeem_results = [r for r in results if r.redeemed is not None]

    error_counts = Counter(r.error for r in results if r.error)
    error_samples: dict = {}
    for result in results:
        if result.error and result.error not in error_samples:
            error_samples[result.error] = result.error_detail

    wall = max(wall_s, 0.001)
    return {
        "total_vus": total,
        "outcomes": {
            "cleared": cleared,
            "queued": queued,
            "failed": failed,
            "join_failed": outcomes.get("join_failed", 0),
            "ws_failed": outcomes.get("ws_failed", 0),
            "ws_error": outcomes.get("ws_error", 0),
        },
        "cleared_rate": round(cleared / total, 4) if total else 0.0,
        "error_rate": round(failed / total, 4) if total else 0.0,
        "queued_rate": round(queued / total, 4) if total else 0.0,
        "wall_s": round(wall_s, 2),
        "throughput": {
            "joins_ok_per_s": round(len(join_ok) / wall, 1),
            "cleared_per_s": round(cleared / wall, 1),
        },
        "join": {
            "ok": len(join_ok),
            "failed": total - len(join_ok),
            "latency_ms": latency_stats([r.join_ms for r in join_ok], digits=1),
        },
        "ws": {
            "connected": len(ws_connected),
            "connect_latency_ms": latency_stats(
                [r.ws_connect_ms for r in ws_connected], digits=1
            ),
        },
        "queue_wait_s": latency_stats(wait_cleared, digits=3),
        "redeem": {
            "enabled": bool(redeem_results),
            "ok": sum(1 for r in redeem_results if r.redeemed is True),
            "failed": sum(1 for r in redeem_results if r.redeemed is False),
            "latency_ms": latency_stats(
                [r.redeem_ms for r in redeem_results if r.redeem_ms is not None], digits=1
            ),
        }
        if redeem_results
        else None,
        "errors": dict(error_counts.most_common()),
        "error_samples": error_samples,
    }


def _stat_line(label: str, stats: Optional[dict], unit: str = "") -> str:
    if not stats:
        return f"  {label}: n/a"
    return (
        f"  {label}: n={stats['count']}  avg {stats['avg']}{unit}  p50 {stats['p50']}{unit}  "
        f"p95 {stats['p95']}{unit}  p99 {stats['p99']}{unit}  min {stats['min']}{unit}  "
        f"max {stats['max']}{unit}"
    )


def format_summary(summary: dict, heading: str = "Summary") -> str:
    outcomes = summary["outcomes"]
    lines = [
        f"--- {heading} ({summary['total_vus']} VUs, wall {summary['wall_s']}s) ---",
        (
            f"  Cleared: {outcomes['cleared']} ({summary['cleared_rate'] * 100:.1f}%)  "
            f"Still queued: {outcomes['queued']}  "
            f"Failed: {outcomes['failed']} ({summary['error_rate'] * 100:.1f}%)"
        ),
        (
            f"  Failure breakdown: join_failed={outcomes['join_failed']}  "
            f"ws_failed={outcomes['ws_failed']}  ws_error={outcomes['ws_error']}"
        ),
        (
            f"  Throughput: joins_ok {summary['throughput']['joins_ok_per_s']}/s  "
            f"cleared {summary['throughput']['cleared_per_s']}/s"
        ),
        f"  Join: ok={summary['join']['ok']}  failed={summary['join']['failed']}",
        _stat_line("Join latency (ms)", summary["join"]["latency_ms"]),
        _stat_line("WS connect latency (ms)", summary["ws"]["connect_latency_ms"]),
        _stat_line("Queue wait (s)", summary["queue_wait_s"], unit="s"),
    ]
    if summary.get("redeem"):
        redeem = summary["redeem"]
        lines.append(f"  Ticket redeem: ok={redeem['ok']}  failed={redeem['failed']}")
        lines.append(_stat_line("Redeem latency (ms)", redeem["latency_ms"]))
    if summary["errors"]:
        lines.append("  Errors:")
        for key, count in summary["errors"].items():
            sample = summary["error_samples"].get(key, "")
            suffix = f"  e.g. {sample}" if sample else ""
            lines.append(f"    - {key}: {count}{suffix}")
    else:
        lines.append("  Errors: none")
    return "\n".join(lines)


def write_json_report(path: str, report: dict) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return target
