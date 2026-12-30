import { createElement, useEffect, useState } from "react";

const NAVIGATION_EVENT = "bouncer:navigate";

export function normalizePath(pathname) {
  return String(pathname || "/").replace(/\/+$/, "") || "/";
}

function readLocation() {
  return {
    pathname: normalizePath(window.location.pathname),
    search: window.location.search,
    hash: window.location.hash,
  };
}

export function navigate(to, { replace = false } = {}) {
  if (!to) return;
  if (replace) {
    window.history.replaceState({}, "", to);
  } else {
    window.history.pushState({}, "", to);
  }
  window.dispatchEvent(new Event(NAVIGATION_EVENT));
  window.scrollTo({ top: 0, left: 0 });
}

export function useLocation() {
  const [location, setLocation] = useState(readLocation);

  useEffect(() => {
    const sync = () => setLocation(readLocation());
    window.addEventListener("popstate", sync);
    window.addEventListener(NAVIGATION_EVENT, sync);
    return () => {
      window.removeEventListener("popstate", sync);
      window.removeEventListener(NAVIGATION_EVENT, sync);
    };
  }, []);

  return location;
}

export function Link({ href, onClick, children, ...props }) {
  const handleClick = (event) => {
    onClick?.(event);
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey ||
      props.target === "_blank" ||
      props.download ||
      !href
    ) {
      return;
    }
    if (/^(https?:|mailto:|tel:)/i.test(href)) return;
    event.preventDefault();
    navigate(href);
  };

  return createElement("a", { href, onClick: handleClick, ...props }, children);
}

export function buildQuery(params) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function safeNextPath(raw, fallback = "/pricing") {
  if (!raw || typeof raw !== "string") return fallback;
  // Only allow same-origin absolute paths. "//host" and "https://host" are rejected.
  if (!raw.startsWith("/") || raw.startsWith("//")) return fallback;
  return raw;
}
