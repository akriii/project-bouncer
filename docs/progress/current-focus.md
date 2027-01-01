# Current Focus

**Last updated:** 2027-01-01

## Active Priority: Tier 2 Hardening (v1)

Tier 2 Bot Shield is the highest-priority v1 work. All five upgrades are approved and scheduled now inside v1 (they touch the current `v1` join path and waiting room, not v3):

1. Server-verified Cloudflare Turnstile challenge before joining (widget in `WaitingRoom.jsx`, token sent with `POST /join`).
2. True sliding-window rate limit using Redis sorted set + Lua (fixes fixed 10-second bucket boundary bursts).
3. Layered limits: loose per-IP, tighter per-verified-user, high tenant safety ceiling.
4. One entry per verified user per event using Redis `SET NX` reservation; repeat join returns existing session.
5. Log and count every rejection reason before blocking (not only aggregate `rejected_bots`).

**Plan and simple explanations:** [`v1/tier2-hardening-plan.md`](./v1/tier2-hardening-plan.md).

### Approved Tier 2 decisions

- Upgrade current Tier 2 in place; do not create a new v3 tier. Tier 4 remains the future advanced behavioral/Proof-of-Human layer.
- Bouncer-owned global Turnstile keys first (`TURNSTILE_SECRET_KEY` backend, `VITE_TURNSTILE_SITE_KEY` frontend); optional per-client keys later.
- Fail closed: Cloudflare unavailable means `503` with retry message, not silent bypass.
- Rate-limit starting values are environment-configurable: proposed IP `60 joins / 60s per (client, IP)`, verified user `5 joins / 60s per (client, user)`, tenant safety ceiling `6000 joins / 60s per client`. Tune after tests/load tests.
- Implement all Tier 2 items now on the current v1 `(client_id, event_id)` contract while keeping the key/schema design compatible with v2 stages.
- Keep Tier 3 single-use `jti` replay rejection strict; retries use a fresh intent token for the same user, and the reservation returns the existing session.

### Immediate next steps after Tier 2 implementation

1. Implement Turnstile flow, sliding-window Lua limiter, layered limits, one-entry reservation, and structured rejection logging with tests.
2. Run backend suite, frontend lint/build, and Tier 2 security/duplicate-session tests.
3. Record results in [`v1/tier2-hardening-plan.md`](./v1/tier2-hardening-plan.md) and update this file.
4. Then start v2 stage foundation unless deployment priorities change.

## Current v1 Baseline

- Backend: **141 tests passing, 1 skipped** (Postgres integration test skips without `DATABASE_URL_TEST`).
- Frontend: `npm.cmd run lint` clean, `npm.cmd run build` succeeds (87 modules).
- SDKs: Python 10/10, Node 7/7, browser 3/3.
- Supabase Sydney project: schema at `0005_manual_subscriptions (head)`, RLS on registry/billing tables.
- Local Docker stack healthy: backend/nginx `:8000`, frontend `:5174`, Redis, `/health` OK.

## Pending / Blocked Operational Items

- **Step 5 deployment:** local Render backend is old `ab09433` and lacks Step 5 billing routes. Deploy backend/frontend, include untracked `frontend/public/payment/` QR asset, set Vercel `VITE_API_URL=https://bouncer-api.onrender.com`.
- **Billing env on Render:** `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `PUBLIC_APP_URL`, payment instruction vars (`PAYMENT_DUITNOW_*`, `PAYMENT_BANK_*`, `PAYMENT_SUPPORT_EMAIL`), `CORS_ORIGINS`.
- **Real Supabase Auth:** configure Google OAuth and magic links, callback URLs, and frontend `VITE_SUPABASE_URL` / `VITE_SUPABASE_ANON_KEY` per `docs/OPERATIONS.md` §14. Until then public signup/checkout uses clearly labeled local preview mode.
- **Payment-proof end-to-end test:** verify locally if not already closed: submit proof → `pending_review` → admin preview/approve → `/onboarding` **Create workspace** → Subscription/Payments → renewal/rejection/suspension.
- **Cloud load tests:** need Render admin password (`BOUNCER_ADMIN_PASSWORD`) or an existing `--client-id`/`--client-secret`.
- **Git:** local branch is now `v1` (replaces local `third-phase`, commits current v1 work including Step 5/reliability fixes/progress docs). `origin/third-phase` and `main` were intentionally left untouched; push `v1` only when requested. `backend/results/demo-load.json` remains untracked.

## Approved v2 Plan (Next Major Track)

- v2.0: stage foundation + pre-auth priority (client-owned stages, 5 active-stage default limit, `fifo`/`lottery`/`direct` modes, website-origin binding, per-stage timing, stage-bound fast pass, lane-partitioned pools, lane-aware Grand Shuffle, 80/20 shared-rate fairness, multiple live stages).
- v2.1: client-only Stop & Reset + per-stage configurable live TTL (default 24h, range 1–168h) with auto-pause.
- v2.2: future stage billing add-on (+USD 10/month for another 5 stages).
- Full detail: [`v2/plan.md`](./v2/plan.md) and [`v2/scale-plan.md`](./v2/scale-plan.md).

## Known Environment Notes

- PowerShell blocks `npm.ps1`; use `npm.cmd`.
- Free Render plan is demo/pilot only (512 MB / 0.1 CPU / sleeps after 15 min; 25 MB in-memory Redis). Production scale work is tracked separately in v2.
- `current-progress.md` at repo root is now a pointer stub; this file and [`README.md`](./README.md) are the active progress entry points.
