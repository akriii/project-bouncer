import { useCallback, useEffect, useState } from "react";
import { apiFetchBlob, apiRequest } from "./utils/api";
import { PLANS, PLAN_BY_ID } from "./public/content";
import {
  datetimeLocalToIso,
  formatDateTime,
  formatNumber,
  isTruthyFlag,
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
  Callout,
  Card,
  ConfirmDialog,
  CopyButton,
  EmptyState,
  Field,
  Modal,
  Notice,
  SectionHeader,
  Spinner,
  Toast,
} from "./components/ui";

const SECTION_IDS = ["overview", "payments", "subscriptions", "clients", "provision"];

const NAV_GROUPS = [
  {
    label: "Monitor",
    items: [{ id: "overview", label: "Overview", icon: "overview" }],
  },
  {
    label: "Billing",
    items: [
      { id: "payments", label: "Payments", icon: "payments" },
      { id: "subscriptions", label: "Subscriptions", icon: "subscription" },
    ],
  },
  {
    label: "Manage",
    items: [{ id: "clients", label: "Clients", icon: "clients" }],
  },
  {
    label: "Provisioning",
    items: [{ id: "provision", label: "Provision client", icon: "provision" }],
  },
];

const SECTION_META = {
  overview: {
    title: "Platform overview",
    description: "High level platform health and subscription distribution across all clients.",
  },
  payments: {
    title: "Payments",
    description: "Review manual DuitNow QR and bank transfer proofs, then approve or reject them.",
  },
  subscriptions: {
    title: "Subscriptions",
    description: "Inspect plan periods, change plans, and apply manual extensions.",
  },
  clients: {
    title: "Clients",
    description:
      "Browse subscribed clients, inspect drop activity, and open an account for details and actions.",
  },
  provision: {
    title: "Provision client",
    description: "Create a new tenant with tiers, a signing secret, and its default drop.",
  },
};

