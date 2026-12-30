import { useEffect, useState } from "react";
import { BouncerMark } from "../components/BouncerLogo";
import {
  ActionButton,
  ArrowIcon,
  CheckIcon,
  CheckList,
  Eyebrow,
  LinkButton,
  PublicNotice,
  Section,
  Spinner,
} from "../components/publicUi";
import { useAccountState } from "../utils/saasState";
import { formatDateTime } from "../utils/format";
import { usePublicAuth } from "../utils/publicAuth";
import { Link, navigate } from "../utils/router";
import {
  approvePreviewPayment,
  getAccountState,
} from "../utils/saasState";
import { cx } from "../utils/styles";
import { PLAN_BY_ID } from "./content";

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

function StatusTimeline({ planSelected, paid, onboardingComplete }) {
  const steps = [
    { label: "Account created", done: true },
    { label: "Plan selected", done: planSelected },
    { label: "Payment approved", done: paid },
    { label: "Onboarding", done: onboardingComplete },
  ];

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

export default function CheckoutPage() {
  const { user, loading } = usePublicAuth();
  const accountState = useAccountState(user);
  const [checkMessage, setCheckMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const plan = accountState.planId ? PLAN_BY_ID[accountState.planId] : null;
  const paid = accountState.paymentStatus === "paid";

  useEffect(() => {
    if (loading || !user) return undefined;
    if (paid && !accountState.onboardingComplete) {
      const timer = setTimeout(() => navigate("/onboarding", { replace: true }), 900);
      return () => clearTimeout(timer);
    }
    return undefined;
  }, [loading, user, paid, accountState.onboardingComplete]);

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
        eyebrow="Checkout preview"
        title="Sign in to continue to checkout."
        description="Your plan and payment status are tied to your Bouncer account. Sign in with Google or an email magic link to continue."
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

  if (!plan) {
    return (
      <CheckoutGate
        eyebrow="Checkout preview"
        title="Choose a plan before checkout."
        description="Pick the layer that fits your drop, then return here to review payment status and unlock onboarding."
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
      "Payment is still pending. No real payment is collected in this preview, so use the preview approval below to unlock onboarding."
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
          Real payment collection is coming soon. This preview shows the full purchase flow
          and keeps onboarding locked until a payment is approved.
        </p>
      </div>

      <div className="mt-10 grid gap-6 lg:grid-cols-[1fr_0.95fr] lg:items-start">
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
                Monthly price
              </p>
              {plan.price == null ? (
                <p className="mt-1 text-base font-black text-paper-ink">Coming soon</p>
              ) : (
                <p className="mt-1 text-2xl font-black text-paper-ink">
                  ${plan.price}
                  <span className="ml-1 text-xs font-semibold text-paper-muted">/ month</span>
                </p>
              )}
            </div>
          </div>

          <div className="mt-6 border-t border-paper-line pt-6">
            <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
              Included in this plan
            </p>
            <CheckList items={plan.features} className="mt-4" />
          </div>

          <div className="mt-6 border-t border-paper-line pt-5">
            <Link
              href={`/pricing?plan=${encodeURIComponent(plan.id)}`}
              className="inline-flex items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
            >
              Compare or change plan <ArrowIcon className="h-4 w-4" />
            </Link>
            <p className="mt-1.5 text-xs leading-relaxed text-paper-subtle">
              Changing to a different plan resets payment approval until the new plan is approved.
            </p>
          </div>
        </div>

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
              {paid ? "Paid" : "Payment pending"}
            </span>
            <span className="text-xs font-semibold text-paper-muted">{user.email}</span>
          </div>

          <h2 className="mt-4 text-2xl font-black tracking-[-0.03em] text-paper-ink">
            {paid ? "Payment confirmed." : "Payment is still pending."}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-paper-muted">
            {paid
              ? accountState.onboardingComplete
                ? "Your workspace setup is already complete. You can return to onboarding or open the client dashboard."
                : "Your payment is approved in this preview. Onboarding is now unlocked, and this page will continue in a moment."
              : "Onboarding stays locked until payment is approved. Complete the preview approval below to continue."}
          </p>

          <StatusTimeline
            planSelected={Boolean(plan)}
            paid={paid}
            onboardingComplete={accountState.onboardingComplete}
          />

          {paid ? (
            <PublicNotice tone="success" title="Preview payment approved" className="mt-5">
              Recorded on {formatDateTime(accountState.paymentApprovedAt)}. No real charge was made.
            </PublicNotice>
          ) : (
            <PublicNotice tone="warning" title="Preview payment only" className="mt-5">
              Real payment collection is not connected yet. No money is charged here. Use the
              preview approval to unlock onboarding and test the rest of the screen flow.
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
                Simulate successful payment <ArrowIcon className="h-4 w-4" />
              </ActionButton>
              <ActionButton
                variant="secondaryLight"
                size="lg"
                className="w-full"
                onClick={handleCheckStatus}
              >
                Check payment status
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
