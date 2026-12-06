import asyncio
import hashlib
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet

from app.config import Settings
from app.db import Database, iso, json_dump, utcnow
from app.engine import Engine, StateConflict
from app.providers.base import (AuthenticationRequired, AuthSession, BookingPolicyRejected, BookingResult, BookingUncertain, ProviderError,
                                RateLimited, RemoteAppointment, Slot, SlotUnavailable)
from app.scheduling import WARSAW
from app.security import Vault


class FakeProvider:
    def __init__(self, slot):
        self.slot = slot
        self.book_calls = 0
        self.search_calls = 0
        self.failure = None
        self.search_failure = None
        self.remote = []
        self.patient = "patient-one"

    async def login(self, username, password):
        return AuthSession("very-secret-access-token", "very-secret-refresh-token", iso(utcnow() + timedelta(days=1)), self.patient,
                           "Test Patient", metadata={"mobile_access_token": "secret-mobile-token"})

    async def refresh(self, session):
        return await self.login("", "")

    async def validate_session(self, session):
        return await self.login("", "")

    async def search(self, session, criteria, date_from, date_to):
        self.search_calls += 1
        if self.search_failure:
            raise self.search_failure
        return [self.slot]

    async def appointments(self, session, *, date_from=None, date_to=None):
        return self.remote

    async def book(self, session, slot, phone=None, *, package_only=True, max_price="0.00"):
        self.book_calls += 1
        self.last_policy = (package_only, max_price)
        if self.failure:
            raise self.failure
        return BookingResult("remote-123", price="0.00")

    async def close(self):
        pass


class EngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(data_dir=Path(self.tmp.name), secret_key=Fernet.generate_key().decode(), setup_token="test-bootstrap-token" * 2,
                                 demo=True, min_poll_seconds=1, worker_enabled=False)
        self.db = Database(Path(self.tmp.name) / "app.db")
        self.db.initialize()
        self.vault = Vault(self.settings.secret_key)
        tomorrow = utcnow().astimezone(WARSAW).date() + timedelta(days=1)
        start = datetime.combine(tomorrow, datetime.min.time(), WARSAW) + timedelta(hours=17)
        self.slot = Slot("provider-slot", start.isoformat(), (start + timedelta(minutes=20)).isoformat(), "10", "Internista", "20", "Centrum", "30", "Lekarz", "in_person", None,
                         raw={"term": {"clinicId": 21}})
        self.provider = FakeProvider(self.slot)
        self.engine = Engine(self.db, self.vault, self.provider, self.settings)
        self.engine.initialize()
        await self.engine.connect("testpatient", "password")
        self.config = {"name": "Internista po pracy", "service_id": "10", "service_name": "Internista", "city_id": "1", "city_name": "Warszawa",
                       "facility_ids": [], "facility_names": [], "doctor_ids": [], "doctor_names": [], "mode": "in_person",
                       "date_from": tomorrow.isoformat(), "date_to": (tomorrow + timedelta(days=5)).isoformat(),
                       "time_windows": [{"days": list(range(7)), "start": "16:00", "end": "20:00"}], "excluded_dates": [],
                       "auto_book": True, "package_only": True, "max_price": "0.00", "min_notice_minutes": 120,
                       "phone": None, "poll_interval_seconds": 300}

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def watch(self, **overrides):
        identifier = uuid4().hex
        self.db.execute("INSERT INTO watches(id,account_key,config_json,status,created_at,updated_at,next_check_at) VALUES(?,?,?,'active',?,?,?)",
                        (identifier, self.engine.account_key(), json_dump(self.config | overrides), iso(), iso(), iso()))
        return identifier

    def row(self, identifier):
        return self.db.one("SELECT * FROM watches WHERE id=?", (identifier,))

    def due(self):
        self.db.runtime_set("next_scan_at", iso(utcnow() - timedelta(seconds=1)))
        self.db.execute("UPDATE watches SET next_check_at=?", (iso(utcnow() - timedelta(seconds=1)),))

    async def test_unattended_booking_stops_watch_and_similar_searches(self):
        first, second = self.watch(), self.watch()
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 1)
        states = {self.row(first)["status"], self.row(second)["status"]}
        self.assertEqual(states, {"booked", "paused"})
        self.assertEqual(self.provider.last_policy, (True, "0.00"))
        booking = self.db.one("SELECT * FROM bookings")
        self.assertEqual(booking["status"], "confirmed")
        self.assertEqual(self.engine.booking_output(booking["id"])["price"], "0.00")
        self.due()
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 1)

    async def test_monitor_only_never_books_and_manual_booking_works(self):
        identifier = self.watch(auto_book=False)
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 0)
        slot = self.db.one("SELECT id FROM slots WHERE watch_id=?", (identifier,))
        result = await self.engine.book(identifier, slot["id"])
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(self.provider.book_calls, 1)

    async def test_unknown_commit_blocks_all_retries_until_resolved(self):
        identifier = self.watch()
        self.provider.failure = BookingUncertain("unknown result")
        await self.engine.tick()
        self.assertEqual(self.row(identifier)["status"], "verification_required")
        self.assertTrue(self.engine.blocked_booking())
        another = self.watch()
        self.due()
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 1)
        booking = self.db.one("SELECT id FROM bookings")
        await self.engine.verify_booking(booking["id"])
        self.assertTrue(self.engine.blocked_booking())  # empty list never proves failure
        await self.engine.resolve_booking(booking["id"])
        self.assertFalse(self.engine.blocked_booking())
        self.assertEqual(self.row(identifier)["status"], "paused")

    async def test_unexpected_post_write_exception_is_uncertain(self):
        identifier = self.watch()
        self.provider.failure = RuntimeError("network stack lost result")
        await self.engine.tick()
        self.assertEqual(self.row(identifier)["status"], "verification_required")
        self.assertEqual(self.db.one("SELECT status FROM bookings")["status"], "uncertain")

    async def test_explicit_rejection_does_not_create_confirmation(self):
        identifier = self.watch()
        self.provider.failure = SlotUnavailable("already taken")
        await self.engine.tick()
        self.assertEqual(self.row(identifier)["status"], "active")
        self.assertEqual(self.db.one("SELECT status FROM bookings")["status"], "failed")
        self.assertFalse(self.engine.blocked_booking())

    async def test_rate_limit_is_shared_across_searches(self):
        self.watch()
        self.watch()
        self.provider.search_failure = RateLimited(retry_after=900)
        await self.engine.tick()
        await self.engine.tick()
        self.assertEqual(self.provider.search_calls, 1)
        self.assertGreater(self.db.runtime_get("provider_cooldown"), iso())

    async def test_pending_crash_is_recovered_without_remote_write(self):
        identifier = self.watch(auto_book=False)
        await self.engine.tick()
        slot = self.db.one("SELECT * FROM slots")
        self.db.execute("INSERT INTO bookings VALUES(?,?,?,?,?,?,?,?,?,?)", ("pending-booking", identifier, slot["id"], self.engine.account_key(), "pending", None, "{}", "pending", iso(), iso()))
        self.engine.initialize()
        self.assertEqual(self.db.one("SELECT status FROM bookings")["status"], "uncertain")
        self.assertEqual(self.row(identifier)["status"], "verification_required")
        self.assertEqual(self.provider.book_calls, 0)

    async def test_reconciliation_compares_actual_clinic_not_only_group(self):
        identifier = self.watch()
        self.provider.failure = BookingUncertain("unknown")
        await self.engine.tick()
        booking = self.db.one("SELECT id FROM bookings")
        self.provider.remote = [RemoteAppointment("remote-recovered", self.slot.starts_at, self.slot.ends_at, "", "Internista", "21", "Centrum", "30", "Lekarz", "in_person")]
        result = await self.engine.verify_booking(booking["id"])
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(self.row(identifier)["status"], "booked")
        self.assertEqual(self.provider.book_calls, 1)

    async def test_conflicting_existing_visit_prevents_new_write(self):
        identifier = self.watch()
        self.provider.remote = [RemoteAppointment("existing", self.slot.starts_at, self.slot.ends_at, "999", "Different", "21", "Centrum", "30", "Lekarz", "in_person")]
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 0)
        self.assertIsNone(self.db.one("SELECT id FROM bookings"))

    async def test_wrong_patient_pauses_rules_and_cannot_book_them(self):
        identifier = self.watch(auto_book=False)
        await self.engine.tick()
        slot = self.db.one("SELECT id FROM slots")
        self.provider.patient = "different-patient"
        await self.engine.connect("second", "password")
        self.assertEqual(self.row(identifier)["status"], "paused")
        with self.assertRaises(StateConflict):
            await self.engine.book(identifier, slot["id"])
        self.assertEqual(self.provider.book_calls, 0)

    async def test_concurrent_manual_requests_only_make_one_booking(self):
        identifier = self.watch(auto_book=False)
        await self.engine.tick()
        slot = self.db.one("SELECT id FROM slots")
        results = await asyncio.gather(self.engine.book(identifier, slot["id"]), self.engine.book(identifier, slot["id"]), return_exceptions=True)
        self.assertEqual(self.provider.book_calls, 1)
        self.assertEqual(sum(isinstance(result, StateConflict) for result in results), 1)

    async def test_encrypted_auth_and_password_opt_in(self):
        row = self.db.one("SELECT * FROM connection")
        self.assertNotIn("very-secret", row["auth_enc"])
        self.assertIsNone(row["credentials_enc"])
        await self.engine.connect("testpatient", "sensitive-password", remember=True)
        row = self.db.one("SELECT * FROM connection")
        self.assertNotIn("sensitive-password", row["credentials_enc"])
        self.assertEqual(self.vault.decrypt(row["credentials_enc"])["password"], "sensitive-password")
        output = json.dumps(self.engine.connection())
        self.assertNotIn("sensitive-password", output)
        self.assertNotIn("very-secret", output)

    async def test_paused_one_off_check_never_auto_books(self):
        identifier = self.watch()
        self.db.execute("UPDATE watches SET status='paused',check_requested=1 WHERE id=?", (identifier,))
        await self.engine.tick()
        self.assertEqual(self.provider.search_calls, 1)
        self.assertEqual(self.provider.book_calls, 0)
        self.assertEqual(self.row(identifier)["status"], "paused")
        self.assertEqual(self.row(identifier)["check_requested"], 0)

    async def test_live_and_demo_cannot_share_database(self):
        self.db.runtime_set("database_mode", "live")
        with self.assertRaises(RuntimeError):
            self.engine.initialize()

    async def test_rejected_expensive_first_slot_does_not_hide_later_free_slot(self):
        identifier = self.watch()
        later = replace(self.slot, id="later-free-slot", starts_at=(datetime.fromisoformat(self.slot.starts_at) + timedelta(hours=1)).isoformat(),
                        ends_at=(datetime.fromisoformat(self.slot.ends_at) + timedelta(hours=1)).isoformat())
        async def search(*args, **kwargs):
            return [self.slot, later]
        async def book(session, slot, phone=None, **kwargs):
            self.provider.book_calls += 1
            if slot.id == self.slot.id:
                raise BookingPolicyRejected("Cena przekracza limit.")
            return BookingResult("later-confirmed", price="0.00")
        self.provider.search = search
        self.provider.book = book
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 2)
        self.assertEqual(self.row(identifier)["status"], "booked")
        self.assertEqual([r["status"] for r in self.db.all("SELECT status FROM bookings ORDER BY rowid")], ["failed", "confirmed"])

    async def test_bounded_candidates_skip_previously_rejected_in_next_cycle(self):
        identifier = self.watch()
        candidates = [replace(self.slot, id=f"candidate-{index}", starts_at=(datetime.fromisoformat(self.slot.starts_at) + timedelta(minutes=25 * index)).isoformat(),
                              ends_at=(datetime.fromisoformat(self.slot.ends_at) + timedelta(minutes=25 * index)).isoformat()) for index in range(4)]
        async def search(*args, **kwargs):
            return candidates
        async def book(session, slot, phone=None, **kwargs):
            self.provider.book_calls += 1
            if slot.id != "candidate-3":
                raise BookingPolicyRejected("Skierowanie wymagane.")
            return BookingResult("fourth-confirmed", price="0.00")
        self.provider.search = search
        self.provider.book = book
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 3)
        self.assertEqual(self.row(identifier)["status"], "active")
        self.due()
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 4)
        self.assertEqual(self.row(identifier)["status"], "booked")

    async def test_uncertain_rate_limit_stops_candidates_and_preserves_cooldown(self):
        self.watch()
        async def search(*args, **kwargs):
            return [self.slot, replace(self.slot, id="later")]
        self.provider.search = search
        self.provider.failure = BookingUncertain("429 after confirm", retry_after=900)
        await self.engine.tick()
        self.assertEqual(self.provider.book_calls, 1)
        self.assertTrue(self.engine.blocked_booking())
        self.assertGreater(self.db.runtime_get("provider_cooldown"), iso())

    def expire_session(self, seconds=-30):
        session = AuthSession(**self.vault.decrypt(self.engine._row()["auth_enc"]))
        session.expires_at = iso(utcnow() + timedelta(seconds=seconds))
        self.engine._persist_session(session)

    async def test_rejected_refresh_falls_back_to_remembered_credentials(self):
        await self.engine.connect("testpatient", "password", remember=True)
        identifier = self.watch(auto_book=False)
        self.expire_session()
        logins = []
        async def refresh(session):
            raise AuthenticationRequired("refresh rejected")
        async def login(username, password):
            logins.append(username)
            return await FakeProvider.login(self.provider, username, password)
        self.provider.refresh, self.provider.login = refresh, login
        await self.engine.tick()
        self.assertEqual(logins, ["testpatient"])
        self.assertEqual(self.engine._row()["status"], "connected")
        self.assertEqual(self.row(identifier)["status"], "active")
        self.assertEqual(self.provider.search_calls, 1)

    async def test_rejected_refresh_without_credentials_requires_login(self):
        identifier = self.watch(auto_book=False)
        self.expire_session()
        async def refresh(session):
            raise AuthenticationRequired("refresh rejected")
        self.provider.refresh = refresh
        await self.engine.tick()
        self.assertEqual(self.engine._row()["status"], "needs_auth")
        self.assertEqual(self.row(identifier)["status"], "needs_auth")

    async def test_session_is_refreshed_before_expiry_between_scans(self):
        self.watch(auto_book=False)
        self.db.runtime_set("next_scan_at", iso(utcnow() + timedelta(minutes=5)))
        self.expire_session(seconds=90)
        refreshes = []
        async def refresh(session):
            refreshes.append(session.expires_at)
            return await FakeProvider.login(self.provider, "", "")
        self.provider.refresh = refresh
        await self.engine.tick()
        self.assertEqual(len(refreshes), 1)
        self.assertEqual(self.provider.search_calls, 0)
        self.assertGreater(self.engine._row()["expires_at"], iso(utcnow() + timedelta(hours=1)))
        await self.engine.tick()
        self.assertEqual(len(refreshes), 1)

    def test_unknown_doctor_id_never_proves_existing_booking(self):
        slot = replace(self.slot, doctor_id="0")
        remote = RemoteAppointment("booking", slot.starts_at, slot.ends_at, slot.service_id, slot.service_name, "21", "Centrum", "0", "", "in_person")
        self.assertFalse(self.engine._same_appointment(remote, slot))


if __name__ == "__main__":
    unittest.main()
