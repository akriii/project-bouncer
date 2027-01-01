# Bouncer Progress Docs

This folder is the readable map of Project Bouncer's current state, history, and plans. The root `current-progress.md` is intentionally a small pointer stub so older links and agent instructions do not break.

## Start Here

If you only read one page, read [`current-focus.md`](./current-focus.md). It says what we are working on now, what is next, and what is blocked.

## Current Snapshot (2027-01-01)

- **v1 product:** implemented in code around Tier 1 queue, Tier 2 WAF, Tier 3 lottery, dashboards, marketing/auth flow, and manual subscription billing/onboarding.
- **Test baseline:** backend 141 tests passing, 1 skipped; frontend lint/build clean; SDK tests Python 10/10, Node 7/7, browser 3/3.
- **Highest-priority next work:** upgrade Tier 2 Bot Shield inside v1 (Turnstile, true sliding window, layered rate limits, one entry per verified user per event, rejection reason logging).
- **v2:** multi-stage drops + pre-auth priority + Stop & Reset + configurable live TTL plan is approved and recorded; implementation starts after Tier 2 hardening unless priorities change.
- **v3:** future Tiers 4–6 (Proof-of-Human, Dynamic Dam, Geofencing/ASN blocking).
- **Deployment status:** live Render backend is the older `ab09433` build without Step 5 billing routes. Step 5 needs deployment, env vars, and real Supabase Auth/OAuth configuration before live charging.
- **Git branches:** current local work is on `v1` (replaces local `third-phase`). `v2`/`v3` branches will be created later when that work starts. `main` and `origin/third-phase` have been left untouched; nothing pushed yet.

## File Map

| File | What it covers |
|---|---|
| [`current-focus.md`](./current-focus.md) | What we are working on now, next steps, blockers, approved decisions |
| [`architecture.md`](./architecture.md) | Roles, tiers, visitor flow, key contracts |
| [`v1/README.md`](./v1/README.md) | Current v1 status, milestones, test baseline, deployment checklist |
| [`v1/backend-history.md`](./v1/backend-history.md) | Backend core history: hardening, registry, scaling, observability, auth, reliability fixes |
| [`v1/infrastructure-history.md`](./v1/infrastructure-history.md) | Supabase wiring, Render deployment, docs, load tests, migration retry |
| [`v1/product-history.md`](./v1/product-history.md) | Dashboards, marketing site, auth flow, billing, UI polish, checkout fixes |
| [`v1/tier2-hardening-plan.md`](./v1/tier2-hardening-plan.md) | Approved Tier 2 upgrade plan and simple explanations |
| [`v2/plan.md`](./v2/plan.md) | Approved multi-stage, pre-auth priority, Stop & Reset, live TTL design |
| [`v2/scale-plan.md`](./v2/scale-plan.md) | Production scale/capacity plan and problems P1–P6 |
| [`v3/README.md`](./v3/README.md) | Future Tiers 4–6 |
| [`future/plans.md`](./future/plans.md) | Original Phase 4–7 ideas and future add-ons |
| [`source/current-progress-original-2027-01-01.md`](./source/current-progress-original-2027-01-01.md) | Verbatim full original `current-progress.md` before splitting (complete source archive) |

## Status Labels

- **Done:** implemented and verified in the repo.
- **In progress / Active:** currently being worked on.
- **Approved / Planned:** agreed, not implemented yet.
- **Blocked / Operational:** needs credentials, deployment, or manual setup.
- **Future:** later roadmap, not started.

## Update Rules

1. Keep this folder easy to browse; keep active docs under roughly 300–400 lines, splitting connected detail into another file if needed.
2. Update [`current-focus.md`](./current-focus.md) after every task with completed work, decisions, and next steps.
3. Put lasting milestones in the right version history file with date, decisions, verification, and operational notes.
4. The `source/` file is a frozen verbatim archive (1,159 lines). Do not edit it for normal updates; it keeps the original full detail for reference.
5. Detailed API/runbook information stays in [`../BACKEND_REFERENCE.md`](../BACKEND_REFERENCE.md) and [`../OPERATIONS.md`](../OPERATIONS.md), with SDK details in [`../../sdk/README.md`](../../sdk/README.md).
