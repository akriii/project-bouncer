export function formatNumber(value) {
  const numeric = Number(value ?? 0);
  if (!Number.isFinite(numeric)) return "0";
  return numeric.toLocaleString();
}

export function formatDateTime(value) {
  if (!value) return "Not set";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function isoToDatetimeLocal(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (part) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

export function datetimeLocalToIso(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toISOString();
}

export function isTruthyFlag(value) {
  if (typeof value === "boolean") return value;
  return ["true", "1", "yes", "on"].includes(String(value ?? "").trim().toLowerCase());
}

export function stageTone(stage) {
  const normalized = String(stage || "").toLowerCase();
  if (normalized === "live") return "live";
  if (normalized.startsWith("pre-auth open")) return "info";
  if (normalized.startsWith("ready")) return "accent";
  if (normalized.startsWith("scheduled")) return "accent";
  return "neutral";
}

export function tierMeta(tier) {
  const map = {
    tier1_queue: { label: "Tier 1 · Queue", short: "T1 Queue", tone: "accent" },
    tier2_waf: { label: "Tier 2 · WAF", short: "T2 WAF", tone: "info" },
    tier3_lottery: { label: "Tier 3 · Lottery", short: "T3 Lottery", tone: "live" },
  };
  return map[tier] || { label: tier, short: tier, tone: "neutral" };
}
