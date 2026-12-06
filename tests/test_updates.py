"""Update checks stay offline: no GitHub client, no Docker, no booking."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import __version__
from app.config import Settings
from app.db import Database, iso
from app.main import create_app
from app.updates import (
    is_newer,
    manual_command,
    public_status,
    reconcile_request,
    refresh_cache,
    release_from_tag,
    store_cache,
    updater_ready,
)
from tests.test_security import IdentityProvider

ROOT = Path(__file__).resolve().parents[1]


class VersionTests(unittest.TestCase):
    def test_numeric_order_is_not_lexical(self):
        self.assertTrue(is_newer("0.10.0", "0.9.0"))
        self.assertFalse(is_newer("0.9.0", "0.10.0"))
        self.assertFalse(is_newer("1.2.3", "1.2.3"))
        self.assertTrue(is_newer("1.0.0", "0.9.9"))

    def test_only_plain_release_tags_are_accepted(self):
        parsed = release_from_tag("v0.2.0")
        self.assertEqual(parsed["version"], "0.2.0")
        self.assertEqual(parsed["tag"], "v0.2.0")
        self.assertEqual(parsed["url"], "https://github.com/mkasjanowicz/luxmed-autobook/releases/tag/v0.2.0")
        for bad in ("v1.2.3-rc1", "0.2.0", "v0.2.0;rm", "v0.2", "refs/tags/v0.2.0", "v0.2.0/../../../etc"):
            self.assertIsNone(release_from_tag(bad), bad)

    def test_manual_command_uses_the_validated_tag(self):
        self.assertEqual(
            manual_command("0.2.0"),
            "git fetch --tags && git checkout v0.2.0 && docker compose up -d --build",
        )
        self.assertIsNone(manual_command("0.2.0;rm"))


class RequestFileTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.data = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def status(self, **overrides):
        payload = {
            "auto": True,
            "available": True,
            "pending_booking": False,
            "latest": "0.2.0",
            "command": manual_command("0.2.0"),
        }
        payload.update(overrides)
        return payload

    def test_a_blocked_booking_never_leaves_a_request(self):
        path = self.data / "update-request.json"
        path.write_text('{"version":"0.2.0","tag":"v0.2.0"}\n', encoding="utf-8")
        reconcile_request(self.data, self.status(pending_booking=True))
        self.assertFalse(path.exists())
        reconcile_request(self.data, self.status(auto=False))
        self.assertFalse(path.exists())
        reconcile_request(self.data, self.status(latest="0.2.0;rm", command="git checkout v0.2.0;rm"))
        self.assertFalse(path.exists())

    def test_an_idle_opt_in_writes_only_the_plain_tag(self):
        reconcile_request(self.data, self.status())
        path = self.data / "update-request.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"version": "0.2.0", "tag": "v0.2.0"})
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.directory.name) / "app.db")
        self.db.initialize()

    def tearDown(self):
        self.directory.cleanup()

    def test_a_failed_check_keeps_the_last_good_release(self):
        store_cache(self.db, release_from_tag("v1.2.3"))

        async def fail():
            return {"error": "unavailable"}

        kept = asyncio.run(refresh_cache(self.db, force=True, fetcher=fail))
        self.assertEqual(kept["version"], "1.2.3")
        self.assertFalse(kept.get("error"))

    def test_the_first_failure_is_stored_without_a_version(self):
        async def fail():
            return {"error": "unavailable"}

        stored = asyncio.run(refresh_cache(self.db, force=True, fetcher=fail))
        self.assertEqual(stored["error"], "unavailable")
        self.assertIsNone(stored["version"])

    def test_a_foreign_cached_url_is_not_what_the_panel_shows(self):
        newer = f"{int(__version__.split('.')[0]) + 1}.0.0"
        store_cache(self.db, {"version": newer, "tag": f"v{newer}", "url": "https://evil.example/v1", "error": None})
        status = public_status(self.db, Path(self.directory.name), blocked=False)
        self.assertTrue(status["available"])
        self.assertEqual(status["url"], f"https://github.com/mkasjanowicz/luxmed-autobook/releases/tag/v{newer}")
        self.assertIn(f"git checkout v{newer}", status["command"])


class HeartbeatTests(unittest.TestCase):
    def test_only_a_recent_heartbeat_counts_as_ready(self):
        with tempfile.TemporaryDirectory() as name:
            data = Path(name)
            path = data / "updater-heartbeat"
            path.write_text("now\n", encoding="utf-8")
            self.assertTrue(updater_ready(data))
            old = time.time() - 120
            os.utime(path, (old, old))
            self.assertFalse(updater_ready(data))


class UpdateApiTests(unittest.TestCase):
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
        self.app = create_app(self.settings, IdentityProvider())
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.calls = 0

        async def forbidden():
            self.calls += 1
            raise AssertionError("The update check must not use the network in tests.")

        import app.updates as updates
        self.updates = updates
        self.original = updates.fetch_latest_release
        updates.fetch_latest_release = forbidden

    def tearDown(self):
        self.updates.fetch_latest_release = self.original
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def mutation(self, path, body=None, *, method="POST", csrf=True):
        headers = {"X-Requested-With": "LuxmedAutoBook", "Origin": self.settings.app_url}
        if csrf and getattr(self, "csrf", ""):
            headers["X-CSRF-Token"] = self.csrf
        return self.client.request(method, path, json=body, headers=headers)

    def setup_owner(self):
        response = self.mutation("/api/auth/setup", {
            "username": "owner", "password": self.password, "setup_token": self.setup_token,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]

    def seed(self, version):
        store_cache(self.app.state.db, release_from_tag(f"v{version}"))

    def test_a_fresh_cache_is_returned_without_fetching(self):
        self.assertEqual(self.client.get("/api/update").status_code, 401)
        self.setup_owner()
        newer = f"{int(__version__.split('.')[0]) + 1}.0.0"
        self.seed(newer)
        response = self.client.get("/api/update")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["current"], __version__)
        self.assertEqual(body["latest"], newer)
        self.assertTrue(body["available"])
        self.assertFalse(body["auto"])
        self.assertFalse(body["can_apply"])
        self.assertFalse(body["pending_booking"])
        self.assertEqual(self.calls, 0)
        self.assertFalse((self.settings.data_dir / "update-request.json").exists())

    def test_auto_update_waits_until_the_booking_is_no_longer_blocked(self):
        self.setup_owner()
        newer = f"{int(__version__.split('.')[0]) + 1}.0.0"
        self.seed(newer)
        now = iso()
        db = self.app.state.db
        db.execute(
            "INSERT INTO watches(id,account_key,config_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            ("w-update", "acc", "{}", "paused", now, now),
        )
        db.execute(
            "INSERT INTO bookings(id,watch_id,account_key,status,snapshot_json,message,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            ("b-update", "w-update", "acc", "uncertain", "{}", "pending", now, now),
        )
        denied = self.mutation("/api/update", {"auto": True}, method="PUT", csrf=False)
        self.assertEqual(denied.status_code, 403)
        accepted = self.mutation("/api/update", {"auto": True}, method="PUT")
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertTrue(accepted.json()["pending_booking"])
        self.assertTrue(accepted.json()["auto"])
        self.assertFalse((self.settings.data_dir / "update-request.json").exists())
        db.execute("UPDATE bookings SET status='confirmed' WHERE id='b-update'")
        released = self.client.get("/api/update")
        self.assertFalse(released.json()["pending_booking"])
        request = json.loads((self.settings.data_dir / "update-request.json").read_text(encoding="utf-8"))
        self.assertEqual(request, {"version": newer, "tag": f"v{newer}"})
        self.assertEqual(self.calls, 0)


class UpdaterScriptTests(unittest.TestCase):
    def run_shell(self, script: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["sh", "-c", "set +e; . ./scripts/self_update.sh; set +e; " + script],
            cwd=ROOT,
            env={**os.environ, "SELF_UPDATE_TEST": "1"},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_the_script_parses_and_rejects_foreign_targets(self):
        syntax = subprocess.run(["sh", "-n", "scripts/self_update.sh"], cwd=ROOT, check=False)
        self.assertEqual(syntax.returncode, 0)
        good = self.run_shell('valid_version "0.2.0"; printf "%s" $?')
        self.assertEqual(good.stdout, "0", good.stderr)
        bad = self.run_shell('valid_version "0.2.0;rm"; printf "%s" $?')
        self.assertEqual(bad.stdout, "1", bad.stderr)
        remote = self.run_shell('allowed_remote "https://github.com/mkasjanowicz/luxmed-autobook.git"; printf "%s" $?')
        self.assertEqual(remote.stdout, "0", remote.stderr)
        foreign = self.run_shell('allowed_remote "https://github.com/other/luxmed-autobook.git"; printf "%s" $?')
        self.assertEqual(foreign.stdout, "1", foreign.stderr)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as handle:
            handle.write('{"version":"0.2.0","tag":"v0.2.0"}\n')
            path = handle.name
        try:
            read = self.run_shell(f'version=$(json_field "{path}" version); tag=$(json_field "{path}" tag); printf "%s %s" "$version" "$tag"')
        finally:
            os.unlink(path)
        self.assertEqual(read.stdout, "0.2.0 v0.2.0", read.stderr)
