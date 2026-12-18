import { useCallback, useEffect, useState } from "react";

function readHash(validSections, fallback) {
  const raw = window.location.hash.replace(/^#\/?/, "").split("?")[0];
  return validSections.includes(raw) ? raw : fallback;
}

/**
 * Dashboard section navigation synced to the URL hash so refreshing or sharing a
 * link keeps the user on the same sidebar page.
 */
export function useHashSection(validSections, fallback) {
  const [section, setSection] = useState(() => readHash(validSections, fallback));

  useEffect(() => {
    const onHashChange = () => setSection(readHash(validSections, fallback));
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [validSections, fallback]);

  const selectSection = useCallback(
    (next) => {
      if (!validSections.includes(next)) return;
      if (readHash(validSections, fallback) !== next) {
        window.location.hash = next;
      }
      setSection(next);
    },
    [validSections, fallback]
  );

  return [section, selectSection];
}
