import { useEffect, useState } from "react";
import { cx } from "../utils/styles";

/**
 * DuitNow QR thumbnail with a click-to-enlarge lightbox.
 * Theme "light" is for public paper pages; "dark" matches dashboard surfaces.
 */
export function QrCodeImage({
  src,
  alt = "DuitNow QR payment code",
  theme = "dark",
  className = "",
}) {
  const [open, setOpen] = useState(false);
  const isLight = theme === "light";

  useEffect(() => {
    if (!open) return undefined;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  if (!src) return null;

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={`${alt}. Click to enlarge.`}
        title="Click to enlarge"
        className={cx(
          "group mt-3 inline-flex max-w-full cursor-zoom-in flex-col items-start rounded-xl border p-2.5 text-left transition focus:outline-none focus-visible:ring-2",
          isLight
            ? "border-paper-line bg-paper-raised hover:border-brand/60 focus-visible:ring-brand/35"
            : "border-line-strong/45 bg-canvas-deep/35 hover:border-accent/60 focus-visible:ring-accent/45",
          className
        )}
      >
        <img
          src={src}
          alt={alt}
          className="h-64 w-auto max-w-full rounded-lg bg-white object-contain transition duration-200 group-hover:scale-[1.02] sm:h-72"
        />
        <span
          className={cx(
            "mt-2 inline-flex items-center gap-1.5 px-0.5 text-xs font-bold",
            isLight ? "text-brand" : "text-accent"
          )}
        >
          <svg
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="h-3.5 w-3.5"
            aria-hidden="true"
          >
            <circle cx="11" cy="11" r="7" />
            <path d="m20 20-3.5-3.5M11 8v6M8 11h6" />
          </svg>
          Click to enlarge
        </span>
      </button>

      {open ? (
        <div
          className="fixed inset-0 z-[90] flex items-center justify-center bg-[#0d141c]/80 p-3 backdrop-blur-sm sm:p-6"
          onClick={() => setOpen(false)}
          role="presentation"
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label={`${alt} enlarged`}
            className={cx(
              "flex max-h-[94vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border shadow-2xl",
              isLight
                ? "border-paper-line bg-paper-raised shadow-paper-ink/25"
                : "border-line-strong/60 bg-surface shadow-black/50"
            )}
            onClick={(event) => event.stopPropagation()}
          >
            <div
              className={cx(
                "flex items-center justify-between gap-4 border-b px-4 py-3 sm:px-5",
                isLight ? "border-paper-line" : "border-line/60"
              )}
            >
              <p
                className={cx(
                  "text-sm font-bold sm:text-base",
                  isLight ? "text-paper-ink" : "text-ink"
                )}
              >
                Scan this DuitNow QR code
              </p>
              <button
                type="button"
                autoFocus
                onClick={() => setOpen(false)}
                aria-label="Close enlarged QR code"
                className={cx(
                  "rounded-lg px-2.5 py-1 text-xl leading-none transition",
                  isLight
                    ? "text-paper-muted hover:bg-paper hover:text-paper-ink"
                    : "text-muted hover:bg-surface-raised hover:text-ink"
                )}
              >
                ×
              </button>
            </div>

            <div className="min-h-0 flex-1 overflow-auto p-3 sm:p-5">
              <div className="flex items-center justify-center rounded-xl bg-white p-3 sm:p-5">
                <img
                  src={src}
                  alt={alt}
                  className="block max-h-[72vh] w-auto max-w-full object-contain"
                />
              </div>
            </div>

            <p
              className={cx(
                "border-t px-4 py-2.5 text-xs leading-relaxed sm:px-5",
                isLight ? "border-paper-line text-paper-muted" : "border-line/60 text-muted"
              )}
            >
              Click outside or press Escape to close.
            </p>
          </div>
        </div>
      ) : null}
    </>
  );
}
