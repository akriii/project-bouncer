export function cx(...parts) {
  return parts.filter(Boolean).join(" ");
}

export const inputClass =
  "w-full rounded-lg border border-line-strong/70 bg-canvas-deep/70 px-3 py-2 text-sm text-ink placeholder:text-subtle outline-none transition focus:border-accent focus:ring-2 focus:ring-accent/25 disabled:cursor-not-allowed disabled:opacity-60";

export const selectClass = `${inputClass} appearance-none`;

export const textareaClass = `${inputClass} min-h-24 resize-y`;
