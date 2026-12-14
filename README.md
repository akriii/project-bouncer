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
* **The Holding Pool:** Users arriving before drop time are placed in an unordered Redis Set (`lottery_pool:{event_id}`).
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
REDIS_URL=redis://redis:6379
DATABASE_URL=postgresql+asyncpg://bouncer:bouncer@postgres:5432/bouncer
SECRET_KEY=super_secret_jwt_key_bouncer_2026
INTENT_SECRET_KEY=bouncer-shared-intent-secret-key-2026

# Encrypts tenant signing secrets at rest. Generate with:
#   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
BOUNCER_ENCRYPTION_KEY=

# Admin Dashboard Credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=secure_admin_password_2026
ADMIN_API_KEY=super_secure_admin_key_123

# Local demo shortcuts: default_client, dev users, and Redis-only tenant
# storage when DATABASE_URL is unset. Must be false in production.
BOUNCER_DEMO_MODE=true
```

In the `frontend/` directory, set the backend API endpoint:

```env
# frontend/.env
VITE_API_URL=http://localhost:8000
```

### 3. Build & Run the Cluster
From the root repository directory:

```bash
docker-compose up --build
```

The stack initializes:
* **Nginx Reverse Proxy:** `http://localhost:8000` (load balancing 3 backend instances)
* **Frontend UI:** `http://localhost:5173`
* **Redis Engine:** `localhost:6379`
* **Postgres:** `localhost:5432` (durable tenant registry; the `migrate` service applies Alembic migrations before the backend starts)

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

---

## 🎮 How to Test

### 1. Normal Queue Flow (Tier 1)
1. Open your browser and navigate to `http://localhost:5173/`.
2. You are assigned to the **Auth Queue** and given a live queue position.
3. The queue counter decrements in real time as background workers drain the line.
4. Upon reaching the front, you are granted a signed entry ticket and safely redirected to the verified return URL.

### 2. Fast Pass Priority Flow
1. Obtain a Fast Pass JWT via `POST /login` with student credentials (`test_user` / `pwd`).
2. Pass the token as `?token=<JWT>` in the waiting room URL.
3. You will be placed in the **Fast Queue (50 ops/sec)** and cleared with priority.

### 3. Tier 3 Holding Pool & Grand Shuffle
1. Provision a client with Tier 1 + Tier 3 (see "Provision a Client" above) so it gets a tenant `secret_key`.
2. Users join with an `X-Intent-Token` signed by the client's backend and enter the **Holding Pool (Pending Lottery)**.
3. Open the **Admin Dashboard** at `http://localhost:5173/admin` and log in (`admin` / `secure_admin_password_2026`).
4. Enter the `event_id` under the **Tier 3 Grand Shuffle** panel and click **Trigger Grand Shuffle** (or `POST /admin/events/{event_id}/go-live`).
5. All holding pool members are randomized and piped into the live queue with instant WebSocket broadcast notifications.

---

## 🧪 Automated Testing & Verification

### Security & Route Unit Tests
Run the full database-free suite (redirect validation, bot signature blocks, trusted proxy evaluation, tenant ticket signing, replay defense, durable registry cache behavior, and admin provisioning):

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
- [ ] **Phase 5:** Multi-tenant Client Dashboard (API key generation, event toggles, real-time analytics).
- [ ] **Phase 6:** `useBouncer` React client SDK for zero-friction drop integration.
- [ ] **Phase 7:** "God Mode" split-screen interactive demo for prospective clients.

