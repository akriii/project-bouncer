# v1 Backend History (Condensed)

Covers original progress sections 4.1–4.4, 4.14 (backend contracts), 4.15, and 4.24. Detailed endpoints live in `docs/BACKEND_REFERENCE.md`.

## 4.1 Backend Hardening — 2026-12-10

Module-by-module audit fixes:

- **Tenant auth:** Tier 3 intent tokens verify with tenant's own `secret_key`, require matching `client_id` and single-use `jti`; global `INTENT_SECRET_KEY` is demo-only.
- **Secret isolation:** `POST /client/login` and entry-ticket signing never fall back to global `SECRET_KEY` for real tenants; demo `default_client` only.
- **Fast pass:** requires exact tenant match; token without `client_id` rejected.
- **Parsing/config:** unified `core/utils.parse_bool` (`"TRUE"`, `"1"`, booleans consistent; typos fail closed). `PUT /client/config` rejects invalid redirect URLs, non-positive `process_rate`, unparseable `start_time` with 422.
- **Demo gating:** `default_client` Tier 1 fallback and `test_user`/`pwd` login only when `BOUNCER_DEMO_MODE=true` (local true; `.env.example` false).
- **Startup safety:** refuse placeholder `SECRET_KEY`, `ADMIN_PASSWORD`, `INTENT_SECRET_KEY` outside demo mode.
- **Rate enforcement:** dispatcher actually enforces configured `process_rate` (previously read and ignored).
- **Shuffle:** Go-Live protected by Redis lock (scheduler/manual safe), uses `SystemRandom`, batches session/config reads, no longer touches legacy global `auth_queue`.
- **WAF:** rate-limit keys per client; missing `Sec-Fetch-Mode` rejected; `X-Real-IP` validated and trusted only from internal peers.
- **Login abuse:** admin/client login Redis brute-force limits.
- **WebSockets:** require existing session and matching lane.
- **Resilience:** Redis errors return clean 503; `GET /health`; pub/sub listener reconnects with backoff.
- New modules: `backend/core/utils.py`, `backend/core/client_config.py`, `backend/middleware/rate_limit.py`. **28 tests passing.**

## 4.2 Step 1.6 — Durable Client & Tier Registry — 2026-12-14

Postgres/Supabase became the source of truth for clients, tiers, signing secrets, drop config, audit history. Redis `config:{client_id}` is only a projection for hot `/join`.

- **Stack:** SQLAlchemy 2 async + asyncpg + Alembic. Secrets encrypted at rest with `BOUNCER_ENCRYPTION_KEY` (Fernet); rotation stores previous secret valid 24h for intent verification; dashboard login accepts only current secret; entry tickets always current secret. `GET /client/credentials` lets owner copy current secret.
- **DB/migration `0001_initial_tenant_registry`:** `clients`, `client_tiers`, `client_credentials`, `drops`, `audit_log`. `drop_id = client_id` for default drop (relaxed in 1.7); `start_time` stored `timestamptz` and re-serialized ISO-8601 into Redis. Demo mode seeds `default_client`.
- **Repositories/registry (`backend/repositories/`, `services/tenant_service.py`):** `PostgresTenantRepository`, `InMemoryTenantRepository` (tests), `RedisTenantRepository` (legacy/demo fallback when `DATABASE_URL` unset in demo; adapter for tests mocking Redis). Read-through cache 300s TTL, 30s negative cache `config:missing:{client_id}`, write-through rebuild after mutations.
- **Projections:** `registered_clients` maintained set of **active** clients, synced atomically at startup, every 60s by scheduler, and on create/suspend/activate; `/join` no longer writes it. `resolve_tiers`, `process_rate`, `pre_auth_window_hours`, `tenant_secret` keep signatures against projection.
- **Admin provisioning API:** `POST /admin/clients` (creates client + tiers + credentials + default drop, returns secret once), `GET /admin/clients/{id}`, `PATCH /admin/clients/{id}` (rename/suspend/activate), `PUT /admin/clients/{id}/tiers`, `POST /admin/clients/{id}/rotate-secret`, `GET /admin/clients/{id}/audit`. `GET /admin/clients` and `/admin/metrics` DB-backed + Redis live counters; metrics adds `suspended_clients`. `client_id` regex `^[A-Za-z0-9_-]{3,64}$`. Suspended clients rejected at `/client/login`, dashboard calls, `/login`, `/join`; worker/scheduler skip them.
- **Tooling:** `backend/scripts/tenant_registry.py` (`migrate`, `seed-from-redis`, `rebuild-cache`, `create-client`, `list`). Compose added Postgres/migrate service (later removed in 4.5).
- **Verified:** 43 unit tests passing (1 skipped); integration validated against `postgres:16-alpine`; `alembic upgrade head --sql` and online migrate OK; seed legacy Redis → FLUSHALL → rebuild-cache restores projection.
- **Ops notes:** outside demo mode startup requires `DATABASE_URL` and `BOUNCER_ENCRYPTION_KEY`; never run migrations in lifespan (3 replicas); existing Redis-only deployments must run `seed-from-redis` first. Redis-only demo works with warning but not durable.

