import { useEffect, useRef } from "react";

/**
 * Runs `callback` immediately and then on an interval, pausing while the tab is
 * hidden. The latest callback is always used so it can capture fresh state.
 */
export function usePolling(callback, intervalMs, enabled = true) {
  const callbackRef = useRef(callback);

  useEffect(() => {
    callbackRef.current = callback;
  }, [callback]);

  useEffect(() => {
    if (!enabled) return undefined;

    let stopped = false;
    let running = false;
    let timer = null;

    const schedule = () => {
      if (stopped) return;
      timer = setTimeout(run, intervalMs);
    };

    const run = async () => {
      if (stopped || running) return;
      running = true;
      try {
        if (!document.hidden) {
          await callbackRef.current();
        }
      } catch {
        // Each caller handles and displays its own request errors.
      } finally {
        running = false;
        schedule();
      }
    };

    run();

    const onVisibility = () => {
      if (!document.hidden) {
        clearTimeout(timer);
        run();
      }
    };

    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled, intervalMs]);
}
