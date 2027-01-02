import { useEffect, useState } from "react";
import { BouncerMark } from "../components/BouncerLogo";
import {
  ArrowIcon,
  CheckIcon,
  Eyebrow,
  LinkButton,
  Section,
  Spinner,
} from "../components/publicUi";
import { usePublicAuth } from "../utils/publicAuth";
import { setSelectedPlan, useAccountState } from "../utils/saasState";
import { navigate, useLocation } from "../utils/router";
import {
  PLANS,
  PLAN_BY_ID,
  PRICING_COMPARISON,
  PRICING_FAQS,
} from "./content";
import { cx } from "../utils/styles";

function PlanCard({ plan, selected, busy, onChoose }) {
  const highlighted = plan.highlighted;

  return (
    <article
      className={cx(
        "relative flex flex-col rounded-3xl border p-6 transition sm:p-7",
        highlighted
          ? "border-accent/50 bg-canvas-deep text-ink shadow-2xl shadow-brand/20"
          : "border-paper-line bg-paper-raised text-paper-ink shadow-[0_16px_40px_rgba(20,33,49,0.05)]",
        selected && !highlighted ? "ring-2 ring-brand/40" : "",
        selected && highlighted ? "ring-2 ring-accent/60" : ""
      )}
    >
      {highlighted ? (
        <div className="public-grid-dark pointer-events-none absolute inset-0 rounded-3xl" aria-hidden="true" />
      ) : null}
      {selected ? (
        <span
          className={cx(
            "absolute right-5 top-5 inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.14em]",
            highlighted ? "bg-accent text-accent-ink" : "bg-brand text-white"
          )}
        >
          <CheckIcon className="h-3 w-3" /> Selected
        </span>
      ) : null}

      <div className="relative">
        <p
          className={cx(
            "text-[11px] font-bold uppercase tracking-[0.2em]",
            highlighted ? "text-accent" : "text-brand"
          )}
        >
          {plan.tier}
        </p>
        <h3
          className={cx(
            "mt-2 pr-20 text-xl font-black tracking-tight",
            highlighted ? "text-ink" : "text-paper-ink"
          )}
        >
          {plan.name}
        </h3>
        <p
          className={cx(
            "mt-3 min-h-[3.5rem] text-sm leading-relaxed",
            highlighted ? "text-muted" : "text-paper-muted"
          )}
        >
          {plan.summary}
        </p>
      </div>

      <div
        className={cx(
          "relative mt-6 rounded-2xl border p-4",
          highlighted ? "border-line/50 bg-surface/70" : "border-paper-line bg-paper"
        )}
      >
        <p
          className={cx(
            "text-[10px] font-bold uppercase tracking-[0.18em]",
            highlighted ? "text-subtle" : "text-paper-subtle"
          )}
        >
          Monthly price (MYR)
        </p>
        <p
          className={cx(
            "mt-1.5 text-3xl font-black tracking-tight",
            highlighted ? "text-ink" : "text-paper-ink"
          )}
        >
          RM{plan.priceMyr}
          <span className="ml-1 text-sm font-semibold opacity-70">/ month</span>
        </p>
        <p
          className={cx(
            "mt-1 text-xs font-semibold",
            highlighted ? "text-subtle" : "text-paper-subtle"
          )}
        >
          ≈ USD {plan.usdEstimate} estimate per month
        </p>
        <p
          className={cx(
            "mt-1 text-[11px] leading-relaxed",
            highlighted ? "text-subtle" : "text-paper-subtle"
          )}
        >
          Charged in MYR. USD is only a reference estimate.
        </p>
      </div>

      <ul className="relative mt-6 flex-1 space-y-3">
        {plan.features.map((feature) => (
          <li key={feature} className="flex items-start gap-2.5">
            <span
              className={cx(
                "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full",
                highlighted ? "bg-accent/15 text-accent" : "bg-brand-soft text-brand"
              )}
            >
              <CheckIcon className="h-3 w-3" />
            </span>
            <span
              className={cx(
                "text-sm leading-relaxed",
                highlighted ? "text-muted" : "text-paper-muted"
              )}
            >
              {feature}
            </span>
          </li>
        ))}
      </ul>

      <button
        type="button"
        onClick={() => onChoose(plan.id)}
        disabled={busy}
        className={cx(
          "relative mt-7 inline-flex w-full items-center justify-center gap-2 rounded-xl border px-4 py-3 text-sm font-bold transition focus:outline-none focus-visible:ring-2 disabled:cursor-not-allowed disabled:opacity-60",
          highlighted
            ? "border-transparent bg-accent text-accent-ink shadow-lg shadow-black/20 hover:bg-accent-strong focus-visible:ring-accent/60"
            : "border-transparent bg-brand text-white shadow-lg shadow-brand/15 hover:bg-brand-strong focus-visible:ring-brand/40"
        )}
      >
        {busy ? <Spinner className="h-4 w-4" /> : null}
        {selected ? "Continue with this plan" : plan.cta}
        {!busy ? <ArrowIcon className="h-4 w-4" /> : null}
      </button>
    </article>
  );
}

