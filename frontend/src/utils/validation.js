export function validateRedirectUrl(value) {
  const trimmed = String(value || "").trim();
  if (!trimmed) return "";
  try {
    const parsed = new URL(trimmed);
    if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
      return "Redirect URL must be an absolute http(s) URL.";
    }
  } catch {
    return "Redirect URL must be an absolute http(s) URL.";
  }
  return "";
}

export function normalizeAllowedOrigins(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";

  const origins = [];
  const seen = new Set();
  for (const part of raw.split(",")) {
    const item = part.trim();
    if (!item) continue;
    if (item.includes("*")) {
      throw new Error(
        "Allowed origins must list explicit origins (scheme://host[:port]), not wildcards."
      );
    }
    let parsed;
    try {
      parsed = new URL(item);
    } catch {
      throw new Error(`"${item}" is not a valid origin. Use a value like https://store.example.`);
    }
    if (!["http:", "https:"].includes(parsed.protocol) || !parsed.hostname) {
      throw new Error(`"${item}" must use http:// or https://.`);
    }
    if (parsed.username || parsed.password) {
      throw new Error("Allowed origins must not include usernames or passwords.");
    }
    if (parsed.pathname !== "/" || parsed.search || parsed.hash) {
      throw new Error(
        `Allowed origins must be origins only (scheme://host[:port]) with no path, query, or fragment. Use "${parsed.origin}" instead of "${item}".`
      );
    }
    const origin = parsed.origin.toLowerCase();
    if (!seen.has(origin)) {
      seen.add(origin);
      origins.push(origin);
    }
  }
  return origins.join(", ");
}

export function validateAllowedOrigins(value) {
  try {
    normalizeAllowedOrigins(value);
    return "";
  } catch (error) {
    return error.message;
  }
}
