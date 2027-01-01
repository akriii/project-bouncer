# Tier 2 Bot Shield Hardening Plan (v1 — Approved, Active Priority)

**Status:** approved 2027-01-01; active next implementation in v1. Code not yet changed.
**Decision:** upgrade current Tier 2 in place. Do **not** create a new v3 tier for these changes. Tier 4 remains the future advanced Proof-of-Human/behavioral layer.

## Plain-English Explanations (Decisions 2, 3, 4, 6)

### What is Turnstile? (Decision 2 — Bouncer-owned keys approved)

Cloudflare Turnstile is a free "prove you are human" widget, similar to a CAPTCHA but usually invisible or a simple checkbox. It gives the browser a one-time token that Bouncer's server checks with Cloudflare.

Simple flow:

1. Waiting room asks Bouncer "does this client need a human check?"
2. If yes, the browser loads Turnstile using a **public site key** (`VITE_TURNSTILE_SITE_KEY`). This key is safe to expose in frontend code.
3. Turnstile gives the browser a short-lived **token**.
4. Browser sends that token with `POST /join`.
5. Bouncer backend calls Cloudflare `siteverify` with the token and the **private secret key** (`TURNSTILE_SECRET_KEY`). Only the server knows this secret.
6. Cloudflare says valid or invalid. Invalid → reject; valid → continue join flow.

Why server verification matters: a bot can ignore the widget and call `/join` directly. The widget only protects humans in a browser; the server check protects the API. Current Tier 2 header checks (`User-Agent`, `Sec-Fetch-Mode`) can be forged in one line, so this is the biggest upgrade.

Implementation shape:

- **Bouncer-owned global keys initially** because visitors are challenged on Bouncer's `/waiting-room` page; optional per-client keys later for storefronts embedding widgets directly.
- Add lightweight public bootstrap config (for example `GET /public/join-config?client_id=...`) returning `turnstile_required` and public site key only; non-Tier-2 clients are not challenged.
- `WaitingRoom.jsx`: render widget when required, wait for token, send `turnstile_token` in `JoinRequest`; reset widget on failed/retried join.
- Backend Tier 2 block: verify token server-side (secret + token + resolved IP, `action`/hostname check where configured), short timeout (~3s), treat tokens as single-use.
- Tests/load tests: inject mock verifier or disable challenge only in demo/test mode, never silently in production.

### What does fail-closed mean? (Decision 3 — approved)

- **Fail-closed:** if Cloudflare is unreachable or times out, Bouncer rejects the join with a clear `503` "security check unavailable, please try again" instead of letting everyone through without a check.
- **Fail-open** would let visitors join during a Cloudflare outage, but also lets bots through and defeats Tier 2.

We choose fail-closed for Tier 2 production joins. Missing/invalid token is `403`; Cloudflare unavailable is `503`. Local tests use a test override/mock.

### What are the rate-limit layers and starting numbers? (Decision 4 — explained, env-configurable)

Think of a venue door. Different limits protect different things:

1. **Per-IP loose limit:** max joins from one network address (per client) in a rolling window. Campus/school Wi-Fi can have many real students behind one IP, so keep this looser than before. Proposed starting default: **60 joins per 60 seconds per (client, IP)**.
2. **Per-verified-user tighter limit:** max joins for one verified user ID (from fast pass or Tier 3 intent token) across a rolling window. Proposed starting default: **5 joins per 60 seconds per (client, user)**. This stops one account hammering `/join` even if it changes IP.
3. **Per-tenant safety ceiling:** a high cap on total joins per client in a rolling window, like a building fire alarm/circuit breaker to stop abnormal floods from consuming shared backend/Redis. Proposed starting default: **6000 joins per 60 seconds per client**. It is a safety ceiling, not a normal user quota, and must be raised for real large drops if needed.
4. **One entry per verified user per event:** not a "requests per minute" limit; it reserves one session per user per event (see below), so a user cannot hold many queue places at once.

