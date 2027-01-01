# Version 2 — Approved Plan (Not Implemented Yet)

**Status:** plan approved 2027-01-01 (all architecture review recommendations approved). No v2 code has been written; v1 Tier 2 hardening is the active priority first. Original source section: 4.29.

**Goal:** client-owned multi-stage drops with pre-auth priority, lane-aware Grand Shuffle, client-only Stop & Reset, configurable live TTL, and production hardening.

## Confirmed and Approved Decisions

1. **Stage ownership & limit:** stages belong to each client and represent separate gated parts of its website(s) or separate websites. Default **5 active stages per client**. Future billing add-on: e.g. +USD 10/month for another 5 stages; not part of initial v2.
2. **Stage modes:** `fifo` requires Tier 1; `lottery` requires Tier 3; **`direct`** (approved recommendation) for Tier 2-only Bot Shield clients — WAF-cleaned traffic gets an immediate ticket with no queue/pool. Tier 2 WAF stays tenant-wide automatic. (Tier 2 hardening itself is v1 work, not v2.)
3. **FIFO stages:** reject `/join` before `start_time` with clear "queue opens at …" response; queue opens at `start_time`; worker refuses admission before `start_time`.
4. **Lottery stages:** holding pool opens at `pre_auth_opens_at = start_time - pre_auth_window_hours`; reject `/join` before that. At `start_time`, auto-start runs Grand Shuffle if `auto_start=true`; otherwise client triggers Go Live manually.
5. **Fast-pass scope:** stage-bound fast-pass tokens by default. Storefront backend re-signs a stage-specific pre-auth assertion/fast pass for each gate using the same visitor identity.
6. **Process rate:** one shared per-stage `process_rate` budget across `fast_lane` and `auth_queue`. **Fairness (approved):** when both lanes are non-empty, split with guaranteed standard share — proposed starting point **80% fast lane / 20% standard lane**, weights tunable; when one lane is empty it gets full budget. Prevents standard-queue starvation.
7. **Stop & Reset:** client-only (no admin parity), only for stages with `queue_mode=lottery` and Tier 3 entitlement. All not-yet-admitted visitors in both `auth_queue` and `fast_lane` return to holding pool preserving priority classification; already-issued entry tickets remain valid.
8. **Stage vs website origin:** multiple stages may share the **same** `website_origin` (for example `login` + `checkout` on one storefront); `website_origin` is a safety binding, not unique key. A stage configured for one origin cannot be used by another origin. Stage limit counts all active stages.
9. **Plan/tier lifecycle:** onboarding/workspace provisioning creates a default stage; admin plan/tier changes validate existing stages and **block removing a tier required by an existing stage** until the client archives/converts those stages. Future stage limits derived from plan.
10. **TTL expiry semantics:** auto-pause equivalent to Stop & Reset preserving fast/standard pool partitions; clear "paused due to TTL" state in dashboard and waiting room; **no automatic Go Live restart**; manual Go Live resumes; existing entry tickets remain valid. FIFO stages do not use Go-Live TTL.
11. **Cross-stage pre-auth:** `/login` accepts `stage_id` and enforces stage pre-auth window for **both** FIFO and lottery stages, including Tier 3-only clients (v1 currently only enforces window when Tier 1 active). Fast-pass TTL bounded to stage start + grace and stage-bound; storefront re-signs between gates.
12. **Performance guardrails:** worker/scheduler poll only stages that are open, live, or non-empty; cache stage config; avoid scanning every stage every 50 ms. Free Render infrastructure stays demo/pilot only.
13. **Migration/naming compatibility:** public APIs/UI use **stage**; `event_id` stays internal Redis key segment + legacy URL alias; migration `0006` backfills existing drops into default stage; legacy `/client/config` maps to default stage. Stage `website_origin` becomes authoritative; tenant `allowed_origins` kept only as compatibility/deprecation field. Validate `stage_id` with safe segment grammar.
14. **Delivery split (approved):** v2.0 stage foundation + pre-auth priority first; v2.1 Stop & Reset + configurable live TTL next; v2.2 future stage billing add-on.

## Core Architecture

- Replace single-drop assumption with client-owned **stages** (for example `login`, `checkout`).
- Each stage owns: identifier, name, `website_origin`, `redirect_url`, `queue_mode`, `start_time`, `pre_auth_window_hours`, `auto_start`, `process_rate`, `live_ttl_hours`, queues/pools, metrics, live state, paused state, lock, audit history.
- One live state per stage; multiple stages of same client may be live independently (remove v1 one-live-event-per-client restriction).
- **Post-live lane behavior:** Tier 1 clients use `fast_lane`/`auth_queue`; Tier 3-only clients use direct release with priority group released first.

