# Bouncer Load, Spike & Performance Tests

Ad-hoc virtual-user (VU) scripts for measuring how many visitors Bouncer can
handle, and where it starts to fail. They are deliberately **not** unit tests
(files are not named `test_*.py`), so the normal unit-test command
(`python -m unittest discover -s tests -t .`) ignores them.

These scripts drive the real public flow end-to-end:

```
POST /join  ->  WS /ws/waiting-room/{lane}/{session_id}  ->  entry ticket  ->  (optional) POST /tickets/redeem
```

They work against either deployment target:

| Target | Default URL | Override |
|---|---|---|
| `local` | `http://localhost:8000` (nginx -> backend) | `--base-url` or `BOUNCER_LOCAL_URL` |
| `cloud` | `https://bouncer-api.onrender.com` | `--base-url` or `BOUNCER_CLOUD_URL` |

## Files

| File | Purpose |
|---|---|
| `bouncer_loadtest.py` | Main CLI: `--scenario load \| spike \| performance` |
| `vuser.py` | One virtual visitor lifecycle (join, WebSocket wait, redeem) |
| `provision.py` | Admin-API helper to create a throwaway `lt_*` tenant (also runnable standalone) |
| `report.py` | Latency percentiles, summaries, JSON report writer |

## Prerequisites

The scripts need `httpx`, `websockets` and `pyjwt`:

```powershell
# only if your Python environment is missing them
pip install httpx websockets pyjwt
```

Run commands from `backend/` (or use `python backend/tests/load/bouncer_loadtest.py`
from the repo root).

## Quick start (local)

Make sure the local stack is running (`docker compose up -d` -> backend on
`http://localhost:8000` via nginx). The runner auto-provisions a temporary
tenant through the admin API using `ADMIN_USERNAME` / `ADMIN_PASSWORD` from
`backend/.env`:

```powershell
cd backend

# 1) Load test: 100 VUs ramped over 10s, each waiting for an entry ticket
python tests/load/bouncer_loadtest.py --scenario load --target local --users 100 --ramp 10

# 2) Spike test: all 200 VUs hit /join at once, then /health is probed for recovery
python tests/load/bouncer_loadtest.py --scenario spike --target local --users 200 --recovery-window 30

# 3) Performance (capacity) test: stepped simultaneous cohorts, stops at the first failing step
python tests/load/bouncer_loadtest.py --scenario performance --target local `
    --start-users 10 --step-users 25 --steps 6 --json-out results/local-perf.json
```

Auto-provisioned clients get `tier1_queue` and `process_rate=1000` by default
so the queue drains quickly during the test. Change with `--tiers`,
`--process-rate`, `--redirect-url`, `--allowed-origins`. Use `--suspend-after`
to suspend the throwaway client when the run ends, or `--flush` to clear any
left-over queued visitors.

## Quick start (cloud / Render)

Render's admin password is normally **different** from `backend/.env`, and the
script intentionally does not read the local `.env` for cloud targets. Pass the
credentials explicitly (or export `BOUNCER_ADMIN_USERNAME` /
`BOUNCER_ADMIN_PASSWORD`):

```powershell
# Render free tier sleeps after 15 min idle: warmup waits up to 120s by default
python tests/load/bouncer_loadtest.py --scenario load --target cloud `
    --admin-password "<render ADMIN_PASSWORD>" --users 100 --ramp 20 --json-out results/cloud-load.json

python tests/load/bouncer_loadtest.py --scenario spike --target cloud `
    --admin-password "<render ADMIN_PASSWORD>" --users 200 --recovery-window 90

python tests/load/bouncer_loadtest.py --scenario performance --target cloud `
    --admin-password "<render ADMIN_PASSWORD>" --start-users 10 --step-users 25 --steps 6
```

Or provision a tenant once and reuse it (avoids creating a new `lt_*` client
for every run):

```powershell
python tests/load/provision.py --target cloud --admin-password "<render ADMIN_PASSWORD>" `
    --process-rate 1000 --json-out results/cloud-client.json

python tests/load/bouncer_loadtest.py --scenario load --target cloud `
    --client-id lt_... --client-secret <secret> --users 100 --ramp 20
```

> **Free-plan reality check:** Render free has 512 MB RAM / 0.1 CPU / 1
> instance and free Key Value has 25 MB (no persistence). Expect the cloud
> numbers to reflect those limits — the runner is meant to *measure* them so
> they can be compared against a paid instance. See `current-progress.md`
> §4.11 for the capacity plan.

## Scenarios

### `load`
- `--users N` VUs launched evenly across `--ramp` seconds (0 = all at once).
- Measures join latency, WebSocket connect latency, total queue wait
  (join start -> entry ticket), throughput (joins/cleared per second),
  cleared rate, and failures by type/status.
- Passes when `error_rate <= --max-error-rate` (default 5%) and
  `cleared_rate >= --min-cleared-rate` (default 95%).

### `spike`
- All `--users` VUs fire simultaneously (thundering herd).
- `GET /health` is polled every `--recovery-interval` seconds while the burst
  runs and for up to `--recovery-window` seconds after it finishes. Reports
  probes/failures during the burst, `time_to_first_ok_after_burst_s` and
  `time_to_recovered_after_burst_s` (two consecutive OK probes), plus the probe
  timeline in the JSON report.