function ComparisonTable() {
  const columns = [
    { key: "tier1", label: "Tier 1", name: "Digital Dam" },
    { key: "tier2", label: "Tier 2", name: "Bot Shield" },
    { key: "tier3", label: "Tier 3", name: "Fair Drop" },
  ];

  return (
    <div className="overflow-hidden rounded-2xl border border-paper-line bg-paper-raised shadow-[0_16px_40px_rgba(20,33,49,0.05)]">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] border-collapse text-left">
          <thead>
            <tr className="border-b border-paper-line bg-paper">
              <th className="px-5 py-4 text-[11px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                Feature
              </th>
              {columns.map((column) => (
                <th key={column.key} className="px-5 py-4 text-center">
                  <span className="block text-[10px] font-bold uppercase tracking-[0.16em] text-brand">
                    {column.label}
                  </span>
                  <span className="mt-0.5 block text-sm font-bold text-paper-ink">
                    {column.name}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {PRICING_COMPARISON.map((row, index) => (
              <tr
                key={row.feature}
                className={cx(
                  "border-b border-paper-line/70 last:border-b-0",
                  index % 2 === 1 ? "bg-paper/40" : "bg-paper-raised"
                )}
              >
                <td className="px-5 py-3.5 text-sm font-medium text-paper-ink">{row.feature}</td>
                {columns.map((column) => (
                  <td key={column.key} className="px-5 py-3.5 text-center">
                    {row[column.key] ? (
                      <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-brand-soft text-brand">
                        <CheckIcon className="h-3.5 w-3.5" />
                        <span className="sr-only">Included</span>
                      </span>
                    ) : (
                      <span className="text-xs font-semibold text-paper-subtle">No</span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export default function PricingPage() {
  const location = useLocation();
  const { user, loading } = usePublicAuth();
  const accountState = useAccountState(user);
  const [busyPlan, setBusyPlan] = useState("");

  useEffect(() => {
    if (loading || !user) return;
    const params = new URLSearchParams(location.search);
    const requestedPlan = params.get("plan");
    if (requestedPlan && PLAN_BY_ID[requestedPlan] && requestedPlan !== accountState.planId) {
      setSelectedPlan(user, requestedPlan);
    }
  }, [loading, user, location.search, accountState.planId]);

  const queryPlan = new URLSearchParams(location.search).get("plan");
  const selectedPlanId = PLAN_BY_ID[queryPlan] ? queryPlan : accountState.planId;

  const choosePlan = (planId) => {
    if (!user) {
      setBusyPlan(planId);
      navigate(`/signup?plan=${encodeURIComponent(planId)}&next=${encodeURIComponent(`/pricing?plan=${planId}`)}`);
      return;
    }
    setBusyPlan(planId);
    setSelectedPlan(user, planId);
    navigate("/checkout");
  };

  return (
    <>
      <section className="relative overflow-hidden bg-canvas-deep text-ink">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto w-full max-w-6xl px-5 py-20 sm:px-8 sm:py-24 lg:py-28">
          <div className="max-w-3xl bouncer-fade-up">
            <Eyebrow tone="dark">Pricing</Eyebrow>
            <h1 className="mt-4 text-4xl font-black leading-[1.05] tracking-[-0.045em] text-ink sm:text-5xl lg:text-[3.6rem]">
              Public pricing.{" "}
              <span className="text-accent">Choose your layers when you are ready.</span>
            </h1>
            <p className="mt-6 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
              Simple monthly plans in Malaysian Ringgit. US dollar amounts are small estimates for
              reference only. Pay by DuitNow QR or bank transfer, upload your receipt, and get
              access once our team approves it.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-2.5 text-sm text-muted">
              <span className="inline-flex items-center gap-2">
                <CheckIcon className="h-4 w-4 text-live" /> No account needed to browse
              </span>
              <span className="inline-flex items-center gap-2">
                <CheckIcon className="h-4 w-4 text-live" /> Tiers work alone or together
              </span>
              <span className="inline-flex items-center gap-2">
                <CheckIcon className="h-4 w-4 text-live" /> Monthly billing in MYR
              </span>
            </div>
          </div>
        </div>
      </section>

      <Section tone="light" className="pt-14 sm:pt-16 lg:pt-20">
        <div className="mb-8 flex flex-col gap-4 rounded-2xl border border-brand/25 bg-brand-soft px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-bold text-paper-ink">
              Monthly plans in MYR with manual payment review.
            </p>
            <p className="mt-1 text-sm leading-relaxed text-paper-muted">
              After choosing a plan, sign in to enter your organization and drop details. Payments
              are made by DuitNow QR or bank transfer, and the workspace opens once your proof is
              approved.
            </p>
          </div>
          {user ? (
            <span className="shrink-0 text-xs font-semibold text-brand">
              Signed in as {user.email}
            </span>
          ) : (
            <LinkButton href="/signup" variant="secondaryLight" size="sm" className="shrink-0">
              Create account
            </LinkButton>
          )}
        </div>

        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-4">
          {PLANS.map((plan) => (
            <PlanCard
              key={plan.id}
              plan={plan}
              selected={selectedPlanId === plan.id}
              busy={busyPlan === plan.id}
              onChoose={choosePlan}
            />
          ))}
        </div>

        {selectedPlanId && user ? (
          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-paper-line bg-paper-raised px-5 py-4">
            <p className="text-sm text-paper-muted">
              Selected plan: <strong className="text-paper-ink">{PLAN_BY_ID[selectedPlanId].name}</strong>
            </p>
            <LinkButton
              href={
                user?.preview && accountState.paymentStatus === "paid" ? "/onboarding" : "/checkout"
              }
              variant="primaryLight"
              size="sm"
            >
              {user?.preview && accountState.paymentStatus === "paid"
                ? "Continue to onboarding"
                : "Continue to checkout"}
            </LinkButton>
          </div>
        ) : null}
      </Section>

      <Section tone="white" className="border-t border-paper-line/70">
        <div className="max-w-2xl">
          <Eyebrow>Compare tiers</Eyebrow>
          <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
            See exactly what each layer adds.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-paper-muted">
            Complete Protection includes everything in all three columns.
          </p>
        </div>
        <div className="mt-9">
          <ComparisonTable />
        </div>
      </Section>

      <Section tone="light" className="border-t border-paper-line/70">
        <div className="grid gap-10 lg:grid-cols-[0.75fr_1.25fr] lg:items-start">
          <div>
            <Eyebrow>Common questions</Eyebrow>
            <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
              Good to know before you choose.
            </h2>
            <p className="mt-4 text-base leading-relaxed text-paper-muted">
              Still unsure which layer fits your drop? Send a note from the contact page and
              describe the traffic moment.
            </p>
            <LinkButton href="/contact" variant="secondaryLight" className="mt-6">
              Contact Bouncer
            </LinkButton>
          </div>

          <div className="space-y-3">
            {PRICING_FAQS.map((faq, index) => (
              <details
                key={faq.question}
                open={index === 0}
                className="group rounded-2xl border border-paper-line bg-paper-raised px-5 py-4 open:shadow-[0_16px_35px_rgba(20,33,49,0.06)]"
              >
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-left text-[15px] font-bold text-paper-ink marker:hidden [&::-webkit-details-marker]:hidden">
                  {faq.question}
                  <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand-soft text-brand transition group-open:rotate-45">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2.2"
                      strokeLinecap="round"
                      className="h-4 w-4"
                      aria-hidden="true"
                    >
                      <path d="M12 5v14M5 12h14" />
                    </svg>
                  </span>
                </summary>
                <p className="mt-3 max-w-2xl text-sm leading-relaxed text-paper-muted">{faq.answer}</p>
              </details>
            ))}
          </div>
        </div>
      </Section>

      <section className="relative overflow-hidden bg-canvas-deep py-20 text-ink sm:py-24">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 text-center sm:px-8">
          <BouncerMark className="h-11 w-11 text-accent" />
          <h2 className="mt-5 text-3xl font-black tracking-[-0.04em] text-ink sm:text-4xl">
            Pick a plan and start checkout.
          </h2>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-muted">
            Create an account with Google or an email magic link, choose your first layer of
            protection, and submit your payment proof.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <LinkButton href="/signup" variant="primaryDark" size="lg">
              Get started <ArrowIcon className="h-4 w-4" />
            </LinkButton>
            <LinkButton href="/products" variant="secondaryDark" size="lg">
              Explore products
            </LinkButton>
          </div>
        </div>
      </section>
    </>
  );
}
