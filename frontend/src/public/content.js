export const BRAND = {
  name: "Bouncer",
  tagline: "Waiting room as a service",
  description:
    "Bouncer protects checkout during traffic spikes. It holds visitors fairly, blocks bots, and releases real buyers at a safe speed.",
};

export const NAV_LINKS = [
  { label: "Home", href: "/" },
  { label: "Products", href: "/products" },
  { label: "Pricing", href: "/pricing" },
  { label: "Docs", href: "/docs" },
  { label: "Contact", href: "/contact" },
];

export const CONTACT_DETAILS = {
  website: {
    label: "Website",
    value: "akriii.github.io",
    href: "https://akriii.github.io/",
    description: "Portfolio, projects, and notes about building Bouncer.",
  },
  phone: {
    label: "Phone",
    value: "+60 11-3588 5638",
    href: "tel:+601135885638",
    description: "Weekdays, 9am to 6pm Malaysia time.",
  },
  email: {
    label: "Email",
    value: "mrakri15@gmail.com",
    href: "mailto:mrakri15@gmail.com",
    description: "Best for partnerships, support, and setup questions.",
  },
  linkedin: {
    label: "LinkedIn",
    value: "linkedin.com/in/akmal-fikri-331a36275",
    href: "https://www.linkedin.com/in/akmal-fikri-331a36275/",
    description: "Short updates and notes about building Bouncer.",
  },
};

export const TIERS = [
  {
    id: "tier1_queue",
    flag: "tier1_queue",
    number: "01",
    tierLabel: "Tier 1",
    name: "Digital Dam",
    short: "Waiting room and controlled release",
    summary:
      "A fair waiting room that releases visitors to checkout at a speed your site can handle.",
    problem:
      "Thousands of visitors hit checkout at the same moment. The database slows down, payments time out, and real buyers see error pages.",
    solution:
      "Bouncer holds visitors in an orderly queue and lets them through at a steady rate you control.",
    features: [
      "First in, first out waiting line",
      "Live position updates in the browser",
      "Preauthentication fast pass",
      "Controlled release rate",
      "Signed entry tickets",
    ],
    scenario: {
      title: "Limited sneaker release",
      body: "A store gets 20,000 visitors in the first minute. Bouncer keeps them in line and sends buyers to checkout at a safe pace.",
    },
    bestFor:
      "Product drops, ticket sales, and any page that slows down when too many people arrive.",
    integration:
      "Redirect visitors to your Bouncer waiting room and verify the entry ticket before checkout.",
    accent: "accent",
  },
  {
    id: "tier2_waf",
    flag: "tier2_waf",
    number: "02",
    tierLabel: "Tier 2",
    name: "Bot Shield",
    short: "Bot and abuse protection",
    summary:
      "Filters automated scripts, scraper traffic, and abusive request bursts before they fill your queue.",
    problem:
      "Scalper bots flood the queue with fake requests. They consume capacity and make real visitors wait longer.",
    solution:
      "Bouncer checks the browser context, blocks known scraper signatures, and limits repeated requests from the same address.",
    features: [
      "Known bot signature blocking",
      "Browser context checks",
      "Per address request limits",
      "Works with or without the waiting room",
      "Rejected bot metrics",
    ],
    scenario: {
      title: "Scripted ticket rush",
      body: "A ticket bot tries to send thousands of requests from a script. Bouncer rejects the scripted traffic before it fills the waiting room.",
    },
    bestFor:
      "Any site that expects automated abuse or wants a simple first line of defense.",
    integration:
      "No storefront code is needed. Bouncer applies the checks automatically when visitors arrive.",
    accent: "info",
  },
  {
    id: "tier3_lottery",
    flag: "tier3_lottery",
    number: "03",
    tierLabel: "Tier 3",
    name: "Fair Drop",
    short: "Fair lottery and signed visitor intent",
    summary:
      "A holding pool and Grand Shuffle that remove the advantage of arriving early just to camp.",
    problem:
      "Scalpers open the page hours early and hold a place in line. Real fans who arrive at the announced time start far behind.",
    solution:
      "Bouncer holds early arrivals in an unordered pool. When you go live, everyone is shuffled fairly into the queue.",
    features: [
      "Signed visitor intent token",
      "Single use replay protection",
      "Unordered holding pool",
      "Grand Shuffle at go live",
      "Fair release into the waiting room or direct checkout",
    ],
    scenario: {
      title: "Concert ticket sale",
      body: "A promoter opens a holding pool two hours before the sale. At sale time, the Grand Shuffle places everyone into the queue without rewarding early campers.",
    },
    bestFor:
      "High demand tickets, limited products, and drops where fair access matters as much as speed.",
    integration:
      "Sign a short lived intent token in your backend and send it with each visitor.",
    accent: "live",
  },
];

