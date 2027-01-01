import { useCallback, useEffect, useState } from "react";
import { API_BASE, apiRequest } from "./utils/api";
import {
  datetimeLocalToIso,
  formatDateTime,
  formatNumber,
  isoToDatetimeLocal,
  stageTone,
  tierMeta,
} from "./utils/format";
import { usePolling } from "./utils/usePolling";
import { useHashSection } from "./utils/useHashSection";
import { inputClass, selectClass } from "./utils/styles";
import {
  normalizeAllowedOrigins,
  validateAllowedOrigins,
  validateRedirectUrl,
} from "./utils/validation";
import { SidebarLayout } from "./components/layout";
import { QrCodeImage } from "./components/QrCodeImage";
import {
  Badge,
  BigStat,
  Button,
  Callout,
  Card,
  ConfirmDialog,
  CopyButton,
  Field,
  Notice,
  SectionHeader,
  Spinner,
  Toast,
} from "./components/ui";

const SECTION_IDS = ["overview", "setup", "controls", "subscription", "payments", "api", "integration"];

const NAV_GROUPS = [
  {
    label: "Monitor",
    items: [{ id: "overview", label: "Overview", icon: "overview" }],
  },
  {
    label: "Configure",
    items: [{ id: "setup", label: "Drop setup", icon: "setup" }],
  },
  {
    label: "Operate",
    items: [{ id: "controls", label: "Drop controls", icon: "controls" }],
  },
  {
    label: "Billing",
    items: [
      { id: "subscription", label: "Subscription", icon: "subscription" },
      { id: "payments", label: "Payments", icon: "payments" },
    ],
  },
  {
    label: "Connect",
    items: [
      { id: "api", label: "API", icon: "api" },
      { id: "integration", label: "Integration", icon: "integration" },
    ],
  },
];

const SUSPENDED_NAV_GROUPS = NAV_GROUPS.filter((group) => group.label === "Billing");

const SECTION_META = {
  overview: {
    title: "Overview",
    description: "A live view of visitors moving through your current drop.",
  },
  setup: {
    title: "Drop setup",
    description: "Configure redirect, scheduling, release rate, and preauthentication for this event.",
  },
  controls: {
    title: "Drop controls",
    description: "Trigger the Grand Shuffle or clear a lane only when you intend to act.",
  },
  subscription: {
    title: "Subscription",
    description: "Review your plan, period, grace window, and submit renewal payment proof.",
  },
  payments: {
    title: "Payments",
    description: "Check every manual payment you submitted and the review outcome.",
  },
  api: {
    title: "API keys & URLs",
    description: "Copy your client ID, secret key, API base, and waiting room links.",
  },
  integration: {
    title: "Integration",
    description: "A step by step connection guide tailored to your active tiers.",
  },
};

const emptyRenewalForm = {
  method: "duitnow_qr",
  reference: "",
  notes: "",
};

const SUBSCRIPTION_TONES = {
  active: "live",
  grace: "accent",
  suspended: "danger",
  pending_payment: "info",
  pending_review: "info",
  approved: "accent",
  rejected: "danger",
};

function formatPaymentStatus(status) {
  return String(status || "").replaceAll("_", " ");
}

const emptyDraft = {
  redirect_url: "",
  allowed_origins: "",
  start_time: "",
  auto_start: false,
  process_rate: "20",
  pre_auth_window_hours: "48",
};

function configToDraft(config) {
  return {
    redirect_url: config?.redirect_url || "",
    allowed_origins: config?.allowed_origins || "",
    start_time: isoToDatetimeLocal(config?.start_time),
    auto_start: Boolean(config?.auto_start),
    process_rate: String(config?.process_rate ?? 20),
    pre_auth_window_hours: String(config?.pre_auth_window_hours ?? 48),
  };
}

const pathPillClass =
  "rounded-md bg-white px-1.5 py-0.5 font-mono text-[13px] font-semibold text-slate-900";

function CodeBlock({
  label,
  code,
  copyLabel = "Copy code",
  placement,
  placementDetail,
  copyHint,
}) {
  return (
    <div className="overflow-hidden rounded-xl border-2 border-accent/40 bg-canvas-deep/45">
      {placement ? (
        <div className="border-b border-slate-300 bg-white px-4 py-3.5 text-slate-900">
          <p className="text-xs font-black uppercase tracking-[0.14em] text-slate-900">
            Where to copy and paste: {placement}
          </p>
          {placementDetail ? (
            <p className="mt-1.5 text-sm font-medium leading-relaxed text-slate-700">
              {placementDetail}
            </p>
          ) : null}
        </div>
      ) : null}
      <div className="p-4">
        {label ? (
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-muted">
            {label}
          </p>
        ) : null}
        <pre className="overflow-x-auto whitespace-pre text-[13px] leading-6 text-ink">
          {code}
        </pre>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <CopyButton value={code} label={copyLabel} />
          {copyHint ? <span className="text-sm text-muted">{copyHint}</span> : null}
        </div>
      </div>
    </div>
  );
}

function IntegrationStep({ number, title, description, where, whereTone = "accent", children }) {
  return (
    <li className="rounded-xl border border-line-strong/45 bg-canvas-deep/30 p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-accent/45 bg-accent/10 text-sm font-bold text-accent">
          {number}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-bold text-ink">{title}</h3>
            {where ? <Badge tone={whereTone}>{where}</Badge> : null}
          </div>
          {description ? (
            <p className="mt-1.5 text-[15px] leading-relaxed text-muted">{description}</p>
          ) : null}
          {children ? <div className="mt-4 space-y-3">{children}</div> : null}
        </div>
      </div>
    </li>
  );
}

