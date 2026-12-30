import { useEffect, useState } from "react";
import { cx } from "../utils/styles";

export function Card({ className = "", children, ...props }) {
  return (
    <section
      className={cx(
        "rounded-2xl border border-line/70 bg-surface p-5 shadow-xl shadow-canvas-deep/25 sm:p-6",
        className
      )}
      {...props}
    >
      {children}
    </section>
  );
}

export function SectionHeader({ eyebrow, title, description, action }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        {eyebrow ? (
          <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-accent">
            {eyebrow}
          </p>
        ) : null}
        <h2 className="text-lg font-bold tracking-tight text-ink">{title}</h2>
        {description ? (
          <p className="mt-1.5 max-w-3xl text-[15px] leading-relaxed text-muted">{description}</p>
        ) : null}
      </div>
      {action}
    </div>
  );
}

const badgeTones = {
  neutral: "border-line-strong/50 bg-canvas-deep/45 text-muted",
  accent: "border-accent/50 bg-accent/15 text-accent",
  live: "border-live/50 bg-live/15 text-live",
  info: "border-info/50 bg-info/15 text-info",
  danger: "border-danger/50 bg-danger/15 text-danger",
};

export function Badge({ tone = "neutral", className = "", children }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold leading-5",
        badgeTones[tone] || badgeTones.neutral,
        className
      )}
    >
      {children}
    </span>
  );
}

const buttonVariants = {
  primary:
    "border-transparent bg-accent text-accent-ink shadow-md shadow-canvas-deep/25 hover:bg-accent-strong focus-visible:ring-accent/50",
  secondary:
    "border-line-strong/60 bg-surface-raised text-ink hover:bg-line/35 focus-visible:ring-accent/40",
  ghost:
    "border-transparent bg-transparent text-muted hover:bg-surface-raised/70 hover:text-ink focus-visible:ring-accent/40",
  danger:
    "border-transparent bg-danger text-danger-ink hover:bg-danger-strong hover:text-ink focus-visible:ring-danger/50",
};

const buttonSizes = {
  sm: "px-3 py-1.5 text-xs",
  md: "px-4 py-2 text-sm",
  lg: "px-5 py-2.5 text-sm",
};

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  type = "button",
  ...props
}) {
  return (
    <button
      type={type}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-lg border font-semibold transition focus:outline-none focus-visible:ring-2 disabled:cursor-not-allowed disabled:opacity-50",
        buttonVariants[variant] || buttonVariants.primary,
        buttonSizes[size] || buttonSizes.md,
        className
      )}
      {...props}
    />
  );
}

export function Field({ label, hint, error, htmlFor, children, className = "" }) {
  return (
    <div className={className}>
      {label ? (
        <label
          htmlFor={htmlFor}
          className="mb-1.5 block text-xs font-semibold uppercase tracking-[0.12em] text-muted"
        >
          {label}
        </label>
      ) : null}
      {children}
      {hint && !error ? (
        <p className="mt-2 rounded-lg border border-line/50 bg-canvas-deep/40 px-3 py-2 text-sm leading-relaxed text-muted">
          {hint}
        </p>
      ) : null}
      {error ? <p className="mt-2 text-sm font-medium leading-relaxed text-danger">{error}</p> : null}
    </div>
  );
}

export function Spinner({ className = "h-5 w-5" }) {
  return (
    <span
      className={cx(
        "inline-block animate-spin rounded-full border-2 border-accent border-t-transparent",
        className
      )}
      aria-hidden="true"
    />
  );
}

const statAccents = {
  accent: "text-accent",
  live: "text-live",
  info: "text-info",
  danger: "text-danger",
  ink: "text-ink",
};