## Stage Website/Origin Binding

- Each stage requires exact `website_origin`; `redirect_url` must be on same origin; multiple stages may share one origin.
- `/join` resolves requested stage and validates `return_to` against that stage's origin only; unknown stages, foreign tenants, origin mismatch rejected with 400/403.
- Entry tickets include stage ID + validated return origin so storefront verifies expected stage.
- A different website needs a separate stage within limit.

## Pre-Auth Priority & Lane-Aware Grand Shuffle

- Valid fast-pass puts visitor in priority class for both FIFO and lottery stages:
  - FIFO: `fast_lane` directly.
  - Lottery pre-live: fast-lane holding-pool partition.
  - Lottery post-live: `fast_lane`.
- Without fast pass: FIFO `auth_queue`; lottery pre-live standard pool partition; lottery post-live `auth_queue`.
- Split holding pools per stage:
  - `lottery_pool:{client}:{stage}:fast_lane`
  - `lottery_pool:{client}:{stage}:auth_queue`
- Session hashes store `lane=holding_pool` and `priority_lane=fast_lane|auth_queue`; dashboard shows holding pool total + fast-lane + standard breakdown.
- Grand Shuffle reads both partitions, shuffles each independently with `SystemRandom`, then:
  - Tier 1 clients: enqueue fast-lane group into `fast_lane`, standard group into `auth_queue`; update each session's `lane`; publish per-group WS transitions so waiting room reconnects to correct lane.
  - Tier 3-only direct release: issue fast-lane group tickets first, then standard group.
- Shared per-stage rate budget uses approved fairness split (default 80/20 when both non-empty).
- WS lane transitions target fast-lane/standard groups correctly.

## Timing Rules & Fast-Pass TTL

- Each stage owns `start_time`, `pre_auth_window_hours`, `auto_start`, `pre_auth_opens_at`.
- `/login` accepts `stage_id`; pre-auth window enforced per stage for both FIFO and lottery including Tier 3-only.
- `/join` accepts `stage_id` (`event_id` internal key segment/alias):
  - FIFO: rejected before `start_time`; queue opens at `start_time`; worker refuses admission before start.
  - Lottery: rejected before `pre_auth_opens_at`; holding pool accepts from `pre_auth_opens_at`; Go Live at `start_time` if auto-start else manual.
  - Stopped/paused lottery stage keeps accepting visitors into holding pool partitions.
- Fast-pass TTL aligned to stage pre-auth window/start time (through stage start plus grace) instead of fixed 48h; re-issuable while pre-auth window open; carries stage/pre-auth claims; remains stage-bound and bounded to sensible maximum; storefront re-signs stage assertion using same visitor identity.
- Resolves v1 limitations: FIFO admitted immediately despite future start; pre-auth only gated `/login` not `/join`; 48h fixed TTL; shared client-wide `start_time`; Tier 3-only pre-auth window not enforced.

## Stop & Reset (Lottery Stages Only, v2.1)

1. Acquire per-stage control lock; set `event_paused` marker; admission Lua/worker atomically refuse new admissions.
2. Delete stage live flag and live metadata.
3. Move `auth_queue` members to standard holding-pool partition and `fast_lane` members to fast-lane holding-pool partition; update sessions `lane=holding_pool` preserving `priority_lane`; refresh session TTL; skip stale sessions.
4. Clear queues and admission windows.
5. Publish WS lane transitions so waiting room reconnects to holding pool and shows pending lottery state.
6. New `/join` visitors enter correct holding-pool partition based on fast pass.
7. Audit stop action with moved/skipped counts.
8. Next Go Live shuffles both partitions independently again.
9. **Sequencing:** partition/session-priority fields are built in v2.0 stage foundation; Stop & Reset endpoint/control ships in v2.1.

## Configurable Live TTL (v2.1)

- Per lottery stage `live_ttl_hours`, default **24**, allowed **1–168 hours**.
- Go Live sets `event_active` expiry from stage setting and writes `live_meta` (`started_at`, `expires_at`, `ttl_hours`); Go-Live result and metrics expose expiry/countdown.
- Scheduler triggers automatic Stop & Reset / auto-pause at expiry preserving pool partitions.
- Auto-pause shows "paused due to TTL" in dashboard/waiting room; does not auto re-Go-Live; manual Go Live resumes; existing tickets remain valid.
- Dashboard shows live countdown + paused/stopped state. FIFO has no Go-Live TTL.

## Data, Redis, API, Dashboard, SDK Plan

