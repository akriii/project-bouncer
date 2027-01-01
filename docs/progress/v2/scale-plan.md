# v2 Production Scale & Capacity Plan

**Status:** drafted 2026-12-18, not started. Production scale companion to v2 features; free Render plan is demo/pilot only.

Bouncer currently runs on Render **free** plan: `bouncer-api` (512 MB RAM, 0.1 CPU, 1 instance, sleeps after 15 min idle) and `bouncer-redis` (25 MB, in-memory only, no AOF, `noeviction`). Free tier can demo dozens to a few hundred simulated visitors; it **cannot host a 100k–500k visitor drop**.

## Capacity Reference (order-of-magnitude estimates)

| Concurrent waiting visitors | Redis state (≈0.5–1 KB/visitor) | Render backend impact |
|---|---|---|
| 100–300 | < 1 MB | Fine on free tier (demo) |
| 10k | ~5–10 MB | ~10k live WebSockets exceeds free 512 MB / 0.1 CPU |
| 30k–40k | ~15–30 MB | Hits free Redis 25 MB cap (`noeviction` → write errors → 503s) |
| 100k | ~50–100 MB | Needs paid Redis + multi-replica compute |
| 500k | ~250–500 MB | Needs sized Redis + autoscaled replicas + fan-out rework |

Per-visitor Redis cost: `session:{uuid}` hash (~250–350 B) + `active_sessions:{client}` ZSET entry (~100 B) + lane queue/pool entry (~70 B). Admission-window keys are short-lived/small. Verify numbers with load test and `INFO MEMORY`.

## Problems and Tackles

### P1. Free compute/RAM limits — subscription/cost problem

- **Why it breaks:** free web 512 MB / 0.1 vCPU / 1 instance; baseline Python+FastAPI RSS ~120–180 MB; each open WebSocket ~20–40 KB caps concurrent connections in low thousands. 0.1-CPU event loop handles only low hundreds of `/join` req/s (each does ~5–8 Redis round trips + JWT verify/sign). Free Redis caps 25 MB.
- **Tackle:** move to paid Render before real traffic: always-on web instance(s) with adequate RAM/CPU and horizontal replicas/autoscaling (backend already replica-safe: shared Lua admission, heartbeat sessions, Redis pub/sub); paid Redis sized to expected peak (~100–200 MB for 100k, ~0.5 GB for 500k) with AOF. Add paid `preDeployCommand` migrations back. Tie capacity tiers/cost to Step 5 billing model.

### P2. WebSocket broadcast fan-out is O(connections) per drain tick (architectural)

- **Why it breaks:** `services/connection_manager.py::_dispatch` iterates every active connection on each `queue_progress`/`event_live` message; worker admits on 50 ms tick → up to ~20 broadcasts/sec while queue busy (more with lanes/tenants). At 5k waiting users = ~100k `send_json` calls/sec on one event loop → CPU saturates/sockets stall. Every replica receives every tenant's messages on single global `bouncer_channel` and filters locally.
- **Tackle (choose after benchmarking):**
  1. **Coalesce updates** — flush position deltas on fixed cadence (every 1–2s) instead of per drain tick, bounding message rate independent of admission rate.
  2. **Scope pub/sub** — subscribe per `(client,event,lane)` channel (or tenant) so replicas ignore unrelated traffic and fan-out only to sockets that care.
  3. **Shard sockets across replicas** — route WS for tenant/event/lane to subset of replicas (sticky/consistent hash) so each replica holds/fans out only its slice.
  4. **Polling alternative for huge queues** — lightweight periodic position polling (every 2–3s) per waiting client; predictable O(1) Redis ops/user/interval, no server push fan-out.
  - Also fewer worker ticks/per-event timers so idle lanes don't run Lua every 50 ms.

### P3. No edge protection — bot floods/DDoS hit Python origin first

- **Why it breaks:** Tier 2 WAF runs inside `/join`, so blocked bot already consumed request slot/CPU; protects `/join`, not client storefront; no volumetric/HTTP flood protection. 100k-bot flood saturates free instance CPU before Tier 2 helps real visitors.
- **Tackle:** put **Cloudflare** in front of API (keep Render origin hidden/allow-listed to Cloudflare): CDN/TLS, WAF rules, L7 rate limiting, bot management, Turnstile at edge for suspicious traffic. Existing `CF-Connecting-IP` handling (`PLATFORM_CLIENT_IP_HEADER`, `TRUSTED_PROXY_CIDRS`) already supports Cloudflare as trusted proxy. Static frontend already on Vercel CDN; protect `bouncer-api` + WS endpoints same way. (In-app Tier 2 Turnstile hardening is separate v1 work.)

### P4. Free-plan sleep + cold start and no Redis persistence

- **Why it breaks:** after 15 min idle web sleeps; first visitors wait ~1 min cold start or timeout/stuck waiting room. Free Redis no AOF → restart mid-drop wipes queues/pools/sessions.
- **Tackle:** always-on paid web + AOF-backed paid Redis before real drop. Stopgap demos: scheduled uptime ping / pre-warm before known drop time. Document that Redis restart mid-drop means visitors rejoin.

### P5. Single-process background loops at many tenants

- **Why it breaks:** dispatcher loops every active client × event × lane every 50 ms (2 Lua evals/lane); scheduler loops every client every second. Fine for handful; at 100+ clients thousands of Redis evals/sec on one event loop. Stages (v2) multiply this further.
- **Tackle:** shard tenants across replicas (each owns subset) or per-tenant timers/leases; use stage guardrails (poll only open/live/non-empty stages); bound via `MAX_EVENTS_PER_CLIENT`/stage limit; revisit when tenants grow.

### P6. Supabase pool sizing as replicas grow

- **Why it breaks:** not first bottleneck (Postgres hit only config-cache misses + admin/dashboard), but connection budget `replicas × (DB_POOL_SIZE + DB_MAX_OVERFLOW)`; scaling replicas without revisiting exhausts Supabase transaction pooler.
- **Tackle:** recompute pool budget from §4.4 pooling guidance before horizontal scaling; keep transaction pooler (`:6543`) + `NullPool` path.

## Recommended Production Sequence

1. **Phase A — Paid pilot readiness:** paid always-on web plan + paid Redis sized to expected peak with AOF; migrations via paid `preDeployCommand`; Cloudflare in front of `bouncer-api`; add/run load-test harness (`backend/tests/load/` k6/Locust style already present: `/join` + WS + metrics) and measure real per-session Redis memory (`INFO MEMORY`) + breaking points.
2. **Phase B — Fan-out rework:** implement coalesced updates + scoped channels (and/or sharding/polling); rerun load tests at 1k/10k/50k simulated waiting users; verify event-loop lag, WS error rates, Redis memory.
3. **Phase C — Multi-tenant scale/ops:** tenant-sharded dispatchers, multi-replica/autoscaling, alerting on Redis memory %, event-loop lag, WS error rate, admission lag; finalize capacity/pricing tiers with billing.
4. **Until then:** keep free tier demo/pilot only (small concurrency); do not claim 100k drop capacity in marketing until Phase A+B verified.

See [`../v1/infrastructure-history.md`](../v1/infrastructure-history.md) section 4.12 for the load-test harness, scenarios, local verification, and cloud caveats.
