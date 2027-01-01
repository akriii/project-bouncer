# Version 1 — Current Product and Progress

**Status (2027-01-01):** v1 features are implemented in code around the existing core (Tier 1 queue, Tier 2 WAF, Tier 3 intent/lottery), including dashboards, public marketing/auth flow, and manual subscription billing/onboarding. Local verification and production rollout/operational checks remain. Tier 2 hardening is the active v1 priority.

## Completed v1 Milestones

| Step | Status | Summary |
|---|---|---|
| Step 1 | Done | Per-client queue isolation, client-scoped flush, client config API, auto-start scheduler, admin endpoint refactor, backend module reorg |
| Step 1.5 | Done — 2026-12-10 | Backend security/error hardening (28 tests at that point) |
| Step 1.6 | Done — 2026-12-14 | Durable client/tier registry in Postgres/Supabase; Redis config projection; encrypted secrets + rotation grace; admin provisioning/audit (43 tests) |
| Step 1.7 | Done — 2026-12-15 | Event ID collision safety: `(client_id, event_id)` key scoping, migration `0002`, one live event per client (66 tests) |
| Step 1.8 | Done — 2026-12-15 | Backend scaling/isolation: shared Lua admission rate, heartbeat sessions + reconciler, per-tenant HKDF JWT keys + token version revocation, trusted proxy CIDRs (66 tests) |
| Step 1.9 | Done — 2026-12-15 | Production infra/Supabase: compose/Render split, pooler support, migration `0003` RLS lockdown, JSON logs/request IDs, `/health`, `/metrics`, single-use ticket redeem, hardened Redis, production Docker |
| Step 1.10 | Done — 2026-12-15 | Real visitor auth via Supabase (JWKS or HS256), demo users demo-only, Supabase `sub` flows into sessions/tickets, login rate limit (95 tests) |
| Step 2 | Done — 2026-12-18 | Client/Admin dashboards, sidebar shell, waiting room theme, shared components/hooks |
| Step 2.5 | Done — 2026-12-28 | v1 integration gaps: origin validation, Tier 3 shuffle lane transition + WS reconnect, Option A client-signed pre-auth assertions, Python/Node/browser SDKs (113 tests) |
| Step 3 | Done — 2026-12-30 | Public marketing site + signup/onboarding screen flow, router, public theme/logo, preview auth/checkout/onboarding |
| Step 5 | Done in code — 2026-12-31 | Manual subscription billing, admin approval, live onboarding, renewal/grace/suspension, Subscription/Payments pages, admin Payments/Subscriptions (138 tests at completion) |
| Reliability fixes #1–#4 | Done — 2026-12-31 | Session TTL refresh/fail-closed tenant metadata, worker batch requeue safety, atomic Go-Live vs join, intent expiry/replay protection (129 tests) |
| Billing polish | Done — 2026-12-31/2027-01-01 | Migration retry hardening, QR lightbox, payment-proof submit fix (141 tests) |
| Tier 2 hardening | **Active next** | Turnstile, true sliding window, layered limits, one entry per verified user per event, rejection logging — see [`tier2-hardening-plan.md`](./tier2-hardening-plan.md) |

## Current Test Verification Baseline

- **Backend:** 141 tests passing, 1 skipped (Postgres integration test skipped without `DATABASE_URL_TEST`).
- **Frontend:** `npm.cmd run lint` clean; `npm.cmd run build` succeeds (87 modules).
- **SDKs:** Python 10/10, Node 7/7, browser 3/3.
- **Checks:** `python -m compileall -q .` OK, `python -c "import main"` OK, offline `alembic upgrade head --sql` includes `0001`–`0005`, `docker compose config -q` OK.

## Current Infrastructure and Data State

- **Supabase project:** Sydney `clmzkzbtjihxthrlhzvs`; schema at `0005_manual_subscriptions (head)`; RLS enabled on 5 registry tables, `alembic_version`, and billing tables; `anon`/`authenticated` grants revoked.
- **Database source:** `DATABASE_URL` in `backend/.env` is the single source for local Docker migrations; no local Postgres container.
- **Storage:** private Supabase bucket `bouncer-payment-proofs` verified; local demo fallback `backend/.payment_proofs/`.
- **Local stack:** backend/nginx `:8000`, frontend Vite `:5174`, Redis; `/health` OK.
- **Live Render backend:** `https://bouncer-api.onrender.com` at version `ab09433` (free plan: 512 MB / 0.1 CPU / sleeps after 15 min; free Redis 25 MB in-memory). It does **not** include Step 5 billing routes until deployed. Free tier is demo/pilot only.
- **Frontend hosting:** Vercel SPA config in `frontend/vercel.json`; production `VITE_API_URL` must be `https://bouncer-api.onrender.com`.

## Remaining v1 Operational Checklist

- [ ] Complete local end-to-end payment-proof verification if not already closed: submit proof → `pending_review` → admin preview/approve → `/onboarding` **Create workspace** → Subscription/Payments → renewal/rejection/suspension.
- [ ] Deploy Step 5 backend/frontend; include untracked `frontend/public/payment/` QR asset; apply migration `0005` on production DB if not already migrated.
- [ ] Set Render billing env vars: `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`, `EMAIL_FROM`, `PUBLIC_APP_URL`, payment instruction vars (`PAYMENT_DUITNOW_*`, `PAYMENT_BANK_*`, `PAYMENT_SUPPORT_EMAIL`), `CORS_ORIGINS`.
- [ ] Configure real Supabase Auth Google OAuth and magic links; add callback URLs; set frontend `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (per `docs/OPERATIONS.md` §14).
- [ ] Set Vercel `VITE_API_URL=https://bouncer-api.onrender.com`.
- [ ] Supply Render admin password (`BOUNCER_ADMIN_PASSWORD`) or test tenant credentials for cloud load tests.
- [ ] Implement active Tier 2 hardening plan (all Tier 2 upgrades now in v1).
- [x] Create local `v1` branch (replacing local `third-phase`) and commit current v1 work.
- [ ] Push `v1` only when requested; `origin/third-phase` and `main` remain untouched.
- [ ] Production scale work remains in v2 companion track; do not claim 100k–500k capacity on free plan.

## History Files

- [`backend-history.md`](./backend-history.md): core backend, security, registry, scaling, observability, v1 integration contracts, reliability fixes.
- [`infrastructure-history.md`](./infrastructure-history.md): Supabase wiring, Render deploy readiness/free plan/port-scan fix, docs, load tests, migration retry, OAuth docs.
- [`product-history.md`](./product-history.md): dashboards, UI polish, integration guide, marketing site/auth flow, Step 5 billing, QR/submit fixes.
- [`tier2-hardening-plan.md`](./tier2-hardening-plan.md): approved Tier 2 upgrade plan.
- Full original source: [`../source/current-progress-original-2027-01-01.md`](../source/current-progress-original-2027-01-01.md).