## 4.3 Steps 1.7 + 1.8 — Event Namespacing, Scaling, Security — 2026-12-15

### New modules

- `core/redis_keys.py` — single place keys built; validates client/event segments.
- `core/events.py` — `resolve_event_id`/`event_ids_from_config`; intent `event_id` must belong to tenant.
- `core/drops.py` — `select_active_drop`, `event_ids_of`/`drop_id_for`.
- `core/jwt_keys.py` — HKDF-SHA256 per-tenant client keys, separate admin key, per-tenant fast-pass keys, `aud`/`iss`/`ver`.
- `services/admission.py` — atomic Lua sliding-window admission per `(client,event,lane)`; fractional rates, shared across replicas.
- `services/sessions.py` — heartbeat ZSET `active_sessions:{client}`, count/reconcile/background reconciler.
- `db/migrations/versions/0002_event_namespacing.py` — drops unique `(client_id,event_id)`, adds `event_id`, widens `drop_id`, adds `client_credentials.token_version`.

### Step 1.7 event collision safety

- Keys per `(client,event)`: queues `queue:{client}:{event}:{lane}`, `lottery_pool:{client}:{event}`, `event_active:{client}:{event}`, `go_live_lock:{client}:{event}`, metrics `metrics:{client}:{event}:*` (`rejected_bots` client-wide).
- `/join` writes one pool; removed cross-tenant global `lottery_pool:{event_id}`/`event_active:{event_id}` reads/writes. Foreign/unknown intent event returns 403.
- `event_active` has 24h TTL so finished drop cannot make next campaign skip lottery.
- One live event per client: second Go-Live returns `already_live`; lock per event.
- Routes scoped: `POST /client/go-live?event_id=`, `POST /admin/clients/{id}/go-live`, `POST /admin/clients/{id}/events/{event}/go-live`; legacy global Go-Live removed.
- Worker iterates `(client,event)` pairs; scheduler auto-starts client's active drop only. Config projection includes `event_id`, `event_ids`, `drop_id`, `token_version`. Removed legacy global `lpos` WS fallback.

### Step 1.8 scaling and isolation

- **Rate:** per-tick budget replaced by shared Redis sliding window; 20/sec means 20/sec across all replicas; sub-1/sec rates via 10s window; lanes share event budget.
- **Sessions:** `bouncer_active_sessions*` sets removed; `active_sessions:{client}` ZSET scored by heartbeat; WS pings every 25s; `connect`/`touch`/`disconnect` update scores; 30s reconciler expires crashed-replica sessions; dashboards use `ZCOUNT`.
- **JWT:** admin, client-dashboard, fast-pass tokens use different HKDF-derived keys/audiences. `require_client` checks token `ver` against `config.token_version`; `POST /admin/clients/{id}/revoke-sessions` bumps version. Raw global `SECRET_KEY` tokens rejected.
- **Proxy trust:** `TRUSTED_PROXY_CIDRS` (default loopback) replaces "any RFC1918 peer". `X-Forwarded-For` walked right-to-left to first untrusted hop; `X-Real-IP` supported same rule. Compose sets `172.16.0.0/12` for nginx.

