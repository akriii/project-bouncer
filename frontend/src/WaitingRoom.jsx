import { useState, useEffect, useRef, useCallback } from "react";
import { API_BASE } from "./utils/api";

const WS_BASE = API_BASE.replace(/^http/, "ws");

const LANE_INFO = {
  fast_lane: {
    kicker: "Fast lane",
    title: "Priority access",
    tone: "text-[#a2d4b3]",
    dot: "bg-[#a2d4b3]",
    detail:
      "Your pre-auth is verified. You'll move ahead of the standard queue when the drop opens.",
  },
  holding_pool: {
    kicker: "Holding pool",
    title: "Grand Shuffle pending",
    tone: "text-[#9dc3e6]",
    dot: "bg-[#9dc3e6]",
    detail:
      "Everyone who arrived early is held here and shuffled fairly the moment the drop goes live.",
  },
  auth_queue: {
    kicker: "Standard queue",
    title: "First in, first out",
    tone: "text-[#a5d2d8]",
    dot: "bg-[#a5d2d8]",
    detail:
      "You're in the standard waiting line. We'll move you forward as the queue clears.",
  },
};

function errorDetail(payload, status) {
  const detail = payload?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    return detail.map((item) => item?.msg || String(item)).join("; ");
  }
  return `Server returned ${status}`;
}

function BrandMark({ className = "h-5 w-5" }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden="true"
    >
      <path d="M5 20V10a7 7 0 0 1 14 0v10" strokeLinecap="round" />
      <path d="M9 20v-8a3 3 0 0 1 6 0v8" strokeLinecap="round" opacity="0.55" />
    </svg>
  );
}

