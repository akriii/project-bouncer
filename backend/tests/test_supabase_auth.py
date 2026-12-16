"""Step 1.10 regressions: Supabase shopper identity."""

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

import jwt  # noqa: E402

from core import supabase_auth  # noqa: E402
from core.jwt_keys import decode_fast_pass  # noqa: E402
from core.supabase_auth import ShopperAuthError, verify_supabase_token  # noqa: E402
from repositories.memory import InMemoryTenantRepository  # noqa: E402
from services.tenant_service import TenantService  # noqa: E402
from tests.support import FakeRedis  # noqa: E402

ISSUER = "https://test.supabase.co/auth/v1"
SECRET = "test-supabase-jwt-secret"


def _token(**overrides):
    claims = {
        "sub": "user-123",
        "email": "shopper@example.com",
        "aud": "authenticated",
        "iss": ISSUER,
        "exp": int(time.time()) + 3600,
        "app_metadata": {"provider": "google"},
    }
    claims.update(overrides)
    return jwt.encode(claims, SECRET, algorithm="HS256")


class TestSupabaseVerification(unittest.TestCase):
    def _patched(self):
        return (
            patch.object(supabase_auth, "SUPABASE_URL", ""),
            patch.object(supabase_auth, "SUPABASE_JWKS_URL", ""),
            patch.object(supabase_auth, "SUPABASE_JWT_SECRET", SECRET),
            patch.object(supabase_auth, "SUPABASE_AUDIENCE", "authenticated"),
            patch.object(supabase_auth, "SUPABASE_ISSUER", ISSUER),
        )

    def test_valid_token_returns_identity(self):
        patches = self._patched()
        for item in patches:
            item.start()
        try:
            identity = verify_supabase_token(_token())
        finally:
            for item in patches:
                item.stop()

        self.assertEqual(identity.subject, "user-123")
        self.assertEqual(identity.email, "shopper@example.com")
        self.assertEqual(identity.provider, "google")

    def test_expired_token_is_rejected(self):
        patches = self._patched()
        for item in patches:
            item.start()
        try:
            with self.assertRaises(ShopperAuthError):
                verify_supabase_token(_token(exp=int(time.time()) - 60))
        finally:
            for item in patches:
                item.stop()

    def test_wrong_audience_and_signature_are_rejected(self):
        patches = self._patched()
        for item in patches:
            item.start()
        try:
            with self.assertRaises(ShopperAuthError):
                verify_supabase_token(_token(aud="anon"))

            wrong_secret = jwt.encode(
                {"sub": "user-123", "aud": "authenticated", "iss": ISSUER, "exp": int(time.time()) + 60},
                "not-the-secret",
                algorithm="HS256",
            )
            with self.assertRaises(ShopperAuthError):
                verify_supabase_token(wrong_secret)
        finally:
            for item in patches:
                item.stop()

    def test_missing_subject_is_rejected(self):
        token = jwt.encode(
            {"email": "a@b.c", "aud": "authenticated", "iss": ISSUER, "exp": int(time.time()) + 60},
            SECRET,
            algorithm="HS256",
        )
        patches = self._patched()
        for item in patches:
            item.start()
        try:
            with self.assertRaises(ShopperAuthError):
                verify_supabase_token(token)
        finally:
            for item in patches:
                item.stop()


class TestShopperLogin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.redis = FakeRedis()
        self.repo = InMemoryTenantRepository()
        self.repo.seed("org_shop", tiers=["tier1_queue"], secret_key="shop-secret")
        self.service = TenantService(self.redis, self.repo)
        await self.service.refresh("org_shop")

        self.supabase_patches = [
            patch.object(supabase_auth, "SUPABASE_URL", ""),
            patch.object(supabase_auth, "SUPABASE_JWKS_URL", ""),
            patch.object(supabase_auth, "SUPABASE_JWT_SECRET", SECRET),
            patch.object(supabase_auth, "SUPABASE_AUDIENCE", "authenticated"),
            patch.object(supabase_auth, "SUPABASE_ISSUER", ISSUER),
        ]
        for item in self.supabase_patches:
            item.start()

    async def asyncTearDown(self):
        for item in self.supabase_patches:
            item.stop()

    def _client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from routers import shopper_auth

        app = FastAPI()
        app.include_router(shopper_auth.router)
        app.state.redis = self.redis
        app.state.tenant_service = self.service
        return TestClient(app)

    async def test_supabase_bearer_issues_tenant_bound_fast_pass(self):
        response = self._client().post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["provider"], "google")
        self.assertEqual(body["subject"], "user-123")

        payload = decode_fast_pass(body["access_token"], "org_shop")
        self.assertIsNotNone(payload)
        self.assertEqual(payload["sub"], "user-123")

        # The same fast-pass must never grant access at another tenant.
        self.assertIsNone(decode_fast_pass(body["access_token"], "org_other"))

    async def test_invalid_bearer_is_rejected(self):
        response = self._client().post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        self.assertEqual(response.status_code, 401)

    async def test_demo_body_login_still_works_only_in_demo_mode(self):
        from routers import shopper_auth

        with patch.object(shopper_auth, "demo_mode_enabled", return_value=True):
            response = self._client().post(
                "/login",
                json={"student_id": "test_user", "password": "pwd", "client_id": "org_shop"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["provider"], "demo")

    async def test_password_login_is_refused_outside_demo_mode(self):
        from routers import shopper_auth

        with patch.object(shopper_auth, "demo_mode_enabled", return_value=False):
            response = self._client().post(
                "/login",
                json={"student_id": "test_user", "password": "pwd", "client_id": "org_shop"},
            )

        self.assertEqual(response.status_code, 401)
        self.assertIn("Bearer", response.json()["detail"])

    async def test_missing_identity_provider_is_a_clean_503(self):
        from routers import shopper_auth

        with patch.object(shopper_auth, "demo_mode_enabled", return_value=False), patch.object(
            shopper_auth, "supabase_configured", return_value=False
        ):
            response = self._client().post("/login", json={"client_id": "org_shop"})

        self.assertEqual(response.status_code, 503)

    async def test_suspended_client_cannot_log_in(self):
        self.repo.seed(
            "org_shop", tiers=["tier1_queue"], secret_key="shop-secret", status="suspended"
        )
        await self.service.refresh("org_shop")

        response = self._client().post(
            "/login",
            json={"client_id": "org_shop"},
            headers={"Authorization": f"Bearer {_token()}"},
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
