import { useEffect, useState } from "react";
import { BouncerLogo, BouncerMark } from "./BouncerLogo";
import { LinkButton } from "./publicUi";
import { Link } from "../utils/router";
import { usePublicAuth, signOutUser } from "../utils/publicAuth";
import { continuationFor, useAccountState } from "../utils/saasState";
import { BRAND, CONTACT_DETAILS, NAV_LINKS } from "../public/content";
import { cx } from "../utils/styles";

const CURRENT_YEAR = new Date().getFullYear();

function AccountAvatar({ user, className = "h-8 w-8 text-xs" }) {
  if (user?.avatarUrl) {
    return (
      <img
        src={user.avatarUrl}
        alt=""
        referrerPolicy="no-referrer"
        className={cx("rounded-full border border-white/20 object-cover", className)}
      />
    );
  }
  const initial = (user?.name || user?.email || "B").trim().charAt(0).toUpperCase() || "B";
  return (
    <span
      className={cx(
        "flex items-center justify-center rounded-full border border-accent/35 bg-accent/15 font-bold text-accent",
        className
      )}
      aria-hidden="true"
    >
      {initial}
    </span>
  );
}

function PublicHeader({ pathname }) {
  const { user, loading } = usePublicAuth();
  const accountState = useAccountState(user);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  const continuation = continuationFor(accountState, user);

  return (
    <header className="sticky top-0 z-50 border-b border-line/35 bg-canvas-deep/95 backdrop-blur-xl">
      <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 py-3 sm:px-8">
        <Link
          href="/"
          className="group shrink-0"
          aria-label="Bouncer home"
          onClick={() => setMobileOpen(false)}
        >
          <BouncerLogo
            layout="stacked"
            size="sm"
            className="text-accent transition group-hover:text-accent-strong"
            textClassName="text-ink"
          />
        </Link>

        <nav className="hidden items-center gap-1 lg:flex" aria-label="Public pages">
          {NAV_LINKS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "rounded-lg px-3.5 py-2 text-sm font-semibold transition",
                  active
                    ? "bg-white/[0.08] text-ink"
                    : "text-muted hover:bg-white/[0.04] hover:text-ink"
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="hidden items-center gap-2.5 lg:flex">
          {loading ? (
            <span className="h-8 w-24 animate-pulse rounded-lg bg-white/[0.05]" />
          ) : user ? (
            <>
              <div className="flex items-center gap-2.5 rounded-full border border-line/50 bg-surface/60 py-1 pl-1 pr-3">
                <AccountAvatar user={user} className="h-7 w-7 text-[11px]" />
                <span className="max-w-[150px] truncate text-xs font-semibold text-muted">
                  {user.email}
                </span>
              </div>
              <button
                type="button"
                onClick={() => signOutUser()}
                className="rounded-lg px-2.5 py-2 text-xs font-semibold text-subtle transition hover:bg-white/[0.05] hover:text-ink"
              >
                Sign out
              </button>
              <LinkButton href={continuation.href} variant="primaryDark" size="sm">
                {continuation.label}
              </LinkButton>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className="rounded-lg px-3 py-2 text-sm font-semibold text-muted transition hover:text-ink"
              >
                Log in
              </Link>
              <LinkButton href="/signup" variant="primaryDark" size="sm">
                Get started
              </LinkButton>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((open) => !open)}
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? "Close navigation" : "Open navigation"}
          className="flex h-10 w-10 items-center justify-center rounded-xl border border-line/50 bg-surface/60 text-ink transition hover:bg-surface-raised lg:hidden"
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            className="h-5 w-5"
            aria-hidden="true"
          >
            {mobileOpen ? (
              <path d="m6 6 12 12M18 6 6 18" />
            ) : (
              <path d="M4 7h16M4 12h16M4 17h16" />
            )}
          </svg>
        </button>
      </div>

      {mobileOpen ? (
        <div className="border-t border-line/35 bg-canvas-deep px-5 py-4 shadow-2xl shadow-black/40 lg:hidden">
          <nav className="space-y-1" aria-label="Mobile public pages">
            {NAV_LINKS.map((item) => {
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setMobileOpen(false)}
                  aria-current={active ? "page" : undefined}
                  className={cx(
                    "block rounded-xl px-3 py-2.5 text-sm font-semibold transition",
                    active
                      ? "bg-accent/12 text-accent"
                      : "text-muted hover:bg-white/[0.05] hover:text-ink"
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
          <div className="mt-4 border-t border-line/35 pt-4">
            {user ? (
              <div className="space-y-3">
                <div className="flex items-center gap-3">
                  <AccountAvatar user={user} />
                  <div className="min-w-0">
                    <p className="truncate text-sm font-bold text-ink">{user.name}</p>
                    <p className="truncate text-xs text-subtle">{user.email}</p>
                  </div>
                </div>
                <LinkButton href={continuation.href} variant="primaryDark" className="w-full">
                  {continuation.label}
                </LinkButton>
                <button
                  type="button"
                  onClick={() => signOutUser()}
                  className="w-full rounded-xl border border-line/50 px-4 py-2.5 text-sm font-semibold text-muted transition hover:bg-white/[0.05] hover:text-ink"
                >
                  Sign out
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3">
                <LinkButton href="/login" variant="secondaryDark" className="w-full">
                  Log in
                </LinkButton>
                <LinkButton href="/signup" variant="primaryDark" className="w-full">
                  Get started
                </LinkButton>
              </div>
            )}
          </div>
        </div>
      ) : null}
    </header>
  );
}

const FOOTER_GROUPS = [
  {
    label: "Product",
    links: [
      { label: "Products", href: "/products" },
      { label: "Pricing", href: "/pricing" },
      { label: "Documentation", href: "/docs" },
      { label: "Contact", href: "/contact" },
    ],
  },
  {
    label: "Account",
    links: [
      { label: "Create account", href: "/signup" },
      { label: "Sign in", href: "/login" },
      { label: "Client dashboard", href: "/dashboard" },
    ],
  },
];

function PublicFooter() {
  return (
    <footer className="border-t border-line/35 bg-canvas-deep text-ink">
      <div className="mx-auto w-full max-w-6xl px-5 py-14 sm:px-8">
        <div className="grid gap-10 md:grid-cols-[1.4fr_0.8fr_0.8fr_1fr]">
          <div>
            <Link href="/" className="inline-flex" aria-label="Bouncer home">
              <BouncerLogo
                layout="stacked"
                size="sm"
                className="text-accent"
                textClassName="text-ink"
              />
            </Link>
            <p className="mt-5 max-w-xs text-sm leading-relaxed text-muted">
              {BRAND.description}
            </p>
            <p className="mt-4 inline-flex items-center gap-2 rounded-full border border-line/50 bg-surface/50 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.16em] text-subtle">
              <span className="h-1.5 w-1.5 rounded-full bg-live" />
              {BRAND.tagline}
            </p>
          </div>

          {FOOTER_GROUPS.map((group) => (
            <div key={group.label}>
              <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-accent">
                {group.label}
              </p>
              <ul className="mt-4 space-y-3">
                {group.links.map((link) => (
                  <li key={link.href}>
                    <Link
                      href={link.href}
                      className="text-sm font-medium text-muted transition hover:text-ink"
                    >
                      {link.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}

          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-accent">
              Reach out
            </p>
            <ul className="mt-4 space-y-3 text-sm text-muted">
              <li>
                <a className="transition hover:text-ink" href={CONTACT_DETAILS.email.href}>
                  {CONTACT_DETAILS.email.value}
                </a>
              </li>
              <li>
                <a className="transition hover:text-ink" href={CONTACT_DETAILS.phone.href}>
                  {CONTACT_DETAILS.phone.value}
                </a>
              </li>
              <li>
                <a
                  className="transition hover:text-ink"
                  href={CONTACT_DETAILS.linkedin.href}
                  target="_blank"
                  rel="noreferrer"
                >
                  LinkedIn
                </a>
              </li>
              <li>
                <Link href="/contact" className="text-accent transition hover:text-accent-strong">
                  All contact details
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-12 flex flex-col gap-3 border-t border-line/35 pt-6 text-xs text-subtle sm:flex-row sm:items-center sm:justify-between">
          <p>© {CURRENT_YEAR} Bouncer. All rights reserved.</p>
          <div className="flex items-center gap-5">
            <Link href="/admin" className="transition hover:text-ink">
              Admin
            </Link>
            <span className="inline-flex items-center gap-2">
              <BouncerMark className="h-4 w-4 text-accent" />
              Built for calmer launches.
            </span>
          </div>
        </div>
      </div>
    </footer>
  );
}

export function PublicSiteLayout({ pathname, children }) {
  return (
    <div className="public-root flex min-h-screen flex-col bg-paper text-paper-ink">
      <PublicHeader pathname={pathname} />
      <main className="flex-1">{children}</main>
      <PublicFooter />
    </div>
  );
}