### Verification and breaking notes

- **66 tests passing** (1 skipped), up from 43. New `tests/test_event_scoping.py` (key grammar/injection, active-drop ordering, foreign-event, cross-tenant same-label shuffle isolation, expiring live flag, one-live rule, event-scoped join) and `tests/test_scaling.py` (rate/window conversion, 3-replica shared budget, low-rate exactness, idle refill, ghost expiry, JWT cross-key separation, token-version revocation, proxy spoofing). `FakeRedis` gained sorted sets/minimal admission Lua.
- Flush Redis once after deploying 1.7, then `rebuild-cache` (old keys orphaned). All existing dashboard JWTs invalidated by 1.8; users login again. Tier 3 clients should include `event_id` (omitting = `default`). Frontend admin Go-Live panel sends `client_id` (+ optional `event_id`).

## 4.4 Steps 1.9 + 1.10 — Production Infrastructure, Observability, Real Visitor Auth — 2026-12-15

### New modules

- `core/logging_config.py` — JSON log object per line in staging/production, request-id injection, text locally.
- `core/observability.py` — request-id contextvar, in-process Prometheus counters (HTTP rate/latency, ticket issued/redeemed/rejected), path normalization, `render_prometheus()`.
- `middleware/observability.py` — pure-ASGI `RequestContextMiddleware`: preserves/validates inbound `X-Request-ID`, echoes it, records metrics/access log.
- `services/heartbeat.py` — dispatcher liveness ZSET `ops:worker_heartbeat` (`beat`/`live_replicas`/`prune`).
- `routers/ops.py` — `GET /health`, `GET /metrics`, `POST /tickets/redeem`.
- `core/supabase_auth.py` — verify Supabase access token via JWKS (asymmetric) or legacy HS256 with audience/issuer/expiry enforcement.
- `db/migrations/versions/0003_registry_rls_lockdown.py` — RLS zero policies + revoke `anon`/`authenticated` grants on five registry tables.

### Step 1.9 infra/observability

- **Env split:** `docker-compose.yml` production-shaped, no hardcoded `DATABASE_URL`; `docker-compose.override.yml` adds disposable local services, ports, `--reload`, 1 replica. `render.yaml` web + private Redis, `preDeployCommand: python scripts/tenant_registry.py migrate`, health `/health`.
- **Pooling:** `db/session.py` detects transaction pooler (`:6543`, `pgbouncer=true`, `pool_mode=transaction`) → `NullPool` + `statement_cache_size=0`. Session mode env-tunable `DB_POOL_SIZE`/`DB_MAX_OVERFLOW`/`DB_POOL_TIMEOUT`/`DB_POOL_RECYCLE`; `DB_FORCE_NULL_POOL` override; budget `replicas × (pool + overflow)`.
- **Schema lockdown:** migration `0003` enables RLS no policies, revokes `anon`/`authenticated`; app runs as owner, so unaffected (`FORCE RLS` off).
- **Secret custody/data:** runbook for `BOUNCER_ENCRYPTION_KEY` (offline backup, fingerprint in audit, re-encryption), rotation impact, seed-from-redis → rebuild-cache → scratch flush proof, Supabase backups/PITR, audit retention SQL.
- **Redis:** base compose `requirepass`, AOF everysec, `noeviction`, named volume, not published; Render Redis private; TLS/ACL guidance.
- **Image:** no `--reload`, unprivileged `bouncer` user, `HEALTHCHECK` `/health`, `--no-access-log`; nginx forwards `X-Forwarded-For`/`X-Forwarded-Proto`/`X-Request-ID`.
- **Health/metrics:** `/health` `{status, version, checks:{redis,database,worker}}`; Redis/Postgres down → 503, missing dispatcher → degraded. `/metrics` Prometheus protected by `METRICS_TOKEN` when set.
- **Single-use tickets:** entry tickets now include `jti` (+ `user_id`/`event_id` when known); `POST /tickets/redeem` verifies tenant signature and marks nonce with NX, replay returns 409 across replicas. Legacy tickets without `jti` use `session_id` as nonce.

