import { BouncerMark } from "../components/BouncerLogo";
import {
  ArrowIcon,
  CheckIcon,
  Eyebrow,
  LinkButton,
  Section,
  TierGlyph,
} from "../components/publicUi";
import { Link } from "../utils/router";
import {
  HOW_IT_WORKS,
  SCENARIO_GROUPS,
  TIERS,
  BRAND,
} from "./content";
import { cx } from "../utils/styles";

const HERO_DOTS = [
  "bg-accent",
  "bg-accent/70",
  "bg-accent/40",
  "bg-accent/80",
  "bg-live",
  "bg-accent/60",
  "bg-accent/35",
  "bg-accent/75",
  "bg-accent/50",
  "bg-live",
  "bg-accent/65",
  "bg-accent/40",
  "bg-accent/80",
  "bg-accent/45",
  "bg-accent/70",
  "bg-live",
  "bg-accent/55",
  "bg-accent/35",
  "bg-accent/75",
  "bg-accent/50",
  "bg-accent/65",
  "bg-live",
  "bg-accent/40",
  "bg-accent/70",
];

function FlowPreview() {
  return (
    <div className="relative mx-auto w-full max-w-xl bouncer-fade-up">
      <div
        aria-hidden="true"
        className="absolute -inset-8 rounded-[2.5rem] bg-accent/10 blur-3xl"
      />
      <div className="relative rounded-[1.75rem] border border-line-strong/35 bg-surface/85 p-5 shadow-2xl shadow-black/50 backdrop-blur sm:p-6">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent/30 bg-accent/10 text-accent">
              <BouncerMark className="h-5 w-5" />
            </span>
            <div>
              <p className="text-xs font-bold text-ink">Bouncer gate</p>
              <p className="text-[11px] text-subtle">Concert drop in progress</p>
            </div>
          </div>
          <span className="inline-flex items-center gap-2 rounded-full border border-live/35 bg-live/10 px-3 py-1 text-[10px] font-bold uppercase tracking-[0.18em] text-live">
            <span className="h-1.5 w-1.5 rounded-full bg-live bouncer-pulse" />
            Live
          </span>
        </div>

        <div className="mt-5 grid grid-cols-3 gap-2.5">
          {[
            { label: "In line", value: "12,480", tone: "text-accent" },
            { label: "Bots blocked", value: "864", tone: "text-info" },
            { label: "Released", value: "25 / sec", tone: "text-live" },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded-xl border border-line/45 bg-canvas-deep/65 px-3 py-3"
            >
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-subtle">
                {stat.label}
              </p>
              <p className={cx("mt-1.5 text-base font-black tabular-nums sm:text-lg", stat.tone)}>
                {stat.value}
              </p>
            </div>
          ))}
        </div>

        <div className="mt-5 rounded-2xl border border-line/45 bg-canvas-deep/75 p-4">
          <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-[0.16em] text-subtle">
            <span>Visitor queue</span>
            <span>Fair order</span>
          </div>
          <div className="mt-3.5 grid grid-cols-8 gap-2">
            {HERO_DOTS.map((tone, index) => (
              <span
                key={index}
                className={cx(
                  "h-5 rounded-full",
                  tone,
                  index === 4 || index === 9 || index === 15 || index === 21 ? "ring-2 ring-live/25" : ""
                )}
              />
            ))}
          </div>
          <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-surface-raised">
            <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-accent/50 via-accent to-live bouncer-shimmer" />
          </div>
        </div>

        <div className="mt-4 flex items-center gap-3">
          <div className="flex flex-1 items-center gap-3 rounded-2xl border border-accent/30 bg-accent/10 px-4 py-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent text-accent-ink">
              <TierGlyph tierId="tier1_queue" className="h-5 w-5" />
            </span>
            <div className="min-w-0">
              <p className="text-xs font-bold text-ink">Checkout release is steady</p>
              <p className="truncate text-[11px] text-muted">Your store stays fast and online.</p>
            </div>
          </div>
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-live/35 bg-live/10 text-live">
            <CheckIcon className="h-5 w-5" />
          </span>
        </div>
      </div>

      <div className="absolute -bottom-4 -left-3 hidden items-center gap-2 rounded-xl border border-line-strong/35 bg-canvas-deep/95 px-3.5 py-2.5 shadow-xl shadow-black/40 sm:flex bouncer-float">
        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-live/15 text-live">
          <CheckIcon className="h-3 w-3" />
        </span>
        <span className="text-[11px] font-semibold text-muted">Real buyers move first</span>
      </div>
    </div>
  );
}

