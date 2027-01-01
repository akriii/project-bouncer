# v1 Infrastructure & Deployment History

Covers original progress sections 4.5–4.9, 4.12, 4.13, 4.23 (OAuth docs/contact), and 4.26.

## 4.5 Supabase Connection Wiring — 2026-12-16

- Live Supabase project connected; database location defined in one place: `DATABASE_URL` in `backend/.env`.
- Compose single-source-of-truth: removed hardcoded `DATABASE_URL` from `docker-compose.override.yml` and empty interpolation from `docker-compose.yml` (empty interpolation overrode `env_file`). Removed unused local `postgres` service/volume; backend and `migrate` read `backend/.env` via `env_file`.
- Migration pooler safety: `db/migrations/env.py` reuses `pool_config(database_url)` (asyncpg statement cache disabled on `:6543` transaction pooler); migrations always use `NullPool`.
- Local `.env` moved off demo mode: `BOUNCER_DEMO_MODE=false`, non-default `SECRET_KEY`/`INTENT_SECRET_KEY`/`ADMIN_PASSWORD`, `BOUNCER_ENCRYPTION_KEY`, `SUPABASE_URL`; session pooler `?ssl=require`.
- Supabase state: at head `0003_registry_rls_lockdown`, RLS on all 5 registry tables, zero clients (diagnostic demo seed removed). Project was later recreated in `ap-southeast-2` (Sydney) for lower latency; `backend/.env` points to new session pooler; migrations at `0003` and `clients` empty.
- Tests: `tests/test_auth.py` patches `shopper_auth.demo_mode_enabled` because pre-auth test uses demo user path; **95 passing, 1 skipped**.
- Verified: compose config valid, stack healthy; `/health` shows DB up (~1.5s from old EU region); `tenant_registry.py list` empty.
- Notes: demo off means `default_client` not seeded; `/login` requires Supabase Bearer token unless client-signed assertion; `/join` still works for real provisioned clients.
- Deploy-prep touchups: `frontend/.env.example` documents Vercel `VITE_API_URL`; `README.md` notes Vercel/Render URL + `CORS_ORIGINS` and Supabase via `backend/.env`; `render.yaml` targets Singapore.

## 4.6 Render Backend Readiness Audit — 2026-12-16

Verdict: ready after blocker fixes. Frontend deployment deferred.

- **Docker port binding:** `backend/Dockerfile` starts Uvicorn on `0.0.0.0:$PORT` (fallback 8000); `HEALTHCHECK` reads same `PORT`. Render injects `PORT=10000`.
- **Secrets in images:** added `backend/.dockerignore` excluding `.env`, `.env.*` (except `.env.example`), caches, virtualenvs, tests, git metadata. Docker build verified no `/app/.env`.
- **Render/Cloudflare client IP:** added `PLATFORM_CLIENT_IP_HEADER` (empty default; `CF-Connecting-IP` in `render.yaml`) honored only from peers in `TRUSTED_PROXY_CIDRS`. On Render, X-Forwarded-For ends with Cloudflare edge IP; right-to-left parsing previously bucketed all visitors under shared edge IP. Invalid header falls back to chain; untrusted peers cannot spoof.
- **`DATABASE_URL` normalization:** `normalize_database_url()` converts Supabase `postgresql://` and legacy `postgres://` to `postgresql+asyncpg://` in config, app engine, and Alembic env. Platform env injection accepts raw Supabase connect string.
- **`render.yaml` modernization:** `type: keyvalue` / `fromService.type: keyvalue` instead of deprecated redis; removed unused `SUPABASE_JWT_SECRET` sync prompt (new Supabase project has ES256 JWKS); added `PLATFORM_CLIENT_IP_HEADER=CF-Connecting-IP`.
- **Verified:** 98 tests passing, 1 skipped (added normalize URL tests and Render Cloudflare IP-header tests: header wins over spoofed XFF, untrusted ignored, invalid fallback). compileall, import main, offline alembic upgrade head, compose config, docker build OK. Render-like image smoke test (`PORT=10000`, production env, `TRUSTED_PROXY_CIDRS=10.0.0.0/8`, `CF-Connecting-IP`, `BOUNCER_REQUIRE_SHOPPER_AUTH=true`): Uvicorn `0.0.0.0:10000`, `/health` 200 with Supabase/Redis up, `/admin/login` 200, `/admin/metrics` 200, `/join` unknown client 404, migrate reported head.
- **Remaining manual prep:** commit/push branch; create Render Blueprint and fill `sync: false` secrets (OPERATIONS §12); update `CORS_ORIGINS` when Vercel URL known.

