import { Link } from "../utils/router";
import { cx } from "../utils/styles";

const SECTION_TONES = {
  dark: "bg-canvas-deep text-ink",
  light: "bg-paper text-paper-ink",
  white: "bg-paper-raised text-paper-ink",
};

export function Section({ id, tone = "light", className = "", innerClassName = "", children }) {
  return (
    <section
      id={id}
      className={cx(
        "relative scroll-mt-24 overflow-hidden py-20 sm:py-24 lg:py-28",
        SECTION_TONES[tone] || SECTION_TONES.light,
        className
      )}
    >
      <div className={cx("relative mx-auto w-full max-w-6xl px-5 sm:px-8", innerClassName)}>
        {children}
      </div>
    </section>
  );
}

export function Eyebrow({ tone = "light", className = "", children }) {
  return (
    <p
      className={cx(
        "text-[11px] font-bold uppercase tracking-[0.24em]",
        tone === "dark" ? "text-accent" : "text-brand",
        className
      )}
    >
      {children}
    </p>
  );
}

const LINK_BUTTON_VARIANTS = {
  primaryDark:
    "border-transparent bg-accent text-accent-ink shadow-lg shadow-black/20 hover:bg-accent-strong focus-visible:ring-accent/60",
  secondaryDark:
    "border-line-strong/50 bg-white/[0.04] text-ink hover:border-accent/60 hover:bg-white/[0.09] focus-visible:ring-accent/50",
  ghostDark:
    "border-transparent text-muted hover:bg-white/[0.06] hover:text-ink focus-visible:ring-accent/50",
  primaryLight:
    "border-transparent bg-brand text-white shadow-lg shadow-brand/20 hover:bg-brand-strong focus-visible:ring-brand/40",
  secondaryLight:
    "border-paper-line bg-paper-raised text-paper-ink hover:border-brand/50 hover:text-brand focus-visible:ring-brand/35",
  ghostLight:
    "border-transparent text-paper-muted hover:bg-paper hover:text-paper-ink focus-visible:ring-brand/35",
};

const LINK_BUTTON_SIZES = {
  sm: "px-4 py-2 text-xs",
  md: "px-5 py-2.5 text-sm",
  lg: "px-6 py-3 text-sm",
};

export function LinkButton({
  href,
  variant = "primaryDark",
  size = "md",
  className = "",
  children,
  ...props
}) {
  const classes = cx(
    "inline-flex items-center justify-center gap-2 rounded-xl border font-bold transition focus:outline-none focus-visible:ring-2",
    LINK_BUTTON_VARIANTS[variant] || LINK_BUTTON_VARIANTS.primaryDark,
    LINK_BUTTON_SIZES[size] || LINK_BUTTON_SIZES.md,
    className
  );

  if (/^(https?:|mailto:|tel:)/i.test(href || "")) {
    return (
      <a href={href} className={classes} {...props}>
        {children}
      </a>
    );
  }

  return (
    <Link href={href} className={classes} {...props}>
      {children}
    </Link>
  );
}

export function ArrowIcon({ className = "h-4 w-4" }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  );
}

export function CheckIcon({ className = "h-4 w-4" }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="m5 12.5 4.2 4.2L19 7" />
    </svg>
  );
}

