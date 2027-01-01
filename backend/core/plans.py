"""Subscription plan catalog for manual billing (Step 5).

v1 is monthly only and charged in MYR. USD values are display estimates only;
the actual invoice/payment request is always in MYR.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

CURRENCY = "MYR"
BILLING_CYCLE = "monthly"
PERIOD_DAYS = 30
GRACE_DAYS = 3

PAYMENT_METHODS = ("duitnow_qr", "bank_transfer")

PLAN_CATALOG: dict[str, dict] = {
    "tier1": {
        "id": "tier1",
        "name": "Digital Dam",
        "tier": "Tier 1",
        "tiers": ["tier1_queue"],
        "price_myr": Decimal("59"),
        "usd_estimate": Decimal("14"),
        "cadence": "monthly",
        "summary": "The waiting room that keeps checkout alive during a traffic spike.",
    },
    "tier2": {
        "id": "tier2",
        "name": "Bot Shield",
        "tier": "Tier 2",
        "tiers": ["tier2_waf"],
        "price_myr": Decimal("79"),
        "usd_estimate": Decimal("19"),
        "cadence": "monthly",
        "summary": "Automatic filtering that keeps scripts and abuse away from your drop.",
    },
    "tier3": {
        "id": "tier3",
        "name": "Fair Drop",
        "tier": "Tier 3",
        "tiers": ["tier3_lottery"],
        "price_myr": Decimal("99"),
        "usd_estimate": Decimal("24"),
        "cadence": "monthly",
        "summary": "A holding pool and Grand Shuffle for drops where fairness is the point.",
    },
    "complete": {
        "id": "complete",
        "name": "Complete Protection",
        "tier": "All tiers",
        "tiers": ["tier1_queue", "tier2_waf", "tier3_lottery"],
        "price_myr": Decimal("189"),
        "usd_estimate": Decimal("45"),
        "cadence": "monthly",
        "summary": "Everything Bouncer offers, combined for the highest demand drops.",
    },
}


class UnknownPlanError(ValueError):
    pass


def get_plan(plan_id: str) -> dict:
    plan = PLAN_CATALOG.get((plan_id or "").strip())
    if plan is None:
        raise UnknownPlanError(f"Unknown plan: {plan_id!r}")
    return plan


def has_plan(plan_id: Optional[str]) -> bool:
    return (plan_id or "").strip() in PLAN_CATALOG


def plan_amounts(plan_id: str) -> tuple[Decimal, Decimal]:
    plan = get_plan(plan_id)
    return plan["price_myr"], plan["usd_estimate"]


def plan_tiers(plan_id: str) -> list[str]:
    return list(get_plan(plan_id)["tiers"])


def serialize_plan(plan: dict) -> dict:
    return {
        "id": plan["id"],
        "name": plan["name"],
        "tier": plan["tier"],
        "tiers": list(plan["tiers"]),
        "price_myr": float(plan["price_myr"]),
        "usd_estimate": float(plan["usd_estimate"]),
        "currency": CURRENCY,
        "cadence": plan["cadence"],
        "summary": plan["summary"],
    }


def list_plans() -> list[dict]:
    return [serialize_plan(plan) for plan in PLAN_CATALOG.values()]