export const SCENARIO_GROUPS = [
  {
    id: "planned",
    label: "Planned high traffic",
    title: "The spike is on the calendar. The risk is still real.",
    description:
      "You know the date and time. Thousands of people also know it. Bouncer turns one overwhelming moment into a steady stream.",
    tone: "light",
    items: [
      {
        tag: "Events",
        title: "Concert ticket sales",
        body: "Fans arrive at the same second and bots try to grab the front of the line. Bouncer keeps the queue fair and protects the payment page.",
      },
      {
        tag: "Retail",
        title: "Limited sneaker and product drops",
        body: "A small inventory attracts far more visitors than the store can handle. Controlled release keeps checkout responsive.",
      },
      {
        tag: "Ecommerce",
        title: "Flash sales and viral promotions",
        body: "A campaign goes live and traffic jumps ten times higher than usual. Bouncer absorbs the spike before it reaches the store.",
      },
      {
        tag: "University",
        title: "Course registration opens",
        body: "Thousands of students log in at the published time. Bouncer holds them in a fair line so the registration system does not crash.",
      },
      {
        tag: "Education",
        title: "Scholarship and intake applications",
        body: "An application window opens for a limited number of places. Bouncer keeps the site stable while applications arrive.",
      },
    ],
  },
  {
    id: "unplanned",
    label: "Unplanned high traffic",
    title: "The spike is a surprise. The crash does not have to be.",
    description:
      "Sometimes a result page, a viral post, or a booking window brings a crowd you did not plan for. Bouncer becomes the buffer in front of your site.",
    tone: "white",
    items: [
      {
        tag: "University",
        title: "Exam results release",
        body: "Every student refreshes the results portal at once. Bouncer queues visitors so the portal stays reachable for everyone.",
      },
      {
        tag: "Healthcare",
        title: "Clinic and appointment booking",
        body: "A limited number of appointment slots opens and the booking page slows to a stop. Bouncer meters access until demand settles.",
      },
      {
        tag: "Public service",
        title: "Government or council application portal",
        body: "A public notice sends thousands of people to one form. Bouncer keeps the form available and blocks scripted submissions.",
      },
      {
        tag: "Social media",
        title: "A post goes viral",
        body: "A product or announcement spreads faster than expected. Bouncer protects the store while the crowd is at its peak.",
      },
      {
        tag: "Box office",
        title: "A surprise event announcement",
        body: "Tickets go on sale with little warning. Bouncer starts protecting checkout immediately, without a long setup.",
      },
    ],
  },
];

export const HOW_IT_WORKS = [
  {
    step: "01",
    title: "Visitors arrive",
    body: "Send traffic to your Bouncer waiting room. We absorb the crowd so your checkout does not have to.",
  },
  {
    step: "02",
    title: "Bouncer checks and organizes",
    body: "Real visitors enter a fair line or holding pool. Automated scripts and abusive traffic are filtered out.",
  },
  {
    step: "03",
    title: "Real buyers move through",
    body: "Visitors are released to checkout at a safe speed with a signed ticket that proves they passed through Bouncer.",
  },
];

export const PLANS = [
  {
    id: "tier1",
    name: "Digital Dam",
    tier: "Tier 1",
    tiers: ["tier1_queue"],
    priceMyr: 59,
    usdEstimate: 14,
    cadence: "monthly",
    summary: "The waiting room that keeps checkout alive during a traffic spike.",
    features: [
      "Fair first in, first out queue",
      "Live position updates",
      "Preauthentication fast pass",
      "Controlled release rate",
      "Signed entry tickets",
      "Client dashboard and metrics",
    ],
    cta: "Choose Digital Dam",
    highlighted: false,
  },
  {
    id: "tier2",
    name: "Bot Shield",
    tier: "Tier 2",
    tiers: ["tier2_waf"],
    priceMyr: 79,
    usdEstimate: 19,
    cadence: "monthly",
    summary: "Automatic filtering that keeps scripts and abuse away from your drop.",
    features: [
      "Bot signature blocking",
      "Browser context checks",
      "Per address request limits",
      "Rejected bot metrics",
      "Immediate ticket for clean visitors",
      "No storefront code needed",
    ],
    cta: "Choose Bot Shield",
    highlighted: false,
  },
  {
    id: "tier3",
    name: "Fair Drop",
    tier: "Tier 3",
    tiers: ["tier3_lottery"],
    priceMyr: 99,
    usdEstimate: 24,
    cadence: "monthly",
    summary: "A holding pool and Grand Shuffle for drops where fairness is the point.",
    features: [
      "Signed visitor intent token",
      "Single use replay protection",
      "Unordered holding pool",
      "Grand Shuffle at go live",
      "Works with or without the waiting room",
      "Client dashboard and metrics",
    ],
    cta: "Choose Fair Drop",
    highlighted: false,
  },
  {
    id: "complete",
    name: "Complete Protection",
    tier: "All tiers",
    tiers: ["tier1_queue", "tier2_waf", "tier3_lottery"],
    priceMyr: 189,
    usdEstimate: 45,
    cadence: "monthly",
    summary: "Everything Bouncer offers, combined for the highest demand drops.",
    features: [
      "Everything in Digital Dam",
      "Everything in Bot Shield",
      "Everything in Fair Drop",
      "Best for public ticket and product drops",
      "One dashboard for every layer",
      "Priority support by email",
    ],
    cta: "Choose Complete Protection",
    highlighted: true,
  },
];

