# Version 3 — Future New Tiers (Tiers 4–6)

**Status:** future, not started. Tiers 1–3 already solve the original core problem. v3 work starts only after v2's stage/lane foundation and billing add-ons are stable.

**Goal:** implement new tier expansions integrated with v2 stage-level limits/timing and plan entitlements.

## Tier 4 — Proof-of-Human Behavioral Engine

- **Problem:** advanced bots use stealth headless browsers (e.g. undetected-chromedriver) to forge browser headers and pass basic WAFs.
- **Solution:** in-browser zero-knowledge Proof-of-Work computational challenge and/or behavioral entropy check (mouse velocity, touch/gyro kinematics, canvas fingerprinting) required before a queue position or entry ticket is issued.
- **Important distinction:** the current active v1 **Tier 2 hardening** (Cloudflare Turnstile, true sliding window, layered limits, one-entry-per-user, rejection logging) upgrades Bot Shield and is **not** Tier 4. Turnstile is a managed challenge; Tier 4 remains the premium behavioral/PoW layer layered on top of Tier 2.

## Tier 5 — Dynamic Dam (Auto-Sensing Flow Control)

- **Problem:** static `process_rate` (e.g. 50/sec) can still crash a client site if payment providers (Stripe/PayPal) or DB queries slow down.
- **Solution:** Bouncer periodically pings client backend health/latency (`/health` or checkout response time). If latency exceeds threshold (e.g. 800 ms), Bouncer automatically downshifts clearance rate (e.g. 50/sec → 10/sec) until recovery, preventing 502/504 Bad Gateway crashes.
- Should integrate with v2 per-stage `process_rate` and shared lane fairness.

## Tier 6 — Geofencing & Datacenter ASN Blocking

- **Problem:** scalpers run automated scripts on cheap cloud instances (AWS, GCP, DigitalOcean, Hetzner, OVH) and from foreign countries.
- **Solution:** autonomous IP intelligence blocking cloud-hosting ASNs while permitting residential ISP connections, plus country/state geofencing for regional ticket events (per stage/event in v2 model).

## Entry Conditions

- v2 stages, pre-auth priority, Stop & Reset, live TTL, and billing add-ons stable.
- Production scale plan sufficient for expected load (see [`../v2/scale-plan.md`](../v2/scale-plan.md)).
- Pricing/plan entitlements defined for new tiers and stage-level limits.
