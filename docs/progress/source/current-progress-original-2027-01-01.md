# Current Progress

Make sure that every current execution and plan is always recorded here no matter whether its new, initial or updated. This file is the single source of truth for Project Bouncer and the order of work. Bouncer is a multi-tenant B2B SaaS platform ("Waiting Room as a Service") that sits in front of client websites during high-demand traffic spikes, protecting checkouts from crashing and neutralizing scalper bots.

---

## 1. Role Boundaries: Admin vs. Client

To keep clear architectural boundaries, user management belongs entirely to the client, while client management belongs to the admin.

### A. The Client (Store Owner / E-commerce Merchant)
* **Who they are:** The business running a drop (e.g. Nike, Ticketmaster, concert promoter).
* **What they own:** Their visitors, their drop configuration, and their traffic.
* **Client Dashboard (`/dashboard`) responsibilities:**
  - **Drop Configuration:** Sets target `redirect_url` (where cleared visitors return to checkout), `allowed_origins`, `start_time`, `auto_start` toggle (automated at start time vs manual Go Live), and `process_rate` (clearance speed in users/sec).
  - **Drop Controls:** 
    - **Go Live:** Manually trigger the Grand Shuffle and open the drop whenever ready.
    - **Emergency Flush:** Flush **only their own** queue (`queue:{client_id}:*`) if they need to reset their drop. A client can never flush another client's users.
  - **Live Metrics:** Real-time metrics for their drop:
    - Visitors in Holding Pool (`lottery_pool:{client_id}`).
    - Visitors waiting in line (`queue:{client_id}:auth_queue` / `fast_lane`).
    - Blocked Bots & Scalpers rejected by Tier 2 WAF (`metrics:{client_id}:rejected_bots`).
    - Total Admitted Users redirected to checkout (`metrics:{client_id}:admitted_users`).
  - **API Keys & Integration:** View public `client_id`, private `secret_key`, and copy-paste SDK snippets.

### B. The Admin (Bouncer Platform Operator)
* **Who they are:** The internal operator of the Bouncer infrastructure.
* **What they own:** Platform health, subscribed client accounts, and tenant oversight.
* **Admin Dashboard (`/admin`) responsibilities:**
  - **Client Overview:** Total number of subscribed clients.
  - **Tier Distribution:** Breakdown showing how many clients are using Tier 1, Tier 2, Tier 3, etc.
  - **Subscribed Clients Table:** Lists all registered clients, their tier mix, their website/redirect URL, drop status (`Idle`, `Scheduled`, or `Live`), and active visitors on their site.
  - **What Admin does NOT do:**
    - Admin **does not flush queues** (queue flushes belong exclusively to the client for their own site).
    - Admin **does not monitor raw visitor queues** (global `auth_queue` and `fast_lane` are removed; all queues are partitioned per client).

---

## 2. The Tier Architecture (Core Engines & Future Expansions)

Tiers are independent, modular add-on capabilities, not a rigid ladder. A client can purchase any non-empty combination (e.g. Tier 2 only, Tier 1 + 3, or all tiers).

### Existing Core Tiers

* **Tier 1: High-Concurrency Core (The Digital Dam)**
  - FIFO waiting room with real-time WebSocket position decrementing.
  - Workers release visitors at a metered `process_rate` to protect the store's database from overload.
  - Fast-pass queue for visitors who pre-authenticated up to 48 hours prior.
  - Issues HMAC-SHA256 signed entry tickets back to checkout.
* **Tier 2: Anti-Bot WAF (The Shield)**
  - Headless scraper signature blocking (`python-requests`, `curl`, `puppeteer`, etc.).
  - Real browser context enforcement (`sec-fetch-mode`).
  - Sliding-window IP rate limiting.
  - Tracks rejected bot count (`metrics:{client_id}:rejected_bots`).
  - If bought without Tier 1: cleans traffic and issues immediate tickets without a waiting line.
* **Tier 3: Intent & Lottery (The Scalper Killer)**
  - Cryptographic Pre-Cart Intent JWT with single-use nonce (`jti`) replay defense.
  - Pre-drop unordered holding pool (`lottery_pool:{client_id}`) neutralizing time-based bot camping.
  - The Grand Shuffle: at Go-Live, scrambles holding pool users before queue entry or release.

### New Tier Concepts (Solving Real-World Web & Application Crashes)

* **Tier 4: Proof-of-Human Behavioral Engine (AI Bot Buster)**
  - *Problem:* Advanced bots use stealth headless browsers (e.g. undetected-chromedriver) to forge browser headers and pass basic WAFs.
  - *Solution:* In-browser zero-knowledge Proof-of-Work (PoW) computational challenge or behavioral entropy check (mouse velocity, touch/gyro kinematics, canvas fingerprinting) required before a queue position or entry ticket is issued.
* **Tier 5: Dynamic Dam (Auto-Sensing Flow Control)**
  - *Problem:* Setting a static `process_rate` (e.g. 50/sec) can still crash a client site if payment providers (Stripe/PayPal) or database queries suddenly slow down.
  - *Solution:* Bouncer periodically pings client backend health/latency (`/health` or checkout response time). If client server latency exceeds 800ms, Bouncer automatically downshifts clearance rate (e.g. from 50/sec to 10/sec) until the site recovers, preventing 502/504 Bad Gateway crashes.
* **Tier 6: Geofencing & Datacenter ASN Blocking**
  - *Problem:* Scalpers run automated scripts on cheap cloud instances (AWS, GCP, DigitalOcean, Hetzner, OVH) and from foreign countries.
  - *Solution:* Autonomous IP intelligence that blocks requests originating from cloud hosting ASNs while permitting only residential ISP connections, plus country/state geofencing for regional ticket events.

---

## 3. How Clients Connect Their Website to Bouncer

```mermaid
flowchart TD
    subgraph ClientStore ["Client Store (e.g. sneakers.com)"]
        CheckoutReq["Visitor requests /checkout"]
        HasTicket{"Has bouncer_ticket?"}
        VerifyTicket["Verify JWT with secret_key"]
        ApproveOrder["✅ Process Order & Payment"]
        RedirectBouncer["Redirect to Bouncer with client_id"]
        
        CheckoutReq --> HasTicket
        HasTicket -- "No" --> RedirectBouncer
        HasTicket -- "Yes" --> VerifyTicket
        VerifyTicket -- "Valid" --> ApproveOrder
        VerifyTicket -- "Invalid" --> RedirectBouncer
    end

    subgraph BouncerEdge ["Bouncer Multi-Tenant Core"]
        Join["POST /join (client_id)"]
        Tiers["Evaluate config:{client_id}"]
        PoolOrQueue["Holding Pool or FIFO Queue"]
        TicketGen["Generate Entry Ticket"]

        RedirectBouncer --> Join --> Tiers --> PoolOrQueue --> TicketGen
    end

    TicketGen -->|"Redirect back: ${redirect_url}?bouncer_ticket=..."| VerifyTicket
```

1. **Client Configuration:**
   Client stores their `CLIENT_ID` and private `SHARED_SECRET` on their backend.
2. **Visitor Redirection:**
   When traffic exceeds safe threshold or drop starts, client redirects visitors to:
   `https://bouncer.app/?client_id=org_123`
   Bouncer uses the client's configured `redirect_url` stored in `config:{client_id}`.
3. **Queue / Lottery Clearance:**
   Bouncer manages the spike in memory. When a visitor is cleared, Bouncer redirects them to:
   `${redirect_url}?bouncer_ticket=${signed_jwt}`
4. **Authenticity Check:**
   Client backend verifies the ticket using their private `SHARED_SECRET` via HMAC-SHA256. If valid, order proceeds.

---

## 4. Current Progress Matched to Code

- **Done:**
  - FIFO lanes, WebSocket connection manager, ticket signing, workers, Tier 2 WAF, Tier 3 Pre-Cart Intent and Grand Shuffle.
  - React waiting room and initial operator page.
  - Independent tier resolution (`core/tiers.py` and `resolve_tiers`).
  - **[Step 1 Complete] Multi-Tenant Queue Isolation & Client API:**
    - Queues partitioned per-client: `queue:{client_id}:auth_queue` and `queue:{client_id}:fast_lane`.
    - Holding pools partitioned per-client: `lottery_pool:{client_id}` and `event_active:{client_id}`.
    - Client API in `backend/routers/client.py`:
      - `POST /client/login`: scoped JWT for store owners.
      - `GET /client/config` & `PUT /client/config`: drop configuration (redirect URL, start time, auto start, process rate).
      - `POST /client/go-live`: manual Grand Shuffle trigger.
      - `POST /client/flush/{lane}`: emergency flush strictly scoped to own queue.
      - `GET /client/metrics`: real-time drop metrics (holding pool, queue, rejected bots, admitted users).
    - Admin router refactored (`backend/routers/admin.py`):
      - Removed queue flush from operator.
      - `GET /admin/metrics`: returns total clients, tier breakdown, active live drops, active sessions.
      - `GET /admin/clients`: returns registered client list, tier mix, redirect URL, and drop status.
    - Background auto-start scheduler in `backend/services/scheduler.py` checking scheduled drops every second.
    - Multi-tenant queue dispatcher in `backend/services/worker.py`.
    - **Tier 1 Pre-Auth Lifecycle & Window Bounds (1-120 Hours):**
      - Merchants configure drop `start_time` and `pre_auth_window_hours` (1 to 120 hrs, max 5 days).
      - `POST /login` accepts `client_id`, strictly rejects authentication attempts before window opens with 400.
      - `fast_pass` tokens are cryptographically bound to `client_id`, preventing Store A tokens from granting fast-pass on Store B.
      - Lifecycle stages dynamically computed: `Idle`, `Scheduled (Pre-Auth Closed)`, `Pre-Auth Open`, `Ready (Pending Go-Live)`, and `Live`.
    - **Backend Structure Reorganization (Completed):**
      - Extracted Redis hash decoding to `backend/core/redis_utils.py`.
      - Centralized all Pydantic request schemas into `backend/core/schemas.py`.
      - Split `routers/auth.py` into focused modules: `backend/routers/shopper_auth.py` (`POST /login`), `backend/routers/queue.py` (`POST /join`), and moved `POST /admin/login` into `backend/routers/admin.py`.
      - Extracted `ConnectionManager` from `routers/waiting_room.py` into `backend/services/connection_manager.py`.
      - Removed dead legacy `process_queue()` from `backend/services/worker.py`.
      - Migrated `backend/testing/` to `backend/tests/` with shared `conftest.py` and 7 domain test files (`test_auth.py`, `test_queue.py`, `test_admin.py`, `test_client.py`, `test_security.py`, `test_tiers.py`, `test_scheduler.py`) — all 18 tests passing.

---

## 4.1 Backend Hardening — Completed in This Conversation (2026-12-10)

A module-by-module audit was performed across every backend router, service, middleware, core module, startup path, Redis key contract, and infra assumption. Its findings and status are consolidated here so this file remains the single source of truth.

### Fixed in this conversation

| Area | What was fixed |
|------|----------------|
| Tenant auth | Tier 3 intent tokens now verify with the tenant's own `secret_key`, require a matching `client_id`, and require a single-use `jti`. The global `INTENT_SECRET_KEY` is demo-only. |
| Secret isolation | `POST /client/login` and entry-ticket signing no longer fall back to the global `SECRET_KEY` for real tenants. Global fallbacks apply only to demo `default_client`. |
| Fast pass | A fast-pass JWT now requires an exact tenant match; a token with no `client_id` is rejected. |
| Tier parsing | All tier/config booleans use one `core/utils.parse_bool` contract. `"TRUE"`, `"1"`, and real booleans now behave consistently; typos fail closed. |
| Demo gating | `default_client` Tier 1 fallback and the `test_user`/`pwd` dev login are enabled only when `BOUNCER_DEMO_MODE=true` (local `.env` sets true; `.env.example` documents false). |
| Startup safety | The backend refuses placeholder `SECRET_KEY`, `ADMIN_PASSWORD`, or `INTENT_SECRET_KEY` outside demo mode. |
| Config writes | `PUT /client/config` rejects invalid redirect URLs, non-positive `process_rate`, and unparseable `start_time` with 422. Safe parsers prevent malformed config from causing 500s. |
| Rate enforcement | The dispatcher now actually enforces the configured `process_rate`; it previously read it and ignored it. |
| Shuffle | Go-Live is protected by a Redis lock (scheduler/manual race safe), uses `SystemRandom`, performs batched session/config reads, and no longer writes/drains the legacy global `auth_queue`. |
| WAF | Rate-limit keys are scoped per client; missing `Sec-Fetch-Mode` is rejected; `X-Real-IP` is validated and only trusted from internal peers. |
| Login abuse | Admin and client login endpoints have Redis-backed brute-force limits. |
| WebSockets | Socket connections require an existing session and a lane that matches the stored session lane. |
| Resilience | Redis errors return a clean 503; added `GET /health`; the pub/sub listener reconnects with backoff instead of dying silently. |

**New modules:** `backend/core/utils.py`, `backend/core/client_config.py`, `backend/middleware/rate_limit.py`.

**Verification:** 28 backend tests passing (up from 18), `python -m compileall -q .` OK, `python -c "import main"` OK.

### Breaking integration note
Real Tier 3 clients must sign intent tokens with their own `secret_key`, not the global `INTENT_SECRET_KEY`. Entry tickets now include `iss`/`iat` and are refused for tenants without a configured secret.

### Deliberately deferred (see ordered backend track below)
Per-event key namespacing, platform-wide rate meter, Redis/infra hardening, session reconciliation, per-tenant client JWT signing, explicit trusted-proxy CIDRs, real visitor auth, and observability.

---

## 4.2 Step 1.6 — Durable Client & Tier Registry (Completed 2026-12-14)

Postgres/Supabase is now the source of truth for clients, tiers, signing secrets, drop configuration and audit history. Redis `config:{client_id}` is only a projection consumed by the hot `/join` path.

**Agreed decisions implemented:** SQLAlchemy 2 async + asyncpg + Alembic; Fernet-encrypted secrets with a 24-hour rotation grace window; a `drops` table (`drop_id = client_id` for the default drop, relaxed in Step 1.7); an in-memory repository for DB-free unit tests plus opt-in Postgres integration tests; `default_client` seeded into the DB in demo mode.

**Database (`backend/db/`):**
- Models/migrations for `clients`, `client_tiers`, `client_credentials`, `drops`, `audit_log` (`0001_initial_tenant_registry`).
- `db/session.py` owns the async engine/sessionmaker; Supabase transaction-pooler URLs disable asyncpg statement caching.
- `start_time` is stored as `timestamptz` and re-serialized to ISO-8601 in the Redis projection.

**Registry (`backend/services/tenant_service.py`, `backend/repositories/`):**
- `PostgresTenantRepository` (durable), `InMemoryTenantRepository` (tests), `RedisTenantRepository` (legacy/demo fallback when `DATABASE_URL` is unset in demo mode, and the implicit adapter for tests that only mock Redis).
- Read-through cache with 300s TTL, 30s negative cache (`config:missing:{client_id}`), and write-through rebuild after every mutation.
- `registered_clients` is now a maintained projection of **active** clients, synced atomically from the source of truth at startup, every 60s by the scheduler, and on create/suspend/activate. `/join` no longer writes to it.
- `resolve_tiers`, `process_rate`, `pre_auth_window_hours`, `tenant_secret`, etc. keep their signatures against the projection.

