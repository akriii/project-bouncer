# Bouncer Architecture Overview

## Mission

**Bouncer** is a multi-tenant B2B SaaS "Waiting Room as a Service" that protects high-demand drops (concert tickets, limited-edition sneakers, course registration, exam result releases) from scalper bots and server crashes. It absorbs traffic spikes, filters bots, and queues real visitors fairly.

**Stack:** Python/FastAPI backend, Redis state/queues/WebSockets, Postgres/Supabase durable registry + billing, React 19/Vite/Tailwind v4 frontend, Docker, Render backend, Vercel frontend (planned).

## Roles: Admin vs Client

### Client (store owner / merchant)

Owns visitors, drop/stage configuration, and traffic.

- **Drop/Stage Configuration:** `redirect_url`, `allowed_origins` (legacy/compatibility) / stage `website_origin` in v2, `start_time`, `auto_start`, `process_rate`, pre-auth window, and in v2 stage mode/live TTL.
- **Drop Controls:** manual Go Live (Grand Shuffle), emergency flush of **only their own** queue, Stop & Reset for Tier 3 lottery stages (v2), and the pause/auto-pause state.
- **Live Metrics:** holding pool, queued visitors, blocked bots, admitted users, and in v2 holding-pool fast/standard breakdown.
- **API & Integration:** public `client_id`, private `secret_key`, integration snippets/SDK downloads, Subscription/Payments billing pages.

### Admin (Bouncer platform operator)

Owns platform health, subscribed client accounts, and tenant oversight.

- **Overview:** total clients, tier distribution, active live drops, active sessions, suspended clients/suspensions, pending payments, active subscriptions.
- **Client management:** provision client, view clients, edit name/tiers, Go Live (tenant/stage-aware in v2), suspend/activate, rotate secret, revoke dashboard sessions, view audit.
- **Billing management:** approve/reject payment proofs, change plan, extend subscriptions, view linked workspace/payments/billing events.
- **Does NOT:** flush client queues or monitor raw visitor queues. Queue flushes belong only to the client for their own site.

## The Tier Architecture

Tiers are independent modular add-on capabilities, not a strict ladder. Clients can buy non-empty combinations (for example Tier 2 only, Tier 1 + 3, or all tiers).

### Tier 1 — High-Concurrency Core (Digital Dam)

- Per-client FIFO waiting room partitioned per event/stage: `queue:{client}:{event}:auth_queue` and `fast_lane`.
- WebSocket pushes real-time position updates; workers admit at the configured `process_rate` using a shared Redis Lua sliding-window budget across replicas.
- **Fast lane:** visitors who pre-authenticated during the pre-auth window receive a tenant-bound fast-pass JWT and enter `fast_lane`.
- Admissions issue HMAC-SHA256 signed entry tickets; tickets are single-use (`jti`) via `POST /tickets/redeem`.
- v1 limitation: Tier 1 joins are admitted immediately regardless of future `start_time`; v2 fixes this by rejecting `/join` before `start_time` and gating admission.

### Tier 2 — Anti-Bot WAF (Bot Shield)

Current v1 behavior:

- User-Agent blocklist (python-requests, curl, headlesschrome, puppeteer, selenium, etc.) and required browser fetch metadata (`Sec-Fetch-Mode` allowed values).
- IP trust resolution: right-to-left `X-Forwarded-For` parsing with `TRUSTED_PROXY_CIDRS`, optional edge header `PLATFORM_CLIENT_IP_HEADER` (e.g. Cloudflare `CF-Connecting-IP` on Render).
- Per-client + IP fixed-window rate limit (currently 5 requests / 10 seconds; increments `metrics:{client}:rejected_bots` on rejection).
- Tier 2-only clients (Bot Shield) receive immediate direct tickets after WAF cleaning.
- **Active next v1 upgrade:** Turnstile server verification, true sliding-window Lua limiter, per-user/tenant limits, one-entry-per-user reservation, rejection reason logging/metrics. See [`v1/tier2-hardening-plan.md`](./v1/tier2-hardening-plan.md).

### Tier 3 — Intent & Lottery (Scalper Killer)

- **Cryptographic Intent:** requires a signed `pre_cart_intent` JWT from client backend with matching tenant `client_id`, required expiry (max 900s), single-use `jti` nonce, optional `event_id`/stage claim.
- **Holding Pool:** pre-live visitors join an unordered per-client/per-event Redis set (`lottery_pool:{client}:{event}`) instead of a line.
- **The Grand Shuffle:** client Go Live or scheduler auto-start drains the pool, shuffles with `SystemRandom`, and enqueues visitors into `auth_queue` (Tier 1) or direct-releases tickets (Tier 3-only). `event_active:{client}:{event}` has a 24h TTL; only one live event per client in v1.
- **Pre-auth plus Tier 3 today:** pre-live arrivals enter the holding pool; fast-pass priority is not preserved into the shuffle until v2's lane-partitioned pools and lane-aware shuffle.

### Future Tiers (v3)

