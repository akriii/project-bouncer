# Bouncer Backend Reference

This guide explains the backend files, the API endpoints, and the technology choices in simple terms. It is written to understand the complex backend structure in simple words.

---

## 1. Tech Stack and Why We Chose It

| Technology | What it is used for | Why we chose it |
|---|---|---|
| **Python + FastAPI** | Main backend framework | Fast to build, async-friendly for many waiting users, built-in WebSocket support, automatic API docs at `/docs`, and request validation with Pydantic. |
| **Uvicorn** | Runs the FastAPI app | Lightweight ASGI server, works well with WebSockets, and reads Render's `$PORT` easily. |
| **Redis** (`redis.asyncio`) | Waiting queues, holding pools, sessions, rate limits, locks, pub/sub, temporary counters | Very fast in-memory operations. Atomic commands like `RPUSH`, `SADD`, and Lua scripts keep queue order and rate limits safe when multiple users or servers arrive at once. Data is temporary, which fits live waiting rooms. |
| **PostgreSQL via Supabase** | Durable data: clients, tiers, drops, encrypted secrets, audit log | Waiting room data can expire, but customer accounts and signing secrets must not disappear. Supabase gives managed Postgres, backups, and an IPv4 pooler that works from Docker and Render. |
| **SQLAlchemy 2 (async) + asyncpg + Alembic** | Database access and migrations | SQLAlchemy keeps database code clean and async. asyncpg is fast for Postgres. Alembic versions the database schema so deploys can update it safely. |
| **Pydantic** | Request validation and response shapes | Rejects bad input early with clear `422` errors and keeps endpoint code simple. |
| **PyJWT + cryptography** | Tokens and encrypted secrets | Used for store-owner/admin login tokens, visitor fast-pass tokens, entry tickets, and Tier 3 intent tokens. `cryptography` provides Fernet encryption for tenant secrets at rest and key derivation. |
| **Tenant-signed pre-auth assertions + Supabase Auth (optional)** | Visitor identity | The client backend signs a short-lived `pre_auth_assertion` with its Bouncer tenant secret, so any storefront identity system works (Option A). Supabase access tokens remain supported as an optional global provider. Bouncer stores no visitor PII. |
| **Docker** | Consistent runtime image | Same image runs locally and on Render. The image runs as a non-root user and binds to Render's `$PORT`. |
| **Render (Blueprint)** | Backend hosting + private Key Value | Simple Git-based deploys, automatic HTTPS/WebSocket support, health checks, pre-deploy migrations, and managed Redis-compatible storage. Lower cost and less maintenance than running EC2/ECS ourselves. |
| **Vercel** | Frontend hosting (later) | Easy static deployment for the React/Vite app; the frontend only needs `VITE_API_URL`. |
| **JSON logs + Prometheus `/metrics`** | Monitoring | Works with Render log drains and external monitoring without adding a heavy observability stack. |

---

## 2. Backend Files

### Root files

| File | What it does |
|---|---|
| `main.py` | Creates the FastAPI app. On startup it checks secrets, connects Redis/Postgres, builds the tenant and billing services, and starts background tasks (queue dispatcher, auto-start scheduler, billing lifecycle scheduler, WebSocket listener, session reconciler). Also adds CORS, error handlers, and routers. |
| `Dockerfile` | Builds the production backend image. Runs as the non-root `bouncer` user, exposes port `8000` by default, uses Render's `$PORT` when present, and checks `/health`. |
| `requirements.txt` | List of Python packages installed in the Docker image. |
| `.env.example` | Template for environment variables. Copy it to `.env` for local use. Never commit real `.env` files. |
| `.dockerignore` | Keeps `.env`, tests, caches, and other local files out of the Docker build context and image. |
| `alembic.ini` | Alembic configuration used to run database migrations. |
| `scripts/tenant_registry.py` | CLI tool for the durable registry: `migrate`, `seed-from-redis`, `rebuild-cache`, `create-client`, and `list`. |

### `core/` — shared building blocks