function DefinedSection() {
  const steps = [
    {
      number: "01",
      title: "Visitors arrive",
      body: "A link, a campaign, or a drop sends a crowd to your store.",
    },
    {
      number: "02",
      title: "Bouncer organizes the crowd",
      body: "Real visitors wait in a fair line or holding pool. Scripts are filtered out.",
    },
    {
      number: "03",
      title: "Checkout stays calm",
      body: "Cleared visitors head to checkout at a speed your site can handle.",
    },
  ];

  return (
    <Section tone="light">
      <div className="public-grid-light pointer-events-none absolute inset-0" aria-hidden="true" />
      <div className="mx-auto max-w-3xl text-center">
        <Eyebrow>What is Bouncer</Eyebrow>
        <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl lg:text-[2.75rem] lg:leading-[1.1]">
          A digital dam for your checkout.
        </h2>
        <p className="mt-5 text-base leading-relaxed text-paper-muted sm:text-lg">
          {BRAND.description} Think of it as a calm, fair line in front of your busiest page.
          Your store only sees the visitors it can safely handle.
        </p>
      </div>

      <div className="mt-14 grid gap-5 lg:grid-cols-3">
        {steps.map((step, index) => (
          <div
            key={step.number}
            className="relative rounded-2xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)]"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-brand-soft text-sm font-black text-brand">
                {step.number}
              </span>
              {index < steps.length - 1 ? (
                <ArrowIcon className="hidden h-5 w-5 text-paper-subtle lg:block" />
              ) : (
                <CheckIcon className="h-5 w-5 text-brand" />
              )}
            </div>
            <h3 className="mt-5 text-lg font-bold tracking-tight text-paper-ink">{step.title}</h3>
            <p className="mt-2.5 text-[15px] leading-relaxed text-paper-muted">{step.body}</p>
          </div>
        ))}
      </div>

      <div className="mt-8 flex flex-wrap items-center justify-center gap-x-8 gap-y-3 text-sm font-semibold text-paper-muted">
        <span className="inline-flex items-center gap-2">
          <CheckIcon className="h-4 w-4 text-brand" /> Fair order
        </span>
        <span className="inline-flex items-center gap-2">
          <CheckIcon className="h-4 w-4 text-brand" /> Bot filtering
        </span>
        <span className="inline-flex items-center gap-2">
          <CheckIcon className="h-4 w-4 text-brand" /> Controlled release
        </span>
        <span className="inline-flex items-center gap-2">
          <CheckIcon className="h-4 w-4 text-brand" /> Live drop metrics
        </span>
      </div>
    </Section>
  );
}

function ScenarioGroup({ group, index }) {
  return (
    <div className={index > 0 ? "mt-20" : ""}>
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <span
            className={cx(
              "inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-[0.16em]",
              group.id === "planned"
                ? "border-brand/25 bg-brand-soft text-brand"
                : "border-paper-line bg-paper text-paper-muted"
            )}
          >
            <span
              className={cx(
                "h-1.5 w-1.5 rounded-full",
                group.id === "planned" ? "bg-brand" : "bg-paper-subtle"
              )}
            />
            {group.label}
          </span>
          <h3 className="mt-4 text-2xl font-black tracking-[-0.03em] text-paper-ink sm:text-3xl">
            {group.title}
          </h3>
          <p className="mt-3 text-[15px] leading-relaxed text-paper-muted sm:text-base">
            {group.description}
          </p>
        </div>
        <p className="shrink-0 font-mono text-xs uppercase tracking-[0.18em] text-paper-subtle">
          {String(index + 1).padStart(2, "0")} / {group.items.length} examples
        </p>
      </div>

      <div className="mt-8 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {group.items.map((item, itemIndex) => (
          <article
            key={item.title}
            className={cx(
              "group rounded-2xl border border-paper-line bg-paper-raised p-5 shadow-[0_14px_35px_rgba(20,33,49,0.05)] transition hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-[0_18px_40px_rgba(47,111,158,0.12)]",
              itemIndex === 0 ? "lg:col-span-2" : ""
            )}
          >
            <div className="flex items-center justify-between gap-3">
              <span className="rounded-full bg-paper px-2.5 py-1 text-[10px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                {item.tag}
              </span>
              <span className="h-1.5 w-1.5 rounded-full bg-brand/40 transition group-hover:bg-brand" />
            </div>
            <h4 className="mt-3.5 text-lg font-bold tracking-tight text-paper-ink">{item.title}</h4>
            <p className="mt-2 text-sm leading-relaxed text-paper-muted">{item.body}</p>
          </article>
        ))}
      </div>
    </div>
  );
}

