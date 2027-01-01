import { useEffect, useState } from "react";
import { BouncerLogo } from "../components/BouncerLogo";
import {
  ActionButton,
  ArrowIcon,
  CheckIcon,
  Eyebrow,
  FormField,
  LinkButton,
  PublicNotice,
  Section,
  Spinner,
  publicInputClass,
} from "../components/publicUi";
import { continuationFor, useAccountState } from "../utils/saasState";
import {
  clearPendingPreviewMagicLink,
  continuePreviewMagicLink,
  isSupabaseConfigured,
  sendMagicLink,
  signInWithGoogle,
  signOutUser,
  usePublicAuth,
} from "../utils/publicAuth";
import { buildQuery, Link, navigate, safeNextPath, useLocation } from "../utils/router";
import {
  nextStepForAccount,
  setSelectedPlan,
} from "../utils/saasState";
import { PLAN_BY_ID } from "./content";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M21.6 12.2c0-.7-.1-1.3-.2-2H12v3.8h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.7 3-4.3 3-7.3Z"
      />
      <path
        fill="#34A853"
        d="M12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.5c-.9.6-2 1-3.4 1a5.9 5.9 0 0 1-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22Z"
      />
      <path
        fill="#FBBC05"
        d="M6.4 14a6 6 0 0 1 0-3.8V7.6H3.1a10 10 0 0 0 0 8.8L6.4 14Z"
      />
      <path
        fill="#EA4335"
        d="M12 6.1c1.5 0 2.8.5 3.8 1.5l2.8-2.8A9.8 9.8 0 0 0 12 2a10 10 0 0 0-8.9 5.6l3.3 2.6A5.9 5.9 0 0 1 12 6.1Z"
      />
    </svg>
  );
}

function AuthLoading() {
  return (
    <Section tone="light" className="py-20">
      <div className="mx-auto flex max-w-md flex-col items-center text-center">
        <Spinner className="h-7 w-7 text-brand" />
        <p className="mt-4 text-sm font-semibold text-paper-muted">Checking your session</p>
      </div>
    </Section>
  );
}

