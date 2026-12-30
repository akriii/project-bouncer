import { useId } from "react";
import { cx } from "../utils/styles";

const B_PATH =
  "M21 14H34.8C42.5 14 47.5 18.1 47.5 24.2C47.5 28.2 45.2 31.4 41.6 33C46.1 34.3 49 37.9 49 43.1C49 50 43.5 54.5 35.2 54.5H21V14ZM30.5 22.5V30.4H34.2C37.1 30.4 38.8 29 38.8 26.4C38.8 23.9 37.1 22.5 34.2 22.5H30.5ZM30.5 37.8V46.4H35.2C38.4 46.4 40.3 45 40.3 42.1C40.3 39.3 38.4 37.8 35.2 37.8H30.5Z";

/**
 * The standalone Bouncer mark. A single geometric B is cut out of a rounded
 * tile so the icon takes on the surrounding background colour.
 */
export function BouncerMark({ className = "h-9 w-9", label }) {
  const rawId = useId();
  const maskId = `bouncer-b-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;

  return (
    <svg
      viewBox="0 0 64 64"
      className={className}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : "true"}
    >
      {label ? <title>{label}</title> : null}
      <defs>
        <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">
          <rect x="4" y="4" width="56" height="56" rx="17" fill="white" />
          <path d={B_PATH} fill="black" fillRule="evenodd" clipRule="evenodd" />
        </mask>
      </defs>
      <rect
        x="4"
        y="4"
        width="56"
        height="56"
        rx="17"
        fill="currentColor"
        mask={`url(#${maskId})`}
      />
    </svg>
  );
}

const MARK_SIZES = {
  xs: "h-7 w-7",
  sm: "h-9 w-9",
  md: "h-11 w-11",
  lg: "h-16 w-16",
  xl: "h-20 w-20",
};

const TEXT_SIZES = {
  xs: "text-sm",
  sm: "text-base",
  md: "text-lg",
  lg: "text-2xl",
  xl: "text-3xl",
};

/**
 * Bouncer lockup. Public headers and auth screens use the stacked layout:
 * the B icon sits on top with the "Bouncer" wordmark underneath.
 */
export function BouncerLogo({
  layout = "stacked",
  size = "md",
  className = "",
  markClassName = "",
  textClassName = "",
  label,
}) {
  const mark = <BouncerMark className={cx(MARK_SIZES[size] || MARK_SIZES.md, markClassName)} />;
  const wordmark = (
    <span
      className={cx(
        "font-black leading-none tracking-[-0.04em]",
        TEXT_SIZES[size] || TEXT_SIZES.md,
        textClassName
      )}
    >
      Bouncer
    </span>
  );

  if (layout === "mark") {
    return (
      <span className={cx("inline-flex", className)}>
        <BouncerMark
          className={cx(MARK_SIZES[size] || MARK_SIZES.md, markClassName)}
          label={label || "Bouncer"}
        />
      </span>
    );
  }

  if (layout === "inline") {
    return (
      <span className={cx("inline-flex items-center gap-2.5", className)}>
        {mark}
        {wordmark}
      </span>
    );
  }

  return (
    <span className={cx("inline-flex flex-col items-center gap-1.5", className)}>
      {mark}
      {wordmark}
    </span>
  );
}
