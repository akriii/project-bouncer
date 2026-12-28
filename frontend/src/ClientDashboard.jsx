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
import {
  Badge,
  BigStat,
  Button,
  Card,
  ConfirmDialog,
  CopyButton,
  Field,
  Notice,
  SectionHeader,
  Spinner,
  Toast,
} from "./components/ui";

const SECTION_IDS = ["overview", "setup", "controls", "integration"];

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
    label: "Connect",
    items: [{ id: "integration", label: "API & integration", icon: "integration" }],
  },
];

const SECTION_META = {
  overview: {
    title: "Overview",
    description: "A live, read-only view of visitors moving through your current drop.",
  },
  setup: {
    title: "Drop setup",
    description: "Configure redirect, scheduling, release rate, and pre-auth for this event.",
  },
  controls: {
    title: "Drop controls",
    description: "Trigger the Grand Shuffle or clear a lane only when you intend to act.",
  },
  integration: {
    title: "API & integration",
    description: "Connect your storefront using your client ID, secret key, and waiting room link.",
  },
};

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

  const [saving, setSaving] = useState(false);
  const [showSecret, setShowSecret] = useState(false);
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
    setDraft(emptyDraft);
    setFieldErrors({});
    setShowSecret(false);
    setPageError("");
    setConfigError("");
    setCredentialsError("");
    setLoginSecret("");
    setLoginError(message);
  }, []);

  const handleAuthFailure = useCallback(
    (error) => {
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

  useEffect(() => {
    if (!token) return undefined;
    const timer = setTimeout(() => {
      loadConfig();
      loadCredentials();
    }, 0);
    return () => clearTimeout(timer);
  }, [token, loadConfig, loadCredentials]);

  usePolling(loadMetrics, 3000, Boolean(token));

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
      setConfigError("Pre-auth window must be a whole number between 1 and 120 hours.");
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
  };

  const stage = metrics?.drop_stage || config?.drop_stage || "Idle";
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
      title: "Trigger Go-Live?",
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
            : data?.message || "Go-Live could not be started.",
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
      message: `This immediately removes every visitor in ${flushLaneLabel} for ${clientId}. Visitors are NOT admitted — they are simply removed from the queue and must rejoin.`,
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

  if (loading && !config) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <Card className="flex w-full max-w-sm flex-col items-center gap-3 py-10 text-center">
          <Spinner className="h-7 w-7" />
          <p className="text-sm text-muted">Loading your drop control room…</p>
        </Card>
      </div>
    );
  }

  if (!config) {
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

  const displayName = config.name || clientId;
  const waitingRoomUrl = `${window.location.origin}/?client_id=${encodeURIComponent(clientId)}`;
  const eventId = config.event_id || "default";
  const handoffParams = new URLSearchParams({
    client_id: clientId,
    event_id: eventId,
  });
  if (config.redirect_url) handoffParams.set("return_to", config.redirect_url);
  handoffParams.set("pre_auth_assertion", "<PRE_AUTH_ASSERTION>");
  if ((config.tiers || []).includes("tier3_lottery")) {
    handoffParams.set("intent_token", "<INTENT_TOKEN>");
  }
  const handoffUrlTemplate = `${window.location.origin}/?${handoffParams.toString()}`;
  const browserSdkSnippet = `import { startWaitingRoom } from "./bouncer-browser.js"; // copy from sdk/browser/

startWaitingRoom({
  waitingRoomUrl: "${window.location.origin}/",
  clientId: "${clientId}",
  assertion: visitorAssertion, // signed by your backend
  intentToken: tier3IntentToken, // Tier 3 only
  returnTo: "${config.redirect_url || "https://your-store.example/checkout"}",
  eventId: "${eventId}",
});`;
  const hasTier3 = (config.tiers || []).includes("tier3_lottery");
  const serverSdkSnippet = `from bouncer_sdk import sign_pre_auth_assertion${
    hasTier3 ? ", sign_intent_token" : ""
  }

assertion = sign_pre_auth_assertion(
    BOUNCER_SECRET, "${clientId}", subject=user_id, ttl_seconds=300
)${
    hasTier3
      ? `\nintent = sign_intent_token(\n    BOUNCER_SECRET, "${clientId}", subject=user_id, event_id="${eventId}"\n)`
      : ""
  }`;
  const nodeServerSdkSnippet = `import { signPreAuthAssertion${
    hasTier3 ? ", signIntentToken" : ""
  } } from "@bouncer/node";

const assertion = signPreAuthAssertion(
  process.env.BOUNCER_SECRET,
  "${clientId}",
  userId,
  { ttlSeconds: 300 }
);${
    hasTier3
      ? `\nconst intent = signIntentToken(\n  process.env.BOUNCER_SECRET,\n  "${clientId}",\n  userId,\n  { eventId: "${eventId}", ttlSeconds: 300 }\n);`
      : ""
  }`;
  const maskedSecret = credentials?.secret_key
    ? `${credentials.key_prefix || credentials.secret_key.slice(0, 8)}${"•".repeat(20)}`
    : "Loading…";
  const meta = SECTION_META[section] || SECTION_META.overview;

  return (
    <>
      <SidebarLayout
        workspaceLabel="Client dashboard"
        workspaceName={displayName}
        workspaceMeta={clientId}
        workspaceBadge={
          <Badge tone={stageTone(stage)}>
            {isLive ? <span className="h-1.5 w-1.5 rounded-full bg-live" /> : null}
            {stage}
          </Badge>
        }
        roleLabel="Bouncer Client"
        navGroups={NAV_GROUPS}
        activeSection={section}
        onSelectSection={selectSection}
        pageTitle={meta.title}
        pageDescription={meta.description}
        statusNode={
          <span className="hidden items-center gap-2 text-xs text-subtle sm:flex">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-live" />
            Updates every 3s
          </span>
        }
        refreshButton={
          <Button variant="secondary" size="sm" onClick={refreshAll}>
            Refresh
          </Button>
        }
        onLogout={() => logout()}
      >
        {pageError ? (
          <Notice tone="danger" className="mb-5">
            Live metrics are temporarily unavailable: {pageError}
          </Notice>
        ) : null}

        {section === "overview" ? (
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
                hint="Live waiting-room connections"
                accent="ink"
              />
            </div>

            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Current drop"
                title="Event snapshot"
                description={`Read-only summary for event ${config.event_id}.`}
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
                    {config.start_time ? formatDateTime(config.start_time) : "Manual Go-Live"}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Release rate
                  </p>
                  <p className="mt-2 text-base font-semibold text-ink">
                    {config.process_rate} visitors / sec
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Pre-auth window
                  </p>
                  <p className="mt-2 text-base font-semibold text-ink">
                    {config.pre_auth_window_hours} hours
                  </p>
                </div>
                <div className="sm:col-span-2">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                    Subscribed tiers
                  </p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(config.tiers || []).length > 0 ? (
                      (config.tiers || []).map((tier) => (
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
                    {config.redirect_url || "—"}
                  </p>
                </div>
              </div>
            </Card>
          </div>
        ) : null}

        {section === "setup" ? (
          <Card className="max-w-3xl p-6 sm:p-7">
            <SectionHeader
              eyebrow="Drop setup"
              title="How your waiting room behaves"
              description={`Changes apply to event ${config.event_id}. Clearing the start time makes the drop manual-only unless it is already live.`}
            />
            {configError ? (
              <Notice tone="danger" className="mb-4">
                {configError}
              </Notice>
            ) : null}
            <div className="mb-6 grid gap-4 rounded-xl border border-line/45 bg-canvas-deep/40 p-5 text-sm sm:grid-cols-3">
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
                  Pre-auth opens
                </p>
                <p className="mt-2 text-muted">{formatDateTime(config.pre_auth_opens_at)}</p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Pre-auth window
                </p>
                <p className="mt-2 text-muted">{config.pre_auth_window_hours} hours</p>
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
                hint="Comma-separated origins only (no paths), e.g. https://your-store.example"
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
                  hint="Shown in your local timezone. Leave blank for manual Go-Live only."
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
                  label="Pre-auth window (hours)"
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
                        Auto-start at start time
                      </span>
                      <span className="mt-0.5 block text-xs text-subtle">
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

        {section === "controls" ? (
          <div className="grid max-w-5xl gap-6 lg:grid-cols-2">
            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Go live"
                title="Start the Grand Shuffle"
                description="Shuffles the holding pool and moves everyone into the active queue together."
              />
              <Button className="w-full" size="lg" onClick={openGoLiveConfirm} disabled={isLive}>
                {isLive ? "Drop is live" : "Go Live — Grand Shuffle"}
              </Button>
              <p className="mt-3 text-xs leading-relaxed text-subtle">
                {isLive
                  ? "This event is currently live. A second Go-Live is blocked until another event is active."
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

        {section === "integration" ? (
          <Card className="max-w-3xl p-6 sm:p-7">
            <SectionHeader
              eyebrow="API keys & integration"
              title="Connect your storefront"
              description="Use the public client ID in browser code. Keep the secret key on your backend only."
            />
            {credentialsError ? (
              <Notice tone="danger" className="mb-4">
                {credentialsError}
              </Notice>
            ) : null}
            <div className="space-y-5">
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Client ID
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <code className="min-w-0 flex-1 break-all text-xs text-ink">{clientId}</code>
                  <CopyButton value={clientId} />
                </div>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Secret key
                </p>
                <div className="mt-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <code className="block break-all text-xs text-ink">
                    {showSecret && credentials?.secret_key
                      ? credentials.secret_key
                      : maskedSecret}
                  </code>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setShowSecret((visible) => !visible)}
                      disabled={!credentials?.secret_key}
                    >
                      {showSecret ? "Hide" : "Reveal"}
                    </Button>
                    <CopyButton value={credentials?.secret_key} label="Copy secret" />
                  </div>
                </div>
                {credentials ? (
                  <p className="mt-2 text-xs text-subtle">
                    Prefix {credentials.key_prefix || "—"}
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
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  API base
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <code className="min-w-0 flex-1 break-all text-xs text-ink">{API_BASE}</code>
                  <CopyButton value={API_BASE} />
                </div>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Waiting room link
                </p>
                <div className="mt-2 flex items-center gap-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <code className="min-w-0 flex-1 break-all text-xs text-ink">
                    {waitingRoomUrl}
                  </code>
                  <CopyButton value={waitingRoomUrl} />
                </div>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Signed handoff URL template
                </p>
                <div className="mt-2 flex items-start gap-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <code className="min-w-0 flex-1 break-all text-xs text-ink">
                    {handoffUrlTemplate}
                  </code>
                  <CopyButton value={handoffUrlTemplate} />
                </div>
                <p className="mt-2 text-xs text-subtle">
                  Replace the placeholders with signed tokens from your backend. The waiting room
                  strips them from the address bar, exchanges the assertion for a fast pass, and
                  sends the correct headers to Bouncer. A pre-exchanged{" "}
                  <code className="text-ink">pre_auth_token</code> is also accepted.
                </p>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Browser SDK
                </p>
                <div className="mt-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <pre className="overflow-x-auto whitespace-pre text-xs leading-relaxed text-ink">
                    {browserSdkSnippet}
                  </pre>
                  <div className="mt-3">
                    <CopyButton value={browserSdkSnippet} label="Copy browser snippet" />
                  </div>
                </div>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Server SDK · Python
                </p>
                <div className="mt-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <pre className="overflow-x-auto whitespace-pre text-xs leading-relaxed text-ink">
                    {serverSdkSnippet}
                  </pre>
                  <div className="mt-3">
                    <CopyButton value={serverSdkSnippet} label="Copy Python snippet" />
                  </div>
                </div>
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-subtle">
                  Server SDK · Node.js
                </p>
                <div className="mt-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-3">
                  <pre className="overflow-x-auto whitespace-pre text-xs leading-relaxed text-ink">
                    {nodeServerSdkSnippet}
                  </pre>
                  <div className="mt-3">
                    <CopyButton value={nodeServerSdkSnippet} label="Copy Node.js snippet" />
                  </div>
                </div>
              </div>
            </div>
          </Card>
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