**Secrets:** secrets are encrypted at rest with `BOUNCER_ENCRYPTION_KEY`; rotation stores the previous secret and keeps it valid for 24 hours for intent-token verification. Dashboard login accepts only the current secret. Entry tickets are always signed with the current secret. `GET /client/credentials` lets the store owner copy the current secret for SDK snippets.

**Admin provisioning API (`backend/routers/admin.py`):**
- `POST /admin/clients` (creates client + tiers + credentials + default drop, returns the secret once), `GET /admin/clients/{id}`, `PATCH /admin/clients/{id}` (rename/suspend/activate), `PUT /admin/clients/{id}/tiers`, `POST /admin/clients/{id}/rotate-secret`, `GET /admin/clients/{id}/audit`.
- `GET /admin/clients` and `GET /admin/metrics` are DB-backed and merge Redis live counters; metrics adds `suspended_clients`.
- `client_id` must match `^[A-Za-z0-9_-]{3,64}$` to prevent Redis key collisions.
- Suspended clients are rejected at `/client/login`, every dashboard call, `/login` and `/join`; the worker and scheduler skip them.

**Tooling (`backend/scripts/tenant_registry.py`):** `migrate`, `seed-from-redis`, `rebuild-cache`, `create-client`, `list`. `docker-compose.yml` adds Postgres, a `migrate` one-shot service (runs before the backend), and `DATABASE_URL` for all backend replicas.

**Verification:**
- 43 unit tests passing (1 Postgres integration test skipped without `DATABASE_URL_TEST`).
- Integration suite validated against a real `postgres:16-alpine`: migration, create/get/update/tier-replace/rotate/suspend/audit.
- `alembic upgrade head --sql` and online `scripts/tenant_registry.py migrate` OK.
- End-to-end validated: seed a legacy Redis tenant into Postgres, `FLUSHALL`, then `rebuild-cache` restores the full `config:*` projection and `registered_clients`.
- `python -m compileall -q .` OK, `python -c "import main"` OK, `docker compose config -q` OK.

**Operational notes:**
- Outside `BOUNCER_DEMO_MODE=true`, startup now requires `DATABASE_URL` and `BOUNCER_ENCRYPTION_KEY`, and refuses placeholder secrets.
- Apply migrations with `python scripts/tenant_registry.py migrate` or the compose `migrate` service; never from `lifespan` (3 replicas).
- Existing Redis-only deployments must run `seed-from-redis` before switching.
- Local demo without `DATABASE_URL` still works via the Redis-only adapter (with a warning), but tenants are not durable.

---

## 4.3 Steps 1.7 + 1.8 — Event namespacing, replica-safe rate, sessions, JWT, proxies (Completed 2026-12-15)

Both steps were implemented as one coordinated key-contract change, because they rewrite the same Redis grammar and the same two background loops.

### New modules

| Module | Responsibility |
|--------|----------------|
| `core/redis_keys.py` | The only place Redis keys are built. Validates `client_id`/`event_id` segments (`^[A-Za-z0-9_-]{1,64}$`) so colon/wildcard injection is impossible. |
| `core/events.py` | `resolve_event_id` / `event_ids_from_config`: an `event_id` must be one of the tenant's own drops. Legacy projections without an event registry still accept the requested label. |
| `core/drops.py` | `select_active_drop` (running within 24h → nearest upcoming → newest) and `event_ids_of` / `drop_id_for`. |
| `core/jwt_keys.py` | HKDF-SHA256 per-tenant client keys, a separate admin key, and per-tenant fast-pass keys. Adds `aud`/`iss` and a `ver` claim. |
| `services/admission.py` | Atomic Lua sliding-window admission per `(client, event, lane)`; honours fractional rates and coordinates all replicas. |
| `services/sessions.py` | Heartbeat ZSET (`active_sessions:{client}`), `count_active`, `reconcile_client`, and the background reconciler. |
| `db/migrations/versions/0002_event_namespacing.py` | Drops `UNIQUE(drops.client_id)`, adds `drops.event_id`, `UNIQUE(client_id, event_id)`, widens `drop_id`, adds `client_credentials.token_version`. |

### Step 1.7 — event ID collision safety

- Queues, pools, live flags, locks and metrics are now `queue:{client}:{event}:{lane}`, `lottery_pool:{client}:{event}`, `event_active:{client}:{event}`, `go_live_lock:{client}:{event}`, `metrics:{client}:{event}:*` (`rejected_bots` stays client-wide).
- `/join` writes exactly one pool; the old cross-tenant `lottery_pool:{event_id}` / `event_active:{event_id}` reads/writes are gone. An intent token's `event_id` is validated against the requesting client (foreign/unknown → 403).
- `event_active` now has a 24h TTL, so a finished drop cannot make the next campaign skip the lottery.
- One live event per client: a second Go-Live returns `already_live`; the lock is per event.
- Go-Live routes are tenant + event scoped: `POST /client/go-live?event_id=`, `POST /admin/clients/{id}/go-live`, `POST /admin/clients/{id}/events/{event}/go-live`. The legacy `POST /admin/events/{event_id}/go-live` was removed.
- Worker iterates `(client, event)` pairs; scheduler auto-starts the client's active drop only.
- Config projection gained `event_id`, `event_ids`, `drop_id`, `token_version`. `_config_from_client` no longer uses `drops[0]`.
- Legacy global `lpos(lane, session_id)` fallback removed from the WebSocket position lookup.

### Step 1.8 — scaling & isolation

1. **Rate:** the per-tick `budget = max(1, int(process_rate * TICK))` was replaced by a shared Redis sliding window. 20/sec now means 20/sec across all replicas (was 3×), sub-1/sec rates are expressible (10s window), and the two lanes share one event budget instead of each getting the full rate.
2. **Sessions:** `bouncer_active_sessions*` sets replaced by `active_sessions:{client}` ZSETs scored by heartbeat. WS loops ping every 25s, `connect`/`touch`/`disconnect` update scores, and a 30s reconciler expires sessions from crashed replicas. Dashboards read `ZCOUNT`, not `SCARD`.
3. **JWT:** admin, client-dashboard and fast-pass tokens are signed with different HKDF-derived keys and audiences. `require_client` checks the token's `ver` against `config.token_version`; `POST /admin/clients/{id}/revoke-sessions` bumps it to force-log-out one tenant. A token signed with the raw global `SECRET_KEY` no longer verifies.
4. **Proxy trust:** `TRUSTED_PROXY_CIDRS` (default loopback only) replaces "any RFC1918 peer". `X-Forwarded-For` is walked right-to-left to the first untrusted hop; `X-Real-IP` remains supported under the same rule. Compose sets `172.16.0.0/12` for nginx.

### Tests

- 66 tests passing (1 Postgres integration test skipped without `DATABASE_URL_TEST`), up from 43.
- New `tests/test_event_scoping.py`: key grammar + injection rejection, active-drop ordering, foreign-event rejection, cross-tenant same-label shuffle isolation, expiring live flag, one-live-event rule, event-scoped join.
- New `tests/test_scaling.py`: rate/window conversion, 3-replica shared budget, low-rate exactness, idle refill, session ghost expiry, cross-key JWT rejection, admin/client token separation, token-version revocation, proxy spoofing.
- `FakeRedis` gained sorted sets and a minimal admission Lua stand-in.
- Verification: `python -m compileall -q .` OK, `python -c "import main"` OK, `alembic upgrade head --sql` and `downgrade 0002:0001 --sql` OK, `docker compose config -q` OK.

### Breaking / operational notes

- **Flush Redis once after deploying 1.7**, then `rebuild-cache`: legacy `lottery_pool:{client}`, `queue:{client}:{lane}` and `event_active:{client}` keys are orphaned.
- **Every existing dashboard JWT is invalidated** by 1.8c (different signing keys); users must log in again.
- Real Tier 3 clients should include `event_id` in `pre_cart_intent`; omitting it means `default`.
- Frontend admin Go-Live panel now sends `client_id` (+ optional `event_id`). The frontend tier/UI refactor remains Step 2.

---

## 4.4 Steps 1.9 + 1.10 — Production infrastructure, observability, real visitor auth (Completed 2026-12-15)

The backend track is now complete. Step 1.9 turns the Supabase-ready code into a deployable production system; Step 1.10 replaces the demo visitor login with Supabase-verified identity. The full runbook lives in `docs/OPERATIONS.md`.

### New modules

| Module | Responsibility |
|--------|----------------|
| `core/logging_config.py` | One JSON log object per line in staging/production; request-id injection; text output locally. |
| `core/observability.py` | Request-id contextvar, in-process Prometheus counters (HTTP rate/latency, ticket issued/redeemed/rejected), path normalisation, `render_prometheus()`. |
| `middleware/observability.py` | Pure-ASGI `RequestContextMiddleware`: preserves/validates inbound `X-Request-ID`, echoes it, records metrics and an access log line. |
| `services/heartbeat.py` | Dispatcher liveness ZSET (`ops:worker_heartbeat`) with `beat` / `live_replicas` / `prune`. |
| `routers/ops.py` | `GET /health`, `GET /metrics`, `POST /tickets/redeem`. |
| `core/supabase_auth.py` | Supabase access-token verification via JWKS (asymmetric) or legacy HS256, with audience/issuer/expiry enforcement. |
| `db/migrations/versions/0003_registry_rls_lockdown.py` | RLS with zero policies + `anon`/`authenticated` grant revocation on all five registry tables. |

### Step 1.9 — infrastructure, Supabase production DB, observability

- **Environment split.** `docker-compose.yml` is production-shaped and no longer hardcodes `DATABASE_URL`. `docker-compose.override.yml` (auto-loaded locally) adds the disposable Postgres, published ports, `--reload` and 1 replica. `render.yaml` defines the Render web service + private Redis, with `preDeployCommand: python scripts/tenant_registry.py migrate` and `healthCheckPath: /health`.
- **Pooling.** `db/session.py` detects a transaction pooler (`:6543`, `pgbouncer=true`, `pool_mode=transaction`) and switches to `NullPool` + `statement_cache_size=0`. Session mode uses env-tunable `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_POOL_TIMEOUT` / `DB_POOL_RECYCLE`; `DB_FORCE_NULL_POOL` overrides. Budget documented as `replicas × (pool + overflow)`.
- **Schema exposure lockdown.** Migration `0003` enables RLS with no policies and revokes `anon`/`authenticated` table privileges where those roles exist. The app connects as owner, so queries are unaffected; `FORCE ROW LEVEL SECURITY` is deliberately off.
- **Secret custody.** Written runbook for `BOUNCER_ENCRYPTION_KEY` (offline backup, fingerprint in audit, re-encryption procedure), plus rotation impact for every other secret.
- **Data migration / backups / retention.** `seed-from-redis` → `rebuild-cache` → scratch-Redis `FLUSHALL` proof, Supabase backups/PITR, `audit_log` retention SQL.
- **Redis hardening.** Base compose enables `requirepass`, AOF (`everysec`), `noeviction`, a named volume, and does not publish Redis. Render Redis is private-only. TLS/ACL guidance in the runbook.
- **Production image.** `--reload` removed, unprivileged `bouncer` user, `HEALTHCHECK` against `/health`, `--no-access-log` (structured middleware logs replace it). nginx now forwards `X-Forwarded-For`/`X-Forwarded-Proto`/`X-Request-ID`.
- **Health & metrics.** `GET /health` returns `{status, version, checks:{redis, database, worker}}` with latencies; Redis/Postgres down ⇒ 503, dispatcher missing ⇒ `degraded`. `GET /metrics` exposes Prometheus text and is protected by `METRICS_TOKEN` when set. Alert thresholds documented.
- **Single-use tickets.** Entry tickets now include `jti` (and `user_id`/`event_id` when known). `POST /tickets/redeem` verifies the tenant signature and marks the nonce with an NX write, so a replay returns 409 on every replica. Legacy tickets without `jti` use `session_id` as the nonce.
- **Database exceptions** unchanged: clean 503; health includes DB latency so a pooler hiccup pages before timeouts.

### Step 1.10 — real visitor auth (Supabase Auth)

- `POST /login` now accepts `Authorization: Bearer <supabase access token>` (body `{"client_id": ...}` optional). It verifies via JWKS when `SUPABASE_URL`/`SUPABASE_JWKS_URL` is set (preferred, asymmetric keys) or via `SUPABASE_JWT_SECRET` (legacy HS256), enforcing `aud` (`authenticated`), `iss` and expiry.
- The returned fast-pass JWT is still tenant-bound (HKDF-derived per-tenant key) and now embeds the Supabase `sub` and optional email.
- `DEV_USERS` (`test_user` / `pwd`) remains demo-only and is refused outside `BOUNCER_DEMO_MODE=true`. Missing Supabase config returns a clean 503 at `/login` (and fails startup when `BOUNCER_REQUIRE_SHOPPER_AUTH=true`).
- Visitor login is rate-limited per source IP (`login_rate` keys, shared across replicas).
- `user_id` flows from the intent token or fast pass into the session hash, then into the entry ticket, without persisting visitor PII in Postgres.
- Identity rows stay in Supabase's `auth` schema (already RLS-protected); Bouncer's own tables are covered by `0003`. This is documented rather than adding a PII table.

### Tests

- **95 tests passing** (1 Postgres integration test skipped without `DATABASE_URL_TEST`), up from 66.
- New `tests/test_ops.py`: health latency/worker/degraded/503, Prometheus output, metrics token, request-id preservation/replacement/generation, single-use redemption, legacy-ticket nonce, forged ticket rejection, 409 on replay, Bearer redemption.
- New `tests/test_supabase_auth.py`: valid/expired/wrong-audience/wrong-signature/missing-subject verification, Bearer login issues a tenant-bound fast pass, demo body path, non-demo refusal, missing-provider 503, suspended tenant.
- New `tests/test_db_session.py`: pooler detection, NullPool + statement-cache disabling, session-pool sizing, forced NullPool, engine pool class.
- `FakeRedis` gained `ping()`.
- Verification: `python -m compileall -q .` OK, `python -c "import main"` OK, `alembic upgrade head --sql` includes `0003`, `docker compose config -q` OK, `render.yaml` reviewed.

### Breaking / operational notes

- **Apply migration `0003`** with the deploy (`preDeployCommand`/compose `migrate`). It only enables RLS and revokes public grants; it does not touch row data.
- **`/health` response shape changed** from `{"status","redis","database"}` to `{"status","version","checks":{...}}`. Update uptime monitors and any external probes.
- **`POST /login` requires a Supabase token outside demo mode.** Clients must call Supabase Auth first; `test_user`/`pwd` no longer works in production.
- **Entry tickets should be redeemed** via `POST /tickets/redeem` (or a local equivalent) before order creation; otherwise replay defence is not enforced.
- **Base compose no longer publishes Redis** and requires `REDIS_PASSWORD` (default dev value documented). Production uses `render.yaml`.
- `METRICS_TOKEN` should be set before exposing `/metrics` publicly.
- `BOUNCER_ENV=production` defaults logs to JSON and still refuses placeholder secrets.

---

## 4.5 Supabase connection wiring (Completed 2026-12-16)

The live Supabase project is connected and verified. The database location is now defined in exactly one place: `DATABASE_URL` in `backend/.env`.