- **Tier 4 — Proof-of-Human Behavioral Engine:** in-browser Proof-of-Work or behavioral entropy/kinematics/device checks.
- **Tier 5 — Dynamic Dam:** monitors client backend/payment latency and automatically downshifts admission rate.
- **Tier 6 — Geofencing & Datacenter ASN Blocking:** blocks cloud-hosting ASNs and supports country/state geofencing.
- Note: Tier 2 hardening (Turnstile etc.) is part of v1 Tier 2, not Tier 4.

## How a Client Website Connects

1. Client stores `client_id` (public) and `secret_key` (private, never in browser) on their backend.
2. When a gate/drop is active, the visitor is redirected to Bouncer's `/waiting-room` with `client_id` and, optionally, a signed `pre_auth_assertion` (visitor identity) and Tier 3 `intent_token` and `return_to`.
3. Bouncer waiting room may exchange `pre_auth_assertion` at `POST /login` for a tenant-bound fast-pass JWT, then calls `POST /join`.
4. Bouncer validates tenant config/origin, runs subscribed tiers (Tier 2 WAF, Tier 3 intent/lottery, Tier 1 queue), and returns session/lane/ticket data.
5. Waiting room connects WebSocket `/ws/waiting-room/{lane}/{session_id}` for live positions and lane transitions.
6. When admitted, Bouncer redirects to the client's configured `redirect_url` with `bouncer_ticket=<signed JWT>`.
7. Client backend verifies the ticket with their `secret_key` (rotation candidates supported), then redeems it once via `POST /tickets/redeem` before order creation.

```mermaid
flowchart TD
    Store["Client storefront gate"] -->|redirect with client_id, tokens| WR["Bouncer /waiting-room"]
    WR -->|POST /login if pre_auth_assertion| FastPass["Fast-pass JWT"]
    WR -->|POST /join client_id, tokens| Core["Bouncer edge/core"]
    Core --> Config["Resolve tenant config + tiers from Redis projection"]
    Core --> WAF["Tier 2 WAF (if subscribed)"]
    Core --> T3["Tier 3 intent + holding pool (if subscribed)"]
    Core --> T1["Tier 1 queue/fast lane (if subscribed)"]
    T3 --> Pool["lottery_pool"] -->|Go Live shuffle| T1
    T1 --> Ticket["Signed entry ticket"]
    Ticket -->|redirect back| StoreVerify["Client backend verifies + redeems ticket"]
```

## Core Contracts and Conventions

- **Redis key grammar:** every Redis key is built in `backend/core/redis_keys.py`; client/event/stage segments must match `^[A-Za-z0-9_-]{1,64}$` to prevent colon/wildcard injection. Event-scoped keys use `{client}:{event}`; in v2 `event_id` becomes the stage key segment.
- **Secrets:** client `secret_key` encrypted at rest with `BOUNCER_ENCRYPTION_KEY` (Fernet); rotation keeps previous secret valid 24h for intent verification; dashboard login only accepts current secret. Real tenants never fall back to global `SECRET_KEY` for signing.
- **JWT/token separation (HKDF-derived keys):** admin tokens, client-dashboard tokens, and fast-pass tokens have separate keys/audiences; client tokens include `ver` checked against `token_version`, bumped by revoke-sessions. Pre-auth assertions are HS256 tenant-signed (`type=pre_auth_assertion`, `aud=bouncer:pre-auth`). Entry tickets are HMAC-SHA256 signed with `jti` single-use redemption.
- **Origins:** origins are canonicalized (lowercase, no trailing slash, default ports stripped, duplicates removed); paths/wildcards/credentials rejected on config write; `/join` matches exact canonical origins. v2 adds stage-bound `website_origin` (multiple stages may share one origin).
- **Config projection:** Postgres/Supabase is durable source of truth; Redis `config:{client_id}` is a read-through/write-through cache with 300s TTL and 30s negative cache; `registered_clients` tracks active clients.
- **Sessions:** `session:{session_id}` hashes store `client_id`, `event_id`, `lane`, `return_to`, optional `user_id`; TTL 3600s refreshed by WebSocket heartbeat/touch. `active_sessions:{client}` is a ZSET scored by heartbeat; 30s reconciler expires ghosts.
- **Proxy/IP trust:** only peers in `TRUSTED_PROXY_CIDRS` may supply forwarding headers; Render sets `PLATFORM_CLIENT_IP_HEADER=CF-Connecting-IP`.
- **Observability:** JSON structured logs in production, request IDs preserved/generated and echoed, Prometheus `/metrics` optional `METRICS_TOKEN`, `/health` reports Redis/Postgres/worker status and latencies.
- **Billing:** manual monthly subscriptions in MYR (plans RM59/79/99/189) with proof upload, admin approval, one-time Create workspace provisioning, 30-day active + 3-day grace, reminders/auto-suspend scheduler, renewal flow. Details in [`v1/product-history.md`](./v1/product-history.md) and `docs/OPERATIONS.md` §15.

## Further Reference

- Full endpoint/function reference: [`../BACKEND_REFERENCE.md`](../BACKEND_REFERENCE.md)
- Operations/runbooks/OAuth/billing setup: [`../OPERATIONS.md`](../OPERATIONS.md)
- SDK integration: [`../../sdk/README.md`](../../sdk/README.md)
- Full original progress source: [`source/current-progress-original-2027-01-01.md`](./source/current-progress-original-2027-01-01.md)
