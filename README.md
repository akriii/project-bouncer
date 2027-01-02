# 🛡️ Project Bouncer

**Project Bouncer** is a high-performance, multi-tenant virtual waiting room designed to protect high-demand drops (concert tickets, limited sneaker releases, flash sales, course registration) from scalper bots, traffic spikes, and downstream server crashes.

Bouncer acts as a digital dam: it absorbs traffic spikes, filters automated traffic, queues real visitors fairly, and releases them to checkout at a controlled rate.

---

## 📚 Quick Links

- **Backend deep dive:** [`docs/BACKEND_REFERENCE.md`](docs/BACKEND_REFERENCE.md) — backend files, endpoints, tokens/secrets, request lifecycle, and glossary.
- **SDK integration:** [`sdk/README.md`](sdk/README.md) — Python, Node, and browser SDKs for signed handoff, intent tokens, and ticket verification.
- **Load-testing suite:** [`backend/tests/load/README.md`](backend/tests/load/README.md) — virtual-user load, spike, and capacity tests.
- **Environment templates:** [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example).

---

## ⚡ The 3 Security & Routing Tiers

Bouncer applies capabilities based on the client's subscribed tiers. Tiers are modular and can be combined.

### Tier 1 — High-Concurrency Core (The Digital Dam)

- **Dual-lane queues:** standard visitors (`auth_queue`) and pre-authenticated visitors (`fast_lane`) are stored separately.
- **Real-time WebSockets:** live queue positions, lane updates, and wait-time broadcasts.
- **Controlled batch draining:** background dispatcher workers admit visitors at the configured `process_rate` using a shared atomic Redis Lua budget.
- **Signed entry tickets:** short-lived, tenant-signed tickets delivered when a visitor is admitted.

### Tier 2 — Anti-Bot WAF (The Shield)

- **Browser and client checks:** blocks known automation signatures via User-Agent and requires valid browser fetch metadata.
- **Trusted-proxy-aware IP resolution:** only trusted proxy peers may supply forwarding headers, preventing IP spoofing.
- **Per-client, per-IP rate limiting:** limits repeated join attempts from the same network source.

### Tier 3 — Intent & Lottery (The Scalper Killer)

- **Cryptographic pre-cart intent:** requires an `X-Intent-Token` signed by the client's backend, bound to the tenant and event, with an expiry and single-use `jti`.
- **Holding pool:** visitors arriving before Go Live wait in an unordered per-client/per-event Redis set instead of a first-come queue.
- **The Grand Shuffle:** when Go Live is triggered, Bouncer drains and cryptographically shuffles the holding pool and moves everyone into the active queue together, removing the advantage of early bot camping.

---

## 🔄 Data Flow

### Client ↔ Bouncer flow

```mermaid
flowchart LR
    Visitor["Visitor browser"] -->|"1. Opens gated drop"| Store["Client storefront"]
    Store -->|"2. Requests queue pass"| ClientBackend["Client backend"]
    ClientBackend -->|"3. Signs pre-auth assertion / Tier 3 intent token"| ClientBackend
    ClientBackend -->|"4. Redirects to /waiting-room with client_id + tokens"| WaitingRoom["Bouncer waiting room"]
    WaitingRoom -->|"5. POST /login exchanges assertion for fast pass"| Bouncer["Bouncer API"]
    WaitingRoom -->|"6. POST /join with client_id + pass/intent tokens"| Bouncer
    Bouncer -->|"7. WebSocket position and lane updates"| WaitingRoom
    Bouncer -->|"8. Redirect with signed entry ticket"| Checkout["Client checkout"]
    Checkout -->|"9. POST /tickets/redeem (single use)"| Bouncer
```

1. The client backend signs a short-lived `pre_auth_assertion` (and a Tier 3 `pre_cart_intent` if enabled) with the tenant's Bouncer secret, then redirects the visitor to `/waiting-room`.
2. The waiting room exchanges the assertion at `POST /login` for a tenant-bound fast-pass JWT and submits visitor details with `POST /join`.
3. Bouncer validates the tenant, applies enabled tiers, and returns the session and assigned lane.
4. The waiting room connects over WebSocket for live updates until Bouncer issues an entry ticket and redirects back to the client's return URL.
5. The client backend verifies the entry ticket and redeems it once via `POST /tickets/redeem` before creating an order.

