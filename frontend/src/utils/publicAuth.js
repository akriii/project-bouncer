import { useEffect, useState } from "react";
import { createClient } from "@supabase/supabase-js";

const SUPABASE_URL = String(import.meta.env.VITE_SUPABASE_URL || "")
  .trim()
  .replace(/\/+$/, "");
const SUPABASE_ANON_KEY = String(import.meta.env.VITE_SUPABASE_ANON_KEY || "").trim();

export const isSupabaseConfigured = Boolean(SUPABASE_URL && SUPABASE_ANON_KEY);

const PREVIEW_USER_KEY = "bouncer_preview_user_v1";
const PREVIEW_PENDING_EMAIL_KEY = "bouncer_preview_pending_email_v1";
const AUTH_EVENT = "bouncer:auth-change";

let supabaseClient = null;

function emitAuthChange() {
  window.dispatchEvent(new Event(AUTH_EVENT));
}

function getSupabaseClient() {
  if (!isSupabaseConfigured) return null;
  if (!supabaseClient) {
    supabaseClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
        flowType: "pkce",
      },
    });
  }
  return supabaseClient;
}

function profileFromSupabaseUser(user) {
  if (!user) return null;
  const metadata = user.user_metadata || {};
  const email = user.email || "";
  const fallbackName = email ? email.split("@")[0] : "Bouncer user";
  return {
    id: user.id,
    email,
    name: metadata.full_name || metadata.name || metadata.display_name || fallbackName,
    avatarUrl: metadata.avatar_url || metadata.picture || "",
    provider: user.app_metadata?.provider || "email",
    preview: false,
  };
}

function previewUser({ email, provider = "email", name = "" }) {
  const normalizedEmail = String(email || "preview.user@bouncer.local").trim().toLowerCase();
  const fallbackName = name || normalizedEmail.split("@")[0] || "Preview user";
  return {
    id: `preview:${normalizedEmail}`,
    email: normalizedEmail,
    name: fallbackName.replace(/[._-]+/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase()),
    avatarUrl: "",
    provider,
    preview: true,
  };
}

function readPreviewUser() {
  try {
    const raw = localStorage.getItem(PREVIEW_USER_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    return parsed && parsed.email ? parsed : null;
  } catch {
    return null;
  }
}

function writePreviewUser(user) {
  if (user) {
    localStorage.setItem(PREVIEW_USER_KEY, JSON.stringify(user));
  } else {
    localStorage.removeItem(PREVIEW_USER_KEY);
  }
  emitAuthChange();
}

function authCallbackUrl(next = "/pricing") {
  const safeNext = typeof next === "string" && next.startsWith("/") && !next.startsWith("//")
    ? next
    : "/pricing";
  return `${window.location.origin}/auth/callback?next=${encodeURIComponent(safeNext)}`;
}

export async function getCurrentUser() {
  if (!isSupabaseConfigured) return readPreviewUser();
  const client = getSupabaseClient();
  const { data, error } = await client.auth.getSession();
  if (error) return null;
  return profileFromSupabaseUser(data.session?.user);
}

/**
 * Returns the current Supabase access token for backend billing calls.
 * Always empty in local preview mode, which never calls real billing APIs.
 */
export async function getSupabaseAccessToken() {
  if (!isSupabaseConfigured) return "";
  const client = getSupabaseClient();
  const { data, error } = await client.auth.getSession();
  if (error || !data.session?.access_token) return "";
  return data.session.access_token;
}

export async function signInWithGoogle({ next = "/pricing" } = {}) {
  if (!isSupabaseConfigured) {
    const user = previewUser({
      email: "preview.google@bouncer.local",
      provider: "google",
      name: "Preview Google User",
    });
    writePreviewUser(user);
    return { user, redirecting: false };
  }

  const client = getSupabaseClient();
  const { error } = await client.auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: authCallbackUrl(next) },
  });
  if (error) throw error;
  return { redirecting: true };
}

export async function sendMagicLink(email, { next = "/pricing" } = {}) {
  const trimmed = String(email || "").trim().toLowerCase();
  if (!trimmed) throw new Error("Enter your email address first.");

  if (!isSupabaseConfigured) {
    sessionStorage.setItem(PREVIEW_PENDING_EMAIL_KEY, trimmed);
    return { sent: true, preview: true, email: trimmed };
  }

  const client = getSupabaseClient();
  const { error } = await client.auth.signInWithOtp({
    email: trimmed,
    options: {
      emailRedirectTo: authCallbackUrl(next),
      shouldCreateUser: true,
    },
  });
  if (error) throw error;
  return { sent: true, preview: false, email: trimmed };
}

export function continuePreviewMagicLink() {
  const email = sessionStorage.getItem(PREVIEW_PENDING_EMAIL_KEY);
  if (!email) throw new Error("Request a new magic link first.");
  const user = previewUser({ email, provider: "email" });
  sessionStorage.removeItem(PREVIEW_PENDING_EMAIL_KEY);
  writePreviewUser(user);
  return user;
}

export function clearPendingPreviewMagicLink() {
  sessionStorage.removeItem(PREVIEW_PENDING_EMAIL_KEY);
}

export async function signOutUser() {
  if (!isSupabaseConfigured) {
    writePreviewUser(null);
    return;
  }
  const client = getSupabaseClient();
  await client.auth.signOut();
  emitAuthChange();
}

/**
 * Completes a Supabase redirect (OAuth or magic link). Supabase JS may already
 * have exchanged the code because detectSessionInUrl is enabled, so check for
 * an existing session before exchanging it ourselves.
 */
export async function completeAuthCallback() {
  if (!isSupabaseConfigured) {
    return readPreviewUser();
  }
  const client = getSupabaseClient();
  const { data: existing } = await client.auth.getSession();
  if (existing.session) return profileFromSupabaseUser(existing.session.user);

  const params = new URLSearchParams(window.location.search);
  const code = params.get("code");
  if (code) {
    const { data, error } = await client.auth.exchangeCodeForSession(code);
    if (error) throw error;
    return profileFromSupabaseUser(data.session?.user);
  }

  // Some providers can still return an implicit fragment. getSession handles it
  // after detectSessionInUrl has parsed the URL, so wait one tick and re-check.
  await new Promise((resolve) => setTimeout(resolve, 180));
  const { data: final } = await client.auth.getSession();
  return profileFromSupabaseUser(final.session?.user);
}

export function usePublicAuth() {
  const [state, setState] = useState(() => ({
    loading: isSupabaseConfigured,
    user: isSupabaseConfigured ? null : readPreviewUser(),
    configured: isSupabaseConfigured,
  }));

  useEffect(() => {
    let active = true;

    if (!isSupabaseConfigured) {
      const sync = () => {
        if (active) setState({ loading: false, user: readPreviewUser(), configured: false });
      };
      window.addEventListener(AUTH_EVENT, sync);
      window.addEventListener("storage", sync);
      return () => {
        active = false;
        window.removeEventListener(AUTH_EVENT, sync);
        window.removeEventListener("storage", sync);
      };
    }

    const client = getSupabaseClient();
    client.auth.getSession().then(({ data }) => {
      if (!active) return;
      setState({ loading: false, user: profileFromSupabaseUser(data.session?.user), configured: true });
    });

    const { data: subscription } = client.auth.onAuthStateChange((_event, session) => {
      if (!active) return;
      setState({ loading: false, user: profileFromSupabaseUser(session?.user), configured: true });
    });

    return () => {
      active = false;
      subscription.subscription.unsubscribe();
    };
  }, []);

  return state;
}
