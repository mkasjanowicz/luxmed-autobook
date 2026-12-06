"""Application security boundaries with isolated storage and offline providers."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.base import AuthSession, RateLimited
from app.security import hash_password, verify_password


class IdentityProvider:
    """Two synthetic patients to exercise account-isolation without real traffic."""

    async def login(self, username, password):
        return AuthSession(
            access_token="private-access-token-" + username,
            refresh_token="private-refresh-token-" + username,
            expires_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
            patient_id="patient-" + username,
            display_name="Synthetic patient " + username,
            metadata={"mobile_access_token": "private-mobile-token-" + username},
        )

    async def refresh(self, session):
        return session

    async def validate_session(self, session):
        return await self.login("imported", "unused")

    async def catalogs(self, session, city_id=None, service_id=None, mode=None):
        return {
            "cities": [{"id": "1", "name": "Warszawa"}],
            "services": [{"id": "internist", "name": "Internista testowy"}],
            "facilities": [{"id": "facility-1", "name": "Placówka testowa"}],
            "doctors": [{"id": "doctor-1", "name": "Lekarz testowy"}],
            "modes": ["in_person", "phone"],
        }

    async def search(self, session, criteria, date_from, date_to):
        return []

    async def appointments(self, session):
        return []

    async def book(self, session, slot, phone=None, **policy):
        raise AssertionError("These security tests must never submit a booking.")

    async def close(self):
        pass


class ApplicationSecurityTests(unittest.TestCase):
    password = "A-private-panel-password-42"
    setup_token = "s" * 40

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.directory.name),
            secret_key=Fernet.generate_key().decode(),
            setup_token=self.setup_token,
            app_url="http://testserver",
            demo=True,
            min_poll_seconds=1,
            worker_enabled=False,
        )
        self.provider = IdentityProvider()
        self.app = create_app(self.settings, self.provider)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.csrf = ""
        self.cookie_name = ""

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def mutation(self, path, body=None, *, method="POST", csrf=True, extra_headers=None):
        headers = {"X-Requested-With": "LuxmedAutoBook", "Origin": self.settings.app_url}
        if csrf and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        headers.update(extra_headers or {})
        return self.client.request(method, path, json=body, headers=headers)

    def setup_owner(self):
        response = self.mutation("/api/auth/setup", {
            "username": "owner", "password": self.password, "setup_token": self.setup_token,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]
        self.cookie_name = next(cookie.name for cookie in self.client.cookies.jar if cookie.name.startswith("autobook"))
        return response

    def watch(self):
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
        return {
            "name": "Testowe wyszukiwanie", "service_id": "internist", "service_name": "Do nadpisania",
            "city_id": "1", "city_name": "Do nadpisania", "mode": "in_person",
            "date_from": tomorrow, "date_to": tomorrow,
            "time_windows": [{"days": list(range(7)), "start": "08:00", "end": "20:00"}],
            "auto_book": False, "package_only": True, "max_price": "0.00",
            "poll_interval_seconds": 300,
        }

    def test_owner_setup_is_token_protected_and_cannot_register_second_owner(self):
        self.assertTrue(self.client.get("/api/auth/status").json()["setup_required"])
        bad = self.mutation("/api/auth/setup", {
            "username": "owner", "password": self.password, "setup_token": "incorrect",
        })
        self.assertEqual(bad.status_code, 403)
        self.assertIsNone(self.app.state.db.one("SELECT id FROM users"))
        self.setup_owner()
        self.assertFalse(self.client.get("/api/auth/status").json()["setup_required"])
        again = self.mutation("/api/auth/setup", {
            "username": "second", "password": self.password, "setup_token": self.setup_token,
        })
        self.assertEqual(again.status_code, 409)
        self.assertEqual(self.app.state.db.one("SELECT COUNT(*) AS n FROM users")["n"], 1)

    def test_non_ascii_setup_token_is_rejected_without_internal_error(self):
        response = self.mutation("/api/auth/setup", {
            "username": "owner", "password": self.password, "setup_token": "ą" * 40,
        })
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(self.app.state.db.one("SELECT id FROM users"))

    def test_unauthenticated_private_endpoints_are_rejected(self):
        for path in ("/api/auth/me", "/api/connection", "/api/dashboard", "/api/catalogs",
                     "/api/watches", "/api/bookings", "/api/events"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.get("/api/healthz").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_cookie_is_httponly_strict_and_server_stores_only_hash(self):
        response = self.setup_owner()
        cookie = response.headers["set-cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=strict", cookie)
        raw_token = self.client.cookies.get(self.cookie_name)
        session = self.app.state.db.one("SELECT token_hash FROM sessions")
        self.assertNotEqual(session["token_hash"], raw_token)
        self.assertNotIn(raw_token, json.dumps(session))
        user = self.app.state.db.one("SELECT password_hash FROM users")
        self.assertNotIn(self.password, user["password_hash"])
        self.assertTrue(verify_password(self.password, user["password_hash"]))

    def test_https_configuration_sets_secure_cookie_and_hsts(self):
        secure_settings = replace(self.settings, data_dir=self.settings.data_dir / "secure",
                                  app_url="https://testserver", cookie_secure=True)
        with TestClient(create_app(secure_settings, IdentityProvider()), base_url="https://testserver") as client:
            response = client.post("/api/auth/setup", json={
                "username": "owner", "password": self.password, "setup_token": self.setup_token,
            }, headers={"X-Requested-With": "LuxmedAutoBook", "Origin": "https://testserver"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertIn("Secure", response.headers["set-cookie"])
            self.assertIn("max-age=31536000", response.headers["strict-transport-security"])
            self.assertEqual(client.get("/api/auth/me").status_code, 200)

    def test_logout_invalidates_copied_session(self):
        self.setup_owner()
        copied_token = self.client.cookies.get(self.cookie_name)
        result = self.mutation("/api/auth/logout")
        self.assertEqual(result.status_code, 200)
        self.client.cookies.set(self.cookie_name, copied_token)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_demo_and_live_cookies_do_not_collide_on_same_hostname(self):
        self.setup_owner()
        demo_cookie_name = self.cookie_name
        live_settings = replace(self.settings, data_dir=self.settings.data_dir / "live",
                                demo=False, min_poll_seconds=120)
        with TestClient(create_app(live_settings, IdentityProvider())) as live_client:
            response = live_client.post("/api/auth/setup", json={
                "username": "liveowner", "password": self.password, "setup_token": self.setup_token,
            }, headers={"X-Requested-With": "LuxmedAutoBook", "Origin": self.settings.app_url})
            self.assertEqual(response.status_code, 200, response.text)
            live_cookie_name = next(cookie.name for cookie in live_client.cookies.jar if cookie.name.startswith("autobook"))
            self.assertNotEqual(demo_cookie_name, live_cookie_name)
            live_client.cookies.update(self.client.cookies)
            self.client.cookies.update(live_client.cookies)
            self.assertEqual(self.client.get("/api/auth/me").json()["user"]["username"], "owner")
            self.assertEqual(live_client.get("/api/auth/me").json()["user"]["username"], "liveowner")
            self.mutation("/api/auth/logout")
            self.assertEqual(live_client.get("/api/auth/me").status_code, 200)

    def test_polish_username_can_log_in_with_different_letter_case(self):
        created = self.mutation("/api/auth/setup", {
            "username": "ŁUKASZ", "password": self.password, "setup_token": self.setup_token,
        })
        self.assertEqual(created.status_code, 200)
        self.csrf = created.json()["csrf_token"]
        self.mutation("/api/auth/logout")
        logged_in = self.mutation("/api/auth/login", {"username": "łukasz", "password": self.password}, csrf=False)
        self.assertEqual(logged_in.status_code, 200, logged_in.text)
        self.assertEqual(logged_in.json()["user"]["username"], "ŁUKASZ")

    def test_missing_and_wrong_csrf_do_not_disconnect_account(self):
        self.setup_owner()
        missing = self.mutation("/api/connection", method="DELETE", csrf=False)
        self.assertEqual(missing.status_code, 403)
        wrong = self.mutation("/api/connection", method="DELETE", extra_headers={"X-CSRF-Token": "wrong"})
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(self.client.get("/api/connection").json()["status"], "connected")
        allowed = self.mutation("/api/connection", method="DELETE")
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(self.client.get("/api/connection").json()["status"], "disconnected")

    def test_cross_origin_and_missing_custom_header_are_rejected(self):
        body = {"username": "owner", "password": self.password, "setup_token": self.setup_token}
        cross = self.mutation("/api/auth/setup", body, extra_headers={"Origin": "https://attacker.example"})
        self.assertEqual(cross.status_code, 403)
        ordinary_form = self.client.post("/api/auth/setup", json=body)
        self.assertEqual(ordinary_form.status_code, 403)
        self.assertIsNone(self.app.state.db.one("SELECT id FROM users"))

    def test_host_header_and_unnecessary_api_discovery_are_restricted(self):
        self.assertEqual(self.client.get("/api/healthz", headers={"Host": "attacker.example"}).status_code, 400)
        self.assertEqual(self.client.get("/openapi.json").status_code, 404)
        self.assertEqual(self.client.get("/docs").status_code, 404)
        result = self.client.get("/")
        self.assertEqual(result.headers["x-frame-options"], "DENY")
        self.assertEqual(result.headers["x-content-type-options"], "nosniff")
        self.assertIn("script-src 'self'", result.headers["content-security-policy"])
        self.assertEqual(result.headers["cache-control"], "no-store")

    def test_body_limit_and_json_content_type_are_enforced(self):
        headers = {"X-Requested-With": "LuxmedAutoBook", "Origin": self.settings.app_url}
        oversized = self.client.post("/api/auth/login", content=b"x" * 65537,
                                     headers={**headers, "Content-Type": "application/json"})
        self.assertEqual(oversized.status_code, 413)
        wrong_type = self.client.post("/api/auth/login", content="username=owner&password=hidden",
                                      headers={**headers, "Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(wrong_type.status_code, 415)

    def test_invalid_token_validation_never_echoes_submitted_secret(self):
        self.setup_owner()
        secret = "s3cr3t"
        result = self.mutation("/api/connection/token", {"access_token": secret})
        self.assertEqual(result.status_code, 422)
        self.assertNotIn(secret, result.text)
        self.assertNotIn('"input"', result.text)

    def test_provider_secrets_are_encrypted_and_absent_from_public_responses(self):
        self.setup_owner()
        password = "provider-private-password-9"
        result = self.mutation("/api/connection/login", {
            "username": "patientone", "password": password, "remember_password": True,
        })
        self.assertEqual(result.status_code, 200, result.text)
        stored = self.app.state.db.one("SELECT * FROM connection")
        serialized = json.dumps(stored)
        for secret in (password, "private-access-token-patientone", "private-refresh-token-patientone", "private-mobile-token-patientone"):
            self.assertNotIn(secret, serialized)
            self.assertNotIn(secret, result.text)
            for path in ("/api/connection", "/api/dashboard", "/api/events", "/api/auth/me"):
                self.assertNotIn(secret, self.client.get(path).text)
        decrypted = self.app.state.vault.decrypt(stored["credentials_enc"])
        self.assertEqual(decrypted["password"], password)

    def test_password_change_invalidates_all_preexisting_sessions(self):
        self.setup_owner()
        first_token = self.client.cookies.get(self.cookie_name)
        login = self.mutation("/api/auth/login", {"username": "owner", "password": self.password})
        self.csrf = login.json()["csrf_token"]
        second_token = self.client.cookies.get(self.cookie_name)
        self.assertNotEqual(first_token, second_token)
        new_password = "Different-private-password-73"
        change = self.mutation("/api/auth/password", {"current_password": self.password, "new_password": new_password})
        self.assertEqual(change.status_code, 200, change.text)
        self.assertEqual(self.app.state.db.one("SELECT COUNT(*) AS n FROM sessions")["n"], 0)
        for token in (first_token, second_token):
            self.client.cookies.clear()
            self.client.cookies.set(self.cookie_name, token)
            self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.client.cookies.clear()
        old_login = self.mutation("/api/auth/login", {"username": "owner", "password": self.password}, csrf=False)
        self.assertEqual(old_login.status_code, 401)
        new_login = self.mutation("/api/auth/login", {"username": "owner", "password": new_password}, csrf=False)
        self.assertEqual(new_login.status_code, 200)

    def test_failed_logins_are_rate_limited(self):
        self.setup_owner()
        self.mutation("/api/auth/logout")
        for _ in range(5):
            response = self.mutation("/api/auth/login", {"username": "owner", "password": "incorrect"}, csrf=False)
            self.assertEqual(response.status_code, 401)
        blocked = self.mutation("/api/auth/login", {"username": "owner", "password": self.password}, csrf=False)
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.headers["Retry-After"], "900")

    def test_switching_patient_pauses_old_watch_and_rejects_reuse(self):
        self.setup_owner()
        self.mutation("/api/connection/login", {"username": "alice", "password": "unused"})
        created = self.mutation("/api/watches", self.watch())
        self.assertEqual(created.status_code, 201, created.text)
        identifier = created.json()["id"]
        self.assertEqual(created.json()["service_name"], "Internista testowy")
        self.assertEqual(created.json()["city_name"], "Warszawa")
        self.mutation("/api/connection/login", {"username": "bob", "password": "unused"})
        rule = self.client.get("/api/watches").json()[0]
        self.assertEqual(rule["status"], "paused")
        self.assertTrue(rule["account_mismatch"])
        self.assertEqual(self.mutation(f"/api/watches/{identifier}/resume").status_code, 409)
        self.assertEqual(self.mutation(f"/api/watches/{identifier}/check").status_code, 409)
        self.assertEqual(self.mutation(f"/api/watches/{identifier}", self.watch(), method="PUT").status_code, 409)

    def test_patient_switch_during_catalog_validation_cannot_rebind_new_watch(self):
        self.setup_owner()
        self.mutation("/api/connection/login", {"username": "alice", "password": "unused"})
        engine = self.app.state.engine
        original_catalogs = engine.catalogs

        async def catalogs_then_patient_switch(*args, **kwargs):
            result = await original_catalogs(*args, **kwargs)
            await engine.connect("bob", "unused")
            return result

        engine.catalogs = catalogs_then_patient_switch
        response = self.mutation("/api/watches", self.watch())
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.client.get("/api/watches").json(), [])

    def test_unknown_provider_catalog_ids_are_rejected(self):
        self.setup_owner()
        body = self.watch()
        body["service_id"] = "made-up-id"
        response = self.mutation("/api/watches", body)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.client.get("/api/watches").json(), [])

    def test_provider_rate_limit_persists_shared_cooldown(self):
        self.setup_owner()
        async def limited(*args, **kwargs):
            raise RateLimited(retry_after=1234)
        self.provider.catalogs = limited
        response = self.client.get("/api/catalogs")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "1234")
        self.assertIsNotNone(self.app.state.db.runtime_get("provider_cooldown"))

    def test_second_process_lock_prevents_touching_active_database(self):
        self.setup_owner()
        other = create_app(self.settings, IdentityProvider())
        with self.assertRaisesRegex(RuntimeError, "Another AutoBook process"):
            with TestClient(other):
                self.fail("Second instance must not acquire the same data directory.")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_password_hashes_are_salted_and_never_accept_wrong_password(self):
        first = hash_password(self.password)
        second = hash_password(self.password)
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password(self.password, first))
        self.assertFalse(verify_password("not-the-password", first))
        self.assertFalse(verify_password(self.password, "malformed"))


if __name__ == "__main__":
    unittest.main()