const PAYMENT_STATUS_OPTIONS = [
  { value: "all", label: "All statuses" },
  { value: "pending_review", label: "Pending review" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

const SUBSCRIPTION_STATUS_OPTIONS = [
  "all",
  "pending_payment",
  "pending_review",
  "approved",
  "active",
  "grace",
  "suspended",
  "rejected",
];

const SUBSCRIPTION_TONES = {
  active: "live",
  grace: "accent",
  suspended: "danger",
  pending_payment: "info",
  pending_review: "info",
  approved: "accent",
  rejected: "danger",
};

function formatStatusLabel(status) {
  return String(status || "").replaceAll("_", " ");
}

const TIER_OPTIONS = [
  {
    value: "tier1_queue",
    label: "Tier 1 · Queue",
    hint: "FIFO waiting room with metered release",
  },
  {
    value: "tier2_waf",
    label: "Tier 2 · WAF",
    hint: "Bot signatures, rate limits, browser checks",
  },
  {
    value: "tier3_lottery",
    label: "Tier 3 · Lottery",
    hint: "Intent tokens, holding pool, Grand Shuffle",
  },
];

const emptyCreateForm = {
  client_id: "",
  name: "",
  tiers: ["tier1_queue"],
  redirect_url: "",
  allowed_origins: "",
  start_time: "",
  auto_start: false,
  process_rate: "20",
  pre_auth_window_hours: "48",
};

function InfoRow({ label, children }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">{label}</p>
      <div className="mt-1 break-all text-sm text-muted">{children}</div>
    </div>
  );
}

export default function AdminDashboard() {
  const [section, selectSection] = useHashSection(SECTION_IDS, "overview");

  const [token, setToken] = useState(
    () => sessionStorage.getItem("bouncer_admin_token") || sessionStorage.getItem("adminToken") || ""
  );

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState("");

  const [metrics, setMetrics] = useState(null);
  const [clients, setClients] = useState([]);
  const [loading, setLoading] = useState(Boolean(token));
  const [dashboardError, setDashboardError] = useState("");
  const [lastUpdated, setLastUpdated] = useState(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [tierFilter, setTierFilter] = useState("all");

  const [toast, setToast] = useState(null);

  const [createForm, setCreateForm] = useState(emptyCreateForm);
  const [createFieldErrors, setCreateFieldErrors] = useState({});
  const [createError, setCreateError] = useState("");
  const [createBusy, setCreateBusy] = useState(false);

  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState(null);
  const [audit, setAudit] = useState([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [detailBusy, setDetailBusy] = useState("");
  const [nameDraft, setNameDraft] = useState("");
  const [tierDraft, setTierDraft] = useState([]);

  const [confirm, setConfirm] = useState(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [secretModal, setSecretModal] = useState(null);

  const [payments, setPayments] = useState([]);
  const [paymentCounts, setPaymentCounts] = useState(null);
  const [paymentFilter, setPaymentFilter] = useState("pending_review");
  const [subscriptions, setSubscriptions] = useState([]);
  const [subscriptionFilter, setSubscriptionFilter] = useState("all");
  const [billingError, setBillingError] = useState("");
  const [billingBusy, setBillingBusy] = useState("");

  const [paymentModal, setPaymentModal] = useState(null);
  const [proofState, setProofState] = useState({ url: "", loading: false, error: "" });
  const [approveNotes, setApproveNotes] = useState("");
  const [rejectReason, setRejectReason] = useState("");

  const [subscriptionModalId, setSubscriptionModalId] = useState("");
  const [subscriptionDetail, setSubscriptionDetail] = useState(null);
  const [subscriptionDetailError, setSubscriptionDetailError] = useState("");
  const [subscriptionDetailLoading, setSubscriptionDetailLoading] = useState(false);
  const [planDraft, setPlanDraft] = useState("");
  const [extendDays, setExtendDays] = useState("30");

  const notify = useCallback((message, tone = "accent") => {
    setToast({ message, tone });
  }, []);

  const dismissToast = useCallback(() => setToast(null), []);

  const selectNav = (next) => {
    if (next === "provision" && section !== "provision") {
      setCreateForm(emptyCreateForm);
      setCreateFieldErrors({});
      setCreateError("");
    }
    selectSection(next);
  };

  const logout = useCallback((message = "") => {
    sessionStorage.removeItem("bouncer_admin_token");
    sessionStorage.removeItem("adminToken");
    setToken("");
    setMetrics(null);
    setClients([]);
    setLastUpdated(null);
    setDashboardError("");
    setSearch("");
    setStatusFilter("all");
    setTierFilter("all");
    setSelectedId("");
    setDetail(null);
    setAudit([]);
    setConfirm(null);
    setSecretModal(null);
    setPayments([]);
    setPaymentCounts(null);
    setPaymentFilter("pending_review");
    setSubscriptions([]);
    setSubscriptionFilter("all");
    setBillingError("");
    setBillingBusy("");
    setPaymentModal(null);
    setProofState({ url: "", loading: false, error: "" });
    setApproveNotes("");
    setRejectReason("");
    setSubscriptionModalId("");
    setSubscriptionDetail(null);
    setSubscriptionDetailError("");
    setLoading(false);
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

  const loadDashboard = useCallback(async () => {
    if (!token) return;
    try {
      const [metricsData, clientsData] = await Promise.all([
        apiRequest("/admin/metrics", { token }),
        apiRequest("/admin/clients", { token }),
      ]);
      setMetrics(metricsData);
      setClients(clientsData.clients || []);
      setLastUpdated(new Date());
      setDashboardError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setDashboardError(error.message);
    } finally {
      setLoading(false);
    }
  }, [token, handleAuthFailure]);

  const loadBilling = useCallback(async () => {
    if (!token) return;
    try {
      const [paymentsData, subscriptionsData] = await Promise.all([
        apiRequest("/admin/payments", { token }),
        apiRequest("/admin/subscriptions", { token }),
      ]);
      setPayments(paymentsData.payments || []);
      setPaymentCounts(paymentsData.counts || null);
      setSubscriptions(subscriptionsData.subscriptions || []);
      setBillingError("");
    } catch (error) {
      if (!handleAuthFailure(error)) setBillingError(error.message);
    }
  }, [token, handleAuthFailure]);

  usePolling(loadDashboard, 4000, Boolean(token));
  usePolling(loadBilling, 6000, Boolean(token));

  useEffect(() => {
    return () => {
      if (proofState.url) URL.revokeObjectURL(proofState.url);
    };
  }, [proofState.url]);

  const fetchDetail = useCallback(
    async (clientId) => {
      if (!clientId || !token) return;
      setDetailLoading(true);
      setDetailError("");
      try {
        const [detailData, auditData] = await Promise.all([
          apiRequest(`/admin/clients/${encodeURIComponent(clientId)}`, { token }),
          apiRequest(`/admin/clients/${encodeURIComponent(clientId)}/audit?limit=50`, { token }),
        ]);
        setDetail(detailData);
        setNameDraft(detailData.name || "");
        setTierDraft(detailData.tiers || []);
        setAudit(auditData.audit || []);
      } catch (error) {
        if (!handleAuthFailure(error)) setDetailError(error.message);
      } finally {
        setDetailLoading(false);
      }
    },
    [token, handleAuthFailure]
  );

  const closeClient = useCallback(() => {
    setSelectedId("");
    setDetail(null);
    setAudit([]);
    setDetailError("");
    setDetailBusy("");
  }, []);

  const openClient = (client) => {
    setSelectedId(client.client_id);
    setDetail(null);
    setAudit([]);
    setDetailError("");
    fetchDetail(client.client_id);
  };

  const handleLogin = async (event) => {
    event.preventDefault();
    setLoginError("");
    setLoginBusy(true);
    try {
      const data = await apiRequest("/admin/login", {
        method: "POST",
        body: { username, password },
      });
      sessionStorage.setItem("bouncer_admin_token", data.access_token);
      sessionStorage.removeItem("adminToken");
      setPassword("");
      setLoading(true);
      setToken(data.access_token);
    } catch (error) {
      setLoginError(error.message);
    } finally {
      setLoginBusy(false);
    }
  };

  const toggleCreateTier = (tier) => {
    setCreateForm((prev) => ({
      ...prev,
      tiers: prev.tiers.includes(tier)
        ? prev.tiers.filter((item) => item !== tier)
        : [...prev.tiers, tier],
    }));
  };

  const submitCreate = async (event) => {
    event?.preventDefault();
    setCreateError("");
    const validationErrors = {};
    const redirectError = validateRedirectUrl(createForm.redirect_url);
    if (redirectError) validationErrors.redirect_url = redirectError;
    const originsError = validateAllowedOrigins(createForm.allowed_origins);
    if (originsError) validationErrors.allowed_origins = originsError;
    if (Object.keys(validationErrors).length > 0) {
      setCreateFieldErrors(validationErrors);
      setCreateError("Fix the highlighted fields before creating the client.");
      return;
    }
    setCreateFieldErrors({});
    let normalizedOrigins = "";
    try {
      normalizedOrigins = normalizeAllowedOrigins(createForm.allowed_origins);
    } catch (error) {
      setCreateFieldErrors({ allowed_origins: error.message });
      setCreateError(error.message);
      return;
    }
    const processRate = Number(createForm.process_rate);
    const preAuthHours = Number(createForm.pre_auth_window_hours);
    if (!createForm.client_id.trim()) {
      setCreateError("Client ID is required.");
      return;
    }
    if (createForm.tiers.length === 0) {
      setCreateError("Select at least one tier.");
      return;
    }
    if (!Number.isFinite(processRate) || processRate <= 0 || processRate > 10000) {
      setCreateError("Process rate must be greater than 0 and at most 10,000.");
      return;
    }
    if (!Number.isInteger(preAuthHours) || preAuthHours < 1 || preAuthHours > 120) {
      setCreateError("Preauth window must be a whole number between 1 and 120 hours.");
      return;
    }
    setCreateBusy(true);
    try {
      const created = await apiRequest("/admin/clients", {
        method: "POST",
        token,
        body: {
          client_id: createForm.client_id.trim(),
          name: createForm.name.trim(),
          tiers: createForm.tiers,
          drop: {
            redirect_url: createForm.redirect_url.trim(),
            allowed_origins: normalizedOrigins,
            start_time: datetimeLocalToIso(createForm.start_time),
            auto_start: Boolean(createForm.auto_start),
            process_rate: processRate,
            pre_auth_window_hours: preAuthHours,
          },
        },
      });
      setCreateForm(emptyCreateForm);
      setCreateFieldErrors({});
      setSecretModal({
        title: "Client created",
        clientId: created.client_id,
        secretKey: created.secret_key,
        note: "Copy this secret key now. It is shown once and cannot be retrieved again later.",
      });
      notify(`Client ${created.client_id} provisioned.`, "live");
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) setCreateError(error.message);
    } finally {
      setCreateBusy(false);
    }
  };

  const runConfirmed = async () => {
    if (!confirm) return;
    const current = confirm;
    setConfirmBusy(true);
    try {
      await current.action();
      setConfirm(null);
    } catch (error) {
      if (!handleAuthFailure(error)) {
        notify(error.message || "Action failed.", "danger");
      }
    } finally {
      setConfirmBusy(false);
    }
  };

  const runDetailAction = async (label, action) => {
    if (!detail) return;
    setDetailBusy(label);
    try {
      await action();
      await fetchDetail(detail.client_id);
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) {
        notify(error.message || "Action failed.", "danger");
      }
    } finally {
      setDetailBusy("");
    }
  };

  const saveName = () =>
    runDetailAction("name", async () => {
      await apiRequest(`/admin/clients/${encodeURIComponent(detail.client_id)}`, {
        method: "PATCH",
        token,
        body: { name: nameDraft.trim() },
      });
      notify("Client name updated.", "live");
    });

  const saveTiers = () => {
    if (tierDraft.length === 0) {
      notify("Select at least one tier.", "danger");
      return;
    }
    return runDetailAction("tiers", async () => {
      await apiRequest(`/admin/clients/${encodeURIComponent(detail.client_id)}/tiers`, {
        method: "PUT",
        token,
        body: { tiers: tierDraft },
      });
      notify("Client tiers updated.", "live");
    });
  };

  const openGoLiveConfirm = () => {
    if (!detail) return;
    const eventId = detail.event_id || "default";
    setConfirm({
      title: `Go Live for ${detail.name || detail.client_id}?`,
      confirmLabel: "Trigger Grand Shuffle",
      tone: "primary",
      message: `This shuffles and releases the holding pool for ${detail.client_id}/${eventId}. The client will be marked live immediately.`,
      action: async () => {
        const data = await apiRequest(
          `/admin/clients/${encodeURIComponent(detail.client_id)}/go-live?event_id=${encodeURIComponent(
            eventId
          )}`,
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
        await fetchDetail(detail.client_id);
        await loadDashboard();
      },
    });
  };

  const openStatusConfirm = () => {
    if (!detail) return;
    const nextStatus = detail.status === "suspended" ? "active" : "suspended";
    const suspending = nextStatus === "suspended";
    setConfirm({
      title: suspending ? "Suspend this client?" : "Activate this client?",
      confirmLabel: suspending ? "Suspend client" : "Activate client",
      tone: suspending ? "danger" : "primary",
      message: suspending
        ? `${detail.client_id} will be blocked from /login, /join, and the client dashboard immediately. Their queue and metrics are not flushed.`
        : `${detail.client_id} will be allowed to join drops and sign in to the client dashboard again.`,
      action: async () => {
        await apiRequest(`/admin/clients/${encodeURIComponent(detail.client_id)}`, {
          method: "PATCH",
          token,
          body: { status: nextStatus },
        });
        notify(
          suspending
            ? `Client ${detail.client_id} suspended.`
            : `Client ${detail.client_id} activated.`,
          suspending ? "accent" : "live"
        );
        await fetchDetail(detail.client_id);
        await loadDashboard();
      },
    });
  };

  const openRotateConfirm = () => {
    if (!detail) return;
    setConfirm({
      title: "Rotate this client's secret?",
      confirmLabel: "Rotate secret",
      tone: "danger",
      message:
        "A new secret key is generated immediately. The old secret stays valid for intent tokens for 24 hours, then stops working. Update the client's backend right away.",
      action: async () => {
        const data = await apiRequest(
          `/admin/clients/${encodeURIComponent(detail.client_id)}/rotate-secret`,
          { method: "POST", token }
        );
        closeClient();
        setSecretModal({
          title: "Secret rotated",
          clientId: data.client_id,
          secretKey: data.secret_key,
          note: `The previous secret stays valid until ${formatDateTime(
            data.previous_valid_until
          )}. Copy the new secret now. It will not be shown again.`,
        });
        notify(`Secret rotated for ${data.client_id}.`, "live");
        await loadDashboard();
      },
    });
  };

  const openRevokeConfirm = () => {
    if (!detail) return;
    setConfirm({
      title: "Revoke client dashboard sessions?",
      confirmLabel: "Revoke sessions",
      tone: "danger",
      message:
        "Every client dashboard session token for this client is invalidated immediately. Admin sessions and visitor waiting room sessions are unaffected.",
      action: async () => {
        const data = await apiRequest(
          `/admin/clients/${encodeURIComponent(detail.client_id)}/revoke-sessions`,
          { method: "POST", token }
        );
        notify(
          `Revoked sessions for ${data.client_id} (token version ${data.token_version}).`,
          "live"
        );
        await loadDashboard();
      },
    });
  };

  const loadPaymentProof = async (paymentId) => {
    setProofState({ url: "", loading: true, error: "" });
    try {
      const { blob, contentType } = await apiFetchBlob(
        `/admin/payments/${encodeURIComponent(paymentId)}/proof`,
        { token }
      );
      const url = URL.createObjectURL(blob);
      setProofState({ url, contentType, loading: false, error: "" });
    } catch (error) {
      if (!handleAuthFailure(error)) {
        setProofState({ url: "", loading: false, error: error.message });
      }
    }
  };

  const closePaymentModal = () => {
    if (proofState.url) URL.revokeObjectURL(proofState.url);
    setPaymentModal(null);
    setProofState({ url: "", loading: false, error: "" });
    setApproveNotes("");
    setRejectReason("");
  };

  const openPaymentModal = (payment) => {
    setPaymentModal(payment);
    setApproveNotes("");
    setRejectReason("");
    loadPaymentProof(payment.payment_id);
  };

  const handleApprovePayment = async () => {
    if (!paymentModal) return;
    setBillingBusy("approve");
    try {
      await apiRequest(`/admin/payments/${encodeURIComponent(paymentModal.payment_id)}/approve`, {
        method: "POST",
        token,
        body: { notes: approveNotes.trim() },
      });
      notify(`Payment approved for ${paymentModal.organization_name || paymentModal.account_email || paymentModal.payment_id}.`, "live");
      closePaymentModal();
      await loadBilling();
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) notify(error.message || "Could not approve payment.", "danger");
    } finally {
      setBillingBusy("");
    }
  };

  const handleRejectPayment = async () => {
    if (!paymentModal) return;
    const reason = rejectReason.trim();
    if (reason.length < 2) {
      notify("Enter a rejection reason with at least 2 characters.", "danger");
      return;
    }
    setBillingBusy("reject");
    try {
      await apiRequest(`/admin/payments/${encodeURIComponent(paymentModal.payment_id)}/reject`, {
        method: "POST",
        token,
        body: { reason },
      });
      notify(`Payment rejected for ${paymentModal.organization_name || paymentModal.account_email || paymentModal.payment_id}.`, "accent");
      closePaymentModal();
      await loadBilling();
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) notify(error.message || "Could not reject payment.", "danger");
    } finally {
      setBillingBusy("");
    }
  };

  const fetchSubscriptionDetail = useCallback(
    async (subscriptionId) => {
      if (!subscriptionId || !token) return;
      setSubscriptionDetailLoading(true);
      setSubscriptionDetailError("");
      try {
        const result = await apiRequest(
          `/admin/subscriptions/${encodeURIComponent(subscriptionId)}`,
          { token }
        );
        setSubscriptionDetail(result);
        setPlanDraft(result.subscription?.plan_id || "");
      } catch (error) {
        if (!handleAuthFailure(error)) {
          setSubscriptionDetailError(error.message || "Could not load subscription.");
        }
      } finally {
        setSubscriptionDetailLoading(false);
      }
    },
    [token, handleAuthFailure]
  );

  const openSubscriptionDetail = (subscriptionId) => {
    setSubscriptionModalId(subscriptionId);
    setSubscriptionDetail(null);
    setSubscriptionDetailError("");
    setExtendDays("30");
    fetchSubscriptionDetail(subscriptionId);
  };

  const closeSubscriptionModal = () => {
    setSubscriptionModalId("");
    setSubscriptionDetail(null);
    setSubscriptionDetailError("");
    setSubscriptionDetailLoading(false);
    setPlanDraft("");
  };

  const handleChangePlan = async () => {
    if (!subscriptionModalId || !planDraft) return;
    setBillingBusy("plan");
    try {
      await apiRequest(
        `/admin/subscriptions/${encodeURIComponent(subscriptionModalId)}/plan`,
        { method: "PATCH", token, body: { plan_id: planDraft } }
      );
      notify("Subscription plan updated and workspace tiers synced.", "live");
      await fetchSubscriptionDetail(subscriptionModalId);
      await loadBilling();
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) notify(error.message || "Could not change plan.", "danger");
    } finally {
      setBillingBusy("");
    }
  };

  const handleExtendSubscription = async () => {
    if (!subscriptionModalId) return;
    const days = Number(extendDays);
    if (!Number.isInteger(days) || days < 1 || days > 365) {
      notify("Extension must be a whole number of days between 1 and 365.", "danger");
      return;
    }
    setBillingBusy("extend");
    try {
      await apiRequest(
        `/admin/subscriptions/${encodeURIComponent(subscriptionModalId)}/extend`,
        { method: "POST", token, body: { days } }
      );
      notify(`Subscription extended by ${days} day(s).`, "live");
      await fetchSubscriptionDetail(subscriptionModalId);
      await loadBilling();
      await loadDashboard();
    } catch (error) {
      if (!handleAuthFailure(error)) notify(error.message || "Could not extend subscription.", "danger");
    } finally {
      setBillingBusy("");
    }
  };

  const refreshEverything = () => {
    loadDashboard();
    loadBilling();
    if (subscriptionModalId) fetchSubscriptionDetail(subscriptionModalId);
  };

  const tierCounts = metrics?.tier_counts || { tier1: 0, tier2: 0, tier3: 0 };
  const totalClients = metrics?.total_clients ?? clients.length;
  const selectedSummary = clients.find((client) => client.client_id === selectedId);
  const meta = SECTION_META[section] || SECTION_META.overview;

  const filteredClients = clients.filter((client) => {
    const query = search.trim().toLowerCase();
    if (query) {
      const haystack = [client.name, client.client_id, client.redirect_url]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    if (statusFilter !== "all" && client.status !== statusFilter) return false;
    if (tierFilter !== "all" && !(client.tiers || []).includes(tierFilter)) return false;
    return true;
  });

  const filteredPayments = payments.filter(
    (payment) => paymentFilter === "all" || payment.status === paymentFilter
  );
  const filteredSubscriptions = subscriptions.filter(
    (sub) => subscriptionFilter === "all" || sub.status === subscriptionFilter
  );

  if (!token) {
    return (
      <div className="flex min-h-screen items-center justify-center p-4">
        <div className="w-full max-w-md">
          <div className="mb-5 text-center">
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-accent">
              Bouncer
            </p>
            <p className="mt-1 text-sm text-muted">Platform operations</p>
          </div>
          <Card>
            <h1 className="text-2xl font-black tracking-tight text-ink">Admin Access</h1>
            <p className="mt-1 text-sm text-muted">
              Sign in to monitor clients, drops, and tier distribution.
            </p>
            {loginError ? (
              <Notice tone="danger" className="mt-4">
                {loginError}
              </Notice>
            ) : null}
            <form onSubmit={handleLogin} className="mt-5 space-y-4">
              <Field label="Username" htmlFor="admin-login-username">
                <input
                  id="admin-login-username"
                  type="text"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  className={inputClass}
                  required
                />
              </Field>
              <Field label="Password" htmlFor="admin-login-password">
                <input
                  id="admin-login-password"
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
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
              Store owner?{" "}
              <a className="font-semibold text-accent hover:underline" href="/dashboard">
                Open the Client Dashboard
              </a>
            </p>
          </Card>
        </div>
      </div>
    );
  }

  return (
    <>
      <SidebarLayout
        workspaceLabel="Admin console"
        workspaceName="Platform operator"
        workspaceMeta="Bouncer Admin"
        roleLabel="Bouncer Admin"
        navGroups={NAV_GROUPS}
        activeSection={section}
        onSelectSection={selectNav}
        pageTitle={meta.title}
        pageDescription={meta.description}
        statusNode={
          <span className="hidden items-center gap-2 text-xs text-subtle sm:flex">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-live" />
            {lastUpdated ? `Updated ${lastUpdated.toLocaleTimeString()}` : "Connecting…"}
          </span>
        }
        refreshButton={
          <Button variant="secondary" size="sm" onClick={refreshEverything}>
            Refresh
          </Button>
        }
        onLogout={() => logout()}
        contentClassName={["clients", "payments", "subscriptions"].includes(section) ? "max-w-7xl" : "max-w-6xl"}
      >
        {dashboardError ? (
          <Notice tone="danger" className="mb-5">
            Live data may be out of date: {dashboardError}
          </Notice>
        ) : null}

        {section === "overview" ? (
          <div className="space-y-6">
            <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
              <BigStat
                label="Pending Payments"
                value={formatNumber(metrics?.pending_payments ?? paymentCounts?.pending_review)}
                hint="Manual proofs waiting for review"
                accent="accent"
              />
              <BigStat
                label="Active Subscriptions"
                value={formatNumber(metrics?.active_subscriptions)}
                hint="Approved and currently active"
                accent="live"
              />
              <BigStat
                label="Total Clients"
                value={formatNumber(totalClients)}
                hint="Active and suspended tenants"
                accent="accent"
              />
              <BigStat
                label="Active Live Drops"
                value={formatNumber(metrics?.active_live_drops)}
                hint="Events currently live"
                accent="live"
              />
              <BigStat
                label="Active Sessions"
                value={formatNumber(metrics?.active_sessions)}
                hint="Connected visitors across clients"
                accent="info"
              />
              <BigStat
                label="Suspended Clients"
                value={formatNumber(metrics?.suspended_clients)}
                hint="Blocked from login and /join"
                accent="danger"
              />
            </div>

            <Card className="p-6 sm:p-7">
              <SectionHeader
                eyebrow="Subscriptions"
                title="Tier distribution"
                description="Tiers are modular. One client can subscribe to any combination."
              />
              <div className="grid gap-5 lg:grid-cols-3">
                {[
                  {
                    label: "Tier 1 · Queue",
                    count: tierCounts.tier1,
                    bar: "bg-accent",
                    text: "text-accent",
                  },
                  {
                    label: "Tier 2 · WAF",
                    count: tierCounts.tier2,
                    bar: "bg-info",
                    text: "text-info",
                  },
                  {
                    label: "Tier 3 · Lottery",
                    count: tierCounts.tier3,
                    bar: "bg-live",
                    text: "text-live",
                  },
                ].map((item) => {
                  const pct =
                    totalClients > 0 ? Math.round((Number(item.count || 0) / totalClients) * 100) : 0;
                  return (
                    <div
                      key={item.label}
                      className="rounded-2xl border border-line/45 bg-canvas-deep/35 p-5"
                    >
                      <div className="flex items-end justify-between gap-3">
                        <div>
                          <p className="text-sm font-semibold text-ink">{item.label}</p>
                          <p className="mt-1 text-xs text-subtle">{pct}% of clients</p>
                        </div>
                        <span className={`text-4xl font-black tabular-nums ${item.text}`}>
                          {formatNumber(item.count)}
                        </span>
                      </div>
                      <div className="mt-4 h-2.5 overflow-hidden rounded-full bg-canvas-deep/80">
                        <div
                          className={`h-full rounded-full ${item.bar}`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </Card>
          </div>
        ) : null}

        {section === "payments" ? (
          <Card className="p-5 sm:p-6">
            <SectionHeader
              eyebrow="Manual payments"
              title="Payment proof queue"
              description="Open a payment to preview the uploaded proof, then approve it or reject it with a reason."
            />
            {billingError ? (
              <Notice tone="danger" className="mb-4">
                Billing data may be out of date: {billingError}
              </Notice>
            ) : null}

            <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
              <div className="w-full max-w-xs">
                <Field label="Payment status" htmlFor="admin-payment-filter">
                  <select
                    id="admin-payment-filter"
                    value={paymentFilter}
                    onChange={(event) => setPaymentFilter(event.target.value)}
                    className={selectClass}
                  >
                    {PAYMENT_STATUS_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                        {paymentCounts && option.value !== "all"
                          ? ` (${paymentCounts[option.value] ?? 0})`
                          : paymentCounts && option.value === "all"
                            ? ` (${paymentCounts.total ?? 0})`
                            : ""}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              {paymentCounts ? (
                <div className="flex flex-wrap gap-2 text-xs font-semibold text-muted">
                  <span className="rounded-full border border-amber-300/40 bg-amber-400/10 px-3 py-1 text-amber-200">
                    Pending {paymentCounts.pending_review}
                  </span>
                  <span className="rounded-full border border-emerald-300/40 bg-emerald-400/10 px-3 py-1 text-emerald-200">
                    Approved {paymentCounts.approved}
                  </span>
                  <span className="rounded-full border border-rose-300/40 bg-rose-400/10 px-3 py-1 text-rose-200">
                    Rejected {paymentCounts.rejected}
                  </span>
                </div>
              ) : null}
            </div>

            {filteredPayments.length === 0 ? (
              <EmptyState
                title={
                  payments.length === 0
                    ? "No payments yet"
                    : paymentFilter === "pending_review"
                      ? "No payments waiting for review"
                      : "No matching payments"
                }
                description={
                  payments.length === 0
                    ? "Payment proofs uploaded through checkout or renewal appear here."
                    : "Try a different status filter."
                }
              />
            ) : (
              <>
                <div className="hidden overflow-x-auto rounded-xl border border-line/45 md:block">
                  <table className="w-full min-w-[1040px] text-left text-sm">
                    <thead className="bg-canvas-deep/55 text-[11px] uppercase tracking-[0.12em] text-subtle">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Submitted</th>
                        <th className="px-4 py-3 font-semibold">Organization</th>
                        <th className="px-4 py-3 font-semibold">Plan</th>
                        <th className="px-4 py-3 text-right font-semibold">Amount</th>
                        <th className="px-4 py-3 font-semibold">Method</th>
                        <th className="px-4 py-3 font-semibold">Reference</th>
                        <th className="px-4 py-3 font-semibold">Status</th>
                        <th className="px-4 py-3 text-right font-semibold"> </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line/35">
                      {filteredPayments.map((payment) => (
                        <tr
                          key={payment.payment_id}
                          onClick={() => openPaymentModal(payment)}
                          className="cursor-pointer transition hover:bg-surface-raised/55"
                        >
                          <td className="px-4 py-3.5 text-muted">
                            {formatDateTime(payment.submitted_at)}
                            {payment.is_renewal ? (
                              <span className="mt-1 block text-[11px] font-semibold uppercase tracking-wide text-accent">
                                Renewal
                              </span>
                            ) : null}
                          </td>
                          <td className="px-4 py-3.5">
                            <p className="font-semibold text-ink">
                              {payment.organization_name || "Unnamed organization"}
                            </p>
                            <p className="mt-0.5 break-all text-xs text-subtle">
                              {payment.account_email || "No email"}
                            </p>
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {payment.plan_name || PLAN_BY_ID[payment.plan_id]?.name || payment.plan_id}
                          </td>
                          <td className="px-4 py-3.5 text-right font-semibold tabular-nums text-ink">
                            RM{formatNumber(payment.amount_myr)}
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {payment.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {payment.reference || "Not set"}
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
                              {formatStatusLabel(payment.status)}
                            </Badge>
                          </td>
                          <td className="px-4 py-3.5 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={(event) => {
                                event.stopPropagation();
                                openPaymentModal(payment);
                              }}
                            >
                              Review
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="space-y-3 md:hidden">
                  {filteredPayments.map((payment) => (
                    <button
                      key={payment.payment_id}
                      type="button"
                      onClick={() => openPaymentModal(payment)}
                      className="w-full rounded-xl border border-line/50 bg-canvas-deep/30 p-4 text-left transition hover:bg-surface-raised/45"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-ink">
                            {payment.organization_name || "Unnamed organization"}
                          </p>
                          <p className="mt-0.5 break-all text-xs text-subtle">
                            {payment.account_email || "No email"}
                          </p>
                        </div>
                        <Badge
                          tone={
                            payment.status === "approved"
                              ? "live"
                              : payment.status === "rejected"
                                ? "danger"
                                : "accent"
                          }
                        >
                          {formatStatusLabel(payment.status)}
                        </Badge>
                      </div>
                      <p className="mt-3 text-sm font-semibold text-ink">
                        RM{formatNumber(payment.amount_myr)} ·{" "}
                        {payment.plan_name || PLAN_BY_ID[payment.plan_id]?.name || payment.plan_id}
                      </p>
                      <p className="mt-1 text-xs text-muted">
                        {formatDateTime(payment.submitted_at)}
                        {payment.reference ? ` · Ref ${payment.reference}` : ""}
                      </p>
                    </button>
                  ))}
                </div>
              </>
            )}
          </Card>
        ) : null}

        {section === "subscriptions" ? (
          <Card className="p-5 sm:p-6">
            <SectionHeader
              eyebrow="Subscriptions"
              title="Billing subscriptions"
              description="Open a subscription to inspect payment and event history, change the plan, or extend the period by 30 days."
            />
            {billingError ? (
              <Notice tone="danger" className="mb-4">
                Billing data may be out of date: {billingError}
              </Notice>
            ) : null}

            <div className="mb-5 max-w-xs">
              <Field label="Subscription status" htmlFor="admin-subscription-filter">
                <select
                  id="admin-subscription-filter"
                  value={subscriptionFilter}
                  onChange={(event) => setSubscriptionFilter(event.target.value)}
                  className={selectClass}
                >
                  {SUBSCRIPTION_STATUS_OPTIONS.map((status) => (
                    <option key={status} value={status}>
                      {status === "all" ? "All statuses" : formatStatusLabel(status)}
                    </option>
                  ))}
                </select>
              </Field>
            </div>

            {filteredSubscriptions.length === 0 ? (
              <EmptyState
                title={
                  subscriptions.length === 0
                    ? "No subscriptions yet"
                    : "No matching subscriptions"
                }
                description={
                  subscriptions.length === 0
                    ? "Signed-in accounts that start checkout appear here."
                    : "Try a different status filter."
                }
              />
            ) : (
              <>
                <div className="hidden overflow-x-auto rounded-xl border border-line/45 md:block">
                  <table className="w-full min-w-[1000px] text-left text-sm">
                    <thead className="bg-canvas-deep/55 text-[11px] uppercase tracking-[0.12em] text-subtle">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Organization</th>
                        <th className="px-4 py-3 font-semibold">Workspace</th>
                        <th className="px-4 py-3 font-semibold">Plan</th>
                        <th className="px-4 py-3 font-semibold">Status</th>
                        <th className="px-4 py-3 font-semibold">Period ends</th>
                        <th className="px-4 py-3 font-semibold">Grace ends</th>
                        <th className="px-4 py-3 text-right font-semibold">Days left</th>
                        <th className="px-4 py-3 text-right font-semibold"> </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line/35">
                      {filteredSubscriptions.map((sub) => (
                        <tr
                          key={sub.subscription_id}
                          onClick={() => openSubscriptionDetail(sub.subscription_id)}
                          className="cursor-pointer transition hover:bg-surface-raised/55"
                        >
                          <td className="px-4 py-3.5">
                            <p className="font-semibold text-ink">
                              {sub.organization_name || "Unnamed organization"}
                            </p>
                            <p className="mt-0.5 break-all text-xs text-subtle">
                              {sub.account_email || "No email"}
                            </p>
                          </td>
                          <td className="px-4 py-3.5 font-mono text-xs text-muted">
                            {sub.client_id || "Not created"}
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {sub.plan?.name || PLAN_BY_ID[sub.plan_id]?.name || sub.plan_id}
                          </td>
                          <td className="px-4 py-3.5">
                            <Badge tone={SUBSCRIPTION_TONES[sub.status] || "accent"}>
                              {formatStatusLabel(sub.status)}
                            </Badge>
                            {sub.pending_payment ? (
                              <span className="mt-1 block text-[11px] font-semibold text-accent">
                                Payment pending review
                              </span>
                            ) : null}
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {sub.current_period_end ? formatDateTime(sub.current_period_end) : "Not set"}
                          </td>
                          <td className="px-4 py-3.5 text-muted">
                            {sub.grace_ends_at ? formatDateTime(sub.grace_ends_at) : "Not set"}
                          </td>
                          <td className="px-4 py-3.5 text-right tabular-nums text-muted">
                            {sub.days_remaining == null ? "Not active" : sub.days_remaining}
                          </td>
                          <td className="px-4 py-3.5 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={(event) => {
                                event.stopPropagation();
                                openSubscriptionDetail(sub.subscription_id);
                              }}
                            >
                              View
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="space-y-3 md:hidden">
                  {filteredSubscriptions.map((sub) => (
                    <button
                      key={sub.subscription_id}
                      type="button"
                      onClick={() => openSubscriptionDetail(sub.subscription_id)}
                      className="w-full rounded-xl border border-line/50 bg-canvas-deep/30 p-4 text-left transition hover:bg-surface-raised/45"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-ink">
                            {sub.organization_name || "Unnamed organization"}
                          </p>
                          <p className="mt-0.5 break-all text-xs text-subtle">
                            {sub.account_email || "No email"}
                          </p>
                        </div>
                        <Badge tone={SUBSCRIPTION_TONES[sub.status] || "accent"}>
                          {formatStatusLabel(sub.status)}
                        </Badge>
                      </div>
                      <p className="mt-3 text-sm font-semibold text-ink">
                        {sub.plan?.name || PLAN_BY_ID[sub.plan_id]?.name || sub.plan_id} · RM
                        {formatNumber(sub.amount_myr)} / month
                      </p>
                      <p className="mt-1 text-xs text-muted">
                        Period ends {sub.current_period_end ? formatDateTime(sub.current_period_end) : "Not set"}
                      </p>
                    </button>
                  ))}
                </div>
              </>
            )}
          </Card>
        ) : null}

        {section === "clients" ? (
          <Card className="p-5 sm:p-6">
            <SectionHeader
              eyebrow="Client registry"
              title="Subscribed clients"
              description="Search or filter clients, then open a row to view details, audit history, and account actions."
              action={
                <Button onClick={() => selectNav("provision")} size="sm">
                  + Provision client
                </Button>
              }
            />

            <div className="mb-5 grid gap-3 sm:grid-cols-[minmax(0,1fr)_170px_190px]">
              <Field label="Search" htmlFor="admin-search">
                <input
                  id="admin-search"
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Name, client ID, or redirect URL"
                  className={inputClass}
                />
              </Field>
              <Field label="Account status" htmlFor="admin-status-filter">
                <select
                  id="admin-status-filter"
                  value={statusFilter}
                  onChange={(event) => setStatusFilter(event.target.value)}
                  className={selectClass}
                >
                  <option value="all">All statuses</option>
                  <option value="active">Active</option>
                  <option value="suspended">Suspended</option>
                </select>
              </Field>
              <Field label="Tier" htmlFor="admin-tier-filter">
                <select
                  id="admin-tier-filter"
                  value={tierFilter}
                  onChange={(event) => setTierFilter(event.target.value)}
                  className={selectClass}
                >
                  <option value="all">All tiers</option>
                  {TIER_OPTIONS.map((tier) => (
                    <option key={tier.value} value={tier.value}>
                      {tier.label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>

            {loading && clients.length === 0 ? (
              <div className="flex items-center justify-center gap-3 rounded-xl border border-line/45 bg-canvas-deep/30 py-12 text-sm text-muted">
                <Spinner />
                Loading clients…
              </div>
            ) : filteredClients.length === 0 ? (
              <EmptyState
                title={clients.length === 0 ? "No clients yet" : "No matching clients"}
                description={
                  clients.length === 0
                    ? "Provision the first client to start monitoring drops and totals."
                    : "Try clearing the search or changing the filters."
                }
              />
            ) : (
              <>
                <div className="hidden overflow-x-auto rounded-xl border border-line/45 md:block">
                  <table className="w-full min-w-[980px] text-left text-sm">
                    <thead className="bg-canvas-deep/55 text-[11px] uppercase tracking-[0.12em] text-subtle">
                      <tr>
                        <th className="px-4 py-3 font-semibold">Client</th>
                        <th className="px-4 py-3 font-semibold">Status</th>
                        <th className="px-4 py-3 font-semibold">Tiers</th>
                        <th className="px-4 py-3 font-semibold">Drop</th>
                        <th className="px-4 py-3 text-right font-semibold">Visitors</th>
                        <th className="px-4 py-3 text-right font-semibold">Queue</th>
                        <th className="px-4 py-3 text-right font-semibold">Pool</th>
                        <th className="px-4 py-3 font-semibold">Redirect</th>
                        <th className="px-4 py-3 text-right font-semibold"> </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line/35">
                      {filteredClients.map((client) => (
                        <tr
                          key={client.client_id}
                          onClick={() => openClient(client)}
                          className="cursor-pointer transition hover:bg-surface-raised/55"
                        >
                          <td className="px-4 py-3.5">
                            <p className="font-semibold text-ink">
                              {client.name || "Unnamed client"}
                            </p>
                            <p className="mt-0.5 font-mono text-xs text-subtle">
                              {client.client_id}
                            </p>
                          </td>
                          <td className="px-4 py-3.5">
                            <Badge tone={client.status === "active" ? "live" : "danger"}>
                              {client.status === "active" ? "Active" : "Suspended"}
                            </Badge>
                          </td>
                          <td className="px-4 py-3.5">
                            <div className="flex flex-wrap gap-1.5">
                              {(client.tiers || []).length > 0 ? (
                                (client.tiers || []).map((tier) => (
                                  <Badge key={tier} tone={tierMeta(tier).tone}>
                                    {tierMeta(tier).short}
                                  </Badge>
                                ))
                              ) : (
                                <span className="text-xs text-subtle">None</span>
                              )}
                            </div>
                          </td>
                          <td className="px-4 py-3.5">
                            <Badge tone={stageTone(client.drop_status)}>{client.drop_status}</Badge>
                          </td>
                          <td className="px-4 py-3.5 text-right tabular-nums text-ink">
                            {formatNumber(client.active_users)}
                          </td>
                          <td className="px-4 py-3.5 text-right tabular-nums text-muted">
                            {formatNumber(client.queue_count)}
                          </td>
                          <td className="px-4 py-3.5 text-right tabular-nums text-muted">
                            {formatNumber(client.holding_pool_count)}
                          </td>
                          <td className="max-w-[220px] px-4 py-3.5">
                            <p className="truncate text-xs text-muted" title={client.redirect_url}>
                              {client.redirect_url || "Not set"}
                            </p>
                          </td>
                          <td className="px-4 py-3.5 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={(event) => {
                                event.stopPropagation();
                                openClient(client);
                              }}
                            >
                              View
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="space-y-3 md:hidden">
                  {filteredClients.map((client) => (
                    <button
                      key={client.client_id}
                      type="button"
                      onClick={() => openClient(client)}
                      className="w-full rounded-xl border border-line/50 bg-canvas-deep/30 p-4 text-left transition hover:bg-surface-raised/45"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-ink">
                            {client.name || "Unnamed client"}
                          </p>
                          <p className="mt-0.5 break-all font-mono text-xs text-subtle">
                            {client.client_id}
                          </p>
                        </div>
                        <Badge tone={client.status === "active" ? "live" : "danger"}>
                          {client.status === "active" ? "Active" : "Suspended"}
                        </Badge>
                      </div>
                      <div className="mt-3 flex flex-wrap gap-1.5">
                        <Badge tone={stageTone(client.drop_status)}>{client.drop_status}</Badge>
                        {(client.tiers || []).map((tier) => (
                          <Badge key={tier} tone={tierMeta(tier).tone}>
                            {tierMeta(tier).short}
                          </Badge>
                        ))}
                      </div>
                      <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-line/35 bg-canvas-deep/35 p-2.5 text-center">
                        <div>
                          <p className="text-[10px] uppercase tracking-wide text-subtle">Visitors</p>
                          <p className="mt-0.5 font-bold tabular-nums text-ink">
                            {formatNumber(client.active_users)}
                          </p>
                        </div>
                        <div>
                          <p className="text-[10px] uppercase tracking-wide text-subtle">Queue</p>
                          <p className="mt-0.5 font-bold tabular-nums text-ink">
                            {formatNumber(client.queue_count)}
                          </p>
                        </div>
                        <div>
                          <p className="text-[10px] uppercase tracking-wide text-subtle">Pool</p>
                          <p className="mt-0.5 font-bold tabular-nums text-ink">
                            {formatNumber(client.holding_pool_count)}
                          </p>
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              </>
            )}
          </Card>
        ) : null}

        {section === "provision" ? (
          <Card className="p-6 sm:p-7">
            <SectionHeader
              eyebrow="Admin provisioning"
              title="Provision a new client"
              description="Create a tenant, choose its tiers, and configure its default drop. The signing secret is shown once after creation."
            />
            {createError ? (
              <Notice tone="danger" className="mb-4">
                {createError}
              </Notice>
            ) : null}
            <Callout title="Important before you create" className="mb-6">
              Bouncer generates the client&apos;s signing secret and shows it only once after this
              form is submitted. Copy it immediately and share it securely with the client. Tiers
              and drop settings can be changed later.
            </Callout>
            <form onSubmit={submitCreate} className="space-y-5">
              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Client ID"
                  htmlFor="admin-create-client-id"
                  hint="3 to 64 characters. Use letters, numbers, underscores, and hyphens."
                >
                  <input
                    id="admin-create-client-id"
                    type="text"
                    value={createForm.client_id}
                    onChange={(event) =>
                      setCreateForm((prev) => ({ ...prev, client_id: event.target.value }))
                    }
                    placeholder="org_flash_tix_991"
                    className={inputClass}
                    required
                  />
                </Field>
                <Field label="Display name" htmlFor="admin-create-name">
                  <input
                    id="admin-create-name"
                    type="text"
                    value={createForm.name}
                    onChange={(event) =>
                      setCreateForm((prev) => ({ ...prev, name: event.target.value }))
                    }
                    placeholder="Flash Tix"
                    className={inputClass}
                  />
                </Field>
              </div>

              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-[0.12em] text-muted">
                  Subscribed tiers
                </p>
                <div className="grid gap-3 sm:grid-cols-3">
                  {TIER_OPTIONS.map((tier) => {
                    const checked = createForm.tiers.includes(tier.value);
                    return (
                      <label
                        key={tier.value}
                        className="flex cursor-pointer items-start gap-3 rounded-xl border border-line-strong/40 bg-canvas-deep/30 p-4 transition hover:bg-surface-raised/45"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleCreateTier(tier.value)}
                          className="mt-0.5 h-4 w-4 accent-accent"
                        />
                        <span>
                          <span className="block text-sm font-semibold text-ink">
                            {tier.label}
                          </span>
                          <span className="mt-1 block text-sm leading-relaxed text-muted">
                            {tier.hint}
                          </span>
                        </span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Redirect URL"
                  htmlFor="admin-create-redirect"
                  hint="Where cleared visitors return to checkout. May include a path."
                  error={createFieldErrors.redirect_url}
                >
                  <input
                    id="admin-create-redirect"
                    type="url"
                    value={createForm.redirect_url}
                    onChange={(event) => {
                      setCreateForm((prev) => ({ ...prev, redirect_url: event.target.value }));
                      setCreateFieldErrors((prev) => ({ ...prev, redirect_url: "" }));
                    }}
                    onBlur={() =>
                      setCreateFieldErrors((prev) => ({
                        ...prev,
                        redirect_url: validateRedirectUrl(createForm.redirect_url),
                      }))
                    }
                    placeholder="https://store.example/checkout"
                    className={inputClass}
                  />
                </Field>
                <Field
                  label="Allowed origins"
                  htmlFor="admin-create-origins"
                  hint="Origins only (no paths), separated by commas."
                  error={createFieldErrors.allowed_origins}
                >
                  <input
                    id="admin-create-origins"
                    type="text"
                    value={createForm.allowed_origins}
                    onChange={(event) => {
                      setCreateForm((prev) => ({ ...prev, allowed_origins: event.target.value }));
                      setCreateFieldErrors((prev) => ({ ...prev, allowed_origins: "" }));
                    }}
                    onBlur={() =>
                      setCreateFieldErrors((prev) => ({
                        ...prev,
                        allowed_origins: validateAllowedOrigins(createForm.allowed_origins),
                      }))
                    }
                    placeholder="https://store.example"
                    className={inputClass}
                  />
                </Field>
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Start time"
                  htmlFor="admin-create-start"
                  hint="Leave blank for manual Go Live only."
                >
                  <input
                    id="admin-create-start"
                    type="datetime-local"
                    value={createForm.start_time}
                    onChange={(event) =>
                      setCreateForm((prev) => ({ ...prev, start_time: event.target.value }))
                    }
                    className={inputClass}
                  />
                </Field>
                <Field
                  label="Process rate (visitors / second)"
                  htmlFor="admin-create-rate"
                  hint="Visitors cleared per second, shared across all API replicas."
                >
                  <input
                    id="admin-create-rate"
                    type="number"
                    min="0.1"
                    max="10000"
                    step="0.1"
                    value={createForm.process_rate}
                    onChange={(event) =>
                      setCreateForm((prev) => ({ ...prev, process_rate: event.target.value }))
                    }
                    className={inputClass}
                    required
                  />
                </Field>
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <Field
                  label="Preauth window (hours)"
                  htmlFor="admin-create-pre-auth"
                  hint="How long before the drop visitors can verify their identity. Use 1 to 120 hours."
                >
                  <input
                    id="admin-create-pre-auth"
                    type="number"
                    min="1"
                    max="120"
                    step="1"
                    value={createForm.pre_auth_window_hours}
                    onChange={(event) =>
                      setCreateForm((prev) => ({
                        ...prev,
                        pre_auth_window_hours: event.target.value,
                      }))
                    }
                    className={inputClass}
                    required
                  />
                </Field>
                <div className="flex items-end">
                  <label className="flex w-full cursor-pointer items-start gap-3 rounded-xl border border-line-strong/40 bg-canvas-deep/30 p-4">
                    <input
                      type="checkbox"
                      checked={Boolean(createForm.auto_start)}
                      onChange={(event) =>
                        setCreateForm((prev) => ({ ...prev, auto_start: event.target.checked }))
                      }
                      className="mt-0.5 h-4 w-4 accent-accent"
                    />
                    <span>
                      <span className="block text-sm font-semibold text-ink">Auto start drop</span>
                      <span className="mt-1 block text-sm leading-relaxed text-muted">
                        Trigger the Grand Shuffle automatically at the start time.
                      </span>
                    </span>
                  </label>
                </div>
              </div>

              <div className="flex flex-wrap gap-3 pt-1">
                <Button type="submit" disabled={createBusy}>
                  {createBusy ? <Spinner className="h-4 w-4" /> : null}
                  Create client
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => {
                    setCreateForm(emptyCreateForm);
                    setCreateFieldErrors({});
                    setCreateError("");
                  }}
                  disabled={createBusy}
                >
                  Reset form
                </Button>
              </div>
            </form>
          </Card>
        ) : null}
      </SidebarLayout>

      <Modal
        open={Boolean(selectedId)}
        onClose={() => {
          if (!detailBusy && !confirm) closeClient();
        }}
        eyebrow="Client monitoring"
        title={detail?.name || selectedId || "Client details"}
        size="xl"
        footer={
          <Button
            variant="secondary"
            onClick={closeClient}
            disabled={Boolean(detailBusy) || Boolean(confirm)}
          >
            Close
          </Button>
        }
      >
        {detailLoading && !detail ? (
          <div className="flex items-center justify-center gap-3 py-10 text-sm text-muted">
            <Spinner />
            Loading client details…
          </div>
        ) : null}
        {detailError ? (
          <Notice tone="danger" className="mb-4">
            {detailError}
          </Notice>
        ) : null}
        {detail ? (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={detail.status === "active" ? "live" : "danger"}>
                {detail.status === "active" ? "Active" : "Suspended"}
              </Badge>
              {selectedSummary?.drop_status ? (
                <Badge tone={stageTone(selectedSummary.drop_status)}>
                  {selectedSummary.drop_status}
                </Badge>
              ) : null}
              {(detail.tiers || []).map((tier) => (
                <Badge key={tier} tone={tierMeta(tier).tone}>
                  {tierMeta(tier).label}
                </Badge>
              ))}
              <span className="break-all font-mono text-xs text-subtle">{detail.client_id}</span>
              {detailBusy ? (
                <span className="ml-auto flex items-center gap-2 text-xs text-accent">
                  <Spinner className="h-3.5 w-3.5" />
                  Updating {detailBusy}…
                </span>
              ) : null}
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                  Drop &amp; account details
                </h3>
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <InfoRow label="Client ID">
                    <div className="flex items-center gap-2">
                      <code className="min-w-0 flex-1 break-all text-xs">{detail.client_id}</code>
                      <CopyButton value={detail.client_id} />
                    </div>
                  </InfoRow>
                  <InfoRow label="Account status">
                    {detail.status === "active" ? "Active" : "Suspended"}
                  </InfoRow>
                  <InfoRow label="Redirect URL">{detail.redirect_url || "Not set"}</InfoRow>
                  <InfoRow label="Allowed origins">{detail.allowed_origins || "Not set"}</InfoRow>
                  <InfoRow label="Start time">{formatDateTime(detail.start_time)}</InfoRow>
                  <InfoRow label="Auto start">
                    {isTruthyFlag(detail.auto_start) ? "Enabled" : "Disabled"}
                  </InfoRow>
                  <InfoRow label="Process rate">
                    {detail.process_rate} visitors / second
                  </InfoRow>
                  <InfoRow label="Preauth window">{detail.pre_auth_window_hours} hours</InfoRow>
                  <InfoRow label="Event">
                    {detail.event_id || "default"}
                    {detail.event_ids?.length > 1 ? ` (${detail.event_ids.join(", ")})` : ""}
                  </InfoRow>
                  <InfoRow label="Key prefix">
                    <code className="text-xs">{detail.key_prefix || "Not set"}</code>
                  </InfoRow>
                  <InfoRow label="Rotated at">
                    {detail.rotated_at ? formatDateTime(detail.rotated_at) : "Never"}
                  </InfoRow>
                  <InfoRow label="Previous secret valid until">
                    {detail.previous_valid_until
                      ? formatDateTime(detail.previous_valid_until)
                      : "Not set"}
                  </InfoRow>
                  <InfoRow label="Created">{formatDateTime(detail.created_at)}</InfoRow>
                  <InfoRow label="Updated">{formatDateTime(detail.updated_at)}</InfoRow>
                </div>
              </div>

              <div className="space-y-5">
                <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                  <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                    Account actions
                  </h3>
                  <div className="mt-4 grid gap-2 sm:grid-cols-2">
                    <Button
                      onClick={openGoLiveConfirm}
                      disabled={
                        Boolean(detailBusy) ||
                        selectedSummary?.drop_status === "Live" ||
                        detail.status === "suspended"
                      }
                    >
                      {selectedSummary?.drop_status === "Live" ? "Drop is live" : "Go Live"}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={openStatusConfirm}
                      disabled={Boolean(detailBusy)}
                    >
                      {detail.status === "suspended" ? "Activate client" : "Suspend client"}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={openRotateConfirm}
                      disabled={Boolean(detailBusy)}
                    >
                      Rotate secret
                    </Button>
                    <Button
                      variant="danger"
                      onClick={openRevokeConfirm}
                      disabled={Boolean(detailBusy)}
                    >
                      Revoke sessions
                    </Button>
                  </div>
                </div>

                <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                  <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                    Profile &amp; tiers
                  </h3>
                  <div className="mt-4">
                    <Field label="Display name" htmlFor="admin-detail-name">
                      <div className="flex flex-wrap gap-2">
                        <input
                          id="admin-detail-name"
                          type="text"
                          value={nameDraft}
                          onChange={(event) => setNameDraft(event.target.value)}
                          className={`${inputClass} min-w-0 flex-1`}
                          disabled={Boolean(detailBusy)}
                        />
                        <Button
                          variant="secondary"
                          onClick={saveName}
                          disabled={Boolean(detailBusy) || nameDraft.trim() === (detail.name || "")}
                        >
                          Save name
                        </Button>
                      </div>
                    </Field>
                  </div>

                  <div className="mt-5">
                    <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.12em] text-muted">
                      Tier subscriptions
                    </p>
                    <div className="space-y-2">
                      {TIER_OPTIONS.map((tier) => {
                        const checked = tierDraft.includes(tier.value);
                        return (
                          <label
                            key={tier.value}
                            className="flex cursor-pointer items-start gap-3 rounded-lg border border-line/45 bg-surface/35 p-3 transition hover:bg-surface-raised/45"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setTierDraft((prev) =>
                                  prev.includes(tier.value)
                                    ? prev.filter((item) => item !== tier.value)
                                    : [...prev, tier.value]
                                )
                              }
                              className="mt-0.5 h-4 w-4 accent-accent"
                              disabled={Boolean(detailBusy)}
                            />
                            <span>
                              <span className="block text-sm font-semibold text-ink">
                                {tier.label}
                              </span>
                              <span className="mt-0.5 block text-xs text-subtle">{tier.hint}</span>
                            </span>
                          </label>
                        );
                      })}
                    </div>
                    <div className="mt-3">
                      <Button variant="secondary" onClick={saveTiers} disabled={Boolean(detailBusy)}>
                        Save tiers
                      </Button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div>
              <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                Recent audit
              </h3>
              {audit.length === 0 ? (
                <p className="mt-3 text-sm text-subtle">No audit entries yet.</p>
              ) : (
                <ol className="mt-3 max-h-64 space-y-2 overflow-y-auto pr-1">
                  {audit.map((row) => (
                    <li
                      key={row.id}
                      className="rounded-lg border border-line/40 bg-canvas-deep/30 p-3 text-xs"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <span className="font-semibold text-ink">{row.action}</span>
                        <span className="text-subtle">{formatDateTime(row.at)}</span>
                      </div>
                      <p className="mt-1 text-muted">
                        {row.actor_type}/{row.actor_id || "system"}
                        {row.ip ? ` · ${row.ip}` : ""}
                      </p>
                      {row.details && Object.keys(row.details).length > 0 ? (
                        <p className="mt-1 break-all font-mono text-[11px] text-subtle">
                          {JSON.stringify(row.details)}
                        </p>
                      ) : null}
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(paymentModal)}
        onClose={() => {
          if (!billingBusy) closePaymentModal();
        }}
        eyebrow="Payment review"
        title={paymentModal?.organization_name || paymentModal?.account_email || "Payment"}
        size="xl"
        footer={
          <Button variant="secondary" onClick={closePaymentModal} disabled={Boolean(billingBusy)}>
            Close
          </Button>
        }
      >
        {paymentModal ? (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center gap-2">
              <Badge
                tone={
                  paymentModal.status === "approved"
                    ? "live"
                    : paymentModal.status === "rejected"
                      ? "danger"
                      : "accent"
                }
              >
                {formatStatusLabel(paymentModal.status)}
              </Badge>
              <Badge>{paymentModal.is_renewal ? "Renewal" : "Initial payment"}</Badge>
              <span className="break-all font-mono text-xs text-subtle">
                {paymentModal.payment_id}
              </span>
            </div>

            <div className="grid gap-5 lg:grid-cols-2">
              <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                  Payment details
                </h3>
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <InfoRow label="Organization">
                    {paymentModal.organization_name || "Not set"}
                  </InfoRow>
                  <InfoRow label="Account email">
                    {paymentModal.account_email || "Not set"}
                  </InfoRow>
                  <InfoRow label="Workspace client ID">
                    {paymentModal.client_id || paymentModal.subscription_client_id || "Not created yet"}
                  </InfoRow>
                  <InfoRow label="Plan">
                    {paymentModal.plan_name ||
                      PLAN_BY_ID[paymentModal.plan_id]?.name ||
                      paymentModal.plan_id}
                  </InfoRow>
                  <InfoRow label="Amount">
                    RM{formatNumber(paymentModal.amount_myr)}{" "}
                    <span className="text-xs text-subtle">(MYR, monthly)</span>
                  </InfoRow>
                  <InfoRow label="Method">
                    {paymentModal.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
                  </InfoRow>
                  <InfoRow label="Reference">{paymentModal.reference || "Not set"}</InfoRow>
                  <InfoRow label="Submitted">{formatDateTime(paymentModal.submitted_at)}</InfoRow>
                  <InfoRow label="Reviewed">
                    {paymentModal.reviewed_at
                      ? `${formatDateTime(paymentModal.reviewed_at)}${
                          paymentModal.reviewed_by ? ` · ${paymentModal.reviewed_by}` : ""
                        }`
                      : "Pending"}
                  </InfoRow>
                  <InfoRow label="Proof file">
                    {paymentModal.proof_file_name
                      ? `${paymentModal.proof_file_name} (${Math.max(
                          1,
                          Math.round(Number(paymentModal.proof_size || 0) / 1024)
                        )} KB)`
                      : "Not set"}
                  </InfoRow>
                  {paymentModal.period_start || paymentModal.period_end ? (
                    <InfoRow label="Applied period">
                      {paymentModal.period_start ? formatDateTime(paymentModal.period_start) : "Not set"}{" "}
                      to{" "}
                      {paymentModal.period_end ? formatDateTime(paymentModal.period_end) : "Not set"}
                    </InfoRow>
                  ) : null}
                  {paymentModal.notes ? (
                    <InfoRow label="Client notes">{paymentModal.notes}</InfoRow>
                  ) : null}
                  {paymentModal.rejection_reason ? (
                    <InfoRow label="Rejection reason">
                      <span className="text-danger">{paymentModal.rejection_reason}</span>
                    </InfoRow>
                  ) : null}
                </div>
              </div>

              <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                    Payment proof
                  </h3>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => loadPaymentProof(paymentModal.payment_id)}
                    disabled={proofState.loading}
                  >
                    Reload proof
                  </Button>
                </div>
                {proofState.loading ? (
                  <div className="mt-5 flex items-center justify-center gap-3 py-10 text-sm text-muted">
                    <Spinner />
                    Loading proof…
                  </div>
                ) : null}
                {proofState.error ? (
                  <Notice tone="danger" className="mt-4">
                    {proofState.error}
                  </Notice>
                ) : null}
                {!proofState.loading && !proofState.error && proofState.url ? (
                  <div className="mt-4 space-y-3">
                    {String(proofState.contentType || "").startsWith("image/") ? (
                      <img
                        src={proofState.url}
                        alt="Payment proof preview"
                        className="max-h-[460px] w-full rounded-xl border border-line/50 bg-white object-contain p-2"
                      />
                    ) : null}
                    {String(proofState.contentType || "").includes("pdf") ? (
                      <iframe
                        title="Payment proof PDF"
                        src={proofState.url}
                        className="h-[460px] w-full rounded-xl border border-line/50 bg-white"
                      />
                    ) : null}
                    <a
                      href={proofState.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex text-sm font-semibold text-accent hover:underline"
                    >
                      Open proof in a new tab
                    </a>
                  </div>
                ) : null}
                {!proofState.loading && !proofState.error && !proofState.url ? (
                  <p className="mt-4 text-sm text-subtle">No proof preview loaded.</p>
                ) : null}
              </div>
            </div>

            {paymentModal.status === "pending_review" ? (
              <div className="grid gap-5 lg:grid-cols-2">
                <div className="rounded-xl border border-emerald-400/30 bg-emerald-400/[0.05] p-5">
                  <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-emerald-200">
                    Approve payment
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    Approval activates the subscription for 30 days (or extends renewals from the
                    current period end) and emails the client.
                  </p>
                  <Field label="Approval notes (optional)" htmlFor="admin-approve-notes" className="mt-4">
                    <textarea
                      id="admin-approve-notes"
                      value={approveNotes}
                      onChange={(event) => setApproveNotes(event.target.value)}
                      rows={2}
                      maxLength={1000}
                      placeholder="Reference or note for the audit log."
                      className={inputClass}
                      disabled={Boolean(billingBusy)}
                    />
                  </Field>
                  <Button
                    className="mt-4"
                    onClick={handleApprovePayment}
                    disabled={Boolean(billingBusy)}
                  >
                    {billingBusy === "approve" ? <Spinner className="h-4 w-4" /> : null}
                    Approve payment
                  </Button>
                </div>

                <div className="rounded-xl border border-rose-400/30 bg-rose-400/[0.05] p-5">
                  <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-rose-200">
                    Reject payment
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    The client receives this reason by email and can upload a new proof. A renewal
                    rejection leaves the current subscription status unchanged.
                  </p>
                  <Field label="Rejection reason" htmlFor="admin-reject-reason" className="mt-4">
                    <textarea
                      id="admin-reject-reason"
                      value={rejectReason}
                      onChange={(event) => setRejectReason(event.target.value)}
                      rows={2}
                      maxLength={1000}
                      placeholder="Explain why the proof could not be verified."
                      className={inputClass}
                      disabled={Boolean(billingBusy)}
                    />
                  </Field>
                  <Button
                    variant="danger"
                    className="mt-4"
                    onClick={handleRejectPayment}
                    disabled={Boolean(billingBusy)}
                  >
                    {billingBusy === "reject" ? <Spinner className="h-4 w-4" /> : null}
                    Reject payment
                  </Button>
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(subscriptionModalId)}
        onClose={() => {
          if (!billingBusy) closeSubscriptionModal();
        }}
        eyebrow="Subscription"
        title={
          subscriptionDetail?.subscription?.details?.organization_name ||
          subscriptionDetail?.subscription?.account_email ||
          subscriptionModalId ||
          "Subscription"
        }
        size="xl"
        footer={
          <Button
            variant="secondary"
            onClick={closeSubscriptionModal}
            disabled={Boolean(billingBusy)}
          >
            Close
          </Button>
        }
      >
        {subscriptionDetailLoading && !subscriptionDetail ? (
          <div className="flex items-center justify-center gap-3 py-10 text-sm text-muted">
            <Spinner />
            Loading subscription…
          </div>
        ) : null}
        {subscriptionDetailError ? (
          <Notice tone="danger" className="mb-4">
            {subscriptionDetailError}
          </Notice>
        ) : null}
        {subscriptionDetail?.subscription ? (
          <div className="space-y-6">
            {(() => {
              const sub = subscriptionDetail.subscription;
              const details = sub.details || {};
              const paymentsList = subscriptionDetail.payments || [];
              const events = subscriptionDetail.events || [];
              return (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={SUBSCRIPTION_TONES[sub.status] || "accent"}>
                      {formatStatusLabel(sub.status)}
                    </Badge>
                    <Badge>{sub.plan?.name || PLAN_BY_ID[sub.plan_id]?.name || sub.plan_id}</Badge>
                    <span className="break-all font-mono text-xs text-subtle">
                      {sub.subscription_id}
                    </span>
                  </div>

                  <div className="grid gap-5 lg:grid-cols-2">
                    <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                      <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                        Subscription and client details
                      </h3>
                      <div className="mt-4 grid gap-4 sm:grid-cols-2">
                        <InfoRow label="Organization">{details.organization_name || "Not set"}</InfoRow>
                        <InfoRow label="Account email">{sub.account_email || "Not set"}</InfoRow>
                        <InfoRow label="Workspace client ID">
                          {sub.client_id || "Not created yet"}
                        </InfoRow>
                        <InfoRow label="Contact">
                          {[details.contact_name, details.phone].filter(Boolean).join(" · ") ||
                            "Not set"}
                        </InfoRow>
                        <InfoRow label="Website">{details.website || "Not set"}</InfoRow>
                        <InfoRow label="Monthly price">
                          RM{formatNumber(sub.amount_myr)} · ≈ USD{" "}
                          {formatNumber(sub.amount_usd_estimate)}
                        </InfoRow>
                        <InfoRow label="Period start">
                          {sub.current_period_start
                            ? formatDateTime(sub.current_period_start)
                            : "Not set"}
                        </InfoRow>
                        <InfoRow label="Period end">
                          {sub.current_period_end
                            ? formatDateTime(sub.current_period_end)
                            : "Not set"}
                        </InfoRow>
                        <InfoRow label="Grace ends">
                          {sub.grace_ends_at ? formatDateTime(sub.grace_ends_at) : "Not set"}
                        </InfoRow>
                        <InfoRow label="Days remaining">
                          {sub.days_remaining == null ? "Not active" : `${sub.days_remaining} day(s)`}
                        </InfoRow>
                        <InfoRow label="Checkout redirect">
                          {details.redirect_url || "Not set"}
                        </InfoRow>
                        <InfoRow label="Allowed origins">
                          {details.allowed_origins || "Not set"}
                        </InfoRow>
                      </div>
                    </div>

                    <div className="space-y-5">
                      <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                        <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                          Admin actions
                        </h3>
                        <div className="mt-4 space-y-4">
                          <div>
                            <Field label="Plan" htmlFor="admin-sub-plan">
                              <div className="flex flex-wrap gap-2">
                                <select
                                  id="admin-sub-plan"
                                  value={planDraft}
                                  onChange={(event) => setPlanDraft(event.target.value)}
                                  className={`${selectClass} min-w-0 flex-1`}
                                  disabled={Boolean(billingBusy)}
                                >
                                  {PLANS.map((plan) => (
                                    <option key={plan.id} value={plan.id}>
                                      {plan.name} · RM{plan.priceMyr} / month
                                    </option>
                                  ))}
                                </select>
                                <Button
                                  variant="secondary"
                                  onClick={handleChangePlan}
                                  disabled={Boolean(billingBusy) || planDraft === sub.plan_id}
                                >
                                  {billingBusy === "plan" ? <Spinner className="h-4 w-4" /> : null}
                                  Change plan
                                </Button>
                              </div>
                            </Field>
                            <p className="mt-1.5 text-xs leading-relaxed text-subtle">
                              Changing the plan also updates the linked workspace tiers when a
                              workspace exists.
                            </p>
                          </div>

                          <div>
                            <Field label="Manual extension (days)" htmlFor="admin-sub-extend">
                              <div className="flex flex-wrap gap-2">
                                <input
                                  id="admin-sub-extend"
                                  type="number"
                                  min="1"
                                  max="365"
                                  step="1"
                                  value={extendDays}
                                  onChange={(event) => setExtendDays(event.target.value)}
                                  className={`${inputClass} w-28`}
                                  disabled={Boolean(billingBusy)}
                                />
                                <Button
                                  variant="secondary"
                                  onClick={handleExtendSubscription}
                                  disabled={Boolean(billingBusy) || !sub.client_id}
                                >
                                  {billingBusy === "extend" ? <Spinner className="h-4 w-4" /> : null}
                                  Extend and reactivate
                                </Button>
                              </div>
                            </Field>
                            <p className="mt-1.5 text-xs leading-relaxed text-subtle">
                              Extends from the current period end (or now if already expired), sets
                              the subscription active, and clears reminder flags.
                            </p>
                          </div>
                        </div>
                      </div>

                      {subscriptionDetail.client ? (
                        <div className="rounded-xl border border-line/45 bg-canvas-deep/30 p-5">
                          <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                            Linked workspace
                          </h3>
                          <div className="mt-4 grid gap-4 sm:grid-cols-2">
                            <InfoRow label="Name">
                              {subscriptionDetail.client.name || "Unnamed client"}
                            </InfoRow>
                            <InfoRow label="Account status">
                              {subscriptionDetail.client.status}
                            </InfoRow>
                            <InfoRow label="Tiers">
                              {(subscriptionDetail.client.tiers || []).join(", ") || "None"}
                            </InfoRow>
                            <InfoRow label="Key prefix">
                              <code className="text-xs">
                                {subscriptionDetail.client.key_prefix || "Not set"}
                              </code>
                            </InfoRow>
                          </div>
                        </div>
                      ) : null}
                    </div>
                  </div>

                  <div>
                    <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                      Payments ({paymentsList.length})
                    </h3>
                    {paymentsList.length === 0 ? (
                      <p className="mt-3 text-sm text-subtle">No payments submitted yet.</p>
                    ) : (
                      <div className="mt-3 overflow-x-auto rounded-xl border border-line/45">
                        <table className="w-full min-w-[760px] text-left text-sm">
                          <thead className="bg-canvas-deep/55 text-[11px] uppercase tracking-[0.12em] text-subtle">
                            <tr>
                              <th className="px-3 py-2.5 font-semibold">Submitted</th>
                              <th className="px-3 py-2.5 font-semibold">Amount</th>
                              <th className="px-3 py-2.5 font-semibold">Method</th>
                              <th className="px-3 py-2.5 font-semibold">Reference</th>
                              <th className="px-3 py-2.5 font-semibold">Status</th>
                              <th className="px-3 py-2.5 font-semibold">Period applied</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line/35">
                            {paymentsList.map((payment) => (
                              <tr
                                key={payment.payment_id}
                                className="cursor-pointer transition hover:bg-surface-raised/45"
                                onClick={() => {
                                  closeSubscriptionModal();
                                  openPaymentModal(payment);
                                }}
                              >
                                <td className="px-3 py-2.5 text-muted">
                                  {formatDateTime(payment.submitted_at)}
                                </td>
                                <td className="px-3 py-2.5 font-semibold text-ink">
                                  RM{formatNumber(payment.amount_myr)}
                                </td>
                                <td className="px-3 py-2.5 text-muted">
                                  {payment.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
                                </td>
                                <td className="px-3 py-2.5 text-muted">
                                  {payment.reference || "Not set"}
                                </td>
                                <td className="px-3 py-2.5">
                                  <Badge
                                    tone={
                                      payment.status === "approved"
                                        ? "live"
                                        : payment.status === "rejected"
                                          ? "danger"
                                          : "accent"
                                    }
                                  >
                                    {formatStatusLabel(payment.status)}
                                  </Badge>
                                </td>
                                <td className="px-3 py-2.5 text-muted">
                                  {payment.period_end ? formatDateTime(payment.period_end) : "Not set"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>

                  <div>
                    <h3 className="text-sm font-bold uppercase tracking-[0.12em] text-muted">
                      Billing events ({events.length})
                    </h3>
                    {events.length === 0 ? (
                      <p className="mt-3 text-sm text-subtle">No billing events recorded yet.</p>
                    ) : (
                      <ol className="mt-3 max-h-64 space-y-2 overflow-y-auto pr-1">
                        {events.map((row) => (
                          <li
                            key={row.id}
                            className="rounded-lg border border-line/40 bg-canvas-deep/30 p-3 text-xs"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <span className="font-semibold text-ink">{row.action}</span>
                              <span className="text-subtle">{formatDateTime(row.at)}</span>
                            </div>
                            <p className="mt-1 text-muted">
                              {row.actor_type}/{row.actor_id || "system"}
                            </p>
                            {row.details && Object.keys(row.details).length > 0 ? (
                              <p className="mt-1 break-all font-mono text-[11px] text-subtle">
                                {JSON.stringify(row.details)}
                              </p>
                            ) : null}
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                </>
              );
            })()}
          </div>
        ) : null}
      </Modal>

      <Modal
        open={Boolean(secretModal)}
        onClose={() => setSecretModal(null)}
        eyebrow="Shown once"
        title={secretModal?.title || "Secret key"}
        size="sm"
        footer={<Button onClick={() => setSecretModal(null)}>I saved it</Button>}
      >
        <Notice tone="accent">{secretModal?.note}</Notice>
        <div className="mt-4 space-y-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
              Client ID
            </p>
            <div className="mt-1.5 flex items-center gap-2 rounded-lg border border-line/50 bg-canvas-deep/45 p-2.5">
              <code className="min-w-0 flex-1 break-all text-xs text-ink">
                {secretModal?.clientId}
              </code>
              <CopyButton value={secretModal?.clientId} />
            </div>
          </div>
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-subtle">
              Secret key
            </p>
            <div className="mt-1.5 rounded-lg border border-line/50 bg-canvas-deep/45 p-2.5">
              <code className="block break-all text-xs text-ink">
                {secretModal?.secretKey}
              </code>
              <div className="mt-2.5">
                <CopyButton value={secretModal?.secretKey} label="Copy secret key" />
              </div>
            </div>
          </div>
        </div>
      </Modal>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={confirm?.title}
        message={confirm?.message}
        confirmLabel={confirm?.confirmLabel}
        tone={confirm?.tone}
        busy={confirmBusy}
        onConfirm={runConfirmed}
        onClose={() => {
          if (!confirmBusy) setConfirm(null);
        }}
      />
      <Toast toast={toast} onDismiss={dismissToast} />
    </>
  );
}