| File | What it does |
|---|---|
| `config.py` | Reads environment variables (secrets, Redis/DB URLs, Supabase Auth/Storage settings, Resend email settings, manual payment instructions, proxy settings). Also validates production secrets and normalizes `DATABASE_URL` to use `asyncpg`. |
| `schemas.py` | Pydantic request models for login, join, client configuration, admin operations, and manual billing (checkout details, payment approval/rejection, plan change, extension). Also validates client/event IDs, URLs, and normalized origins. |
| `plans.py` | Catalog of monthly plans (Digital Dam, Bot Shield, Fair Drop, Complete Protection) with MYR prices, USD estimates, included tiers, and the 30-day period / 3-day grace constants. |
| `origins.py` | Validates and canonicalizes `allowed_origins` as explicit origins only (`scheme://host[:port]`, no paths, queries, wildcards, or credentials). |
| `utils.py` | Small helpers: safe bool/float/int parsing and `normalize_database_url`. |
| `client_config.py` | Typed helpers to read a client's config: tenant secrets, suspension check, process rate, pre-auth window, auto-start flag, and live status. |
| `crypto.py` | Generates tenant secrets, encrypts/decrypts them with Fernet, creates key prefixes for display, and compares secrets safely. |
| `tiers.py` | Defines the subscription tiers (`tier1_queue`, `tier2_waf`, `tier3_lottery`) and resolves which tiers a client has. |
| `redis_keys.py` | The only place Redis key names are built. Validates `client_id` and `event_id` so keys cannot collide or be injected. |
| `redis_utils.py` | Decodes Redis hash data from bytes/strings into plain Python values. |
| `drops.py` | Picks a client's active drop and lists its event IDs. |
| `events.py` | Checks that a requested `event_id` belongs to the client and resolves the default event. |
| `tenant_projection.py` | Builds the Redis `config:{client_id}` projection from durable database data. |
| `jwt_keys.py` | Creates separate per-tenant/per-purpose signing keys using HKDF and encodes/decodes admin, client, and fast-pass JWTs. |
| `pre_auth.py` | Verifies client-signed `pre_auth_assertion` JWTs (HS256, tenant secret + rotation grace, audience/type/expiry checks). |
| `supabase_auth.py` | Optionally verifies Supabase visitor access tokens using JWKS (preferred) or a legacy HS256 secret. |
| `logging_config.py` | Sets up text logs locally and one-line JSON logs in production. |
| `observability.py` | Stores the request ID for each request and tracks simple Prometheus counters for HTTP traffic and tickets. |
| `time_utils.py` | Parses ISO-8601 or Unix timestamps into timezone-aware UTC datetimes. |

### `db/` — durable database layer

| File | What it does |
|---|---|
| `models.py` | SQLAlchemy tables: `clients`, `client_tiers`, `client_credentials`, `drops`, `audit_log`, and billing (`billing_subscriptions`, `billing_payments`, `billing_events`). |
| `session.py` | Creates the async SQLAlchemy engine. Handles connection pooling and automatically switches to `NullPool` + disabled statement cache for Supabase transaction pooler URLs (`:6543`). |
| `migrations/env.py` | Alembic's async migration runner. Reuses the app's database connection settings so pooler URLs work during migrations, and retries transient connection resets. |
| `migration_retry.py` | Bounded exponential-backoff retry wrapper for transient database connection errors during migrations. |
| `migrations/script.py.mako` | Template used by Alembic when generating new migration files. |
| `migrations/versions/0001_initial_tenant_registry.py` | Creates the initial registry tables. |
| `migrations/versions/0002_event_namespacing.py` | Adds event IDs to drops, token versioning, and updated unique keys. |
| `migrations/versions/0003_registry_rls_lockdown.py` | Enables Row Level Security with no public policies and revokes `anon`/`authenticated` access to registry tables. |
| `migrations/versions/0004_lock_down_alembic_version.py` | Enables RLS on `alembic_version` and revokes `anon`/`authenticated` access. |
| `migrations/versions/0005_manual_subscriptions.py` | Creates `billing_subscriptions`, `billing_payments`, and `billing_events`, with RLS enabled and public grants revoked. |

### `middleware/` — checks that run before endpoints