### Step 1.10 real visitor auth

- `POST /login` accepts `Authorization: Bearer <supabase access token>` (body `{"client_id":...}` optional). Verifies via JWKS when `SUPABASE_URL`/`SUPABASE_JWKS_URL` set (preferred) or `SUPABASE_JWT_SECRET` (legacy HS256), enforcing `aud=authenticated`, `iss`, expiry.
- Fast-pass JWT remains tenant-bound and embeds Supabase `sub` + optional email. `DEV_USERS` (`test_user`/`pwd`) demo-only; missing Supabase config returns clean 503 (startup fails if `BOUNCER_REQUIRE_SHOPPER_AUTH=true`). Visitor login rate-limited per source IP.
- `user_id` flows from intent token/fast pass → session hash → entry ticket; no visitor PII in Postgres. Identity rows stay in Supabase `auth` schema.

### Verification and breaking notes

- **95 tests passing** (1 skipped), up from 66. New `test_ops.py`, `test_supabase_auth.py`, `test_db_session.py`; `FakeRedis` gained `ping()`.
- Apply migration `0003` with deploy. `/health` response shape changed; update monitoring. Outside demo `/login` requires Supabase token. Redeem tickets via `/tickets/redeem` to enforce replay defense. Base compose no longer publishes Redis and requires `REDIS_PASSWORD`; production uses `render.yaml`. Set `METRICS_TOKEN` before public `/metrics`. `BOUNCER_ENV=production` defaults JSON logs and refuses placeholder secrets.

## 4.14 v1 Integration Contracts — 2026-12-28

- **`allowed_origins` (`core/origins.py`, schemas, tenant_service, queue):** canonicalized (lowercase, trailing slash removed, default `:80`/`:443` stripped, deduped); paths/queries/fragments/credentials/wildcards/invalid ports rejected 422 with suggested origin; `/join` compares exact canonical origins (removed old target-host/`"*"` acceptance).
- **Tier 3 lane transition (`services/shuffle.py`, connection_manager, waiting_room):** shuffled sessions update session `lane=auth_queue` in same pipeline (previously stayed `holding_pool`, breaking WS reconnect validation); `event_live` includes `lane:"auth_queue"` only when queued; direct-release keeps socket and gets ticket; `disconnect(session_id, websocket=...)` ignores close events from replaced socket; WS cleanup passes socket identity.
- **Option A pre-auth assertions (`core/pre_auth.py`, shopper_auth):** `POST /login` accepts HS256 assertion signed with tenant `secret_key` (+ 24h rotation grace) enforcing `type=pre_auth_assertion`, `aud=bouncer:pre-auth`, `client_id`, `sub`, expiry; body `client_id` optional if token names it. Supabase verification optional/backward-compatible; startup no longer requires Supabase config for `BOUNCER_REQUIRE_SHOPPER_AUTH` (env retained).
- **Waiting room (`frontend/src/WaitingRoom.jsx`):** accepts `pre_auth_assertion`/`pre_auth_token`/legacy `token`/`intent_token`/`event_id`/`client_id`/`return_to`; strips token params via `history.replaceState`; exchanges assertion at `/login` from waiting-room origin; joins with Bearer + `X-Intent-Token`; handles Tier 3 lane transition reconnect and stale socket/timers; shows actual API error.
- **Dashboards/SDKs:** inline validation for redirect URL/origins/start time; signed handoff URL template with `pre_auth_assertion`/`intent_token`; SDKs `sdk/python`, `sdk/node` (zero dependencies), `sdk/browser` (`startWaitingRoom`, `buildWaitingRoomUrl`, `exchangePreAuthAssertion`); `sdk/README.md`.
- **Docs/tests:** updated `BACKEND_REFERENCE.md`, `OPERATIONS.md` §10, `README.md`, `render.yaml`; added `tests/test_handoff_and_pre_auth.py`; SDK tests Python 9/9, Node 6/6, browser 3/3; backend 113 passing, 1 skipped; frontend lint/build clean.
- **Ops notes:** existing tenants with path in `allowed_origins` get 400 until edited to origin only; local Docker frontend bakes source (rebuild container); others noted in current-focus.

