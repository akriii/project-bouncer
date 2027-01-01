import { useCallback, useEffect, useState } from "react";
import { BouncerMark } from "../components/BouncerLogo";
import {
  ActionButton,
  ArrowIcon,
  CheckIcon,
  CheckList,
  Eyebrow,
  FormField,
  LinkButton,
  PublicNotice,
  Section,
  Spinner,
  publicInputClass,
  publicTextareaClass,
} from "../components/publicUi";
import { QrCodeImage } from "../components/QrCodeImage";
import { CopyButton } from "../components/ui";
import { apiRequest } from "../utils/api";
import { formatDateTime } from "../utils/format";
import { getSupabaseAccessToken, usePublicAuth } from "../utils/publicAuth";
import { Link, navigate, useLocation } from "../utils/router";
import {
  approvePreviewPayment,
  getAccountState,
  useAccountState,
} from "../utils/saasState";
import {
  normalizeAllowedOrigins,
  validateAllowedOrigins,
  validateRedirectUrl,
} from "../utils/validation";
import { cx } from "../utils/styles";
import { PLAN_BY_ID } from "./content";

const CLIENT_ID_PATTERN = /^[A-Za-z0-9_-]{3,64}$/;

const EMPTY_DETAILS_FORM = {
  organization_name: "",
  client_id: "",
  contact_name: "",
  phone: "",
  website: "",
  redirect_url: "",
  allowed_origins: "",
};

const EMPTY_PAYMENT_FORM = {
  method: "duitnow_qr",
  reference: "",
  notes: "",
};

function CheckoutGate({ eyebrow, title, description, children }) {
  return (
    <Section tone="light" className="py-16 sm:py-20">
      <div className="mx-auto max-w-xl rounded-3xl border border-paper-line bg-paper-raised p-7 text-center shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-9">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-soft text-brand">
          <BouncerMark className="h-6 w-6" />
        </div>
        <Eyebrow className="mt-5">{eyebrow}</Eyebrow>
        <h1 className="mt-3 text-2xl font-black tracking-[-0.03em] text-paper-ink sm:text-3xl">
          {title}
        </h1>
        <p className="mt-3 text-[15px] leading-relaxed text-paper-muted">{description}</p>
        <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">{children}</div>
      </div>
    </Section>
  );
}

function StatusTimeline({ steps }) {
  return (
    <ol className="mt-6 space-y-3 rounded-2xl border border-paper-line bg-paper p-4">
      {steps.map((step) => (
        <li key={step.label} className="flex items-center gap-3 text-sm">
          <span
            className={cx(
              "flex h-5 w-5 shrink-0 items-center justify-center rounded-full border",
              step.done
                ? "border-brand bg-brand text-white"
                : "border-paper-line bg-paper-raised text-paper-subtle"
            )}
          >
            {step.done ? (
              <CheckIcon className="h-3 w-3" />
            ) : (
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
            )}
          </span>
          <span className={step.done ? "font-semibold text-paper-ink" : "text-paper-muted"}>
            {step.label}
          </span>
        </li>
      ))}
    </ol>
  );
}

function PlanSummaryCard({ plan, selectedPlanId, user }) {
  if (!plan) return null;
  return (
    <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-brand">
            {plan.tier}
          </p>
          <h2 className="mt-1.5 text-2xl font-black tracking-[-0.03em] text-paper-ink">
            {plan.name}
          </h2>
          <p className="mt-2 max-w-lg text-sm leading-relaxed text-paper-muted">
            {plan.summary}
          </p>
        </div>
        <div className="rounded-2xl border border-paper-line bg-paper px-4 py-3 text-right">
          <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
            Monthly price (MYR)
          </p>
          <p className="mt-1 text-2xl font-black text-paper-ink">
            RM{plan.priceMyr}
            <span className="ml-1 text-xs font-semibold text-paper-muted">/ month</span>
          </p>
          <p className="mt-1 text-[11px] font-semibold text-paper-subtle">
            ≈ USD {plan.usdEstimate} estimate
          </p>
        </div>
      </div>

      <div className="mt-6 border-t border-paper-line pt-6">
        <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
          Included in this plan
        </p>
        <CheckList items={plan.features || []} className="mt-4" />
      </div>

      <div className="mt-6 border-t border-paper-line pt-5">
        <Link
          href={`/pricing?plan=${encodeURIComponent(selectedPlanId || plan.id)}`}
          className="inline-flex items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
        >
          Compare or change plan <ArrowIcon className="h-4 w-4" />
        </Link>
        <p className="mt-1.5 text-xs leading-relaxed text-paper-subtle">
          Billed monthly in MYR. The USD amount is only a reference estimate. Changing a plan before
          payment review resets payment approval until the new plan is approved.
        </p>
        {user?.email ? (
          <p className="mt-2 text-xs font-semibold text-paper-subtle">Signed in as {user.email}</p>
        ) : null}
      </div>
    </div>
  );
}