### Bouncer internal flow

```mermaid
flowchart TD
    Req["HTTP / WebSocket request"] --> Proxy["Nginx / edge reverse proxy"]
    Proxy --> Middleware["FastAPI middleware: CORS, request ID, logging, metrics"]
    Middleware --> Config["Tenant lookup: Redis config projection + Postgres source"]
    Config --> WAF["Tier 2 WAF if enabled: client checks, trusted proxy IP, rate limit"]
    WAF --> Intent["Tier 3 if enabled: intent JWT, tenant/event checks, single-use jti"]
    Intent -->|"Before Go Live"| Pool["Redis holding pool: lottery_pool client + event"]
    Intent -->|"Live, or Tier 1 only"| Queue["Redis Tier 1 queues: fast_lane + auth_queue"]
    Pool -->|"Go Live: atomic Grand Shuffle"| Queue
    Queue --> Worker["Background dispatcher workers: admission budget via Redis Lua"]
    Worker --> Ticket["Signed entry ticket"]
    Ticket -->|"WebSocket broadcast + redirect"| Req
    Middleware --> Redis["Redis: sessions, active_sessions, metrics, locks, live flags"]
    Middleware --> DB["PostgreSQL / Supabase: tenants, tiers, encrypted secrets, billing"]
```

- **Redis** holds all live, short-lived state: queues, holding pools, sessions, rate-limit counters, live flags, locks, and metrics.
- **PostgreSQL / Supabase** is the durable source of truth for clients, tiers, encrypted tenant secrets, drop configuration, audit logs, and manual billing records.
- The tenant configuration is projected into Redis (`config:{client_id}`) for fast validation on every join request.

---

## 🗺️ Version Overview

- **v1 (current):** single-stage drops with Tier 1 FIFO queueing, Tier 2 bot shield, Tier 3 intent/lottery, client and admin dashboards, marketing/auth/checkout/onboarding flow, manual MYR subscription billing, and Python/Node/browser SDKs.
- **v2 (planned):** multi-stage drops, pre-auth priority lanes, lane-aware Grand Shuffle, client-only Stop & Reset, and configurable live TTL.
- **v3 (future):** Tier 4 Proof-of-Human, Tier 5 Dynamic Dam, and Tier 6 Geofencing/ASN blocking.

---

## 🛠️ Tech Stack

| Area | Technologies |
|---|---|
| **Backend** | Python 3.13, FastAPI, Uvicorn, WebSockets, Pydantic, PyJWT, cryptography |
| **State & queues** | Redis (`redis.asyncio`), sorted sets, sets, Lua scripts, pub/sub |
| **Durable data** | PostgreSQL via Supabase, SQLAlchemy 2 async, asyncpg, Alembic |
| **Frontend** | React 19, Vite, Tailwind CSS v4, Oxlint |
| **Deployment** | Docker, Docker Compose, Nginx, Render (backend), Vercel (frontend) |

---

## 🚀 Getting Started

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) with Docker Compose
- Git

### Configure environment variables

Copy the templates and fill in your own values:

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

Key backend groups documented in `backend/.env.example`:

- `REDIS_URL` and `DATABASE_URL` (Supabase connection string).
- Application secrets: `SECRET_KEY`, `INTENT_SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`.
- `BOUNCER_ENCRYPTION_KEY` for encrypting tenant signing secrets at rest.
- `BOUNCER_DEMO_MODE` (`true` locally; must be `false` in production).
- Proxy trust settings: `TRUSTED_PROXY_CIDRS`, `PLATFORM_CLIENT_IP_HEADER`.
- Optional visitor auth: `SUPABASE_URL` / `SUPABASE_JWT_SECRET`.
- Billing settings: `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `PUBLIC_APP_URL`, and `PAYMENT_*`.

Frontend:

```env
VITE_API_URL=http://localhost:8000
```

### Run the stack

```bash
docker compose up --build
```

- **API through Nginx:** `http://localhost:8000`
- **Frontend UI:** `http://localhost:5174`
- **Migrations:** the `migrate` service applies Alembic migrations on startup. To run manually:

```bash
cd backend
python scripts/tenant_registry.py migrate
```

### Provision a client

