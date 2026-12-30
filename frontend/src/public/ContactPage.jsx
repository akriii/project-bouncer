import { BouncerMark } from "../components/BouncerLogo";
import { ArrowIcon, Eyebrow, LinkButton, Section } from "../components/publicUi";
import { CONTACT_DETAILS } from "./content";

const CONTACT_ICONS = {
  website: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c2.6 2.4 4 5.5 4 9s-1.4 6.6-4 9c-2.6-2.4-4-5.5-4-9s1.4-6.6 4-9Z" />
    </>
  ),
  phone: (
    <path d="M6.6 3h2.8l1.4 4-2 1.5a14 14 0 0 0 6.7 6.7l1.5-2 4 1.4v2.8A2.6 2.6 0 0 1 18.4 20C10.5 19.5 4.5 13.5 4 5.6A2.6 2.6 0 0 1 6.6 3Z" />
  ),
  email: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2.5" />
      <path d="m4 7 8 6 8-6" />
    </>
  ),
  linkedin: (
    <>
      <rect x="3" y="3" width="18" height="18" rx="3" />
      <path d="M8 10.5V17M8 7.5v.01M12 17v-3.4a2.1 2.1 0 0 1 4.2 0V17M12 10.5V17" />
    </>
  ),
};

const CONTACT_ORDER = ["website", "phone", "email", "linkedin"];

function ContactCard({ detailKey }) {
  const detail = CONTACT_DETAILS[detailKey];
  if (!detail) return null;
  const external = /^https?:/i.test(detail.href);

  return (
    <a
      href={detail.href}
      target={external ? "_blank" : undefined}
      rel={external ? "noreferrer" : undefined}
      className="group flex flex-col rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_18px_45px_rgba(20,33,49,0.06)] transition hover:-translate-y-0.5 hover:border-brand/45 hover:shadow-[0_22px_50px_rgba(47,111,158,0.14)]"
    >
      <div className="flex items-center justify-between gap-4">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-soft text-brand transition group-hover:bg-brand group-hover:text-white">
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-5 w-5"
            aria-hidden="true"
          >
            {CONTACT_ICONS[detailKey]}
          </svg>
        </span>
        <ArrowIcon className="h-5 w-5 text-paper-subtle transition group-hover:translate-x-0.5 group-hover:text-brand" />
      </div>
      <p className="mt-6 text-[11px] font-bold uppercase tracking-[0.2em] text-paper-subtle">
        {detail.label}
      </p>
      <p className="mt-1.5 break-words text-lg font-black tracking-tight text-paper-ink">
        {detail.value}
      </p>
      <p className="mt-2.5 text-sm leading-relaxed text-paper-muted">{detail.description}</p>
    </a>
  );
}

export default function ContactPage() {
  return (
    <>
      <section className="relative overflow-hidden bg-canvas-deep text-ink">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto w-full max-w-6xl px-5 py-20 sm:px-8 sm:py-24 lg:py-28">
          <div className="max-w-3xl bouncer-fade-up">
            <Eyebrow tone="dark">Contact</Eyebrow>
            <h1 className="mt-4 text-4xl font-black leading-[1.05] tracking-[-0.045em] text-ink sm:text-5xl lg:text-[3.6rem]">
              Talk to the person behind Bouncer.
            </h1>
            <p className="mt-6 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
              Have a high traffic moment coming up, or a question about a tier? Use any of the
              direct channels below. There is no contact form to fill in.
            </p>
          </div>

          <div className="relative mt-12 flex items-center gap-3 rounded-2xl border border-line/50 bg-surface/65 px-5 py-4 text-sm text-muted">
            <BouncerMark className="h-7 w-7 shrink-0 text-accent" />
            <p>
              For setup help, include your drop date and the traffic you expect. That is usually
              enough to pick the right starting tier.
            </p>
          </div>
        </div>
      </section>

      <Section tone="light">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="max-w-2xl">
            <Eyebrow>Direct channels</Eyebrow>
            <h2 className="mt-4 text-3xl font-black tracking-[-0.035em] text-paper-ink sm:text-4xl">
              Pick the channel that suits you.
            </h2>
            <p className="mt-4 text-base leading-relaxed text-paper-muted">
              Every card opens the real destination in one click.
            </p>
          </div>
          <LinkButton href="/pricing" variant="secondaryLight" className="shrink-0">
            View pricing <ArrowIcon className="h-4 w-4" />
          </LinkButton>
        </div>

        <div className="mt-10 grid gap-5 md:grid-cols-2">
          {CONTACT_ORDER.map((detailKey) => (
            <ContactCard key={detailKey} detailKey={detailKey} />
          ))}
        </div>
      </Section>

      <section className="relative overflow-hidden bg-canvas-deep py-16 text-ink sm:py-20">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto flex max-w-4xl flex-col items-center px-5 text-center sm:px-8">
          <BouncerMark className="h-10 w-10 text-accent" />
          <h2 className="mt-5 text-2xl font-black tracking-[-0.035em] text-ink sm:text-3xl">
            Not sure which tier fits your drop?
          </h2>
          <p className="mt-3 max-w-xl text-sm leading-relaxed text-muted sm:text-base">
            Compare the layers on the products page, then check public pricing when you are ready.
          </p>
          <div className="mt-7 flex flex-wrap justify-center gap-3">
            <LinkButton href="/products" variant="primaryDark">
              Explore products <ArrowIcon className="h-4 w-4" />
            </LinkButton>
            <LinkButton href="/pricing" variant="secondaryDark">
              View pricing
            </LinkButton>
          </div>
        </div>
      </section>
    </>
  );
}
