import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import {
  BouncerApiError,
  ENTRY_TICKET_TYPE,
  EntryTicketError,
  INTENT_TYPE,
  PRE_AUTH_AUDIENCE,
  PRE_AUTH_TYPE,
  buildWaitingRoomUrl,
  exchangePreAuthAssertion,
  redeemEntryTicket,
  signIntentToken,
  signPreAuthAssertion,
  verifyEntryTicket,
} from "./index.js";

function decodePayload(token) {
  return JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString("utf8"));
}

function makeTicket(claims, secret) {
  const header = Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString(
    "base64url"
  );
  const body = Buffer.from(JSON.stringify(claims)).toString("base64url");
  const data = `${header}.${body}`;
  const signature = createHmac("sha256", secret).update(data).digest("base64url");
  return `${data}.${signature}`;
}

test("signPreAuthAssertion matches the Bouncer contract", () => {
  const token = signPreAuthAssertion("tenant-secret", "org_shop", "visitor-42", {
    email: "visitor@example.com",
    now: 1_700_000_000,
    ttlSeconds: 120,
  });
  const claims = decodePayload(token);
  assert.equal(claims.type, PRE_AUTH_TYPE);
  assert.equal(claims.client_id, "org_shop");
  assert.equal(claims.sub, "visitor-42");
  assert.equal(claims.email, "visitor@example.com");
  assert.equal(claims.aud, PRE_AUTH_AUDIENCE);
  assert.equal(claims.iat, 1_700_000_000);
  assert.equal(claims.exp, 1_700_000_120);
});

test("signIntentToken mints a unique jti per call", () => {
  const a = decodePayload(
    signIntentToken("tenant-secret", "org_shop", "visitor-42", { eventId: "drop-1" })
  );
  const b = decodePayload(
    signIntentToken("tenant-secret", "org_shop", "visitor-42", { eventId: "drop-1" })
  );
  assert.equal(a.type, INTENT_TYPE);
  assert.equal(a.client_id, "org_shop");
  assert.equal(a.sub, "visitor-42");
  assert.equal(a.event_id, "drop-1");
  assert.ok(a.jti);
  assert.notEqual(a.jti, b.jti);
});

test("signIntentToken rejects lifetimes over 900 seconds", () => {
  assert.throws(
    () =>
      signIntentToken("tenant-secret", "org_shop", "visitor-42", {
        ttlSeconds: 901,
      }),
    /900/
  );
  const claims = decodePayload(
    signIntentToken("tenant-secret", "org_shop", "visitor-42", {
      ttlSeconds: 900,
      now: 1,
    })
  );
  assert.equal(claims.exp, 901);
});

test("verifyEntryTicket validates signature, type, client, expiry and rotation", () => {
  const now = 1_700_000_000;
  const claims = {
    session_id: "sess-1",
    client_id: "org_shop",
    type: ENTRY_TICKET_TYPE,
    jti: "nonce-1",
    iss: "bouncer",
    iat: now,
    exp: now + 300,
  };
  const ticket = makeTicket(claims, "old-secret");
  const payload = verifyEntryTicket(ticket, ["new-secret", "old-secret"], {
    clientId: "org_shop",
    now: now + 10,
  });
  assert.equal(payload.session_id, "sess-1");

  assert.throws(
    () => verifyEntryTicket(ticket, ["new-secret"], { now: now + 10 }),
    EntryTicketError
  );
  assert.throws(
    () =>
      verifyEntryTicket(ticket, "old-secret", {
        clientId: "org_other",
        now: now + 10,
      }),
    EntryTicketError
  );
  assert.throws(
    () => verifyEntryTicket(ticket, "old-secret", { now: now + 400 }),
    EntryTicketError
  );
  const wrongType = makeTicket({ ...claims, type: "pre_cart_intent" }, "old-secret");
  assert.throws(
    () => verifyEntryTicket(wrongType, "old-secret", { now: now + 10 }),
    EntryTicketError
  );
});

test("buildWaitingRoomUrl includes signed handoff params", () => {
  const url = buildWaitingRoomUrl("https://bouncer.example/?brand=1", {
    clientId: "org_shop",
    eventId: "drop-1",
    returnTo: "https://shop.example/checkout",
    preAuthAssertion: "assertion-token",
    intentToken: "intent-token",
  });
  const parsed = new URL(url);
  assert.equal(parsed.searchParams.get("brand"), "1");
  assert.equal(parsed.searchParams.get("client_id"), "org_shop");
  assert.equal(parsed.searchParams.get("event_id"), "drop-1");
  assert.equal(parsed.searchParams.get("return_to"), "https://shop.example/checkout");
  assert.equal(parsed.searchParams.get("pre_auth_assertion"), "assertion-token");
  assert.equal(parsed.searchParams.get("intent_token"), "intent-token");
});

test("exchangePreAuthAssertion posts to /login with bearer assertion", async () => {
  let captured;
  const fetchImpl = async (url, options) => {
    captured = { url, options };
    return new Response(JSON.stringify({ access_token: "fast" }), { status: 200 });
  };
  const result = await exchangePreAuthAssertion(
    "https://api.example/",
    "org_shop",
    "assertion-token",
    { fetchImpl }
  );
  assert.equal(result.access_token, "fast");
  assert.equal(captured.url, "https://api.example/login");
  assert.equal(captured.options.headers.Authorization, "Bearer assertion-token");
  assert.deepEqual(JSON.parse(captured.options.body), { client_id: "org_shop" });
});

test("redeemEntryTicket surfaces API errors and posts the ticket", async () => {
  let captured;
  const okFetch = async (url, options) => {
    captured = { url, options };
    return new Response(JSON.stringify({ valid: true }), { status: 200 });
  };
  const result = await redeemEntryTicket("https://api.example", "ticket-1", {
    fetchImpl: okFetch,
  });
  assert.equal(result.valid, true);
  assert.equal(captured.url, "https://api.example/tickets/redeem");
  assert.deepEqual(JSON.parse(captured.options.body), { ticket: "ticket-1" });

  const failFetch = async () =>
    new Response(JSON.stringify({ detail: "Entry ticket has expired" }), {
      status: 401,
    });
  await assert.rejects(
    () => redeemEntryTicket("https://api.example", "ticket-1", { fetchImpl: failFetch }),
    (error) =>
      error instanceof BouncerApiError &&
      error.statusCode === 401 &&
      error.message === "Entry ticket has expired"
  );
});
