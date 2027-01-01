"""Transactional billing emails through Resend (Step 5).

When Resend is not configured, messages are logged and skipped so manual
payment review and lifecycle processing still work in local/demo environments.
"""

from __future__ import annotations

import html as html_lib
import logging
from decimal import Decimal
from typing import Optional
from urllib.parse import urljoin

import httpx

from core import config as cfg

logger = logging.getLogger("uvicorn.error")

RESEND_ENDPOINT = "https://api.resend.com/emails"


class EmailSender:
    async def send(self, *, to: str, subject: str, html: str, text: str = "") -> bool:
        raise NotImplementedError


class ResendEmailSender(EmailSender):
    def __init__(
        self,
        api_key: Optional[str] = None,
        email_from: Optional[str] = None,
        reply_to: Optional[str] = None,
        timeout: float = 15.0,
    ):
        self.api_key = (api_key if api_key is not None else cfg.RESEND_API_KEY).strip()
        self.email_from = (email_from if email_from is not None else cfg.EMAIL_FROM).strip()
        self.reply_to = (reply_to if reply_to is not None else cfg.EMAIL_REPLY_TO).strip()
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.email_from)

    async def send(self, *, to: str, subject: str, html: str, text: str = "") -> bool:
        if not to:
            return False
        if not self.configured:
            logger.warning(
                "Email skipped (RESEND_API_KEY/EMAIL_FROM not configured): %s -> %s",
                subject,
                to,
            )
            return False

        payload = {
            "from": self.email_from,
            "to": [to],
            "subject": subject,
            "html": html,
            "text": text or subject,
        }
        if self.reply_to:
            payload["reply_to"] = self.reply_to

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    RESEND_ENDPOINT,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            logger.error("Resend request failed for %s: %s", to, exc)
            return False

        if response.status_code not in (200, 201, 202):
            logger.error(
                "Resend rejected email to %s (%s): %s",
                to,
                response.status_code,
                response.text[:300],
            )
            return False
        return True


class MemoryEmailSender(EmailSender):
    """Test double capturing every outbound email."""

    def __init__(self):
        self.messages: list[dict] = []

    async def send(self, *, to: str, subject: str, html: str, text: str = "") -> bool:
        self.messages.append({"to": to, "subject": subject, "html": html, "text": text})
        return True


def format_myr(amount) -> str:
    try:
        value = Decimal(str(amount))
    except Exception:
        value = Decimal("0")
    return f"RM{value:.2f}"


def app_url(path: str = "") -> str:
    base = cfg.PUBLIC_APP_URL.rstrip("/") + "/"
    return urljoin(base, path.lstrip("/")) if path else base.rstrip("/")


def _layout(title: str, paragraphs: list[str], cta_url: Optional[str] = None, cta_label: str = "") -> tuple[str, str]:
    safe_title = html_lib.escape(title)
    body_html = "".join(
        f"<p style='margin:0 0 14px;line-height:1.6;color:#c9d3df'>{html_lib.escape(p)}</p>"
        for p in paragraphs
    )
    button = ""
    if cta_url and cta_label:
        button = (
            f"<p style='margin:22px 0'><a href='{html_lib.escape(cta_url, quote=True)}' "
            "style='display:inline-block;padding:11px 20px;border-radius:8px;"
            "background:#9dc3e6;color:#10151c;font-weight:700;text-decoration:none'>"
            f"{html_lib.escape(cta_label)}</a></p>"
        )
    html = (
        "<div style='background:#171717;padding:28px;font-family:Arial,Helvetica,sans-serif'>"
        "<div style='max-width:560px;margin:0 auto;background:#262626;border:1px solid #3b4a5c;"
        "border-radius:14px;padding:28px'>"
        "<p style='margin:0 0 8px;font-size:12px;letter-spacing:1.5px;color:#9dc3e6;"
        "text-transform:uppercase'>Bouncer billing</p>"
        f"<h1 style='margin:0 0 18px;font-size:21px;color:#f4f7fb'>{safe_title}</h1>"
        f"{body_html}{button}"
        "<p style='margin:24px 0 0;font-size:12px;color:#8ea0b5'>Bouncer · Waiting Room as a Service</p>"
        "</div></div>"
    )
    text_parts = [title, "", *paragraphs]
    if cta_url and cta_label:
        text_parts.extend(["", f"{cta_label}: {cta_url}"])
    return html, "\n".join(text_parts)


async def send_payment_received(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    amount_myr,
) -> bool:
    html, text = _layout(
        "Payment proof received",
        [
            f"We received your payment proof for the {plan_name} plan ({format_myr(amount_myr)} per month).",
            "Our team reviews manual payments and will email you once the payment is approved or if we need anything else.",
        ],
        app_url("/checkout"),
        "View payment status",
    )
    return await sender.send(to=to, subject="Bouncer: payment proof received", html=html, text=text)


