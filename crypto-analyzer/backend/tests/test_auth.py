"""Zugriffsschutz: kein Bot-Login, Portal-Session-Cookie bzw. lokaler Bypass."""
import base64
import hashlib
import hmac
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

SECRET = "x" * 48
# Lesender Endpunkt, der Autorisierung verlangt, aber nichts veraendert und kein Netzwerk braucht
PROTECTED = "/api/bot/credentials"


def portal_cookie(secret=SECRET, expires=None, user="chef"):
    expires = int(time.time()) + 3600 if expires is None else expires
    payload = f"{base64.urlsafe_b64encode(user.encode()).decode().rstrip('=')}.{expires}.1"
    sig = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


class AuthTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"PORTAL_SECRET": SECRET}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("BOT_AUTH_DISABLED", None)
        self.client = TestClient(main.app)  # Client-Host "testclient" = nicht loopback

    def test_no_cookie_is_rejected(self):
        self.assertEqual(self.client.get(PROTECTED).status_code, 401)

    def test_valid_portal_session_is_accepted_without_any_bot_login(self):
        self.client.cookies.set("portal_session", portal_cookie())
        self.assertEqual(self.client.get(PROTECTED).status_code, 200)

    def test_forged_signature_is_rejected(self):
        self.client.cookies.set("portal_session", portal_cookie(secret="y" * 48))
        self.assertEqual(self.client.get(PROTECTED).status_code, 401)

    def test_expired_session_is_rejected(self):
        self.client.cookies.set("portal_session", portal_cookie(expires=int(time.time()) - 5))
        self.assertEqual(self.client.get(PROTECTED).status_code, 401)

    def test_old_bot_login_endpoints_are_gone(self):
        # Mit gebautem Frontend faengt die SPA-Route unbekannte Pfade ab (404 oder 405) - entscheidend ist:
        # es gibt keinen Login mehr, der ein Token ausstellt oder eine Anmeldung bestaetigt.
        r = self.client.post("/api/auth/login", json={"username": "a", "password": "b"})
        self.assertIn(r.status_code, (404, 405))
        self.assertNotIn("token", r.text)
        v = self.client.get("/api/auth/verify")
        self.assertNotIn('"authenticated"', v.text)

    def test_old_bot_token_header_no_longer_grants_access(self):
        r = self.client.get(PROTECTED, headers={"Authorization": "Bearer irgendein-altes-token"})
        self.assertEqual(r.status_code, 401)

    def test_bypass_flag_alone_does_not_open_network_access(self):
        os.environ["BOT_AUTH_DISABLED"] = "true"
        self.assertEqual(self.client.get(PROTECTED).status_code, 401)  # Client "testclient", nicht localhost

    def test_bypass_works_from_localhost_only_with_flag(self):
        local = TestClient(main.app, client=("127.0.0.1", 50000))
        self.assertEqual(local.get(PROTECTED).status_code, 401)  # ohne Flag
        os.environ["BOT_AUTH_DISABLED"] = "true"
        self.assertEqual(local.get(PROTECTED).status_code, 200)

    def test_bypass_ignored_behind_proxy_headers(self):
        os.environ["BOT_AUTH_DISABLED"] = "true"
        local = TestClient(main.app, client=("127.0.0.1", 50000))
        r = local.get(PROTECTED, headers={"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(r.status_code, 401)

    def test_public_read_endpoints_still_open(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
