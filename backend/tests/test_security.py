import unittest
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
import jwt

backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

from core.config import SECRET_KEY, ADMIN_USERNAME
from core.jwt_keys import decode_admin_token, encode_admin_token
from middleware.bot_protection import BotProtection, is_trusted_proxy, resolve_client_ip
from services.tickets import TicketSigningError, publish_entry_ticket


class TestSecurity(unittest.IsolatedAsyncioTestCase):

    def test_trusted_proxy_detection(self):
        # Only explicitly configured proxies are trusted. RFC1918 ranges are not
        # trusted by default: on Render the peer is always a private load
        # balancer, but a local RFC1918 peer must not be able to spoof headers.
        self.assertTrue(is_trusted_proxy("127.0.0.1"))
        self.assertTrue(is_trusted_proxy("::1"))
        self.assertFalse(is_trusted_proxy("172.18.0.2"))
        self.assertFalse(is_trusted_proxy("10.0.0.5"))
        self.assertFalse(is_trusted_proxy("192.168.1.100"))
        self.assertFalse(is_trusted_proxy("8.8.8.8"))
        self.assertFalse(is_trusted_proxy("142.250.190.46"))

    async def test_bot_protection_blocks_scrapers(self):
        mock_redis = AsyncMock()
        guard = BotProtection(redis_client=mock_redis)

        # Scraper user-agent should raise 403
        request_scraper = MagicMock()
        request_scraper.headers = {"user-agent": "python-requests/2.28.1"}
        request_scraper.client = MagicMock(host="142.250.190.46")
        
        with self.assertRaises(Exception) as ctx:
            await guard.verify_request(request_scraper)
        self.assertEqual(ctx.exception.status_code, 403)

        # Legitimate browser user-agent should pass scraper check
        request_browser = MagicMock()
        request_browser.headers = {
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
            "sec-fetch-mode": "cors"
        }
        request_browser.client = MagicMock(host="142.250.190.46")
        
        # Pipeline in redis-py buffers synchronously and executes asynchronously
        mock_pipeline = MagicMock()
        mock_pipeline.execute = AsyncMock(return_value=[1, True])
        mock_redis.pipeline = MagicMock(return_value=mock_pipeline)
        
        await guard.verify_request(request_browser)

    def test_admin_jwt_claims(self):
        # Admin tokens use their own derived key and audience.
        token = encode_admin_token(ADMIN_USERNAME)
        decoded = decode_admin_token(token)
        self.assertEqual(decoded["type"], "admin")
        self.assertEqual(decoded["sub"], ADMIN_USERNAME)

        # A token signed with the raw global secret must be rejected: the admin
        # key is HKDF-derived, not the master secret itself.
        forged = jwt.encode(
            {"sub": ADMIN_USERNAME, "type": "admin", "exp": int(time.time()) + 3600},
            SECRET_KEY,
            algorithm="HS256",
        )
        with self.assertRaises(jwt.PyJWTError):
            decode_admin_token(forged)

    def test_client_ticket_verification_with_tenant_secret(self):
        # Simulate ticket signing by worker with tenant's secret
        tenant_secret = "sk_live_sneaker_drop_991"
        session_id = "test-session-123"
        client_id = "org_flash_tix_991"

        payload = {
            "session_id": session_id,
            "client_id": client_id,
            "type": "entry_ticket",
            "exp": int(time.time() + 300)
        }
        entry_ticket = jwt.encode(payload, tenant_secret, algorithm="HS256")

        # Client code decodes using their own secret
        client_decoded = jwt.decode(entry_ticket, tenant_secret, algorithms=["HS256"])
        self.assertEqual(client_decoded["session_id"], session_id)
        self.assertEqual(client_decoded["client_id"], client_id)
        self.assertEqual(client_decoded["type"], "entry_ticket")

        # Ensure forged secret fails
        with self.assertRaises(jwt.InvalidSignatureError):
            jwt.decode(entry_ticket, "wrong_secret_key", algorithms=["HS256"])

    async def test_bot_protection_increments_rejected_bots_counter(self):
        mock_redis = AsyncMock()
        mock_redis.incr = AsyncMock()
        guard = BotProtection(redis_client=mock_redis)

        # Scraper request with client_id passed
        request_scraper = MagicMock()
        request_scraper.headers = {"user-agent": "python-requests/2.28.1"}
        request_scraper.client = MagicMock(host="142.250.190.46")

        with self.assertRaises(Exception):
            await guard.verify_request(request_scraper, client_id="client_target")

        mock_redis.incr.assert_awaited_with("metrics:client_target:rejected_bots")

    async def test_missing_fetch_metadata_is_rejected(self):
        mock_redis = AsyncMock()
        guard = BotProtection(redis_client=mock_redis)
        request = MagicMock()
        request.headers = {"user-agent": "Mozilla/5.0 Chrome/120.0.0.0"}
        request.client = MagicMock(host="142.250.190.46")

        with self.assertRaises(Exception) as ctx:
            await guard.verify_request(request, client_id="client_target")
        self.assertEqual(ctx.exception.status_code, 403)

    def test_x_real_ip_only_trusted_from_internal_peer(self):
        public_request = MagicMock()
        public_request.client = MagicMock(host="8.8.8.8")
        public_request.headers = {"x-real-ip": "1.2.3.4"}
        self.assertEqual(resolve_client_ip(public_request), "8.8.8.8")

        # A private-but-unlisted peer is no longer trusted.
        unlisted_request = MagicMock()
        unlisted_request.client = MagicMock(host="172.18.0.2")
        unlisted_request.headers = {"x-real-ip": "1.2.3.4"}
        self.assertEqual(resolve_client_ip(unlisted_request), "172.18.0.2")

        trusted_request = MagicMock()
        trusted_request.client = MagicMock(host="127.0.0.1")
        trusted_request.headers = {"x-real-ip": "1.2.3.4"}
        self.assertEqual(resolve_client_ip(trusted_request), "1.2.3.4")

        invalid_header = MagicMock()
        invalid_header.client = MagicMock(host="127.0.0.1")
        invalid_header.headers = {"x-real-ip": "not-an-ip"}
        self.assertEqual(resolve_client_ip(invalid_header), "127.0.0.1")

    def test_x_forwarded_for_uses_rightmost_untrusted_hop(self):
        from unittest.mock import patch
        from middleware import bot_protection

        networks = bot_protection._parse_networks("127.0.0.1/32,10.0.0.0/8")
        with patch.object(bot_protection, "_TRUSTED_NETWORKS", networks):
            # Peer is the trusted LB; spoofed leftmost value is ignored.
            request = MagicMock()
            request.client = MagicMock(host="10.1.1.1")
            request.headers = {"x-forwarded-for": "9.9.9.9, 203.0.113.5"}
            self.assertEqual(resolve_client_ip(request), "203.0.113.5")

            # Without a trusted peer the header is ignored entirely.
            direct = MagicMock()
            direct.client = MagicMock(host="8.8.8.8")
            direct.headers = {"x-forwarded-for": "203.0.113.5"}
            self.assertEqual(resolve_client_ip(direct), "8.8.8.8")

            # All hops trusted falls back to the immediate peer.
            chain = MagicMock()
            chain.client = MagicMock(host="10.1.1.1")
            chain.headers = {"x-forwarded-for": "10.2.2.2"}
            self.assertEqual(resolve_client_ip(chain), "10.1.1.1")

    async def test_ticket_signing_requires_tenant_secret(self):
        mock_redis = AsyncMock()

        async def hgetall(key):
            if str(key).startswith("session:"):
                return {"client_id": "org_no_secret", "lane": "auth_queue"}
            return {}

        mock_redis.hgetall = AsyncMock(side_effect=hgetall)
        with self.assertRaises(TicketSigningError):
            await publish_entry_ticket(mock_redis, "session-1")
        mock_redis.setex.assert_not_called()


if __name__ == "__main__":
    unittest.main()
