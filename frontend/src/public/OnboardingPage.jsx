import { useCallback, useEffect, useState } from "react";
import { BouncerMark } from "../components/BouncerLogo";
import { CopyButton } from "../components/ui";
import {
  ActionButton,
  ArrowIcon,
  CheckIcon,
  Eyebrow,
  FormField,
  LinkButton,
  PublicNotice,
  Section,
  Spinner,
  publicInputClass,
  publicTextareaClass,
} from "../components/publicUi";
import { apiRequest } from "../utils/api";
import { formatDateTime } from "../utils/format";
import { useAccountState } from "../utils/saasState";
import { getSupabaseAccessToken, usePublicAuth } from "../utils/publicAuth";
import { Link, navigate, useLocation } from "../utils/router";
import {
  normalizeAllowedOrigins,
  validateAllowedOrigins,
  validateRedirectUrl,
} from "../utils/validation";
import { saveOnboardingAndCreateCredentials } from "../utils/saasState";
import { cx } from "../utils/styles";
import { PLAN_BY_ID } from "./content";

const STEPS = [
  { id: "about", label: "About you" },
  { id: "organization", label: "Organization" },
  { id: "drop", label: "Drop details" },
  { id: "review", label: "Review" },
];

const ROLE_OPTIONS = [
  "Founder or business owner",
  "Store or ecommerce manager",
  "Engineering or IT",
  "Event or box office operations",
  "University or education staff",
  "Marketing or growth",
  "Other",
];

const EMPTY_FORM = {
  fullName: "",
  role: "",
  organization: "",
  website: "",
  phone: "",
  linkedin: "",
  countryRegion: "",
  dropName: "",
  checkoutRedirectUrl: "",
  allowedOrigins: "",
  trafficScenario: "",
};

function isValidHttpUrl(value) {
  try {
    const parsed = new URL(value);
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      Boolean(parsed.hostname)
    );
  } catch {
    return false;
  }
}

function validateStepFields(form, step) {
  const errors = {};

  if (step === 0) {
    if (!form.fullName.trim()) errors.fullName = "Enter your full name.";
    if (!form.role.trim()) errors.role = "Select your role.";
    return errors;
  }

  if (step === 1) {
    if (!form.organization.trim()) {
      errors.organization = "Enter your organization or store name.";
    }
    const website = form.website.trim();
    if (!website) {
      errors.website = "Enter your organization website.";
    } else if (!isValidHttpUrl(website)) {
      errors.website = "Enter a full URL starting with http:// or https://.";
    }
    const phone = form.phone.trim();
    if (!phone) {
      errors.phone = "Enter a contact phone number.";
    } else if (phone.replace(/\D/g, "").length < 6) {
      errors.phone = "Enter a phone number with at least 6 digits.";
    }
    if (!form.countryRegion.trim()) {
      errors.countryRegion = "Enter your country or region.";
    }
    const linkedin = form.linkedin.trim();
    if (linkedin && !isValidHttpUrl(linkedin)) {
      errors.linkedin = "Enter a full URL starting with https://, or leave this field blank.";
    }
    return errors;
  }

  if (step === 2) {
    if (!form.dropName.trim()) {
      errors.dropName = "Enter a name for your drop or event.";
    }
    const redirect = form.checkoutRedirectUrl.trim();
    if (!redirect) {
      errors.checkoutRedirectUrl = "Enter your checkout redirect URL.";
    } else {
      const redirectError = validateRedirectUrl(redirect);
      if (redirectError) errors.checkoutRedirectUrl = redirectError;
    }
    const origins = form.allowedOrigins.trim();
    if (!origins) {
      errors.allowedOrigins = "Add at least one storefront origin.";
    } else {
      const originsError = validateAllowedOrigins(origins);
      if (originsError) errors.allowedOrigins = originsError;
    }
  }

  return errors;
}

function cleanForm(form) {
  return {
    ...form,
    fullName: form.fullName.trim(),
    role: form.role.trim(),
    organization: form.organization.trim(),
    website: form.website.trim(),
    phone: form.phone.trim(),
    linkedin: form.linkedin.trim(),
    countryRegion: form.countryRegion.trim(),
    dropName: form.dropName.trim(),
    checkoutRedirectUrl: form.checkoutRedirectUrl.trim(),
    allowedOrigins: normalizeAllowedOrigins(form.allowedOrigins),
    trafficScenario: form.trafficScenario.trim(),
  };
}

