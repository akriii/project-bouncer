# Bouncer SDKs

Official helper SDKs for connecting a storefront to Bouncer.

| SDK | Path | Runtime | Purpose |
|---|---|---|---|
| Python server | `sdk/python/` | Python 3.9+ (`pyjwt`) | Sign pre-auth assertions and Tier 3 intent tokens, verify/redeem entry tickets, build handoff URLs. |
| Node server | `sdk/node/` | Node 18+ (no dependencies) | Same contract for JavaScript/TypeScript backends. |
| Browser | `sdk/browser/` | Any modern browser (ES module) | Redirect a visitor to Bouncer's waiting room with signed handoff parameters. |

A tenant's `secret_key` must stay on the server. Browser code only ever receives
short-lived signed tokens (and the public `client_id`).

## How the signed handoff works (Option A)

1. Your storefront authenticates the visitor using whatever identity system you
   already have (session cookie, Auth0, Cognito, Supabase, your own database).
2. Your backend signs a short-lived `pre_auth_assertion` JWT (default 300s) with
   your Bouncer tenant `secret_key`:
   ```python
   from bouncer_sdk import sign_pre_auth_assertion, sign_intent_token

   assertion = sign_pre_auth_assertion(
       BOUNCER_SECRET, CLIENT_ID, subject=user_id, ttl_seconds=300
   )
   intent = sign_intent_token(  # Tier 3 drops only
       BOUNCER_SECRET, CLIENT_ID, subject=user_id,
       event_id="default", ttl_seconds=300
   )
   ```
3. Your storefront redirects the browser to Bouncer's waiting room, either
   directly or through the browser SDK:
   ```js
   import { startWaitingRoom } from "./bouncer-browser.js"; // copy from sdk/browser/

   startWaitingRoom({
     waitingRoomUrl: "https://your-bouncer-frontend.example/waiting-room",
     clientId: CLIENT_ID,
     assertion,
     intentToken: intent, // omit unless Tier 3 is enabled
     returnTo: "https://your-store.example/checkout",
     eventId: "default",
   });
   ```
4. The waiting room reads the parameters, strips them from the URL with
   `history.replaceState`, and exchanges `pre_auth_assertion` at `POST /login`.
   That exchange runs on Bouncer's waiting-room origin, so your storefront does
   not need CORS access to the Bouncer API. Bouncer verifies the assertion with
   the tenant secret (including the 24h rotation grace window) and returns a
   tenant-bound fast-pass token.
5. The waiting room calls `POST /join` with `Authorization: Bearer <fast_pass>`
   and, for Tier 3, `X-Intent-Token: <intent_token>`.
6. When cleared, Bouncer redirects to `returnTo` with `?bouncer_ticket=<jwt>`.
   Your backend verifies and redeems the entry ticket:
   ```python
   from bouncer_sdk import verify_entry_ticket, redeem_entry_ticket

   payload = verify_entry_ticket(ticket, BOUNCER_SECRET, client_id=CLIENT_ID)
   redeem_entry_ticket(API_BASE, ticket)  # single-use replay defence
   ```

If you prefer to exchange the assertion on your own server, call
`exchange_pre_auth_assertion(api_base, client_id, assertion)` and hand off
`pre_auth_token=<fast_pass>` instead of `pre_auth_assertion=...`. The waiting
room accepts `pre_auth_token` (and legacy `token`) too.

## Python SDK

Copy `sdk/python/bouncer_sdk/` into your project or install it:

```bash
pip install -e sdk/python
```

Available helpers:

- `sign_pre_auth_assertion(secret, client_id, subject, *, email=None, ttl_seconds=300)`
- `sign_intent_token(secret, client_id, subject, *, event_id="default", ttl_seconds=300, jti=None)` — `ttl_seconds` is capped at 900 seconds (Bouncer rejects longer-lived intent tokens).
- `verify_entry_ticket(token, secret_or_secrets, *, client_id=None)`
- `redeem_entry_ticket(api_base, ticket)`
- `exchange_pre_auth_assertion(api_base, client_id, assertion)`
- `build_waiting_room_url(base_url, *, client_id, event_id=None, return_to=None, pre_auth_token=None, pre_auth_assertion=None, intent_token=None)`

## Node SDK

Copy `sdk/node/` into your project or install locally:

```bash
npm install ./sdk/node
```

```js
import {
  signPreAuthAssertion,
  signIntentToken,
  verifyEntryTicket,
  redeemEntryTicket,
  exchangePreAuthAssertion,
  buildWaitingRoomUrl,
} from "@bouncer/node";
```

It uses only `node:crypto` and global `fetch`, so it has no runtime
dependencies.

## Browser SDK

Copy `sdk/browser/bouncer-browser.js` into your frontend or install locally:

```bash
npm install ./sdk/browser
```

Exports:

- `startWaitingRoom(options)` — build the handoff URL and redirect.
- `buildWaitingRoomUrl(options)` — build the URL without navigating.
- `exchangePreAuthAssertion(options)` — optional browser-side `/login` call if
  you want to exchange before redirecting (requires CORS for your origin).

## Compatibility notes

- `allowed_origins` on the tenant drop config must contain **origins only**
  (`scheme://host[:port]`), e.g. `https://shop.example`. `redirect_url` may
  include a path (`https://shop.example/checkout`). Bouncer rejects origins with
  paths, queries, fragments, credentials, or wildcards with a clear `422`.
- The tenant's `secret_key` signs pre-auth assertions, Tier 3 intent tokens and
  entry tickets. Rotation keeps the previous secret valid for 24 hours for
  verification; dashboard login and new entry-ticket signatures use the current
  secret.
- Tier 3 intent tokens must include `exp`; Bouncer caps their remaining lifetime
  at 15 minutes (900 seconds) and keeps the single-use `jti` nonce until expiry.
- Pre-auth assertions are accepted at `POST /login` even when global Supabase
  visitor auth is not configured. Supabase access tokens remain supported as a
  backward-compatible option.

## Tests

```bash
# Python SDK
python -m unittest discover -s sdk/python/tests -t sdk/python

# Node + browser SDKs
cd sdk/node && npm test
cd ../browser && npm test
```