export default function WaitingRoom() {
  const [status, setStatus] = useState("joining");
  const [position, setPosition] = useState(0);
  const [lane, setLane] = useState("");
  const [errorMessage, setErrorMessage] = useState("");

  const wsRef = useRef(null);
  const hasJoined = useRef(false);
  const finishedRef = useRef(false);
  const validatedReturnUrlRef = useRef("http://localhost:8001/checkout");
  const sessionInfoRef = useRef({ lane: "", sessionId: "" });
  const reconnectAttemptsRef = useRef(0);
  const reconnectTimerRef = useRef(null);
  const establishWebSocketRef = useRef(null);

  const redirectWithTicket = useCallback((ticket) => {
    finishedRef.current = true;
    setStatus("cleared");
    const targetUrl = validatedReturnUrlRef.current;
    try {
      const parsed = new URL(targetUrl);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        parsed.searchParams.set("bouncer_ticket", ticket);
        window.location.href = parsed.toString();
      } else {
        setStatus("error");
        setErrorMessage("Security error: Untrusted redirect protocol.");
      }
    } catch {
      window.location.href = `${targetUrl}?bouncer_ticket=${ticket}`;
    }
  }, []);

  const establishWebSocket = useCallback((targetLane, sessionId) => {
    if (finishedRef.current) return;

    const wsUrl = `${WS_BASE}/ws/waiting-room/${targetLane}/${sessionId}`;
    const ws = new WebSocket(wsUrl);
    const previousWs = wsRef.current;
    wsRef.current = ws;
    if (previousWs) {
      previousWs.close();
    }

    ws.onopen = () => {
      if (wsRef.current === ws) {
        reconnectAttemptsRef.current = 0;
      }
    };

    ws.onmessage = (event) => {
      if (wsRef.current !== ws) return;
      try {
        const wsData = JSON.parse(event.data);
        if (wsData.status === "waiting") {
          const nextLane = wsData.lane;
          if (nextLane && nextLane !== sessionInfoRef.current.lane) {
            // Tier 3 Go-Live moved this session from holding_pool to the
            // active queue. The backend validates the lane on reconnect, so
            // open a fresh socket for the new lane and drop the old one.
            sessionInfoRef.current = {
              ...sessionInfoRef.current,
              lane: nextLane,
            };
            setLane(nextLane);
            setPosition(wsData.position ?? 0);
            establishWebSocketRef.current?.(nextLane, sessionId);
            return;
          }
          if (wsData.position !== undefined) {
            setPosition(wsData.position);
          } else if (wsData.progress) {
            setPosition((prev) => {
              if (typeof prev === "number") {
                return Math.max(1, prev - wsData.progress);
              }
              return prev;
            });
          }
        } else if (wsData.status === "cleared") {
          wsRef.current = null;
          ws.close();
          redirectWithTicket(wsData.entry_ticket);
        } else if (wsData.status === "error") {
          finishedRef.current = true;
          setStatus("error");
          setErrorMessage(wsData.message || "An error occurred in waiting room.");
          wsRef.current = null;
          ws.close();
        }
      } catch (e) {
        console.error("Failed to parse websocket message", e);
      }
    };

    ws.onclose = () => {
      if (wsRef.current !== ws) return;
      wsRef.current = null;
      if (finishedRef.current) return;
      if (reconnectAttemptsRef.current >= 5) {
        finishedRef.current = true;
        setStatus("error");
        setErrorMessage("Lost connection to the waiting room. Please refresh or return to the store.");
        return;
      }
      reconnectAttemptsRef.current += 1;
      const delay = Math.min(1000 * Math.pow(2, reconnectAttemptsRef.current), 8000);
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = setTimeout(() => {
        if (
          !finishedRef.current &&
          wsRef.current === null &&
          sessionInfoRef.current.sessionId &&
          establishWebSocketRef.current
        ) {
          establishWebSocketRef.current(
            sessionInfoRef.current.lane,
            sessionInfoRef.current.sessionId
          );
        }
      }, delay);
    };

    ws.onerror = () => {
      // On error, let onclose handle reconnection
    };
  }, [redirectWithTicket]);

  useEffect(() => {
    establishWebSocketRef.current = establishWebSocket;
  }, [establishWebSocket]);

  useEffect(() => {
    if (hasJoined.current) return;
    hasJoined.current = true;

    const connectToBouncer = async () => {
      try {
        const headers = { "Content-Type": "application/json" };
        const urlParams = new URLSearchParams(window.location.search);
        let preAuthToken =
          urlParams.get("pre_auth_token") || urlParams.get("token");
        const preAuthAssertion = urlParams.get("pre_auth_assertion");
        const intentToken = urlParams.get("intent_token");
        const returnUrl = urlParams.get("return_to");
        const eventId = urlParams.get("event_id");
        const clientId = urlParams.get("client_id") || "default_client";

        // Remove tokens from the address bar/history as soon as they are read
        // so they do not leak via screenshots, history, or Referer headers.
        const cleanUrl = new URL(window.location.href);
        let stripped = false;
        for (const key of [
          "pre_auth_token",
          "pre_auth_assertion",
          "intent_token",
          "token",
        ]) {
          if (cleanUrl.searchParams.has(key)) {
            cleanUrl.searchParams.delete(key);
            stripped = true;
          }
        }
        if (stripped) {
          window.history.replaceState(
            window.history.state,
            "",
            `${cleanUrl.pathname}${cleanUrl.search}${cleanUrl.hash}`
          );
        }

        // Client-signed pre-auth assertions are exchanged here, on Bouncer's
        // waiting-room origin, so a storefront does not need CORS access to the
        // Bouncer API. The resulting fast-pass token is tenant-bound.
        if (!preAuthToken && preAuthAssertion) {
          const loginResponse = await fetch(`${API_BASE}/login`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: `Bearer ${preAuthAssertion}`,
            },
            body: JSON.stringify({ client_id: clientId }),
          });
          const loginData = await loginResponse.json().catch(() => ({}));
          if (!loginResponse.ok) {
            throw new Error(errorDetail(loginData, loginResponse.status));
          }
          if (!loginData.access_token) {
            throw new Error("Bouncer login did not return a fast-pass token.");
          }
          preAuthToken = loginData.access_token;
        }

        if (preAuthToken) {
          headers["Authorization"] = `Bearer ${preAuthToken}`;
        }
        if (intentToken) {
          headers["X-Intent-Token"] = intentToken;
        }

        const response = await fetch(`${API_BASE}/join`, {
          method: "POST",
          headers: headers,
          body: JSON.stringify({
            client_id: clientId,
            event_id: eventId || undefined,
            return_to: returnUrl || undefined,
          }),
        });

        if (!response.ok) {
          const errData = await response.json().catch(() => ({}));
          throw new Error(errorDetail(errData, response.status));
        }

        const data = await response.json();

        if (data.validated_return_to) {
          validatedReturnUrlRef.current = data.validated_return_to;
        }

        if (data.entry_ticket) {
          redirectWithTicket(data.entry_ticket);
          return;
        }

        setLane(data.lane);
        setPosition(data.initial_position);
        setStatus("waiting");

        sessionInfoRef.current = { lane: data.lane, sessionId: data.session_id };
        establishWebSocket(data.lane, data.session_id);
      } catch (err) {
        finishedRef.current = true;
        setStatus("error");
        setErrorMessage(err.message || "Failed to connect to Bouncer.");
      }
    };

    connectToBouncer();
  }, [establishWebSocket, redirectWithTicket]);

  useEffect(
    () => () => {
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      const ws = wsRef.current;
      wsRef.current = null;
      if (ws) ws.close();
    },
    []
  );

  const getEstimatedTime = () => {
    if (typeof position !== "number" || position === 0) return "Calculating...";

    const secondsPerUser = lane === "fast_lane" ? 0.02 : 0.05;
    const totalSeconds = position * secondsPerUser;

    if (totalSeconds < 60) return "Less than a minute";
    return `~${Math.ceil(totalSeconds / 60)} minutes`;
  };

  const info = LANE_INFO[lane] || LANE_INFO.auth_queue;

  return (
    <div className="relative flex min-h-screen flex-col overflow-hidden bg-black font-sans text-white">
      {/* Pitch-black stage with a faint slate glow and hairline edges */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_50%_0%,rgba(157,195,230,0.12),transparent_55%)]"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-white/20 to-transparent"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-x-0 bottom-0 h-px bg-gradient-to-r from-transparent via-white/10 to-transparent"
      />

      <header className="relative z-10 flex items-center justify-between px-6 py-6 sm:px-10 lg:px-14">
        <div className="flex items-center gap-2.5">
          <BrandMark className="h-5 w-5 text-[#9dc3e6]" />
          <span className="text-xl font-black tracking-tight text-white">Bouncer</span>
        </div>
        <span className="rounded-full border border-white/15 px-3 py-1 text-[10px] font-semibold uppercase tracking-[0.22em] text-white/55">
          Waiting Room
        </span>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center px-6 py-8 sm:px-10">
        <div className="w-full max-w-2xl">
          {/* AUTOMATIC LOADING STATE */}
          {status === "joining" && (
            <div className="flex flex-col items-center text-center">
              <div className="relative mb-8 h-10 w-10">
                <span className="absolute inset-0 rounded-full border border-white/15" />
                <span className="absolute inset-0 animate-spin rounded-full border border-transparent border-t-[#9dc3e6]" />
              </div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.28em] text-white/40">
                Connecting
              </p>
              <h1 className="mt-3 text-3xl font-bold tracking-tight text-white sm:text-4xl">
                Securing your place
              </h1>
              <p className="mt-3 max-w-sm text-sm leading-relaxed text-white/50">
                Authenticating and assigning your lane. This only takes a moment.
              </p>
            </div>
          )}

          {/* THE ACTIVE WAITING ROOM */}
          {status === "waiting" && (
            <div className="text-center">
              <div className="inline-flex items-center gap-2.5 rounded-full border border-white/12 bg-white/[0.03] px-4 py-1.5">
                <span className={`h-1.5 w-1.5 rounded-full ${info.dot}`} />
                <span className="text-[11px] font-semibold uppercase tracking-[0.22em] text-white/65">
                  {info.kicker}
                </span>
              </div>

              <p className="mt-12 text-[11px] font-semibold uppercase tracking-[0.3em] text-white/40">
                People ahead of you
              </p>
              <div className="mt-2 text-[clamp(5.5rem,20vw,11rem)] font-black leading-[0.85] tracking-[-0.06em] text-white tabular-nums">
                {typeof position === "number" ? position.toLocaleString() : position}
              </div>

              <div className="mx-auto mt-10 grid max-w-md grid-cols-2 divide-x divide-white/10 border-y border-white/10 py-5 text-left">
                <div className="pr-5">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-white/35">
                    Your lane
                  </p>
                  <p className="mt-1.5 text-sm font-semibold text-white">{info.title}</p>
                </div>
                <div className="pl-5">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-white/35">
                    Estimated wait
                  </p>
                  <p className={`mt-1.5 text-sm font-semibold ${info.tone}`}>
                    {lane === "holding_pool" ? "Starting soon" : getEstimatedTime()}
                  </p>
                </div>
              </div>

              <p className="mx-auto mt-8 max-w-md text-sm leading-relaxed text-white/50">
                {info.detail}
              </p>
              <p className="mx-auto mt-5 max-w-md text-xs leading-relaxed text-white/35">
                Keep this tab open and do not refresh. You&apos;ll be redirected automatically
                when it&apos;s your turn.
              </p>
            </div>
          )}

          {/* CLEARED STATE */}
          {status === "cleared" && (
            <div className="flex flex-col items-center text-center">
              <div className="mb-7 flex h-16 w-16 items-center justify-center rounded-full border border-[#a2d4b3]/35 bg-[#a2d4b3]/10">
                <svg
                  className="h-7 w-7 text-[#a2d4b3]"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                  aria-hidden="true"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth="2.5"
                    d="M5 13l4 4L19 7"
                  />
                </svg>
              </div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.28em] text-[#a2d4b3]">
                Access granted
              </p>
              <h1 className="mt-3 text-4xl font-black tracking-tight text-white sm:text-5xl">
                You&apos;re cleared.
              </h1>
              <p className="mt-4 max-w-sm text-sm leading-relaxed text-white/50">
                Taking you through to checkout now. Hold tight for a second.
              </p>
              <div className="relative mt-8 h-6 w-6">
                <span className="absolute inset-0 rounded-full border border-white/15" />
                <span className="absolute inset-0 animate-spin rounded-full border border-transparent border-t-white/80" />
              </div>
            </div>
          )}

          {/* ERROR STATE */}
          {status === "error" && (
            <div className="flex flex-col items-center text-center">
              <div className="mb-6 flex h-14 w-14 items-center justify-center rounded-full border border-[#efa79f]/35 bg-[#efa79f]/10">
                <span className="text-2xl font-black leading-none text-[#efa79f]">!</span>
              </div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.28em] text-[#efa79f]">
                Connection error
              </p>
              <h1 className="mt-3 text-4xl font-black tracking-tight text-white">
                We lost your place.
              </h1>
              <p className="mt-4 max-w-md text-sm leading-relaxed text-white/55">
                {errorMessage}
              </p>
              <p className="mt-3 max-w-md text-xs leading-relaxed text-white/35">
                Refresh this page to rejoin, or return to the store to start a fresh session.
              </p>
            </div>
          )}
        </div>
      </main>

      <footer className="relative z-10 flex flex-wrap items-center justify-between gap-2 px-6 pb-6 text-[10px] font-semibold uppercase tracking-[0.24em] text-white/30 sm:px-10 lg:px-14">
        <span>Protected by Bouncer</span>
      </footer>
    </div>
  );
}