function OnboardingGate({ eyebrow, title, description, children }) {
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

function ReviewBlock({ title, onEdit, children }) {
  return (
    <div className="rounded-2xl border border-paper-line bg-paper p-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
          {title}
        </p>
        {onEdit ? (
          <button
            type="button"
            onClick={onEdit}
            className="rounded-md px-2 py-1 text-xs font-bold text-brand transition hover:bg-brand-soft hover:text-brand-strong"
          >
            Edit
          </button>
        ) : null}
      </div>
      <div className="mt-3 space-y-2.5">{children}</div>
    </div>
  );
}

function ReviewRow({ label, value }) {
  return (
    <div className="grid gap-1 text-sm sm:grid-cols-[150px_minmax(0,1fr)] sm:gap-3">
      <p className="font-semibold text-paper-muted">{label}</p>
      <p className="break-words font-medium text-paper-ink">{value || "Not provided"}</p>
    </div>
  );
}

function StepHeader({ title, description }) {
  return (
    <div>
      <h2 className="text-xl font-black tracking-[-0.025em] text-paper-ink sm:text-2xl">
        {title}
      </h2>
      <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">{description}</p>
    </div>
  );
}

function PreviewOnboarding({ user }) {
  const state = useAccountState(user);
  const [step, setStep] = useState(0);
  const [form, setForm] = useState(EMPTY_FORM);
  const [errors, setErrors] = useState({});
  const [credentials, setCredentials] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const plan = state.planId ? PLAN_BY_ID[state.planId] : null;
  const resolvedForm = { ...form, fullName: form.fullName || user?.name || "" };

  useEffect(() => {
    if (step === 0) return;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, [step]);

  if (!user) {
    return (
      <OnboardingGate
        eyebrow="Onboarding"
        title="Sign in to start onboarding."
        description="Onboarding is tied to your Bouncer account. Sign in with Google or an email magic link to continue."
      >
        <LinkButton href="/login?next=%2Fonboarding" variant="primaryLight" size="lg">
          Log in <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/signup?next=%2Fonboarding" variant="secondaryLight" size="lg">
          Create an account
        </LinkButton>
      </OnboardingGate>
    );
  }

  if (!plan) {
    return (
      <OnboardingGate
        eyebrow="Onboarding locked"
        title="Choose a plan first."
        description="Pick the plan that matches your drop. After checkout and payment approval, onboarding unlocks automatically."
      >
        <LinkButton href="/pricing" variant="primaryLight" size="lg">
          View plans <ArrowIcon className="h-4 w-4" />
        </LinkButton>
      </OnboardingGate>
    );
  }

  if (state.paymentStatus !== "paid") {
    return (
      <OnboardingGate
        eyebrow="Onboarding locked"
        title="Payment is still pending."
        description={`Onboarding for ${plan.name} unlocks after payment is approved. Complete the checkout step and check your payment status to continue.`}
      >
        <LinkButton href="/checkout" variant="primaryLight" size="lg">
          Go to checkout <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/pricing" variant="secondaryLight" size="lg">
          Change plan
        </LinkButton>
      </OnboardingGate>
    );
  }

  const updateField = (field) => (event) => {
    const value = event.target.value;
    setForm((previous) => ({ ...previous, [field]: value }));
    setErrors((previous) => {
      if (!previous[field] && !previous.submit) return previous;
      const next = { ...previous };
      delete next[field];
      delete next.submit;
      return next;
    });
  };

  const handleBack = () => {
    setErrors({});
    setStep((previous) => Math.max(previous - 1, 0));
  };

  const editStep = (targetStep) => {
    setErrors({});
    setStep(targetStep);
  };

  const handleOpenDashboard = () => {
    navigate("/dashboard");
  };

  const createCredentials = () => {
    const allErrors = {};
    for (const stepIndex of [0, 1, 2]) {
      Object.assign(allErrors, validateStepFields(resolvedForm, stepIndex));
    }
    if (Object.keys(allErrors).length > 0) {
      setErrors(allErrors);
      const firstInvalid = [0, 1, 2].find(
        (stepIndex) => Object.keys(validateStepFields(resolvedForm, stepIndex)).length > 0
      );
      if (firstInvalid !== undefined) setStep(firstInvalid);
      return;
    }

    setSubmitting(true);
    setErrors({});
    try {
      const cleaned = cleanForm(resolvedForm);
      const created = saveOnboardingAndCreateCredentials(user, cleaned, state.planId);
      setCredentials(created);
    } catch (error) {
      setErrors({ submit: error?.message || "Could not create credentials. Try again." });
    } finally {
      setSubmitting(false);
    }
  };

  const handleFormSubmit = (event) => {
    event.preventDefault();
    if (step < STEPS.length - 1) {
      const stepErrors = validateStepFields(resolvedForm, step);
      if (Object.keys(stepErrors).length > 0) {
        setErrors(stepErrors);
        return;
      }
      setErrors({});
      setStep((previous) => previous + 1);
      return;
    }
    createCredentials();
  };

  if (credentials) {
    const shownCredentials = credentials;
    return (
      <Section tone="light" className="py-12 sm:py-16">
        <div className="mx-auto max-w-3xl">
          <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-8">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand">
                <BouncerMark className="h-6 w-6" />
              </span>
              <div>
                <Eyebrow>Workspace created</Eyebrow>
                <h1 className="mt-2 text-3xl font-black tracking-[-0.035em] text-paper-ink">
                  Save your client credentials.
                </h1>
                <p className="mt-2 text-sm leading-relaxed text-paper-muted">
                  These keys connect your store to Bouncer. Copy them now. The secret key is shown
                  once on this screen.
                </p>
              </div>
            </div>

            {shownCredentials.preview ? (
              <PublicNotice tone="warning" title="Preview credentials" className="mt-5">
                This flow is running without live payment or tenant provisioning. These values are
                generated locally for the screen preview and are not active API credentials yet.
              </PublicNotice>
            ) : null}

            <div className="mt-6 space-y-4">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                  Client ID
                </p>
                <div className="mt-1.5 flex items-start gap-2 rounded-2xl border border-paper-line bg-paper p-4">
                  <code className="min-w-0 flex-1 break-all font-mono text-sm text-paper-ink">
                    {shownCredentials.client_id}
                  </code>
                  <CopyButton value={shownCredentials.client_id} label="Copy ID" />
                </div>
              </div>
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                  Secret key
                </p>
                <div className="mt-1.5 flex items-start gap-2 rounded-2xl border border-amber-300 bg-amber-50 p-4">
                  <code className="min-w-0 flex-1 break-all font-mono text-sm font-semibold text-amber-950">
                    {shownCredentials.secret_key}
                  </code>
                  <CopyButton value={shownCredentials.secret_key} label="Copy secret" />
                </div>
                <p className="mt-2 text-sm leading-relaxed text-amber-800">
                  Store this secret on your backend only. Never place it in browser code.
                </p>
              </div>
            </div>

            <div className="mt-5 rounded-2xl border border-paper-line bg-paper px-4 py-3 text-sm text-paper-muted">
              Plan: <strong className="text-paper-ink">{plan.name}</strong> ({plan.tier})
            </div>

            <div className="mt-7 flex flex-col gap-3 sm:flex-row">
              <ActionButton variant="primaryLight" size="lg" onClick={handleOpenDashboard}>
                Open dashboard <ArrowIcon className="h-4 w-4" />
              </ActionButton>
              <LinkButton href="/docs" variant="secondaryLight" size="lg">
                Read quick start
              </LinkButton>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-paper-subtle">
              After you leave this screen, the secret is not shown again on this page.
            </p>
          </div>
        </div>
      </Section>
    );
  }

  if (state.onboardingComplete) {
    return (
      <OnboardingGate
        eyebrow="Onboarding complete"
        title="Your workspace is ready."
        description="Your credentials were shown once after creation. Sign in to the client dashboard with your client ID and secret key to manage your drop."
      >
        <LinkButton href="/dashboard" variant="primaryLight" size="lg">
          Open dashboard <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/docs" variant="secondaryLight" size="lg">
          Read quick start
        </LinkButton>
      </OnboardingGate>
    );
  }

  return (
    <Section tone="light" className="py-12 sm:py-16">
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px] lg:items-start">
        <div>
          <div className="max-w-2xl">
            <Eyebrow>Onboarding</Eyebrow>
            <h1 className="mt-3 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
              Set up your Bouncer workspace.
            </h1>
            <p className="mt-4 text-base leading-relaxed text-paper-muted">
              Tell us about you, your organization, and your first drop. We use these details to
              create your client credentials.
            </p>
          </div>

          <div className="mt-8 rounded-3xl border border-paper-line bg-paper-raised p-5 shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-8">
            <ol className="grid grid-cols-4 gap-2">
              {STEPS.map((item, index) => {
                const active = index === step;
                const complete = index < step;
                return (
                  <li
                    key={item.id}
                    className={cx(
                      "rounded-2xl border px-2.5 py-3",
                      active
                        ? "border-brand/40 bg-brand-soft"
                        : complete
                          ? "border-paper-line bg-paper"
                          : "border-paper-line bg-paper-raised opacity-70"
                    )}
                    aria-current={active ? "step" : undefined}
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={cx(
                          "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-black",
                          active
                            ? "bg-brand text-white"
                            : complete
                              ? "bg-brand-soft text-brand"
                              : "bg-paper text-paper-subtle"
                        )}
                      >
                        {complete ? <CheckIcon className="h-3 w-3" /> : index + 1}
                      </span>
                      <span
                        className={cx(
                          "hidden text-xs font-bold sm:block",
                          active ? "text-brand-strong" : "text-paper-muted"
                        )}
                      >
                        {item.label}
                      </span>
                    </div>
                  </li>
                );
              })}
            </ol>
            <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-paper">
              <div
                className="h-full rounded-full bg-brand transition-all"
                style={{ width: `${((step + 1) / STEPS.length) * 100}%` }}
              />
            </div>

            <form onSubmit={handleFormSubmit} className="mt-7" noValidate>
              {step === 0 ? (
                <div>
                  <StepHeader
                    title="About you"
                    description="Start with the person managing this Bouncer workspace."
                  />
                  <div className="mt-5 grid gap-5 sm:grid-cols-2">
                    <FormField
                      label="Account email"
                      htmlFor="onboarding-email"
                      hint="This email comes from your sign in account."
                      className="sm:col-span-2"
                    >
                      <input
                        id="onboarding-email"
                        type="email"
                        value={user.email}
                        disabled
                        readOnly
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField label="Full name" htmlFor="onboarding-full-name" error={errors.fullName}>
                      <input
                        id="onboarding-full-name"
                        type="text"
                        autoComplete="name"
                        value={resolvedForm.fullName}
                        onChange={updateField("fullName")}
                        placeholder="Your full name"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField label="Role" htmlFor="onboarding-role" error={errors.role}>
                      <select
                        id="onboarding-role"
                        value={form.role}
                        onChange={updateField("role")}
                        className={publicInputClass}
                      >
                        <option value="">Select your role</option>
                        {ROLE_OPTIONS.map((role) => (
                          <option key={role} value={role}>
                            {role}
                          </option>
                        ))}
                      </select>
                    </FormField>
                  </div>
                </div>
              ) : null}

              {step === 1 ? (
                <div>
                  <StepHeader
                    title="Organization"
                    description="Tell us about the business, school, or team running this drop."
                  />
                  <div className="mt-5 grid gap-5 sm:grid-cols-2">
                    <FormField
                      label="Organization or store name"
                      htmlFor="onboarding-organization"
                      error={errors.organization}
                      className="sm:col-span-2"
                    >
                      <input
                        id="onboarding-organization"
                        type="text"
                        autoComplete="organization"
                        value={form.organization}
                        onChange={updateField("organization")}
                        placeholder="Northwind Store"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField label="Website" htmlFor="onboarding-website" error={errors.website}>
                      <input
                        id="onboarding-website"
                        type="url"
                        autoComplete="url"
                        value={form.website}
                        onChange={updateField("website")}
                        placeholder="https://store.example"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField label="Phone number" htmlFor="onboarding-phone" error={errors.phone}>
                      <input
                        id="onboarding-phone"
                        type="tel"
                        autoComplete="tel"
                        value={form.phone}
                        onChange={updateField("phone")}
                        placeholder="+60 12 345 6789"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField
                      label="Country or region"
                      htmlFor="onboarding-country"
                      error={errors.countryRegion}
                    >
                      <input
                        id="onboarding-country"
                        type="text"
                        autoComplete="country-name"
                        value={form.countryRegion}
                        onChange={updateField("countryRegion")}
                        placeholder="Malaysia"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField
                      label="LinkedIn (optional)"
                      htmlFor="onboarding-linkedin"
                      error={errors.linkedin}
                    >
                      <input
                        id="onboarding-linkedin"
                        type="url"
                        value={form.linkedin}
                        onChange={updateField("linkedin")}
                        placeholder="https://www.linkedin.com/in/your-name"
                        className={publicInputClass}
                      />
                    </FormField>
                  </div>
                </div>
              ) : null}

              {step === 2 ? (
                <div>
                  <StepHeader
                    title="Drop and integration details"
                    description="These details tell Bouncer where visitors come from and where cleared buyers should return."
                  />
                  <div className="mt-5 grid gap-5">
                    <FormField
                      label="Drop or event name"
                      htmlFor="onboarding-drop-name"
                      hint="You can use a working name. You can edit it later in the dashboard."
                      error={errors.dropName}
                    >
                      <input
                        id="onboarding-drop-name"
                        type="text"
                        value={form.dropName}
                        onChange={updateField("dropName")}
                        placeholder="Air Max launch"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField
                      label="Checkout redirect URL"
                      htmlFor="onboarding-redirect"
                      hint="Visitors return here after Bouncer clears them. Include the full path, for example https://store.example/checkout."
                      error={errors.checkoutRedirectUrl}
                    >
                      <input
                        id="onboarding-redirect"
                        type="url"
                        value={form.checkoutRedirectUrl}
                        onChange={updateField("checkoutRedirectUrl")}
                        placeholder="https://store.example/checkout"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField
                      label="Allowed origins"
                      htmlFor="onboarding-origins"
                      hint="Origins only, with no path. Separate multiple origins with commas, for example https://store.example, https://www.store.example."
                      error={errors.allowedOrigins}
                    >
                      <input
                        id="onboarding-origins"
                        type="text"
                        value={form.allowedOrigins}
                        onChange={updateField("allowedOrigins")}
                        placeholder="https://store.example"
                        className={publicInputClass}
                      />
                    </FormField>
                    <FormField
                      label="Traffic scenario (optional)"
                      htmlFor="onboarding-scenario"
                      hint="Tell us what kind of spike you expect. This helps us understand your setup."
                    >
                      <textarea
                        id="onboarding-scenario"
                        value={form.trafficScenario}
                        onChange={updateField("trafficScenario")}
                        placeholder="A planned sneaker drop with about 20,000 visitors expected in the first minute."
                        className={publicTextareaClass}
                      />
                    </FormField>
                  </div>
                </div>
              ) : null}

              {step === 3 ? (
                <div>
                  <StepHeader
                    title="Review and create credentials"
                    description="Check the details below. You can edit any section before creating your workspace."
                  />
                  <div className="mt-5 space-y-3">
                    <div className="rounded-2xl border border-brand/25 bg-brand-soft p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-brand">
                          Selected plan
                        </p>
                        <span className="rounded-full border border-brand/25 bg-paper-raised px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.14em] text-brand">
                          {plan.tier}
                        </span>
                      </div>
                      <p className="mt-2 text-lg font-black text-paper-ink">{plan.name}</p>
                      <p className="mt-1 text-sm leading-relaxed text-paper-muted">{plan.summary}</p>
                      <p className="mt-2 text-xs font-semibold text-paper-muted">
                        RM{plan.priceMyr} per month · ≈ USD {plan.usdEstimate} estimate
                      </p>
                    </div>

                    <ReviewBlock title="About you" onEdit={() => editStep(0)}>
                      <ReviewRow label="Account email" value={user.email} />
                      <ReviewRow label="Full name" value={resolvedForm.fullName} />
                      <ReviewRow label="Role" value={form.role} />
                    </ReviewBlock>

                    <ReviewBlock title="Organization" onEdit={() => editStep(1)}>
                      <ReviewRow label="Organization" value={form.organization} />
                      <ReviewRow label="Website" value={form.website} />
                      <ReviewRow label="Phone" value={form.phone} />
                      <ReviewRow label="Country or region" value={form.countryRegion} />
                      <ReviewRow label="LinkedIn" value={form.linkedin} />
                    </ReviewBlock>

                    <ReviewBlock title="Drop and integration" onEdit={() => editStep(2)}>
                      <ReviewRow label="Drop or event" value={form.dropName} />
                      <ReviewRow label="Checkout redirect" value={form.checkoutRedirectUrl} />
                      <ReviewRow label="Allowed origins" value={form.allowedOrigins} />
                      <ReviewRow label="Traffic scenario" value={form.trafficScenario} />
                    </ReviewBlock>
                  </div>

                  <PublicNotice tone="warning" title="Save your credentials after creation" className="mt-5">
                    The next screen shows your client ID and secret key once. Copy them before you
                    leave that screen.
                  </PublicNotice>
                </div>
              ) : null}

              {errors.submit ? (
                <PublicNotice tone="error" className="mt-5">
                  {errors.submit}
                </PublicNotice>
              ) : null}

              <div className="mt-8 flex flex-col-reverse gap-3 border-t border-paper-line pt-6 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  {step > 0 ? (
                    <ActionButton variant="secondaryLight" onClick={handleBack}>
                      Back
                    </ActionButton>
                  ) : null}
                </div>
                <ActionButton
                  type="submit"
                  variant="primaryLight"
                  size="lg"
                  loading={submitting}
                  disabled={submitting}
                >
                  {step < STEPS.length - 1 ? "Continue" : "Create credentials"}
                  {step < STEPS.length - 1 ? <ArrowIcon className="h-4 w-4" /> : null}
                </ActionButton>
              </div>
            </form>
          </div>
        </div>

        <aside className="space-y-4 lg:sticky lg:top-28">
          <div className="rounded-2xl border border-paper-line bg-paper-raised p-5 shadow-[0_14px_35px_rgba(20,33,49,0.05)]">
            <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
              Selected plan
            </p>
            <p className="mt-1.5 text-lg font-black text-paper-ink">{plan.name}</p>
            <p className="mt-0.5 text-xs font-semibold text-brand">{plan.tier}</p>
            <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">{plan.summary}</p>
            <p className="mt-3 text-xs font-semibold text-paper-muted">
              RM{plan.priceMyr} per month · ≈ USD {plan.usdEstimate} estimate
            </p>
            <Link
              href={`/pricing?plan=${encodeURIComponent(plan.id)}`}
              className="mt-4 inline-flex items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
            >
              Change plan <ArrowIcon className="h-4 w-4" />
            </Link>
            <p className="mt-1.5 text-xs leading-relaxed text-paper-subtle">
              Switching plans requires a new payment approval.
            </p>
          </div>

          <div className="rounded-2xl border border-paper-line bg-paper-raised p-5">
            <p className="text-sm font-bold text-paper-ink">What you need</p>
            <ul className="mt-3 space-y-2 text-sm leading-relaxed text-paper-muted">
              <li>Your storefront web address</li>
              <li>Allowed storefront origins, with no paths</li>
              <li>Checkout redirect URL</li>
              <li>A name for your first drop or event</li>
            </ul>
            <p className="mt-3 text-xs leading-relaxed text-paper-subtle">
              Your plan and account email are already filled in from earlier steps.
            </p>
          </div>
        </aside>
      </div>
    </Section>
  );
}