| File | What it does |
|---|---|
| `bot_protection.py` | Tier 2 WAF: blocks known bot user-agents, requires valid `Sec-Fetch-Mode`, resolves the real client IP behind trusted proxies (including Cloudflare's `CF-Connecting-IP` on Render), and rate-limits per client/IP using Redis. |
| `rate_limit.py` | Redis-backed fixed-window brute-force protection for admin, client, and visitor login endpoints. |
| `observability.py` | ASGI middleware that adds/returns request IDs, writes access logs, and records HTTP metrics. |

### `repositories/` — how tenant data is stored

| File | What it does |
|---|---|
| `base.py` | Shared repository interface and errors (`TenantNotFoundError`, `TenantExistsError`, etc.). |
| `postgres.py` | Real durable repository backed by PostgreSQL/Supabase. |
| `memory.py` | In-memory repository used by tests so they do not need a real database. |
| `redis_backend.py` | Legacy/demo repository that stores tenant config in Redis hashes when no database is configured. Not durable. |
| `billing_base.py` | Billing repository interface and shared errors (`BillingNotFoundError`, `BillingConflictError`). |
| `billing_postgres.py` | Durable Postgres/Supabase repository for subscriptions, payments, and billing events. |
| `billing_memory.py` | In-memory billing repository used by tests and the Redis-only demo fallback. |

### `routers/` — API endpoints

| File | What it does |
|---|---|
| `shopper_auth.py` | Visitor login and fast-pass issuance (`POST /login`). The file name is kept for compatibility; docs use "visitor". |
| `queue.py` | Main visitor entrance (`POST /join`), applying Tier 2 WAF, Tier 3 lottery/intent checks, and Tier 1 queue placement. |
| `waiting_room.py` | WebSocket endpoint that sends live queue positions, pings, and entry tickets. |
| `admin.py` | Admin-only platform management: login, metrics (including billing counters), client provisioning, tiers, secrets, audit, and Go-Live. |
| `admin_billing.py` | Admin billing endpoints: payment queue, payment proof download/signed URL, approve/reject, subscription detail, plan change, and manual extension. |
| `billing.py` | Public account billing endpoints authenticated by Supabase access token: plans, payment instructions, checkout, subscription status, payment proof upload, workspace creation, and payment history. |
| `client.py` | Store-owner dashboard endpoints: login, drop config, credentials, Go-Live, queue flush, metrics, subscription, payments, and renewal proof submission. Billing endpoints keep working for suspended tenants; normal dashboard login and endpoints stay blocked while suspended. |
| `ops.py` | Operational endpoints: `/health`, `/metrics`, and `/tickets/redeem`. |

### `services/` — background and business logic

| File | What it does |
|---|---|
| `tenant_service.py` | Main business-layer service: reads/writes durable clients, updates Redis cache/projection, rotates secrets, manages audit records, and seeds the demo client when in demo mode. |
| `tenant_context.py` | Gets or creates the request-scoped `TenantService` stored on the FastAPI app state. |
| `admission.py` | Replica-safe batch admission using a Redis Lua sliding window, so `process_rate` is shared across all backend replicas. Also releases window slots for undelivered sessions. |
| `worker.py` | Background dispatcher that checks every client/event queue in small ticks and releases visitors at the configured rate. Ticket delivery failures requeue the failed and remaining sessions in order; expired sessions are skipped. |
| `scheduler.py` | Computes drop stage (`Idle`, `Scheduled`, `Pre-Auth Open`, etc.) and automatically triggers Go-Live for scheduled drops when the start time arrives. |
| `holding_pool.py` | Atomic Redis Lua join for Tier 3 pre-drop holding pools: checks the live flag, adds the visitor to the pool, and writes the full session hash with TTL in one operation. |
| `shuffle.py` | Implements the Grand Shuffle for Tier 3: locks Go-Live, sets the live flag before draining, randomly shuffles and queues valid holding-pool members in batches, updates session lanes so the waiting room can reconnect, skips expired sessions, and resumes partially drained pools on retry. |
| `tickets.py` | Signs and publishes entry tickets with the tenant's secret, and redeems tickets exactly once using a Redis nonce (`jti`). Refuses sessions with missing tenant metadata. |
| `sessions.py` | Tracks active WebSocket sessions with heartbeat timestamps, refreshes session hash TTLs on live connections, and cleans up dead sessions in the background. |
| `connection_manager.py` | Manages live WebSocket connections and listens to Redis pub/sub so queue updates reach the right waiting rooms. |
| `heartbeat.py` | Writes worker liveness heartbeats to Redis so `/health` can report whether a dispatcher is running. |
| `billing.py` | Manual subscription lifecycle: checkout reservation, payment proof validation, admin approve/reject, one-time workspace creation, renewal approvals, plan changes, manual extensions, reminder/grace/suspension scheduler, and client/admin serializers. |
| `billing_context.py` | Gets or creates the request-scoped `BillingService` stored on the FastAPI app state. |
| `payment_storage.py` | Stores payment proof files in the private Supabase Storage bucket (or a gitignored local folder in demo mode) and returns signed URLs/bytes for admin review. |
| `email.py` | Sends billing emails through Resend (proof received, approval, rejection, reminders, grace, suspension, plan change, extension). Logs and skips delivery when Resend is not configured. |

> Each folder also has an `__init__.py` file. These are empty package markers that help Python import modules from that folder.

### `tests/` — automated checks

| File | What it covers |
|---|---|
| `conftest.py`, `support.py` | Shared test setup, fake Redis, and helper objects. |
| `test_auth.py` | Visitor login, pre-auth window, and fast-pass tenant isolation. |
| `test_queue.py` | `/join` behavior, lanes, tiers, and return URL checks. |
| `test_admin.py` | Admin login, metrics, and Go-Live endpoints. |
| `test_admin_provisioning.py` | Creating/updating clients, replacing tiers, rotating secrets, and reading audit logs. |
| `test_client.py` | Client dashboard login, config, flush, Go-Live, and metrics. |
| `test_security.py` | WAF checks, trusted proxy handling, token claims, and ticket signing. |
| `test_tiers.py` | Tier resolution and known tier validation. |
| `test_scheduler.py` | Drop stages and scheduled auto-start behavior. |
| `test_event_scoping.py` | Event-scoped keys, cross-tenant event rejection, active drop choice, and one-live-event rule. |
| `test_registry.py` | Tenant registry, repository behavior, encryption, and cache rebuild logic. |
| `test_ops.py` | Health checks, metrics output, request IDs, and single-use ticket redemption. |
| `test_supabase_auth.py` | Supabase token verification and `/login` behavior. |
| `test_db_session.py` | Pooler detection, connection pool settings, and database URL normalization. |
| `test_scaling.py` | Shared admission rate, session expiry, JWT key separation, revocation, and proxy trust. |
| `test_handoff_and_pre_auth.py` | Origin normalization/rejection, Grand Shuffle session lane transition, and client-signed pre-auth assertion exchange (including rotation grace). |
| `test_reliability_fixes.py` | Session TTL refresh and fail-closed metadata, worker batch requeue, atomic holding-pool join, Go-Live resume, and intent-token expiry/nonce TTL. |
| `test_integration_postgres.py` | Optional integration test against a real Postgres database; skipped unless `DATABASE_URL_TEST` is set. |
| `test_startup.py` | Lifespan port-binding behavior and `/health` starting state when dependencies hang. |
| `test_billing.py` | Plan catalog, checkout validation, proof upload, admin approval/rejection, one-time workspace creation, reminders, grace/suspension, renewals, plan change, and manual extension. |
| `load_test.py`, `stress_test.py` | Manual helper scripts for load/stress testing. |

### `sdk/` — storefront SDKs

| Path | What it provides |
|---|---|
| `sdk/python/` | Python server SDK: `sign_pre_auth_assertion`, `sign_intent_token`, `verify_entry_ticket`, `redeem_entry_ticket`, `exchange_pre_auth_assertion`, and `build_waiting_room_url`. |
| `sdk/node/` | Node.js server SDK with the same contract, using only `node:crypto` and built-in `fetch`. |
| `sdk/browser/` | Browser ES module: `startWaitingRoom`, `buildWaitingRoomUrl`, and optional `exchangePreAuthAssertion`. Never holds the tenant secret. |
| `sdk/README.md` | The signed handoff flow, usage examples, and SDK test commands. |

---

## 3. How the Backend Fits Together

The backend is split by responsibility, not by tier. This keeps shared code in one place: every tier uses the same queue, session, Redis, and tenant logic.

### 3.1 Request flow

```mermaid
flowchart TD
    A["Browser or client storefront"] --> B["Render edge + Cloudflare"]
    B --> C["main.py<br/>FastAPI app, CORS, error handlers"]
    C --> D["middleware/<br/>request ID, WAF, login rate limits"]
    D --> E["routers/<br/>/login, /join, WebSocket, /admin, /client, /ops"]
    E --> F["services/<br/>tenant logic, worker, shuffle, tickets, sessions"]
    F --> G["core/<br/>config, tiers, Redis keys, JWT keys, schemas"]
    F --> H["repositories/<br/>tenant data access"]
    H --> I["PostgreSQL / Supabase"]
    F --> J["Redis<br/>queues, pools, sessions, locks, pub/sub"]
    G --> J
    E --> K["Supabase Auth<br/>JWKS verification"]
```

### 3.2 File dependencies

```mermaid
flowchart LR
    subgraph Entry["Entry points"]
        main["main.py"]
        routers["routers/"]
    end
    subgraph Logic["Business logic"]
        services["services/"]
        middleware["middleware/"]
    end
    subgraph Shared["Shared rules"]
        core["core/"]
    end
    subgraph Data["Data access"]
        repos["repositories/"]
        db["db/"]
    end

    main --> routers
    main --> middleware
    routers --> services
    routers --> core
    services --> core
    services --> repos
    services --> db
    repos --> db
    middleware --> core
```

### 3.3 Reading order for new contributors

1. Start at `main.py` to see which routers and background tasks are connected.
2. Open the router for the endpoint you care about.
3. Follow the call into `services/` for the actual business logic.
4. Use `core/` for shared rules (config, tiers, Redis keys, tokens).
5. Use `repositories/` and `db/` only for durable data.
6. Remember that Redis is the fast, temporary path; Postgres/Supabase is the durable source of truth.

---

## 4. Tokens and Secrets

There are three trust directions in Bouncer:

- **Bouncer → client backend:** entry tickets. Bouncer signs, the client verifies.
- **Client backend → Bouncer:** pre-auth assertions and Tier 3 pre-cart intent tokens. The client signs with its tenant secret, Bouncer verifies.
- **Supabase → Bouncer (optional):** visitor identity. Supabase signs, Bouncer verifies when Supabase auth is configured.

### 4.1 Application secrets

| Secret | Created by | Used by | Protection / lifetime | Purpose |
|---|---|---|---|---|
| `SECRET_KEY` | Platform operator | `jwt_keys.py` | Environment variable; rotate by replacing it and restarting | Master key for Bouncer-issued JWTs. HKDF derives separate admin, client, and fast-pass keys from it. |
| `INTENT_SECRET_KEY` | Platform operator | Demo `default_client` only | Environment variable; demo/legacy fallback | Old shared intent key. Real tenants must use their own tenant `secret_key`. |
| `BOUNCER_ENCRYPTION_KEY` | Platform operator | `core/crypto.py` | Environment variable; back it up offline | Fernet key that encrypts tenant signing secrets at rest in Postgres. |
| Tenant `secret_key` | Bouncer admin at provisioning or rotation | Bouncer and the client backend | Encrypted in Postgres; old secret valid for 24 hours after rotation | Per-client HMAC key for pre-auth assertions, entry tickets, Tier 3 intent verification, and client dashboard login. |
| `ADMIN_PASSWORD` | Platform operator | `POST /admin/login` | Environment variable; change outside demo mode | Password for the platform admin account. |
| `METRICS_TOKEN` | Platform operator | `GET /metrics` | Optional bearer token | Protects the Prometheus metrics endpoint when it is internet-facing. |
| `REDIS_PASSWORD` | Platform operator / Compose | Redis container and `REDIS_URL` | Environment variable / Compose config | Password for Redis when it requires authentication. |
| `SUPABASE_JWT_SECRET` | Supabase project (legacy) | `core/supabase_auth.py` | Environment variable; legacy HS256 projects only | Verifies Supabase visitor tokens for older projects. New projects use JWKS instead. |
| `SUPABASE_SERVICE_ROLE_KEY` | Supabase project | `services/payment_storage.py` | Backend-only environment variable; never expose to browsers | Uploads and reads private payment proof files in Supabase Storage. |
| `RESEND_API_KEY` | Resend | `services/email.py` | Backend-only environment variable | Sends billing lifecycle and review emails. Without it, emails are logged and skipped. |
| `EMAIL_FROM` / `EMAIL_REPLY_TO` | Platform operator | `services/email.py` | Environment variable | Sender and optional reply-to address for billing emails. |
| `PUBLIC_APP_URL` | Platform operator | `services/email.py` | Environment variable | Frontend base URL used in email links (checkout, onboarding, subscription). |
| Payment instruction vars (`PAYMENT_DUITNOW_*`, `PAYMENT_BANK_*`, `PAYMENT_SUPPORT_EMAIL`) | Platform operator | `services/billing.py` | Environment variables | Manual DuitNow QR/bank transfer instructions returned by billing APIs and shown in checkout/dashboard. |

### 4.2 Tokens

| Token | Created by | Verified / used by | Signed with | Lifetime | Purpose |
|---|---|---|---|---|---|
| Admin JWT | `POST /admin/login` | Admin endpoints | HKDF-derived admin key from `SECRET_KEY` | 2 hours | Platform operator session. |
| Client dashboard JWT | `POST /client/login` | Client dashboard endpoints | HKDF-derived per-tenant key + `token_version` | 24 hours | Store-owner session. Bumping `token_version` revokes it. |
| Visitor fast-pass JWT | `POST /login` | `POST /join` | HKDF-derived per-tenant fast-pass key | 48 hours | Proves a visitor already authenticated; bound to one `client_id`. |
| Pre-auth assertion JWT | The client's backend (SDK helper) | Bouncer `POST /login` | Tenant `secret_key` | Short-lived (SDK default 300s); `aud="bouncer:pre-auth"`, `type="pre_auth_assertion"` | Proves the visitor authenticated at the storefront using any identity system. Exchanged for a fast-pass token. |
| Pre-cart intent JWT | The client's backend (SDK helper) | Bouncer `/join` (Tier 3 only) | Tenant `secret_key` | Required `exp`, max 15 minutes (900s) from server time | Proves the request came from the client's trusted flow. Requires a single-use `jti`; its Redis nonce lives until the token expires. |
| Entry ticket JWT | Bouncer worker or direct-admit path | Client checkout or `POST /tickets/redeem` | Tenant `secret_key` | 5 minutes | Proof that the visitor cleared the queue and may proceed. Contains a single-use `jti`. |
| Supabase access token (optional) | Supabase Auth | Bouncer `POST /login` | Supabase JWKS (preferred) or legacy HS256 secret | Supabase session | Alternative visitor identity provider. Bouncer reads the `sub` and optional email, and stores no visitor PII. |
| Ticket redemption nonce (`jti`) | Bouncer redemption | Redis `SET NX` | Redis key, not a JWT | Until the ticket expires | Replay defence: the same ticket can only be redeemed once. |

### 4.3 Rules to remember

- `SECRET_KEY` is **not** the tenant secret. It protects Bouncer's own dashboard and fast-pass tokens.
- Tenant secrets are **encrypted, not hashed**, because Bouncer must recover them to sign and verify tokens.
- A tenant secret is per client. One client cannot use its secret to act as another client.
- `token_version` revokes all dashboard tokens for exactly one tenant without changing the global `SECRET_KEY`.
- Intent tokens and entry tickets both use `jti` to prevent replay. Reusing one returns `403` or `409`.
- Pre-auth assertions are verified with the tenant's current secret and the 24-hour rotation grace secret. `client_id`, audience, type, subject, and expiry are all enforced.
- The waiting-room handoff accepts `pre_auth_assertion` (exchanged at `/login` inside the waiting room), `pre_auth_token`/legacy `token` (an already-exchanged fast pass), and `intent_token` (sent as `X-Intent-Token`). The waiting room strips these parameters from the URL with `history.replaceState`.
- `allowed_origins` entries must be origins only (`scheme://host[:port]`). `redirect_url` may include a path. Origins with paths, queries, fragments, credentials, or wildcards are rejected with `422`.
- The env var `BOUNCER_REQUIRE_SHOPPER_AUTH` keeps its historical name for compatibility. Client-signed pre-auth assertions work without any global identity provider; Supabase configuration is optional.

---

## 5. Glossary

| Term | Meaning in Bouncer |
|---|---|
| **Tenant** | One isolated Bouncer customer account. In code this is the `client_id`. |
| **Client** | The business customer using Bouncer (store owner, event organizer, etc.). In most code, client and tenant mean the same account. |
| **Visitor** | The end user waiting in the queue or joining a drop. This replaces the older word "shopper" in docs. |
| **Admin** | The Bouncer platform operator, not a tenant. |
| **Drop / event** | One campaign belonging to a tenant, identified by `event_id`. A tenant can have multiple drops. |
| **Lane** | A queue path: `auth_queue` (normal), `fast_lane` (pre-authenticated), or `holding_pool` (pre-drop lottery). |
| **Holding pool** | An unordered Redis set used by Tier 3 before Go-Live. It removes the advantage of arriving first. |
| **Session** | A temporary Redis record for one visitor's queue attempt. |
| **Entry ticket** | A short-lived signed JWT proving the visitor may proceed to checkout. |
| **Intent token** | A client-signed JWT proving a Tier 3 request is legitimate. |
| **Pre-auth assertion** | A short-lived tenant-signed JWT proving the visitor authenticated at the client's storefront. Exchanged at `/login` for a fast pass. |
| **Handoff** | The signed waiting-room URL parameters (assertion/fast pass, Tier 3 intent, event, return URL) that connect a storefront to Bouncer. |
| **Tier** | A subscription feature set: Tier 1 queue, Tier 2 WAF, Tier 3 intent/lottery. Tiers are additive. |
| **Plan** | A monthly commercial package (Digital Dam RM59, Bot Shield RM79, Fair Drop RM99, Complete Protection RM189) that maps to a tier combination. |
| **Subscription** | The durable billing record linking a Supabase account to a plan and (after workspace creation) a tenant `client_id`. Statuses: `pending_payment`, `pending_review`, `approved`, `active`, `grace`, `suspended`, `rejected`. |
| **Payment proof** | An uploaded receipt image/PDF submitted by the account for manual admin review. Stored privately, never exposed publicly. |
| **Grace period** | Three extra days after `current_period_end` before the subscription is suspended automatically. Reminder emails are sent 3 days and 1 day before period end. |
| **Workspace** | The tenant created from an approved subscription when the account clicks **Create workspace**. The plaintext secret is returned only once. |

---

## 6. API Endpoints

Base URL: `http://localhost:8000` locally, or `https://<your-service>.onrender.com` on Render. Replace `$API` and `$TOKEN` in the examples.

Common status codes: `200/201` success, `400` bad request, `401` not logged in, `403` forbidden/suspended/bot, `404` not found, `409` conflict, `422` validation error, `429` rate limited, `503` dependency/config problem.

### Visitor, Queue, and Operations

| Method & Path | What it does | How to use it |
|---|---|---|
| `GET /health` | Checks Redis, Postgres, and worker heartbeat. Returns `503` if Redis/Postgres is down. | `curl $API/health` (used by Render health checks) |
| `GET /metrics` | Returns Prometheus metrics text. | `curl $API/metrics` or add `-H "Authorization: Bearer $METRICS_TOKEN"` if `METRICS_TOKEN` is set. |
| `POST /login` | Verifies a visitor and returns a tenant-bound fast-pass token. Preferred credential is a client-signed `pre_auth_assertion` JWT (or optionally a Supabase access token) as `Authorization: Bearer`. The assertion may name `client_id`; the body is optional. In demo mode only, `student_id`/`password` in the body are accepted. Also enforces the pre-auth window for Tier 1 clients. | `curl -X POST $API/login -H "Authorization: Bearer <assertion_or_supabase_token>" -H "Content-Type: application/json" -d '{"client_id":"org_shop"}'` |
| `POST /join` | Main queue entrance. Checks client/tier config, validates `return_to` against the exact origin allow-list, runs Tier 2 WAF, checks Tier 3 intent token, and places the user in the holding pool, a queue lane, or sends a direct ticket. | Body: `{"client_id":"org_shop","return_to":"https://shop.example/checkout","event_id":"default"}`. Optional headers: `Authorization: Bearer <fast_pass>` and `X-Intent-Token: <intent_jwt>`. Tier 2 clients need browser headers (`User-Agent`, `Sec-Fetch-Mode`). Response includes `session_id` and `lane`. |
| `WS /ws/waiting-room/{lane}/{session_id}` | Opens the live waiting room socket. Sends initial position, pings every 25 seconds, and sends the entry ticket message when it is the visitor's turn. | In JavaScript: `new WebSocket("wss://<api-host>/ws/waiting-room/" + lane + "/" + session_id)` after `/join` succeeds. |
| `POST /tickets/redeem` | Verifies an entry ticket and marks it as used exactly once. Replays return `409`. | `curl -X POST $API/tickets/redeem -H "Authorization: Bearer <entry_ticket>"` or send `{"ticket":"<entry_ticket>"}` in the JSON body. |

#### Signed waiting-room handoff

A storefront redirects the visitor to the waiting room with query parameters:

| Parameter | Meaning |
|---|---|
| `client_id` | Public tenant identifier. |
| `event_id` | Optional drop identifier (defaults to the tenant's active drop). |
| `return_to` | Optional checkout URL; its origin must match `allowed_origins`. |
| `pre_auth_assertion` | Recommended: short-lived tenant-signed assertion. The waiting room exchanges it at `POST /login` for a fast pass. |
| `pre_auth_token` (or legacy `token`) | An already-exchanged fast-pass JWT, sent as `Authorization: Bearer`. |
| `intent_token` | Tier 3 only: signed `pre_cart_intent` JWT, sent as `X-Intent-Token`. |

The waiting room strips these secret parameters from the address bar immediately, exchanges the assertion if needed, calls `/join`, and reconnects its WebSocket to `auth_queue` when Tier 3 Go-Live announces the lane transition. The `sdk/` helpers build this URL/handoff for you; see `sdk/README.md`.

### Public Billing Endpoints (`/billing`)

Account billing requires a Supabase access token (`Authorization: Bearer <supabase_access_token>`). Preview mode in the frontend is local-only and never calls these endpoints.

| Method & Path | What it does | How to use it |
|---|---|---|
| `GET /billing/plans` | Lists monthly plans, MYR prices, USD estimates, period days, and grace days. | `curl $API/billing/plans` |
| `GET /billing/payment-instructions` | Returns manual DuitNow QR/bank transfer instructions and support email. | `curl $API/billing/payment-instructions` |
| `POST /billing/checkout` | Creates or updates the account's pending subscription with plan and client details. Reserves `client_id` while pending/approved. | Body: `{"plan_id":"tier1","details":{"organization_name":"Store","client_id":"org_store","contact_name":"Owner","phone":"+60...","website":"https://store.example","redirect_url":"https://store.example/checkout","allowed_origins":"https://store.example","auto_start":false,"process_rate":30,"pre_auth_window_hours":24}}` |
| `GET /billing/subscription` | Returns the account's subscription, payments, payment instructions, and `pending_payment` flag. Optional `?subscription_id=...`. | `curl $API/billing/subscription -H "Authorization: Bearer <supabase_token>"` |
| `POST /billing/subscription/{subscription_id}/payment-proof` | Uploads a proof file (`proof_file`, PDF/PNG/JPEG/WebP up to 5 MB) plus `method` (`duitnow_qr`/`bank_transfer`), `reference`, and `notes`. Moves a new subscription to `pending_review`; for active/grace/suspended subscriptions creates a pending renewal payment. | Multipart form upload with Supabase bearer token. |
| `POST /billing/subscription/{subscription_id}/create-workspace` | Creates the tenant after admin approval, returns the one-time plaintext `secret_key`, and activates the subscription for 30 days. Refused before approval or on a second call. | `curl -X POST $API/billing/subscription/<id>/create-workspace -H "Authorization: Bearer <supabase_token>"` |
| `GET /billing/subscription/{subscription_id}/payments` | Lists payment history for one subscription owned by the account. | `curl $API/billing/subscription/<id>/payments -H "Authorization: Bearer <supabase_token>"` |

### Admin Endpoints (`/admin`)

Log in first at `POST /admin/login`, then send `Authorization: Bearer <admin_token>` on every other admin endpoint.

| Method & Path | What it does | How to use it |
|---|---|---|
| `POST /admin/login` | Logs in the platform admin using `ADMIN_USERNAME` and `ADMIN_PASSWORD`. Returns an admin JWT. | `curl -X POST $API/admin/login -H "Content-Type: application/json" -d '{"username":"admin","password":"<password>"}'` |
| `GET /admin/metrics` | Platform overview: total/suspended clients, tier counts, live drops, and active sessions. | `curl $API/admin/metrics -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/clients` | Lists all clients with tiers, drop status (`Idle`/`Scheduled`/`Live`), active users, queue count, and holding pool count. | `curl $API/admin/clients -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `POST /admin/clients` | Creates a new client with tiers, optional secret, and a default drop. Returns the new client (and secret once). | Body example: `{"client_id":"org_shop","name":"My Shop","tiers":["tier1_queue","tier2_waf"]}`. Use `-X POST` with admin token. |
| `GET /admin/clients/{client_id}` | Gets one client's full detail. | `curl $API/admin/clients/org_shop -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `PATCH /admin/clients/{client_id}` | Renames a client or changes its status (`active`/`suspended`). | Body: `{"name":"New Name"}` or `{"status":"suspended"}`. Use `-X PATCH` with admin token. |
| `PUT /admin/clients/{client_id}/tiers` | Replaces the client's subscribed tiers. | Body: `{"tiers":["tier1_queue","tier3_lottery"]}`. Use `-X PUT` with admin token. |
| `POST /admin/clients/{client_id}/rotate-secret` | Generates a new tenant signing secret. The old secret stays valid for 24 hours for in-flight intent tokens. | `curl -X POST $API/admin/clients/org_shop/rotate-secret -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `POST /admin/clients/{client_id}/revoke-sessions` | Forces all dashboard tokens for that client to stop working. | `curl -X POST $API/admin/clients/org_shop/revoke-sessions -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/clients/{client_id}/audit` | Lists recent audit log entries for a client. Optional `limit` from 1 to 200 (default 50). | `curl "$API/admin/clients/org_shop/audit?limit=20" -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `POST /admin/clients/{client_id}/go-live` | Runs the Grand Shuffle / Go-Live for the client's active event (or `?event_id=...`). | `curl -X POST "$API/admin/clients/org_shop/go-live?event_id=default" -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `POST /admin/clients/{client_id}/events/{event_id}/go-live` | Same Grand Shuffle, with the event written in the path. | `curl -X POST $API/admin/clients/org_shop/events/default/go-live -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/payments` | Lists manual payment submissions with status counts. Optional `?status=pending_review|approved|rejected`. | `curl "$API/admin/payments?status=pending_review" -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/payments/{payment_id}/proof` | Streams the uploaded proof bytes for admin preview/download (`inline`, `no-store`). | `curl $API/admin/payments/<payment_id>/proof -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/payments/{payment_id}/proof-url` | Returns a short-lived signed proof URL when Supabase Storage is configured. | `curl $API/admin/payments/<payment_id>/proof-url -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `POST /admin/payments/{payment_id}/approve` | Marks a pending payment approved. First payment moves the subscription to `approved`; renewal extends the period by 30 days, reactivates the tenant, and clears reminder flags. Optional `{"notes":"..."}`. | `curl -X POST $API/admin/payments/<payment_id>/approve -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"notes":"Verified"}'` |
| `POST /admin/payments/{payment_id}/reject` | Rejects a pending payment with a required `reason` and emails the account. Renewal rejection leaves the current subscription status unchanged. | `curl -X POST $API/admin/payments/<payment_id>/reject -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"reason":"Amount mismatch"}'` |
| `GET /admin/subscriptions` | Lists all billing subscriptions with organization/account/status/plan data. | `curl $API/admin/subscriptions -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `GET /admin/subscriptions/{subscription_id}` | Returns one subscription with details, payments, billing events, and linked client/workspace. | `curl $API/admin/subscriptions/<id> -H "Authorization: Bearer $ADMIN_TOKEN"` |
| `PATCH /admin/subscriptions/{subscription_id}/plan` | Changes the subscription plan, updates linked tenant tiers, price, and emails the account. | Body: `{"plan_id":"complete"}`. Use `-X PATCH` with admin token. |
| `POST /admin/subscriptions/{subscription_id}/extend` | Manually extends the subscription period (default 30 days from `max(now, current_period_end)`), reactivates suspended clients, and records an event. | `curl -X POST $API/admin/subscriptions/<id>/extend -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"days":30}'` |

