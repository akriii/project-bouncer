import { useEffect, useRef, useState } from "react";
import { BouncerLogo } from "../components/BouncerLogo";
import { ArrowIcon, LinkButton, PublicNotice, Section, Spinner } from "../components/publicUi";
import { completeAuthCallback } from "../utils/publicAuth";
import { navigate, safeNextPath, useLocation } from "../utils/router";

export default function AuthCallbackPage() {
  const location = useLocation();
  const initialParams = new URLSearchParams(location.search);
  const initialOauthError =
    initialParams.get("error_description") || initialParams.get("error");
  const [status, setStatus] = useState(initialOauthError ? "error" : "working");
  const [error, setError] = useState(
    initialOauthError ? String(initialOauthError).replace(/\+/g, " ") : ""
  );
  const handledRef = useRef(false);

  useEffect(() => {
    if (handledRef.current) return;
    handledRef.current = true;

    if (initialOauthError) return;

    const params = new URLSearchParams(location.search);
    const next = safeNextPath(params.get("next"), "/pricing");

    completeAuthCallback()
      .then((user) => {
        if (!user) {
          setStatus("error");
          setError("We could not find a signed in account. Request a new link and try again.");
          return;
        }
        setStatus("done");
        navigate(next, { replace: true });
      })
      .catch((err) => {
        setStatus("error");
        setError(err?.message || "Could not finish signing in. Try again.");
      });
  }, [location.search, initialOauthError]);

  return (
    <Section tone="light" className="py-16 sm:py-24">
      <div className="mx-auto max-w-xl rounded-3xl border border-paper-line bg-paper-raised p-7 text-center shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-9">
        <div className="mx-auto flex justify-center">
          <BouncerLogo
            layout="stacked"
            size="md"
            className="text-brand"
            textClassName="text-paper-ink"
          />
        </div>

        {status === "error" ? (
          <>
            <h1 className="mt-6 text-2xl font-black tracking-[-0.03em] text-paper-ink">
              Sign in could not be completed.
            </h1>
            <PublicNotice tone="error" className="mt-4 text-left">
              {error}
            </PublicNotice>
            <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
              <LinkButton href="/login" variant="primaryLight" size="lg">
                Back to log in <ArrowIcon className="h-4 w-4" />
              </LinkButton>
              <LinkButton href="/" variant="secondaryLight" size="lg">
                Return home
              </LinkButton>
            </div>
          </>
        ) : (
          <>
            <div className="mt-6 flex justify-center">
              <Spinner className="h-7 w-7 text-brand" />
            </div>
            <h1 className="mt-4 text-2xl font-black tracking-[-0.03em] text-paper-ink">
              Finishing sign in
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-paper-muted">
              Checking your link and sending you to the next step.
            </p>
          </>
        )}
      </div>
    </Section>
  );
}