All limits are environment-configurable (for example `WAF_IP_MAX_REQUESTS`, `WAF_IP_WINDOW_SECONDS`, `WAF_USER_MAX_REQUESTS`, `WAF_USER_WINDOW_SECONDS`, `WAF_TENANT_MAX_REQUESTS`, `WAF_TENANT_WINDOW_SECONDS`) and tuned after tests/load tests.

**Fixed window vs true sliding window:** a fixed window resets every 10 seconds on a clock boundary. A bot can send 5 just before the boundary and 5 just after and pass an "5 per 10s" rule in a tiny moment. A sliding window looks at the rolling last N seconds, so the 11th request is blocked until the oldest request ages out. We implement it with a Redis sorted set + Lua script using Redis `TIME` for consistency across replicas; rejection returns an accurate `Retry-After`.

### What does "same-jti replay rejection stays strict" mean? (Decision 6 — approved)

- Tier 3 intent tokens include a unique ID called `jti`, like a serial number on a one-use ticket.
- Today Bouncer records that serial number and refuses if someone tries to use the same token again. This prevents replay attacks.
- We keep that rule strict. If a normal visitor's join request fails due to a network hiccup and retries, the storefront backend should issue a **fresh intent token** for the same visitor (`sub`). The new "one entry per user per event" reservation sees the same user and returns their existing session instead of creating a duplicate.
- Reusing the exact same old token still gets `403`; we do not weaken single-use replay defense.

## Implementation Scope (All Five Items in v1, Compatible with v2 Stages)

Work stays on v1 current `client_id`/`event_id` join flow; key design keeps `event_id` as the event/stage segment so v2 stage work can reuse it.

### 1. Turnstile integration

- Backend config/env: `TURNSTILE_SECRET_KEY`, `TURNSTILE_ENABLED`/enforcement, expected action/hostname settings; frontend `VITE_TURNSTILE_SITE_KEY`.
- Public join bootstrap config endpoint (non-sensitive fields) to tell waiting room if challenge is needed.
- `JoinRequest` schema adds `turnstile_token`; `POST /join` Tier 2 verifies server-side in the Tier 2 block.
- Frontend `WaitingRoom.jsx` widget lifecycle: load script, render, token receive/expiry/reset on retry, accessible errors.
- Fail-closed: missing/invalid `403`, Cloudflare timeout/unavailable `503`; tests mocked; no silent bypass in production.
- Load-test/Tier 2 caveats documented (Tier 2 throughput tests will hit challenge; use Tier 1 for raw capacity).

### 2. True sliding-window limiter

- New Redis helper/pattern `rate_limit:{scope}:{identity}:{window_name}` (no time bucket) with sorted set + atomic Lua script using Redis `TIME`.
- Atomic cleanup of old entries, count check, add unique member, set expiry, return allow/deny + retry-after from oldest entry.
- Apply to Tier 2 IP limit and tenant safety ceiling (and verified-user limit once identity extracted).
- Update `core/redis_keys.py`, `FakeRedis` Lua support, tests for boundary bursts, exact limit, expiry, retry-after, multi-replica sharing.
- Optional follow-up: reuse helper for `login_rate` (currently fixed-window too), but not required for first pass.

### 3. Layered limits (IP + verified user + tenant safety)

- Verify presented fast-pass/intent tokens early enough to extract verified user ID (`sub`/`user_id`) without consuming Tier 3 `jti` yet; defer `jti` NX consumption until after WAF/Turnstile passes.
- Hash user IDs into Redis keys (SHA-256/HMAC with server salt) to avoid PII/colon injection.
- Apply loose per-(client, IP) limit, tighter per-(client, hashed user) limit, high per-client safety ceiling; optional global platform per-IP limit can be added later if needed.
- Tier 2-only clients without verified user rely on IP limit + Turnstile.
- Reorder `/join` WAF/auth flow carefully so cheap checks and rate limits run before external Cloudflare call; preserve existing Tier 3 error contracts and single-use semantics.

### 4. One entry per verified user per event

