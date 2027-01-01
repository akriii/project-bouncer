import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import jwt

sdk_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(sdk_dir))

import bouncer_sdk as sdk  # noqa: E402


class TestSigning(unittest.TestCase):
    SECRET = "tenant-secret"

    def test_sign_pre_auth_assertion_matches_bouncer_contract(self):
        now = int(time.time())
        token = sdk.sign_pre_auth_assertion(
            self.SECRET,
            "org_shop",
            "visitor-42",
            email="visitor@example.com",
            now=now,
            ttl_seconds=120,
        )
        claims = jwt.decode(
            token,
            self.SECRET,
            algorithms=["HS256"],
            audience=sdk.PRE_AUTH_AUDIENCE,
        )
        self.assertEqual(claims["type"], sdk.PRE_AUTH_TYPE)
        self.assertEqual(claims["client_id"], "org_shop")
        self.assertEqual(claims["sub"], "visitor-42")
        self.assertEqual(claims["email"], "visitor@example.com")
        self.assertEqual(claims["iat"], now)
        self.assertEqual(claims["exp"], now + 120)

    def test_sign_intent_token_has_unique_jti_and_event(self):
        first = jwt.decode(
            sdk.sign_intent_token(
                self.SECRET, "org_shop", "visitor-42", event_id="drop-1", now=1
            ),
            self.SECRET,
            algorithms=["HS256"],
            options={"verify_exp": False, "verify_iat": False},
        )
        second = jwt.decode(
            sdk.sign_intent_token(
                self.SECRET, "org_shop", "visitor-42", event_id="drop-1", now=1
            ),
            self.SECRET,
            algorithms=["HS256"],
            options={"verify_exp": False, "verify_iat": False},
        )
        self.assertEqual(first["type"], sdk.INTENT_TYPE)
        self.assertEqual(first["client_id"], "org_shop")
        self.assertEqual(first["sub"], "visitor-42")
        self.assertEqual(first["event_id"], "drop-1")
        self.assertTrue(first["jti"])
        self.assertNotEqual(first["jti"], second["jti"])

    def test_default_event_is_default(self):
        token = sdk.sign_intent_token(self.SECRET, "org_shop", "visitor-42")
        claims = jwt.decode(
            token,
            self.SECRET,
            algorithms=["HS256"],
            options={"verify_exp": False},
        )
        self.assertEqual(claims["event_id"], "default")

    def test_intent_token_ttl_is_capped_at_900_seconds(self):
        with self.assertRaises(ValueError):
            sdk.sign_intent_token(
                self.SECRET, "org_shop", "visitor-42", ttl_seconds=901
            )
        token = sdk.sign_intent_token(
            self.SECRET, "org_shop", "visitor-42", ttl_seconds=900, now=1
        )
        claims = jwt.decode(
            token,
            self.SECRET,
            algorithms=["HS256"],
            options={"verify_exp": False, "verify_iat": False},
        )
        self.assertEqual(claims["exp"], 901)


class TestEntryTickets(unittest.TestCase):
    SECRET = "tenant-secret"

    def _ticket(self, secret=None, **overrides):
        now = int(time.time())
        payload = {
            "session_id": "sess-1",
            "client_id": "org_shop",
            "type": "entry_ticket",
            "jti": "nonce-1",
            "iss": "bouncer",
            "iat": now,
            "exp": now + 300,
        }
        payload.update(overrides)
        return jwt.encode(payload, secret or self.SECRET, algorithm="HS256")

    def test_verifies_valid_ticket(self):
        payload = sdk.verify_entry_ticket(
            self._ticket(), self.SECRET, client_id="org_shop"
        )
        self.assertEqual(payload["session_id"], "sess-1")

    def test_accepts_rotation_secret_list(self):
        ticket = self._ticket(secret="old-secret")
        payload = sdk.verify_entry_ticket(ticket, ["new-secret", "old-secret"])
        self.assertEqual(payload["client_id"], "org_shop")

    def test_rejects_wrong_secret_client_type_and_expiry(self):
        with self.assertRaises(sdk.EntryTicketError):
            sdk.verify_entry_ticket(self._ticket(), "wrong-secret")
        with self.assertRaises(sdk.EntryTicketError):
            sdk.verify_entry_ticket(self._ticket(), self.SECRET, client_id="org_other")
        with self.assertRaises(sdk.EntryTicketError):
            sdk.verify_entry_ticket(
                self._ticket(type="pre_cart_intent"), self.SECRET
            )
        now = int(time.time())
        expired = self._ticket(iat=now - 600, exp=now - 1)
        with self.assertRaises(sdk.EntryTicketError):
            sdk.verify_entry_ticket(expired, self.SECRET)


class TestApiAndUrls(unittest.TestCase):
    def test_build_waiting_room_url(self):
        url = sdk.build_waiting_room_url(
            "https://bouncer.example/?brand=1",
            client_id="org_shop",
            event_id="drop-1",
            return_to="https://shop.example/checkout",
            pre_auth_assertion="assertion-token",
            intent_token="intent-token",
        )
        self.assertIn("brand=1", url)
        self.assertIn("client_id=org_shop", url)
        self.assertIn("event_id=drop-1", url)
        self.assertIn("pre_auth_assertion=assertion-token", url)
        self.assertIn("intent_token=intent-token", url)
        self.assertIn("return_to=https%3A%2F%2Fshop.example%2Fcheckout", url)

    def test_exchange_pre_auth_assertion_calls_login(self):
        with patch(
            "bouncer_sdk._request_json", return_value={"access_token": "fast"}
        ) as request:
            result = sdk.exchange_pre_auth_assertion(
                "https://api.example/", "org_shop", "assertion-token"
            )
        self.assertEqual(result["access_token"], "fast")
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], "https://api.example/login")
        self.assertEqual(kwargs["payload"], {"client_id": "org_shop"})
        self.assertEqual(
            kwargs["headers"]["Authorization"], "Bearer assertion-token"
        )

    def test_redeem_entry_ticket_calls_redeem(self):
        with patch(
            "bouncer_sdk._request_json", return_value={"valid": True}
        ) as request:
            result = sdk.redeem_entry_ticket("https://api.example", "ticket")
        self.assertTrue(result["valid"])
        args, kwargs = request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(args[1], "https://api.example/tickets/redeem")
        self.assertEqual(kwargs["payload"], {"ticket": "ticket"})


if __name__ == "__main__":
    unittest.main()