## 4.15 Lock Down `public.alembic_version` RLS — 2026-12-30

- Supabase Advisor flagged public `alembic_version` without RLS. Added `db/migrations/versions/0004_lock_down_alembic_version.py` (revises `0003`): enables RLS zero policies, revokes all privileges from `anon`/`authenticated` where roles exist, table comment; downgrade disables RLS without restoring grants.
- Applied to Supabase; verified `relrowsecurity=true`, `relforcerowsecurity=false`, no `SELECT` for `anon`/`authenticated`; backend still 113 passing, 1 skipped; offline `upgrade head --sql` includes `0004`.

## 4.24 Pre-Step 5 Reliability/Security Fixes #1–#4 — 2026-12-31

Finding #5 (stronger bot protection) remained deferred; now handled by active [`tier2-hardening-plan.md`](./tier2-hardening-plan.md).

- **#1 Session TTL + fail-closed metadata:** shared `SESSION_TTL_SECONDS = 3600`, `refresh_session()`; `ConnectionManager.connect()`/`touch()` refresh ZSET score and session hash TTL; WS client messages call `touch()` so chatty client cannot outlive session; `publish_entry_ticket()` raises `SessionNotFoundError` if session missing/no `client_id` (no `default_client` fallback); WS rejects sessions missing `client_id`; `connect()` has no default tenant; `touch()`/`disconnect()` skip missing tenant; shuffle skips/removes expired/mismatched pool members instead of resurrecting.
- **#2 `_drain_lane` batch loss:** worker ticket-delivery failures (`TicketSigningError`/unexpected) requeue failed session **and all remaining undelivered sessions** in original order at head of lane, release sliding-window slots via new `admission.release_admitted()` (`ZREM`), still report delivered progress; expired/missing sessions raise `SessionNotFoundError`, are skipped without blocking batch, slots released.
- **#3 Go-Live vs `/join` race and resume:** new `services/holding_pool.py` atomic Lua `JOIN_HOLDING_LUA` (checks `event_active`, adds to lottery pool, writes full session hash with tenant/event/lane, sets TTL) used by `/join`; shuffle sets `event_active` **before** reading/draining pool, drains batches of 500 with pipeline (`RPUSH` + `HSET lane=auth_queue` + `EXPIRE` + `SREM`), publishes `event_live` (with lane when queued) only after queueing; Go-Live retry/resume if already live but pool non-empty, returns `already_live` only when empty; direct-release failures stay in pool for retry, expired skipped/removed; `FakeRedis.eval` supports holding-pool Lua.
- **#4 Intent expiry/replay:** `/join` requires `exp` on Tier 3 `pre_cart_intent` (`options={"require":["exp"]}`), rejects expired/invalid exp, rejects remaining lifetime > 900s; `intent_jti` nonce TTL derived from remaining lifetime (ceil, cap 900s, min 1s) instead of fixed hour; Python/Node SDKs reject `ttl_seconds > 900` and export `INTENT_MAX_TTL_SECONDS=900`; docs updated.
- **Verification:** new `tests/test_reliability_fixes.py` (16 tests) covering TTL refresh, missing-session/ticket fail-closed, WS missing-tenant rejection, worker requeue/skip/release, atomic join, post-live join rejection, stale shuffle skip, already-live no duplicate, manual resume, direct-release retry, intent expiry bounds/jti TTL/replay; fixtures updated with `exp`; backend **129 passing, 1 skipped**; SDKs Python 10/10, Node 7/7, browser 3/3.