export function CheckList({ items, tone = "light", className = "" }) {
  return (
    <ul className={cx("space-y-3", className)}>
      {items.map((item) => (
        <li key={item} className="flex items-start gap-3">
          <span
            className={cx(
              "mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full",
              tone === "dark"
                ? "bg-accent/15 text-accent"
                : "bg-brand-soft text-brand"
            )}
          >
            <CheckIcon className="h-3 w-3" />
          </span>
          <span
            className={cx(
              "text-sm leading-relaxed",
              tone === "dark" ? "text-muted" : "text-paper-muted"
            )}
          >
            {item}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function TierGlyph({ tierId, className = "h-6 w-6" }) {
  if (tierId === "tier2_waf") {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={className}
        aria-hidden="true"
      >
        <path d="M12 3 5 6v5c0 4.4 2.9 8.2 7 10 4.1-1.8 7-5.6 7-10V6l-7-3Z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
    );
  }

  if (tierId === "tier3_lottery") {
    return (
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        className={className}
        aria-hidden="true"
      >
        <path d="M3 7h5c5 0 5 10 10 10h3" />
        <path d="m18 14 3 3-3 3" />
        <path d="M3 17h5c1.5 0 2.6-.9 3.5-2.2M15.5 9.2C16.4 8 17.5 7 19 7h2" />
        <path d="m18 4 3 3-3 3" />
      </svg>
    );
  }

  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <circle cx="6" cy="7" r="2.2" />
      <circle cx="12" cy="7" r="2.2" />
      <circle cx="18" cy="7" r="2.2" />
      <path d="M4 13h16M4 17h16M4 21h10" />
    </svg>
  );
}

export function Spinner({ className = "h-5 w-5" }) {
  return (
    <span
      className={cx(
        "inline-block animate-spin rounded-full border-2 border-current border-t-transparent",
        className
      )}
      aria-hidden="true"
    />
  );
}

export function ActionButton({
  variant = "primaryLight",
  size = "md",
  className = "",
  loading = false,
  disabled = false,
  type = "button",
  children,
  ...props
}) {
  const classes = cx(
    "inline-flex items-center justify-center gap-2 rounded-xl border font-bold transition focus:outline-none focus-visible:ring-2 disabled:cursor-not-allowed disabled:opacity-60",
    LINK_BUTTON_VARIANTS[variant] || LINK_BUTTON_VARIANTS.primaryLight,
    LINK_BUTTON_SIZES[size] || LINK_BUTTON_SIZES.md,
    className
  );

  return (
    <button type={type} disabled={disabled || loading} className={classes} {...props}>
      {loading ? <Spinner className="h-4 w-4" /> : null}
      {children}
    </button>
  );
}

export const publicInputClass =
  "w-full rounded-xl border border-paper-line bg-paper-raised px-3.5 py-2.5 text-sm text-paper-ink shadow-sm outline-none transition placeholder:text-paper-subtle focus:border-brand focus:ring-2 focus:ring-brand/20 disabled:cursor-not-allowed disabled:bg-paper disabled:opacity-75";

export const publicTextareaClass = `${publicInputClass} min-h-28 resize-y`;

export function FormField({ label, htmlFor, hint, error, children, className = "" }) {
  return (
    <div className={className}>
      {label ? (
        <label htmlFor={htmlFor} className="mb-1.5 block text-sm font-semibold text-paper-ink">
          {label}
        </label>
      ) : null}
      {children}
      {error ? (
        <p className="mt-1.5 text-sm font-medium leading-relaxed text-red-700" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="mt-1.5 text-sm leading-relaxed text-paper-muted">{hint}</p>
      ) : null}
    </div>
  );
}

const PUBLIC_NOTICE_TONES = {
  info: "border-brand/25 bg-brand-soft text-paper-muted",
  neutral: "border-paper-line bg-paper text-paper-muted",
  success: "border-emerald-300 bg-emerald-50 text-emerald-900",
  warning: "border-amber-300 bg-amber-50 text-amber-900",
  error: "border-red-300 bg-red-50 text-red-800",
};

const PUBLIC_NOTICE_TITLES = {
  info: "text-brand-strong",
  neutral: "text-paper-ink",
  success: "text-emerald-950",
  warning: "text-amber-950",
  error: "text-red-900",
};

export function PublicNotice({ tone = "info", title, className = "", children }) {
  return (
    <div
      className={cx(
        "rounded-2xl border px-4 py-3.5 text-sm leading-relaxed",
        PUBLIC_NOTICE_TONES[tone] || PUBLIC_NOTICE_TONES.info,
        className
      )}
      role={tone === "error" ? "alert" : "status"}
    >
      {title ? (
        <p className={cx("mb-1 text-sm font-bold", PUBLIC_NOTICE_TITLES[tone] || PUBLIC_NOTICE_TITLES.info)}>
          {title}
        </p>
      ) : null}
      {children}
    </div>
  );
}