- **Compose single-source-of-truth (Option B):** removed hard-coded `DATABASE_URL` from `docker-compose.override.yml` and the empty `${DATABASE_URL:-}` interpolation from `docker-compose.yml` (the interpolated empty value was overriding `env_file`). Removed the unused local `postgres` service and `bouncer_pgdata` volume; the backend and one-shot `migrate` service now both read Supabase via `env_file: ./backend/.env`.
- **Migration pooler safety:** `db/migrations/env.py` now reuses `pool_config(database_url)` so asyncpg's statement cache is disabled when migrating through a transaction pooler (`:6543`); migrations always use `NullPool`.
- **Local `.env`:** connected to Supabase Session pooler (`aws-0-eu-west-1.pooler.supabase.com:5432?ssl=require`), `BOUNCER_DEMO_MODE=false`, non-default `SECRET_KEY`/`INTENT_SECRET_KEY`/`ADMIN_PASSWORD`, `BOUNCER_ENCRYPTION_KEY` set (typo fixed), `SUPABASE_URL` set.
- **Supabase state:** migrations at head `0003_registry_rls_lockdown`; RLS enabled on all 5 registry tables; zero clients (the diagnostic demo seed was removed).
- **Tests:** `tests/test_auth.py` now patches `shopper_auth.demo_mode_enabled` because the pre-auth window test uses the demo `test_user`/`pwd` path and local `.env` now has demo mode off. 95 tests pass (1 skipped).
- **Verified:** `docker compose config -q` OK; `docker compose up -d --build` healthy; `/health` reports `checks.database.status = up` against Supabase (~1.5 s query latency from this network to `eu-west-1`); `tenant_registry.py list` returns empty.
- **Docs:** `README.md` and `docs/OPERATIONS.md` updated to state that `backend/.env` is the only database source and no local Postgres container exists.

### Notes
- Demo mode is off, so `default_client` is not auto-seeded and `POST /login` requires a Supabase Bearer token. The waiting-room `/join` flow still works for real provisioned clients.
- The Supabase project was recreated in `ap-southeast-2` (Sydney) for lower latency from the user's location; `backend/.env` points at the new session pooler, migrations are at head `0003`, RLS is enabled on all 5 tables, and `clients` is empty.
- **Deploy-prep doc touch-ups:** `frontend/.env.example` now documents the Vercel `VITE_API_URL` override, `README.md` notes the Vercel/Render URL + `CORS_ORIGINS` step and that Postgres is Supabase via `backend/.env` (no `localhost:5432` container), and `render.yaml` already targets `singapore`.

---

## 4.6 Render backend readiness audit (Completed 2026-12-16)

Audited the backend against Render's deployment contract before the first backend-only deploy. Verdict: **ready after the fixes below**. Frontend deployment is intentionally deferred until the user tests the backend and completes Step 2.

### Blockers / risks fixed

- **Docker port binding:** `backend/Dockerfile` now starts Uvicorn on `0.0.0.0:$PORT` (fallback `8000` for local Docker) and the `HEALTHCHECK` reads the same `PORT`. Render injects `PORT=10000`; the old hardcoded `8000` relied on Render's port autodetection.
- **Secrets in local Docker images:** added `backend/.dockerignore` excluding `.env`, `.env.*` (except `.env.example`), caches, virtualenvs, tests and git metadata. Verified `docker build` leaves `/app/.env` out of the image.
- **Render/Cloudflare client IP:** `PLATFORM_CLIENT_IP_HEADER` (default empty; set to `CF-Connecting-IP` in `render.yaml`) is honoured only from peers in `TRUSTED_PROXY_CIDRS`. On Render, `X-Forwarded-For` ends with Cloudflare's edge IP; right-to-left parsing previously returned that shared edge IP, so Tier 2 per-IP rate limits and login limits would bucket all visitors together. Invalid edge values fall back to the existing proxy chain; untrusted peers cannot spoof the header.
- **DATABASE_URL normalization:** `normalize_database_url()` converts Supabase's plain `postgresql://` (and legacy `postgres://`) URLs to `postgresql+asyncpg://` in config, app engine creation, and Alembic `env.py`. Docker/platform env injection now accepts the raw Supabase "Connect" string.
- **Render blueprint modernized:** `render.yaml` uses current `type: keyvalue` (and `fromService.type: keyvalue`) instead of deprecated `redis`; removed the unused `SUPABASE_JWT_SECRET` sync prompt (new Supabase project verified to expose one ES256 key via JWKS; legacy projects can add the secret manually). Added `PLATFORM_CLIENT_IP_HEADER=CF-Connecting-IP`.

### Verification

- **Tests:** 98 passing, 1 skipped (up from 95): added `normalize_database_url` tests and Render Cloudflare IP-header tests (header wins over spoofed XFF, untrusted peers ignored, invalid value fallback).
- `python -m compileall -q .`, `python -c "import main"`, `python -m alembic upgrade head --sql`, `docker compose config -q` all OK.
- `docker build ./backend` OK; image `/app` contains no `.env`.
- Render-like image smoke test (`PORT=10000`, production env, `TRUSTED_PROXY_CIDRS=10.0.0.0/8`, `PLATFORM_CLIENT_IP_HEADER=CF-Connecting-IP`, `BOUNCER_REQUIRE_SHOPPER_AUTH=true`): Uvicorn bound `0.0.0.0:10000`, `/health` 200 with Supabase + Redis up, `/admin/login` 200 and `/admin/metrics` 200, `/join` unknown client 404, and `scripts/tenant_registry.py migrate` reported `Database migrated to head.`
- Supabase new region verified: project `ap-southeast-2` (Sydney), schema at `0003_registry_rls_lockdown`, RLS on all 5 registry tables, zero clients, JWKS endpoint returns an ES256 key.

### Remaining pre-deploy actions (manual)

- Commit and push the branch; Render deploys from Git.
- Create Render Blueprint from `render.yaml` and fill `sync: false` secrets (see `docs/OPERATIONS.md` §12).
- Update `CORS_ORIGINS` in Render when the Vercel frontend URL is known.

---

## 4.7 Backend reference documentation (Completed 2026-12-16)

- Added `docs/BACKEND_REFERENCE.md`: beginner-friendly overview of the backend tech stack and why each tool was chosen, a purpose summary for every backend file/folder, and all 25 HTTP/WebSocket endpoints with functionality and usage examples (visitor/queue/ops, admin, client dashboard).
- No runtime code changed in this step.

---

## 4.8 Backend reference expansion & terminology cleanup (Completed 2026-12-17)

- Expanded `docs/BACKEND_REFERENCE.md` with:
  - "How the Backend Fits Together" (request flow and file dependency Mermaid diagrams, plus contributor reading order).
  - "Tokens and Secrets" (application secrets, all JWT/token types, signer/verifier, lifetime, and replay/revocation rules).
  - "Glossary" (tenant, client, visitor, admin, drop/event, lane, holding pool, session, entry ticket, intent token, tier).
- Docs now use **visitor** instead of "shopper" (`BACKEND_REFERENCE.md`, `README.md`, `OPERATIONS.md`, `current-progress.md`). Code identifiers and env var names were deliberately left unchanged: `backend/routers/shopper_auth.py`, `ShopperAuthError`, `ShopperIdentity`, and `BOUNCER_REQUIRE_SHOPPER_AUTH` still exist for compatibility.
- Removed the unused `ADMIN_API_KEY` entry from `backend/.env.example` and local `backend/.env`.
- No runtime code changed; backend tests re-run after doc/config-template edits.

---

## 4.9 Render free-plan blueprint (Completed 2026-12-17)

- First Render deploy attempt exposed two wiring issues: the service had a stale `REDIS_URL` (local `redis:6379` first, then unset → `localhost:6379`). Render Blueprint links `REDIS_URL` from `bouncer-redis`, so the Blueprint flow avoids this.
- Render's paid Starter plans require billing details, which blocked the Blueprint. Updated `render.yaml` to free plans:
  - `bouncer-api` → `plan: free`
  - `bouncer-redis` → `plan: free`
  - Removed paid-only `preDeployCommand` from the blueprint and documented how to add it back on a paid plan.
- Documented free-plan limitations in `render.yaml` and `docs/OPERATIONS.md` §3, §7 and §12:
  - Web service sleeps after 15 minutes idle (~1 minute cold start).
  - Free Key Value has 25 MB, is in-memory only (loses queue state on restart), and allows only one per workspace.
  - Migrations must be run manually from `backend/` against Supabase (`python scripts/tenant_registry.py migrate`) before deploying migration-bearing code; the schema is already at `0003`.
- No application code changed; tests and YAML validation re-run.
- **Deployed:** Render Blueprint created `bouncer-api` (`https://bouncer-api.onrender.com`) and `bouncer-redis` on free plans in Singapore. Verified live `GET /health`: `status=ok`, Redis up (~1 ms), Supabase up (~961 ms), worker up (1 active replica).

---

## 4.10 Step 2 — Client & Admin dashboards, warm mid-tone theme (Completed 2026-12-18)

### Backend addition: client display name

- `build_config_projection` (`backend/core/tenant_projection.py`) now accepts/stores `name`, populated by the Postgres, in-memory, and legacy Redis repositories.
- `GET /client/config` returns `name` so the client dashboard can show the store owner's display name.
- Added assertions in `tests/test_admin_provisioning.py` and `tests/test_client.py`.

### Frontend

- **Pitch-black theme** in `frontend/src/index.css` (Tailwind v4 `@theme` tokens), matching the Waiting Room: black canvas and near-black sidebar/cards (`#000`, `#05070a`, `#0b0e12`), white/cool-grey text, the same soft blue `accent` (`#9dc3e6`), sage `live` (`#a2d4b3`), teal `info` (`#a5d2d8`), and muted red `danger` (`#efa79f`). Theme applied to the dashboards.
- **Waiting Room (`frontend/src/WaitingRoom.jsx`)** has its own distinct pitch-black design: Bouncer brand mark/wordmark in the header, pill label, giant hairline-framed position counter, lane/ETA strip, minimal footer, and custom slate/sage status accents. Logic unchanged.
- **Sidebar dashboard shell** (`frontend/src/components/layout.jsx`): `SidebarLayout` with brand/workspace card, grouped sidebar navigation, mobile slide-over with overlay/Escape close, sticky topbar (page title, description, status, Refresh), and Sign out. Section state is synced to the URL hash via `frontend/src/utils/useHashSection.js` so refreshes and links stay on the selected page.
- **Shared helpers** under `frontend/src/utils/` (moved out of `src/lib/` because root `.gitignore` ignores every `lib/` directory):
  - `api.js` — `API_BASE` from `VITE_API_URL` (default `http://localhost:8000`), fetch wrapper with `ApiError` and FastAPI detail extraction.
  - `format.js` — number/date formatters, datetime-local conversions, drop-stage tone, tier metadata.
  - `styles.js` — shared input/select/textarea classes.
  - `usePolling.js` — visibility-aware polling hook.
  - `useHashSection.js` — hash-backed sidebar section state.
- **Shared components** in `frontend/src/components/ui.jsx`: Card, SectionHeader, Badge, Button, Field, Spinner, StatCard, BigStat, Notice, EmptyState, Modal, ConfirmDialog, Toast, CopyButton.
- **`frontend/src/ClientDashboard.jsx`** (routes `/dashboard` and `/client`), divided into sidebar pages:
  - **Overview** — view-only large `BigStat` metric tiles (waiting in line, holding pool, admitted visitors, blocked bots, active sessions) plus a read-only event snapshot.
  - **Drop setup** — config form (`PUT /client/config`): redirect URL, allowed origins, start time, auto-start, process rate, pre-auth window (1–120).
  - **Drop controls** — Go-Live (Grand Shuffle) and emergency lane flush scoped to own tenant/lane, in separate cards behind confirmation dialogs.
  - **API & integration** — client ID, reveal/copy secret from `/client/credentials`, API base, waiting-room link.
  - Login uses `client_id` + `secret_key`; JWT kept in `sessionStorage` only; metrics polled every 3s.
- **`frontend/src/AdminDashboard.jsx`** refactored for platform operations only, divided into sidebar pages:
  - **Overview** — view-only large metrics (total clients, active live drops, active sessions, suspended clients) and tier distribution bars.
  - **Clients** — searchable/filterable registry table (responsive mobile cards); detail modal shows drop/account info, audit log, and management actions: edit display name, edit tiers, Go Live, suspend/activate, rotate secret (one-time reveal), revoke client dashboard sessions.
  - **Provision client** — full-page create form for `client_id`, name, tiers, drop config; returns the one-time secret in a modal.
  - No queue flush and no raw/global queue monitoring; queue flushes belong to clients.
- **`frontend/src/App.jsx`** routes `/admin`, `/dashboard`, `/client`, and defaults to the Waiting Room.
- Docker note: the `bouncer-frontend` container bakes the source at build time (no bind mount), so frontend changes require `docker compose build frontend && docker compose up -d --no-deps --force-recreate frontend` (or run Vite on the host for hot reload).

### Verification

- Backend: 98 tests passing, 1 Postgres integration test skipped; `python -m compileall -q .` and `python -c "import main"` OK.
- Frontend: `npm run lint` clean (oxlint), `npm run build` succeeds (Vite production build).
- Docs: `docs/BACKEND_REFERENCE.md` `/client/config` row mentions `name`.
- No new dependencies; branches remain uncommitted on `third-phase` (do not commit/push unless asked).

### Notes / follow-ups

- Live Render backend at `https://bouncer-api.onrender.com` does not yet include the `name` addition until the branch is deployed.
- Next: Step 3 marketing landing page then Step 5 payment/billing integration.

---

## 4.11 Production scale & capacity plan (Drafted 2026-12-18, not started)

**Status:** planning only — no code or plan changes made yet. Bouncer currently runs on Render's **free** plan as a demo: `bouncer-api` (512 MB RAM, 0.1 CPU, 1 instance, sleeps after 15 min idle) and `bouncer-redis` (25 MB, in-memory only, no AOF, `noeviction`). The free tier can demo the flow with dozens to a few hundred simulated visitors, but it **cannot host a 100k–500k visitor drop**. This section records the scale problems that will surface as usage grows and the planned fixes, so the production track is scoped before we advertise real drop capacity.

### Capacity reference (order-of-magnitude estimates from the current key contract)

| Concurrent waiting visitors | Redis state (≈0.5–1 KB/visitor) | Render backend impact |
|---|---|---|
| 100–300 | < 1 MB | Fine on free tier (demo) |
| 10k | ~5–10 MB | ~10k live WebSockets → exceeds free 512 MB RAM / 0.1 CPU |
| 30k–40k | ~15–30 MB | Hits the free Redis 25 MB cap (`noeviction` → write errors → 503s) |
| 100k | ~50–100 MB | Needs paid Redis + multi-replica compute |
| 500k | ~250–500 MB | Needs sized Redis + autoscaled replicas + fan-out rework |

Per-visitor Redis cost: `session:{uuid}` hash (~250–350 B) + `active_sessions:{client}` ZSET entry (~100 B) + lane queue/pool entry (~70 B). Admission-window keys are short-lived and small. Numbers should be verified with a load test and `INFO MEMORY` (see below).

### Problems that will happen, and how to tackle them

