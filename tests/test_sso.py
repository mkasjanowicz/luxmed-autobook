"""OIDC and trusted-proxy login. The identity provider is an in-memory stand-in."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import runpy
import tempfile
import time
import unittest
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from app.config import Settings
from app.main import create_app
from app import sso
from tests.test_security import IdentityProvider


ISSUER = "http://127.0.0.1:9/realms/test"


class FakeProvider:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.nonce = "unset-nonce"
        self.sub = "user-123"
        self.aud = "autobook"
        self.groups = ["admins"]
        self.issuer = ISSUER
        self.use_other_key = False

    def jwk(self) -> dict:
        data = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        data.update({"kid": "test-key", "alg": "RS256", "use": "sig"})
        return data

    def token(self) -> str:
        payload = {"iss": self.issuer, "sub": self.sub, "aud": self.aud, "nonce": self.nonce, "groups": self.groups,
                   "email": "owner@example.com", "exp": int(time.time()) + 300, "iat": int(time.time())}
        key = self.other if self.use_other_key else self.key
        return jwt.encode(payload, key, algorithm="RS256", headers={"kid": "test-key"})

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={
                "issuer": self.issuer, "authorization_endpoint": self.issuer + "/auth",
                "token_endpoint": self.issuer + "/token", "jwks_uri": self.issuer + "/jwks",
            })
        if path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "access", "token_type": "Bearer", "id_token": self.token()})
        if path.endswith("/jwks"):
            return httpx.Response(200, json={"keys": [self.jwk()]})
        return httpx.Response(404, json={"error": "missing"})


class SsoTests(unittest.TestCase):
    password = "A-private-panel-password-42"

    def setUp(self):
        sso.clear_caches()
        self.directory = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.directory.name), secret_key=Fernet.generate_key().decode(), setup_token="s" * 40,
            app_url="http://testserver", demo=True, min_poll_seconds=1, worker_enabled=False,
        )
        self.idp = FakeProvider()
        self.app = create_app(self.settings, IdentityProvider())
        self.client = TestClient(self.app)
        self.client.__enter__()
        self._http = sso.http_client
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def fake():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.idp.handler)) as client:
                yield client

        sso.http_client = fake
        response = self.client.post("/api/auth/setup", json={"username": "owner", "password": self.password, "setup_token": "s" * 40},
                                    headers=self.headers_for())
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]

    def tearDown(self):
        sso.http_client = self._http
        sso.clear_caches()
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def headers_for(self, csrf: str | None = None) -> dict:
        headers = {"X-Requested-With": "LuxmedAutoBook", "Origin": "http://testserver"}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        return headers

    def auth_body(self, **changes) -> dict:
        body = {
            "password_login": True,
            "oidc": {"enabled": False, "button_label": "Pocket ID", "issuer": ISSUER, "client_id": "autobook",
                     "client_secret": "", "clear_client_secret": False, "scopes": "openid profile email", "required_group": ""},
            "header_auth": {"enabled": False, "header_name": "Remote-User", "trusted_proxies": [], "allowed_users": []},
        }
        for key, value in changes.items():
            if "." not in key:
                body[key] = value
                continue
            section, name = key.split(".", 1)
            body[section][name] = value
        return body

    def save_auth(self, **changes):
        response = self.client.put("/api/settings/auth", json=self.auth_body(**changes), headers=self.headers_for(self.csrf))
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def start(self, path: str) -> tuple[str, str]:
        response = self.client.get(path, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text)
        query = parse_qs(urlparse(response.headers["location"]).query)
        self.idp.nonce = query["nonce"][0]
        return query["state"][0], response.headers["location"]

    def callback(self, state: str):
        return self.client.get(f"/api/auth/oidc/callback?code=abc&state={state}", follow_redirects=False)

    def test_oidc_links_owner_then_logs_in_and_rejects_other_subjects(self):
        saved = self.save_auth(**{"oidc.enabled": True, "oidc.client_secret": "super-secret-value"})
        self.assertTrue(saved.json()["oidc"]["has_client_secret"])
        self.assertNotIn("super-secret-value", saved.text)
        self.assertNotIn("super-secret-value", self.client.get("/api/settings/auth").text)
        stored = self.app.state.db.one("SELECT config_json, secret_enc FROM auth_settings WHERE id=1")
        self.assertNotIn("super-secret-value", stored["config_json"])
        self.assertNotIn("super-secret-value", json.dumps(self.client.get("/api/events").json()))
        state, _location = self.start("/api/auth/oidc/link")
        linked = self.callback(state)
        self.assertEqual(linked.status_code, 303, linked.text)
        self.assertIn("sso=linked", parse_qs(urlparse(linked.headers["location"]).query)["next"][0])
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.json()["auth_method"], "oidc")
        self.csrf = me.json()["csrf_token"]
        identity = self.app.state.db.one("SELECT subject FROM user_identities")
        self.assertEqual(identity["subject"], "user-123")
        self.client.post("/api/auth/logout", json={}, headers=self.headers_for(self.csrf))
        state, _location = self.start("/api/auth/oidc/start")
        logged = self.callback(state)
        self.assertEqual(logged.status_code, 303, logged.text)
        self.assertIn("/static/sso-done.html", logged.headers["location"])
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["auth_method"], "oidc")
        again = self.callback(state)
        self.assertIn("sso_error=invalid", again.headers["location"])

    def test_wrong_nonce_audience_signature_and_unlinked_subject_do_not_create_a_session(self):
        self.save_auth(**{"oidc.enabled": True})
        state, _location = self.start("/api/auth/oidc/start")
        denied = self.callback(state)
        self.assertIn("sso_error=not_linked", denied.headers["location"])
        self.assertNotIn("autobook_demo_session", denied.headers.get("set-cookie", ""))
        state, _location = self.start("/api/auth/oidc/link")
        self.idp.nonce = "different-nonce-value"
        self.assertIn("sso_error=invalid", self.callback(state).headers["location"])
        state, _location = self.start("/api/auth/oidc/link")
        self.idp.aud = "someone-else"
        self.assertIn("sso_error=invalid", self.callback(state).headers["location"])
        self.idp.aud = "autobook"
        state, _location = self.start("/api/auth/oidc/link")
        self.idp.use_other_key = True
        self.assertIn("sso_error=invalid", self.callback(state).headers["location"])
        self.idp.use_other_key = False
        self.assertEqual(self.app.state.db.one("SELECT COUNT(*) AS n FROM user_identities")["n"], 0)

    def test_required_group_blocks_login(self):
        self.save_auth(**{"oidc.enabled": True, "oidc.required_group": "admins"})
        state, _location = self.start("/api/auth/oidc/link")
        self.idp.groups = ["visitors"]
        self.assertIn("sso_error=group", self.callback(state).headers["location"])

    def proxy_exchange(self):
        async def run():
            outsider = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=("203.0.113.8", 9)), base_url="http://testserver")
            trusted = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app, client=("10.1.2.3", 9)), base_url="http://testserver")
            try:
                spoofed = await outsider.get("/api/auth/me", headers={"Remote-User": "mike"})
                me = await trusted.get("/api/auth/me", headers={"Remote-User": "mike"})
                saved = await trusted.put("/api/settings/auth", json=self.auth_body(**{
                    "password_login": False, "header_auth.enabled": True, "header_auth.trusted_proxies": ["10.1.2.3"],
                    "header_auth.allowed_users": ["mike"],
                }), headers=self.headers_for(me.json().get("csrf_token", "")))
                return spoofed, me, saved
            finally:
                await outsider.aclose()
                await trusted.aclose()
        return asyncio.run(run())

    def test_header_from_untrusted_address_is_ignored_and_password_lockout_is_guarded(self):
        self.save_auth(**{"header_auth.enabled": True, "header_auth.trusted_proxies": ["10.1.2.3"], "header_auth.allowed_users": ["mike"]})
        spoofed, me, saved = self.proxy_exchange()
        self.assertEqual(spoofed.status_code, 401, spoofed.text)
        blocked = self.client.put("/api/settings/auth", json=self.auth_body(**{
            "password_login": False, "header_auth.enabled": True, "header_auth.trusted_proxies": ["10.1.2.3"],
            "header_auth.allowed_users": ["mike"],
        }), headers=self.headers_for(self.csrf))
        self.assertEqual(blocked.status_code, 422, blocked.text)
        wide = self.client.put("/api/settings/auth", json=self.auth_body(**{
            "header_auth.enabled": True, "header_auth.trusted_proxies": ["0.0.0.0/0"], "header_auth.allowed_users": ["mike"],
        }), headers=self.headers_for(self.csrf))
        self.assertEqual(wide.status_code, 422, wide.text)
        self.assertEqual(me.status_code, 200, me.text)
        self.assertEqual(me.json()["auth_method"], "header")
        self.assertEqual(saved.status_code, 200, saved.text)
        refused = self.client.post("/api/auth/login", json={"username": "owner", "password": self.password}, headers=self.headers_for())
        self.assertEqual(refused.status_code, 403, refused.text)

    def test_reset_script_enables_password_and_disables_sso(self):
        self.save_auth(**{"oidc.enabled": True})
        previous = {key: os.environ.get(key) for key in ("APP_SECRET_KEY", "APP_SETUP_TOKEN", "APP_DATA_DIR", "APP_URL", "APP_DEMO", "APP_COOKIE_SECURE", "APP_MIN_POLL_SECONDS")}
        os.environ["APP_SECRET_KEY"] = self.settings.secret_key
        os.environ["APP_SETUP_TOKEN"] = self.settings.setup_token
        os.environ["APP_DATA_DIR"] = str(self.settings.data_dir)
        os.environ["APP_URL"] = self.settings.app_url
        os.environ["APP_DEMO"] = "true"
        os.environ["APP_COOKIE_SECURE"] = "false"
        os.environ["APP_MIN_POLL_SECONDS"] = "1"
        try:
            runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "reset_auth.py"), run_name="__main__")
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        current = self.client.get("/api/settings/auth").json()
        self.assertTrue(current["password_login"])
        self.assertFalse(current["oidc"]["enabled"])

    def test_discovery_reports_the_provider_without_leaking_a_secret(self):
        probed = self.client.post("/api/settings/auth/oidc/test", json={"issuer": ISSUER}, headers=self.headers_for(self.csrf))
        self.assertEqual(probed.status_code, 200, probed.text)
        self.assertEqual(probed.json()["issuer"], ISSUER)
        self.assertTrue(probed.json()["authorization_endpoint"].startswith(ISSUER))
