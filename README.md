# 🛡️ Project Bouncer 

**Project Bouncer** is a high-performance, multi-tenant virtual waiting room engineered to protect high-demand drops (concert tickets, limited sneaker releases, flash sales) from scalper bots, thundering herds, and downstream server crashes.

Acting as a digital dam, Bouncer intercepts raw traffic spikes, filters out automated scrapers, mathematically neutralizes time-based scalper camping via cryptographic holding pools, and admits legitimate users to checkout in a steady, database-safe stream.

---

## ⚡ The 3 Security & Routing Tiers

Bouncer routes inbound traffic dynamically based on each client's subscription tier:

```
                      ┌────────────────────────────────────────┐
                      │          Inbound Traffic (/join)       │
                      └───────────────────┬────────────────────┘
                                          │
                        [Tenant Lookup: config:{client_id}]
                                          │
                 ┌────────────────────────┴────────────────────────┐
                 ▼                                                 ▼
        [Tier 2 WAF Enabled?]                             [Tier 2 Disabled]
         ├── Bot signature check (User-Agent)                      │
         ├── Browser context validation (Sec-Fetch-Mode)           │
         └── Trusted-proxy-aware IP rate limit                     │
                 │                                                 │
                 └────────────────────────┬────────────────────────┘
                                          │
                 ┌────────────────────────┴────────────────────────┐
                 ▼                                                 ▼
        [Tier 3 Lottery Enabled?]                         [Tier 1 Standard FIFO]
         ├── Cryptographic Intent Token (JWT)                      │
         ├── Single-use nonce (jti) replay defense                 │
         └── Event Active check:                                   │
              ├── NOT LIVE: ──► [Holding Pool (Unordered Set)]     │
              └── LIVE:     ──► [Active Queue (FIFO)] ◄────────────┘
                                          │
                                 [Worker Batch Pop]
                                          │
                     [Signs Entry Ticket with Tenant's Secret]
                                          │
                       [WebSocket Broadcast / Redirect]
```

### 1. Tier 1: High-Concurrency Core (The Digital Dam)
* **Dual-Lane Routing:** Separates standard attendees (`auth_queue`) from users with pre-authenticated sessions (`fast_lane`).
* **Real-Time WebSockets:** Live bidirectional connection pushing real-time queue position decrements and estimated wait times.
* **Controlled Batch Draining:** Asynchronous background workers continuously pop queues and issue short-lived, signed JWT entry tickets.

### 2. Tier 2: Anti-Bot WAF (The Shield)
* **Header & Scraper Detection:** Blocks known headless crawlers (`python-requests`, `aiohttp`, `curl`, `puppeteer`, etc.) and enforces valid browser contexts via `Sec-Fetch-Mode`.
* **Trusted-Proxy Rate Limiting:** Verifies upstream proxies before inspecting `X-Real-IP` to prevent IP spoofing, using atomic Redis pipelines to enforce strict sliding-window request limits.

### 3. Tier 3: Intent & Lottery (The Scalper Killer)
* **Cryptographic Pre-Cart Intent:** Requires an `X-Intent-Token` signed by the client's private backend, verifying identity and drop target before queue admission.
* **Single-Use Nonce Defense:** Enforces unique token IDs (`jti`) in Redis to eliminate token reuse and replay attacks.
* **The Holding Pool:** Users arriving before drop time are placed in an unordered Redis Set (`lottery_pool:{client_id}:{event_id}`).
* **The Grand Shuffle:** When an administrator triggers the Go-Live API, Bouncer scrambles the holding pool randomly and flushes all waiting users into the active queue simultaneously, completely eliminating the millisecond advantage of early camping bots.

---


## 🛠️ Tech Stack

* **Backend:** Python 3.13, FastAPI, Redis (`redis.asyncio`), PyJWT, Uvicorn, WebSockets.
* **Frontend:** React 19, Vite, Tailwind CSS v4, Oxlint.
* **Infrastructure:** Docker, Docker Compose, Nginx (load balancing 3 backend replicas with WebSocket upgrade support).

---

## 🚀 Getting Started

