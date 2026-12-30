import { useEffect } from "react";
import WaitingRoom from "./WaitingRoom";
import AdminDashboard from "./AdminDashboard";
import ClientDashboard from "./ClientDashboard";
import { PublicSiteLayout } from "./components/publicLayout";
import { ArrowIcon, Eyebrow, LinkButton, Section } from "./components/publicUi";
import LandingPage from "./public/LandingPage";
import ProductsPage from "./public/ProductsPage";
import PricingPage from "./public/PricingPage";
import DocsPage from "./public/DocsPage";
import ContactPage from "./public/ContactPage";
import AuthPage from "./public/AuthPage";
import AuthCallbackPage from "./public/AuthCallbackPage";
import CheckoutPage from "./public/CheckoutPage";
import OnboardingPage from "./public/OnboardingPage";
import { normalizePath, useLocation } from "./utils/router";

const PAGE_TITLES = {
  "/": "Bouncer | Waiting room as a service",
  "/products": "Products | Bouncer",
  "/pricing": "Pricing | Bouncer",
  "/docs": "Docs | Bouncer",
  "/contact": "Contact | Bouncer",
  "/signup": "Create account | Bouncer",
  "/login": "Log in | Bouncer",
  "/checkout": "Checkout | Bouncer",
  "/onboarding": "Onboarding | Bouncer",
  "/auth/callback": "Signing in | Bouncer",
  "/waiting-room": "Waiting room | Bouncer",
  "/dashboard": "Client dashboard | Bouncer",
  "/client": "Client dashboard | Bouncer",
  "/admin": "Admin | Bouncer",
};

const LEGACY_WAITING_ROOM_PARAMS = [
  "client_id",
  "pre_auth_assertion",
  "pre_auth_token",
  "intent_token",
  "token",
  "return_to",
];

function isLegacyWaitingRoom(pathname, search) {
  if (pathname !== "/") return false;
  const params = new URLSearchParams(search);
  return LEGACY_WAITING_ROOM_PARAMS.some((key) => params.has(key));
}

function NotFoundPage() {
  return (
    <Section tone="light" className="py-20 sm:py-28">
      <div className="mx-auto max-w-xl text-center">
        <Eyebrow>Page not found</Eyebrow>
        <h1 className="mt-3 text-4xl font-black tracking-[-0.04em] text-paper-ink">
          This page does not exist.
        </h1>
        <p className="mt-4 text-base leading-relaxed text-paper-muted">
          Check the address, or use one of the links below to get back on track.
        </p>
        <div className="mt-8 flex flex-col justify-center gap-3 sm:flex-row">
          <LinkButton href="/" variant="primaryLight" size="lg">
            Back to home <ArrowIcon className="h-4 w-4" />
          </LinkButton>
          <LinkButton href="/pricing" variant="secondaryLight" size="lg">
            View pricing
          </LinkButton>
        </div>
      </div>
    </Section>
  );
}

function App() {
  const location = useLocation();
  const path = normalizePath(location.pathname);

  useEffect(() => {
    document.title = PAGE_TITLES[path] || "Bouncer";
  }, [path]);

  if (path === "/admin") {
    return <AdminDashboard />;
  }

  if (path === "/dashboard" || path === "/client") {
    return <ClientDashboard />;
  }

  if (path === "/waiting-room" || isLegacyWaitingRoom(path, location.search)) {
    return <WaitingRoom />;
  }

  let page;
  switch (path) {
    case "/":
      page = <LandingPage />;
      break;
    case "/products":
      page = <ProductsPage />;
      break;
    case "/pricing":
      page = <PricingPage />;
      break;
    case "/docs":
      page = <DocsPage />;
      break;
    case "/contact":
      page = <ContactPage />;
      break;
    case "/signup":
      page = <AuthPage mode="signup" />;
      break;
    case "/login":
      page = <AuthPage mode="login" />;
      break;
    case "/checkout":
      page = <CheckoutPage />;
      break;
    case "/onboarding":
      page = <OnboardingPage />;
      break;
    case "/auth/callback":
      page = <AuthCallbackPage />;
      break;
    default:
      page = <NotFoundPage />;
  }

  return <PublicSiteLayout pathname={path}>{page}</PublicSiteLayout>;
}

export default App;