#### P1. Free compute/RAM limits — a subscription/cost problem
- **Why it breaks:** free web is 512 MB / 0.1 vCPU / 1 instance; baseline Python+FastAPI RSS is ~120–180 MB, and each open WebSocket costs ~20–40 KB, capping concurrent connections at low thousands. One 0.1-CPU event loop handles only low hundreds of `/join` req/s (each does ~5–8 Redis round trips, plus JWT verify/sign). Free Redis caps at 25 MB.
- **Tackle:** move to paid Render plans before any real traffic: always-on web instance(s) with adequate RAM/CPU and horizontal replicas/autoscaling (the backend is already replica-safe: shared Lua sliding-window admission, heartbeat sessions, Redis pub/sub), a paid Redis sized to expected peak concurrent waiting visitors (~100–200 MB for 100k, ~0.5 GB for 500k) with AOF persistence. Add `preDeployCommand` migrations back on the paid plan (see §4.9 / §4.6). Tie capacity tiers and cost to the Step 5 billing/subscription model.

#### P2. WebSocket broadcast fan-out is O(connections) per drain tick (architectural)
- **Why it breaks:** `services/connection_manager.py::_dispatch` iterates **every** active connection on each `queue_progress` / `event_live` message, and the worker admits on a 50 ms tick — up to ~20 broadcasts/sec while a queue is busy (more with multiple lanes/tenants). At 5k waiting users that's ~100k `send_json` calls/sec on one event loop; CPU saturates and sockets stall. Every replica also receives every tenant's messages on the single global `bouncer_channel` and filters locally.
- **Tackle (pick after benchmarking):**
  1. **Coalesce updates** — flush position deltas to sockets on a fixed cadence (e.g. every 1–2 s) instead of per drain tick, so message rate is bounded independent of admission rate.
  2. **Scope pub/sub** — subscribe per `(client, event, lane)` channel (or per tenant) so replicas ignore unrelated traffic and fan-out is limited to sockets that care.
  3. **Shard sockets across replicas** — route WebSocket connections for a tenant/event/lane to a subset of replicas (sticky or consistent hash) so each replica holds and fans out to only its slice.
  4. **Polling alternative for huge queues** — replace broadcast with lightweight periodic position polling (every 2–3 s) from each waiting client; predictable O(1) Redis ops per user per interval and no server push fan-out.
  - Also consider fewer worker ticks / per-event timers so idle lanes don't run Lua every 50 ms.

#### P3. No edge protection — bot floods and DDoS hit the Python origin first
- **Why it breaks:** Tier 2 WAF runs inside `/join`, so a blocked bot has already consumed a request slot and CPU; Tier 2 protects `/join`, not the client's storefront, and offers no volumetric/HTTP-flood protection. A 100k-bot flood will saturate the free instance's CPU before Tier 2 can help real visitors.
- **Tackle:** put **Cloudflare** in front of the API (and keep the Render origin hidden / allow-listed to Cloudflare): CDN/TLS, WAF rules, Layer-7 rate limiting and bot management, plus Turnstile challenges at the edge for suspicious traffic. Existing `CF-Connecting-IP` handling (`PLATFORM_CLIENT_IP_HEADER`, `TRUSTED_PROXY_CIDRS`) already supports Cloudflare as the trusted proxy. Static frontend already goes to Vercel's CDN; protect the `bouncer-api` domain and WebSocket endpoints the same way.

#### P4. Free-plan sleep + cold start and no Redis persistence
- **Why it breaks:** after 15 min idle the web service sleeps; the first visitors (~1 min cold start) time out or see a stuck waiting room. Free Redis has no AOF, so a Redis restart during a drop wipes every queue, holding pool, and session.
- **Tackle:** always-on paid web instance and AOF-backed paid Redis before any real drop. Stopgap for demos: scheduled uptime ping / pre-warm before a known drop time. Document that a Redis restart mid-drop means visitors must rejoin.

#### P5. Single-process background loops at many tenants
- **Why it breaks:** the dispatcher loops every active client × event × lane every 50 ms (2 Lua evals per lane), and the scheduler loops every client every second. Fine for a handful of tenants; at 100+ clients that is thousands of Redis evals/sec on one event loop.
- **Tackle:** shard tenants across replicas (each replica owns a subset) or use per-tenant timers/leases; keep bounding via `MAX_EVENTS_PER_CLIENT`; revisit once tenant count grows.

#### P6. Supabase pool sizing as replicas grow
- **Why it breaks:** not the first bottleneck (Postgres is only hit on config-cache misses and admin/dashboard actions), but connection budget is `replicas × (DB_POOL_SIZE + DB_MAX_OVERFLOW)`; scaling replicas without revisiting this can exhaust the Supabase transaction pooler.
- **Tackle:** recompute the pool budget from the §4.4 pooling guidance before horizontal scaling; keep the transaction pooler (`:6543`) + `NullPool` path.

### Recommended production sequence (future track)

1. **Phase A — Paid pilot readiness:** paid always-on web plan + paid Redis sized to expected peak with AOF; migrations via paid `preDeployCommand`; Cloudflare in front of `bouncer-api`; add a load-test harness (k6 or Locust: `/join` + WebSocket + metrics) and measure real per-session Redis memory (`INFO MEMORY`) and breaking points.
2. **Phase B — Fan-out rework:** implement coalesced updates + scoped channels (and/or sharding or polling), re-run load tests at 1k / 10k / 50k simulated waiting users; verify event-loop lag, WS error rates, Redis memory.
3. **Phase C — Multi-tenant scale & operations:** tenant-sharded dispatchers, multi-replica/autoscaling, alerting on Redis memory %, event-loop lag, WS error rate, admission lag; finalize capacity/pricing tiers alongside billing (Step 5).
4. **Until then:** keep the free tier as a demo/pilot only (small concurrency), do not claim 100k drop capacity in marketing until Phase A+B are verified.

---

## 4.12 Virtual-user test suite: load, spike & performance (Completed 2026-12-18)

Added standalone virtual-user scripts under `backend/tests/load/` to measure Bouncer against both the local stack and the cloud deployment. They are intentionally **not** unit tests (files are not named `test_*.py`), so `python -m unittest discover -s tests -t .` ignores them.

### Files

| File | Purpose |
|------|---------|
| `backend/tests/load/vuser.py` | One virtual visitor: `POST /join` (Tier 2 browser headers, optional Tier 3 `X-Intent-Token`) -> WebSocket `/ws/waiting-room/{lane}/{session_id}` -> wait for `cleared` entry ticket (or timeout -> `queued`) -> optional `POST /tickets/redeem`. Captures join/WS/redeem latency, wait time, status and errors. |
| `backend/tests/load/provision.py` | Admin-API helper: `POST /admin/login` + `POST /admin/clients` creates a throwaway `lt_<stamp>_<hex>` tenant with a known secret; auto triggers Go-Live for Tier 3; client login/metrics, lane flush, suspend. Also a standalone CLI (`python tests/load/provision.py ...`). |
| `backend/tests/load/report.py` | Percentile/latency stats (p50/p95/p99), outcome/error aggregation, console summary and JSON report writer. |
| `backend/tests/load/bouncer_loadtest.py` | Main CLI with `--scenario load \| spike \| performance`, `--target local \| cloud` or `--base-url`, provisioning, health warmup, health probing and JSON export. |
| `backend/tests/load/README.md` | Usage, flags, local/cloud commands, Tier 2/3 caveats, interpreting results, cleanup. |

### Scenarios

- **`load`** — `--users` VUs ramped over `--ramp` seconds; reports join/WebSocket/queue-wait/redeem latencies, throughput, cleared/queued/failed rates and error breakdown. Passes when `error_rate <= --max-error-rate` (default 5%) and `cleared_rate >= --min-cleared-rate` (default 95%).
- **`spike`** — all VUs released simultaneously through an `asyncio.Event` gate while `GET /health` is polled every `--recovery-interval` seconds; records during-burst health failures, first OK and two-consecutive-OK recovery time after the burst (window `--recovery-window`), plus a probe timeline.
- **`performance`** — stepped simultaneous cohorts (`--start-users`, `+ --step-users`, up to `--steps`, `--step-pause` between steps); stops at the first cohort failing thresholds and reports `max_passing_users` / first failing step in JSON, giving an observed capacity ceiling. `--flush-between-steps` clears the test tenant's lanes between cohorts.

### Targets and provisioning

- `--target local` -> `http://localhost:8000` (`BOUNCER_LOCAL_URL` override); admin credentials are auto-read from `backend/.env` when flags/env vars are absent.
- `--target cloud` -> `https://bouncer-api.onrender.com` (`BOUNCER_CLOUD_URL` override); requires `--admin-username`/`--admin-password` or `BOUNCER_ADMIN_USERNAME`/`BOUNCER_ADMIN_PASSWORD` because the Render deployment's admin password differs from local `.env`.
- Existing tenants can be reused with `--client-id` (and `--client-secret` for Tier 3 intent signing, metrics and flushes).
- Server-side cross-check: when the secret is known, the runner logs in as the test client and prints the `admitted_users` delta plus remaining `queue_count` / `holding_pool_count`.
- Cleanup flags: `--flush`, `--flush-between-steps`, `--suspend-after` (suspend auto-provisioned test tenant after run).

### Verification (local stack)

- `python -m compileall -q tests/load` OK.
- `load` 5 VUs, `process_rate=100`: 5/5 cleared, 0 failed; join p50 53.4 ms; admitted_users delta 5; test client suspended.
- `spike` 8 VUs: 8/8 cleared; recovery probes OK.
- `spike` 20 VUs, `process_rate=2/s`, `--redeem`: 20/20 cleared in ~9.3s, 20/20 tickets redeemed; during-burst health probes all OK, recovery 3.3 s; server delta 20.
- `performance` cohorts 5/10/15 VUs: all passed (100% cleared, 0 failed); server admitted_users delta 30 after three cohorts.
- Tier 2 (`tier1_queue,tier2_waf`, 2 VUs): 2/2 cleared.
- Tier 3 (`tier1_queue,tier3_lottery`, 3 VUs): auto Go-Live + signed intent tokens; 3/3 cleared.
- All local test tenants were suspended after their runs. Backend unit suite unaffected: **98 tests passing, 1 skipped**.

### Cloud status and caveats

- `GET https://bouncer-api.onrender.com/health` verified reachable (`status=ok`, ~24 s cold start from free-tier sleep; Redis/worker up, Supabase up).
- A 3-VU cloud smoke attempt reached provisioning and received `401 Invalid admin credentials` because the runner correctly refused to reuse local `backend/.env` for the cloud target; **no Render admin password is available locally**. Cloud runs are ready once `--admin-password` (or `BOUNCER_ADMIN_PASSWORD`) is supplied, or after provisioning a tenant on Render and passing `--client-id`/`--client-secret`.
- **Tier 2 rate limit:** 5 requests / 10 s per client/IP causes `429` beyond 5 joins from one generator IP; use Tier 1 for capacity numbers or distribute generator IPs for Tier 2 testing.
- **Generator bottleneck:** high VU counts can exhaust local file descriptors/ephemeral ports or CPU before Bouncer does; README notes Windows/Linux tuning.
- **Render free plan** (512 MB / 0.1 CPU / 1 instance, 25 MB in-memory Redis) will produce small capacity ceilings by design — see §4.11.
- Legacy `backend/tests/load_test.py` and `backend/tests/stress_test.py` remain untouched (stale pre-refactor scripts).

### Verification summary

- New test suite compile/import smoke: OK; local runs listed above: all PASS.
- No backend runtime code changed in this step.
- **GitGuardian PR #8 remediation (2026-12-18):** its `Username Password` finding on `backend/tests/load/bouncer_loadtest.py` was a false positive (runtime credential variables passed as adjacent `admin_username=`/`admin_password=` keyword args, not literals). Provisioning helpers now pass credentials as a single `credentials` tuple; branch history was rewritten to remove the flagged commit (`5ca0a14`), force-pushed to `origin/third-phase`, and the GitGuardian check now reports `success` / `No secrets detected`.

---

## 4.13 Render port-scan failure — bind first, connect dependencies in background (2026-12-18)

**Symptom:** Render deploy of `bouncer-api` failed with `Port scan timeout reached, no open ports detected.` even though the same Docker image passes locally on `PORT=10000`.

**Root cause:** Uvicorn 0.57 runs the ASGI lifespan startup **before** creating the listening socket. `backend/main.py` awaited `_connect_redis` (15 attempts with no Redis socket timeout) and `_connect_database` (15 attempts × `DB_CONNECT_TIMEOUT=10s`) inside lifespan, then ran `sync_active_clients()`. If Render's Redis/Postgres is slow or unreachable (e.g. `sync: false` dashboard `DATABASE_URL` still pointing at the old EU Supabase project after the Sydney recreation), the port never opens within Render's scan window. A config error exits, but a hung dependency leaves no listener at all.

**Fix:**
- `backend/main.py`: lifespan now only validates config/encryption key, constructs the lazy Redis client (with new `REDIS_CONNECT_TIMEOUT=3`, `REDIS_SOCKET_TIMEOUT=5` defaults) and Postgres engine, builds `TenantService`, and returns immediately so Uvicorn binds `0.0.0.0:$PORT`. A background task `_background_startup` waits for Redis/Postgres (bounded timeouts, retry + clear log lines `Waiting for Redis/Postgres...`), syncs the active-client projection, seeds the demo tenant when enabled, sets the WebSocket manager Redis, starts dispatcher/scheduler/pub-sub listener/session reconciler, then sets `app.state.startup_complete = True`.
- Logs sanitized startup targets (`Startup targets: redis=<host:port> database=<host:port>`, credentials stripped) for Render diagnosis.
- `backend/routers/ops.py`: `/health` returns `503 {"status":"starting", ...}` immediately while `startup_complete` is false (never blocks on a down dependency), then reports `ok`/`degraded`/`unhealthy` as before.
- `backend/core/config.py` + `backend/.env.example`: `REDIS_CONNECT_TIMEOUT` and `REDIS_SOCKET_TIMEOUT`.
- `docs/OPERATIONS.md`: §12 port-binding notes and new §13 Render startup/port-scan troubleshooting (check Render `DATABASE_URL`/`SUPABASE_URL` are for the Sydney Supabase project; Render never reads `backend/.env`).
- Tests: `backend/tests/test_startup.py` (sanitized target formatting; lifespan yields/health 503 while dependency hangs) and `test_ops.py` starting-state test.

**Verification:**
- Backend suite: **101 tests passing, 1 skipped** (up from 98); `python -m compileall -q .` OK.
- Docker smoke (`PORT=10000`, production env): healthy stack answers `503 starting` ~1.0s after start, `/health` → `200 ok` (Redis up, Supabase up, worker up) at ~6.4s.
- Blackholed Postgres (`10.255.255.1:5432`) and blackholed Redis (`10.255.255.1:6379`): HTTP port answers `503 starting` in ~1.2s in both cases instead of staying closed.

**Status (2026-12-28):** Committed as `308641c` ("Fixed render deployment issue"), merged to `main` via PR #9 (`ab09433`), and deployed. Live `GET https://bouncer-api.onrender.com/health` returns `200 ok` at version `ab09433` (Redis up ~1ms, Supabase up ~559ms, worker up, 1 replica). The local `third-phase` branch is clean and synced with `origin/third-phase`; local `main` is stale at `db3be74` and should be updated before branching from it. Cloud load tests are unblocked again if `BOUNCER_ADMIN_PASSWORD` (Render admin password) or an existing `--client-id`/`--client-secret` is supplied.

---

## 4.14 v1 integration gaps: signed handoff, Tier 3 lane transition, origins, SDKs (Completed 2026-12-28)

