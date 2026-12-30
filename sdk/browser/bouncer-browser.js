/**
 * Bouncer browser SDK.
 *
 * Storefronts use this after their backend has authenticated the visitor and
 * signed a short-lived `pre_auth_assertion` (and, for Tier 3, an intent
 * token). It redirects the browser to Bouncer's waiting room; the waiting room
 * exchanges the assertion for a fast-pass token, strips secrets from the URL,
 * and joins the queue.
 *
 * No tenant secret ever belongs in browser code.
 */

export class BouncerBrowserError extends Error {
  constructor(message, { status = null, payload = null } = {}) {
    super(message);
    this.name = "BouncerBrowserError";
    this.status = status;
    this.payload = payload;
  }
}

export function buildWaitingRoomUrl({
  waitingRoomUrl = `${globalThis.location?.origin || ""}/waiting-room`,
  clientId,
  eventId,
  returnTo,
  preAuthToken,
  preAuthAssertion,
  intentToken,
} = {}) {
  if (!clientId) throw new TypeError("clientId is required");
  if (!waitingRoomUrl) throw new TypeError("waitingRoomUrl is required");
  const url = new URL(waitingRoomUrl, globalThis.location?.href);
  url.searchParams.set("client_id", clientId);
  const optional = {
    event_id: eventId,
    return_to: returnTo,
    pre_auth_token: preAuthToken,
    pre_auth_assertion: preAuthAssertion,
    intent_token: intentToken,
  };
  for (const [key, value] of Object.entries(optional)) {
    if (value) url.searchParams.set(key, value);
  }
  return url.toString();
}

export async function exchangePreAuthAssertion({
  apiBase,
  clientId,
  assertion,
  fetchImpl = globalThis.fetch,
} = {}) {
  if (!apiBase) throw new TypeError("apiBase is required");
  if (!clientId) throw new TypeError("clientId is required");
  if (!assertion) throw new TypeError("assertion is required");
  if (typeof fetchImpl !== "function") {
    throw new TypeError("A fetch implementation is required");
  }
  const base = String(apiBase).replace(/\/+$/, "");
  const response = await fetchImpl(`${base}/login`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      Authorization: `Bearer ${assertion}`,
    },
    body: JSON.stringify({ client_id: clientId }),
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((item) => item?.msg || String(item)).join("; ")
          : `Bouncer login failed (${response.status})`;
    throw new BouncerBrowserError(message, {
      status: response.status,
      payload,
    });
  }
  return payload;
}

/**
 * Redirect the visitor to Bouncer's waiting room.
 *
 * Pass `preAuthAssertion` (recommended) or an already-exchanged
 * `preAuthToken`/fastPass token, plus `intentToken` for Tier 3 drops. The
 * waiting room performs the assertion exchange, so the storefront origin does
 * not need CORS access to the Bouncer API.
 */
export function startWaitingRoom({
  waitingRoomUrl,
  clientId,
  eventId,
  returnTo,
  assertion,
  preAuthAssertion,
  preAuthToken,
  fastPass,
  intentToken,
  navigate = true,
  location = globalThis.location,
} = {}) {
  const url = buildWaitingRoomUrl({
    waitingRoomUrl: waitingRoomUrl || `${location?.origin || ""}/waiting-room`,
    clientId,
    eventId,
    returnTo,
    preAuthToken: preAuthToken || fastPass,
    preAuthAssertion: preAuthAssertion || assertion,
    intentToken,
  });
  if (navigate && location) {
    if (typeof location.assign === "function") {
      location.assign(url);
    } else {
      location.href = url;
    }
  }
  return url;
}

export default {
  BouncerBrowserError,
  buildWaitingRoomUrl,
  exchangePreAuthAssertion,
  startWaitingRoom,
};