export function StatCard({ label, value, hint, accent = "accent" }) {
  return (
    <div className="rounded-2xl border border-line/70 bg-surface p-4 shadow-lg shadow-canvas-deep/20">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-muted">{label}</p>
      <p
        className={cx(
          "mt-2 text-3xl font-black tabular-nums tracking-tight",
          statAccents[accent] || statAccents.accent
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-1.5 text-xs text-subtle">{hint}</p> : null}
    </div>
  );
}

export function BigStat({ label, value, hint, accent = "accent", footer, className = "" }) {
  return (
    <div
      className={cx(
        "flex flex-col rounded-2xl border border-line/45 bg-surface/90 p-6 shadow-xl shadow-canvas-deep/35 sm:p-7",
        className
      )}
    >
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-subtle">{label}</p>
      <p
        className={cx(
          "mt-3 text-5xl font-black leading-none tracking-tight tabular-nums sm:text-[3.25rem]",
          statAccents[accent] || statAccents.accent
        )}
      >
        {value}
      </p>
      {hint ? <p className="mt-3 text-sm leading-relaxed text-muted">{hint}</p> : null}
      {footer ? <div className="mt-auto pt-5">{footer}</div> : null}
    </div>
  );
}

export function Notice({ tone = "info", children, className = "" }) {
  const tones = {
    info: "border-info/50 bg-info/10 text-info",
    live: "border-live/50 bg-live/10 text-live",
    accent: "border-accent/50 bg-accent/10 text-accent",
    danger: "border-danger/50 bg-danger/10 text-danger",
  };
  return (
    <div
      className={cx(
        "rounded-xl border px-4 py-3 text-sm leading-relaxed",
        tones[tone] || tones.info,
        className
      )}
      role={tone === "danger" ? "alert" : "status"}
    >
      {children}
    </div>
  );
}

export function Callout({ title, tone = "info", className = "", children }) {
  const tones = {
    info: "border-info/45 bg-info/10",
    accent: "border-accent/45 bg-accent/10",
    neutral: "border-line-strong/55 bg-canvas-deep/40",
  };
  return (
    <div
      className={cx(
        "rounded-xl border px-4 py-3.5 text-sm leading-relaxed text-muted",
        tones[tone] || tones.info,
        className
      )}
    >
      {title ? <p className="mb-1.5 text-sm font-bold text-ink">{title}</p> : null}
      {children}
    </div>
  );
}

export function EmptyState({ title, description }) {
  return (
    <div className="rounded-xl border border-dashed border-line-strong/50 bg-canvas-deep/25 px-6 py-10 text-center">
      <p className="font-semibold text-ink">{title}</p>
      {description ? <p className="mx-auto mt-1 max-w-md text-sm text-muted">{description}</p> : null}
    </div>
  );
}

const modalSizes = {
  sm: "max-w-md",
  md: "max-w-xl",
  lg: "max-w-3xl",
  xl: "max-w-5xl",
};

export function Modal({
  open,
  onClose,
  title,
  eyebrow,
  children,
  footer,
  size = "md",
}) {
  useEffect(() => {
    if (!open) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event) => {
      if (event.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#2b251f]/75 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title || "Dialog"}
        className={cx(
          "flex max-h-[92vh] w-full flex-col overflow-hidden rounded-2xl border border-line-strong/60 bg-surface shadow-2xl shadow-canvas-deep/60",
          modalSizes[size] || modalSizes.md
        )}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-line/60 px-5 py-4 sm:px-6">
          <div>
            {eyebrow ? (
              <p className="mb-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-accent">
                {eyebrow}
              </p>
            ) : null}
            <h2 className="text-lg font-bold text-ink">{title}</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded-lg px-2 py-1 text-lg leading-none text-muted transition hover:bg-surface-raised hover:text-ink"
          >
            ×
          </button>
        </div>
        <div className="overflow-y-auto px-5 py-5 sm:px-6">{children}</div>
        {footer ? (
          <div className="flex flex-wrap justify-end gap-3 border-t border-line/60 bg-canvas-deep/25 px-5 py-4 sm:px-6">
            {footer}
          </div>
        ) : null}
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmLabel = "Confirm",
  tone = "primary",
  busy = false,
}) {
  return (
    <Modal
      open={open}
      onClose={busy ? undefined : onClose}
      title={title}
      eyebrow="Please confirm"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button
            variant={tone === "danger" ? "danger" : "primary"}
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? <Spinner className="h-4 w-4" /> : null}
            {confirmLabel}
          </Button>
        </>
      }
    >
      <p className="text-sm leading-relaxed text-muted">{message}</p>
    </Modal>
  );
}

const toastTones = {
  live: "border-live/60 bg-surface text-live",
  accent: "border-accent/60 bg-surface text-accent",
  danger: "border-danger/60 bg-surface text-danger",
  info: "border-info/60 bg-surface text-info",
};

export function Toast({ toast, onDismiss }) {
  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(onDismiss, 4500);
    return () => clearTimeout(timer);
  }, [toast, onDismiss]);

  if (!toast) return null;

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-5 z-[70] flex justify-center px-4 sm:justify-end sm:px-6">
      <div
        role="status"
        className={cx(
          "pointer-events-auto flex max-w-lg items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-2xl shadow-canvas-deep/50",
          toastTones[toast.tone] || toastTones.accent
        )}
      >
        <span className="mt-0.5 leading-5">{toast.message}</span>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="ml-1 rounded px-1 text-base leading-none opacity-70 transition hover:opacity-100"
        >
          ×
        </button>
      </div>
    </div>
  );
}

export function CopyButton({ value, label = "Copy", copiedLabel = "Copied", className = "" }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    if (!value) return;
    try {
      await navigator.clipboard.writeText(String(value));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  };

  return (
    <button
      type="button"
      onClick={copy}
      disabled={!value}
      className={cx(
        "inline-flex items-center gap-1.5 rounded-lg border border-line-strong/60 bg-surface-raised px-2.5 py-1.5 text-xs font-semibold text-ink transition hover:bg-line/35 disabled:cursor-not-allowed disabled:opacity-50",
        className
      )}
    >
      {copied ? copiedLabel : label}
    </button>
  );
}