async def send_payment_approved_workspace(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    subscription_id: str,
) -> bool:
    html, text = _layout(
        "Payment approved",
        [
            f"Your payment for the {plan_name} plan has been approved.",
            "Sign in and click Create workspace to finish onboarding and receive your one time access secret.",
        ],
        app_url(f"/onboarding?subscription={subscription_id}"),
        "Create workspace",
    )
    return await sender.send(to=to, subject="Bouncer: payment approved, create your workspace", html=html, text=text)


async def send_renewal_approved(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    period_end,
) -> bool:
    end_label = period_end.strftime("%d %b %Y %H:%M UTC") if hasattr(period_end, "strftime") else str(period_end)
    html, text = _layout(
        "Subscription renewed",
        [
            f"Your payment for the {plan_name} plan has been approved and your subscription is active.",
            f"Your next renewal date is {end_label}.",
        ],
        app_url("/dashboard#subscription"),
        "Open subscription",
    )
    return await sender.send(to=to, subject="Bouncer: subscription renewed", html=html, text=text)


async def send_payment_rejected(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    reason: str,
    subscription_id: str,
) -> bool:
    html, text = _layout(
        "Payment proof rejected",
        [
            f"We could not approve your payment proof for the {plan_name} plan.",
            f"Reason: {reason}",
            "You can submit a new payment proof with the correct details from the checkout page.",
        ],
        app_url(f"/checkout?subscription={subscription_id}"),
        "Submit new proof",
    )
    return await sender.send(to=to, subject="Bouncer: payment proof needs attention", html=html, text=text)


async def send_renewal_reminder(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    period_end,
    days_left: int,
) -> bool:
    end_label = period_end.strftime("%d %b %Y %H:%M UTC") if hasattr(period_end, "strftime") else str(period_end)
    html, text = _layout(
        f"Your Bouncer subscription renews in {days_left} day{'s' if days_left != 1 else ''}",
        [
            f"The {plan_name} plan for your workspace ends on {end_label}.",
            "Submit your renewal payment proof from the Subscription page to avoid interruption. You have a 3 day grace period after the end date.",
        ],
        app_url("/dashboard#subscription"),
        "Renew subscription",
    )
    subject = (
        "Bouncer: your subscription renews tomorrow"
        if days_left <= 1
        else f"Bouncer: your subscription renews in {days_left} days"
    )
    return await sender.send(to=to, subject=subject, html=html, text=text)


async def send_grace_notice(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    grace_ends_at,
    subscription_id: Optional[str] = None,
) -> bool:
    end_label = grace_ends_at.strftime("%d %b %Y %H:%M UTC") if hasattr(grace_ends_at, "strftime") else str(grace_ends_at)
    link = (
        app_url(f"/checkout?subscription={subscription_id}")
        if subscription_id
        else app_url("/dashboard#subscription")
    )
    html, text = _layout(
        "Your subscription is in its grace period",
        [
            f"The {plan_name} plan for your workspace has passed its renewal date and is now in a 3 day grace period.",
            f"Your workspace will be suspended after {end_label} unless we receive and approve your renewal payment.",
        ],
        link,
        "Submit renewal payment",
    )
    return await sender.send(to=to, subject="Bouncer: subscription grace period started", html=html, text=text)


async def send_suspension_notice(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    subscription_id: Optional[str] = None,
) -> bool:
    link = (
        app_url(f"/checkout?subscription={subscription_id}")
        if subscription_id
        else app_url("/checkout")
    )
    html, text = _layout(
        "Your workspace has been suspended",
        [
            f"The {plan_name} subscription and its grace period have ended, so the workspace is now suspended.",
            "Submit a renewal payment proof or contact support to reactivate the workspace.",
        ],
        link,
        "Renew subscription",
    )
    return await sender.send(to=to, subject="Bouncer: workspace suspended after grace period", html=html, text=text)


async def send_plan_changed(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    amount_myr,
) -> bool:
    html, text = _layout(
        "Your plan was updated",
        [
            f"An administrator changed your Bouncer plan to {plan_name}.",
            f"The monthly price is now {format_myr(amount_myr)}. Your current billing period end date is unchanged.",
        ],
        app_url("/dashboard#subscription"),
        "View subscription",
    )
    return await sender.send(to=to, subject="Bouncer: your plan was updated", html=html, text=text)


async def send_extension_applied(
    sender: EmailSender,
    *,
    to: str,
    plan_name: str,
    period_end,
    days: int,
) -> bool:
    end_label = period_end.strftime("%d %b %Y %H:%M UTC") if hasattr(period_end, "strftime") else str(period_end)
    html, text = _layout(
        "Subscription extended",
        [
            f"An administrator added {days} days to your {plan_name} subscription.",
            f"Your subscription is active and now ends on {end_label}.",
        ],
        app_url("/dashboard#subscription"),
        "View subscription",
    )
    return await sender.send(to=to, subject="Bouncer: subscription extended", html=html, text=text)