Backend contracts were settled first, then the waiting room, dashboards, SDKs, and docs.

### Backend contracts

- **`allowed_origins` validation (`backend/core/origins.py`, `schemas.py`, `tenant_service.py`, `queue.py`):**
  - Origins are canonicalized (`lowercase`, trailing slash removed, default `:80`/`:443` stripped, duplicates removed).
  - Entries with paths, queries, fragments, credentials, wildcards, or invalid ports are rejected with clear `422` errors. Example error suggests the origin to use (`https://github.com` instead of `https://github.com/akriii`).
  - `/join` compares exact canonical origins only (previously it accepted `allowed == target_host` and `"*"`).
- **Tier 3 Grand Shuffle lane transition (`services/shuffle.py`, `connection_manager.py`, `routers/waiting_room.py`):**
  - Shuffled sessions queued into `auth_queue` now update their session hash `lane` in the same Redis pipeline (they previously stayed `holding_pool`, which made the waiting-room WebSocket reconnect fail validation).
  - `event_live` includes `lane: "auth_queue"` only when sessions were actually queued; direct-release clients keep their socket and receive a ticket.
  - `disconnect(session_id, websocket=...)` ignores close events from a replaced socket, so the old connection cannot evict the new lane socket.
  - `waiting_room.py` WebSocket cleanup passes the socket identity.
- **Client-signed pre-auth assertions (Option A) (`backend/core/pre_auth.py`, `routers/shopper_auth.py`):**
  - `POST /login` accepts `Authorization: Bearer <pre_auth_assertion>` signed HS256 with the tenant `secret_key` (plus the 24-hour rotation grace secret).
  - Enforces `type="pre_auth_assertion"`, `aud="bouncer:pre-auth"`, `client_id`, `sub`, and expiry. The assertion may name `client_id` when the JSON body omits it.
  - Supabase access-token verification remains optional/backward-compatible; startup no longer requires Supabase config for `BOUNCER_REQUIRE_SHOPPER_AUTH` (the env var is retained for compatibility).
  - `core/config.py`, `backend/.env.example`, and `render.yaml` comments updated to describe Option A as primary.

### Waiting room, dashboards, SDKs

- **`frontend/src/WaitingRoom.jsx`:**
  - Accepts `pre_auth_assertion`, `pre_auth_token` (plus legacy `token`), `intent_token`, `event_id`, `client_id`, `return_to`.
  - Strips all token params from the URL with `history.replaceState`.
  - Exchanges `pre_auth_assertion` at `POST /login` from the waiting-room origin (avoids storefront CORS), then joins with `Authorization: Bearer` and `X-Intent-Token`.
  - Handles Tier 3 Go-Live lane transitions by reconnecting the WebSocket to `auth_queue` and ignoring stale socket events/timers.
  - Shows the actual API error detail instead of a generic connection message.
- **Dashboards (`ClientDashboard.jsx`, `AdminDashboard.jsx`, `frontend/src/utils/validation.js`):**
  - Inline validation for redirect URL, `allowed_origins` (origins only), and start time; admin provisioning normalizes origins before submit.
  - Client integration panel now shows a signed handoff URL template (`pre_auth_assertion`, Tier 3 `intent_token`), browser SDK snippet, and Python + Node server SDK snippets.
  - Admin provisioning validates/normalizes origins and redirect URL before submit, with inline field errors.
- **SDKs (`sdk/`):**
  - `sdk/python/bouncer_sdk/` — `sign_pre_auth_assertion`, `sign_intent_token`, `verify_entry_ticket` (supports rotation secret list), `redeem_entry_ticket`, `exchange_pre_auth_assertion`, `build_waiting_room_url`.
  - `sdk/node/` — same contract using only `node:crypto` + `fetch` (zero dependencies).
  - `sdk/browser/bouncer-browser.js` — `startWaitingRoom`, `buildWaitingRoomUrl`, `exchangePreAuthAssertion`; redirects with `pre_auth_assertion` (waiting room exchanges it) or a pre-exchanged `pre_auth_token`.
  - `sdk/README.md` documents the handoff flow, Option A, origins rules, and test commands.

### Docs and tests

- Updated `docs/BACKEND_REFERENCE.md` (new core modules, SDK table, tokens/assertions, handoff params, `/login`, `/join`, `/client/config`), `docs/OPERATIONS.md` §10 visitor identity (Option A primary, Supabase optional, origins rule), `README.md` (fast-pass flow, origins note, SDK tests/roadmap), and `render.yaml` comments.
- Added `backend/tests/test_handoff_and_pre_auth.py` (origin normalization/rejection/default ports, exact-origin return URL matching, shuffle lane transition, direct release, pre-auth assertion valid/wrong client/expired/audience/type/signature/rotation).
- Added SDK tests: Python 9 passing, Node 6 passing, browser 3 passing.

### Verification

- Backend: **113 tests passing, 1 skipped** (up from 101), `python -m compileall -q .` OK, `python -c "import main"` OK.
- Frontend: `npm run lint` clean, `npm run build` succeeds.
- SDKs: Python 9/9, Node 6/6, Browser 3/3.
- No commit/push performed (branch `third-phase` has uncommitted changes).

### Operational notes / follow-ups

- Existing tenants whose `allowed_origins` contains a path (local `org_flash_tix_991` currently has `https://github.com/akriii`) will still get `400 Invalid or unauthorized return_to URL` from `/join` until edited to the origin only (`https://github.com`). New writes are validated automatically.
- Local Docker frontend bakes source at build time; rebuild `frontend` to see the Waiting Room/dashboard changes locally.
- Windows PowerShell blocks `npm.ps1` under the current execution policy; use `npm.cmd` (or `node --test` directly for SDKs).
- Next in Section 5: Step 3 landing page, then Step 5 payment/billing.

---

## 4.15 Lock down `public.alembic_version` RLS (Completed 2026-12-30)

Supabase Advisor reported: *Table `public.alembic_version` is public, but RLS has not been enabled.* Alembic creates its version table in `public` by default, and migration `0003` covered only the five registry tables.

- Added `backend/db/migrations/versions/0004_lock_down_alembic_version.py` (revises `0003`):
  - Enables RLS on `public.alembic_version` with zero policies.
  - Revokes all privileges from `anon` and `authenticated` when those Supabase roles exist.
  - Adds a table comment; downgrade disables RLS without restoring public grants.
- Applied to Supabase: database now at head `0004_lock_down_alembic_version`.
- Verified in Postgres: `relrowsecurity=true`, `relforcerowsecurity=false`, `anon` and `authenticated` have no `SELECT` privilege on the table.
- Backend suite still **113 tests passing, 1 skipped**; offline `alembic upgrade head --sql` includes `0004`.

---

## 4.16 Client dashboard: split API and Integration pages (Completed 2026-12-30)

Reworked the client dashboard connection experience to reduce confusion:

- Split the old `API & integration` sidebar item into **API** and **Integration** sections (`ClientDashboard.jsx`, new `api` icon in `components/layout.jsx`).
- **API** page: copy-only Client ID, API base, waiting room link, and **secret key always hidden** (masked on screen, Copy secret button only — reveal toggle removed).
- **Integration** page:
  - Shows the client’s active tier badges.
  - Renders **only the steps relevant to active tiers**: credentials + signed pre-auth assertion, Tier 3 intent token step only for Tier 3, Tier 2 automatic-WAF step only for Tier 2, redirect, and ticket verify/redeem.
  - Python / Node.js toggle for server snippets; browser SDK snippet and signed handoff URL template are copyable and pre-filled with client details.
  - SDK download buttons under `frontend/public/sdk/`: `bouncer-sdk-python.zip`, `bouncer-sdk-node.zip`, `bouncer-sdk-browser.zip` (bundled from `sdk/`).
- Verified: `npm.cmd run lint` clean and `npm.cmd run build` succeeds; zip assets are copied into `dist/sdk/`.

---

## 4.17 Dashboard layout & readability polish (Completed 2026-12-30)

- Removed narrow `max-w-3xl` / `max-w-4xl` constraints from the client **Drop setup**, **API**, client **Integration**, and admin **Provision client** pages, so their cards fill the dashboard content area while keeping the outer page padding/margins.
- Improved instruction readability across forms and guides:
  - Shared `SectionHeader` description is now `15px` with relaxed line height.
  - Shared `Field` labels are slightly larger; field hints render in a bordered instruction box at `text-sm` with relaxed line height; errors are `text-sm`.
  - Added shared `Callout` component for bordered, prominent instructions (used on Drop setup, API, Integration, and Admin Provision pages).
  - Increased labels, credential values, SDK cards, integration step titles/descriptions, and code block text sizes; strengthened borders/contrast on steps, credential boxes, and inputs.
  - Admin Provision now includes hints for start time, process rate, and pre-auth window, plus larger tier option cards.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds, local frontend Docker container rebuilt.

---

## 4.18 Integration guide placement clarity & combined Tier 3 snippet (Completed 2026-12-30)

- Added clear copy/paste placement guidance throughout the client Integration page:
  - Top callout explains the two paste locations: **backend server only** (`.env`, `app.py`, `server.js`, secret key, signing, verification) and **storefront browser only** (`CheckoutGate.jsx`, `queue.js`, redirect snippet). Secret key is explicitly forbidden in browser code.
  - Every `CodeBlock` now has a highlighted **“Where to copy and paste: …”** header, detail text, and copy hint.
  - Integration steps show a location badge (`Backend .env file`, `Backend server only`, `Bouncer automatic`, `Storefront browser only`).
- Added a **“Where to store each SDK”** guide under the download buttons:
  - Python: copy `bouncer_sdk/` into the backend project root; run `pip install pyjwt`.
  - Node.js: unzip to `vendor/bouncer-node/` and run `npm install ./vendor/bouncer-node`.
  - Browser: copy `bouncer-browser.js` into storefront frontend `src/vendor/` and import relatively.
- Combined server code into **one snippet** per language:
  - Tier 3 (and all-tier) snippet includes pre-auth assertion signing, Tier 3 intent token signing, and entry-ticket verify/redeem in one copyable block, with Part 1 / Part 2 explanation cards and inline comments showing which backend route each part belongs in.
  - Non-Tier 3 snippet includes pre-auth signing and verify/redeem in the same combined format.
  - Browser snippet remains separate because it belongs in the storefront frontend; handoff URL alternative is explained as the non-SDK option.
- Removed the separate verify step since verification is now part of the combined server snippet.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds, local frontend Docker container rebuilt.

---

## 4.19 Supabase-style grey theme, highlighted paste targets, split server snippets (Completed 2026-12-30)

- **Theme (`frontend/src/index.css`):** replaced pitch-black dashboard palette with Supabase-style dark grey tokens while keeping Bouncer's light-blue border/accent theme:
  - `canvas #1e1e1e`, `canvas-deep #171717`, `surface #262626`, `surface-raised #303030`.
  - Borders use blue-grey `line #3b4a5c` and light-blue `line-strong #7fa8cc`; muted/subtle text lightened for readability.
  - Body radial gradients adjusted to avoid a near-black bottom.
- **Integration page placement highlights (`ClientDashboard.jsx`):**
  - CodeBlock placement header is now a white banner with dark text: “Where to copy and paste: …” plus dark detail text.
  - Important folder/file names use white pills with dark mono text; SDK storage tree examples render on white blocks with dark text.
  - Applies to `.env`, `app.py`, `server.js`, `CheckoutGate.jsx`, `queue.js`, SDK folders/files, and paste-location headers.
- **Split server snippets back into separate steps, each with explicit paste location:**
  1. Visitor pass signing → backend queue-start route.
  2. Tier 3 intent token (if enabled) → same backend queue-start route beside visitor-pass code.
  3. Ticket verify/redeem → backend `/checkout` route after Bouncer redirect.
  - Removed combined Part 1/Part 2 server snippet and explanation cards; each step now shows its own white placement banner and copy hint.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds, local frontend Docker container rebuilt.

---

## 4.20 Sticky desktop sidebar (Completed 2026-12-30)

- Fixed the admin and client dashboard sidebar scrolling away with the page by changing the desktop aside from `lg:static` to `lg:sticky lg:top-0 lg:bottom-auto lg:h-screen lg:z-40`.
- Sidebar navigation keeps its own `overflow-y-auto` area, and mobile slide-over behavior is unchanged.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds, local frontend Docker container rebuilt.

---

## 4.21 UI copy punctuation cleanup (Completed 2026-12-30)

- Replaced semicolons and dash separators in all frontend user facing wording with full stops and new sentences.
  - Client and Admin dashboard titles, section descriptions, step explanations, placement headers, hints, callouts, notices, confirmation dialogs, error messages, and empty placeholders.
  - Waiting Room lane details and error messages, plus API error aggregation joins.
- Removed hyphenated prose forms from visible copy and titles where they were only wording punctuation, such as pre auth, Go Live, copy only, per IP, auto start, read only, and queue start.
- Left technical identifiers, env names, URLs, routes, API field names, code snippets, and CSS classes unchanged.
- Replaced visible `—` placeholders with `Not set`.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds, local frontend Docker container rebuilt.

---

## 4.22 Public marketing site & signup-to-onboarding flow (Completed 2026-12-30)

Built the complete public product site and SaaS account screen flow around the existing dashboards and waiting room. Real payment collection and live tenant provisioning are intentionally deferred to Step 5, so the flow currently uses clearly labeled preview states.

### Public routes and shell

- Added a small `pushState`/`popstate` router in `frontend/src/utils/router.js` (`navigate`, `useLocation`, `Link`, `buildQuery`, `safeNextPath`) and wired all routes in `frontend/src/App.jsx`:
  - Marketing: `/`, `/products`, `/pricing`, `/docs`, `/contact`
  - Auth and purchase: `/signup`, `/login`, `/auth/callback`, `/checkout`, `/onboarding`
  - Waiting room: `/waiting-room`, while legacy `/?client_id=...` (and token params) links still render `WaitingRoom`
  - Preserved `/dashboard`, `/client`, `/admin`, plus a public not-found page and per-route document titles.
- `frontend/vercel.json` adds an SPA rewrite to `/index.html`.
- `frontend/public/favicon.svg` now matches the new geometric B mark.

### Brand and content

- New `frontend/src/components/BouncerLogo.jsx` (`BouncerMark` plus stacked, inline, and mark `BouncerLogo` lockups). Public headers, footer, and auth screens use the stacked B icon with “Bouncer” underneath. The waiting room and dashboard sidebar use the compact mark. Old local `BrandMark` definitions were removed.
- Public theme in `frontend/src/index.css`: dark grey header/hero/footer and light grey/off-white long-form sections with the light-blue border/accent palette, subtle grid/glow layers, and reduced-motion handling.
- Off-white `paper` palette and public components in `frontend/src/components/publicUi.jsx` and `publicLayout.jsx`: auth-aware header, mobile navigation, account continuation CTA, footer, buttons, notices, form fields, and tier glyphs.
- All marketing copy, plans, placeholder prices, placeholder contact details, scenarios, comparison rows, FAQs, docs sections, API overview, and integration steps live in `frontend/src/public/content.js`.
  - Landing scenarios cover planned and unplanned spikes, including university course registration and exam results release.
  - Pricing is public. Plan prices are `null` placeholders until supplied, and contact details are placeholder entries in `CONTACT_DETAILS`.
  - Docs are a concise quick start with API overview and link to the client dashboard Integration page for exact paste locations and tier-specific snippets.

