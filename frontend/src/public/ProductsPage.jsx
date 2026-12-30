import { useEffect } from "react";
import { BouncerMark } from "../components/BouncerLogo";
import {
  ArrowIcon,
  CheckIcon,
  CheckList,
  Eyebrow,
  LinkButton,
  Section,
  TierGlyph,
} from "../components/publicUi";
import { Link } from "../utils/router";
import { TIERS, TIER_COMBINATIONS } from "./content";
import { cx } from "../utils/styles";

const TIER_ACCENTS = {
  accent: {
    text: "text-accent",
    border: "border-accent/35",
    soft: "bg-accent/10",
    solid: "bg-accent text-accent-ink",
  },
  info: {
    text: "text-info",
    border: "border-info/35",
    soft: "bg-info/10",
    solid: "bg-info text-[#10262b]",
  },
  live: {
    text: "text-live",
    border: "border-live/35",
    soft: "bg-live/10",
    solid: "bg-live text-live-ink",
  },
};

function TierCardVisual({ tier }) {
  const accent = TIER_ACCENTS[tier.accent] || TIER_ACCENTS.accent;

  return (
    <div className="relative overflow-hidden rounded-3xl border border-line-strong/25 bg-canvas-deep p-7 text-ink shadow-2xl shadow-black/25 sm:p-8">
      <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
      <div
        aria-hidden="true"
        className={cx(
          "absolute -right-14 -top-14 h-48 w-48 rounded-full blur-3xl",
          tier.accent === "live" ? "bg-live/15" : tier.accent === "info" ? "bg-info/15" : "bg-accent/15"
        )}
      />
      <div className="relative flex items-center justify-between">
        <span
          className={cx(
            "inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-[0.18em]",
            accent.border,
            accent.soft,
            accent.text
          )}
        >
          <TierGlyph tierId={tier.id} className="h-4 w-4" />
          {tier.tierLabel}
        </span>
        <span className="font-mono text-4xl font-black tracking-tight text-white/10 sm:text-5xl">
          {tier.number}
        </span>
      </div>

      <h3 className="relative mt-8 text-3xl font-black tracking-[-0.035em] text-ink sm:text-4xl">
        {tier.name}
      </h3>
      <p className="relative mt-2 text-sm font-semibold text-muted">{tier.short}</p>
      <p className="relative mt-5 text-base leading-relaxed text-muted">{tier.summary}</p>

      <div className="relative mt-8 rounded-2xl border border-line/50 bg-surface/70 p-5">
        <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-subtle">
          Example moment
        </p>
        <p className={cx("mt-2 text-sm font-bold", accent.text)}>{tier.scenario.title}</p>
        <p className="mt-2 text-sm leading-relaxed text-muted">{tier.scenario.body}</p>
      </div>

      <div className="relative mt-5 flex items-start gap-3">
        <span
          className={cx(
            "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl",
            accent.soft,
            accent.text
          )}
        >
          <CheckIcon className="h-4 w-4" />
        </span>
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-subtle">Best for</p>
          <p className="mt-1 text-sm leading-relaxed text-muted">{tier.bestFor}</p>
        </div>
      </div>
    </div>
  );
}

function TierDetailSection({ tier, index }) {
  const accent = TIER_ACCENTS[tier.accent] || TIER_ACCENTS.accent;

  return (
    <Section
      id={tier.id}
      tone={index % 2 === 0 ? "light" : "white"}
      className="border-t border-paper-line/70"
    >
      <div className="grid gap-10 lg:grid-cols-[1.02fr_0.98fr] lg:items-center lg:gap-14">
        <div className={cx(index % 2 === 1 ? "lg:order-2" : "")}>
          <Eyebrow>
            {tier.tierLabel} / {tier.name}
          </Eyebrow>
          <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
            {tier.short}
          </h2>
          <p className="mt-5 text-base leading-relaxed text-paper-muted sm:text-lg">
            {tier.summary}
          </p>

          <div className="mt-8 grid gap-4 sm:grid-cols-2">
            <div className="rounded-2xl border border-paper-line bg-paper-raised p-5">
              <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-paper-subtle">
                The problem
              </p>
              <p className="mt-2.5 text-sm leading-relaxed text-paper-muted">{tier.problem}</p>
            </div>
            <div className={cx("rounded-2xl border p-5", accent.border, "bg-paper-raised")}>
              <p className={cx("text-[10px] font-bold uppercase tracking-[0.2em]", accent.text)}>
                What Bouncer does
              </p>
              <p className="mt-2.5 text-sm leading-relaxed text-paper-muted">{tier.solution}</p>
            </div>
          </div>

          <div className="mt-8">
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-paper-subtle">
              What is included
            </p>
            <CheckList items={tier.features} className="mt-4" />
          </div>

          <div className="mt-8 rounded-2xl border border-paper-line bg-paper-raised p-5">
            <p className="text-[10px] font-bold uppercase tracking-[0.2em] text-paper-subtle">
              What you add to your store
            </p>
            <p className="mt-2 text-sm leading-relaxed text-paper-muted">{tier.integration}</p>
          </div>
        </div>

        <div className={cx(index % 2 === 1 ? "lg:order-1" : "")}>
          <TierCardVisual tier={tier} />
        </div>
      </div>
    </Section>
  );
}