Postgres/Supabase is the source of truth; Redis caches the tenant projection.

```bash
cd backend
python scripts/tenant_registry.py create-client \
  --client-id org_flash_tix \
  --name "Flash Tix" \
  --tiers tier1_queue,tier3_lottery \
  --redirect-url https://flash.example/checkout \
  --process-rate 50
```

Or use the admin API:

```bash
curl -X POST http://localhost:8000/admin/clients \
  -H "Authorization: Bearer <admin_jwt>" \
  -H "Content-Type: application/json" \
  -d '{"client_id":"org_flash_tix","name":"Flash Tix","tiers":["tier1_queue"]}'
```

Tenant signing secrets are Fernet-encrypted at rest. Secret rotation keeps the previous secret valid for 24 hours so in-flight tokens are not rejected.

### Manual subscriptions and onboarding

Public signup and checkout use Supabase Auth when `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` are set; otherwise they run in clearly labeled local preview mode.

Paid plans are monthly MYR subscriptions paid manually via DuitNow QR or bank transfer. Visitors upload proof, an admin approves or rejects it, and the owner clicks **Create workspace** to provision the tenant. Approved subscriptions run for 30 days with a 3-day grace period.

---

## 🧪 Testing & Verification

### Automated test suites

| Suite | Command | Latest local result |
|---|---|---|
| Backend unit tests | `cd backend && python -m unittest discover -s tests -t .` | **141 passed, 1 skipped** (Postgres integration skipped without `DATABASE_URL_TEST`) |
| Postgres integration (opt-in) | `DATABASE_URL_TEST=... python -m unittest tests.test_integration_postgres -v` | Requires a dedicated test database |
| SDK tests | See [`sdk/README.md`](sdk/README.md) | Python **10/10**, Node **7/7**, browser **3/3** |
| Frontend quality | `cd frontend && npm run lint && npm run build` | Lint clean, production build succeeds |

Worthwhile coverage includes cross-tenant/event isolation, trusted-proxy IP spoofing, JWT key separation and token-version revocation, single-use ticket redemption and replay defense, intent expiry and `jti` replay checks, atomic Go-Live versus join ordering, worker failure requeue/release behavior, and the full manual billing lifecycle.

### Load, spike, and performance results

The virtual-user suite lives in [`backend/tests/load/`](backend/tests/load/README.md) and drives the real flow: `/join` → WebSocket → entry ticket → optional `/tickets/redeem`. Results below are from the local Docker stack, not production capacity guarantees.

| Scenario | Local result |
|---|---|
| Load — 5 VUs, rate 100/s | 5/5 cleared; join p50 ≈ 53 ms; server admitted delta 5 |
| Spike — 20 VUs, process rate 2/s, redeem enabled | 20/20 cleared in ≈ 9.3 s; 20/20 redeemed; health probes OK; recovery ≈ 3.3 s |
| Stepped performance — 5 / 10 / 15 VUs | All cohorts passed; 30 admitted total |
| Tier 2 — 2 VUs | 2/2 cleared |
| Tier 3 — 3 VUs | 3/3 cleared after signed intent + auto Go Live |

A larger **500-VU local load run** accepted all 500 joins with join latency p50 **50.9 ms**, p95 **283 ms**, p99 **456.8 ms**; 499/500 WebSockets connected, error rate was **0.2%**, and `/health` was OK after the run. Within the 120-second wait window, 118 visitors cleared while 381 remained queued because the queue drained at its configured rate; this is a drain-rate bound, not a failure ceiling.

The Render free plan (512 MB RAM / 0.1 CPU / 25 MB Redis) is suitable for demos and pilots only; see the load-test README for the current CLI options and capacity-planning caveats.

---

## 📖 Learn More About the Backend

For full backend details, see **[`docs/BACKEND_REFERENCE.md`](docs/BACKEND_REFERENCE.md)**. It covers:

- Why each technology was chosen.
- What every backend file and folder does.
- All HTTP and WebSocket endpoints with request/response examples.
- How the backend fits together with request-flow and dependency diagrams.
- Tokens, secrets, lifetimes, replay protection, and rotation.
- Glossary of Bouncer terms (tenant, visitor, drop, lane, holding pool, session, entry ticket, intent token, tier).