### Pages and account flow

- `LandingPage.jsx`: hero, live-flow preview, Digital Dam definition, planned/unplanned scenarios, how it works, tier overview, final CTA.
- `ProductsPage.jsx`: detailed Tier 1/2/3 sections, hash scrolling, combination guide.
- `PricingPage.jsx`: public plan cards, comparison table, FAQs, logged-out plan selection routes to `/signup?plan=...`, signed-in selection goes to `/checkout`.
- `DocsPage.jsx`: concise public docs with dashboard handoff callouts.
- `ContactPage.jsx`: four clickable cards (website, phone, email, LinkedIn) and no visitor form.
- `AuthPage.jsx`: signup/login using **Continue with Google** or **email magic link** only. `frontend/src/utils/publicAuth.js` uses Supabase Auth (`@supabase/supabase-js`) when `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are set. Otherwise a clearly labeled local preview adapter keeps the flow testable without sending email or creating a live account.
- `AuthCallbackPage.jsx`: StrictMode-safe single-run Supabase callback completion.
- `CheckoutPage.jsx`: simulated checkout and payment status. Onboarding stays locked while unpaid/pending. “Simulate successful payment” records preview approval and redirects to onboarding. Changing plans resets approval.
- `OnboardingPage.jsx`: four steps (About you, Organization, Drop details, Review), validation reusing existing redirect/origin validators, one-time credentials screen with copy buttons, preview-credentials notice, and an **Open dashboard** action. Credentials are held in component state only, so the secret is not shown again after leaving or refreshing the screen.
- State helpers in `frontend/src/utils/saasState.js` store per-account plan, payment status, onboarding completion, and client ID in `localStorage`.

### Waiting room and integration updates

- `ClientDashboard.jsx` waiting-room URL, signed handoff URL template, and browser SDK snippet now use `/waiting-room`.
- `sdk/browser/bouncer-browser.js` and `sdk/README.md` default to `/waiting-room`. Legacy root links remain supported by `App.jsx`.
- `frontend/.env.example` documents `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` and the callback URL (`http://localhost:5174/auth/callback` locally).
- `frontend/Dockerfile` moved from `node:20-alpine` to `node:22-alpine` to match `@supabase/supabase-js` engine requirements.
- `README.md` local frontend URLs aligned to `http://localhost:5174`.

### Verification

- Frontend `npm.cmd run lint` clean (0 warnings).
- `npm.cmd run build` succeeds.
- Local frontend Docker image rebuilt and recreated on `:5174`.
- Headless Chrome end-to-end screen-flow smoke test passed **36/36 checks**: marketing pages, planned/unplanned university examples, public pricing placeholder, docs handoff, clickable contact cards, no contact form, Google preview signup, magic-link preview signup, plan selection, locked onboarding before payment, status check, simulated payment, four-step onboarding validation and submit, one-time credentials, secret hidden after leaving, Open dashboard navigation, logged-out plan-to-signup routing, explicit and legacy waiting-room routes, and not-found page.
- Backend unchanged: still 113 tests passing (1 skipped) from the prior track and migration `0004` applied.

### Deferred / operational notes

- **Real Google OAuth and magic links** require Supabase Auth provider configuration, allowlisted `/auth/callback` URLs, and the two public frontend env vars.
- **Preview credentials are local only.** They are clearly labeled and cannot sign in to the real `/dashboard` because live tenant provisioning is not wired to signup yet.
- **Step 5 next:** connect a real payment provider, derive entitlement from durable subscription state instead of local preview storage, provision the tenant through the backend admin/registry service after payment, and then let onboarding issue real credentials.
- Plan prices remain placeholders in `frontend/src/public/content.js`.
- Branch changes remain uncommitted and unpushed (`third-phase`).

---

## 4.23 Contact details and detailed Supabase Google OAuth guide (Completed 2026-12-30)

- Replaced placeholder contact details in `frontend/src/public/content.js` with the real website (`https://akriii.github.io/`), phone (`+601135885638`), email (`mrakri15@gmail.com`), and LinkedIn (`https://www.linkedin.com/in/akmal-fikri-331a36275/`).
- Added `docs/OPERATIONS.md` §14: detailed Google Cloud Console and Supabase Dashboard steps for enabling Google OAuth and email magic links, including the two callback layers, exact redirect URLs for Supabase project `clmzkzbtjihxthrlhzvs`, local/Vercel environment variables, verification steps, and common errors.
- Frontend `npm.cmd run lint` clean and `npm.cmd run build` succeeds. Real Google OAuth and magic links remain unconfigured until the user adds Google credentials in Supabase and frontend env vars.

---

## 4.24 Pre-Step 5 reliability/security fixes #1–#4 (Completed 2026-12-31)

Fixed the four accepted findings from the platform review before starting Step 5. Finding #5 (stronger bot protection) remains deferred and untouched.

### #1 Session TTL refresh and fail-closed tenant metadata

- Added shared `services.sessions.SESSION_TTL_SECONDS = 3600` and `refresh_session()`. `ConnectionManager.connect()` and `touch()` now refresh both the heartbeat ZSET score and the `session:{id}` hash TTL. Waiting-room WebSocket client messages also call `touch()`, so a chatty client cannot reset `receive_text()` timeout and let its session expire.
- `publish_entry_ticket()` raises new `SessionNotFoundError` when the session hash is missing or has no `client_id`; it no longer defaults to `default_client`.
- Waiting-room WebSocket rejects sessions with missing `client_id` before accepting; `ConnectionManager.connect()` no longer has a `default_client` client_id default, and `touch()`/`disconnect()` skip missing tenant bindings.
- Grand Shuffle skips/removes expired or mismatched sessions from the holding pool instead of resurrecting them with only a lane field.

### #2 `_drain_lane` batch loss

- Worker ticket-delivery failures (`TicketSigningError` or unexpected exceptions) now requeue the failed session **and every remaining undelivered session** in original order at the head of the lane, release their sliding-window slots via new `admission.release_admitted()` (`ZREM`), and still report delivered progress.
- Expired/missing sessions raise `SessionNotFoundError` and are skipped without blocking the rest of the batch; their window slots are released too.

### #3 Go-Live vs `/join` race and resume

- New `services/holding_pool.py` with a single atomic Redis Lua script (`JOIN_HOLDING_LUA`, tag `BQ_HOLDING_JOIN`) that checks `event_active`, adds the visitor to `lottery_pool`, writes the full session hash (tenant, event, lane) and sets session TTL in one operation. `/join` uses it instead of separate `get`/`sadd`/`hset`/`expire` calls, so a concurrent Go-Live cannot lose or strand a visitor.
- Grand Shuffle sets `event_active` **before** reading/draining the pool, drains in batches of 500 with per-batch pipeline (`RPUSH` queue + `HSET lane=auth_queue` + `EXPIRE` + `SREM` pool), and publishes `event_live` (with `lane: "auth_queue"` when queued) only after queueing.
- Go-Live retry/resume: if the event is already live but the pool is non-empty, `POST .../go-live` resumes draining/releasing; `already_live` is returned only when the pool is empty. Direct-release failures keep failed members in the pool for retry (expired ones are skipped and removed).
- `FakeRedis.eval` now supports the holding-pool Lua script.

### #4 Intent-token expiry/replay protection

- `/join` now requires `exp` on Tier 3 `pre_cart_intent` tokens (`options={"require": ["exp"]}`), rejects expired/invalid expiries, and rejects tokens whose remaining lifetime exceeds 900 seconds (15 minutes).
- The single-use `intent_jti` nonce TTL is derived from the token's remaining lifetime (`ceil`, capped at 900s, min 1s) instead of a fixed hour.
- Python and Node SDKs reject `sign_intent_token(..., ttl_seconds > 900)` and export `INTENT_MAX_TTL_SECONDS = 900`; SDK docs and `docs/BACKEND_REFERENCE.md` updated.

### Tests and verification

- New `backend/tests/test_reliability_fixes.py` (16 tests): TTL refresh on touch, missing-session/ticket fail-closed, WebSocket missing-tenant rejection, worker requeue/skip/release, atomic holding-pool join, post-live join rejection, stale shuffle skip, already-live no duplicate, manual resume of partial drain, direct-release retry, intent missing/expired/too-long expiry rejection, jti TTL matching lifetime and replay refusal.
- Existing intent-token fixtures updated to include `exp`; FakeRedis mock assertions updated for the holding-pool `eval`.
- Backend: **129 tests passing, 1 skipped** (up from 113). `python -m compileall -q .` and `python -c "import main"` OK.
- SDKs: Python 10/10, Node 7/7, browser 3/3.
- No commit/push performed.

---

## 4.25 Step 5 — Manual subscription billing, approval, and live onboarding (Completed code — 2026-12-31)

Implemented monthly manual-payment subscriptions in MYR with admin approval before live workspace creation. Real payments use DuitNow QR / bank transfer proof uploads; no payment gateway is called yet. Finding #5 remains deferred and untouched.

### Plans and lifecycle

- Plans (`backend/core/plans.py`, `frontend/src/public/content.js`): Digital Dam RM59 (≈ USD 14), Bot Shield RM79 (≈ USD 19), Fair Drop RM99 (≈ USD 24), Complete Protection RM189 (≈ USD 45). Monthly only; MYR primary, USD shown only as a small estimate.
- Statuses: `pending_payment`, `pending_review`, `approved` (payment approved, awaiting **Create workspace**), `active`, `grace`, `suspended`, `rejected`.
- Real flow: Supabase-auth checkout saves account/organization/drop details and reserves `client_id` → uploads proof (`proof_file`, PDF/PNG/JPEG/WebP up to 5 MB, method `duitnow_qr`/`bank_transfer`) → `pending_review` → admin approves or rejects with reason → on approval account clicks **Create workspace** → tenant provisioned through the durable registry, plaintext secret returned once, subscription `active` for 30 days with `grace_ends_at = current_period_end + 3 days`.
- Renewals: active/grace/suspended subscriptions can submit a new proof; approval extends from `max(now, current_period_end)` by 30 days, reactivates the tenant, clears reminder flags, and records an event. Renewal rejection leaves current status unchanged.
- Lifecycle scheduler (`run_billing_scheduler`, 60s interval with Redis replica lease): reminder emails 3 days and 1 day before `current_period_end`; at period end moves to `grace` and emails; at `grace_ends_at` moves to `suspended` and suspends the tenant via `tenant_service.update_profile(status="suspended")`.
- Admin actions: approve/reject payments, list/filter payments and subscriptions, view proof bytes (`GET /admin/payments/{id}/proof`) or signed URL, change plan (also updates tenant tiers), manual extension (default 30 days), inspect linked workspace/payments/events.

### Backend

- New modules: `core/plans.py`; schemas `BillingClientDetails`, `BillingCheckoutRequest`, `AdminPaymentApproveRequest`, `AdminPaymentRejectRequest`, `AdminSubscriptionPlanRequest`, `AdminSubscriptionExtendRequest`; config/env for proof storage, Resend, `PUBLIC_APP_URL`, and payment instructions; `repositories/billing_base.py`, `billing_postgres.py`, `billing_memory.py`; `services/billing.py`, `billing_context.py`, `payment_storage.py`, `email.py`; `routers/billing.py`, `admin_billing.py`; client billing endpoints in `routers/client.py`; billing counters in `routers/admin.py` metrics.
- Migration `0005_manual_subscriptions` adds `billing_subscriptions`, `billing_payments`, `billing_events` with RLS enabled and `anon`/`authenticated` grants revoked. Offline `alembic upgrade head --sql` verified; migration not yet applied to Supabase.
- Public billing routes require Supabase bearer access tokens (`verify_supabase_token`): `GET /billing/plans`, `GET /billing/payment-instructions`, `POST /billing/checkout`, `GET /billing/subscription`, `POST /billing/subscription/{id}/payment-proof`, `POST /billing/subscription/{id}/create-workspace`, `GET /billing/subscription/{id}/payments`.
- Proof storage uses private Supabase Storage bucket `bouncer-payment-proofs` via `SUPABASE_SERVICE_ROLE_KEY`; local demo mode falls back to gitignored `backend/.payment_proofs/`; otherwise upload returns `503`. Resend emails skip/log when `RESEND_API_KEY`/`EMAIL_FROM` are unset. Billing repository falls back to in-memory for tests/Redis-only demo.
- Suspended access decision: `POST /client/login` still rejects suspended tenants (preserves the existing security contract and tests). Billing endpoints use `require_client_billing`, so an already-issued client token can still read Subscription/Payments and submit a renewal proof while suspended. A suspended owner without a valid token signs in with their Supabase account at `/checkout` to submit renewal proof; the dashboard login screen points to this path.
- Frontend dashboard handles the suspended 403 from normal endpoints by switching to a billing-only Subscription/Payments view instead of logging out.

### Frontend

- `CheckoutPage.jsx`: split `RealCheckout` (Supabase token + `/billing/*`, editable plan/details before proof, payment instructions, multipart proof upload, pending/rejected/approved/renewal states, timeline/history) and `PreviewCheckout` (local UI demo only; never calls billing APIs). Shows RM large and `≈ USD` small; real renewal mode works for active/grace/suspended accounts.
- `OnboardingPage.jsx`: split `RealOnboarding` (loads `/billing/subscription`, gates on `status === "approved"` and `workspace_ready`, calls `create-workspace` only when the user clicks **Create workspace**, shows one-time client ID + secret with copy buttons) and `PreviewOnboarding`.
- `ClientDashboard.jsx`: added **Subscription** and **Payments** sections/nav icons; polls `/client/subscription` and `/client/payments`, shows plan/status/price/period/grace/days remaining/account email, DuitNow/bank instructions, pending/grace/suspended notices, multipart renewal upload, and responsive payment history. Suspended mode gives a billing-only sidebar and notice.
- `AdminDashboard.jsx`: added **Payments** and **Subscriptions** sections; payment queue with status filters/counts, authenticated proof preview via `apiFetchBlob` object URL (image/PDF/download), approve/reject actions; subscription list/filter/detail modal with plan change, manual extension, linked workspace, payments, and billing events. Overview adds pending payments and active subscriptions.
- `utils/api.js` supports multipart `formData` and `apiFetchBlob`; `utils/publicAuth.js` adds `getSupabaseAccessToken`; `utils/saasState.js` routes real Supabase accounts to real checkout/onboarding and restricts preview actions to preview mode; pricing/auth pages show RM + small USD estimate and MYR-only note; `components/layout.jsx` adds subscription/payments icons.
- `backend/.env.example`, `render.yaml`, `README.md`, `docs/OPERATIONS.md` §15, and `docs/BACKEND_REFERENCE.md` document billing config, endpoints, tokens, and runbook. `.gitignore` covers `backend/.payment_proofs/`.

### Verification

- Backend: **138 tests passing, 1 skipped** (up from 129), including new `tests/test_billing.py` (9 tests: plans, Supabase-required checkout, details/origin validation + reserved client IDs, full onboarding/approval/one-time secret, rejection/resubmission, reminders/grace/suspension/renewal, coalesced reminders, admin plan change/extension, admin auth). `python -m compileall -q .` and `python -c "import main"` OK. Offline `alembic upgrade head --sql` includes `0005_manual_subscriptions`.
- Frontend: `npm.cmd run lint` clean (0 warnings) and `npm.cmd run build` succeeds (86 modules).
- SDK/pre-Step 5 baselines unchanged: Python 10/10, Node 7/7, browser 3/3.

