import { CopyButton } from "../components/ui";
import { BouncerMark } from "../components/BouncerLogo";
import {
  ArrowIcon,
  Eyebrow,
  LinkButton,
  Section,
  TierGlyph,
} from "../components/publicUi";
import { API_BASE } from "../utils/api";
import { Link } from "../utils/router";
import {
  API_OVERVIEW,
  DOC_SECTIONS,
  HOW_IT_WORKS,
  INTEGRATION_STEPS,
  TIERS,
} from "./content";
import { cx } from "../utils/styles";

const METHOD_TONES = {
  GET: "border-brand/25 bg-brand-soft text-brand-strong",
  POST: "border-emerald-300 bg-emerald-50 text-emerald-800",
  WS: "border-amber-300 bg-amber-50 text-amber-800",
};

function CodeSnippet({ title, code }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-line/55 bg-canvas-deep text-ink">
      <div className="flex items-center justify-between gap-3 border-b border-line/40 px-4 py-2.5">
        <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-accent">{title}</p>
        <CopyButton value={code} label="Copy" />
      </div>
      <pre className="overflow-x-auto px-4 py-4 text-[13px] leading-6 text-ink">{code}</pre>
    </div>
  );
}

function DocsSection({ id, eyebrow, title, children }) {
  return (
    <section id={id} className="scroll-mt-28 border-t border-paper-line/80 pt-10 first:border-t-0 first:pt-0">
      <Eyebrow>{eyebrow}</Eyebrow>
      <h2 className="mt-3 text-2xl font-black tracking-[-0.03em] text-paper-ink sm:text-[1.75rem]">
        {title}
      </h2>
      <div className="mt-5 space-y-5 text-[15px] leading-relaxed text-paper-muted">{children}</div>
    </section>
  );
}