function CombinationGuide() {
  return (
    <Section tone="light" className="border-t border-paper-line/70">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <Eyebrow>Which tier should I choose</Eyebrow>
          <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
            Match the layers to the moment.
          </h2>
          <p className="mt-4 text-base leading-relaxed text-paper-muted">
            Tiers are modular. Start with the problem that hurts most today, then add layers as
            your drops get bigger.
          </p>
        </div>
        <Link
          href="/pricing"
          className="inline-flex shrink-0 items-center gap-2 text-sm font-bold text-brand transition hover:text-brand-strong"
        >
          See pricing <ArrowIcon className="h-4 w-4" />
        </Link>
      </div>

      <div className="mt-10 grid gap-4 md:grid-cols-2">
        {TIER_COMBINATIONS.map((item) => (
          <article
            key={item.name}
            className="flex flex-col rounded-2xl border border-paper-line bg-paper-raised p-6 shadow-[0_16px_40px_rgba(20,33,49,0.05)]"
          >
            <div className="flex items-start justify-between gap-4">
              <h3 className="text-lg font-bold tracking-tight text-paper-ink">{item.name}</h3>
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand">
                <TierGlyph
                  tierId={
                    item.planId === "tier2"
                      ? "tier2_waf"
                      : item.planId === "complete"
                        ? "tier3_lottery"
                        : "tier1_queue"
                  }
                  className="h-4 w-4"
                />
              </span>
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-paper-muted">{item.description}</p>
            <Link
              href={`/pricing?plan=${encodeURIComponent(item.planId)}`}
              className="mt-auto inline-flex items-center gap-2 pt-5 text-sm font-bold text-brand transition hover:text-brand-strong"
            >
              Choose this plan <ArrowIcon className="h-4 w-4" />
            </Link>
          </article>
        ))}
      </div>
    </Section>
  );
}

export default function ProductsPage() {
  useEffect(() => {
    const id = window.location.hash.replace(/^#/, "");
    if (!id) return undefined;
    const timer = setTimeout(() => {
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 60);
    return () => clearTimeout(timer);
  }, []);

  return (
    <>
      <section className="relative overflow-hidden bg-canvas-deep text-ink">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto w-full max-w-6xl px-5 py-20 sm:px-8 sm:py-24 lg:py-28">
          <div className="max-w-3xl bouncer-fade-up">
            <Eyebrow tone="dark">Products</Eyebrow>
            <h1 className="mt-4 text-4xl font-black leading-[1.05] tracking-[-0.045em] text-ink sm:text-5xl lg:text-[3.6rem]">
              Simple protection.{" "}
              <span className="text-accent">Deeper layers when the drop demands it.</span>
            </h1>
            <p className="mt-6 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
              Every tier solves one clear problem. Use one on its own or combine them for a public
              drop where speed, fairness, and uptime all matter.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <LinkButton href="/pricing" variant="primaryDark" size="lg">
                View pricing <ArrowIcon className="h-4 w-4" />
              </LinkButton>
              <LinkButton href="/docs" variant="secondaryDark" size="lg">
                Read the docs
              </LinkButton>
            </div>
          </div>

          <div className="relative mt-14 grid gap-3 sm:grid-cols-3">
            {TIERS.map((tier) => (
              <a
                key={tier.id}
                href={`#${tier.id}`}
                className="group flex items-center justify-between rounded-2xl border border-line/50 bg-surface/70 px-5 py-4 transition hover:border-accent/50 hover:bg-surface"
              >
                <div className="flex items-center gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-line-strong/30 bg-canvas-deep/60 text-accent">
                    <TierGlyph tierId={tier.id} className="h-5 w-5" />
                  </span>
                  <div>
                    <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-subtle">
                      {tier.tierLabel}
                    </p>
                    <p className="text-sm font-bold text-ink">{tier.name}</p>
                  </div>
                </div>
                <ArrowIcon className="h-4 w-4 rotate-90 text-subtle transition group-hover:text-accent" />
              </a>
            ))}
          </div>
        </div>
      </section>

      {TIERS.map((tier, index) => (
        <TierDetailSection key={tier.id} tier={tier} index={index} />
      ))}

      <CombinationGuide />

      <section className="relative overflow-hidden bg-canvas-deep py-20 text-ink sm:py-24">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 text-center sm:px-8">
          <BouncerMark className="h-11 w-11 text-accent" />
          <h2 className="mt-5 text-3xl font-black tracking-[-0.04em] text-ink sm:text-4xl">
            Pick the layers that fit your drop.
          </h2>
          <p className="mt-4 max-w-xl text-base leading-relaxed text-muted">
            Pricing is public. You can compare plans now and create an account when you are ready
            to move forward.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <LinkButton href="/pricing" variant="primaryDark" size="lg">
              View pricing <ArrowIcon className="h-4 w-4" />
            </LinkButton>
            <LinkButton href="/contact" variant="secondaryDark" size="lg">
              Ask a question
            </LinkButton>
          </div>
        </div>
      </section>
    </>
  );
}