### Remaining operational actions (not code blockers)

- Apply `0005_manual_subscriptions` to Supabase (`cd backend && python scripts/tenant_registry.py migrate`) after review.
- Create the private Supabase Storage bucket `bouncer-payment-proofs`; set Render/local env `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `PUBLIC_APP_URL`, and payment instruction vars (`PAYMENT_DUITNOW_*`, `PAYMENT_BANK_*`, `PAYMENT_SUPPORT_EMAIL`). DuitNow QR image URL is still pending the user.
- Set real Supabase Auth provider credentials and frontend `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` (§14). Until then, public signup/checkout stays in local preview mode.
- Rebuild the local frontend Docker container after frontend changes (`docker compose build frontend && docker compose up -d --no-deps --force-recreate frontend`); deploy backend/frontend when ready.
- No commit or push performed; changes remain uncommitted on `third-phase`.

---

## 4.26 Migration connection retry hardening (Completed — 2026-12-31)

The local `docker-compose up` migration first failed on a transient Supabase pooler reset (`connection was closed in the middle of operation`) before Alembic ran any SQL; the immediate rerun migrated `0004` → `0005` successfully. Verified via `alembic current` = `0005_manual_subscriptions (head)` and DB ping OK.

- Added `backend/db/migration_retry.py`: bounded retry (default 3 attempts, 1s/2s exponential backoff) for transient connection errors only (`OperationalError`, `InterfaceError`, `DisconnectionError`, `TimeoutError`, `OSError`). Non-transient errors fail immediately.
- Updated `backend/db/migrations/env.py` to run each migration connection through `run_with_retry` and always dispose the temporary engine.
- Added 3 tests in `backend/tests/test_db_session.py` (transient retry with backoff, non-transient not retried, gives up after max attempts). Backend suite now **141 tests passing, 1 skipped**; `compileall`, `import main`, and offline `alembic upgrade head --sql` OK.
- Documented migration retry behavior and the DuitNow QR upload workflow (frontend `public` asset or Supabase Storage public URL) in `docs/OPERATIONS.md` §3 and §15.2; added `migration_retry.py` to `docs/BACKEND_REFERENCE.md`.
- No commit/push performed.

---

## 4.27 Click-to-enlarge DuitNow QR image (Completed — 2026-12-31)

The DuitNow QR was too small to scan comfortably in the payment instructions.

- Added shared `frontend/src/components/QrCodeImage.jsx`: renders a larger clickable QR thumbnail with a "Click to enlarge" label and opens a centered lightbox dialog showing the full QR image. Supports light public paper pages and dark dashboard surfaces, closes on overlay click, close button, or Escape, and locks body scroll while open.
- Used it in `frontend/src/public/CheckoutPage.jsx` (checkout and renewal payment instructions) and `frontend/src/ClientDashboard.jsx` (Subscription renewal instructions).
- Checkout upload form previously referenced undefined `service` in field IDs, causing a blank page after details were saved. Verified working tree now uses static IDs (`payment-method`, `payment-reference`, `payment-proof`, `payment-notes`) and the crash is gone.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds (87 modules), local frontend Docker image rebuilt/recreated, `/checkout` and new component module serve 200.
- No commit/push performed.

---

## 4.28 Payment proof submit fix (Completed — 2027-01-01)

- Fixed the checkout payment-proof submit crash in `frontend/src/public/CheckoutPage.jsx`: `handleUploadProof` was declared as `const handleUploadProof = async (subscriptionId) => async (...)`; the outer `async` made it return a Promise instead of a submit handler, causing `TypeError: onSubmit is not a function`.
- Removed the outer `async` so `handleUploadProof(subscriptionId)` returns the inner async handler. Added a `typeof onSubmit !== "function"` guard in `PaymentUploadForm.handleSubmit` and `serverSub.subscription_id` guards in both standard and renewal payment forms.
- Verified: `npm.cmd run lint` clean, `npm.cmd run build` succeeds (87 modules), local frontend Docker container rebuilt/recreated, `/checkout` serves 200. Backend test baseline unchanged (141 passing, 1 skipped).

---

## 4.29 v2 Planned — Multi-stage drops, pre-auth priority, Stop & Reset, configurable live TTL (Planned — not implemented)

Planning completed on 2027-01-01. No code changes have been made for this track. v1 behavior remains the current code; this section records the agreed design for v2, updated with the 2027-01-01 architecture review recommendations marked **pending review**.

### Confirmed decisions

1. **Stage limit:** default **5 active stages per client**. Future billing add-on idea: e.g. +USD 10/month for another 5 stages for clients using additional websites; billing for extra stages is not part of the initial v2 implementation.
2. **FIFO stages:** reject `/join` before `start_time` with a clear “queue opens at …” response. A queue only starts at its configured start time.
3. **Lottery stages:** open the holding pool at `pre_auth_opens_at = start_time - pre_auth_window_hours`; reject `/join` before that. At `start_time`, auto-start runs Grand Shuffle if `auto_start=true`; otherwise the client triggers Go Live manually.
4. **Fast-pass scope:** stage-bound fast-pass tokens by default. The storefront backend issues a stage-specific pre-auth assertion/fast pass for each gate using the same visitor identity.
5. **Process rate:** one shared per-stage `process_rate` budget across `fast_lane` and `auth_queue`. Fast lane receives priority allocation first; standard queue receives the remainder.
6. **Stop & Reset:** client-only for now (no admin parity), and only for stages with `queue_mode=lottery` and Tier 3 entitlement. All not-yet-admitted visitors in both `auth_queue` and `fast_lane` return to the holding pool, preserving their priority classification; already-issued entry tickets remain valid.
7. **Stage ownership:** stages belong to each client. A client can create multiple stages representing multiple gated parts of its website(s) or separate websites, counted against that client's active-stage limit.

### Review findings and recommendations (2027-01-01 — pending review)

1. **Stage vs website origin:** multiple stages must be allowed on the **same** origin (for example `login` and `checkout` on `https://shop.example.com`). `website_origin` is a safety binding, not a unique key: a stage cannot be used on another origin, but the stage limit counts all active stages regardless of whether several share an origin.
2. **Tier 2-only stage mode:** the current plan has only `fifo` (Tier 1) and `lottery` (Tier 3), so Bot Shield standalone (Tier 2 only) clients have no valid stage mode. **Recommendation:** add a `direct` (WAF-only) stage mode that cleans traffic and issues immediate tickets without a queue/pool. Alternative: explicitly disallow stages for Tier 2-only clients.
3. **Plan/tier lifecycle:** onboarding and workspace provisioning must create a default stage; admin plan/tier changes must validate existing stages. **Recommendation:** reject any plan or tier change that removes a tier required by an existing stage until the client archives/converts those stages. Future stage limits can be derived from the plan.
4. **Fast-lane fairness:** a shared per-stage budget with strict unlimited fast-lane priority can starve the standard queue. **Recommendation:** use weighted allocation when both lanes are non-empty (for example 80% fast lane / 20% standard lane) and give the full budget to whichever lane has visitors when the other is empty. Exact weights remain to be confirmed.
5. **TTL expiry semantics:** **Recommendation:** TTL expiry performs an auto-pause equivalent to Stop & Reset (preserving fast/standard pool partitions), shows a clear “paused due to TTL” state to the client and waiting room, and does **not** automatically trigger Go Live again; only a manual Go Live (or a new configured start) resumes the stage. FIFO stages do not use Go-Live TTL.
6. **Cross-stage pre-auth:** stage-bound fast-pass tokens are confirmed, so the storefront backend must re-sign a stage-specific assertion using the same visitor identity when moving between stages (for example `login` → `checkout`). `/login` must enforce the stage pre-auth window for **both** FIFO and lottery stages, including Tier 3-only clients (v1 currently enforces the window only when Tier 1 is active). Fast-pass TTL must be bounded to stage start plus grace and remain stage-bound.
7. **Performance guardrails:** stages multiply scheduler/worker work. Stage-aware code should only poll stages that are open, live, or non-empty, cache stage configuration, and avoid scanning every stage on every 50 ms tick. Free Render infrastructure remains demo/pilot only; the production scale companion track stays separate.
8. **Migration and naming compatibility:** expose **stage** in public APIs/UI, keep `event_id` as the internal Redis key segment and legacy URL alias, backfill existing drops into default stage records in migration `0006`, and map legacy `/client/config` to the client's default stage. Decide whether tenant-level `allowed_origins` remains; **Recommendation:** make stage `website_origin` authoritative and keep `allowed_origins` only as a compatibility/deprecation field. Validate `stage_id` with the same safe segment grammar.
9. **Stop & Reset sequencing:** the design is sound, but it depends on lane-partitioned holding pools. **Recommendation:** design and implement the partition/session-priority fields in the stage foundation release, then ship Stop & Reset and live TTL as a follow-up release.
10. **Delivery split:** **Recommendation:** split v2 into two feature releases (v2.0 stage foundation + priority lanes, then v2.1 Stop & Reset + live TTL) instead of implementing all features at once. See recommended phases below.

### Core architecture

- Replace the single-drop assumption with client-owned **stages** representing separate website gates (for example `login` and `checkout`). A client may have multiple stages for multiple parts of its website(s), within the client's active-stage limit.
- Each stage has its own identifier, website origin, redirect URL, queue mode, timing, pre-auth window, process rate, live TTL, queues/pools, metrics, live state, paused state, lock, and audit history.
- Each stage chooses a mode using subscribed tiers:
  - `fifo` requires Tier 1: normal queue plus fast lane, no holding pool.
  - `lottery` requires Tier 3: holding pool and Grand Shuffle; after Go Live, Tier 1 clients use `fast_lane`/`auth_queue`, while Tier 3-only clients use direct release with priority group released first.
  - `direct` (**recommended, pending review**) for Tier 2-only clients: WAF-cleaned traffic receives an immediate ticket with no queue or holding pool. Needed because Bot Shield is sold as a standalone Tier 2-only plan.
- Tier 2 WAF remains a tenant-wide automatic check when subscribed.
- One live state per stage is allowed; multiple stages of the same client may be live independently. The current one-live-event-per-client restriction is removed.

### Stage website/origin binding

- Each stage requires an exact `website_origin`.
- `redirect_url` must be on the same origin.
- Multiple stages may share the same `website_origin` (for example `login` and `checkout` on the same storefront); origin is a binding guard, not a unique key.
- `/join` resolves the requested stage and validates `return_to` against that stage’s origin only; unknown stages, foreign tenants, and origin mismatches are rejected with clear 400/403 errors.
- Entry tickets include stage ID and validated return origin so the storefront can verify the expected stage.
- A stage configured for one website origin cannot be used by another origin. If the client has a different website, it must create a separate stage within the stage limit.
- **Pending review recommendation:** make stage `website_origin` authoritative and keep tenant-level `allowed_origins` only as a compatibility/deprecation field.

### Pre-auth priority and lane-aware Grand Shuffle

- Presenting a valid fast-pass token places the visitor in the priority class for both FIFO and lottery stages:
  - FIFO stage: `fast_lane` directly.
  - Lottery stage pre-live: priority holding-pool partition.
  - Lottery stage post-live: `fast_lane`.
- Holding pools are split into stage-scoped partitions:
  - `lottery_pool:{client}:{stage}:fast_lane`
  - `lottery_pool:{client}:{stage}:auth_queue`
- Session hashes record `lane=holding_pool` and `priority_lane=fast_lane|auth_queue`; dashboard shows holding pool total plus fast-lane and standard breakdown.
- Grand Shuffle reads both partitions, shuffles each independently with `SystemRandom`, and enqueues:
  - fast-lane group into `fast_lane`
  - standard group into `auth_queue`
  - direct-release clients receive fast-lane tickets first, then standard tickets
- WebSocket lane transitions target fast-lane and standard groups correctly; the waiting room reconnects to the assigned lane.
- **Pending review recommendation — shared budget fairness:** when both lanes have waiting visitors, split the stage `process_rate` with a guaranteed standard-lane share (proposed starting point 80% fast lane / 20% standard lane, weights tunable); when only one lane has visitors, it receives the full budget. This prevents strict fast-lane priority from starving the standard queue.

### Timing rules and fixes to current limitations

- Each stage owns `start_time`, `pre_auth_window_hours`, `auto_start`, and `pre_auth_opens_at = start_time - pre_auth_window_hours`.
- `/login` accepts a `stage_id`; the pre-auth window is enforced per stage for **both** FIFO and lottery stages, including Tier 3-only clients (**pending review fix:** v1 currently enforces the window only when Tier 1 is active).
- `/join` accepts `stage_id` (with `event_id` retained as the internal key segment/alias):
  - FIFO stage: rejected before `start_time`; queue opens at `start_time`; worker refuses admission before `start_time`.
  - Lottery stage: rejected before `pre_auth_opens_at`; holding pool accepts visitors from `pre_auth_opens_at`; Go Live starts at `start_time` when auto-start is enabled, otherwise manual.
  - Stopped/paused lottery stage continues accepting visitors into the holding pool partitions.
- Fast-pass TTL is aligned to the stage pre-auth window/start time (covering the window through stage start plus grace), instead of the current fixed 48-hour TTL. Tokens can be re-issued while the pre-auth window is open and carry stage/pre-auth claims. They remain stage-bound and should be bounded to a sensible maximum, with the storefront re-signing a new stage assertion when moving from one gate to another using the same visitor identity.
- This resolves the current v1 limitations: FIFO previously admitted immediately regardless of `start_time`; the pre-auth window previously gated only `/login`, not `/join`; fast-pass TTL was fixed at 48 hours; `start_time` was shared across the whole drop instead of per stage; and Tier 3-only stages did not enforce their own pre-auth window.

### Stop & Reset behavior (lottery stages only)

1. Acquire the per-stage control lock and set an `event_paused` marker; admission Lua/worker refuse new admissions atomically.
2. Delete the stage live flag and live metadata.
3. Move `auth_queue` members to the standard holding-pool partition and `fast_lane` members to the fast-lane holding-pool partition; update each session to `lane=holding_pool` while preserving `priority_lane`, refresh session TTL, skip stale sessions.
4. Clear queues and admission windows.
5. Publish WebSocket lane transitions so waiting-room visitors reconnect to the holding pool and show pending lottery state.
6. New `/join` visitors enter the correct holding-pool partition based on fast pass.
7. Audit the stop action with counts moved/skipped.
8. On the next Go Live, both partitions are shuffled independently into their lanes again.
9. **Pending review sequencing:** partition/session-priority fields are designed and built in the stage foundation release; the Stop & Reset endpoint and client control ship in the follow-up release.

### Configurable live TTL

- Per lottery stage `live_ttl_hours`, default **24**, allowed range **1–168 hours**.
- Go Live sets `event_active` expiry from the stage setting and writes `live_meta` (`started_at`, `expires_at`, `ttl_hours`); Go-Live result and metrics expose expiry/countdown.
- Scheduler triggers automatic Stop & Reset / auto-pause at TTL expiry, preserving fast/standard pool partitions.
- **Pending review recommendation — TTL expiry semantics:** auto-pause the stage (same state transition as Stop & Reset), surface a clear “paused due to TTL” state in the dashboard and waiting room, and do **not** automatically trigger Go Live again. Manual Go Live resumes admissions; existing entry tickets remain valid.
- Dashboard shows live countdown and paused/stopped state.
- FIFO stages keep their start-time gating and do not use Go-Live TTL unless a separate open-duration setting is added later.

