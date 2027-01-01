/**
 * Bouncer server-side SDK for Node.js.
 *
 * Signs client pre-auth assertions and Tier 3 intent tokens, verifies entry
 * tickets, and calls Bouncer's login/redemption endpoints. Uses only Node
 * built-ins (node:crypto + fetch), so there are no runtime dependencies.
 */

import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";

export const DEFAULT_TTL_SECONDS = 300;
export const INTENT_MAX_TTL_SECONDS = 900;
export const PRE_AUTH_TYPE = "pre_auth_assertion";
export const PRE_AUTH_AUDIENCE = "bouncer:pre-auth";
export const INTENT_TYPE = "pre_cart_intent";
export const ENTRY_TICKET_TYPE = "entry_ticket";

export class BouncerSdkError extends Error {
  constructor(message) {
    super(message);
    this.name = "BouncerSdkError";
  }
}

export class EntryTicketError extends BouncerSdkError {
  constructor(message) {
    super(message);
    this.name = "EntryTicketError";
  }
}

export class BouncerApiError extends BouncerSdkError {
  constructor(message, { statusCode = null, payload = null } = {}) {
    super(message);
    this.name = "BouncerApiError";
    this.statusCode = statusCode;
    this.payload = payload;
  }
}

function requireText(value, name) {
  if (typeof value !== "string" || value.trim() === "") {
    throw new TypeError(`${name} must be a non-empty string`);
  }
  return value;
}

function base64Url(input) {
  return Buffer.from(input).toString("base64url");
}

function signJwt(payload, secret) {
  const header = base64Url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const body = base64Url(JSON.stringify(payload));
  const data = `${header}.${body}`;
  const signature = createHmac("sha256", secret).update(data).digest("base64url");
  return `${data}.${signature}`;
}

function decodeJsonSegment(segment) {
  try {
    return JSON.parse(Buffer.from(segment, "base64url").toString("utf8"));
  } catch {
    throw new EntryTicketError("Malformed JWT segment");
  }
}

function verifyJwtSignature(token, secret) {
  if (typeof token !== "string") throw new EntryTicketError("Missing token");
  const parts = token.split(".");
  if (parts.length !== 3) throw new EntryTicketError("Malformed token");
  const header = decodeJsonSegment(parts[0]);
  if (header.alg !== "HS256") throw new EntryTicketError("Unsupported token algorithm");
  const data = `${parts[0]}.${parts[1]}`;
  const expected = createHmac("sha256", secret).update(data).digest();
  let actual;
  try {
    actual = Buffer.from(parts[2], "base64url");
  } catch {
    throw new EntryTicketError("Malformed token signature");
  }
  if (actual.length !== expected.length || !timingSafeEqual(actual, expected)) {
    throw new EntryTicketError("Invalid token signature");
  }
  return decodeJsonSegment(parts[1]);
}

export function signPreAuthAssertion(
  secret,
  clientId,
  subject,
  { email, ttlSeconds = DEFAULT_TTL_SECONDS, now } = {}
) {
  requireText(secret, "secret");
  requireText(clientId, "clientId");
  requireText(subject, "subject");
  if (!(ttlSeconds > 0)) throw new RangeError("ttlSeconds must be positive");
  const issuedAt = Math.floor(now ?? Date.now() / 1000);
  const payload = {
    type: PRE_AUTH_TYPE,
    client_id: clientId,
    sub: subject,
    aud: PRE_AUTH_AUDIENCE,
    iat: issuedAt,
    exp: issuedAt + ttlSeconds,
  };
  if (email) payload.email = email;
  return signJwt(payload, secret);
}