export default function DocsPage() {
  return (
    <>
      <section className="relative overflow-hidden bg-canvas-deep text-ink">
        <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto w-full max-w-6xl px-5 py-20 sm:px-8 sm:py-24">
          <div className="max-w-3xl bouncer-fade-up">
            <Eyebrow tone="dark">Documentation</Eyebrow>
            <h1 className="mt-4 text-4xl font-black leading-[1.05] tracking-[-0.045em] text-ink sm:text-5xl">
              A short guide to getting Bouncer in front of your checkout.
            </h1>
            <p className="mt-6 max-w-2xl text-base leading-relaxed text-muted sm:text-lg">
              These docs cover the core concepts and the main endpoints. For exact paste locations,
              tier aware code snippets, and SDK downloads, open the Integration page in your client
              dashboard.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <LinkButton href="/dashboard" variant="primaryDark" size="lg">
                Open client dashboard <ArrowIcon className="h-4 w-4" />
              </LinkButton>
              <LinkButton href="/products" variant="secondaryDark" size="lg">
                Explore the tiers
              </LinkButton>
            </div>
          </div>
        </div>
      </section>

      <Section tone="light" className="pt-12 sm:pt-14 lg:pt-16">
        <div className="grid gap-10 lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-14">
          <aside className="hidden lg:block">
            <nav
              aria-label="Documentation sections"
              className="sticky top-28 rounded-2xl border border-paper-line bg-paper-raised p-4 shadow-[0_14px_35px_rgba(20,33,49,0.05)]"
            >
              <p className="px-2 text-[10px] font-bold uppercase tracking-[0.2em] text-paper-subtle">
                On this page
              </p>
              <ul className="mt-2 space-y-1">
                {DOC_SECTIONS.map((section) => (
                  <li key={section.id}>
                    <a
                      href={`#${section.id}`}
                      className="block rounded-lg px-2.5 py-2 text-sm font-semibold text-paper-muted transition hover:bg-paper hover:text-paper-ink"
                    >
                      {section.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
          </aside>

          <div className="min-w-0 space-y-12">
            <DocsSection id="quick-start" eyebrow="Quick start" title="Four steps from account to protected checkout">
              <p>
                Bouncer sits between your storefront and checkout. You send visitors to a waiting
                room, release them at a safe speed, and verify the entry ticket when they return.
              </p>
              <ol className="grid gap-3 sm:grid-cols-2">
                {INTEGRATION_STEPS.map((step) => (
                  <li
                    key={step.number}
                    className="rounded-2xl border border-paper-line bg-paper-raised p-4 shadow-[0_12px_30px_rgba(20,33,49,0.04)]"
                  >
                    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-soft text-xs font-black text-brand">
                      {step.number}
                    </span>
                    <h3 className="mt-3 text-base font-bold text-paper-ink">{step.title}</h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">{step.body}</p>
                  </li>
                ))}
              </ol>
              <div className="rounded-2xl border border-brand/25 bg-brand-soft p-5">
                <p className="text-sm font-bold text-brand-strong">Need the full copy and paste guide?</p>
                <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">
                  After you complete onboarding, sign in to the client dashboard and open the
                  Integration page. It shows only the steps for your active tiers and gives you each
                  snippet with its exact file and paste location.
                </p>
                <div className="mt-4 flex flex-wrap gap-3">
                  <LinkButton href="/dashboard" variant="primaryLight" size="sm">
                    Client dashboard <ArrowIcon className="h-4 w-4" />
                  </LinkButton>
                  <LinkButton href="/contact" variant="secondaryLight" size="sm">
                    Ask a question
                  </LinkButton>
                </div>
              </div>
            </DocsSection>

            <DocsSection id="how-a-drop-works" eyebrow="How a drop works" title="Hold the crowd before it reaches checkout">
              <div className="grid gap-4 md:grid-cols-3">
                {HOW_IT_WORKS.map((item) => (
                  <article
                    key={item.step}
                    className="rounded-2xl border border-paper-line bg-paper-raised p-5"
                  >
                    <span className="font-mono text-xs font-bold uppercase tracking-[0.16em] text-brand">
                      {item.step}
                    </span>
                    <h3 className="mt-2 text-base font-bold text-paper-ink">{item.title}</h3>
                    <p className="mt-2 text-sm leading-relaxed text-paper-muted">{item.body}</p>
                  </article>
                ))}
              </div>
              <p>
                Visitors keep one session from the moment they arrive. Bouncer sends live position
                updates over a WebSocket and issues a signed entry ticket when they are cleared.
                Your checkout only needs to accept that ticket.
              </p>
            </DocsSection>

            <DocsSection id="tiers" eyebrow="Tiers" title="Three modular layers">
              <div className="grid gap-4 md:grid-cols-3">
                {TIERS.map((tier) => (
                  <article
                    key={tier.id}
                    className="flex flex-col rounded-2xl border border-paper-line bg-paper-raised p-5"
                  >
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-soft text-brand">
                      <TierGlyph tierId={tier.id} className="h-5 w-5" />
                    </span>
                    <p className="mt-4 text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                      {tier.tierLabel}
                    </p>
                    <h3 className="mt-1 text-lg font-black text-paper-ink">{tier.name}</h3>
                    <p className="mt-2 flex-1 text-sm leading-relaxed text-paper-muted">{tier.summary}</p>
                    <Link
                      href={`/products#${tier.id}`}
                      className="mt-4 inline-flex items-center gap-1.5 text-sm font-bold text-brand transition hover:text-brand-strong"
                    >
                      Details <ArrowIcon className="h-4 w-4" />
                    </Link>
                  </article>
                ))}
              </div>
              <p>
                Tiers work alone or together. A visitor passing through all three tiers is checked
                for bot traffic, held in the fair pool before go live, and then released through the
                controlled queue.
              </p>
            </DocsSection>

            <DocsSection id="sdk-install" eyebrow="SDK install" title="Small helpers for signing and redirecting">
              <p>
                The server SDKs sign visitor passes, sign Tier 3 intent tokens, and verify entry
                tickets. The browser SDK only builds the waiting room redirect and never holds your
                secret key. Download the archives from the Integration page or copy them from the
                repository.
              </p>
              <div className="grid gap-4">
                <CodeSnippet
                  title="Python server"
                  code={`pip install pyjwt
# Copy sdk/python/bouncer_sdk/ into your backend project

from bouncer_sdk import sign_pre_auth_assertion`}
                />
                <CodeSnippet
                  title="Node.js server"
                  code={`npm install ./vendor/bouncer-node

import { signPreAuthAssertion } from "@bouncer/node";`}
                />
                <CodeSnippet
                  title="Storefront browser"
                  code={`// Copy sdk/browser/bouncer-browser.js into your storefront source
import { startWaitingRoom } from "./vendor/bouncer-browser.js";`}
                />
              </div>
              <p className="text-sm">
                The full snippets for your active tiers are on the client dashboard Integration page.
              </p>
            </DocsSection>

            <DocsSection id="tickets" eyebrow="Verify a ticket" title="Accept the checkout return once">
              <p>
                When Bouncer clears a visitor, it redirects them to your checkout redirect URL with
                a <code className="rounded bg-brand-soft px-1.5 py-0.5 font-mono text-[13px] text-brand-strong">bouncer_ticket</code>{" "}
                query parameter. The ticket is a signed JWT tied to your client ID. Verify the
                signature with your tenant secret, then redeem it once before creating the order.
              </p>
              <CodeSnippet
                title="Python server"
                code={`from bouncer_sdk import verify_entry_ticket, redeem_entry_ticket

payload = verify_entry_ticket(
    bouncer_ticket, BOUNCER_SECRET, client_id=CLIENT_ID
)
redeem_entry_ticket(API_BASE, bouncer_ticket)`}
              />
              <p>
                Each ticket carries a single use nonce. Redeeming the same ticket twice returns a
                409 response, so replay attacks are blocked across every backend replica.
              </p>
            </DocsSection>

            <DocsSection id="api-overview" eyebrow="API overview" title="The endpoints most integrations use">
              <div className="rounded-2xl border border-paper-line bg-paper-raised p-4">
                <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-paper-subtle">
                  API base URL
                </p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2">
                  <code className="break-all rounded-lg bg-paper px-2.5 py-1.5 font-mono text-sm text-paper-ink">
                    {API_BASE}
                  </code>
                  <CopyButton value={API_BASE} label="Copy URL" />
                </div>
              </div>
              <div className="overflow-hidden rounded-2xl border border-paper-line bg-paper-raised shadow-[0_14px_35px_rgba(20,33,49,0.05)]">
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[620px] border-collapse text-left">
                    <thead>
                      <tr className="border-b border-paper-line bg-paper">
                        <th className="px-4 py-3 text-[11px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                          Method
                        </th>
                        <th className="px-4 py-3 text-[11px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                          Endpoint
                        </th>
                        <th className="px-4 py-3 text-[11px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                          Purpose
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {API_OVERVIEW.map((endpoint) => (
                        <tr
                          key={`${endpoint.method}-${endpoint.path}`}
                          className="border-b border-paper-line/70 last:border-b-0"
                        >
                          <td className="px-4 py-3.5 align-top">
                            <span
                              className={cx(
                                "inline-flex rounded-md border px-2 py-0.5 font-mono text-[11px] font-bold",
                                METHOD_TONES[endpoint.method] || METHOD_TONES.GET
                              )}
                            >
                              {endpoint.method}
                            </span>
                          </td>
                          <td className="px-4 py-3.5 align-top">
                            <code className="break-all font-mono text-[13px] font-semibold text-paper-ink">
                              {endpoint.path}
                            </code>
                          </td>
                          <td className="px-4 py-3.5 align-top text-sm text-paper-muted">
                            {endpoint.description}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <p className="text-sm">
                Admin and client dashboard routes are separate from the visitor flow. They are
                documented in the backend reference and are not needed for a standard checkout
                integration.
              </p>
            </DocsSection>

            <div className="rounded-3xl border border-brand/25 bg-canvas-deep p-7 text-ink shadow-2xl shadow-black/15 sm:flex sm:items-center sm:justify-between sm:gap-6">
              <div>
                <div className="flex items-center gap-3">
                  <BouncerMark className="h-8 w-8 text-accent" />
                  <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-accent">
                    Next step
                  </p>
                </div>
                <h2 className="mt-3 text-2xl font-black tracking-[-0.03em] text-ink">
                  Connect your store with the dashboard guide.
                </h2>
                <p className="mt-2 max-w-xl text-sm leading-relaxed text-muted">
                  Sign in to your client dashboard to see the exact code for your tiers.
                </p>
              </div>
              <LinkButton href="/dashboard" variant="primaryDark" size="lg" className="mt-5 shrink-0 sm:mt-0">
                Open client dashboard <ArrowIcon className="h-4 w-4" />
              </LinkButton>
            </div>
          </div>
        </div>
      </Section>
    </>
  );
}