### Data, Redis, API, frontend, SDK plan

- **Database migration `0006`:** evolve `drops` into stage records (or add stages) with `stage_key`/`event_id`, `name`, `queue_mode` (`fifo`/`lottery`, plus `direct` if approved), `website_origin`, `redirect_url`, timing fields, `live_ttl_hours`, status active/archived, timestamps; backfill existing default drop into a default stage (mode derived from current tiers) and enforce unique `(client_id, event_id)`. Validate `stage_id` with the safe segment grammar. Existing default drops and legacy links remain compatible.
- **Redis:** stage-scoped config hash (cached, only active/open/live/non-empty stages polled), queues, two holding-pool partitions, live meta, paused marker, per-stage locks; tenant config keeps tiers, secrets, token version, stage list.
- **Naming compatibility:** public APIs/UI use **stage**; `event_id` remains the internal Redis key segment and legacy URL alias; legacy `/client/config` maps to the client's default stage.
- **Client APIs:** stage CRUD/archive; stage-scoped config, Go Live, Stop Drop, Flush, Metrics; stage limit in responses; `stage_id` accepted by `/login` and `/join`; waiting room accepts `stage_id`/`event_id`.
- **Billing/tier validation:** onboarding and workspace provisioning create a default stage; admin plan/tier changes validate existing stages and reject removing a tier required by an active stage until it is archived/converted (**pending review recommendation**).
- **Admin APIs/UI:** stage list/status per client, aggregate counts; no admin queue flush; client-only Stop & Reset.
- **Client dashboard:** Stages management page, stage selector, per-stage setup/controls/overview, holding pool breakdown, live countdown, Stop & Reset button for lottery stages, stage-aware integration snippets.
- **SDKs/waiting room:** stage parameter in URLs, stage claim in pre-auth assertions and entry tickets, stage-specific re-signing between gates, lane transitions for fast/standard/holding-pool.

### Recommended implementation phases (revised for review)

1. **v2.0 — Stage foundation + pre-auth priority (recommended first release):**
   - Migration `0006`, stage CRUD/archive, 5-active-stage default limit per client, mode/tier validation (including `direct` mode decision for Tier 2-only), website-origin binding with same-origin multi-stage support, default-stage backfill, `stage_id` validation.
   - Stage-scoped Redis config/projection, tenant stage list, active-stage-only scheduler/worker scanning, legacy `event_id`/`/client/config` compatibility.
   - Stage-aware `/login`, `/join`, waiting room, SDKs; per-stage timing; FIFO pre-start rejection; lottery pool opening at `pre_auth_opens_at`; worker no-admission before start; pre-auth window enforcement for both tiers; stage-bound fast-pass TTL/claims; cross-stage re-signing.
   - Partitioned holding pools, pre-auth priority for both FIFO and lottery stages, lane-aware independent Grand Shuffle, shared per-stage process-rate budget with fairness policy, multiple stages live independently, WebSocket lane transitions.
   - Client Stages page + stage selector + per-stage setup/controls/overview/integration snippets; admin stage visibility; docs; tests.
2. **v2.1 — Stop & Reset + configurable live TTL:**
   - `event_paused` marker and per-stage lock, client-only Stop & Reset for Tier 3 lottery stages, move `auth_queue`/`fast_lane` members back into their partitioned holding pools preserving priority, WS lane transitions, audit, idempotency.
   - Per-stage `live_ttl_hours` (default 24, range 1–168), `live_meta`, dashboard countdown, scheduler auto-pause at expiry (no auto re-Go-Live), paused state in dashboard/waiting room, tests.
3. **v2.2 — Stage billing add-on (future, not initial v2):**
   - Extra active-stage packs, e.g. +USD 10/month for another 5 stages; plan-based stage limits and entitlement checks. Not part of initial v2 implementation.
4. **Cross-cutting:** frontend, SDK, docs, admin views, migration and end-to-end tests are delivered with the phase that introduces each capability rather than as one deferred phase.

### Planned verification coverage

- Stage CRUD, stage limit across origins, tier-mode permission checks (including `direct` mode if approved), same-origin multiple stages, origin mismatch rejection, cross-tenant stage rejection.
- Plan/tier change validation and default-stage creation during onboarding/provisioning.
- Per-stage login/join timing, FIFO pre-start rejection, lottery pool opening, manual/auto Go Live, worker no-admission before start, `/login` window enforcement for Tier 3-only stages.
- Fast-pass TTL/window bounds, stage-bound token rejection, cross-stage re-signing, fast lane in FIFO and lottery, split holding pools, independent lane shuffles, direct-release priority, shared-rate fairness/no standard starvation.
- Stop & Reset preserving priority partitions, new joins while paused, repeated stop idempotency, Go Live after stop, TTL auto-pause without automatic restart.
- Multiple stages live simultaneously, scheduler/worker only polling active/open/live/non-empty stages, per-stage metrics/dashboard states, WebSocket transitions, migration/backfill and legacy-link compatibility, SDK Python/Node/browser tests.

---

## 5. Release Plan: v1 / v2 / v3

The backend track came first because the backend had correctness and durability gaps. v1 is the current product foundation; v2 is the planned multi-stage/pre-auth/Stop & Reset/live TTL expansion plus production hardening; v3 is the new tier expansion (Tiers 4–6).

### Version 1 — Current product and progress (v1)

**Status:** v1 features are implemented in code around the existing core (Tier 1 queue, Tier 2 WAF, Tier 3 intent/lottery), including dashboards, public marketing/auth flow, and manual subscription billing/onboarding. Local verification and production rollout/operational checks remain.

**Completed v1 milestones**

1. **Step 1 (Done):** Per-client queue isolation, client-scoped flush, client drop config API, auto-start scheduler, admin endpoint refactor, and backend module reorganization.
2. **Step 1.5 (Done — 2026-12-10):** Backend security/error hardening. See section 4.1. 28 tests passing at that point.
3. **Step 1.6 (Done — 2026-12-14): Durable client & tier registry.** See section 4.2. Postgres/Supabase is now the source of truth; `config:{client_id}` is a read-through/write-through Redis projection; admin provisioning, audit logging, encrypted secrets with rotation grace, and migrate/seed/rebuild CLI are in place. 43 tests passing at that point (1 integration test skipped unless `DATABASE_URL_TEST` is set).
4. **Step 1.7 (Done — 2026-12-15): Event ID collision safety.** See section 4.3. Keys are `(client_id, event_id)` scoped, intent `event_id` is validated, one live event per client, migration `0002`. Tests: 66 passing at that point.
5. **Step 1.8 (Done — 2026-12-15): Backend scaling & isolation.** See section 4.3. Shared sliding-window admission rate, heartbeat-backed session counts with a reconciler, per-tenant JWT keys with `token_version` revocation, explicit `TRUSTED_PROXY_CIDRS`.
6. **Step 1.9 (Done — 2026-12-15): Production infra, Supabase adoption & observability.** See section 4.4 and `docs/OPERATIONS.md`. Compose/Render split, transaction-pooler support, migration `0003` RLS lockdown, JSON logs + request IDs, `/health` with latencies and dispatcher liveness, `/metrics`, single-use ticket redemption, hardened Redis and production image.
7. **Step 1.10 (Done — 2026-12-15): Real visitor auth (Supabase Auth).** See section 4.4. `/login` verifies Supabase access tokens via JWKS or legacy HS256, demo users are demo-only, the Supabase `sub` flows into sessions/entry tickets, and visitor login is rate-limited.
8. **Step 2 (Done — 2026-12-18): Client & Admin dashboards.** See section 4.10. `ClientDashboard.jsx` live at `/dashboard` and `/client`, `AdminDashboard.jsx` refactored to tenant monitoring + provisioning/actions without queue flush, `GET /client/config` now returns the client `name`, and the Waiting Room shares the warm mid-tone theme.
9. **Step 2.5 (Done — 2026-12-28): v1 integration gaps.** See section 4.14. Origins validation/normalization, Tier 3 shuffle lane transition + waiting-room reconnect, Option A client-signed pre-auth assertions, Python/Node/browser SDKs, dashboard validation/integration snippets, docs. Backend 113 tests passing (1 skipped) at that point.
10. **Step 3 (Done — 2026-12-30): Landing page, marketing site, and public SaaS screen flow.** See section 4.22. Public landing, products, pricing, docs, and contact pages, new stacked B logo, public theme, Google/magic-link auth (Supabase or local preview), plan selection, simulated checkout/payment status, locked onboarding, one-time credentials, and `/waiting-room` route are complete.
11. **Step 5 (Done in code — 2026-12-31): Manual subscription billing, approval, and live onboarding.** See section 4.25. Monthly MYR plans, Supabase-auth checkout, manual DuitNow/bank transfer proof upload, admin approve/reject, one-time **Create workspace** provisioning, 30-day active period + 3-day grace, reminder/grace/suspension scheduler, renewal flow, Resend emails, client Subscription/Payments pages, and admin Payments/Subscriptions management are implemented. Migration `0005_manual_subscriptions` is at head on Supabase; bucket/env configuration is done locally. Checkout QR enlargement and payment-proof submit fixes are recorded in §§4.27–4.28.
12. **v1 current test/verification baseline:** Backend **141 tests passing, 1 skipped**; frontend lint/build clean; SDK tests Python 10/10, Node 7/7, browser 3/3.

**Remaining v1 actions / operational checklist**

- Complete local end-to-end verification of the payment-proof flow if not yet closed: submit proof → `pending_review` → admin proof preview/approve → `/onboarding` **Create workspace** → Subscription/Payments → renewal/rejection/suspension behavior.
- Ensure deployment uses the migrated Supabase database (`0005_manual_subscriptions` head), private bucket `bouncer-payment-proofs`, and Render env vars (`SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `PUBLIC_APP_URL`, payment instruction vars, `CORS_ORIGINS`).
- Deploy Step 5 backend/frontend when ready, including untracked `frontend/public/payment/` QR asset; set Vercel `VITE_API_URL=https://bouncer-api.onrender.com`. Live Render backend remains at `ab09433` without Step 5 routes until deployed.
- Configure real Supabase Auth Google OAuth/magic links and frontend `VITE_SUPABASE_URL`/`VITE_SUPABASE_ANON_KEY` per `docs/OPERATIONS.md` §14.
- Commit/push only when requested; v1 changes remain uncommitted on `third-phase`.
- Production scale work is tracked with v2 below; while Bouncer runs on the free Render plan it is a demo/pilot only.

### Version 2 — Planned (v2)

**Goal:** deliver the planned client-owned multi-stage model, pre-auth priority, lane-aware Grand Shuffle, client-only Stop & Reset, configurable live TTL, and production hardening before claiming real-drop capacity. Review recommendations in §4.29 are **pending user review**.

**Recommended delivery track (revised 2027-01-01; full design in §4.29)**

1. **v2.1 — Stage foundation + pre-auth priority (recommended first release):** client-owned stages with 5-active-stage default limit and future plan-based add-on; migration `0006`; stage CRUD/archive; `fifo`/`lottery` modes tied to subscribed tiers plus pending decision on `direct` mode for Tier 2-only (Bot Shield); multiple stages may share a website origin while each stage is origin-bound; per-stage timing rules (FIFO rejects `/join` before `start_time`; lottery holding pool opens at `pre_auth_opens_at`); stage-aware `/login`/`/join`/waiting room/SDKs; pre-auth window for both tiers; stage-bound fast-pass TTL and cross-stage re-signing; split holding pools; fast-pass priority for Tier 1 and Tier 3; lane-aware independent Grand Shuffle; shared per-stage `process_rate` budget with pending fairness policy; multiple stages live independently; WebSocket lane transitions; client Stages UI, admin stage visibility, docs/tests; legacy `event_id`/`/client/config` compatibility; onboarding default-stage creation and plan/tier change validation.
2. **v2.2 — Stop & Reset + configurable live TTL:** client-only Stop & Reset for Tier 3 lottery stages returning `auth_queue`/`fast_lane` to their partitioned holding pools preserving priority; per-stage `live_ttl_hours` (default 24, range 1–168) with countdown; scheduler TTL auto-pause (pending review: no automatic Go Live restart); paused state in dashboard/waiting room; audit and tests.
3. **v2.3 — Future stage billing add-on (post-v2 core):** extra active-stage packs, e.g. +USD 10/month for another 5 stages for clients operating additional websites. Not part of initial v2 implementation.
4. **Pending review decisions:** `direct` stage mode for Tier 2-only; same-origin multi-stage explicit rule; fast-lane fairness weights (proposed 80/20 when both non-empty); TTL expiry auto-pause; plan downgrade blocking; split delivery order.

**v2 production scale companion track (see §4.11 and §4.12)**

- Paid always-on Render compute + sized Redis with AOF/persistence; Cloudflare in front of `bouncer-api`; WebSocket fan-out rework (coalesced updates, scoped channels/sharding/polling); load-test validation at target concurrency; tenant-sharded dispatchers and alerting; remove free-plan demo-only limitation before claiming 100k–500k visitor capacity.

**Implementation guardrails added from review:** worker/scheduler poll only active/open/live/non-empty stages; stage config cached; stage limit enforced per client; production scale work remains separate from feature releases.

### Version 3 — Future new tiers (v3)

**Goal:** implement the new tier expansions after v2's stage/lane foundation and billing add-ons are stable.

1. **Tier 4 — Proof-of-Human Behavioral Engine:** in-browser zero-knowledge Proof-of-Work or behavioral entropy check before queue position/ticket issuance.
2. **Tier 5 — Dynamic Dam:** backend health/latency sensing that automatically downshifts stage admission rate when client storefront/payment providers slow down.
3. **Tier 6 — Geofencing & Datacenter ASN Blocking:** autonomous IP intelligence blocking cloud hosting ASNs and supporting country/state geofencing per stage/event.
4. Tiers 1–3 already solve the original core problem; v3 work starts only after v2 ships and should integrate with stage-level limits/timing and plan entitlements.

> Roadmap decision (2026-12-16, updated 2027-01-01): v1 frontend + manual billing first; v2 holds the agreed multi-stage/pre-auth/Stop & Reset/live TTL plan plus production hardening; v3 holds the new tiers (Tier 4, 5, 6) after v2.
>
> Clarification: "tiers based on client" is Step 1.6, because a subscription entitlement must be durable and admin-provisioned. "Event ID collisions" and the other audit items are Step 1.7–1.9. The admin provisioning API is not a separate task from durable tiers — it is the write path for the same Step 1.6 work.

## 6. Future Planning

> This is the original product roadmap, kept for context only. **Section 5 is the active order of work.** The old Phase numbers are not the same as the Step numbers (for example, Phase 5 overlaps with Steps 2 and 3). Step 4 (new tiers) is a Section 5 item, not part of this original list, and is postponed until after v1.

*   **Phase 4:** Continue on the existing React + Vite app in `frontend/` (do not initialize a new frontend repository). Next UI work: client dashboard and marketing landing page, the `useBouncer` React SDK, and the God Mode split-screen demo (Phases 5–7).
*   **Phase 5:** Build the Client Dashboard (managing keys, event toggles, and metrics) and the Marketing Landing Page.
*   **Phase 6:** Build the `useBouncer` React SDK for easy client integration.
*   **Phase 7:** Set up the "God Mode" split-screen demo to showcase the real-time shuffle to prospective clients.