export default function ClientDashboard() {
  const [section, selectSection] = useHashSection(SECTION_IDS, "overview");

  const [token, setToken] = useState(
    () => sessionStorage.getItem("bouncer_client_token") || ""
  );
  const [clientId, setClientId] = useState(
    () => sessionStorage.getItem("bouncer_client_id") || ""
  );

  const [loginClientId, setLoginClientId] = useState("");
  const [loginSecret, setLoginSecret] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState("");

  const [config, setConfig] = useState(null);
  const [draft, setDraft] = useState(emptyDraft);
  const [fieldErrors, setFieldErrors] = useState({});
  const [metrics, setMetrics] = useState(null);
  const [credentials, setCredentials] = useState(null);
  const [loading, setLoading] = useState(Boolean(token));
  const [configError, setConfigError] = useState("");
  const [pageError, setPageError] = useState("");
  const [credentialsError, setCredentialsError] = useState("");

  const [suspendedMode, setSuspendedMode] = useState(false);
  const [billing, setBilling] = useState(null);
  const [payments, setPayments] = useState([]);
  const [billingError, setBillingError] = useState("");
  const [billingNotice, setBillingNotice] = useState("");
  const [billingBusy, setBillingBusy] = useState(false);
  const [renewalForm, setRenewalForm] = useState(emptyRenewalForm);
  const [renewalFile, setRenewalFile] = useState(null);
  const [renewalFileKey, setRenewalFileKey] = useState(0);
  const [renewalError, setRenewalError] = useState("");

  const [saving, setSaving] = useState(false);
  const [serverLanguage, setServerLanguage] = useState("python");
  const [flushLane, setFlushLane] = useState("auth_queue");
  const [toast, setToast] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [actionBusy, setActionBusy] = useState(false);

  const notify = useCallback((message, tone = "accent") => {
    setToast({ message, tone });
  }, []);

  const dismissToast = useCallback(() => setToast(null), []);

  const logout = useCallback((message = "") => {
    sessionStorage.removeItem("bouncer_client_token");
    sessionStorage.removeItem("bouncer_client_id");
    setToken("");
    setClientId("");
    setConfig(null);
    setMetrics(null);
    setCredentials(null);
    setSuspendedMode(false);
    setBilling(null);
    setPayments([]);
    setBillingError("");
    setBillingNotice("");
    setRenewalForm(emptyRenewalForm);
    setRenewalFile(null);
    setRenewalError("");
    setDraft(emptyDraft);
    setFieldErrors({});
    setPageError("");
    setConfigError("");
    setCredentialsError("");
    setLoginSecret("");
    setLoginError(message);
  }, []);

  const handleAuthFailure = useCallback(
    (error) => {
      if (error?.status === 403 && /suspended/i.test(error?.message || "")) {
        setSuspendedMode(true);
        return true;
      }
      if (error?.status === 401 || error?.status === 403) {
        logout(error.message || "Session expired. Please sign in again.");
        return true;
      }
      return false;
    },
    [logout]
  );

  const loadConfig = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiRequest("/client/config", { token });
      setConfig(data);
      setDraft(configToDraft(data));
      setSuspendedMode(false);
      setConfigError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setConfigError(error.message);
    } finally {
      setLoading(false);
    }
  }, [token, handleAuthFailure]);

  const loadMetrics = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiRequest("/client/metrics", { token });
      setMetrics(data);
      setPageError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setPageError(error.message);
    }
  }, [token, handleAuthFailure]);

  const loadCredentials = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiRequest("/client/credentials", { token });
      setCredentials(data);
      setCredentialsError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setCredentialsError(error.message);
    }
  }, [token, handleAuthFailure]);

  const loadBilling = useCallback(async () => {
    if (!token) return;
    try {
      const [subscriptionData, paymentsData] = await Promise.all([
        apiRequest("/client/subscription", { token }),
        apiRequest("/client/payments", { token }),
      ]);
      setBilling(subscriptionData);
      setPayments(paymentsData.payments || []);
      setBillingError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setBillingError(error.message);
    }
  }, [token, handleAuthFailure]);

  useEffect(() => {
    if (!token) return undefined;
    const timer = setTimeout(() => {
      loadConfig();
      loadCredentials();
      loadBilling();
    }, 0);
    return () => clearTimeout(timer);
  }, [token, loadConfig, loadCredentials, loadBilling]);

  usePolling(loadMetrics, 3000, Boolean(token) && !suspendedMode);
  usePolling(loadBilling, 10000, Boolean(token));

  const handleLogin = async (event) => {
    event.preventDefault();
    setLoginError("");
    const trimmedClientId = loginClientId.trim();
    if (!trimmedClientId || !loginSecret) {
      setLoginError("Enter your client ID and secret key.");
      return;
    }
    setLoginBusy(true);
    try {
      const data = await apiRequest("/client/login", {
        method: "POST",
        body: { client_id: trimmedClientId, secret_key: loginSecret },
      });
      sessionStorage.setItem("bouncer_client_token", data.access_token);
      sessionStorage.setItem("bouncer_client_id", data.client_id || trimmedClientId);
      setClientId(data.client_id || trimmedClientId);
      setLoginSecret("");
      setLoading(true);
      setToken(data.access_token);
    } catch (error) {
      setLoginError(error.message);
    } finally {
      setLoginBusy(false);
    }
  };

  const validateDraftFields = () => {
    const errors = {};
    const redirectError = validateRedirectUrl(draft.redirect_url);
    if (redirectError) errors.redirect_url = redirectError;
    const originsError = validateAllowedOrigins(draft.allowed_origins);
    if (originsError) errors.allowed_origins = originsError;
    if (draft.start_time && !datetimeLocalToIso(draft.start_time)) {
      errors.start_time = "Start time is not a valid date and time.";
    }
    return errors;
  };

  const saveConfig = async (event) => {
    event.preventDefault();
    setConfigError("");

    const errors = validateDraftFields();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setConfigError("Fix the highlighted fields before saving.");
      return;
    }

    const processRate = Number(draft.process_rate);
    const preAuthHours = Number(draft.pre_auth_window_hours);
    if (!Number.isFinite(processRate) || processRate <= 0 || processRate > 10000) {
      setConfigError("Process rate must be greater than 0 and at most 10,000.");
      return;
    }
    if (!Number.isInteger(preAuthHours) || preAuthHours < 1 || preAuthHours > 120) {
      setConfigError("Preauth window must be a whole number between 1 and 120 hours.");
      return;
    }

    const normalizedOrigins = normalizeAllowedOrigins(draft.allowed_origins);
    setFieldErrors({});
    setSaving(true);
    try {
      const updated = await apiRequest("/client/config", {
        method: "PUT",
        token,
        body: {
          event_id: config?.event_id,
          redirect_url: draft.redirect_url.trim(),
          allowed_origins: normalizedOrigins,
          start_time: datetimeLocalToIso(draft.start_time),
          auto_start: Boolean(draft.auto_start),
          process_rate: processRate,
          pre_auth_window_hours: preAuthHours,
        },
      });
      setConfig(updated);
      setDraft(configToDraft(updated));
      notify("Drop configuration saved.", "live");
      loadMetrics();
    } catch (error) {
      if (!handleAuthFailure(error)) setConfigError(error.message);
    } finally {
      setSaving(false);
    }
  };

  const refreshAll = () => {
    loadConfig();
    loadMetrics();
    loadCredentials();
    loadBilling();
  };

  const submitRenewalPayment = async (event) => {
    event.preventDefault();
    setRenewalError("");
    setBillingNotice("");
    if (!renewalFile) {
      setRenewalError("Choose a payment proof file before submitting.");
      return;
    }
    if (renewalFile.size > 5 * 1024 * 1024) {
      setRenewalError("Payment proof file must be 5 MB or smaller.");
      return;
    }
    setBillingBusy(true);
    try {
      const formData = new FormData();
      formData.append("method", renewalForm.method);
      formData.append("reference", renewalForm.reference.trim());
      formData.append("notes", renewalForm.notes.trim());
      formData.append("proof_file", renewalFile, renewalFile.name);
      await apiRequest("/client/subscription/payments", {
        method: "POST",
        token,
        formData,
      });
      setRenewalForm(emptyRenewalForm);
      setRenewalFile(null);
      setRenewalFileKey((value) => value + 1);
      setBillingNotice("Renewal payment proof received. Our team will review it and email you.");
      await loadBilling();
      notify("Renewal payment proof submitted.", "live");
    } catch (error) {
      if (!handleAuthFailure(error)) setRenewalError(error.message || "Could not submit payment proof.");
    } finally {
      setBillingBusy(false);
    }
  };

  const stage = suspendedMode ? "Suspended" : metrics?.drop_stage || config?.drop_stage || "Idle";
  const isLive = Boolean(metrics?.is_live ?? config?.is_live);
  const holdingPool = metrics?.holding_pool_count ?? 0;
  const authQueue = metrics?.auth_queue_count ?? 0;
  const fastLane = metrics?.fast_lane_count ?? 0;
  const waitingTotal = metrics?.queue_count ?? authQueue + fastLane;

  const laneOptions = [
    { value: "auth_queue", label: `Auth queue (${formatNumber(authQueue)})` },
    { value: "fast_lane", label: `Fast lane (${formatNumber(fastLane)})` },
    { value: "holding_pool", label: `Holding pool (${formatNumber(holdingPool)})` },
  ];
  const flushLaneLabel = flushLane.replaceAll("_", " ");

  const openGoLiveConfirm = () => {
    setConfirm({
      title: "Trigger Go Live?",
      confirmLabel: "Trigger Grand Shuffle",
      tone: "primary",
      message:
        "This scrambles everyone in the holding pool and releases them into the active queue together. Use this only when you are ready for the drop to begin.",
      action: async () => {
        const data = await apiRequest(
          `/client/go-live?event_id=${encodeURIComponent(config?.event_id || "default")}`,
          { method: "POST", token }
        );
        const succeeded = data?.status === "success";
        const shuffled = Number(data?.users_shuffled || 0);
        const suffix = shuffled > 0 ? ` (${formatNumber(shuffled)} visitors shuffled)` : "";
        notify(
          succeeded
            ? `${data.message}${suffix}`
            : data?.message || "Go Live could not be started.",
          succeeded ? "live" : "accent"
        );
        await loadMetrics();
      },
    });
  };

  const openFlushConfirm = () => {
    setConfirm({
      title: `Flush ${flushLaneLabel}?`,
      confirmLabel: "Flush this lane",
      tone: "danger",
      message: `This immediately removes every visitor in ${flushLaneLabel} for ${clientId}. Visitors are not admitted. They are simply removed from the queue and must rejoin.`,
      action: async () => {
        const data = await apiRequest(
          `/client/flush/${encodeURIComponent(flushLane)}?event_id=${encodeURIComponent(
            config?.event_id || "default"
          )}`,
          { method: "POST", token }
        );
        notify(data?.message || "Lane flushed.", "accent");
        await loadMetrics();
      },
    });
  };

  const runConfirmed = async () => {
    if (!confirm) return;
    const current = confirm;
    setActionBusy(true);
    try {
      await current.action();
      setConfirm(null);
    } catch (error) {
      if (!handleAuthFailure(error)) {
        notify(error.message || "Action failed.", "danger");
      }
    } finally {
      setActionBusy(false);
    }
  };

  if (!token) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <div className="w-full max-w-md">
          <div className="mb-5 text-center">
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-accent">
              Bouncer
            </p>
            <p className="mt-1 text-sm text-muted">Drop traffic control for store owners</p>
          </div>
          <Card>
            <h1 className="text-2xl font-black tracking-tight text-ink">Client Dashboard</h1>
            <p className="mt-1 text-sm text-muted">
              Sign in with the client ID and secret key from your Bouncer setup.
            </p>
            {loginError ? (
              <Notice tone="danger" className="mt-4">
                {loginError}
                {/suspended/i.test(loginError) ? (
                  <span className="mt-2 block">
                    Sign in with your Bouncer account email at{" "}
                    <a
                      className="font-bold underline"
                      href="/login?next=%2Fcheckout"
                    >
                      checkout
                    </a>{" "}
                    to submit a renewal payment.
                  </span>
                ) : null}
              </Notice>
            ) : null}
            <form onSubmit={handleLogin} className="mt-5 space-y-4">
              <Field label="Client ID" htmlFor="client-login-id">
                <input
                  id="client-login-id"
                  type="text"
                  value={loginClientId}
                  onChange={(event) => setLoginClientId(event.target.value)}
                  placeholder="org_flash_tix_991"
                  autoComplete="username"
                  className={inputClass}
                  required
                />
              </Field>
              <Field label="Secret key" htmlFor="client-login-secret">
                <input
                  id="client-login-secret"
                  type="password"
                  value={loginSecret}
                  onChange={(event) => setLoginSecret(event.target.value)}
                  placeholder="Your tenant signing secret"
                  autoComplete="current-password"
                  className={inputClass}
                  required
                />
              </Field>
              <Button type="submit" className="w-full" disabled={loginBusy}>
                {loginBusy ? <Spinner className="h-4 w-4" /> : null}
                Sign in
              </Button>
            </form>
            <p className="mt-5 text-center text-xs text-subtle">
              Platform operator?{" "}
              <a className="font-semibold text-accent hover:underline" href="/admin">
                Open the Admin Dashboard
              </a>
            </p>
          </Card>
        </div>
      </div>
    );
  }

  if (loading && !config && !suspendedMode) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="flex w-full max-w-sm flex-col items-center gap-3 py-10 text-center">
          <Spinner className="h-7 w-7" />
          <p className="text-sm text-muted">Loading your drop control room…</p>
        </Card>
      </div>
    );
  }

  if (suspendedMode && !billing) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="flex w-full max-w-sm flex-col items-center gap-3 py-10 text-center">
          <Spinner className="h-7 w-7" />
          <p className="text-sm text-muted">Loading your subscription…</p>
        </Card>
      </div>
    );
  }

  if (!config && !suspendedMode) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="w-full max-w-md">
          <h1 className="text-xl font-bold text-ink">Could not load this dashboard</h1>
          <Notice tone="danger" className="mt-4">
            {configError || "The dashboard is temporarily unavailable."}
          </Notice>
          <div className="mt-5 flex gap-3">
            <Button
              onClick={() => {
                setLoading(true);
                loadConfig();
              }}
            >
              Retry
            </Button>
            <Button variant="secondary" onClick={() => logout()}>
              Sign out
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const activeConfig = config || {
    name: clientId,
    tiers: [],
    event_id: "default",
    redirect_url: "",
    start_time: "",
    process_rate: 0,
    pre_auth_window_hours: 0,
    drop_stage: "Suspended",
    is_live: false,
  };
  const displayName = activeConfig.name || clientId;
  const subscription = billing?.subscription || null;
  const subscriptionStatus = subscription?.status || "";
  const instructions = billing?.payment_instructions || null;
  const subscriptionPlan = subscription?.plan || null;
  const subscriptionPlanName = subscriptionPlan?.name || subscription?.plan_id || "Not set";
  const canSubmitRenewal =
    Boolean(subscription) &&
    ["active", "grace", "suspended"].includes(subscriptionStatus) &&
    !billing?.pending_payment;
  const hasBankInstructions = Boolean(
    instructions?.bank_name ||
      instructions?.bank_account_name ||
      instructions?.bank_account_number
  );
  const activeTiers = activeConfig.tiers || [];
  const hasTier2 = activeTiers.includes("tier2_waf");
  const hasTier3 = activeTiers.includes("tier3_lottery");
  const waitingRoomUrl = `${window.location.origin}/waiting-room?client_id=${encodeURIComponent(clientId)}`;
  const eventId = activeConfig.event_id || "default";
  const redirectUrl = activeConfig.redirect_url || "https://your-store.example/checkout";
  const handoffParams = new URLSearchParams({
    client_id: clientId,
    event_id: eventId,
  });
  if (activeConfig.redirect_url) handoffParams.set("return_to", activeConfig.redirect_url);
  handoffParams.set("pre_auth_assertion", "<PRE_AUTH_ASSERTION>");
  if (hasTier3) handoffParams.set("intent_token", "<INTENT_TOKEN>");
  const handoffUrlTemplate = `${window.location.origin}/waiting-room?${handoffParams.toString()}`;

  const preAuthPythonSnippet = `from bouncer_sdk import sign_pre_auth_assertion

# Backend queue start route. Sign after the visitor is authenticated.
assertion = sign_pre_auth_assertion(
    BOUNCER_SECRET, "${clientId}", subject=user_id, ttl_seconds=300
)`;
  const preAuthNodeSnippet = `import { signPreAuthAssertion } from "@bouncer/node";

// Backend queue start route. Sign after the visitor is authenticated.
const assertion = signPreAuthAssertion(
  process.env.BOUNCER_SECRET,
  "${clientId}",
  userId,
  { ttlSeconds: 300 }
);`;
  const intentPythonSnippet = `from bouncer_sdk import sign_intent_token

# Tier 3. Paste beside the visitor pass code in the same queue start route.
intent = sign_intent_token(
    BOUNCER_SECRET,
    "${clientId}",
    subject=user_id,
    event_id="${eventId}",
    ttl_seconds=300,
)`;
  const intentNodeSnippet = `import { signIntentToken } from "@bouncer/node";

// Tier 3. Paste beside the visitor pass code in the same queue start route.
const intent = signIntentToken(
  process.env.BOUNCER_SECRET,
  "${clientId}",
  userId,
  { eventId: "${eventId}", ttlSeconds: 300 }
);`;
  const verifyPythonSnippet = `from bouncer_sdk import verify_entry_ticket, redeem_entry_ticket

# Backend /checkout route. Runs after Bouncer redirects back with ?bouncer_ticket=...
payload = verify_entry_ticket(
    bouncer_ticket, BOUNCER_SECRET, client_id="${clientId}"
)
redeem_entry_ticket("${API_BASE}", bouncer_ticket)`;
  const verifyNodeSnippet = `import { verifyEntryTicket, redeemEntryTicket } from "@bouncer/node";

// Backend /checkout route. Runs after Bouncer redirects back with ?bouncer_ticket=...
const payload = verifyEntryTicket(
  bouncerTicket,
  process.env.BOUNCER_SECRET,
  { clientId: "${clientId}" }
);
await redeemEntryTicket("${API_BASE}", bouncerTicket);`;
  const browserSdkSnippet = `import { startWaitingRoom } from "./vendor/bouncer-browser.js"; // adjust path if stored elsewhere

// Call this from your storefront when the visitor starts checkout or joins the drop.
// visitorAssertion${
    hasTier3 ? " and tier3IntentToken" : ""
  } must come from your backend response.
startWaitingRoom({
  waitingRoomUrl: "${window.location.origin}/waiting-room",
  clientId: "${clientId}",
  assertion: visitorAssertion, // signed by your backend${
    hasTier3
      ? "\n  intentToken: tier3IntentToken, // Tier 3 token from your backend"
      : ""
  }
  returnTo: "${redirectUrl}",
  eventId: "${eventId}",
});`;
  const preAuthSnippet =
    serverLanguage === "python" ? preAuthPythonSnippet : preAuthNodeSnippet;
  const intentSnippet = serverLanguage === "python" ? intentPythonSnippet : intentNodeSnippet;
  const verifySnippet = serverLanguage === "python" ? verifyPythonSnippet : verifyNodeSnippet;

  const integrationSteps = [
    {
      key: "credentials",
      title: "Save your keys in your backend .env file",
      description:
        "Store the client ID, secret key, and API base in your backend environment variables. Never put the secret key in browser code.",
      where: "Backend .env file",
      whereTone: "accent",
      content: (
        <>
          <CodeBlock
            label="Environment variables"
            copyLabel="Copy env"
            placement="Your backend .env file (or hosting env vars)"
            placementDetail="Create or edit .env in your backend project. On Render or Vercel, paste these as environment variables in the hosting dashboard instead."
            copyHint="Copy into your backend project, not your storefront frontend."
            code={`BOUNCER_CLIENT_ID=${clientId}\nBOUNCER_SECRET=<copy from the API page>\nBOUNCER_API_BASE=${API_BASE}`}
          />
          <Callout tone="neutral" title="Where to find the secret key">
            Get the secret key from the <strong className="text-ink">API</strong> page. It is
            copy only and stays hidden on screen. Keep it in your backend environment variables.
          </Callout>
        </>
      ),
    },
    {
      key: "assertion",
      title: "Sign the visitor pass in your queue start route",
      description:
        "Paste this into the backend route that runs when an authenticated visitor clicks \"Join drop\" or \"Checkout\". Return the signed assertion to your storefront so the browser snippet can send the visitor to Bouncer.",
      where: "Backend queue start route",
      whereTone: "accent",
      content: (
        <CodeBlock
          label={serverLanguage === "python" ? "Python · visitor pass" : "Node.js · visitor pass"}
          code={preAuthSnippet}
          copyLabel="Copy visitor pass code"
          placement="Backend server only. Your queue start route"
          placementDetail="Paste into the backend handler that starts the queue redirect (for example /api/join-drop or /checkout in app.py or server.js). Return the assertion to your storefront. Keep BOUNCER_SECRET on the server. Never paste this into browser code."
          copyHint="Copy this into your backend queue start route."
        />
      ),
    },
    ...(hasTier3
      ? [
          {
            key: "intent",
            title: `Tier 3: sign the intent token for event "${eventId}"`,
            description:
              "Paste this next to the visitor pass code in the same backend queue start route, then return the intent token to your storefront alongside the assertion. Bouncer requires it on every Tier 3 join.",
            where: "Backend queue start route",
            whereTone: "info",
            content: (
              <CodeBlock
                label={
                  serverLanguage === "python"
                    ? "Python · Tier 3 intent token"
                    : "Node.js · Tier 3 intent token"
                }
                code={intentSnippet}
                copyLabel="Copy intent token code"
                placement="Backend server only. Same queue start route as the visitor pass"
                placementDetail="Paste beside sign_pre_auth_assertion in the route that starts the queue, then return both assertion and intent to your storefront. This uses the client secret and must never run in the browser."
                copyHint="Copy this beside the visitor pass code in your backend queue start route."
              />
            ),
          },
        ]
      : []),
    ...(hasTier2
      ? [
          {
            key: "waf",
            title: "Tier 2: nothing to paste. Bot protection runs automatically",
            description:
              "No extra page code is required. Bouncer checks bot signatures, browser context, and per IP rate limits on /join.",
            where: "Bouncer automatic",
            whereTone: "info",
            content: (
              <Notice tone="info">
                No code is needed for Tier 2. Real browsers pass automatically. The limit is 5
                join attempts per 10 seconds per IP, and{" "}
                <code className="text-ink">allowed_origins</code> must contain origins only.
              </Notice>
            ),
          },
        ]
      : []),
    {
      key: "redirect",
      title: "Paste the browser snippet into your storefront",
      description:
        "This runs in the visitor's browser and redirects them to Bouncer's waiting room. Fetch the signed tokens from your backend first, then pass them into this snippet.",
      where: "Storefront browser only",
      whereTone: "live",
      content: (
        <>
          <CodeBlock
            label="Browser SDK · storefront code"
            code={browserSdkSnippet}
            copyLabel="Copy browser code"
            placement="Your storefront frontend. Browser code only"
            placementDetail="Paste into the frontend file that handles your checkout or Join drop button (for example src/CheckoutGate.jsx or src/queue.js). This runs in the visitor's browser, so it must never contain BOUNCER_SECRET."
            copyHint="Copy this code into your storefront frontend."
          />
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-[0.14em] text-muted">
              Alternative · signed handoff URL template
            </p>
            <div className="flex items-start gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-3.5">
              <code className="min-w-0 flex-1 break-all text-sm leading-relaxed text-ink">
                {handoffUrlTemplate}
              </code>
              <CopyButton value={handoffUrlTemplate} label="Copy URL" />
            </div>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              If you are not using the browser SDK, redirect the visitor to this URL from your
              storefront. Replace the placeholders with the signed tokens returned by your backend.
              The waiting room strips them from the address bar before continuing.
            </p>
          </div>
        </>
      ),
    },
    {
      key: "verify",
      title: "Verify and redeem the ticket in your checkout route",
      description:
        "After Bouncer clears the visitor, it redirects back with ?bouncer_ticket=... Paste this into the backend checkout route and redeem the ticket once before creating the order.",
      where: "Backend /checkout route",
      whereTone: "accent",
      content: (
        <CodeBlock
          label={serverLanguage === "python" ? "Python · checkout return" : "Node.js · checkout return"}
          code={verifySnippet}
          copyLabel="Copy checkout code"
          placement="Backend server only. Your /checkout route"
          placementDetail={`Paste into the backend handler for ${redirectUrl} (your redirect URL). Bouncer sends the visitor back there with ?bouncer_ticket=... Verify and redeem the ticket once before creating the order.`}
          copyHint="Copy this into your backend checkout route."
        />
      ),
    },
  ];

  const maskedSecret = credentials?.secret_key
    ? `${credentials.key_prefix || credentials.secret_key.slice(0, 8)}${"•".repeat(20)}`
    : "Loading…";
  const visibleSection =
    suspendedMode && !["subscription", "payments"].includes(section)
      ? "subscription"
      : section;
  const meta = SECTION_META[visibleSection] || SECTION_META.overview;

  return (
    <>
      <SidebarLayout
        workspaceLabel="Client dashboard"
        workspaceName={displayName}
        workspaceMeta={clientId}
        workspaceBadge={
          suspendedMode ? (
            <Badge tone="danger">Suspended</Badge>
          ) : (
            <Badge tone={stageTone(stage)}>
              {isLive ? <span className="h-1.5 w-1.5 rounded-full bg-live" /> : null}
              {stage}
            </Badge>
          )
        }
        roleLabel="Bouncer Client"
        navGroups={suspendedMode ? SUSPENDED_NAV_GROUPS : NAV_GROUPS}
        activeSection={visibleSection}
        onSelectSection={selectSection}
        pageTitle={meta.title}
        pageDescription={meta.description}
        statusNode={
          suspendedMode ? (
            <span className="hidden text-xs text-danger sm:flex">Workspace suspended</span>
          ) : (
            <span className="hidden items-center gap-2 text-xs text-subtle sm:flex">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-live" />
              Updates every 3s
            </span>
          )
        }
        refreshButton={
          <Button variant="secondary" size="sm" onClick={refreshAll}>
            Refresh
          </Button>
        }
        onLogout={() => logout()}
      >
        {suspendedMode ? (
          <Notice tone="danger" className="mb-5">
            This workspace is suspended after the grace period. Drop controls and visitor traffic
            stay disabled. Submit a renewal payment proof on the Subscription page to reactivate the
            workspace after admin approval.
          </Notice>
        ) : null}
        {pageError && !suspendedMode ? (
          <Notice tone="danger" className="mb-5">
            Live metrics are temporarily unavailable: {pageError}
          </Notice>
        ) : null}

        {visibleSection === "overview" ? (
          <div className="space-y-6">
            <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
              <BigStat
                label="Waiting in Line"
                value={formatNumber(waitingTotal)}
                hint={`${formatNumber(authQueue)} auth queue · ${formatNumber(fastLane)} fast lane`}
                accent="info"
              />
              <BigStat
                label="Holding Pool"
                value={formatNumber(holdingPool)}
                hint="Visitors waiting for the Grand Shuffle"
                accent="accent"
              />
              <BigStat
                label="Admitted Visitors"
                value={formatNumber(metrics?.admitted_users)}
                hint="Cleared and redirected to checkout"
                accent="live"
              />
              <BigStat
                label="Blocked Bots"
                value={formatNumber(metrics?.rejected_bots)}
                hint="Rejected by the Tier 2 WAF"
                accent="danger"
              />
              <BigStat
                label="Active Sessions"
                value={formatNumber(metrics?.active_sessions)}
                hint="Live connections in the waiting room"
                accent="ink"
              />
            </div>

            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Current drop"
                title="Event snapshot"
                description={`Read only summary for event ${activeConfig.event_id}.`}
              />
              <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-4">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Stage
                  </p>
                  <div className="mt-2">
                    <Badge tone={stageTone(stage)}>{stage}</Badge>
                  </div>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Start time
                  </p>
                  <p className="mt-2 text-base font-semibold text-ink">
                    {activeConfig.start_time
                      ? formatDateTime(activeConfig.start_time)
                      : "Manual Go Live"}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Release rate
                  </p>
                  <p className="mt-2 text-base font-semibold text-ink">
                    {activeConfig.process_rate} visitors / sec
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Preauth window
                  </p>
                  <p className="mt-2 text-base font-semibold text-ink">
                    {activeConfig.pre_auth_window_hours} hours
                  </p>
                </div>
                <div className="sm:col-span-2">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Subscribed tiers
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(activeConfig.tiers || []).length > 0 ? (
                      (activeConfig.tiers || []).map((tier) => (
                        <Badge key={tier} tone={tierMeta(tier).tone}>
                          {tierMeta(tier).label}
                        </Badge>
                      ))
                    ) : (
                      <span className="text-sm text-subtle">No tiers configured</span>
                    )}
                  </div>
                </div>
                <div className="sm:col-span-2">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Redirect destination
                  </p>
                  <p className="mt-2 break-all text-sm text-muted">
                    {activeConfig.redirect_url || "Not set"}
                  </p>
                </div>
              </div>
            </Card>
          </div>
        ) : null}

        {visibleSection === "setup" ? (
          <Card className="p-6 sm:p-7">
            <SectionHeader
              eyebrow="Drop setup"
              title="How your waiting room behaves"
              description={`Changes apply to event ${activeConfig.event_id}. Clearing the start time makes the drop manual only unless it is already live.`}
            />
            {configError ? (
              <Notice tone="danger" className="mb-4">
                {configError}
              </Notice>
            ) : null}
            <Callout title="What each setting controls" className="mb-6">
              Redirect URL sends cleared visitors back to checkout. Allowed origins list the
              storefronts permitted to hand visitors to Bouncer. Use the start time and the auto
              start toggle to schedule the Grand Shuffle. Leave the start time blank to trigger it
              manually.
            </Callout>
            <div className="mb-6 grid gap-4 rounded-xl border border-line-strong/40 bg-canvas-deep/40 p-5 sm:grid-cols-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Stage
                </p>
                <div className="mt-2">
                  <Badge tone={stageTone(stage)}>{stage}</Badge>
                </div>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Preauth opens
                </p>
                <p className="mt-2 text-[15px] text-ink">
                  {formatDateTime(activeConfig.pre_auth_opens_at)}
                </p>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Preauth window
                </p>
                <p className="mt-2 text-[15px] text-ink">
                  {activeConfig.pre_auth_window_hours} hours
                </p>
              </div>
            </div>
            <form onSubmit={saveConfig} className="space-y-5">
              <Field
                label="Redirect URL"
                htmlFor="client-redirect-url"
                hint="Where cleared visitors go after receiving their entry ticket. Must be an absolute http(s) URL."
                error={fieldErrors.redirect_url}
              >
                <input
                  id="client-redirect-url"
                  type="url"
                  value={draft.redirect_url}
                  onChange={(event) => {
                    setDraft((prev) => ({ ...prev, redirect_url: event.target.value }));
                    setFieldErrors((prev) => ({ ...prev, redirect_url: "" }));
                  }}
                  onBlur={() =>
                    setFieldErrors((prev) => ({
                      ...prev,
                      redirect_url: validateRedirectUrl(draft.redirect_url),
                    }))
                  }
                  placeholder="https://your-store.example/checkout"
                  className={inputClass}
                />
              </Field>
              <Field
                label="Allowed origins"
                htmlFor="client-allowed-origins"
                hint="Origins only (no paths), separated by commas. For example https://your-store.example"
                error={fieldErrors.allowed_origins}
              >
                <input
                  id="client-allowed-origins"
                  type="text"
                  value={draft.allowed_origins}
                  onChange={(event) => {
                    setDraft((prev) => ({ ...prev, allowed_origins: event.target.value }));
                    setFieldErrors((prev) => ({ ...prev, allowed_origins: "" }));
                  }}
                  onBlur={() =>
                    setFieldErrors((prev) => ({
                      ...prev,
                      allowed_origins: validateAllowedOrigins(draft.allowed_origins),
                    }))
                  }
                  placeholder="https://your-store.example"
                  className={inputClass}
                />
              </Field>
              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Start time"
                  htmlFor="client-start-time"
                  hint="Shown in your local timezone. Leave blank for manual Go Live only."
                  error={fieldErrors.start_time}
                >
                  <input
                    id="client-start-time"
                    type="datetime-local"
                    value={draft.start_time}
                    onChange={(event) => {
                      setDraft((prev) => ({ ...prev, start_time: event.target.value }));
                      setFieldErrors((prev) => ({ ...prev, start_time: "" }));
                    }}
                    className={inputClass}
                  />
                </Field>
                <Field
                  label="Preauth window (hours)"
                  htmlFor="client-pre-auth"
                  hint="1 to 120 hours before the drop starts."
                >
                  <input
                    id="client-pre-auth"
                    type="number"
                    min="1"
                    max="120"
                    step="1"
                    value={draft.pre_auth_window_hours}
                    onChange={(event) =>
                      setDraft((prev) => ({
                        ...prev,
                        pre_auth_window_hours: event.target.value,
                      }))
                    }
                    className={inputClass}
                  />
                </Field>
              </div>
              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Process rate (visitors / second)"
                  htmlFor="client-process-rate"
                  hint="Shared across all API replicas. Must be greater than 0."
                >
                  <input
                    id="client-process-rate"
                    type="number"
                    min="0.1"
                    max="10000"
                    step="0.1"
                    value={draft.process_rate}
                    onChange={(event) =>
                      setDraft((prev) => ({ ...prev, process_rate: event.target.value }))
                    }
                    className={inputClass}
                    required
                  />
                </Field>
                <div className="flex items-end">
                  <label className="flex w-full cursor-pointer items-start gap-3 rounded-xl border border-line/50 bg-canvas-deep/35 p-4">
                    <input
                      type="checkbox"
                      checked={Boolean(draft.auto_start)}
                      onChange={(event) =>
                        setDraft((prev) => ({ ...prev, auto_start: event.target.checked }))
                      }
                      className="mt-0.5 h-4 w-4 accent-accent"
                    />
                    <span>
                      <span className="block text-sm font-semibold text-ink">
                        Auto start at start time
                      </span>
                      <span className="mt-1 block text-sm leading-relaxed text-muted">
                        Automatically trigger the Grand Shuffle when the start time arrives.
                      </span>
                    </span>
                  </label>
                </div>
              </div>
              <div className="flex flex-wrap gap-3 pt-1">
                <Button type="submit" disabled={saving}>
                  {saving ? <Spinner className="h-4 w-4" /> : null}
                  Save configuration
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setDraft(configToDraft(config));
                    setConfigError("");
                    setFieldErrors({});
                  }}
                  disabled={saving}
                >
                  Revert changes
                </Button>
              </div>
            </form>
          </Card>
        ) : null}

        {visibleSection === "controls" ? (
          <div className="grid max-w-5xl gap-6 lg:grid-cols-2">
            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Go live"
                title="Start the Grand Shuffle"
                description="Shuffles the holding pool and moves everyone into the active queue together."
              />
              <Button className="w-full" size="lg" onClick={openGoLiveConfirm} disabled={isLive}>
                {isLive ? "Drop is live" : "Go Live and run Grand Shuffle"}
              </Button>
              <p className="mt-3 text-xs leading-relaxed text-subtle">
                {isLive
                  ? "This event is currently live. A second Go Live is blocked until another event is active."
                  : "Use this only when you are ready for the drop to begin."}
              </p>
            </Card>

            <Card className="border-danger/30 p-6 sm:p-7">
              <SectionHeader
                eyebrow="Emergency"
                title="Flush a lane"
                description="Removes visitors from one lane of this client's queue without admitting them. They must rejoin."
              />
              <div className="space-y-4">
                <Field label="Lane to flush" htmlFor="client-flush-lane">
                  <select
                    id="client-flush-lane"
                    value={flushLane}
                    onChange={(event) => setFlushLane(event.target.value)}
                    className={selectClass}
                  >
                    {laneOptions.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Button variant="danger" className="w-full" onClick={openFlushConfirm}>
                  Flush {flushLaneLabel}
                </Button>
              </div>
            </Card>
          </div>
        ) : null}

        {visibleSection === "subscription" ? (
          <div className="space-y-6">
            {billingError ? (
              <Notice tone="danger">Subscription data is temporarily unavailable: {billingError}</Notice>
            ) : null}
            {billingNotice ? <Notice tone="live">{billingNotice}</Notice> : null}
            {!subscription ? (
              <Card className="p-6 sm:p-7">
                <SectionHeader
                  eyebrow="Subscription"
                  title="No active subscription found"
                  description="This workspace does not have a billing subscription record yet. Contact Bouncer support if this looks wrong."
                />
              </Card>
            ) : (
              <>
                <Card className="p-6 sm:p-7">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <SectionHeader
                        eyebrow="Current subscription"
                        title={subscriptionPlanName}
                        description={
                          subscriptionPlan?.summary ||
                          "Monthly Bouncer plan billed in Malaysian Ringgit."
                        }
                      />
                    </div>
                    <Badge tone={SUBSCRIPTION_TONES[subscriptionStatus] || "accent"}>
                      {formatPaymentStatus(subscriptionStatus)}
                    </Badge>
                  </div>

                  <div className="mt-6 grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Monthly price
                      </p>
                      <p className="mt-2 text-lg font-bold text-ink">
                        RM{formatNumber(subscription.amount_myr)}
                        <span className="ml-1 text-sm font-normal text-muted">/ month</span>
                      </p>
                      <p className="mt-1 text-xs text-subtle">
                        ≈ USD {formatNumber(subscription.amount_usd_estimate)} estimate. Charged in MYR.
                      </p>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Current period ends
                      </p>
                      <p className="mt-2 text-base font-semibold text-ink">
                        {subscription.current_period_end
                          ? formatDateTime(subscription.current_period_end)
                          : "Not set"}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Grace period ends
                      </p>
                      <p className="mt-2 text-base font-semibold text-ink">
                        {subscription.grace_ends_at
                          ? formatDateTime(subscription.grace_ends_at)
                          : "Not set"}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Days remaining
                      </p>
                      <p className="mt-2 text-base font-semibold text-ink">
                        {subscription.days_remaining == null
                          ? "Not active"
                          : `${subscription.days_remaining} day(s)`}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Billing cycle
                      </p>
                      <p className="mt-2 text-base font-semibold text-ink">Monthly</p>
                    </div>
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                        Account email
                      </p>
                      <p className="mt-2 break-all text-base font-semibold text-ink">
                        {subscription.account_email || "Not set"}
                      </p>
                    </div>
                  </div>

                  {subscriptionStatus === "grace" ? (
                    <Notice tone="accent" className="mt-5">
                      Your workspace is in its 3 day grace period. Submit a renewal proof before{" "}
                      {formatDateTime(subscription.grace_ends_at)} to avoid suspension.
                    </Notice>
                  ) : null}
                  {subscriptionStatus === "suspended" ? (
                    <Notice tone="danger" className="mt-5">
                      Your workspace is suspended after the grace period. Submit a renewal proof
                      below. Once an admin approves it, the workspace reactivates automatically.
                    </Notice>
                  ) : null}
                  {billing?.pending_payment ? (
                    <Notice tone="info" className="mt-5">
                      A renewal payment proof is under review. The workspace stays available while
                      it waits for approval.
                    </Notice>
                  ) : null}
                </Card>

                {canSubmitRenewal ? (
                  <>
                    <Card className="p-6 sm:p-7">
                      <SectionHeader
                        eyebrow="Renewal"
                        title="Pay for the next 30 days"
                        description={`Send RM${formatNumber(
                          subscription.amount_myr
                        )} using DuitNow QR or bank transfer, then upload your receipt. The USD amount is only an estimate.`}
                      />
                      <div className="mt-5 grid gap-5 lg:grid-cols-2">
                        <div className="rounded-xl border border-line-strong/45 bg-canvas-deep/35 p-5">
                          <p className="text-xs font-bold uppercase tracking-[0.14em] text-accent">
                            DuitNow QR
                          </p>
                          {instructions?.duitnow_qr_url ? (
                            <QrCodeImage
                              src={instructions.duitnow_qr_url}
                              alt="DuitNow QR payment code"
                              theme="dark"
                            />
                          ) : (
                            <p className="mt-3 text-sm leading-relaxed text-muted">
                              The DuitNow QR image is not set yet. Contact Bouncer support for the
                              QR code before paying.
                            </p>
                          )}
                          {instructions?.duitnow_id ? (
                            <div className="mt-4">
                              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
                                DuitNow ID
                              </p>
                              <div className="mt-1.5 flex items-center gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-2.5">
                                <code className="min-w-0 flex-1 break-all font-mono text-sm text-ink">
                                  {instructions.duitnow_id}
                                </code>
                                <CopyButton value={instructions.duitnow_id} />
                              </div>
                            </div>
                          ) : null}
                        </div>
                        <div className="rounded-xl border border-line-strong/45 bg-canvas-deep/35 p-5">
                          <p className="text-xs font-bold uppercase tracking-[0.14em] text-accent">
                            Bank transfer
                          </p>
                          {hasBankInstructions ? (
                            <dl className="mt-3 space-y-3 text-sm">
                              {instructions.bank_name ? (
                                <div>
                                  <dt className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
                                    Bank
                                  </dt>
                                  <dd className="mt-0.5 font-semibold text-ink">
                                    {instructions.bank_name}
                                  </dd>
                                </div>
                              ) : null}
                              {instructions.bank_account_name ? (
                                <div>
                                  <dt className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
                                    Account name
                                  </dt>
                                  <dd className="mt-0.5 font-semibold text-ink">
                                    {instructions.bank_account_name}
                                  </dd>
                                </div>
                              ) : null}
                              {instructions.bank_account_number ? (
                                <div>
                                  <dt className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
                                    Account number
                                  </dt>
                                  <dd className="mt-1.5 flex items-center gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-2.5">
                                    <code className="min-w-0 flex-1 break-all font-mono text-sm text-ink">
                                      {instructions.bank_account_number}
                                    </code>
                                    <CopyButton value={instructions.bank_account_number} />
                                  </dd>
                                </div>
                              ) : null}
                            </dl>
                          ) : (
                            <p className="mt-3 text-sm leading-relaxed text-muted">
                              Bank transfer details are not set yet. Contact Bouncer support before
                              paying.
                            </p>
                          )}
                        </div>
                      </div>
                      {instructions?.support_email ? (
                        <p className="mt-4 text-sm text-muted">
                          Payment questions?{" "}
                          <a
                            className="font-semibold text-accent hover:underline"
                            href={`mailto:${instructions.support_email}`}
                          >
                            {instructions.support_email}
                          </a>
                        </p>
                      ) : null}
                    </Card>

                    <Card className="p-6 sm:p-7">
                      <SectionHeader
                        eyebrow="Renewal payment"
                        title="Upload renewal proof"
                        description="Required before review. PDF, PNG, JPEG, or WebP up to 5 MB. An admin reviews every renewal manually."
                      />
                      {renewalError ? (
                        <Notice tone="danger" className="mt-4">
                          {renewalError}
                        </Notice>
                      ) : null}
                      <form onSubmit={submitRenewalPayment} className="mt-5 space-y-5" noValidate>
                        <div className="grid gap-5 sm:grid-cols-2">
                          <Field label="Payment method" htmlFor="client-renewal-method">
                            <select
                              id="client-renewal-method"
                              value={renewalForm.method}
                              onChange={(event) =>
                                setRenewalForm((prev) => ({
                                  ...prev,
                                  method: event.target.value,
                                }))
                              }
                              className={selectClass}
                            >
                              <option value="duitnow_qr">DuitNow QR</option>
                              <option value="bank_transfer">Bank transfer</option>
                            </select>
                          </Field>
                          <Field
                            label="Reference number (optional)"
                            htmlFor="client-renewal-reference"
                            hint="Transaction ID or bank reference from your receipt."
                          >
                            <input
                              id="client-renewal-reference"
                              type="text"
                              value={renewalForm.reference}
                              onChange={(event) =>
                                setRenewalForm((prev) => ({
                                  ...prev,
                                  reference: event.target.value,
                                }))
                              }
                              placeholder="e.g. DU1234567890"
                              maxLength={255}
                              className={inputClass}
                            />
                          </Field>
                        </div>
                        <Field
                          label="Payment proof file"
                          htmlFor="client-renewal-file"
                          hint="Required. PDF, PNG, JPEG, or WebP. Maximum 5 MB."
                        >
                          <input
                            key={renewalFileKey}
                            id="client-renewal-file"
                            type="file"
                            accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp"
                            onChange={(event) => {
                              setRenewalFile(event.target.files?.[0] || null);
                              setRenewalError("");
                            }}
                            className={inputClass}
                            required
                          />
                        </Field>
                        {renewalFile ? (
                          <p className="text-xs font-semibold text-muted">
                            Selected: {renewalFile.name} ({Math.max(1, Math.round(renewalFile.size / 1024))} KB)
                          </p>
                        ) : null}
                        <Field label="Notes (optional)" htmlFor="client-renewal-notes">
                          <textarea
                            id="client-renewal-notes"
                            value={renewalForm.notes}
                            onChange={(event) =>
                              setRenewalForm((prev) => ({ ...prev, notes: event.target.value }))
                            }
                            placeholder="Anything the reviewer should know about this payment."
                            maxLength={1000}
                            rows={3}
                            className={inputClass}
                          />
                        </Field>
                        <Button type="submit" disabled={billingBusy}>
                          {billingBusy ? <Spinner className="h-4 w-4" /> : null}
                          Submit renewal proof
                        </Button>
                      </form>
                    </Card>
                  </>
                ) : null}
              </>
            )}
          </div>
        ) : null}

        {visibleSection === "payments" ? (
          <div className="space-y-6">
            {billingError ? (
              <Notice tone="danger">Payment history is temporarily unavailable: {billingError}</Notice>
            ) : null}
            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Billing history"
                title="Payment records"
                description="Every manual payment submitted for this workspace, including onboarding and renewal proofs."
              />
              {payments.length === 0 ? (
                <p className="mt-5 text-sm text-subtle">No payments submitted yet.</p>
              ) : (
                <>
                  <div className="mt-5 hidden overflow-x-auto rounded-xl border border-line/45 md:block">
                    <table className="w-full min-w-[860px] text-left text-sm">
                      <thead className="bg-canvas-deep/55 text-[11px] uppercase tracking-[0.12em] text-subtle">
                        <tr>
                          <th className="px-4 py-3 font-semibold">Submitted</th>
                          <th className="px-4 py-3 font-semibold">Amount</th>
                          <th className="px-4 py-3 font-semibold">Method</th>
                          <th className="px-4 py-3 font-semibold">Reference</th>
                          <th className="px-4 py-3 font-semibold">Proof</th>
                          <th className="px-4 py-3 font-semibold">Status</th>
                          <th className="px-4 py-3 font-semibold">Reviewed</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line/35">
                        {payments.map((payment) => (
                          <tr key={payment.payment_id}>
                            <td className="px-4 py-3.5 text-muted">
                              {formatDateTime(payment.submitted_at)}
                            </td>
                            <td className="px-4 py-3.5 font-semibold text-ink">
                              RM{formatNumber(payment.amount_myr)}
                            </td>
                            <td className="px-4 py-3.5 text-muted">
                              {payment.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
                            </td>
                            <td className="px-4 py-3.5 text-muted">
                              {payment.reference || "Not set"}
                            </td>
                            <td className="px-4 py-3.5 text-muted">
                              {payment.proof_file_name || "Not set"}
                            </td>
                            <td className="px-4 py-3.5">
                              <Badge
                                tone={
                                  payment.status === "approved"
                                    ? "live"
                                    : payment.status === "rejected"
                                      ? "danger"
                                      : "accent"
                                }
                              >
                                {formatPaymentStatus(payment.status)}
                              </Badge>
                              {payment.rejection_reason ? (
                                <p className="mt-1 text-xs text-danger">
                                  {payment.rejection_reason}
                                </p>
                              ) : null}
                            </td>
                            <td className="px-4 py-3.5 text-muted">
                              {payment.reviewed_at ? formatDateTime(payment.reviewed_at) : "Pending"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="mt-5 space-y-3 md:hidden">
                    {payments.map((payment) => (
                      <div
                        key={payment.payment_id}
                        className="rounded-xl border border-line/45 bg-canvas-deep/30 p-4"
                      >
                        <div className="flex items-start justify-between gap-3">
                          <p className="font-semibold text-ink">
                            RM{formatNumber(payment.amount_myr)} ·{" "}
                            {payment.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
                          </p>
                          <Badge
                            tone={
                              payment.status === "approved"
                                ? "live"
                                : payment.status === "rejected"
                                  ? "danger"
                                  : "accent"
                            }
                          >
                            {formatPaymentStatus(payment.status)}
                          </Badge>
                        </div>
                        <p className="mt-2 text-xs text-muted">
                          Submitted {formatDateTime(payment.submitted_at)}
                          {payment.reference ? ` · Ref ${payment.reference}` : ""}
                        </p>
                        {payment.proof_file_name ? (
                          <p className="mt-1 break-all text-xs text-subtle">
                            Proof: {payment.proof_file_name}
                          </p>
                        ) : null}
                        {payment.rejection_reason ? (
                          <p className="mt-2 text-xs font-semibold text-danger">
                            Reason: {payment.rejection_reason}
                          </p>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </Card>
          </div>
        ) : null}

        {visibleSection === "api" ? (
          <Card className="p-6 sm:p-7">
            <SectionHeader
              eyebrow="Credentials"
              title="API keys & URLs"
              description="Use the public client ID in browser code. Keep the secret key on your backend only."
            />
            {credentialsError ? (
              <Notice tone="danger" className="mb-4">
                {credentialsError}
              </Notice>
            ) : null}
            <Callout title="Public vs. private credentials" className="mb-6">
              The client ID, API base, and waiting room link are safe to use in browser code. The
              secret key belongs only on your server. It stays hidden here and can only be copied
              to your clipboard.
            </Callout>
            <div className="space-y-5">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Client ID
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-3.5">
                  <code className="min-w-0 flex-1 break-all text-sm leading-relaxed text-ink">
                    {clientId}
                  </code>
                  <CopyButton value={clientId} />
                </div>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Secret key
                </p>
                <div className="mt-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-3.5">
                  <code className="block break-all text-sm leading-relaxed text-ink">
                    {maskedSecret}
                  </code>
                  <div className="mt-3 flex flex-wrap items-center gap-2">
                    <CopyButton value={credentials?.secret_key} label="Copy secret" />
                    <span className="text-sm text-muted">
                      Hidden for security. Copy only.
                    </span>
                  </div>
                </div>
                {credentials ? (
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    Prefix {credentials.key_prefix || "Not set"}
                    {credentials.rotated_at
                      ? ` · Rotated ${formatDateTime(credentials.rotated_at)}`
                      : ""}
                    {credentials.previous_valid_until
                      ? ` · Previous valid until ${formatDateTime(
                          credentials.previous_valid_until
                        )}`
                      : ""}
                  </p>
                ) : null}
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  API base
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-3.5">
                  <code className="min-w-0 flex-1 break-all text-sm leading-relaxed text-ink">
                    {API_BASE}
                  </code>
                  <CopyButton value={API_BASE} />
                </div>
              </div>
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Waiting room link
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line-strong/45 bg-canvas-deep/45 p-3.5">
                  <code className="min-w-0 flex-1 break-all text-sm leading-relaxed text-ink">
                    {waitingRoomUrl}
                  </code>
                  <CopyButton value={waitingRoomUrl} />
                </div>
              </div>
            </div>
          </Card>
        ) : null}

        {visibleSection === "integration" ? (
          <div className="space-y-5">
            <Card>
              <SectionHeader
                eyebrow="Connect"
                title="Integration guide"
                description="Only the steps that match your active tiers are shown. Every code block below tells you exactly where to copy and paste it."
              />
              <Callout title="There are two places to paste code" className="mb-5">
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="rounded-lg border border-accent/35 bg-canvas-deep/40 p-3.5">
                    <p className="text-xs font-bold uppercase tracking-[0.14em] text-accent">
                      Backend server only
                    </p>
                    <p className="mt-1.5 text-sm leading-relaxed text-muted">
                      Put your secret key, token signing, and ticket verification here. This is
                      your store backend project. For example{" "}
                      <code className={pathPillClass}>.env</code>,{" "}
                      <code className={pathPillClass}>app.py</code>, or{" "}
                      <code className={pathPillClass}>server.js</code>.
                    </p>
                  </div>
                  <div className="rounded-lg border border-live/35 bg-canvas-deep/40 p-3.5">
                    <p className="text-xs font-bold uppercase tracking-[0.14em] text-live">
                      Storefront browser only
                    </p>
                    <p className="mt-1.5 text-sm leading-relaxed text-muted">
                      Put the browser redirect code in your storefront frontend. For example{" "}
                      <code className={pathPillClass}>CheckoutGate.jsx</code> or{" "}
                      <code className={pathPillClass}>queue.js</code>. Never put the secret key
                      here.
                    </p>
                  </div>
                </div>
              </Callout>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                    Your active tiers
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {activeTiers.length > 0 ? (
                      activeTiers.map((tier) => {
                        const info = tierMeta(tier);
                        return (
                          <Badge key={tier} tone={info.tone}>
                            {info.label}
                          </Badge>
                        );
                      })
                    ) : (
                      <Badge>No active tiers</Badge>
                    )}
                  </div>
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                    Server code examples
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button
                      variant={serverLanguage === "python" ? "primary" : "secondary"}
                      size="sm"
                      onClick={() => setServerLanguage("python")}
                    >
                      Python
                    </Button>
                    <Button
                      variant={serverLanguage === "node" ? "primary" : "secondary"}
                      size="sm"
                      onClick={() => setServerLanguage("node")}
                    >
                      Node.js
                    </Button>
                  </div>
                </div>
              </div>

              <div className="mt-6">
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">
                  Download and store the SDK
                </p>
                <div className="mt-2 grid gap-3 sm:grid-cols-3">
                  <a
                    href="/sdk/bouncer-sdk-python.zip"
                    download
                    className="rounded-lg border border-line-strong/60 bg-surface-raised px-4 py-3 text-sm font-semibold text-ink transition hover:bg-line/35"
                  >
                    Python SDK
                    <span className="mt-0.5 block text-xs font-normal text-muted">
                      Server · .zip
                    </span>
                  </a>
                  <a
                    href="/sdk/bouncer-sdk-node.zip"
                    download
                    className="rounded-lg border border-line-strong/60 bg-surface-raised px-4 py-3 text-sm font-semibold text-ink transition hover:bg-line/35"
                  >
                    Node.js SDK
                    <span className="mt-0.5 block text-xs font-normal text-muted">
                      Server · .zip
                    </span>
                  </a>
                  <a
                    href="/sdk/bouncer-sdk-browser.zip"
                    download
                    className="rounded-lg border border-line-strong/60 bg-surface-raised px-4 py-3 text-sm font-semibold text-ink transition hover:bg-line/35"
                  >
                    Browser SDK
                    <span className="mt-0.5 block text-xs font-normal text-muted">
                      Storefront · .zip
                    </span>
                  </a>
                </div>

                <div className="mt-4 rounded-xl border border-line-strong/45 bg-canvas-deep/35 p-4 sm:p-5">
                  <p className="text-base font-bold text-ink">Where to store each SDK</p>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted">
                    Only download the SDKs you use. Server SDKs go in your backend project. The
                    browser SDK goes in your storefront frontend.
                  </p>
                  <div className="mt-4 grid gap-3 lg:grid-cols-3">
                    <div className="rounded-lg border border-line-strong/40 bg-surface/60 p-4">
                      <p className="text-sm font-bold text-ink">Python SDK</p>
                      <p className="mt-1.5 text-sm leading-relaxed text-muted">
                        Unzip <code className={pathPillClass}>bouncer-sdk-python.zip</code> and copy
                        the <code className={pathPillClass}>bouncer_sdk/</code> folder into your
                        backend project root, next to your app file.
                      </p>
                      <pre className="mt-3 overflow-x-auto rounded-lg border border-slate-300 bg-white p-3 font-mono text-[13px] font-semibold leading-5 text-slate-900">{`your-backend/
├── app.py
└── bouncer_sdk/   ← paste here`}</pre>
                      <p className="mt-2.5 text-sm leading-relaxed text-muted">
                        Then run <code className={pathPillClass}>pip install pyjwt</code> in your
                        backend environment.
                      </p>
                    </div>
                    <div className="rounded-lg border border-line-strong/40 bg-surface/60 p-4">
                      <p className="text-sm font-bold text-ink">Node.js SDK</p>
                      <p className="mt-1.5 text-sm leading-relaxed text-muted">
                        Unzip <code className={pathPillClass}>bouncer-sdk-node.zip</code> into a
                        folder in your backend project, for example{" "}
                        <code className={pathPillClass}>vendor/bouncer-node/</code>.
                      </p>
                      <pre className="mt-3 overflow-x-auto rounded-lg border border-slate-300 bg-white p-3 font-mono text-[13px] font-semibold leading-5 text-slate-900">{`your-backend/
├── server.js
└── vendor/bouncer-node/   ← unzip here`}</pre>
                      <p className="mt-2.5 text-sm leading-relaxed text-muted">
                        Then run{" "}
                        <code className={pathPillClass}>npm install ./vendor/bouncer-node</code>{" "}
                        inside your backend project.
                      </p>
                    </div>
                    <div className="rounded-lg border border-line-strong/40 bg-surface/60 p-4">
                      <p className="text-sm font-bold text-ink">Browser SDK</p>
                      <p className="mt-1.5 text-sm leading-relaxed text-muted">
                        Unzip <code className={pathPillClass}>bouncer-sdk-browser.zip</code> and
                        copy <code className={pathPillClass}>bouncer-browser.js</code> into your
                        storefront frontend, for example{" "}
                        <code className={pathPillClass}>src/vendor/</code>.
                      </p>
                      <pre className="mt-3 overflow-x-auto rounded-lg border border-slate-300 bg-white p-3 font-mono text-[13px] font-semibold leading-5 text-slate-900">{`your-storefront/
├── src/CheckoutGate.jsx
└── src/vendor/bouncer-browser.js   ← paste here`}</pre>
                      <p className="mt-2.5 text-sm leading-relaxed text-muted">
                        Import it with a relative path in your storefront code. Never put a server
                        SDK in browser files.
                      </p>
                    </div>
                  </div>
                </div>
                <p className="mt-3 text-sm leading-relaxed text-muted">
                  Keys and URLs are available on the{" "}
                  <strong className="text-ink">API</strong> page.
                </p>
              </div>
            </Card>

            <Card>
              <SectionHeader
                eyebrow="Steps"
                title={`Connect ${displayName}`}
                description="Follow these in order. Code blocks include copy buttons, and placeholders are already filled with your client details."
              />
              <ol className="space-y-4">
                {integrationSteps.map((step, index) => (
                  <IntegrationStep
                    key={step.key}
                    number={index + 1}
                    title={step.title}
                    description={step.description}
                    where={step.where}
                    whereTone={step.whereTone}
                  >
                    {step.content}
                  </IntegrationStep>
                ))}
              </ol>
            </Card>
          </div>
        ) : null}
      </SidebarLayout>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm?.title}
        message={confirm?.message}
        confirmLabel={confirm?.confirmLabel}
        tone={confirm?.tone}
        busy={actionBusy}
        onConfirm={runConfirmed}
        onClose={() => {
          if (!actionBusy) setConfirm(null);
        }}
      />
      <Toast toast={toast} onDismiss={dismissToast} />
    </>
  );
}
