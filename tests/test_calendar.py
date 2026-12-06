"""Private iCalendar feed and visit download."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import tempfile
import unittest

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.calendar import render_calendar
from app.config import Settings
from app.db import iso, json_dump, utcnow
from app.main import create_app
from app.scheduling import parse_instant
from tests.test_security import IdentityProvider


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.settings = Settings(
            data_dir=Path(self.directory.name), secret_key=Fernet.generate_key().decode(),
            setup_token="s" * 40, app_url="http://testserver", demo=True, min_poll_seconds=1, worker_enabled=False,
        )
        self.app = create_app(self.settings, IdentityProvider())
        self.client = TestClient(self.app)
        self.client.__enter__()
        response = self.client.post("/api/auth/setup", json={"username": "owner", "password": "A-private-panel-password-42", "setup_token": self.settings.setup_token},
                                    headers={"X-Requested-With": "LuxmedAutoBook", "Origin": "http://testserver"})
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf = response.json()["csrf_token"]
        self.headers = {"X-Requested-With": "LuxmedAutoBook", "Origin": "http://testserver", "X-CSRF-Token": self.csrf}

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def insert_booking(self, identifier: str, when, doctor: str = "ZZDoktor") -> None:
        self.app.state.db.execute(
            "INSERT INTO watches(id,account_key,config_json,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
            (identifier, "acct", "{}", "booked", iso(), iso()),
        )
        end = when + timedelta(minutes=20)
        snapshot = {"starts_at": iso(when), "ends_at": iso(end), "service_name": "Internista " + identifier,
                    "facility_name": "Centrum", "doctor_name": doctor, "mode": "in_person", "message": "Potwierdzono"}
        self.app.state.db.execute(
            "INSERT INTO bookings(id,watch_id,account_key,status,snapshot_json,message,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
            (identifier, identifier, "acct", "confirmed", json_dump(snapshot), "Potwierdzono", iso(), iso()),
        )

    def test_lines_fold_on_octet_boundaries_and_keep_uid(self):
        start = utcnow() + timedelta(days=1)
        body = render_calendar([{
            "uid": "wizyta@luxmed-autobook", "start": start, "end": start + timedelta(minutes=30),
            "summary": "Ł" * 80, "location": "Placówka", "description": "Opis " * 40, "reminder_minutes": 15,
        }])
        self.assertIn("UID:wizyta@luxmed-autobook", body)
        self.assertIn("TRIGGER:-PT15M", body)
        for line in body.split("\r\n"):
            if line:
                self.assertLessEqual(len(line.encode()), 75)

    def test_feed_hides_unknown_tokens_and_rotation_invalidates_the_old_url(self):
        soon = utcnow() + timedelta(days=2)
        old = utcnow() - timedelta(days=200)
        self.insert_booking("soon", soon)
        self.insert_booking("old", old, doctor="Stary")
        self.assertEqual(self.client.get("/calendar/not-a-real-token.ics").status_code, 404)
        saved = self.client.put("/api/settings/calendar", json={"enabled": True, "reminder_minutes": 30, "include_doctor": True}, headers=self.headers)
        self.assertEqual(saved.status_code, 200, saved.text)
        url = saved.json()["url"]
        self.assertTrue(url.startswith("http://testserver/calendar/"))
        token = url.rsplit("/", 1)[1]
        feed = self.client.get("/calendar/" + token)
        self.assertEqual(feed.status_code, 200, feed.text)
        self.assertIn("UID:soon@luxmed-autobook", feed.text)
        self.assertNotIn("UID:old@luxmed-autobook", feed.text)
        self.assertIn("ZZDoktor", feed.text)
        self.assertIn("TRIGGER:-PT30M", feed.text)
        self.assertIn("BEGIN:VCALENDAR", feed.text)
        hidden = self.client.put("/api/settings/calendar", json={"enabled": True, "reminder_minutes": 0, "include_doctor": False}, headers=self.headers)
        self.assertEqual(hidden.status_code, 200, hidden.text)
        quiet = self.client.get("/calendar/" + token)
        self.assertNotIn("ZZDoktor", quiet.text)
        self.assertNotIn("VALARM", quiet.text)
        rotated = self.client.post("/api/settings/calendar/rotate", json={}, headers=self.headers)
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertNotEqual(rotated.json()["url"], url)
        self.assertEqual(self.client.get("/calendar/" + token).status_code, 404)
        new_token = rotated.json()["url"].rsplit("/", 1)[1]
        self.assertIn("UID:soon@luxmed-autobook", self.client.get("/calendar/" + new_token).text)
        self.client.put("/api/settings/calendar", json={"enabled": False, "reminder_minutes": 60, "include_doctor": True}, headers=self.headers)
        self.assertEqual(self.client.get("/calendar/" + new_token).status_code, 404)
        single = self.client.get("/api/bookings/soon/calendar.ics")
        self.assertEqual(single.status_code, 200)
        self.assertIn("UID:soon@luxmed-autobook", single.text)
        self.assertGreater(parse_instant(iso(soon)).timestamp(), 0)

    def test_database_upgrade_adds_session_method_and_version_two(self):
        import sqlite3
        legacy = Path(self.directory.name) / "legacy.db"
        connection = sqlite3.connect(legacy)
        connection.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)")
        connection.execute("INSERT INTO schema_version VALUES(1,'2020-01-01T00:00:00+00:00')")
        connection.execute("CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, csrf_token TEXT NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL)")
        connection.commit()
        connection.close()
        from app.db import Database
        Database(legacy).initialize()
        connection = sqlite3.connect(legacy)
        columns = [row[1] for row in connection.execute("PRAGMA table_info(sessions)")]
        version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        connection.close()
        self.assertIn("auth_method", columns)
        self.assertEqual(version, 2)
