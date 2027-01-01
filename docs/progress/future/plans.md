# Future Plans & Add-ons

Ideas and original roadmap items kept for context. Active order of work is in [`../current-focus.md`](../current-focus.md), [`../v2/plan.md`](../v2/plan.md), and [`../v3/README.md`](../v3/README.md).

## Stage Billing Add-on (Future, after v2 core)

- Default v2 limit is 5 active stages per client.
- Future add-on idea: e.g. **+USD 10/month for another 5 stages**, for clients operating additional websites.
- Eventually plan-based stage limits and entitlement checks; not part of initial v2 implementation.
- Billing subscription/tier lifecycle must validate existing stages before plan changes (v2 design).

## Original Product Roadmap (Historical Context)

> The original Phase 4–7 roadmap is kept for context only. Phase numbers are not the same as Step numbers (for example Phase 5 overlaps Steps 2 and 3). Step 4/new tiers are a Section 5 item postponed until after v1.

- **Phase 4:** Continue on existing React + Vite app in `frontend/` (do not initialize a new frontend repo). Next UI work: client dashboard and marketing landing page, the `useBouncer` React SDK, and God Mode split-screen demo (Phases 5–7).
- **Phase 5:** Build the Client Dashboard (managing keys, event toggles, metrics) and Marketing Landing Page. *(Largely completed in v1 Step 2/3; see v1 status.)*
- **Phase 6:** Build the `useBouncer` React SDK for easy client integration. *(Basic browser/Python/Node SDKs exist; React hook SDK still future.)*
- **Phase 7:** Set up the "God Mode" split-screen demo to showcase the real-time shuffle to prospective clients. *(Still future.)*

## Other Candidate Future Work

- Real payment gateway integration to replace/automate the current manual DuitNow QR + bank transfer proof flow (v1 uses manual admin approval).
- Production-scale paid infrastructure + Cloudflare edge (see [`../v2/scale-plan.md`](../v2/scale-plan.md)).
- React `useBouncer` SDK and God Mode demo.
- Stage/event-level analytics and richer WAF rejection dashboards (Tier 2 logging groundwork starts in v1).
- Advanced stage quota/billing packs as described above.