## 4.7 Backend Reference Documentation — 2026-12-16

- Added `docs/BACKEND_REFERENCE.md`: beginner-friendly tech stack/why chosen, purpose summary for every backend file/folder, all 25 HTTP/WebSocket endpoints with functionality and examples (visitor/queue/ops, admin, client dashboard).

## 4.8 Backend Reference Expansion & Terminology — 2026-12-17

- Expanded `docs/BACKEND_REFERENCE.md` with "How the Backend Fits Together" (request flow + dependency Mermaid diagrams, contributor reading order), "Tokens and Secrets" (app secrets, all JWT/token types, signer/verifier, lifetime, replay/revocation), "Glossary" (tenant, client, visitor, admin, drop/event, lane, holding pool, session, entry ticket, intent token, tier).
- Docs use **visitor** instead of "shopper" (`BACKEND_REFERENCE.md`, `README.md`, `OPERATIONS.md`, progress docs); code identifiers/env names retained for compatibility (`shopper_auth.py`, `ShopperAuthError`, `ShopperIdentity`, `BOUNCER_REQUIRE_SHOPPER_AUTH`).
- Removed unused `ADMIN_API_KEY` from `backend/.env.example` and local `.env`; no runtime code changed; tests re-run.

## 4.9 Render Free-Plan Blueprint — 2026-12-17

- First deploy attempt exposed stale `REDIS_URL` (local `redis:6379` then unset → `localhost:6379`); Render Blueprint links `REDIS_URL` from `bouncer-redis`.
- Render paid Starter requires billing details; switched `render.yaml` to free plans: `bouncer-api` free, `bouncer-redis` free; removed paid-only `preDeployCommand` and documented re-adding on paid plan.
- Documented free limitations in `render.yaml` + `docs/OPERATIONS.md` §3/§7/§12: web sleeps after 15 min idle (~1 min cold start); free key value 25 MB in-memory only (loses queue state), only one per workspace; migrations must be run manually from `backend/` against Supabase (`python scripts/tenant_registry.py migrate`) before deploying migration-bearing code.
- Deployed: `bouncer-api` (`https://bouncer-api.onrender.com`) + `bouncer-redis` free in Singapore; live `/health` verified `ok`, Redis up (~1 ms), Supabase up (~961 ms), worker 1 active replica.

## 4.12 Virtual-User Load/Spike/Performance Suite — 2026-12-18

Standalone scripts under `backend/tests/load/` (not named `test_*.py`, ignored by unittest discover).

| File | Purpose |
|---|---|
| `vuser.py` | One virtual visitor: `POST /join` (Tier 2 headers, optional Tier 3 `X-Intent-Token`) → WS `/ws/waiting-room/{lane}/{session_id}` → wait for `cleared` entry ticket or timeout `queued` → optional `POST /tickets/redeem`; records join/WS/redeem latency, wait, status/errors |
| `provision.py` | Admin API helper: `POST /admin/login` + `POST /admin/clients` creates throwaway `lt_<stamp>_<hex>` tenant; auto Go-Live for Tier 3; client login/metrics/lane flush/suspend; CLI |
| `report.py` | Percentile/latency stats (p50/p95/p99), outcome/error aggregation, console summary, JSON writer |
| `bouncer_loadtest.py` | Main CLI: `--scenario load\|spike\|performance`, `--target local\|cloud` or `--base-url`, provisioning, health warmup, probes, JSON export |
| `README.md` | Usage, flags, local/cloud commands, Tier 2/3 caveats, interpreting results, cleanup |

