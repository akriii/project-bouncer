import test from "node:test";
import assert from "node:assert/strict";
import {
  BouncerBrowserError,
  buildWaitingRoomUrl,
  exchangePreAuthAssertion,
  startWaitingRoom,
} from "./bouncer-browser.js";

test("buildWaitingRoomUrl adds handoff parameters", () => {
  const url = buildWaitingRoomUrl({
    waitingRoomUrl: "https://bouncer.example/",
    clientId: "org_shop",
    eventId: "drop-1",
    returnTo: "https://shop.example/checkout",
    preAuthAssertion: "assertion-token",
    intentToken: "intent-token",
  });
  const parsed = new URL(url);
  assert.equal(parsed.searchParams.get("client_id"), "org_shop");
  assert.equal(parsed.searchParams.get("event_id"), "drop-1");
  assert.equal(parsed.searchParams.get("return_to"), "https://shop.example/checkout");
  assert.equal(parsed.searchParams.get("pre_auth_assertion"), "assertion-token");
  assert.equal(parsed.searchParams.get("intent_token"), "intent-token");
});

test("startWaitingRoom redirects with assertion and can be tested without navigation", () => {
  const assigned = [];
  const location = { origin: "https://shop.example", assign: (url) => assigned.push(url) };
  const url = startWaitingRoom({
    waitingRoomUrl: "https://bouncer.example/",
    clientId: "org_shop",
    assertion: "assertion-token",
    intentToken: "intent-token",
    location,
  });
  assert.equal(assigned.length, 1);
  assert.equal(assigned[0], url);
  const parsed = new URL(url);
  assert.equal(parsed.searchParams.get("pre_auth_assertion"), "assertion-token");
  assert.equal(parsed.searchParams.get("intent_token"), "intent-token");

  const dryUrl = startWaitingRoom({
    waitingRoomUrl: "https://bouncer.example/",
    clientId: "org_shop",
    preAuthToken: "fast-pass",
    navigate: false,
  });
  assert.equal(new URL(dryUrl).searchParams.get("pre_auth_token"), "fast-pass");
});

test("exchangePreAuthAssertion posts assertion and surfaces errors", async () => {
  let captured;
  const okFetch = async (url, options) => {
    captured = { url, options };
    return new Response(JSON.stringify({ access_token: "fast" }), { status: 200 });
  };
  const result = await exchangePreAuthAssertion({
    apiBase: "https://api.example/",
    clientId: "org_shop",
    assertion: "assertion-token",
    fetchImpl: okFetch,
  });
  assert.equal(result.access_token, "fast");
  assert.equal(captured.url, "https://api.example/login");
  assert.equal(captured.options.headers.Authorization, "Bearer assertion-token");

  const failFetch = async () =>
    new Response(JSON.stringify({ detail: "Pre-auth assertion has expired" }), {
      status: 401,
    });
  await assert.rejects(
    () =>
      exchangePreAuthAssertion({
        apiBase: "https://api.example",
        clientId: "org_shop",
        assertion: "expired",
        fetchImpl: failFetch,
      }),
    (error) =>
      error instanceof BouncerBrowserError &&
      error.status === 401 &&
      error.message === "Pre-auth assertion has expired"
  );
});