### 1. Prerequisites
* [Docker Desktop](https://www.docker.com/products/docker-desktop/) (with Docker Compose)
* Git

### 2. Configure Environment Variables
In the `backend/` directory, verify or create your `.env` file:

```env
# backend/.env
REDIS_URL=redis://:bouncer_local_redis_change_me@redis:6379/0
# Supabase Postgres. Use the Session pooler string from
# Supabase -> Connect (IPv4, so it works from Docker and Render).
# The transaction pooler (:6543) also works; db/session.py adapts automatically.
DATABASE_URL=postgresql+asyncpg://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?ssl=require
SECRET_KEY=super_secret_jwt_key_bouncer_2026
INTENT_SECRET_KEY=bouncer-shared-intent-secret-key-2026

# Encrypts tenant signing secrets at rest. Generate with:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
BOUNCER_ENCRYPTION_KEY=

# Admin Dashboard Credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=secure_admin_password_2026

# Local demo shortcuts: default_client, dev users, and Redis-only tenant
# storage when DATABASE_URL is unset. Must be false in production.
BOUNCER_DEMO_MODE=true

# development | staging | production. Production defaults to JSON logs.
BOUNCER_ENV=development

# CIDRs allowed to send X-Forwarded-For / X-Real-IP. Defaults to loopback.
# Add your load balancer range (Render) or the compose subnet.
TRUSTED_PROXY_CIDRS=127.0.0.1/32,::1/128,172.16.0.0/12
# Render/Cloudflare overwrites this header with the real client IP. Leave empty locally.
PLATFORM_CLIENT_IP_HEADER=

# Real visitor identity. Preferred (Option A): the client backend signs a
# short-lived pre_auth_assertion with its tenant secret (see sdk/). Optional
# backward-compatible Supabase Auth path: SUPABASE_URL enables JWKS (legacy
# projects can use SUPABASE_JWT_SECRET). Demo mode falls back to test_user/pwd.
SUPABASE_URL=
SUPABASE_JWT_SECRET=

# Step 5 manual billing (see docs/OPERATIONS.md section 15)
# Supabase service role key for the private payment proof bucket (backend only).
SUPABASE_SERVICE_ROLE_KEY=
# Resend billing emails (logged/skipped when blank).
RESEND_API_KEY=
EMAIL_FROM=Bouncer <billing@example.com>
PUBLIC_APP_URL=http://localhost:5174
# Manual payment instructions shown on checkout and dashboards.
PAYMENT_DUITNOW_QR_URL=
PAYMENT_DUITNOW_ID=
PAYMENT_BANK_NAME=
PAYMENT_BANK_ACCOUNT_NAME=
PAYMENT_BANK_ACCOUNT_NUMBER=
PAYMENT_SUPPORT_EMAIL=
```

`DATABASE_URL` in `backend/.env` is the single source of truth for which database
Docker uses — the app and the one-shot `migrate` job both read it. No Compose file
hardcodes a database host. `docker-compose.yml` is production-shaped;
`docker-compose.override.yml` is loaded automatically for local development and
adds published ports, hot reload and a single backend replica.

Apply the schema (also runs automatically as the `migrate` service on every
`docker compose up`):

```powershell
cd backend
python scripts/tenant_registry.py migrate
```

In the `frontend/` directory, set the backend API endpoint:

```env
# frontend/.env (local development)
VITE_API_URL=http://localhost:8000
```

For the Vercel deployment set `VITE_API_URL` to the Render backend URL
(`https://<your-service>.onrender.com`) in Vercel's environment variables, and
add the Vercel origin to `CORS_ORIGINS` on Render.

### 3. Build & Run the Cluster
From the root repository directory:

```bash
docker-compose up --build
```

The stack initializes:
* **Nginx Reverse Proxy:** `http://localhost:8000` (load balancing 3 backend instances)
* **Frontend UI:** `http://localhost:5174`
* **Redis Engine:** `localhost:6379`
* **Postgres:** Supabase via `DATABASE_URL` in `backend/.env` (durable tenant registry; the `migrate` service applies Alembic migrations before the backend starts)

### 4. Provision a Client (Durable Registry)

Postgres/Supabase is the source of truth for clients, tiers, secrets and drop
configuration. `config:{client_id}` is only a Redis projection.

```bash
# From backend/, against a reachable DATABASE_URL:
python scripts/tenant_registry.py create-client \
  --client-id org_flash_tix \
  --name "Flash Tix" \
  --tiers tier1_queue,tier3_lottery \
  --redirect-url https://flash.example/checkout \
  --process-rate 50

# Or via the admin API:
curl -X POST http://localhost:8000/admin/clients \
  -H "Authorization: Bearer <admin_jwt>" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"org_flash_tix","name":"Flash Tix","tiers":["tier1_queue"]}'
```

Operational tooling (run from `backend/`):

| Command | Purpose |
|---|---|
| `python scripts/tenant_registry.py migrate` | Apply Alembic migrations |
| `python scripts/tenant_registry.py seed-from-redis` | Copy legacy Redis tenants into Postgres |
| `python scripts/tenant_registry.py rebuild-cache` | Rebuild `config:*` and `registered_clients` from Postgres after a Redis flush |
| `python scripts/tenant_registry.py list` | List provisioned clients |

Tenant signing secrets are Fernet-encrypted at rest. Rotation keeps the previous
secret valid for 24 hours so in-flight intent tokens are not rejected mid-drop.

### 5. Manual Subscriptions & Onboarding (Step 5)

Public signup and checkout use Supabase Auth when `VITE_SUPABASE_URL` and
`VITE_SUPABASE_ANON_KEY` are configured in `frontend/.env`; otherwise they run
in clearly labeled local preview mode and cannot create real subscriptions.

Real flow: pick a monthly plan → save organization and drop details → pay via
DuitNow QR or bank transfer and upload a proof file → admin approves the payment
in `/admin` → click **Create workspace** to provision the tenant and reveal the
plaintext secret once → subscription is active for 30 days with a 3-day grace
period. Configure proof storage, Resend, and manual payment details per
`docs/OPERATIONS.md` §15, and apply migration `0005_manual_subscriptions` before
deploying billing code.

---

## 🎮 How to Test

### 1. Normal Queue Flow (Tier 1)
1. Open your browser and navigate to `http://localhost:5174/waiting-room?client_id=<your_client_id>`. The public marketing site lives at `http://localhost:5174/`. Legacy `/?client_id=...` links still open the waiting room.
2. You are assigned to the **Auth Queue** and given a live queue position.
3. The queue counter decrements in real time as background workers drain the line.
4. Upon reaching the front, you are granted a signed entry ticket and safely redirected to the verified return URL.

### 2. Fast Pass Priority Flow
1. **Recommended (client-signed assertion):** your storefront backend signs a short-lived `pre_auth_assertion` with your tenant secret using the Python or Node SDK (`sdk/`). Redirect to the waiting room with `/waiting-room?client_id=...&pre_auth_assertion=<JWT>` (and `intent_token=<JWT>` for Tier 3) or use the browser SDK's `startWaitingRoom(...)`. The waiting room strips tokens from the URL and exchanges the assertion at `POST /login` for a tenant-bound fast-pass JWT.
2. **Server-side exchange (optional):** call `POST /login` with `Authorization: Bearer <assertion>` plus `{"client_id":"org_flash_tix"}` and pass the returned `access_token` as `?pre_auth_token=<JWT>` (legacy `?token=` still works).
3. **Optional Supabase path:** if Supabase Auth is configured, a Supabase access token is also accepted at `POST /login`.
4. **Local demo:** call `POST /login` with `{"student_id":"test_user","password":"pwd","client_id":"org_flash_tix"}` (only works while `BOUNCER_DEMO_MODE=true`).
5. You will be placed in the **Fast Queue** and cleared ahead of the standard queue.

> **Allowed origins rule:** `allowed_origins` must contain origins only, e.g.
> `https://store.example` (no path). `redirect_url` may include a path, e.g.
> `https://store.example/checkout`. The API rejects origins containing paths,
> queries, fragments, credentials, or wildcards with `422`.

### 3. Tier 3 Holding Pool & Grand Shuffle
1. Provision a client with Tier 1 + Tier 3 (see "Provision a Client" above) so it gets a tenant `secret_key`.
2. Users join with an `X-Intent-Token` signed by the client's backend and enter the **Holding Pool (Pending Lottery)**.
3. Open the **Admin Dashboard** at `http://localhost:5174/admin` and log in (`admin` / `secure_admin_password_2026`).
4. Enter the tenant `client_id` and `event_id` under the **Tier 3 Grand Shuffle** panel and click **Trigger Grand Shuffle** (or `POST /admin/clients/{client_id}/events/{event_id}/go-live`).
5. All holding pool members are randomized and piped into the live queue with instant WebSocket broadcast notifications.

> **Step 1.7 upgrade note:** queues, holding pools and live flags are now scoped as
> `{client_id}:{event_id}` (`queue:{client}:{event}:{lane}`, `lottery_pool:{client}:{event}`,
> `event_active:{client}:{event}`, `metrics:{client}:{event}:*`). Legacy unscoped keys are
> orphaned, so flush Redis and run `python scripts/tenant_registry.py rebuild-cache` once
> after upgrading. A tenant may have many drops, but only **one live event at a time**;
> a second Go-Live returns `already_live`.

> **Step 1.8c upgrade note:** dashboard JWTs are now signed with per-tenant derived keys
> and carry a `token_version`. Every existing admin/client token is invalidated on deploy
> (log in again). `POST /admin/clients/{client_id}/revoke-sessions` force-logs-out one tenant.

> **Step 1.9 upgrade note:** entry tickets now carry a `jti` and are redeemable exactly
> once via `POST /tickets/redeem`. Infrastructure moved to `render.yaml` +
> `docker-compose.override.yml`, migration `0003` enables RLS with zero policies on the
> registry tables, and `/health` now reports Redis/Postgres latency plus dispatcher
> liveness. See **[docs/OPERATIONS.md](docs/OPERATIONS.md)** for the production runbook.

> **Step 1.10 / Option A upgrade note:** outside demo mode, `POST /login` accepts
> a client-signed `pre_auth_assertion` (recommended) or a Supabase access token when
> Supabase is configured. `DEV_USERS` (`test_user` / `pwd`) only exist with
> `BOUNCER_DEMO_MODE=true`. Bouncer stores no visitor PII — only the opaque `sub`
> flows into queue sessions and entry tickets. See `sdk/README.md` for the signed
> handoff flow and helper SDKs.

### 4. Operational endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Redis + Postgres latency, dispatcher replica count, build version. `503` when a dependency is down. |
| `GET /metrics` | Prometheus text. Set `METRICS_TOKEN` to require a Bearer token. |
| `POST /tickets/redeem` | Verify and consume an entry ticket exactly once (`Bearer <entry_ticket>`). Replays return `409`. |

Every response carries an `X-Request-ID`; production logs are one JSON object per line
including `request_id`, `method`, `path`, `status`, `duration_ms` and `client_ip`.

---

## 🧪 Automated Testing & Verification

### Security & Route Unit Tests
Run the full database-free suite (redirect validation, bot signature blocks, trusted proxy evaluation, tenant ticket signing, replay defense, durable registry cache behavior, admin provisioning, and manual billing lifecycle):

```bash
cd backend
python -m unittest discover -s tests -t .
```

### Postgres Integration Tests (opt-in)
Uses a dedicated database because the suite creates and drops tables:

```bash
cd backend
DATABASE_URL_TEST=postgresql+asyncpg://bouncer:bouncer@localhost:5432/bouncer_test \
  python -m unittest tests.test_integration_postgres -v
```

### High-Concurrency Spike & Stress Tests
Simulate thousands of concurrent users hammering the queue:

```bash
# Concurrent student simulation with WebSockets
python backend/tests/load_test.py

# 5,000-user thundering herd benchmark
python backend/tests/stress_test.py
```

### SDK Tests
```bash
# Python server SDK
python -m unittest discover -s sdk/python/tests -t sdk/python

# Node server SDK
cd sdk/node && npm test

# Browser SDK
cd ../browser && npm test
```

### Frontend Code Quality
```bash
cd frontend
npm run lint    # Oxlint verification (0 warnings, 0 errors)
npm run build   # Production Vite bundle build
```

---

## 🗺️ Project Roadmap

- [x] **Phase 1:** Core FIFO Queue Engine & WebSockets.
- [x] **Phase 2:** Tier 2 Bot Shield (WAF, rate limiting, scraper filtering).
- [x] **Phase 3:** Tier 3 Intent Tokens, Pre-drop Holding Pool & Grand Shuffle API.
- [x] **Security Hardening:** Open Redirect whitelisting, tenant key isolation, and token replay defense.
- [ ] **Phase 4:** Continue on the existing React + Vite app in `frontend/` (do not initialize a new frontend repository). Next UI work: client dashboard and marketing landing page, the `useBouncer` React SDK, and the God Mode split-screen demo (Phases 5–7).
- [x] **Phase 5:** Multi-tenant Client & Admin dashboards (drop config, controls, live metrics, provisioning).
- [x] **Phase 6 (core):** Server SDKs (`sdk/python`, `sdk/node`) and browser SDK (`sdk/browser`) for signed handoff, intent tokens, and ticket verification/redemption. A React `useBouncer` hook wrapper remains optional.
- [ ] **Phase 7:** "God Mode" split-screen interactive demo for prospective clients.
- [x] **Landing page:** marketing site and public SaaS flow (Step 3).
- [x] **Billing (code complete):** manual MYR subscription billing, proof review, one-time workspace creation, grace/suspension lifecycle, Resend emails, client Subscription/Payments pages, and admin payment/subscription management (Step 5). Migration `0005` and production env vars still need to be applied before live charging.