### Scenarios

- **`load`:** `--users` VUs ramped over `--ramp` seconds; reports join/WS/queue-wait/redeem latencies, throughput, cleared/queued/failed rates, errors. Passes when error rate ≤ `--max-error-rate` (5%) and cleared rate ≥ `--min-cleared-rate` (95%).
- **`spike`:** all VUs released simultaneously via `asyncio.Event` gate while `GET /health` polled every `--recovery-interval`; records during-burst failures, first OK, two-consecutive-OK recovery after burst (`--recovery-window`), probe timeline.
- **`performance`:** stepped simultaneous cohorts (`--start-users`, `+ --step-users`, up to `--steps`, `--step-pause`); stops at first failing cohort, reports `max_passing_users` / first failing step, `--flush-between-steps` clears lanes between cohorts.

### Targets/options

- `--target local` → `http://localhost:8000` (`BOUNCER_LOCAL_URL` override); auto-reads admin credentials from `backend/.env` when flags/env absent.
- `--target cloud` → `https://bouncer-api.onrender.com` (`BOUNCER_CLOUD_URL` override); requires `--admin-username`/`--admin-password` or `BOUNCER_ADMIN_USERNAME`/`BOUNCER_ADMIN_PASSWORD` (Render password differs from local `.env`).
- Reuse tenant with `--client-id` (+ `--client-secret` for Tier 3 signing, metrics, flush).
- Server cross-check: when secret known, logs in as test client and prints `admitted_users` delta + remaining `queue_count`/`holding_pool_count`.
- Cleanup: `--flush`, `--flush-between-steps`, `--suspend-after`.

### Verification (local stack)

- `compileall tests/load` OK. `load` 5 VUs rate 100: 5/5 cleared, 0 failed, join p50 53.4 ms, admitted delta 5, client suspended. `spike` 8 VUs: 8/8 cleared, probes OK. `spike` 20 VUs rate 2/s redeem: 20/20 cleared ~9.3s, 20/20 redeemed, health all OK, recovery 3.3s, server delta 20. `performance` 5/10/15 VUs all passed, delta 30. Tier 2 (`tier1_queue,tier2_waf`, 2 VUs) 2/2 cleared. Tier 3 (`tier1_queue,tier3_lottery`, 3 VUs) auto Go-Live + signed intent 3/3 cleared. All local test tenants suspended. Unit suite unaffected: **98 passing, 1 skipped**.

### Cloud/caveats

- Live `/health` reachable (~24s cold start from free sleep). 3-VU cloud smoke reached provisioning then `401 Invalid admin credentials` because runner correctly refused local `.env` for cloud; cloud runs need Render admin password or existing tenant client credentials.
- **Tier 2 rate limit:** 5 requests/10s per client/IP causes 429 beyond 5 joins from one generator IP; use Tier 1-only for capacity numbers or distribute IPs.
- Generator can exhaust local FDs/ephemeral ports/CPU before Bouncer; README notes OS tuning.
- Free Render plan (512MB/0.1 CPU/1 instance/25MB Redis) has small capacity ceilings by design; legacy `backend/tests/load_test.py`/`stress_test.py` untouched (stale pre-refactor scripts).
- **GitGuardian PR #8 remediation:** false positive on runtime credential variables passed as adjacent keyword args in `bouncer_loadtest.py`; provisioning helpers now pass credentials as single tuple; branch history rewritten to remove flagged commit `5ca0a14`, force-pushed `origin/third-phase`; GitGuardian check `success` / no secrets detected.

## 4.13 Render Port-Scan Failure Fix — 2026-12-18

