import { useEffect, useState } from "react";
import { BouncerMark } from "./BouncerLogo";
import { cx } from "../utils/styles";

const ICONS = {
  overview: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>
  ),
  setup: (
    <>
      <path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h13M21 17h-2" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="12" r="2" />
      <circle cx="19" cy="17" r="2" />
    </>
  ),
  controls: <path d="M13 2 4 14h7l-1 8 9-12h-7l1-8z" />,
  api: (
    <>
      <circle cx="8" cy="15" r="4" />
      <path d="m11 12 8-8M15 8l2 2M18 5l2 2" />
    </>
  ),
  integration: (
    <>
      <circle cx="8" cy="15" r="4" />
      <path d="m11 12 8-8M15 8l2 2M18 5l2 2" />
    </>
  ),
  clients: (
    <>
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
    </>
  ),
  provision: (
    <>
      <rect x="3" y="3" width="18" height="18" rx="3" />
      <path d="M12 8v8M8 12h8" />
    </>
  ),
  subscription: (
    <>
      <path d="M4 7h16v10H4z" />
      <path d="M4 10h16M8 14h4" />
    </>
  ),
  payments: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <circle cx="12" cy="12" r="2.5" />
      <path d="M7 9v.01M17 15v.01" />
    </>
  ),
};

function NavIcon({ name }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-[18px] w-[18px] shrink-0"
      aria-hidden="true"
    >
      {ICONS[name] || ICONS.overview}
    </svg>
  );
}

export function SidebarLayout({
  workspaceLabel,
  workspaceName,
  workspaceMeta,
  workspaceBadge,
  roleLabel,
  navGroups,
  activeSection,
  onSelectSection,
  pageTitle,
  pageDescription,
  statusNode,
  refreshButton,
  onLogout,
  children,
  contentClassName = "max-w-6xl",
}) {
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  const selectAndClose = (id) => {
    onSelectSection(id);
    setMobileOpen(false);
  };

  return (
    <div className="min-h-screen bg-canvas text-ink lg:flex">
      {mobileOpen ? (
        <button
          type="button"
          aria-label="Close navigation"
          className="fixed inset-0 z-40 bg-black/65 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      ) : null}

      <aside
        className={cx(
          "fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-line/40 bg-canvas-deep shadow-2xl shadow-black/40 transition-transform duration-200 lg:sticky lg:top-0 lg:bottom-auto lg:z-40 lg:h-screen lg:shrink-0 lg:translate-x-0 lg:shadow-none",
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        )}
      >
        <div className="flex items-center justify-between gap-3 border-b border-line/35 px-5 py-5">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent/35 bg-accent/10 text-accent">
              <BouncerMark className="h-5 w-5" />
            </span>
            <div>
              <p className="text-lg font-black leading-none tracking-tight text-ink">Bouncer</p>
              <p className="mt-1 text-[10px] font-semibold uppercase tracking-[0.2em] text-subtle">
                {workspaceLabel}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setMobileOpen(false)}
            className="rounded-lg px-2 py-1 text-lg leading-none text-subtle transition hover:bg-surface hover:text-ink lg:hidden"
          >
            ×
          </button>
        </div>

        <div className="px-4 pt-4">
          <div className="rounded-xl border border-line/45 bg-surface/55 p-4">
            <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-subtle">
              Signed in as
            </p>
            <p className="mt-1.5 truncate text-sm font-bold text-ink">{workspaceName}</p>
            <p className="mt-0.5 truncate font-mono text-[11px] text-subtle">{workspaceMeta}</p>
            {workspaceBadge ? <div className="mt-2.5 flex flex-wrap gap-1.5">{workspaceBadge}</div> : null}
          </div>
        </div>

        <nav className="flex-1 space-y-6 overflow-y-auto px-4 py-5" aria-label="Dashboard sections">
          {navGroups.map((group) => (
            <div key={group.label}>
              <p className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-subtle/80">
                {group.label}
              </p>
              <div className="space-y-1">
                {group.items.map((item) => {
                  const active = item.id === activeSection;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectAndClose(item.id)}
                      aria-current={active ? "page" : undefined}
                      className={cx(
                        "flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left text-sm font-semibold transition",
                        active
                          ? "border-accent/35 bg-accent/12 text-accent shadow-inner shadow-accent/5"
                          : "border-transparent text-muted hover:border-line/40 hover:bg-surface/60 hover:text-ink"
                      )}
                    >
                      <NavIcon name={item.icon} />
                      <span className="min-w-0 flex-1 truncate">{item.label}</span>
                      {active ? <span className="h-1.5 w-1.5 rounded-full bg-accent" /> : null}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div className="border-t border-line/35 p-4">
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-line/45 bg-surface/40 px-3 py-2.5 text-sm font-semibold text-muted transition hover:bg-surface hover:text-ink"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="h-4 w-4"
              aria-hidden="true"
            >
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" />
            </svg>
            Sign out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-line/35 bg-canvas/88 backdrop-blur-md">
          <div className="flex flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
            <div className="flex min-w-0 items-start gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation"
                className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-line/50 bg-surface/60 text-muted transition hover:bg-surface-raised hover:text-ink lg:hidden"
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
                  <path d="M4 7h16M4 12h16M4 17h16" />
                </svg>
              </button>
              <div className="min-w-0">
                <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-accent">
                  {roleLabel}
                </p>
                <h1 className="mt-0.5 text-2xl font-black tracking-tight text-ink sm:text-[28px]">
                  {pageTitle}
                </h1>
                {pageDescription ? (
                  <p className="mt-1 max-w-2xl text-sm leading-relaxed text-muted">
                    {pageDescription}
                  </p>
                ) : null}
              </div>
            </div>
            <div className="flex items-center gap-3">
              {statusNode}
              {refreshButton}
            </div>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className={cx("mx-auto w-full", contentClassName)}>{children}</div>
        </main>
      </div>
    </div>
  );
}