- **DB migration `0006`:** evolve `drops` into stage records (or add stages) with `stage_key`/`event_id`, `name`, `queue_mode` (`fifo`/`lottery`/`direct`), `website_origin`, `redirect_url`, timing fields, `live_ttl_hours`, active/archived status, timestamps; backfill existing default drop into default stage (mode derived from tiers); unique `(client_id,event_id)`; validate `stage_id`. Legacy links compatible.
- **Redis:** stage-scoped config hash (cached, only active/open/live/non-empty stages polled), queues, two holding-pool partitions, live meta, paused marker, per-stage locks; tenant config keeps tiers, secrets, token version, stage list.
- **Naming:** public APIs/UI use stage; `event_id` internal alias; legacy `/client/config` maps to default stage.
- **Client APIs:** stage CRUD/archive; stage-scoped config, Go Live, Stop Drop, Flush, Metrics; stage limit in responses; `stage_id` accepted by `/login`, `/join`; waiting room accepts `stage_id`/`event_id`.
- **Billing/tier validation:** onboarding/provisioning create default stage; admin plan/tier changes reject removing tier required by active stage until archived/converted.
- **Admin APIs/UI:** stage list/status per client, aggregate counts; no admin queue flush; client-only Stop & Reset.
- **Client dashboard:** Stages management page, stage selector, per-stage setup/controls/overview, holding pool breakdown, live countdown, Stop & Reset for lottery stages, stage-aware integration snippets.
- **SDKs/waiting room:** stage param in URLs, stage claim in pre-auth assertions/entry tickets, stage-specific re-signing between gates, lane transitions for fast/standard/holding-pool.

## Recommended Implementation Phases

1. **v2.0 — Stage foundation + pre-auth priority (first release):**
   - Migration `0006`, stage CRUD/archive, 5-active default limit, mode/tier validation including `direct`, origin binding with same-origin multi-stage, default-stage backfill, `stage_id` validation.
   - Stage-scoped Redis config/projection, tenant stage list, active-stage-only scheduler/worker scanning, legacy `event_id`/`/client/config` compatibility.
   - Stage-aware `/login`, `/join`, waiting room, SDKs; per-stage timing; FIFO pre-start rejection; lottery pool opens `pre_auth_opens_at`; worker no-admission before start; pre-auth window both tiers; stage-bound fast-pass TTL/claims; cross-stage re-signing.
   - Partitioned holding pools; fast-pass priority for Tier 1 + Tier 3; lane-aware independent Grand Shuffle; shared per-stage process-rate fairness; multiple live stages; WS lane transitions.
   - Client Stages UI + selector + per-stage setup/controls/overview/integration snippets; admin stage visibility; docs/tests.
2. **v2.1 — Stop & Reset + configurable live TTL:**
   - `event_paused` marker/per-stage lock, client-only Stop & Reset for Tier 3 lottery stages, move queues to partitioned pools preserving priority, WS transitions, audit, idempotency.
   - `live_ttl_hours` (default 24, range 1–168), `live_meta`, countdown, scheduler auto-pause (no auto restart), paused UI, tests.
3. **v2.2 — Stage billing add-on (future):**
   - Extra active-stage packs (+USD 10/month for another 5 stages), plan-based stage limits/entitlements. Not part of initial v2.
4. Cross-cutting frontend/SDK/docs/admin/tests delivered with each capability phase.

## Planned Verification Coverage

- Stage CRUD, stage limit across origins, tier-mode permissions (including `direct`), same-origin multiple stages, origin mismatch, cross-tenant stage rejection.
- Plan/tier change validation; default-stage creation during onboarding/provisioning.
- Per-stage login/join timing, FIFO pre-start reject, lottery pool open, manual/auto Go Live, worker no-admission before start, `/login` window for Tier 3-only stages.
- Fast-pass TTL/window bounds, stage-bound token rejection, cross-stage re-signing, fast lane in FIFO + lottery, split holding pools, independent lane shuffles, direct-release priority, shared-rate fairness/no standard starvation.
- Stop & Reset preserving priority partitions, joins while paused, repeated stop idempotency, Go Live after stop, TTL auto-pause without auto restart.
- Multiple stages live simultaneously, scheduler/worker only polling active/open/live/non-empty stages, per-stage metrics/dashboard states, WS transitions, migration/backfill + legacy-link compatibility, SDK Python/Node/browser tests.

## Production Scale Companion

See [`scale-plan.md`](./scale-plan.md) for capacity estimates, problems P1–P6, and phased production hardening. Production scale work stays separate from v2 feature releases; free Render plan remains demo/pilot only.