function ScenariosSection() {
  return (
    <Section tone="light">
      <div className="max-w-3xl">
        <Eyebrow>Real world moments</Eyebrow>
        <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
          Planned or unexpected, traffic spikes all need the same thing.
        </h2>
        <p className="mt-4 text-base leading-relaxed text-paper-muted sm:text-lg">
          A steady way in. Here are moments where Bouncer keeps the doors open and the line fair.
        </p>
      </div>
      <div className="mt-12">
        {SCENARIO_GROUPS.map((group, index) => (
          <ScenarioGroup key={group.id} group={group} index={index} />
        ))}
      </div>
    </Section>
  );
}

function HowItWorksSection() {
  return (
    <Section id="how-it-works" tone="dark" className="bg-canvas text-ink">
      <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
      <div className="public-hero-glow pointer-events-none absolute inset-0 opacity-80" aria-hidden="true" />
      <div className="relative grid gap-10 lg:grid-cols-[0.82fr_1.18fr] lg:items-start">
        <div>
          <Eyebrow tone="dark">How it works</Eyebrow>
          <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-ink sm:text-4xl lg:text-[2.75rem] lg:leading-[1.08]">
            Three simple moves between a crowd and checkout.
          </h2>
          <p className="mt-5 max-w-md text-base leading-relaxed text-muted">
            Bouncer sits in front of your store. It does not change how your checkout works. It
            only controls how many people reach it at once.
          </p>
          <div className="mt-8 rounded-2xl border border-line-strong/30 bg-surface/60 p-5">
            <p className="flex items-center gap-2 text-sm font-bold text-ink">
              <span className="h-2 w-2 rounded-full bg-live" />
              Your store sees a steady stream.
            </p>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              No sudden wall of traffic. No overloaded database. No error page for real buyers.
            </p>
          </div>
        </div>

        <ol className="space-y-4">
          {HOW_IT_WORKS.map((item, index) => (
            <li
              key={item.step}
              className="flex gap-5 rounded-2xl border border-line/50 bg-surface/80 p-5 shadow-xl shadow-black/20 sm:p-6"
            >
              <div className="flex flex-col items-center">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-accent/35 bg-accent/10 text-sm font-black text-accent">
                  {item.step}
                </span>
                {index < HOW_IT_WORKS.length - 1 ? (
                  <span className="mt-3 hidden w-px flex-1 bg-gradient-to-b from-accent/40 to-transparent sm:block" />
                ) : null}
              </div>
              <div>
                <h3 className="text-lg font-bold tracking-tight text-ink sm:text-xl">{item.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-muted">{item.body}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </Section>
  );
}

const TIER_CARD_ACCENTS = {
  accent: "border-accent/35 bg-accent/10 text-accent",
  info: "border-info/35 bg-info/10 text-info",
  live: "border-live/35 bg-live/10 text-live",
};

function TiersOverviewSection() {
  return (
    <Section tone="light">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <Eyebrow>Three layers of protection</Eyebrow>
          <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
            Start with one layer. Add more when the drop demands it.
          </h2>
        </div>
        <Link
          href="/products"
          className="inline-flex shrink-0 items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
        >
          Compare every tier <ArrowIcon className="h-4 w-4" />
        </Link>
      </div>

      <div className="mt-10 grid gap-5 lg:grid-cols-3">
        {TIERS.map((tier) => (
          <article
            key={tier.id}
            className="flex flex-col rounded-2xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)]"
          >
            <div className="flex items-center justify-between">
              <span
                className={cx(
                  "flex h-12 w-12 items-center justify-center rounded-2xl border",
                  TIER_CARD_ACCENTS[tier.accent]
                )}
              >
                <TierGlyph tierId={tier.id} className="h-6 w-6" />
              </span>
              <span className="font-mono text-xs font-bold uppercase tracking-[0.16em] text-paper-subtle">
                {tier.tierLabel} / {tier.number}
              </span>
            </div>
            <h3 className="mt-5 text-xl font-black tracking-tight text-paper-ink">{tier.name}</h3>
            <p className="mt-1.5 text-sm font-semibold text-brand">{tier.short}</p>
            <p className="mt-3 text-[15px] leading-relaxed text-paper-muted">{tier.summary}</p>
            <ul className="mt-5 space-y-2.5">
              {tier.features.slice(0, 3).map((feature) => (
                <li key={feature} className="flex items-start gap-2.5 text-sm text-paper-muted">
                  <CheckIcon className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
                  {feature}
                </li>
              ))}
            </ul>
            <Link
              href={`/products#${tier.id}`}
              className="mt-auto inline-flex items-center gap-2 pt-6 text-sm font-bold text-brand transition hover:text-brand-strong"
            >
              Explore {tier.name} <ArrowIcon className="h-4 w-4" />
            </Link>
          </article>
        ))}
      </div>
    </Section>
  );
}

function FinalCallToAction() {
  return (
    <section className="relative overflow-hidden bg-canvas-deep py-20 text-ink sm:py-24">
      <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
      <div
        aria-hidden="true"
        className="absolute left-1/2 top-0 h-72 w-[46rem] -translate-x-1/2 rounded-full bg-accent/15 blur-3xl"
      />
      <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 text-center sm:px-8">
        <BouncerMark className="h-12 w-12 text-accent" />
        <h2 className="mt-6 text-3xl font-black tracking-[-0.04em] text-ink sm:text-4xl lg:text-5xl">
          Ready to protect your next drop?
        </h2>
        <p className="mt-4 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
          See the plans, pick the layers you need, and keep your checkout online when the crowd
          arrives.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <LinkButton href="/pricing" variant="primaryDark" size="lg">
            View pricing <ArrowIcon className="h-4 w-4" />
          </LinkButton>
          <LinkButton href="/signup" variant="secondaryDark" size="lg">
            Create an account
          </LinkButton>
        </div>
      </div>
    </section>
  );
}

export default function LandingPage() {
  return (
    <>
      <section className="relative overflow-hidden bg-canvas-deep text-ink">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto grid w-full max-w-6xl items-center gap-14 px-5 pb-20 pt-16 sm:px-8 sm:pb-24 sm:pt-20 lg:grid-cols-[1.05fr_0.95fr] lg:gap-12 lg:pb-28 lg:pt-24">
          <div className="bouncer-fade-up">
            <span className="inline-flex items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-[0.2em] text-accent">
              <span className="h-1.5 w-1.5 rounded-full bg-live bouncer-pulse" />
              {BRAND.tagline}
            </span>
            <h1 className="mt-6 max-w-2xl text-4xl font-black leading-[1.04] tracking-[-0.045em] text-ink sm:text-5xl lg:text-[4rem]">
              Keep checkout open when{" "}
              <span className="text-accent">everyone arrives at once.</span>
            </h1>
            <p className="mt-6 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
              Bouncer holds visitors in a fair queue, blocks automated traffic, and releases real
              buyers at a safe speed. Your store stays fast while the whole crowd gets a fair
              chance.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <a
                href="#how-it-works"
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-transparent bg-accent px-6 py-3 text-sm font-bold text-accent-ink shadow-lg shadow-black/20 transition hover:bg-accent-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
              >
                See how it works <ArrowIcon className="h-4 w-4" />
              </a>
              <LinkButton href="/pricing" variant="secondaryDark" size="lg">
                View pricing
              </LinkButton>
            </div>
            <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2.5 text-sm text-muted">
              {["Fair order", "Bot filtering", "Metered release"].map((item) => (
                <span key={item} className="inline-flex items-center gap-2">
                  <CheckIcon className="h-4 w-4 text-live" />
                  {item}
                </span>
              ))}
            </div>
          </div>

          <FlowPreview />
        </div>
        <div className="relative border-t border-line/35 bg-canvas-deep/70">
          <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-4 text-[11px] font-semibold uppercase tracking-[0.18em] text-subtle sm:px-8">
            <span>Queue protection for high demand moments</span>
            <span className="inline-flex items-center gap-2 text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-live" />
              Three modular tiers
            </span>
          </div>
        </div>
      </section>

      <DefinedSection />
      <ScenariosSection />
      <HowItWorksSection />
      <TiersOverviewSection />
      <FinalCallToAction />
    </>
  );
}