export const PLAN_BY_ID = Object.fromEntries(PLANS.map((plan) => [plan.id, plan]));

export const PRICING_COMPARISON = [
  {
    feature: "Fair first in, first out waiting room",
    tier1: true,
    tier2: false,
    tier3: false,
  },
  {
    feature: "Controlled checkout release rate",
    tier1: true,
    tier2: false,
    tier3: false,
  },
  {
    feature: "Preauthentication fast pass",
    tier1: true,
    tier2: false,
    tier3: false,
  },
  {
    feature: "Bot signature and browser checks",
    tier1: false,
    tier2: true,
    tier3: false,
  },
  {
    feature: "Per address request limits",
    tier1: false,
    tier2: true,
    tier3: false,
  },
  {
    feature: "Signed visitor intent token",
    tier1: false,
    tier2: false,
    tier3: true,
  },
  {
    feature: "Holding pool and Grand Shuffle",
    tier1: false,
    tier2: false,
    tier3: true,
  },
  {
    feature: "Live drop dashboard and metrics",
    tier1: true,
    tier2: true,
    tier3: true,
  },
];

export const TIER_COMBINATIONS = [
  {
    name: "A page that slows under a small spike",
    planId: "tier1",
    description: "Start with Digital Dam. It absorbs the crowd and protects checkout.",
  },
  {
    name: "A popular drop with scraper traffic",
    planId: "complete",
    description: "Pair Digital Dam with Bot Shield to protect both the queue and the store. Add Fair Drop when early camping is a concern.",
  },
  {
    name: "A fair public ticket or sneaker drop",
    planId: "complete",
    description: "Use all three tiers so the queue stays stable, bots stay out, and early camping does not win.",
  },
  {
    name: "A form or API that only needs abuse filtering",
    planId: "tier2",
    description: "Bot Shield can run on its own and send clean visitors straight through.",
  },
];

export const PRICING_FAQS = [
  {
    question: "Do I need to sign up before seeing prices?",
    answer:
      "No. Pricing is public. You can compare plans first and create an account only when you are ready to choose one.",
  },
  {
    question: "Can I buy only one tier?",
    answer:
      "Yes. Tiers are modular. You can start with one layer, such as Bot Shield, or combine all three for a major drop.",
  },
  {
    question: "How does payment work?",
    answer:
      "Billing is monthly and charged in Malaysian Ringgit (MYR). The USD amount shown on each plan is a small estimate for reference only. After entering your organization and drop details, pay by DuitNow QR or bank transfer, then upload your payment proof for manual review.",
  },
  {
    question: "What happens after I pay?",
    answer:
      "An admin reviews your proof. When it is approved, onboarding unlocks and you click Create workspace. Bouncer provisions your client ID and secret key and shows the secret once.",
  },
  {
    question: "What happens if I do not renew on time?",
    answer:
      "You receive reminder emails 3 days and 1 day before the period ends. After the period ends you have a 3 day grace period to submit a renewal proof. If it is not approved by then, the workspace is suspended until a renewal is approved.",
  },
];

export const DOC_SECTIONS = [
  { id: "quick-start", label: "Quick start" },
  { id: "how-a-drop-works", label: "How a drop works" },
  { id: "tiers", label: "Tiers" },
  { id: "sdk-install", label: "SDK install" },
  { id: "tickets", label: "Verify a ticket" },
  { id: "api-overview", label: "API overview" },
];

export const API_OVERVIEW = [
  {
    method: "POST",
    path: "/join",
    description: "Send a visitor into the waiting room or holding pool.",
  },
  {
    method: "POST",
    path: "/login",
    description: "Exchange a signed visitor pass for a tenant bound fast pass.",
  },
  {
    method: "WS",
    path: "/ws/waiting-room/{lane}/{session_id}",
    description: "Stream live queue position updates and the entry ticket.",
  },
  {
    method: "POST",
    path: "/tickets/redeem",
    description: "Consume an entry ticket once before creating an order.",
  },
  {
    method: "GET",
    path: "/health",
    description: "Check API, Redis, database, and worker health.",
  },
];

export const INTEGRATION_STEPS = [
  {
    number: "01",
    title: "Create your account",
    body: "Sign up with Google or an email magic link. Choose the plan that matches your drop.",
  },
  {
    number: "02",
    title: "Checkout and create your workspace",
    body: "Enter your organization and drop details, submit your manual payment proof, and create your workspace after approval.",
  },
  {
    number: "03",
    title: "Add Bouncer to your store",
    body: "Save your client ID and secret on your backend, sign a visitor pass, and send visitors to the waiting room.",
  },
  {
    number: "04",
    title: "Verify at checkout",
    body: "Verify the entry ticket and redeem it once before you create the order.",
  },
];