function PaymentInstructionsCard({ instructions, amountMyr, amountUsd, renewal = false }) {
  if (!instructions) return null;
  const hasQr = Boolean(instructions.duitnow_qr_url);
  const hasDuitNowId = Boolean(instructions.duitnow_id);
  const hasBank = Boolean(
    instructions.bank_name ||
      instructions.bank_account_name ||
      instructions.bank_account_number
  );
  return (
    <div className="rounded-3xl border border-brand/25 bg-brand-soft p-5 sm:p-6">
      <Eyebrow>{renewal ? "Renewal payment" : "Payment instructions"}</Eyebrow>
      <h3 className="mt-2 text-xl font-black tracking-[-0.025em] text-paper-ink">
        Pay RM{amountMyr} to Bouncer
      </h3>
      <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">
        Monthly billing in MYR. ≈ USD {amountUsd} is only an estimate. Choose one method below, then
        upload the receipt or transfer screenshot.
      </p>

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <div className="rounded-2xl border border-paper-line bg-paper-raised p-4">
          <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-brand">
            DuitNow QR
          </p>
          {hasQr ? (
            <QrCodeImage
              src={instructions.duitnow_qr_url}
              alt="DuitNow QR payment code"
              theme="light"
            />
          ) : (
            <p className="mt-3 text-sm leading-relaxed text-paper-muted">
              The DuitNow QR image will be provided by Bouncer support before you pay.
            </p>
          )}
          {hasDuitNowId ? (
            <div className="mt-3">
              <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                DuitNow ID
              </p>
              <div className="mt-1 flex items-center gap-2">
                <code className="min-w-0 flex-1 break-all rounded-lg border border-paper-line bg-paper px-2.5 py-1.5 font-mono text-xs text-paper-ink">
                  {instructions.duitnow_id}
                </code>
                <CopyButton value={instructions.duitnow_id} label="Copy" />
              </div>
            </div>
          ) : null}
        </div>

        <div className="rounded-2xl border border-paper-line bg-paper-raised p-4">
          <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-brand">
            Bank transfer
          </p>
          {hasBank ? (
            <dl className="mt-3 space-y-2.5 text-sm">
              {instructions.bank_name ? (
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-paper-subtle">
                    Bank
                  </dt>
                  <dd className="font-semibold text-paper-ink">{instructions.bank_name}</dd>
                </div>
              ) : null}
              {instructions.bank_account_name ? (
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-paper-subtle">
                    Account name
                  </dt>
                  <dd className="font-semibold text-paper-ink">
                    {instructions.bank_account_name}
                  </dd>
                </div>
              ) : null}
              {instructions.bank_account_number ? (
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.14em] text-paper-subtle">
                    Account number
                  </dt>
                  <dd className="mt-1 flex items-center gap-2">
                    <code className="min-w-0 flex-1 break-all rounded-lg border border-paper-line bg-paper px-2.5 py-1.5 font-mono text-xs text-paper-ink">
                      {instructions.bank_account_number}
                    </code>
                    <CopyButton value={instructions.bank_account_number} label="Copy" />
                  </dd>
                </div>
              ) : null}
            </dl>
          ) : (
            <p className="mt-3 text-sm leading-relaxed text-paper-muted">
              Bank transfer details will be provided by Bouncer support before you pay.
            </p>
          )}
        </div>
      </div>

      {instructions.support_email ? (
        <p className="mt-4 text-xs leading-relaxed text-paper-muted">
          Payment questions? Email{" "}
          <a
            className="font-bold text-brand hover:underline"
            href={`mailto:${instructions.support_email}`}
          >
            {instructions.support_email}
          </a>
          .
        </p>
      ) : null}
    </div>
  );
}