### Client Dashboard Endpoints (`/client`)

Log in with the client's `client_id` and `secret_key` first, then send `Authorization: Bearer <client_token>` on every other client endpoint.

| Method & Path | What it does | How to use it |
|---|---|---|
| `POST /client/login` | Logs in a store owner with `client_id` and `secret_key`. Returns a tenant-bound client JWT. | `curl -X POST $API/client/login -H "Content-Type: application/json" -d '{"client_id":"org_shop","secret_key":"<secret>"}'` |
| `GET /client/config` | Returns the client's drop config: display `name`, redirect URL, allowed origins, start time, auto-start, process rate, pre-auth window, tiers, live status, and drop stage. | `curl $API/client/config -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `PUT /client/config` | Updates drop settings. Fields: `event_id` (optional), `redirect_url`, `allowed_origins` (origins only, normalized), `start_time`, `auto_start`, `process_rate`, `pre_auth_window_hours`. Rejects malformed values with `422`. | `curl -X PUT $API/client/config -H "Authorization: Bearer $CLIENT_TOKEN" -H "Content-Type: application/json" -d '{"process_rate":50,"auto_start":true,"allowed_origins":"https://shop.example"}'` |
| `GET /client/credentials` | Shows the current signing secret, its prefix, and rotation dates so the owner can copy it for SDK setup. | `curl $API/client/credentials -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `POST /client/go-live` | Starts the client's own drop (Grand Shuffle for Tier 3) for the active or given event. | `curl -X POST "$API/client/go-live?event_id=default" -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `POST /client/flush/{lane}` | Clears only this client's own queue or holding pool. Valid lanes: `auth_queue`, `fast_lane`, `holding_pool`. | `curl -X POST "$API/client/flush/auth_queue?event_id=default" -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `GET /client/metrics` | Live drop metrics: holding pool count, auth queue, fast lane, rejected bots, admitted users, active sessions, live status, and drop stage. | `curl $API/client/metrics -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `GET /client/subscription` | Returns the client's subscription, plan, current period, grace deadline, days remaining, pending payment flag, payment instructions, and linked payments. Works for suspended tenants with a valid client token. | `curl $API/client/subscription -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `GET /client/payments` | Lists payment history for the client's subscription. Works for suspended tenants with a valid client token. | `curl $API/client/payments -H "Authorization: Bearer $CLIENT_TOKEN"` |
| `POST /client/subscription/payments` | Submits a renewal payment proof for the client's subscription (`method`, `reference`, `notes`, `proof_file`). Works for active, grace, and suspended tenants with a valid client token. | Multipart form upload with client bearer token. |