- Reservation key mapping `user_session:{client}:{event}:{hashed_user}` → `session_id` using Redis `SET NX`.
- TTL aligned with session TTL (3600s) and refreshed on WS `touch`; release/expire when session expires/cleaned.
- Repeat join for same verified user with valid fresh token:
  - If existing session active in holding pool/queue/fast lane, return existing session and correct lane (waiting room reconnects).
  - If already admitted, return existing admitted/ticket state or clear already-admitted response; do not create another queue position.
  - If reservation points to missing/expired session, clean and create new session.
- Keep Tier 3 `jti` single-use strict; storefront reissues token on retry; same user reservation returns existing session.
- Anonymous users unaffected (no reservation possible).

### 5. Rejection reason logging and metrics

- Shared WAF rejection helper logs **before** blocking:
  - reason codes: `missing_user_agent`, `bot_signature`, `invalid_fetch_context`, `ip_rate_limit`, `user_rate_limit`, `tenant_limit`, `turnstile_missing`, `turnstile_invalid`, `turnstile_unavailable`
  - client ID, event ID, request ID, status code, masked/hashed IP; never raw tokens/secrets.
- Keep aggregate `rejected_bots` metric and add per-reason Redis counter/hash + Prometheus labeled counter; expose breakdown if useful in client/admin metrics.
- Logging/metric failures must never mask the actual rejection.

## Check Order on `/join` (Tier 2 active)

1. Resolve client/config, validate return URL/origin (cheap).
2. Tier 2 cheap checks: User-Agent, fetch metadata.
3. Resolve client IP; apply IP + tenant sliding-window limits (Redis Lua).
4. Verify token signatures/claims to extract verified user ID without consuming `jti`; apply verified-user sliding-window limit.
5. Verify Turnstile token server-side (external Cloudflare call) — after cheap local checks.
6. One-entry reservation check / Tier 3 `jti` consumption / enqueue or holding pool.
7. Rejections log reason + metrics before raising; errors clear and consistent.

## Testing Plan

- Backend tests: Turnstile missing/valid/invalid/expired/timeout/unavailable; non-Tier-2 unaffected; bootstrap config; sliding-window boundary burst, exact limit, retry-after, replica sharing; IP/user/tenant limits; hashed identity keys; one-entry same session return, expired reservation cleanup, different event/user allowed, anonymous unaffected, already-admitted response; jti replay still rejected; rejection reason logging/metrics; missing logs/metrics failure doesn't hide rejection.
- Frontend tests/manual: waiting room widget renders only when needed, sends token, resets after failure, handles script/error/expiry gracefully.
- Load/security checks: verify Tier 2 doesn't call Cloudflare in unit tests; document Tier 1-only capacity tests vs Tier 2 challenge tests.
- Update docs: `BACKEND_REFERENCE.md`, `OPERATIONS.md`, `README.md`, `backend/.env.example`, `render.yaml` comments, `frontend/.env.example`.

## Decisions Recorded

- Upgrade Tier 2 in place, highest priority v1; all Tier 2 items now in v1; not v3.
- Bouncer-owned global Turnstile keys first, optional per-client later.
- Fail-closed `503` on Cloudflare outage.
- Env-configurable rate-limit defaults; proposed starting values above.
- Keep Tier 3 `jti` replay rejection strict; fresh token on retry.
- Reuse existing `event_id` segment so v2 stage keys carry over.

## Implementation Checklist

- [ ] Add config/env + bootstrap config endpoint.
- [ ] Add Redis sliding-window Lua helper + key grammar + FakeRedis support.
- [ ] Refactor Tier 2 middleware/BotProtection rejection/logging/metrics.
- [ ] Add Turnstile server verifier + WaitingRoom widget/join payload.
- [ ] Refactor `/join` order for identity extraction + layered limits + reservation.
- [ ] Add tests for all five areas; run full backend/frontend/SDK checks.
- [ ] Update docs and env templates; record verification in `current-focus.md` and this file.