function PaymentUploadForm({
  busy,
  error,
  onSubmit,
  submitLabel,
}) {
  const [form, setForm] = useState(EMPTY_PAYMENT_FORM);
  const [file, setFile] = useState(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [localError, setLocalError] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    setLocalError("");
    if (typeof onSubmit !== "function") {
      setLocalError("Upload handler is not ready yet. Refresh the page and try again.");
      return;
    }
    if (!file) {
      setLocalError("Choose a payment proof file before submitting.");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      setLocalError("Payment proof file must be 5 MB or smaller.");
      return;
    }
    const result = await onSubmit({
      method: form.method,
      reference: form.reference.trim(),
      notes: form.notes.trim(),
      file,
    });
    if (result) {
      setForm(EMPTY_PAYMENT_FORM);
      setFile(null);
      setFileInputKey((value) => value + 1);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7"
      noValidate
    >
      <Eyebrow>{submitLabel}</Eyebrow>
      <h2 className="mt-2 text-2xl font-black tracking-[-0.03em] text-paper-ink">
        Upload your payment proof
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-paper-muted">
        Required before review. Upload a PDF, PNG, JPEG, or WebP receipt or transfer screenshot up
        to 5 MB. An admin reviews every payment manually.
      </p>

      {error || localError ? (
        <PublicNotice tone="error" className="mt-4">
          {localError || error}
        </PublicNotice>
      ) : null}

      <div className="mt-5 grid gap-5 sm:grid-cols-2">
        <FormField label="Payment method" htmlFor={`payment-method`}>
          <select
            id={`payment-method`}
            value={form.method}
            onChange={(event) => setForm((prev) => ({ ...prev, method: event.target.value }))}
            className={publicInputClass}
          >
            <option value="duitnow_qr">DuitNow QR</option>
            <option value="bank_transfer">Bank transfer</option>
          </select>
        </FormField>
        <FormField
          label="Reference number (optional)"
          htmlFor={`payment-reference`}
          hint="Transaction ID or bank reference from your receipt."
        >
          <input
            id={`payment-reference`}
            type="text"
            value={form.reference}
            onChange={(event) => setForm((prev) => ({ ...prev, reference: event.target.value }))}
            placeholder="e.g. DU1234567890"
            className={publicInputClass}
            maxLength={255}
          />
        </FormField>
      </div>

      <div className="mt-5">
        <FormField
          label="Payment proof file"
          htmlFor={`payment-proof`}
          hint="Required. PDF, PNG, JPEG, or WebP. Maximum 5 MB."
        >
          <input
            key={fileInputKey}
            id={`payment-proof`}
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp"
            onChange={(event) => {
              setFile(event.target.files?.[0] || null);
              setLocalError("");
            }}
            className={publicInputClass}
            required
          />
        </FormField>
        {file ? (
          <p className="mt-2 text-xs font-semibold text-paper-muted">
            Selected: {file.name} ({Math.max(1, Math.round(file.size / 1024))} KB)
          </p>
        ) : null}
      </div>

      <div className="mt-5">
        <FormField label="Notes (optional)" htmlFor={`payment-notes`}>
          <textarea
            id={`payment-notes`}
            value={form.notes}
            onChange={(event) => setForm((prev) => ({ ...prev, notes: event.target.value }))}
            placeholder="Anything the reviewer should know about this payment."
            className={publicTextareaClass}
            maxLength={1000}
          />
        </FormField>
      </div>

      <div className="mt-6">
        <ActionButton
          type="submit"
          variant="primaryLight"
          size="lg"
          loading={busy}
          disabled={busy}
          className="w-full"
        >
          {submitLabel} <ArrowIcon className="h-4 w-4" />
        </ActionButton>
        <p className="mt-3 text-xs leading-relaxed text-paper-subtle">
          You will receive an email when the payment is approved or rejected. Keep the proof file
          for your records.
        </p>
      </div>
    </form>
  );
}

function PaymentHistoryList({ payments }) {
  if (!payments || payments.length === 0) return null;
  return (
    <div className="mt-5 rounded-2xl border border-paper-line bg-paper p-4">
      <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
        Payment history
      </p>
      <ul className="mt-3 space-y-3">
        {payments.map((payment) => (
          <li
            key={payment.payment_id}
            className="flex flex-wrap items-start justify-between gap-2 border-b border-paper-line/60 pb-3 text-sm last:border-b-0 last:pb-0"
          >
            <div className="min-w-0">
              <p className="font-semibold text-paper-ink">
                RM{payment.amount_myr} · {payment.method === "duitnow_qr" ? "DuitNow QR" : "Bank transfer"}
              </p>
              <p className="mt-0.5 text-xs text-paper-muted">
                Submitted {formatDateTime(payment.submitted_at)}
                {payment.reference ? ` · Ref ${payment.reference}` : ""}
              </p>
              {payment.rejection_reason ? (
                <p className="mt-1 text-xs font-semibold text-rose-700">
                  Reason: {payment.rejection_reason}
                </p>
              ) : null}
            </div>
            <span
              className={cx(
                "rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.12em]",
                payment.status === "approved"
                  ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                  : payment.status === "rejected"
                    ? "border-rose-300 bg-rose-50 text-rose-800"
                    : "border-amber-300 bg-amber-50 text-amber-800"
              )}
            >
              {payment.status.replaceAll("_", " ")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function validateDetailsForm(form) {
  const errors = {};
  if (form.organization_name.trim().length < 2) {
    errors.organization_name = "Enter your organization or store name.";
  }
  const clientId = form.client_id.trim();
  if (!clientId) {
    errors.client_id = "Choose a client ID for dashboard sign in.";
  } else if (!CLIENT_ID_PATTERN.test(clientId)) {
    errors.client_id =
      "Use 3 to 64 characters with only letters, numbers, hyphens, or underscores.";
  }
  if (!form.contact_name.trim()) {
    errors.contact_name = "Enter the main contact name.";
  }
  const phone = form.phone.trim();
  if (!phone) {
    errors.phone = "Enter a contact phone number.";
  } else if (phone.replace(/\D/g, "").length < 6) {
    errors.phone = "Enter a phone number with at least 6 digits.";
  }
  const website = form.website.trim();
  if (website) {
    try {
      const parsed = new URL(website);
      if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
        errors.website = "Website must be an absolute http(s) URL.";
      }
    } catch {
      errors.website = "Website must be an absolute http(s) URL.";
    }
  }
  const redirect = form.redirect_url.trim();
  if (!redirect) {
    errors.redirect_url = "Enter the checkout redirect URL for cleared visitors.";
  } else {
    const redirectError = validateRedirectUrl(redirect);
    if (redirectError) errors.redirect_url = redirectError;
  }
  const origins = form.allowed_origins.trim();
  if (!origins) {
    errors.allowed_origins = "Add at least one storefront origin.";
  } else {
    const originsError = validateAllowedOrigins(origins);
    if (originsError) errors.allowed_origins = originsError;
  }
  return errors;
}

function RealCheckout({ user }) {
  const location = useLocation();
  const accountState = useAccountState(user);
  const [accessToken, setAccessToken] = useState("");
  const [billing, setBilling] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [editingDetails, setEditingDetails] = useState(false);
  const [detailsForm, setDetailsForm] = useState(EMPTY_DETAILS_FORM);
  const [detailsErrors, setDetailsErrors] = useState({});
  const [payError, setPayError] = useState("");

  const queryPlan = new URLSearchParams(location.search).get("plan") || "";
  const subscriptionFromUrl = new URLSearchParams(location.search).get("subscription") || "";
  const localSelectedPlan = PLAN_BY_ID[queryPlan]
    ? queryPlan
    : PLAN_BY_ID[accountState.planId]
      ? accountState.planId
      : null;

  useEffect(() => {
    let active = true;
    getSupabaseAccessToken().then((token) => {
      if (!active) return;
      setAccessToken(token || "");
      if (!token) {
        setLoading(false);
        setLoadError("Your account session could not be confirmed. Sign in again to continue.");
      }
    });
    return () => {
      active = false;
    };
  }, [user?.id]);

  const loadBilling = useCallback(async () => {
    if (!accessToken) return;
    try {
      const query = subscriptionFromUrl
        ? `?subscription=${encodeURIComponent(subscriptionFromUrl)}`
        : "";
      const data = await apiRequest(`/billing/subscription${query}`, {
        token: accessToken,
      });
      setBilling(data);
      setEditingDetails(!data?.subscription);
      const details = data?.subscription?.details || {};
      setDetailsForm({
        organization_name: details.organization_name || "",
        client_id: details.client_id || "",
        contact_name: details.contact_name || "",
        phone: details.phone || "",
        website: details.website || "",
        redirect_url: details.redirect_url || "",
        allowed_origins: details.allowed_origins || "",
      });
    } catch (error) {
      setLoadError(error.message || "Could not load billing status.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, subscriptionFromUrl]);

  useEffect(() => {
    if (!accessToken) return;
    // Fetching billing status after the account token resolves is the external sync this effect owns.
    // oxlint-disable-next-line react/set-state-in-effect
    loadBilling();
  }, [accessToken, loadBilling]);

  const serverSub = billing?.subscription || null;
  const payments = billing?.payments || [];
  const instructions = billing?.payment_instructions || null;
  const status = serverSub?.status || "new";
  const editablePlanStatus =
    !serverSub || ["pending_payment", "rejected"].includes(status);
  const activePlanId =
    editablePlanStatus && localSelectedPlan
      ? localSelectedPlan
      : serverSub?.plan_id || localSelectedPlan;

  if (loading) {
    return (
      <Section tone="light" className="py-20">
        <div className="mx-auto flex max-w-md flex-col items-center text-center">
          <Spinner className="h-7 w-7 text-brand" />
          <p className="mt-4 text-sm font-semibold text-paper-muted">Loading your checkout</p>
        </div>
      </Section>
    );
  }

  if (loadError) {
    return (
      <CheckoutGate
        eyebrow="Checkout"
        title="Could not load your checkout."
        description={loadError}
      >
        <ActionButton
          variant="primaryLight"
          size="lg"
          onClick={() => {
            setLoadError("");
            setLoading(true);
            loadBilling();
          }}
        >
          Try again
        </ActionButton>
      </CheckoutGate>
    );
  }

  const plan = activePlanId ? PLAN_BY_ID[activePlanId] : null;
  if (!plan) {
    return (
      <CheckoutGate
        eyebrow="Checkout"
        title="Choose a plan before checkout."
        description="Pick the layer that fits your drop, then return here to enter your organization details and submit payment."
      >
        <LinkButton href="/pricing" variant="primaryLight" size="lg">
          View plans <ArrowIcon className="h-4 w-4" />
        </LinkButton>
      </CheckoutGate>
    );
  }

  const planAmountMyr = serverSub?.plan?.price_myr ?? plan.priceMyr;
  const planAmountUsd = serverSub?.plan?.usd_estimate ?? plan.usdEstimate;

  const handleSaveDetails = async (event) => {
    event.preventDefault();
    setActionError("");
    setNotice("");
    const errors = validateDetailsForm(detailsForm);
    if (Object.keys(errors).length > 0) {
      setDetailsErrors(errors);
      setActionError("Fix the highlighted fields before continuing.");
      return;
    }
    setDetailsErrors({});
    let normalizedOrigins = "";
    try {
      normalizedOrigins = normalizeAllowedOrigins(detailsForm.allowed_origins);
    } catch (error) {
      setDetailsErrors({ allowed_origins: error.message });
      setActionError(error.message);
      return;
    }
    setBusy("details");
    try {
      const existingDetails = serverSub?.details || {};
      const result = await apiRequest("/billing/checkout", {
        method: "POST",
        token: accessToken,
        body: {
          plan_id: activePlanId,
          details: {
            organization_name: detailsForm.organization_name.trim(),
            client_id: detailsForm.client_id.trim(),
            contact_name: detailsForm.contact_name.trim(),
            phone: detailsForm.phone.trim(),
            website: detailsForm.website.trim(),
            redirect_url: detailsForm.redirect_url.trim(),
            allowed_origins: normalizedOrigins,
            start_time: existingDetails.start_time || null,
            auto_start: Boolean(existingDetails.auto_start),
            process_rate: Number(existingDetails.process_rate ?? 20),
            pre_auth_window_hours: Number(existingDetails.pre_auth_window_hours ?? 48),
          },
        },
      });
      setBilling((prev) => ({
        ...(prev || {}),
        subscription: result.subscription,
        payment_instructions: result.payment_instructions,
        pending_payment: false,
      }));
      setEditingDetails(false);
      setNotice("Your details are saved. Continue with payment below.");
      await loadBilling();
    } catch (error) {
      setActionError(error.message || "Could not save your details.");
    } finally {
      setBusy("");
    }
  };

  const handleUploadProof = (subscriptionId) => async ({ method, reference, notes, file }) => {
    setPayError("");
    setNotice("");
    setBusy("payment");
    try {
      const formData = new FormData();
      formData.append("method", method);
      formData.append("reference", reference);
      formData.append("notes", notes);
      formData.append("proof_file", file, file.name);
      await apiRequest(`/billing/subscription/${encodeURIComponent(subscriptionId)}/payment-proof`, {
        method: "POST",
        token: accessToken,
        formData,
      });
      setNotice("Payment proof received. Our team will review it and email you.");
      await loadBilling();
      return true;
    } catch (error) {
      setPayError(error.message || "Could not upload the payment proof.");
      return false;
    } finally {
      setBusy("");
    }
  };

  const updateDetail = (field) => (event) => {
    setDetailsForm((prev) => ({ ...prev, [field]: event.target.value }));
    setDetailsErrors((prev) => ({ ...prev, [field]: "" }));
  };

  const latestRejected = payments.find((payment) => payment.status === "rejected");
  const paidApproved =
    status === "approved" ||
    status === "active" ||
    status === "grace" ||
    status === "suspended" ||
    payments.some((payment) => payment.status === "approved");
  const proofSubmitted = payments.length > 0;
  const timelineSteps = [
    { label: "Account signed in", done: true },
    { label: "Plan selected", done: Boolean(activePlanId) },
    { label: "Client details saved", done: Boolean(serverSub) },
    { label: "Payment proof uploaded", done: proofSubmitted },
    { label: "Payment approved", done: paidApproved },
    { label: "Workspace created", done: Boolean(serverSub?.workspace_ready) },
  ];

  const renewalMode = Boolean(
    serverSub?.workspace_ready && ["active", "grace", "suspended"].includes(status)
  );

  return (
    <Section tone="light" className="py-14 sm:py-16 lg:py-20">
      <div className="max-w-5xl">
        <Eyebrow>{renewalMode ? "Subscription renewal" : "Checkout"}</Eyebrow>
        <h1 className="mt-3 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
          {renewalMode
            ? "Review your subscription and submit a renewal payment."
            : "Review your plan, pay, and upload your receipt."}
        </h1>
        <p className="mt-4 max-w-3xl text-base leading-relaxed text-paper-muted">
          Billing is monthly and charged in MYR. Prices are shown in Ringgit with a small USD
          estimate for reference. Payment is manual by DuitNow QR or bank transfer, and an admin
          approves your proof before onboarding unlocks.
        </p>
      </div>

      {notice ? (
        <PublicNotice tone="success" className="mt-6">
          {notice}
        </PublicNotice>
      ) : null}

      {actionError ? (
        <PublicNotice tone="error" className="mt-6">
          {actionError}
        </PublicNotice>
      ) : null}

      <div className="mt-10 grid gap-6 lg:grid-cols-[1fr_0.95fr] lg:items-start">
        <div className="space-y-6">
          <PlanSummaryCard plan={plan} selectedPlanId={activePlanId} user={user} />

          {renewalMode && serverSub ? (
            <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                    Current subscription
                  </p>
                  <h2 className="mt-1 text-2xl font-black tracking-[-0.03em] text-paper-ink">
                    {plan.name}
                  </h2>
                </div>
                <span className="rounded-full border border-accent/40 bg-accent/10 px-3 py-1 text-[11px] font-bold uppercase tracking-[0.12em] text-accent">
                  {status}
                </span>
              </div>
              <dl className="mt-5 grid gap-4 sm:grid-cols-2">
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Workspace client ID
                  </dt>
                  <dd className="mt-1 break-all font-mono text-sm text-paper-ink">
                    {serverSub.client_id}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Current period ends
                  </dt>
                  <dd className="mt-1 text-sm font-semibold text-paper-ink">
                    {formatDateTime(serverSub.current_period_end)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Grace period ends
                  </dt>
                  <dd className="mt-1 text-sm font-semibold text-paper-ink">
                    {formatDateTime(serverSub.grace_ends_at)}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Time remaining
                  </dt>
                  <dd className="mt-1 text-sm font-semibold text-paper-ink">
                    {serverSub.days_remaining == null
                      ? "Not active"
                      : `${serverSub.days_remaining} day(s)`}
                  </dd>
                </div>
              </dl>
              {status === "grace" ? (
                <PublicNotice tone="warning" title="Grace period" className="mt-5">
                  Your workspace is in its 3 day grace period. Submit a renewal proof before{" "}
                  {formatDateTime(serverSub.grace_ends_at)} to avoid suspension.
                </PublicNotice>
              ) : null}
              {status === "suspended" ? (
                <PublicNotice tone="warning" title="Workspace suspended" className="mt-5">
                  Your workspace is suspended after the grace period. Once a renewal payment is
                  approved, the workspace is reactivated automatically.
                </PublicNotice>
              ) : null}
              <div className="mt-5">
                <Link
                  href="/dashboard#subscription"
                  className="text-sm font-bold text-brand transition hover:text-brand-strong"
                >
                  Open subscription page in dashboard
                </Link>
              </div>
            </div>
          ) : null}

          {!renewalMode && serverSub && !editingDetails ? (
            <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <Eyebrow>Client details</Eyebrow>
                  <h2 className="mt-2 text-xl font-black tracking-[-0.025em] text-paper-ink">
                    Organization and drop setup
                  </h2>
                </div>
                {editablePlanStatus ? (
                  <ActionButton
                    variant="secondaryLight"
                    size="sm"
                    onClick={() => setEditingDetails(true)}
                  >
                    Edit details
                  </ActionButton>
                ) : null}
              </div>
              <dl className="mt-5 grid gap-4 sm:grid-cols-2">
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Organization
                  </dt>
                  <dd className="mt-1 text-sm font-semibold text-paper-ink">
                    {serverSub.details?.organization_name || "Not set"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Client ID
                  </dt>
                  <dd className="mt-1 break-all font-mono text-sm text-paper-ink">
                    {serverSub.details?.client_id || serverSub.client_id || "Not set"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Contact
                  </dt>
                  <dd className="mt-1 text-sm text-paper-ink">
                    {[serverSub.details?.contact_name, serverSub.details?.phone]
                      .filter(Boolean)
                      .join(" · ") || "Not set"}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Redirect URL
                  </dt>
                  <dd className="mt-1 break-all text-sm text-paper-ink">
                    {serverSub.details?.redirect_url || "Not set"}
                  </dd>
                </div>
                <div className="sm:col-span-2">
                  <dt className="text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                    Allowed origins
                  </dt>
                  <dd className="mt-1 break-all text-sm text-paper-ink">
                    {serverSub.details?.allowed_origins || "Not set"}
                  </dd>
                </div>
              </dl>
            </div>
          ) : null}

          {!renewalMode && editablePlanStatus && editingDetails ? (
            <form
              onSubmit={handleSaveDetails}
              className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7"
              noValidate
            >
              <Eyebrow>Step 1 · Client details before payment</Eyebrow>
              <h2 className="mt-2 text-2xl font-black tracking-[-0.03em] text-paper-ink">
                Tell us about your organization and drop
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-paper-muted">
                These details are collected before payment. After an admin approves your payment
                proof, onboarding will create the workspace with your client ID and one time secret
                key.
              </p>

              <div className="mt-5 grid gap-5 sm:grid-cols-2">
                <FormField
                  label="Organization or store name"
                  htmlFor="checkout-organization"
                  error={detailsErrors.organization_name}
                  className="sm:col-span-2"
                >
                  <input
                    id="checkout-organization"
                    type="text"
                    autoComplete="organization"
                    value={detailsForm.organization_name}
                    onChange={updateDetail("organization_name")}
                    placeholder="Northwind Store"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField
                  label="Client ID"
                  htmlFor="checkout-client-id"
                  hint="Used to sign in to the client dashboard. 3 to 64 letters, numbers, hyphens, or underscores."
                  error={detailsErrors.client_id}
                >
                  <input
                    id="checkout-client-id"
                    type="text"
                    value={detailsForm.client_id}
                    onChange={updateDetail("client_id")}
                    placeholder="org_northwind"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField label="Contact name" htmlFor="checkout-contact-name" error={detailsErrors.contact_name}>
                  <input
                    id="checkout-contact-name"
                    type="text"
                    autoComplete="name"
                    value={detailsForm.contact_name}
                    onChange={updateDetail("contact_name")}
                    placeholder="Your full name"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField label="Phone number" htmlFor="checkout-phone" error={detailsErrors.phone}>
                  <input
                    id="checkout-phone"
                    type="tel"
                    autoComplete="tel"
                    value={detailsForm.phone}
                    onChange={updateDetail("phone")}
                    placeholder="+60 12 345 6789"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField
                  label="Website (optional)"
                  htmlFor="checkout-website"
                  error={detailsErrors.website}
                >
                  <input
                    id="checkout-website"
                    type="url"
                    autoComplete="url"
                    value={detailsForm.website}
                    onChange={updateDetail("website")}
                    placeholder="https://store.example"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField
                  label="Checkout redirect URL"
                  htmlFor="checkout-redirect"
                  hint="Cleared visitors return here with bouncer_ticket. Include the full path."
                  error={detailsErrors.redirect_url}
                  className="sm:col-span-2"
                >
                  <input
                    id="checkout-redirect"
                    type="url"
                    value={detailsForm.redirect_url}
                    onChange={updateDetail("redirect_url")}
                    placeholder="https://store.example/checkout"
                    className={publicInputClass}
                  />
                </FormField>
                <FormField
                  label="Allowed origins"
                  htmlFor="checkout-origins"
                  hint="Origins only, with no path. Separate multiple origins with commas."
                  error={detailsErrors.allowed_origins}
                  className="sm:col-span-2"
                >
                  <input
                    id="checkout-origins"
                    type="text"
                    value={detailsForm.allowed_origins}
                    onChange={updateDetail("allowed_origins")}
                    placeholder="https://store.example"
                    className={publicInputClass}
                  />
                </FormField>
              </div>

              <div className="mt-6 flex flex-wrap gap-3">
                <ActionButton
                  type="submit"
                  variant="primaryLight"
                  size="lg"
                  loading={busy === "details"}
                  disabled={busy === "details"}
                >
                  Save details and continue <ArrowIcon className="h-4 w-4" />
                </ActionButton>
                {serverSub ? (
                  <ActionButton
                    variant="secondaryLight"
                    size="lg"
                    onClick={() => setEditingDetails(false)}
                    disabled={busy === "details"}
                  >
                    Cancel
                  </ActionButton>
                ) : null}
              </div>
            </form>
          ) : null}
        </div>

        <div className="space-y-6">
          <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span
                className={cx(
                  "inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[11px] font-bold uppercase tracking-[0.14em]",
                  status === "approved" || renewalMode
                    ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                    : status === "rejected"
                      ? "border-rose-300 bg-rose-50 text-rose-800"
                      : "border-amber-300 bg-amber-50 text-amber-800"
                )}
              >
                <span
                  className={cx(
                    "h-1.5 w-1.5 rounded-full",
                    status === "approved" || renewalMode
                      ? "bg-emerald-500"
                      : status === "rejected"
                        ? "bg-rose-500"
                        : "bg-amber-500"
                  )}
                />
                {status.replaceAll("_", " ")}
              </span>
              <span className="text-xs font-semibold text-paper-muted">{user.email}</span>
            </div>

            <StatusTimeline steps={timelineSteps} />

            {status === "pending_review" ? (
              <PublicNotice tone="warning" title="Payment proof under review" className="mt-5">
                Your proof was received and is waiting for admin approval. You will get an email as
                soon as it is reviewed. Use Refresh to check the latest status.
              </PublicNotice>
            ) : null}

            {status === "approved" ? (
              <PublicNotice tone="success" title="Payment approved" className="mt-5">
                Your payment is approved. Continue to onboarding and click Create workspace to
                receive your client ID and one time secret key.
              </PublicNotice>
            ) : null}

            {status === "rejected" && latestRejected ? (
              <PublicNotice tone="error" title="Payment proof rejected" className="mt-5">
                Reason: {latestRejected.rejection_reason || "The payment proof could not be verified."}
                . You can upload a new proof below.
              </PublicNotice>
            ) : null}

            {!renewalMode && editablePlanStatus && !serverSub ? (
              <PublicNotice tone="info" title="Start with your client details" className="mt-5">
                Save your organization and drop details first. Payment instructions and the proof
                upload will appear right after.
              </PublicNotice>
            ) : null}

            {!renewalMode && editablePlanStatus && serverSub && !editingDetails ? (
              <PublicNotice tone="info" title="Ready for payment" className="mt-5">
                Transfer RM{planAmountMyr} using DuitNow QR or bank transfer, then upload the proof on
                the right.
              </PublicNotice>
            ) : null}

            <div className="mt-5 flex flex-wrap gap-3">
              <ActionButton
                variant="secondaryLight"
                size="sm"
                onClick={() => {
                  setLoading(true);
                  loadBilling();
                }}
              >
                Refresh status
              </ActionButton>
              {status === "approved" && serverSub ? (
                <LinkButton
                  href={`/onboarding?subscription=${encodeURIComponent(serverSub.subscription_id)}`}
                  variant="primaryLight"
                  size="sm"
                >
                  Continue to onboarding <ArrowIcon className="h-4 w-4" />
                </LinkButton>
              ) : null}
            </div>

            <PaymentHistoryList payments={payments} />
          </div>

          {!renewalMode && editablePlanStatus && serverSub && !editingDetails ? (
            <>
              <PaymentInstructionsCard
                instructions={instructions}
                amountMyr={planAmountMyr}
                amountUsd={planAmountUsd}
              />
              {serverSub.subscription_id ? (
                <PaymentUploadForm
                  busy={busy === "payment"}
                  error={payError}
                  onSubmit={handleUploadProof(serverSub.subscription_id)}
                  submitLabel="Submit payment proof"
                />
              ) : (
                <PublicNotice tone="error" className="mt-4">
                  Subscription details are still loading. Refresh the page and try again.
                </PublicNotice>
              )}
            </>
          ) : null}

          {renewalMode && serverSub ? (
            billing?.pending_payment ? (
              <PublicNotice tone="warning" title="Renewal payment under review" className="mt-0">
                Your renewal proof is waiting for admin review. Your workspace stays available while
                it is pending.
              </PublicNotice>
            ) : (
              <>
                <PaymentInstructionsCard
                  instructions={instructions}
                  amountMyr={planAmountMyr}
                  amountUsd={planAmountUsd}
                  renewal
                />
                {serverSub.subscription_id ? (
                  <PaymentUploadForm
                    busy={busy === "payment"}
                    error={payError}
                    onSubmit={handleUploadProof(serverSub.subscription_id)}
                    submitLabel="Submit renewal proof"
                  />
                ) : (
                  <PublicNotice tone="error" className="mt-4">
                    Subscription details are still loading. Refresh the page and try again.
                  </PublicNotice>
                )}
              </>
            )
          ) : null}

          {status === "pending_review" ? (
            <PublicNotice tone="warning" title="No action needed right now" className="mt-0">
              Your payment proof is already under review. You will receive an email when it is
              approved or rejected.
            </PublicNotice>
          ) : null}

          {status === "approved" ? (
            <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 text-center shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
              <h2 className="text-xl font-black tracking-[-0.025em] text-paper-ink">
                Next step: create your workspace
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-paper-muted">
                Onboarding unlocks after approval. Your secret key is shown only when you click
                Create workspace.
              </p>
              <LinkButton
                href={`/onboarding?subscription=${encodeURIComponent(serverSub.subscription_id)}`}
                variant="primaryLight"
                size="lg"
                className="mt-5 w-full"
              >
                Continue to onboarding <ArrowIcon className="h-4 w-4" />
              </LinkButton>
            </div>
          ) : null}
        </div>
      </div>
    </Section>
  );
}

function PreviewCheckout({ user }) {
  const accountState = useAccountState(user);
  const [checkMessage, setCheckMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const plan = accountState.planId ? PLAN_BY_ID[accountState.planId] : null;
  const paid = accountState.paymentStatus === "paid";

  useEffect(() => {
    if (!user) return undefined;
    if (paid && !accountState.onboardingComplete) {
      const timer = setTimeout(() => navigate("/onboarding", { replace: true }), 900);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [user, paid, accountState.onboardingComplete]);

  if (!plan) {
    return (
      <CheckoutGate
        eyebrow="Checkout preview"
        title="Choose a plan before checkout."
        description="Preview mode runs locally without real payments. Pick a plan to test the checkout and onboarding screens."
      >
        <LinkButton href="/pricing" variant="primaryLight" size="lg">
          View plans <ArrowIcon className="h-4 w-4" />
        </LinkButton>
      </CheckoutGate>
    );
  }

  const handleApprove = () => {
    setBusy(true);
    setCheckMessage("");
    approvePreviewPayment(user, plan.id);
    navigate("/onboarding");
  };

  const handleCheckStatus = () => {
    const current = getAccountState(user);
    if (current.paymentStatus === "paid") {
      setCheckMessage("");
      navigate("/onboarding");
      return;
    }
    setCheckMessage(
      "Preview payment is still pending. No real payment is collected in local preview mode, so use the preview approval below to unlock onboarding."
    );
  };

  return (
    <Section tone="light" className="py-14 sm:py-16 lg:py-20">
      <div className="max-w-3xl">
        <Eyebrow>Checkout preview</Eyebrow>
        <h1 className="mt-3 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
          Review your plan and payment status.
        </h1>
        <p className="mt-4 max-w-2xl text-base leading-relaxed text-paper-muted">
          You are in local preview mode. This screen simulates the plan and payment flow without
          calling the billing API, charging money, or creating a real subscription. Real checkout
          requires sign in with Supabase Auth.
        </p>
      </div>

      <div className="mt-10 grid gap-6 lg:grid-cols-[1fr_0.95fr] lg:items-start">
        <PlanSummaryCard plan={plan} selectedPlanId={plan.id} user={user} />

        <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] sm:p-7">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span
              className={cx(
                "inline-flex items-center gap-2 rounded-full border px-3 py-1 text-[11px] font-bold uppercase tracking-[0.14em]",
                paid
                  ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                  : "border-amber-300 bg-amber-50 text-amber-800"
              )}
            >
              <span
                className={cx(
                  "h-1.5 w-1.5 rounded-full",
                  paid ? "bg-emerald-500" : "bg-amber-500"
                )}
              />
              {paid ? "Preview paid" : "Payment pending"}
            </span>
            <span className="text-xs font-semibold text-paper-muted">{user.email}</span>
          </div>

          <h2 className="mt-4 text-2xl font-black tracking-[-0.03em] text-paper-ink">
            {paid ? "Preview payment confirmed." : "Preview payment is still pending."}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-paper-muted">
            {paid
              ? accountState.onboardingComplete
                ? "Your preview workspace setup is complete. You can return to onboarding or open the client dashboard."
                : "Preview approval is recorded locally. Onboarding is now unlocked in preview mode."
              : "Onboarding stays locked until preview approval. No real subscription is created in preview mode."}
          </p>

          <StatusTimeline
            steps={[
              { label: "Account created", done: true },
              { label: "Plan selected", done: Boolean(plan) },
              { label: "Preview payment approved", done: paid },
              { label: "Preview onboarding", done: accountState.onboardingComplete },
            ]}
          />

          {paid ? (
            <PublicNotice tone="success" title="Preview payment approved" className="mt-5">
              Recorded on {formatDateTime(accountState.paymentApprovedAt)}. No real charge or
              subscription was created.
            </PublicNotice>
          ) : (
            <PublicNotice tone="warning" title="Local preview only" className="mt-5">
              Real monthly payments use DuitNow QR or bank transfer with proof upload after Supabase
              sign in. This local preview mode cannot create real subscriptions.
            </PublicNotice>
          )}

          {checkMessage ? (
            <p
              role="status"
              className="mt-4 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm leading-relaxed text-amber-900"
            >
              {checkMessage}
            </p>
          ) : null}

          {paid ? (
            <div className="mt-6 space-y-3">
              {accountState.onboardingComplete ? (
                <LinkButton href="/dashboard" variant="primaryLight" size="lg" className="w-full">
                  Open dashboard <ArrowIcon className="h-4 w-4" />
                </LinkButton>
              ) : (
                <ActionButton
                  variant="primaryLight"
                  size="lg"
                  className="w-full"
                  onClick={() => navigate("/onboarding")}
                >
                  Continue to onboarding <ArrowIcon className="h-4 w-4" />
                </ActionButton>
              )}
              <LinkButton href="/onboarding" variant="secondaryLight" size="lg" className="w-full">
                {accountState.onboardingComplete ? "View onboarding summary" : "Open onboarding"}
              </LinkButton>
            </div>
          ) : (
            <div className="mt-6 space-y-3">
              <ActionButton
                variant="primaryLight"
                size="lg"
                className="w-full"
                loading={busy}
                disabled={busy}
                onClick={handleApprove}
              >
                Simulate preview payment <ArrowIcon className="h-4 w-4" />
              </ActionButton>
              <ActionButton
                variant="secondaryLight"
                size="lg"
                className="w-full"
                onClick={handleCheckStatus}
              >
                Check preview status
              </ActionButton>
              <LinkButton href="/pricing" variant="ghostLight" size="lg" className="w-full">
                Change plan
              </LinkButton>
            </div>
          )}
        </div>
      </div>
    </Section>
  );
}

export default function CheckoutPage() {
  const { user, loading, configured } = usePublicAuth();

  if (loading) {
    return (
      <Section tone="light" className="py-20">
        <div className="mx-auto flex max-w-md flex-col items-center text-center">
          <Spinner className="h-7 w-7 text-brand" />
          <p className="mt-4 text-sm font-semibold text-paper-muted">Checking your account</p>
        </div>
      </Section>
    );
  }

  if (!user) {
    return (
      <CheckoutGate
        eyebrow={configured ? "Checkout" : "Checkout preview"}
        title="Sign in to continue to checkout."
        description={
          configured
            ? "Real checkout is tied to your Bouncer account. Sign in with Google or an email magic link to enter your details and submit payment."
            : "You are in local preview mode. Sign in with the preview account options to test the checkout screens without real billing."
        }
      >
        <LinkButton href="/login?next=%2Fcheckout" variant="primaryLight" size="lg">
          Log in <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/signup?next=%2Fcheckout" variant="secondaryLight" size="lg">
          Create an account
        </LinkButton>
      </CheckoutGate>
    );
  }

  if (!configured || user.preview) {
    return <PreviewCheckout user={user} />;
  }

  return <RealCheckout user={user} />;
}
