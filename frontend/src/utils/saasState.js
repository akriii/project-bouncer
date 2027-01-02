import { useEffect, useState } from "react";
import { PLAN_BY_ID } from "../public/content";

const STATE_KEY = "bouncer_saas_state_v1";
const STATE_EVENT = "bouncer:saas-state";

const EMPTY_STATE = {
  planId: null,
  paymentStatus: "unpaid",
  paymentApprovedAt: null,
  onboardingComplete: false,
  onboardingSubmittedAt: null,
  clientId: null,
};

function accountKey(user) {
  return String(user?.id || user?.email || "guest").trim().toLowerCase();
}

function readAll() {
  try {
    const raw = localStorage.getItem(STATE_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function writeAll(all) {
  localStorage.setItem(STATE_KEY, JSON.stringify(all));
  window.dispatchEvent(new Event(STATE_EVENT));
}

function randomHex(byteCount) {
  const bytes = new Uint8Array(byteCount);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function slugifyOrganization(name) {
  const slug = String(name || "workspace")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 24);
  return slug || "workspace";
}

function generatePreviewCredentials(form) {
  const clientId = `org_${slugifyOrganization(form.organization)}_${randomHex(3)}`;
  const secret = `bnc_${randomHex(24)}`;
  return {
    client_id: clientId,
    secret_key: secret,
    key_prefix: secret.slice(0, 8),
    created_at: new Date().toISOString(),
    preview: true,
  };
}

function resolvePlanId(planId) {
  return planId && PLAN_BY_ID[planId] ? planId : null;
}

export function getAccountState(user) {
  if (!user) return { ...EMPTY_STATE };
  const stored = readAll()[accountKey(user)];
  const planId = resolvePlanId(stored?.planId);
  const paymentStatus = stored?.paymentStatus === "paid" && planId ? "paid" : "unpaid";
  return {
    ...EMPTY_STATE,
    ...stored,
    planId,
    paymentStatus,
  };
}

export function setSelectedPlan(user, planId) {
  const resolved = resolvePlanId(planId);
  if (!user || !resolved) return getAccountState(user);
  const all = readAll();
  const key = accountKey(user);
  const current = getAccountState(user);
  const samePlan = current.planId === resolved;
  all[key] = {
    ...current,
    planId: resolved,
    // Switching plans after preview approval requires a fresh approval.
    paymentStatus: samePlan ? current.paymentStatus : "unpaid",
    paymentApprovedAt: samePlan ? current.paymentApprovedAt : null,
  };
  writeAll(all);
  return all[key];
}

export function isPreviewAccount(user) {
  return Boolean(user?.preview);
}

export function approvePreviewPayment(user, planId) {
  if (!isPreviewAccount(user)) {
    throw new Error("Preview payment approval is only available in local preview mode.");
  }
  const resolved = resolvePlanId(planId) || getAccountState(user).planId;
  if (!user || !resolved) return getAccountState(user);
  const all = readAll();
  const key = accountKey(user);
  all[key] = {
    ...getAccountState(user),
    planId: resolved,
    paymentStatus: "paid",
    paymentApprovedAt: new Date().toISOString(),
  };
  writeAll(all);
  return all[key];
}

export function saveOnboardingAndCreateCredentials(user, form, planId) {
  if (!isPreviewAccount(user)) {
    throw new Error("Preview onboarding is only available in local preview mode.");
  }
  const resolved = resolvePlanId(planId) || getAccountState(user).planId;
  if (!user || !resolved) {
    throw new Error("Choose a plan before creating your workspace.");
  }

  const credentials = generatePreviewCredentials(form);
  const all = readAll();
  const key = accountKey(user);
  all[key] = {
    ...getAccountState(user),
    planId: resolved,
    paymentStatus: "paid",
    onboardingComplete: true,
    onboardingSubmittedAt: new Date().toISOString(),
    clientId: credentials.client_id,
    organization: form.organization || "",
  };
  writeAll(all);
  return credentials;
}

export function resetAccountFlow(user) {
  if (!user) return;
  const all = readAll();
  delete all[accountKey(user)];
  writeAll(all);
}

/**
 * Where a signed-in account should continue. Used by the header and auth pages.
 */
export function nextStepForAccount(user) {
  const state = getAccountState(user);
  if (!isPreviewAccount(user)) {
    return state.planId ? "/checkout" : "/pricing";
  }
  if (state.onboardingComplete) return "/dashboard";
  if (state.paymentStatus === "paid") return "/onboarding";
  if (state.planId) return "/checkout";
  return "/pricing";
}

export function subscribeAccountState(listener) {
  const handler = () => listener();
  window.addEventListener(STATE_EVENT, handler);
  window.addEventListener("storage", handler);
  return () => {
    window.removeEventListener(STATE_EVENT, handler);
    window.removeEventListener("storage", handler);
  };
}

export function useAccountState(user) {
  const [, setRevision] = useState(0);
  useEffect(() => subscribeAccountState(() => setRevision((value) => value + 1)), []);
  return getAccountState(user);
}

export function continuationFor(accountState, user = null) {
  if (user && !isPreviewAccount(user)) {
    if (accountState.planId) return { href: "/checkout", label: "Continue to checkout" };
    return { href: "/pricing", label: "Choose a plan" };
  }
  if (accountState.onboardingComplete) return { href: "/dashboard", label: "Open dashboard" };
  if (accountState.paymentStatus === "paid") {
    return { href: "/onboarding", label: "Continue onboarding" };
  }
  if (accountState.planId) return { href: "/checkout", label: "Continue to checkout" };
  return { href: "/pricing", label: "Choose a plan" };
}