export function signIntentToken(
  secret,
  clientId,
  subject,
  { eventId = "default", ttlSeconds = DEFAULT_TTL_SECONDS, now, jti } = {}
) {
  requireText(secret, "secret");
  requireText(clientId, "clientId");
  requireText(subject, "subject");
  if (!(ttlSeconds > 0)) throw new RangeError("ttlSeconds must be positive");
  if (ttlSeconds > INTENT_MAX_TTL_SECONDS) {
    throw new RangeError(
      `ttlSeconds must not exceed ${INTENT_MAX_TTL_SECONDS} seconds`
    );
  }
  const issuedAt = Math.floor(now ?? Date.now() / 1000);
  const payload = {
    type: INTENT_TYPE,
    client_id: clientId,
    sub: subject,
    event_id: eventId || "default",
    jti: jti || randomUUID().replaceAll("-", ""),
    iat: issuedAt,
    exp: issuedAt + ttlSeconds,
  };
  return signJwt(payload, secret);
}

export function verifyEntryTicket(
  token,
  secretOrSecrets,
  { clientId, now } = {}
) {
  const secrets = Array.isArray(secretOrSecrets)
    ? secretOrSecrets
    : [secretOrSecrets];
  if (secrets.length === 0) throw new EntryTicketError("No tenant secret configured");

  let payload = null;
  for (const secret of secrets) {
    try {
      payload = verifyJwtSignature(token, secret);
      break;
    } catch (error) {
      if (error instanceof EntryTicketError) continue;
      throw error;
    }
  }
  if (!payload) throw new EntryTicketError("Invalid entry ticket signature");

  const nowSeconds = Math.floor(now ?? Date.now() / 1000);
  if (typeof payload.exp !== "number" || payload.exp <= nowSeconds) {
    throw new EntryTicketError("Entry ticket has expired");
  }
  if (payload.type !== ENTRY_TICKET_TYPE) {
    throw new EntryTicketError("Not an entry ticket");
  }
  if (clientId !== undefined && payload.client_id !== clientId) {
    throw new EntryTicketError("Entry ticket does not match clientId");
  }
  return payload;
}

async function requestJson(
  url,
  { method = "GET", payload, headers = {}, fetchImpl = globalThis.fetch } = {}
) {
  if (typeof fetchImpl !== "function") {
    throw new BouncerSdkError("A fetch implementation is required");
  }
  const response = await fetchImpl(url, {
    method,
    headers: {
      Accept: "application/json",
      ...(payload !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: payload !== undefined ? JSON.stringify(payload) : undefined,
  });
  const text = await response.text();
  let parsed = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && "detail" in parsed
        ? parsed.detail
        : parsed;
    const message =
      typeof detail === "string" && detail
        ? detail
        : `Bouncer API returned ${response.status}`;
    throw new BouncerApiError(message, {
      statusCode: response.status,
      payload: parsed,
    });
  }
  return parsed ?? {};
}

export async function exchangePreAuthAssertion(
  apiBase,
  clientId,
  assertion,
  { timeoutMs = 10000, fetchImpl } = {}
) {
  requireText(apiBase, "apiBase");
  requireText(clientId, "clientId");
  requireText(assertion, "assertion");
  return requestJson(`${apiBase.replace(/\/+$/, "")}/login`, {
    method: "POST",
    payload: { client_id: clientId },
    headers: { Authorization: `Bearer ${assertion}` },
    fetchImpl: withTimeout(fetchImpl, timeoutMs),
  });
}

export async function redeemEntryTicket(
  apiBase,
  ticket,
  { timeoutMs = 10000, fetchImpl } = {}
) {
  requireText(apiBase, "apiBase");
  requireText(ticket, "ticket");
  return requestJson(`${apiBase.replace(/\/+$/, "")}/tickets/redeem`, {
    method: "POST",
    payload: { ticket },
    fetchImpl: withTimeout(fetchImpl, timeoutMs),
  });
}

function withTimeout(fetchImpl, timeoutMs) {
  const impl = fetchImpl || globalThis.fetch;
  if (typeof impl !== "function" || !timeoutMs) return impl;
  return (url, options = {}) =>
    impl(url, { ...options, signal: AbortSignal.timeout(timeoutMs) });
}

export function buildWaitingRoomUrl(
  baseUrl,
  {
    clientId,
    eventId,
    returnTo,
    preAuthToken,
    preAuthAssertion,
    intentToken,
  } = {}
) {
  requireText(baseUrl, "baseUrl");
  requireText(clientId, "clientId");
  const url = new URL(baseUrl);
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