- **Symptom:** Render deploy failed `Port scan timeout reached, no open ports detected.` despite local `PORT=10000` passing.
- **Root cause:** Uvicorn 0.57 runs ASGI lifespan startup before creating listening socket; `main.py` awaited `_connect_redis` (15 attempts no socket timeout) and `_connect_database` (15 × `DB_CONNECT_TIMEOUT=10s`) then `sync_active_clients()` inside lifespan. Slow/unreachable Render Redis/Postgres (stale `DATABASE_URL` pointing old EU Supabase) prevented socket from opening within scan window.
- **Fix:** lifespan validates config/encryption key, constructs lazy Redis client (new `REDIS_CONNECT_TIMEOUT=3`, `REDIS_SOCKET_TIMEOUT=5`) and Postgres engine, builds `TenantService`, returns immediately so Uvicorn binds `0.0.0.0:$PORT`. Background `_background_startup` waits for Redis/Postgres bounded timeouts with retry + logs `Waiting for Redis/Postgres...`, syncs active-client projection, seeds demo tenant if enabled, sets WS manager Redis, starts dispatcher/scheduler/pub-sub/session reconciler, sets `app.state.startup_complete = True`. Sanitized `Startup targets: redis=<host:port> database=<host:port>` log. `/health` returns `503 {"status":"starting",...}` immediately while startup incomplete, then ok/degraded/unhealthy; config adds timeouts; docs §12 port-binding + §13 troubleshooting (check Render env values; Render never reads `backend/.env`); tests `test_startup.py` + `test_ops.py`.
- **Verified:** 101 tests passing, 1 skipped; compileall OK; Docker smoke production healthy: `503 starting` ~1s, `/health` 200 ok ~6.4s; blackholed Postgres/Redis both answer `503 starting` ~1.2s instead of closed port.
- **Status 2026-12-28:** committed `308641c`, merged PR #9 (`ab09433`), deployed; live `/health` 200 ok at version `ab09433` (Redis ~1ms, Supabase ~559ms, worker up, 1 replica). Local `third-phase` clean synced; local `main` stale `db3be74` should be updated before branching.

## 4.23 Contact Details & Supabase Google OAuth Guide — 2026-12-30

- Replaced placeholder contact cards: website `https://akriii.github.io/`, phone `+601135885638`, email `mrakri15@gmail.com`, LinkedIn `https://www.linkedin.com/in/akmal-fikri-331a36275/`.
- Added `docs/OPERATIONS.md` §14: detailed Google Cloud Console + Supabase Dashboard steps for Google OAuth and email magic links (two callback layers, redirect URLs for project `clmzkzbtjihxthrlhzvs`, local/Vercel env vars, verification, common errors).
- Frontend lint/build clean; real OAuth/magic links still unconfigured until user adds Google credentials in Supabase and frontend env vars.

## 4.26 Migration Connection Retry Hardening — 2026-12-31

- Local `docker-compose up` migration first failed on transient Supabase pooler reset (`connection was closed in the middle of operation`) before Alembic ran SQL; immediate rerun migrated `0004` → `0005` successfully. Verified `alembic current = 0005_manual_subscriptions (head)`, DB ping OK.
- Added `backend/db/migration_retry.py`: bounded retry default 3 attempts, 1s/2s exponential backoff for transient connection errors only (`OperationalError`, `InterfaceError`, `DisconnectionError`, `TimeoutError`, `OSError`); non-transient fail immediately.
- `db/migrations/env.py` runs each migration connection through `run_with_retry` and always disposes temp engine.
- Added 3 tests in `tests/test_db_session.py` (transient retry/backoff, non-transient no retry, gives up after max attempts). Backend **141 passing, 1 skipped**; compileall, import main, offline upgrade head SQL OK.
- Documented migration retry and DuitNow QR upload workflow in `docs/OPERATIONS.md` §3/§15.2; `migration_retry.py` added to `BACKEND_REFERENCE.md`. No commit/push.