function AuthLeftPanel({ mode, plan }) {
  const isSignup = mode === "signup";
  const points = [
    "A fair waiting room that releases visitors at a safe speed",
    "Automatic filtering for scraper and bot traffic",
    "A Grand Shuffle for drops where early camping should not win",
  ];

  return (
    <div className="relative overflow-hidden rounded-3xl border border-line/40 bg-canvas-deep p-7 text-ink shadow-2xl shadow-black/20 sm:p-9">
      <div className="public-grid-dark pointer-events-none absolute inset-0" aria-hidden="true" />
      <div className="public-hero-glow pointer-events-none absolute inset-0" aria-hidden="true" />
      <div className="relative flex h-full flex-col">
        <div className="flex justify-start">
          <BouncerLogo
            layout="stacked"
            size="lg"
            className="text-accent"
            textClassName="text-ink"
          />
        </div>

        <div className="mt-8">
          <span className="inline-flex items-center gap-2 rounded-full border border-accent/30 bg-accent/10 px-3 py-1 text-[10px] font-bold uppercase tracking-[0.18em] text-accent">
            {isSignup ? "Create your account" : "Welcome back"}
          </span>
          <h1 className="mt-4 text-3xl font-black leading-[1.08] tracking-[-0.04em] text-ink sm:text-[2.35rem]">
            {isSignup
              ? "Start protecting your next high traffic moment."
              : "Sign in to manage your drops."}
          </h1>
          <p className="mt-4 text-[15px] leading-relaxed text-muted">
            {isSignup
              ? "Create a Bouncer account with Google or an email magic link. You will choose a plan next and complete onboarding after payment is approved."
              : "Use the same Google account or email magic link you signed up with. Existing dashboard logins still use your client ID and secret key."}
          </p>
        </div>

        <ul className="mt-7 space-y-3">
          {points.map((point) => (
            <li key={point} className="flex items-start gap-3 text-sm leading-relaxed text-muted">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-accent/15 text-accent">
                <CheckIcon className="h-3 w-3" />
              </span>
              {point}
            </li>
          ))}
        </ul>

        {plan ? (
          <div className="mt-auto pt-8">
            <div className="rounded-2xl border border-accent/30 bg-surface/75 p-4">
              <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-accent">
                Selected plan
              </p>
              <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-lg font-black text-ink">{plan.name}</p>
                <p className="text-xs font-semibold text-muted">{plan.tier}</p>
              </div>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">{plan.summary}</p>
              <p className="mt-3 text-xs font-semibold text-subtle">
                RM{plan.priceMyr} per month · ≈ USD {plan.usdEstimate} estimate
              </p>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default function AuthPage({ mode = "signup" }) {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  const planParam = params.get("plan") || "";
  const plan = PLAN_BY_ID[planParam] || null;
  const requestedNext = safeNextPath(params.get("next"), "");
  const isSignup = mode === "signup";

  const { user, loading } = usePublicAuth();
  const accountState = useAccountState(user);

  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [sent, setSent] = useState(null);

  const redirectNext = requestedNext || (plan ? `/pricing?plan=${encodeURIComponent(plan.id)}` : "/pricing");

  useEffect(() => {
    if (!user || !plan) return;
    if (accountState.planId !== plan.id) {
      setSelectedPlan(user, plan.id);
    }
  }, [user, plan, accountState.planId]);

  const finishAuth = (signedInUser) => {
    if (plan) {
      setSelectedPlan(signedInUser, plan.id);
      navigate(`/pricing?plan=${encodeURIComponent(plan.id)}`);
      return;
    }
    if (requestedNext) {
      navigate(requestedNext);
      return;
    }
    if (mode === "login") {
      navigate(nextStepForAccount(signedInUser));
      return;
    }
    navigate("/pricing");
  };

  const handleGoogle = async () => {
    setError("");
    setBusy("google");
    try {
      const result = await signInWithGoogle({ next: redirectNext });
      if (result?.redirecting) return;
      if (result?.user) finishAuth(result.user);
    } catch (err) {
      setError(err?.message || "Could not start Google sign in. Try again.");
    } finally {
      setBusy("");
    }
  };

  const handleEmailSubmit = async (event) => {
    event.preventDefault();
    const trimmed = email.trim().toLowerCase();
    if (!trimmed || !EMAIL_PATTERN.test(trimmed)) {
      setError("Enter a valid email address first.");
      return;
    }
    setError("");
    setBusy("email");
    try {
      const result = await sendMagicLink(trimmed, { next: redirectNext });
      setSent(result);
    } catch (err) {
      setError(err?.message || "Could not send the magic link. Try again.");
    } finally {
      setBusy("");
    }
  };

  const handleResend = async () => {
    if (!sent?.email) return;
    setError("");
    setBusy("email");
    try {
      const result = await sendMagicLink(sent.email, { next: redirectNext });
      setSent(result);
    } catch (err) {
      setError(err?.message || "Could not send a new link. Try again.");
    } finally {
      setBusy("");
    }
  };

  const handlePreviewOpen = () => {
    setError("");
    try {
      const signedInUser = continuePreviewMagicLink();
      finishAuth(signedInUser);
    } catch (err) {
      setError(err?.message || "Request a new magic link first.");
      setSent(null);
    }
  };

  const handleUseDifferentEmail = () => {
    clearPendingPreviewMagicLink();
    setSent(null);
    setError("");
  };

  if (loading) return <AuthLoading />;

  if (user) {
    const continuation = continuationFor(accountState, user);
    return (
      <Section tone="light" className="py-14 sm:py-20">
        <div className="mx-auto max-w-xl rounded-3xl border border-paper-line bg-paper-raised p-7 text-center shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-9">
          <div className="mx-auto flex justify-center">
            <BouncerLogo
              layout="stacked"
              size="md"
              className="text-brand"
              textClassName="text-paper-ink"
            />
          </div>
          <Eyebrow className="mt-6">Already signed in</Eyebrow>
          <h1 className="mt-3 text-2xl font-black tracking-[-0.03em] text-paper-ink sm:text-3xl">
            {user.name}
          </h1>
          <p className="mt-2 break-all text-sm text-paper-muted">{user.email}</p>
          {accountState.planId && PLAN_BY_ID[accountState.planId] ? (
            <p className="mt-4 inline-flex items-center gap-2 rounded-full border border-paper-line bg-paper px-3 py-1.5 text-xs font-semibold text-paper-muted">
              {PLAN_BY_ID[accountState.planId].name}
              <span className="text-paper-subtle">
                {user?.preview
                  ? accountState.onboardingComplete
                    ? "Ready"
                    : accountState.paymentStatus === "paid"
                      ? "Paid, awaiting onboarding"
                      : "Payment pending"
                  : "Continue setup in checkout"}
              </span>
            </p>
          ) : null}
          <div className="mt-7 flex flex-col gap-3 sm:flex-row sm:justify-center">
            <LinkButton href={continuation.href} variant="primaryLight" size="lg">
              {continuation.label} <ArrowIcon className="h-4 w-4" />
            </LinkButton>
            <ActionButton
              variant="secondaryLight"
              size="lg"
              onClick={() => signOutUser()}
            >
              Sign out
            </ActionButton>
          </div>
        </div>
      </Section>
    );
  }

  const switchHref = `${isSignup ? "/login" : "/signup"}${buildQuery({
    plan: plan?.id,
    next: requestedNext || undefined,
  })}`;

  return (
    <Section tone="light" className="py-12 sm:py-16 lg:py-20">
      <div className="grid gap-7 lg:grid-cols-[0.95fr_1.05fr] lg:items-stretch">
        <AuthLeftPanel mode={mode} plan={plan} />

        <div className="rounded-3xl border border-paper-line bg-paper-raised p-6 shadow-[0_22px_55px_rgba(20,33,49,0.08)] sm:p-8 lg:p-9">
          <Eyebrow>{isSignup ? "Sign up" : "Log in"}</Eyebrow>
          <h2 className="mt-3 text-2xl font-black tracking-[-0.03em] text-paper-ink sm:text-3xl">
            {isSignup ? "Create your Bouncer account" : "Welcome back to Bouncer"}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-paper-muted">
            {isSignup
              ? "Use Google or an email magic link. No password is needed."
              : "Use Google or an email magic link to access your account and continue where you left off."}
          </p>

          {!isSupabaseConfigured ? (
            <PublicNotice tone="warning" title="Preview mode is active" className="mt-5">
              Supabase Auth is not configured in this environment. Google and magic link sign in run
              locally so you can test the full screen flow. No email is sent and no live account is
              created.
            </PublicNotice>
          ) : null}

          {error ? (
            <PublicNotice tone="error" className="mt-5">
              {error}
            </PublicNotice>
          ) : null}

          {sent ? (
            <div className="mt-6 rounded-2xl border border-brand/25 bg-brand-soft p-5">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand text-white">
                  <CheckIcon className="h-4 w-4" />
                </span>
                <div>
                  <h2 className="text-lg font-bold text-paper-ink">
                    {sent.preview ? "Preview sign in ready" : "Check your email"}
                  </h2>
                  <p className="mt-1 text-sm leading-relaxed text-paper-muted">
                    {sent.preview ? (
                      <>
                        Preview mode does not send email. Continue as{" "}
                        <strong className="text-paper-ink">{sent.email}</strong> with the button
                        below.
                      </>
                    ) : (
                      <>
                        We sent a sign in link to <strong className="text-paper-ink">{sent.email}</strong>.
                        Open the link on this device to finish signing in.
                      </>
                    )}
                  </p>
                </div>
              </div>

              {sent.preview ? (
                <ActionButton
                  variant="primaryLight"
                  size="lg"
                  className="mt-5 w-full"
                  onClick={handlePreviewOpen}
                >
                  Open preview link <ArrowIcon className="h-4 w-4" />
                </ActionButton>
              ) : null}

              <div className="mt-4 flex flex-wrap items-center gap-3">
                <ActionButton
                  variant="secondaryLight"
                  size="sm"
                  loading={busy === "email"}
                  onClick={handleResend}
                >
                  Send a new link
                </ActionButton>
                <button
                  type="button"
                  onClick={handleUseDifferentEmail}
                  className="text-sm font-semibold text-brand transition hover:text-brand-strong"
                >
                  Use a different email
                </button>
              </div>
            </div>
          ) : (
            <>
              <ActionButton
                variant="secondaryLight"
                size="lg"
                className="mt-6 w-full"
                loading={busy === "google"}
                disabled={Boolean(busy)}
                onClick={handleGoogle}
              >
                {busy !== "google" ? <GoogleIcon /> : null}
                Continue with Google
              </ActionButton>

              <div className="my-6 flex items-center gap-3">
                <span className="h-px flex-1 bg-paper-line" />
                <span className="text-[11px] font-bold uppercase tracking-[0.16em] text-paper-subtle">
                  or use email
                </span>
                <span className="h-px flex-1 bg-paper-line" />
              </div>

              <form onSubmit={handleEmailSubmit} className="space-y-4" noValidate>
                <FormField
                  label="Email address"
                  htmlFor="auth-email"
                  hint="We will send a short lived sign in link. No password is needed."
                >
                  <input
                    id="auth-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    inputMode="email"
                    placeholder="you@store.example"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    className={publicInputClass}
                  />
                </FormField>
                <ActionButton
                  type="submit"
                  variant="primaryLight"
                  size="lg"
                  className="w-full"
                  loading={busy === "email"}
                  disabled={Boolean(busy)}
                >
                  Email me a magic link
                </ActionButton>
              </form>
            </>
          )}

          <p className="mt-7 border-t border-paper-line pt-5 text-center text-sm text-paper-muted">
            {isSignup ? "Already have an account?" : "New to Bouncer?"}{" "}
            <Link href={switchHref} className="font-bold text-brand transition hover:text-brand-strong">
              {isSignup ? "Log in" : "Create an account"}
            </Link>
          </p>
        </div>
      </div>
    </Section>
  );
}