function RealOnboarding({ user }) {
  const location = useLocation();
  const subscriptionFromUrl = new URLSearchParams(location.search).get("subscription") || "";
  const [accessToken, setAccessToken] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [created, setCreated] = useState(null);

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

  const loadSubscription = useCallback(async () => {
    if (!accessToken) return;
    try {
      const query = subscriptionFromUrl
        ? `?subscription=${encodeURIComponent(subscriptionFromUrl)}`
        : "";
      const result = await apiRequest(`/billing/subscription${query}`, {
        token: accessToken,
      });
      setData(result);
    } catch (error) {
      setLoadError(error.message || "Could not load your subscription.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, subscriptionFromUrl]);

  useEffect(() => {
    if (!accessToken) return;
    // Fetching subscription after the account token resolves is the external sync this effect owns.
    // oxlint-disable-next-line react/set-state-in-effect
    loadSubscription();
  }, [accessToken, loadSubscription]);

  const handleCreateWorkspace = async () => {
    if (!data?.subscription) return;
    setBusy(true);
    setActionError("");
    try {
      const result = await apiRequest(
        `/billing/subscription/${encodeURIComponent(data.subscription.subscription_id)}/create-workspace`,
        { method: "POST", token: accessToken }
      );
      setCreated(result);
    } catch (error) {
      setActionError(error.message || "Could not create your workspace. Try again.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <Section tone="light" className="py-20">
        <div className="mx-auto flex max-w-md flex-col items-center text-center">
          <Spinner className="h-7 w-7 text-brand" />
          <p className="mt-4 text-sm font-semibold text-paper-muted">Checking your subscription</p>
        </div>
      </Section>
    );
  }

  if (loadError) {
    return (
      <OnboardingGate
        eyebrow="Onboarding"
        title="Could not load your subscription."
        description={loadError}
      >
        <ActionButton
          variant="primaryLight"
          size="lg"
          onClick={() => {
            setLoadError("");
            setLoading(true);
            loadSubscription();
          }}
        >
          Try again
        </ActionButton>
        <LinkButton href="/checkout" variant="secondaryLight" size="lg">
          Go to checkout
        </LinkButton>
      </OnboardingGate>
    );
  }

  if (created?.client_id && created?.secret_key) {
    return (
      <Section tone="light" className="py-12 sm:py-16">
        <div className="mx-auto max-w-3xl">
          <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-8">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-brand-soft text-brand">
                <BouncerMark className="h-6 w-6" />
              </span>
              <div>
                <Eyebrow>Workspace created</Eyebrow>
                <h1 className="mt-2 text-3xl font-black tracking-[-0.035em] text-paper-ink">
                  Save your client credentials.
                </h1>
                <p className="mt-2 text-sm leading-relaxed text-paper-muted">
                  These keys connect your store to Bouncer. Copy them now. The secret key is shown
                  only once, on this screen.
                </p>
              </div>
            </div>

            <div className="mt-6 space-y-4">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                  Client ID
                </p>
                <div className="mt-1.5 flex items-start gap-2 rounded-2xl border border-paper-line bg-paper p-4">
                  <code className="min-w-0 flex-1 break-all font-mono text-sm text-paper-ink">
                    {created.client_id}
                  </code>
                  <CopyButton value={created.client_id} label="Copy ID" />
                </div>
              </div>
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                  Secret key
                </p>
                <div className="mt-1.5 flex items-start gap-2 rounded-2xl border border-amber-300 bg-amber-50 p-4">
                  <code className="min-w-0 flex-1 break-all font-mono text-sm font-semibold text-amber-950">
                    {created.secret_key}
                  </code>
                  <CopyButton value={created.secret_key} label="Copy secret" />
                </div>
                <p className="mt-2 text-sm leading-relaxed text-amber-800">
                  Store this secret on your backend only. Never place it in browser code.
                </p>
              </div>
            </div>

            <div className="mt-5 rounded-2xl border border-paper-line bg-paper px-4 py-3 text-sm text-paper-muted">
              Subscription: <strong className="text-paper-ink">Active</strong>
              {created.subscription?.current_period_end
                ? ` · Renews ${formatDateTime(created.subscription.current_period_end)}`
                : ""}
            </div>

            <div className="mt-7 flex flex-col gap-3 sm:flex-row">
              <LinkButton href="/dashboard" variant="primaryLight" size="lg">
                Open dashboard <ArrowIcon className="h-4 w-4" />
              </LinkButton>
              <LinkButton href="/docs" variant="secondaryLight" size="lg">
                Read quick start
              </LinkButton>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-paper-subtle">
              After you leave this screen, the secret is not shown again. Copy it somewhere safe
              now.
            </p>
          </div>
        </div>
      </Section>
    );
  }

  const subscription = data?.subscription || null;

  if (!subscription) {
    return (
      <OnboardingGate
        eyebrow="Onboarding locked"
        title="Choose a plan and complete checkout first."
        description="Onboarding unlocks after your manual payment proof is approved by an admin."
      >
        <LinkButton href="/pricing" variant="primaryLight" size="lg">
          View plans <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/checkout" variant="secondaryLight" size="lg">
          Go to checkout
        </LinkButton>
      </OnboardingGate>
    );
  }

  const status = subscription.status;
  const plan = subscription.plan || PLAN_BY_ID[subscription.plan_id] || null;
  const planName = plan?.name || subscription.plan_id;
  const checkoutHref = `/checkout?subscription=${encodeURIComponent(subscription.subscription_id)}`;
  const details = subscription.details || {};

  if (subscription.workspace_ready) {
    return (
      <OnboardingGate
        eyebrow="Workspace already created"
        title="Your workspace is ready."
        description={`The workspace for ${details.client_id || subscription.client_id || subscription.account_email} already exists. The secret key was shown once at creation. Sign in to the client dashboard with your client ID and secret key.`}
      >
        <LinkButton href="/dashboard" variant="primaryLight" size="lg">
          Open dashboard <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/docs" variant="secondaryLight" size="lg">
          Read quick start
        </LinkButton>
      </OnboardingGate>
    );
  }

  if (status !== "approved") {
    const lockedCopy =
      status === "pending_review"
        ? "Your payment proof is waiting for admin review. Onboarding unlocks after approval."
        : status === "rejected"
          ? "Your last payment proof was rejected. Upload a new proof in checkout, then wait for approval."
          : "Complete the client details form and upload your payment proof in checkout. Onboarding unlocks after payment approval.";
    return (
      <OnboardingGate
        eyebrow="Onboarding locked"
        title={
          status === "pending_review"
            ? "Payment proof is under review."
            : status === "rejected"
              ? "Payment proof was rejected."
              : "Payment is not approved yet."
        }
        description={lockedCopy}
      >
        <LinkButton href={checkoutHref} variant="primaryLight" size="lg">
          Go to checkout <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/pricing" variant="secondaryLight" size="lg">
          Change plan
        </LinkButton>
      </OnboardingGate>
    );
  }

  return (
    <Section tone="light" className="py-12 sm:py-16">
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_300px] lg:items-start">
        <div>
          <div className="max-w-2xl">
            <Eyebrow>Onboarding</Eyebrow>
            <h1 className="mt-3 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
              Review your details and create your workspace.
            </h1>
            <p className="mt-4 text-base leading-relaxed text-paper-muted">
              Your payment is approved. Check the details below, then click Create workspace. Your
              client ID and secret key appear only after that click.
            </p>
          </div>

          <div className="mt-8 rounded-3xl border border-paper-line bg-paper-raised p-5 shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-8">
            <div className="rounded-2xl border border-brand/25 bg-brand-soft p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-brand">
                  Approved plan
                </p>
                <span className="rounded-full border border-brand/25 bg-paper-raised px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-[0.14em] text-brand">
                  {plan?.tier || "Bouncer plan"}
                </span>
              </div>
              <p className="mt-2 text-lg font-black text-paper-ink">{planName}</p>
              <p className="mt-1 text-sm leading-relaxed text-paper-muted">
                RM{subscription.amount_myr} per month · ≈ USD {subscription.amount_usd_estimate}{" "}
                estimate
              </p>
              <p className="mt-1 text-xs text-paper-subtle">
                Account: {subscription.account_email || user.email}
              </p>
            </div>

            <div className="mt-5 space-y-3">
              <ReviewBlock title="Organization and contact">
                <ReviewRow label="Organization" value={details.organization_name} />
                <ReviewRow label="Client ID" value={details.client_id} />
                <ReviewRow label="Contact name" value={details.contact_name} />
                <ReviewRow label="Phone" value={details.phone} />
                <ReviewRow label="Website" value={details.website} />
              </ReviewBlock>
              <ReviewBlock title="Drop and integration">
                <ReviewRow label="Checkout redirect" value={details.redirect_url} />
                <ReviewRow label="Allowed origins" value={details.allowed_origins} />
                <ReviewRow
                  label="Start time"
                  value={details.start_time ? formatDateTime(details.start_time) : "Manual Go Live"}
                />
                <ReviewRow
                  label="Release rate"
                  value={`${details.process_rate ?? 20} visitors / second`}
                />
                <ReviewRow
                  label="Preauth window"
                  value={`${details.pre_auth_window_hours ?? 48} hours`}
                />
              </ReviewBlock>
            </div>

            <div className="mt-5 flex flex-wrap gap-3">
              <LinkButton href={checkoutHref} variant="secondaryLight" size="sm">
                Edit details in checkout
              </LinkButton>
            </div>

            {actionError ? (
              <PublicNotice tone="error" className="mt-5">
                {actionError}
              </PublicNotice>
            ) : null}

            <PublicNotice tone="warning" title="The secret is shown once" className="mt-5">
              Clicking Create workspace provisions your tenant immediately and returns the secret
              key one time. Copy it before leaving the next screen.
            </PublicNotice>

            <div className="mt-6">
              <ActionButton
                variant="primaryLight"
                size="lg"
                loading={busy}
                disabled={busy}
                onClick={handleCreateWorkspace}
              >
                Create workspace <ArrowIcon className="h-4 w-4" />
              </ActionButton>
            </div>
          </div>
        </div>

        <aside className="space-y-4 lg:sticky lg:top-28">
          <div className="rounded-2xl border border-paper-line bg-paper-raised p-5 shadow-[0_14px_35px_rgba(20,33,49,0.05)]">
            <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
              Approved plan
            </p>
            <p className="mt-1.5 text-lg font-black text-paper-ink">{planName}</p>
            <p className="mt-0.5 text-xs font-semibold text-brand">{plan?.tier || "Bouncer"}</p>
            <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">
              RM{subscription.amount_myr} per month · ≈ USD {subscription.amount_usd_estimate}{" "}
              estimate
            </p>
            <p className="mt-3 text-xs leading-relaxed text-paper-subtle">
              Billing is monthly in MYR. After approval, the workspace is active for 30 days, with a
              3 day grace period before suspension.
            </p>
            <Link
              href={checkoutHref}
              className="mt-4 inline-flex items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
            >
              Review checkout <ArrowIcon className="h-4 w-4" />
            </Link>
          </div>

          <div className="rounded-2xl border border-paper-line bg-paper-raised p-5">
            <p className="text-sm font-bold text-paper-ink">What happens next</p>
            <ul className="mt-3 space-y-2 text-sm leading-relaxed text-paper-muted">
              <li>Bouncer creates your tenant and default drop.</li>
              <li>Your approved plan tiers are attached automatically.</li>
              <li>Your secret key is shown only once.</li>
              <li>Sign in to the dashboard with your client ID and secret.</li>
            </ul>
          </div>
        </aside>
      </div>
    </Section>
  );
}

export default function OnboardingPage() {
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
      <OnboardingGate
        eyebrow="Onboarding"
        title="Sign in to start onboarding."
        description={
          configured
            ? "Onboarding is tied to your Bouncer account. Sign in with Google or an email magic link to continue."
            : "You are in local preview mode. Sign in with the preview account options to test the onboarding screens."
        }
      >
        <LinkButton href="/login?next=%2Fonboarding" variant="primaryLight" size="lg">
          Log in <ArrowIcon className="h-4 w-4" />
        </LinkButton>
        <LinkButton href="/signup?next=%2Fonboarding" variant="secondaryLight" size="lg">
          Create an account
        </LinkButton>
      </OnboardingGate>
    );
  }

  if (!configured || user.preview) {
    return <PreviewOnboarding user={user} />;
  }

  return <RealOnboarding user={user} />;
}