- Useful for catching cold starts, connection refusals, rate-limit bursts and
  event-loop stalls.

### `performance`
- Runs simultaneous cohorts: `--start-users`, then `+ --step-users` per step,
  up to `--steps` steps, pausing `--step-pause` seconds between steps.
- Each step is checked against the same thresholds; the run stops at the
  first failing step. The report includes `capacity.max_passing_users` and
  the first failing cohort size — the observed capacity ceiling for that
  deployment/tier configuration.
- `--flush-between-steps` empties the test tenant's lanes between steps so
  earlier cohorts do not skew later ones.

## Tiers and rate limits

- **Default provisioning is Tier 1 only (`tier1_queue`).** This is the right
  choice for capacity measurement.
- **Tier 2 (`tier2_waf`)** has a built-in IP rate limit of **5 requests / 10
  seconds per IP per client**. A single load generator (localhost or one
  cloud IP) will get `429` responses after 5 joins, so Tier 2 is only useful
  here for small functional checks, not for high-VU capacity numbers. Use
  Tier 1 for throughput tests, or distribute generators across distinct IPs
  if you must test Tier 2 at scale.
- **Tier 3 (`tier3_lottery`)** requires an `X-Intent-Token` signed with the
  client's `secret_key`. The runner signs a fresh single-use token per VU when
  it has the secret (`--client-secret`, or the auto-provisioned secret). When
  auto-provisioning includes `tier3_lottery`, the script also triggers Go-Live
  automatically so VUs land directly in the active queue instead of the
  holding pool. For an existing Tier 3 client, make sure the drop is live
  (otherwise VUs stay in `holding_pool` and show up as `queued`).

## Options reference

| Flag | Default | Meaning |
|---|---|---|
| `--scenario` | `load` | `load`, `spike`, or `performance` |
| `--target` | `local` | `local` or `cloud` |
| `--base-url` | - | Explicit API base URL (wins over `--target`) |
| `--client-id` / `--client-secret` | auto-provision | Reuse an existing tenant (give the secret for metrics/Tier 3/flush) |
| `--tiers` | `tier1_queue` | Tiers for an auto-provisioned client |
| `--process-rate` | `1000` | `process_rate` for an auto-provisioned client |
| `--users` | `100` | VUs for `load` / `spike` |
| `--ramp` | `10` | `load`: seconds to spread VU launches across |
| `--max-wait` | `300` | Per-VU seconds to wait for an entry ticket before counting as `queued` |
| `--start-users` / `--step-users` / `--steps` | `10` / `20` / `5` | `performance` staircase |
| `--step-pause` | `3` | `performance`: pause between steps (s) |
| `--recovery-window` / `--recovery-interval` | `60` / `2` | `spike`: `/health` probe window after burst and interval (s) |
| `--redeem` | off | Also call `POST /tickets/redeem` with every entry ticket |
| `--flush` | off | Flush the test client's lanes after the run |
| `--flush-between-steps` | off | `performance`: flush lanes between steps |
| `--suspend-after` | off | Suspend an auto-provisioned client after the run |
| `--warmup-timeout` | `120` | Seconds to wait for `/health` (Render cold start) |
| `--http-timeout` / `--connect-timeout` | `30` / `30` | Request and WebSocket handshake timeouts (s) |
| `--client-concurrency` | `0` | Cap simultaneous HTTP requests from the generator (0 = unlimited) |
| `--max-error-rate` / `--min-cleared-rate` | `0.05` / `0.95` | Pass/fail thresholds |
| `--json-out` | - | Path for the full JSON report |

## Reading the results

- **Cleared rate**: VUs that received an entry ticket within `--max-wait`.
- **Queued**: still waiting when `--max-wait` expired (not counted as a
  failure, but enough of them will fail `--min-cleared-rate`). For a healthy
  load test with sufficient `process_rate`, queued should be 0.
- **Failed**: `join_failed` (HTTP/network errors — errors include status code
  and response snippet), `ws_failed` (handshake failures/timeouts), or
  `ws_error` (server error message / closed before clear).
- **Ticket redeem** (`--redeem`): failures are listed under Errors; the verdict
  also fails if `redeem_failed / redeem_attempts` exceeds `--max-error-rate`.
- **Join latency**: HTTP time for `POST /join` (successful requests).
- **WS connect latency**: WebSocket handshake time after a successful join.
- **Queue wait**: `join` start -> `cleared` message (includes queue time).
- **Server-side delta**: the runner logs in as the test client (when it has
  the secret) and prints the change in `admitted_users`, plus remaining
  `queue_count` / `holding_pool_count`, so you can cross-check client-side
  cleared counts against server metrics.

Exit codes: `0` = run passed thresholds, `1` = thresholds failed,
`2` = configuration/health/health-warmup error.

Windows note: for large `--users`, raise the OS file-descriptor/ephemeral-port
budget or lower `--client-concurrency`; the generator itself can become the
bottleneck before Bouncer does. On Linux/macOS run `ulimit -n 65535` first.

## Cleanup

Auto-provisioned test tenants are named `lt_<time>_<hex>`. They remain in the
registry unless suspended: use `--suspend-after`, or open the Admin Dashboard
and suspend them. Use `--flush` to clear any test visitors left queued (their
session hashes expire on the 1 hour TTL regardless).
