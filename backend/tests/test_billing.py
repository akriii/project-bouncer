"""Step 5 manual subscription billing tests."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core import supabase_auth  # noqa: E402
from core import plans  # noqa: E402
from repositories.billing_memory import InMemoryBillingRepository  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.billing import BillingService  # noqa: E402
from services.email import MemoryEmailSender  # noqa: E402
from services.payment_storage import MemoryProofStorage  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from tests.conftest import make_admin_token, make_client_token  # noqa: E402
from tests.support import FakeRedis  # noqa: E402

T0 = datetime(2027, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _identity(account_id="acct_1", email="owner@example.com"):
    return supabase_auth.ShopperIdentity(
        subject=account_id, email=email, provider="email"
    )


class BillingTestBase(unittest.IsolatedAsyncioTestCase):
    def build_app(self):
        from fastapi import FastAPI
        from routers import admin, admin_billing, billing, client

        app = FastAPI()
        app.include_router(admin.router)
        app.include_router(admin_billing.router)
        app.include_router(billing.router)
        app.include_router(client.router)

        redis = FakeRedis()
        tenant_repo = InMemoryTenantRepository()
        tenant_service = TenantService(redis, tenant_repo)
        billing_repo = InMemoryBillingRepository()
        self.clock = [T0]
        self.emails = MemoryEmailSender()
        self.storage = MemoryProofStorage()
        billing_service = BillingService(
            billing_repo,
            tenant_service,
            storage=self.storage,
            email_sender=self.emails,
            now_fn=lambda: self.clock[0],
        )
        app.state.redis = redis
        app.state.tenant_service = tenant_service
        app.state.billing_service = billing_service
        return app, redis, tenant_repo, billing_repo, tenant_service, billing_service

    def admin_headers(self):
        return {"Authorization": f"Bearer {make_admin_token()}"}

    def account_headers(self, token="acct-token"):
        return {"Authorization": f"Bearer {token}"}

    def verify_patch(self, mapping=None):
        mapping = mapping or {"acct-token": _identity()}

        def verify(token):
            if token in mapping:
                return mapping[token]
            raise supabase_auth.ShopperAuthError("Invalid identity token")

        return patch.object(supabase_auth, "verify_supabase_token", side_effect=verify)

    def checkout_payload(self, *, plan_id="tier1", client_id="org_billing", org="Billing Store"):
        return {
            "plan_id": plan_id,
            "details": {
                "organization_name": org,
                "client_id": client_id,
                "contact_name": "Owner",
                "phone": "+60123456789",
                "website": "https://store.example",
                "redirect_url": "https://store.example/checkout",
                "allowed_origins": "https://store.example",
                "auto_start": False,
                "process_rate": 30,
                "pre_auth_window_hours": 24,
            },
        }

    def upload_proof(self, tc, subscription_id, *, token="acct-token", file_name="receipt.pdf", data=PDF_BYTES, content_type="application/pdf", method="duitnow_qr", reference="TX-1"):
        return tc.post(
            f"/billing/subscription/{subscription_id}/payment-proof",
            headers=self.account_headers(token),
            data={"method": method, "reference": reference, "notes": "Paid via DuitNow"},
            files={"proof_file": (file_name, data, content_type)},
        )


class TestPlansAndCheckout(BillingTestBase):
    async def test_plan_catalog_prices_and_cycles(self):
        plans_by_id = {p["id"]: p for p in plans.list_plans()}
        self.assertEqual(float(plans_by_id["tier1"]["price_myr"]), 59.0)
        self.assertEqual(float(plans_by_id["tier2"]["price_myr"]), 79.0)
        self.assertEqual(float(plans_by_id["tier3"]["price_myr"]), 99.0)
        self.assertEqual(float(plans_by_id["complete"]["price_myr"]), 189.0)
        self.assertEqual(plans_by_id["complete"]["usd_estimate"], 45.0)
        for plan in plans_by_id.values():
            self.assertEqual(plan["currency"], "MYR")
            self.assertEqual(plan["billing_cycle"] if "billing_cycle" in plan else plan["cadence"], "monthly")
        self.assertEqual(plans.PERIOD_DAYS, 30)
        self.assertEqual(plans.GRACE_DAYS, 3)
        self.assertEqual(set(plans.PAYMENT_METHODS), {"duitnow_qr", "bank_transfer"})

    async def test_billing_requires_supabase_account(self):
        from fastapi.testclient import TestClient

        app, *_ = self.build_app()
        tc = TestClient(app)
        self.assertEqual(tc.post("/billing/checkout", json=self.checkout_payload()).status_code, 401)

        with patch.object(
            supabase_auth,
            "verify_supabase_token",
            side_effect=supabase_auth.ShopperAuthError("Shopper authentication is not configured"),
        ):
            res = tc.post(
                "/billing/checkout",
                json=self.checkout_payload(),
                headers=self.account_headers(),
            )
            self.assertEqual(res.status_code, 503)

    async def test_checkout_validates_details_and_reserves_client_id(self):
        from fastapi.testclient import TestClient

        app, *_ = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            res = tc.post(
                "/billing/checkout",
                json=self.checkout_payload(plan_id="nope"),
                headers=self.account_headers(),
            )
            self.assertEqual(res.status_code, 422)

            bad_origin = self.checkout_payload()
            bad_origin["details"]["allowed_origins"] = "https://store.example/path"
            res = tc.post(
                "/billing/checkout", json=bad_origin, headers=self.account_headers()
            )
            self.assertEqual(res.status_code, 422)

            created = tc.post(
                "/billing/checkout",
                json=self.checkout_payload(),
                headers=self.account_headers(),
            )
            self.assertEqual(created.status_code, 200, created.text)
            body = created.json()
            self.assertEqual(body["subscription"]["status"], "pending_payment")
            self.assertEqual(body["subscription"]["amount_myr"], 59.0)
            self.assertEqual(body["subscription"]["amount_usd_estimate"], 14.0)
            self.assertEqual(body["subscription"]["details"]["client_id"], "org_billing")

            # Reserved client ids cannot be taken by another account while pending.
            other = self.verify_patch(
                {
                    "other-token": _identity("acct_2", "other@example.com"),
                }
            )
            with other:
                res = tc.post(
                    "/billing/checkout",
                    json=self.checkout_payload(),
                    headers=self.account_headers("other-token"),
                )
                self.assertEqual(res.status_code, 409)


class TestOnboardingAndAdminReview(BillingTestBase):
    async def test_full_onboarding_approval_and_one_time_secret(self):
        from fastapi.testclient import TestClient

        app, redis, tenant_repo, billing_repo, tenant_service, _service = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            created = tc.post(
                "/billing/checkout",
                json=self.checkout_payload(plan_id="complete", client_id="org_full", org="Full Store"),
                headers=self.account_headers(),
            )
            self.assertEqual(created.status_code, 200, created.text)
            sub_id = created.json()["subscription"]["subscription_id"]

            rejected_file = self.upload_proof(
                tc, sub_id, file_name="bad.txt", data=b"not a receipt", content_type="text/plain"
            )
            self.assertEqual(rejected_file.status_code, 422)

            uploaded = self.upload_proof(tc, sub_id)
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            up_body = uploaded.json()
            payment_id = up_body["payment"]["payment_id"]
            self.assertEqual(up_body["payment"]["status"], "pending_review")
            self.assertEqual(up_body["payment"]["amount_myr"], 189.0)
            self.assertEqual(up_body["subscription"]["status"], "pending_review")
            self.assertTrue(any("payment proof received" in m["subject"].lower() for m in self.emails.messages))

            duplicate = self.upload_proof(tc, sub_id)
            self.assertEqual(duplicate.status_code, 409)

            admin = self.admin_headers()
            listing = tc.get("/admin/payments", headers=admin)
            self.assertEqual(listing.status_code, 200, listing.text)
            self.assertEqual(listing.json()["counts"]["pending_review"], 1)
            self.assertEqual(listing.json()["payments"][0]["organization_name"], "Full Store")

            proof = tc.get(f"/admin/payments/{payment_id}/proof", headers=admin)
            self.assertEqual(proof.status_code, 200)
            self.assertEqual(proof.content, PDF_BYTES)

            # The client cannot create the workspace before approval.
            early = tc.post(
                f"/billing/subscription/{sub_id}/create-workspace",
                headers=self.account_headers(),
            )
            self.assertEqual(early.status_code, 409)

            approved = tc.post(
                f"/admin/payments/{payment_id}/approve",
                headers=admin,
                json={"notes": "Verified in bank portal"},
            )
            self.assertEqual(approved.status_code, 200, approved.text)
            self.assertFalse(approved.json()["renewed"])
            self.assertEqual(approved.json()["subscription"]["status"], "approved")
            self.assertTrue(any("payment approved" in m["subject"].lower() for m in self.emails.messages))

            # Approving twice is rejected.
            self.assertEqual(
                tc.post(f"/admin/payments/{payment_id}/approve", headers=admin, json={}).status_code,
                409,
            )

            status = tc.get("/billing/subscription", headers=self.account_headers())
            self.assertEqual(status.json()["subscription"]["status"], "approved")

            workspace = tc.post(
                f"/billing/subscription/{sub_id}/create-workspace",
                headers=self.account_headers(),
            )
            self.assertEqual(workspace.status_code, 200, workspace.text)
            ws = workspace.json()
            secret = ws["secret_key"]
            self.assertTrue(secret)
            self.assertEqual(ws["client_id"], "org_full")
            self.assertEqual(ws["subscription"]["status"], "active")
            self.assertEqual(ws["subscription"]["current_period_end"], (T0 + timedelta(days=30)).isoformat())
            self.assertEqual(ws["subscription"]["grace_ends_at"], (T0 + timedelta(days=33)).isoformat())

            # One-time secret is not repeated by the subscription status call.
            again = tc.get("/billing/subscription", headers=self.account_headers())
            self.assertNotIn("secret_key", again.text)

            # Second create-workspace is refused.
            second = tc.post(
                f"/billing/subscription/{sub_id}/create-workspace",
                headers=self.account_headers(),
            )
            self.assertEqual(second.status_code, 409)

            # Tenant exists with plan tiers and drop details.
            detail = await tenant_service.get_detail("org_full")
            self.assertEqual(detail["tiers"], ["tier1_queue", "tier2_waf", "tier3_lottery"])
            self.assertEqual(detail["redirect_url"], "https://store.example/checkout")
            self.assertEqual(float(detail["process_rate"]), 30.0)
            self.assertEqual(ws["login"]["secret_key"], secret)

            # Client dashboard login and subscription/payments pages.
            login = tc.post(
                "/client/login", json={"client_id": "org_full", "secret_key": secret}
            )
            self.assertEqual(login.status_code, 200, login.text)
            client_token = login.json()["access_token"]
            headers = {"Authorization": f"Bearer {client_token}"}
            sub_page = tc.get("/client/subscription", headers=headers)
            self.assertEqual(sub_page.status_code, 200, sub_page.text)
            sub_body = sub_page.json()
            self.assertEqual(sub_body["subscription"]["status"], "active")
            self.assertEqual(sub_body["subscription"]["plan"]["id"], "complete")
            self.assertEqual(sub_body["subscription"]["amount_myr"], 189.0)
            self.assertEqual(len(sub_body["payments"]), 1)
            self.assertEqual(sub_body["payments"][0]["client_id"], "org_full")
            self.assertEqual(sub_body["payments"][0]["status"], "approved")
            self.assertEqual(sub_body["payment_instructions"]["currency"], "MYR")

            payments_page = tc.get("/client/payments", headers=headers)
            self.assertEqual(payments_page.status_code, 200)
            self.assertEqual(len(payments_page.json()["payments"]), 1)

    async def test_rejection_allows_resubmission(self):
        from fastapi.testclient import TestClient

        app, *_ = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            created = tc.post(
                "/billing/checkout",
                json=self.checkout_payload(client_id="org_reject"),
                headers=self.account_headers(),
            )
            sub_id = created.json()["subscription"]["subscription_id"]
            uploaded = self.upload_proof(tc, sub_id, file_name="receipt.png", data=PNG_BYTES, content_type="image/png")
            self.assertEqual(uploaded.status_code, 200, uploaded.text)
            payment_id = uploaded.json()["payment"]["payment_id"]

            missing_reason = tc.post(
                f"/admin/payments/{payment_id}/reject",
                headers=self.admin_headers(),
                json={"reason": ""},
            )
            self.assertEqual(missing_reason.status_code, 422)

            rejected = tc.post(
                f"/admin/payments/{payment_id}/reject",
                headers=self.admin_headers(),
                json={"reason": "Amount does not match the plan"},
            )
            self.assertEqual(rejected.status_code, 200, rejected.text)
            self.assertEqual(rejected.json()["payment"]["status"], "rejected")
            self.assertEqual(rejected.json()["subscription"]["status"], "rejected")
            self.assertTrue(any("payment proof needs attention" in m["subject"].lower() for m in self.emails.messages))

            resubmitted = self.upload_proof(
                tc, sub_id, file_name="receipt2.png", data=PNG_BYTES, content_type="image/png", reference="TX-2"
            )
            self.assertEqual(resubmitted.status_code, 200, resubmitted.text)
            self.assertEqual(resubmitted.json()["subscription"]["status"], "pending_review")
            self.assertEqual(resubmitted.json()["payment"]["status"], "pending_review")


class TestRenewalLifecycle(BillingTestBase):
    async def _create_active_workspace(self, tc, *, plan_id="tier1", client_id="org_life", token="acct-token"):
        created = tc.post(
            "/billing/checkout",
            json=self.checkout_payload(plan_id=plan_id, client_id=client_id, org="Lifecycle Store"),
            headers=self.account_headers(token),
        )
        self.assertEqual(created.status_code, 200, created.text)
        sub_id = created.json()["subscription"]["subscription_id"]
        uploaded = self.upload_proof(tc, sub_id, token=token)
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        payment_id = uploaded.json()["payment"]["payment_id"]
        approved = tc.post(
            f"/admin/payments/{payment_id}/approve",
            headers=self.admin_headers(),
            json={},
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        workspace = tc.post(
            f"/billing/subscription/{sub_id}/create-workspace",
            headers=self.account_headers(token),
        )
        self.assertEqual(workspace.status_code, 200, workspace.text)
        return sub_id, payment_id, workspace.json()

    async def test_reminders_grace_suspension_and_renewal_reactivation(self):
        from fastapi.testclient import TestClient

        app, redis, tenant_repo, billing_repo, tenant_service, billing_service = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            sub_id, initial_payment, workspace = await self._create_active_workspace(tc)
            secret = workspace["secret_key"]
            client_headers = {"Authorization": f"Bearer {make_client_token('org_life')}"}

            # 4 days before end: no reminder yet.
            self.clock[0] = T0 + timedelta(days=26)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["reminder_3d"], 0)

            # Exactly 3 days before end: 3-day reminder once.
            self.clock[0] = T0 + timedelta(days=27)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["reminder_3d"], 1)
            self.assertEqual(await billing_service.process_lifecycle(), {
                "reminder_3d": 0, "reminder_1d": 0, "entered_grace": 0, "suspended": 0
            })
            self.assertTrue(any("renews in 3 days" in m["subject"].lower() for m in self.emails.messages))

            # Inside the last day: 1-day reminder once.
            self.clock[0] = T0 + timedelta(days=29, hours=12)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["reminder_1d"], 1)
            self.assertTrue(any("renews tomorrow" in m["subject"].lower() for m in self.emails.messages))

            # Past the period end but inside the 3-day grace: status grace + notice.
            self.clock[0] = T0 + timedelta(days=30, hours=1)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["entered_grace"], 1)
            data = await billing_service.get_client_subscription("org_life")
            self.assertEqual(data["subscription"]["status"], "grace")
            self.assertTrue(any("grace period" in m["subject"].lower() for m in self.emails.messages))
            # Client dashboard still works during grace.
            self.assertEqual(tc.get("/client/config", headers=client_headers).status_code, 200)

            # Submit renewal while in grace -> subscription stays grace, pending payment flagged.
            renewal = self.upload_proof(tc, sub_id)
            self.assertEqual(renewal.status_code, 200, renewal.text)
            renewal_payment_id = renewal.json()["payment"]["payment_id"]
            self.assertEqual(renewal.json()["payment"]["status"], "pending_review")
            self.assertEqual(renewal.json()["subscription"]["status"], "grace")
            data = await billing_service.get_client_subscription("org_life")
            self.assertTrue(data["pending_payment"])
            # A second pending renewal proof is refused.
            self.assertEqual(self.upload_proof(tc, sub_id).status_code, 409)

            # Admin approves renewal -> +30 days from now, active, flags cleared, email.
            self.clock[0] = T0 + timedelta(days=31)
            approved = tc.post(
                f"/admin/payments/{renewal_payment_id}/approve",
                headers=self.admin_headers(),
                json={},
            )
            self.assertEqual(approved.status_code, 200, approved.text)
            body = approved.json()
            self.assertTrue(body["renewed"])
            self.assertEqual(body["subscription"]["status"], "active")
            expected_end = T0 + timedelta(days=31) + timedelta(days=30)
            self.assertEqual(body["subscription"]["current_period_end"], expected_end.isoformat())
            self.assertEqual(body["subscription"]["grace_ends_at"], (expected_end + timedelta(days=3)).isoformat())
            self.assertTrue(any("renewed" in m["subject"].lower() for m in self.emails.messages))
            data = await billing_service.get_client_subscription("org_life")
            self.assertFalse(data["pending_payment"])
            self.assertEqual(data["subscription"]["status"], "active")

            # Let the renewed period expire through grace -> auto-suspend tenant.
            self.clock[0] = expected_end + timedelta(hours=1)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["entered_grace"], 1)
            self.clock[0] = expected_end + timedelta(days=3, hours=1)
            stats = await billing_service.process_lifecycle()
            self.assertEqual(stats["suspended"], 1)
            cfg = await tenant_service.get_config("org_life")
            self.assertEqual(cfg["status"], "suspended")
            self.assertTrue(any("suspended" in m["subject"].lower() for m in self.emails.messages))
            # Suspended client cannot use normal dashboard, but billing endpoints still work.
            self.assertEqual(tc.get("/client/config", headers=client_headers).status_code, 403)
            self.assertEqual(tc.get("/client/subscription", headers=client_headers).status_code, 200)

            # Renewal from suspended workspace via client billing endpoint.
            renewal2 = tc.post(
                "/client/subscription/payments",
                headers=client_headers,
                data={"method": "bank_transfer", "reference": "BANK-2", "notes": "Second renewal"},
                files={"proof_file": ("bank.pdf", PDF_BYTES, "application/pdf")},
            )
            self.assertEqual(renewal2.status_code, 200, renewal2.text)
            renewal2_id = renewal2.json()["payment"]["payment_id"]
            approved2 = tc.post(
                f"/admin/payments/{renewal2_id}/approve",
                headers=self.admin_headers(),
                json={},
            )
            self.assertEqual(approved2.status_code, 200, approved2.text)
            self.assertEqual(approved2.json()["subscription"]["status"], "active")
            cfg = await tenant_service.get_config("org_life")
            self.assertEqual(cfg["status"], "active")

    async def test_reminders_can_coalesce_and_skip_stale_3d(self):
        from fastapi.testclient import TestClient

        app, *_ = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            await self._create_active_workspace(tc)
            # First lifecycle run happens inside the final 24h window.
            stats_clock = [T0 + timedelta(days=29, hours=12)]
            service = app.state.billing_service
            service._now_fn = lambda: stats_clock[0]
            stats = await service.process_lifecycle()
            self.assertEqual(stats["reminder_1d"], 1)
            self.assertEqual(stats["reminder_3d"], 0)
            self.assertFalse(any("renews in 3 days" in m["subject"].lower() for m in self.emails.messages))
            self.assertEqual(await service.process_lifecycle(), {
                "reminder_3d": 0, "reminder_1d": 0, "entered_grace": 0, "suspended": 0
            })

    async def test_admin_plan_change_and_manual_extension(self):
        from fastapi.testclient import TestClient

        app, redis, tenant_repo, billing_repo, tenant_service, billing_service = self.build_app()
        tc = TestClient(app)
        with self.verify_patch():
            sub_id, payment_id, workspace = await self._create_active_workspace(tc, client_id="org_admin_edit")
            # Admin changes plan to complete -> tiers + price updated; event + email.
            changed = tc.patch(
                f"/admin/subscriptions/{sub_id}/plan",
                headers=self.admin_headers(),
                json={"plan_id": "complete"},
            )
            self.assertEqual(changed.status_code, 200, changed.text)
            self.assertEqual(changed.json()["subscription"]["plan_id"], "complete")
            self.assertEqual(changed.json()["subscription"]["amount_myr"], 189.0)
            detail = await tenant_service.get_detail("org_admin_edit")
            self.assertEqual(detail["tiers"], ["tier1_queue", "tier2_waf", "tier3_lottery"])
            self.assertTrue(any("plan was updated" in m["subject"].lower() for m in self.emails.messages))

            # Invalid plan rejected.
            bad = tc.patch(
                f"/admin/subscriptions/{sub_id}/plan",
                headers=self.admin_headers(),
                json={"plan_id": "unknown"},
            )
            self.assertEqual(bad.status_code, 422)

            # Manual extension adds 30 days from current period end and reactivates clients.
            original_end = datetime.fromisoformat(changed.json()["subscription"]["current_period_end"])
            extended = tc.post(
                f"/admin/subscriptions/{sub_id}/extend",
                headers=self.admin_headers(),
                json={"days": 30},
            )
            self.assertEqual(extended.status_code, 200, extended.text)
            self.assertEqual(
                datetime.fromisoformat(extended.json()["subscription"]["current_period_end"]),
                original_end + timedelta(days=30),
            )
            self.assertTrue(any("subscription extended" in m["subject"].lower() for m in self.emails.messages))

            # Detail endpoint includes payments, events, client.
            detail_res = tc.get(f"/admin/subscriptions/{sub_id}", headers=self.admin_headers())
            self.assertEqual(detail_res.status_code, 200)
            body = detail_res.json()
            self.assertEqual(body["subscription"]["plan_id"], "complete")
            self.assertGreaterEqual(len(body["payments"]), 1)
            actions = [e["action"] for e in body["events"]]
            self.assertIn("subscription.plan_changed", actions)
            self.assertIn("subscription.extended", actions)
            self.assertEqual(body["client"]["client_id"], "org_admin_edit")

            # Admin subscriptions list and payments list work.
            subs = tc.get("/admin/subscriptions", headers=self.admin_headers())
            self.assertEqual(subs.status_code, 200)
            self.assertEqual(subs.json()["subscriptions"][0]["organization_name"], "Lifecycle Store")

    async def test_admin_endpoints_require_admin(self):
        from fastapi.testclient import TestClient

        app, *_ = self.build_app()
        tc = TestClient(app)
        self.assertEqual(tc.get("/admin/payments").status_code, 401)
        self.assertEqual(tc.get("/admin/subscriptions").status_code, 401)
        self.assertEqual(tc.post("/admin/payments/pay_missing/approve", json={}).status_code, 401)


if __name__ == "__main__":
    unittest.main()
