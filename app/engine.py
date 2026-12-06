"""Persistent search and booking engine. One account, one serialized writer.

A durable pending row is committed BEFORE a remote booking request. An ambiguous
write is never retried. After a crash it becomes uncertain and requires read-only
reconciliation or an explicit user resolution. Database updates never pretend
that a remote write and a SQLite transaction form one atomic transaction.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
from dataclasses import asdict
from datetime import date, timedelta
from uuid import uuid4

from app.config import Settings
from app.db import Database, iso, json_dump, utcnow
from app.providers.base import (AuthenticationRequired, AuthSession, BookingPolicyRejected, BookingUncertain,
                                Provider, ProviderError, RateLimited, RemoteAppointment,
                                SchemaChanged, Slot, SlotUnavailable)
from app.scheduling import WARSAW, matches, parse_instant
from app.security import Vault

logger = logging.getLogger("autobook.worker")


class StateConflict(Exception):
    """The request is valid, but unsafe in the current persistent state."""


class Engine:
    def __init__(self, db: Database, vault: Vault, provider: Provider, settings: Settings):
        self.db, self.vault, self.provider, self.settings = db, vault, provider, settings
        self.lock = asyncio.Lock()
        self.stopping = asyncio.Event()
        self.running = False
        self.catalog_cache: dict[tuple, tuple] = {}

    def initialize(self) -> None:
        mode = "demo" if self.settings.demo else "live"
        previous_mode = self.db.runtime_get("database_mode")
        if previous_mode and previous_mode != mode:
            raise RuntimeError("Live and demo require separate APP_DATA_DIR directories / volumes")
        self.db.runtime_set("database_mode", mode)
        self.db.execute("INSERT OR IGNORE INTO connection(id,status,mode,updated_at) VALUES(1,'disconnected',?,?)", (mode, iso()))
        with self.db.session(write=True) as con:
            pending = con.execute("SELECT id,watch_id FROM bookings WHERE status='pending'").fetchall()
            for row in pending:
                con.execute("UPDATE bookings SET status='uncertain',message=?,updated_at=? WHERE id=?",
                            ("Proces przerwano w trakcie rezerwacji. Sprawdź wynik w Portalu Pacjenta.", iso(), row["id"]))
                con.execute("UPDATE watches SET status='verification_required',last_error=?,updated_at=? WHERE id=?",
                            ("Wymagana weryfikacja przerwanej rezerwacji.", iso(), row["watch_id"]))
        if pending:
            self.db.event("recovery", "Wykryto przerwaną rezerwację. Nowe rezerwacje są wstrzymane do weryfikacji.", "warning")

    def _row(self) -> dict:
        return self.db.one("SELECT * FROM connection WHERE id=1") or {}

    def connection(self) -> dict:
        row = self._row()
        session = AuthSession(**self.vault.decrypt(row["auth_enc"])) if row.get("auth_enc") else None
        return {"status": row.get("status", "disconnected"), "mode": row.get("mode", "demo" if self.settings.demo else "live"),
                "username": row.get("username"), "account_label": session.display_name if session else None,
                "expires_at": row.get("expires_at"), "last_error": row.get("last_error"),
                "has_refresh_token": bool(session and session.refresh_token),
                "can_book": bool(session and (self.settings.demo or session.metadata.get("mobile_access_token"))),
                "remember_password": bool(row.get("credentials_enc"))}

    def account_key(self) -> str | None:
        return self._row().get("account_key")

    def blocked_booking(self) -> bool:
        return bool(self.db.one("SELECT id FROM bookings WHERE status IN ('pending','uncertain') LIMIT 1"))

    def _persist_session(self, session: AuthSession) -> None:
        self.db.execute("UPDATE connection SET auth_enc=?,expires_at=?,updated_at=? WHERE id=1",
                        (self.vault.encrypt(asdict(session)), session.expires_at, iso()))

    def _accept_connection(self, session: AuthSession, username: str | None, credentials: dict | None = None) -> None:
        if not session.patient_id:
            raise SchemaChanged("LUX MED nie zwrócił identyfikatora pacjenta. Połączenie nie zostało zapisane.")
        identity = hashlib.sha256(str(session.patient_id).encode()).hexdigest()
        previous = self._row()
        if self.blocked_booking() and previous.get("account_key") != identity:
            raise StateConflict("Najpierw wyjaśnij wynik oczekującej rezerwacji przed zmianą konta pacjenta.")
        with self.db.session(write=True) as con:
            con.execute("UPDATE connection SET status='connected',username=?,account_key=?,auth_enc=?,credentials_enc=?,expires_at=?,last_error=NULL,updated_at=? WHERE id=1",
                        (username or session.display_name or "Sesja Portalu Pacjenta", identity,
                         self.vault.encrypt(asdict(session)), self.vault.encrypt(credentials) if credentials else None,
                         session.expires_at, iso()))
            con.execute("UPDATE watches SET status='paused',last_error=?,updated_at=? WHERE account_key<>? AND status IN ('active','needs_auth','error')",
                        ("Wyszukiwanie należy do innego konta pacjenta.", iso(), identity))
            con.execute("UPDATE watches SET status='active',last_error=NULL,next_check_at=?,updated_at=? WHERE account_key=? AND status='needs_auth'",
                        (iso(), iso(), identity))
        self.catalog_cache.clear()
        self.db.event("connection", "Połączono konto demonstracyjne." if self.settings.demo else "Połączono konto LUX MED.", "success")

    async def connect(self, username: str, password: str, remember: bool = False) -> dict:
        async with self.lock:
            session = await self.provider.login(username, password)
            self._accept_connection(session, username, {"username": username, "password": password} if remember else None)
            return self.connection()

    async def import_token(self, access_token: str, refresh_token: str | None, mobile_access_token: str | None = None,
                           client_id: str | None = None) -> dict:
        async with self.lock:
            metadata = {"mobile_access_token": mobile_access_token} if mobile_access_token else {}
            if client_id:
                metadata["client_id"] = client_id
            session = AuthSession(access_token=access_token, refresh_token=refresh_token,
                                  metadata=metadata)
            session = await self.provider.validate_session(session)
            self._accept_connection(session, None)
            return self.connection()

    async def disconnect(self) -> None:
        async with self.lock:
            if self.blocked_booking():
                raise StateConflict("Najpierw sprawdź wynik niepotwierdzonej rezerwacji. Odłączenie usunęłoby sesję potrzebną do jej weryfikacji.")
            with self.db.session(write=True) as con:
                con.execute("UPDATE connection SET status='disconnected',username=NULL,account_key=NULL,auth_enc=NULL,credentials_enc=NULL,expires_at=NULL,last_error=NULL,updated_at=? WHERE id=1", (iso(),))
                con.execute("UPDATE watches SET status='needs_auth',last_error=?,updated_at=? WHERE status='active'",
                            ("Konto LUX MED jest odłączone.", iso()))
            self.catalog_cache.clear()
            self.db.event("disconnect", "Odłączono konto i usunięto zapisane dane sesji.")

    async def _session(self, margin_seconds: int = 60) -> AuthSession:
        row = self._row()
        if row.get("status") != "connected" or not row.get("auth_enc"):
            raise AuthenticationRequired("Połącz konto LUX MED w ustawieniach.")
        session = AuthSession(**self.vault.decrypt(row["auth_enc"]))
        expiry = parse_instant(session.expires_at) if session.expires_at else None
        if expiry and expiry <= utcnow() + timedelta(seconds=margin_seconds):
            refreshed = None
            if session.refresh_token:
                try:
                    refreshed = await self.provider.refresh(session)
                except AuthenticationRequired:
                    # LUX MED rejects the refresh grant once the access token has expired.
                    if not row.get("credentials_enc"):
                        raise
            if refreshed is None and row.get("credentials_enc"):
                credentials = self.vault.decrypt(row["credentials_enc"])
                refreshed = await self.provider.login(credentials["username"], credentials["password"])
            if refreshed is None:
                raise AuthenticationRequired("Sesja LUX MED wygasła. Zaloguj się ponownie lub zaimportuj nową sesję.")
            session = refreshed
            if not session.patient_id or hashlib.sha256(str(session.patient_id).encode()).hexdigest() != row["account_key"]:
                raise AuthenticationRequired("Odnowiona sesja dotyczy innego pacjenta. Połącz konto ponownie.")
            self._persist_session(session)
        return session

    async def _keep_session_alive(self) -> None:
        """Refresh shortly before expiry while searches run; scans are rarer than the token lifetime."""
        if not self.db.one("SELECT id FROM watches WHERE account_key=? AND status='active' LIMIT 1", (self.account_key(),)):
            return
        expires_at = self._row().get("expires_at")
        if not expires_at or parse_instant(expires_at) > utcnow() + timedelta(seconds=120):
            return
        cooldown = self.db.runtime_get("provider_cooldown")
        if cooldown and cooldown > iso():
            return
        try:
            await self._session(margin_seconds=120)
        except AuthenticationRequired as exc:
            self.authentication_lost(str(exc))
        except RateLimited as exc:
            self._rate_limit(exc)
        except ProviderError:
            logger.warning("Session keep-alive failed; the next scan will retry")

    def authentication_lost(self, message: str) -> None:
        self.db.execute("UPDATE connection SET status='needs_auth',last_error=?,updated_at=? WHERE id=1", (message, iso()))
        self.db.execute("UPDATE watches SET status='needs_auth',last_error=?,updated_at=? WHERE status='active'", (message, iso()))
        self.db.event("authentication", message, "warning")

    async def catalogs(self, city_id: str | None, service_id: str | None, mode: str | None) -> dict:
        async with self.lock:
            key = (self.account_key(), city_id, service_id, mode)
            cached = self.catalog_cache.get(key)
            if cached and cached[0] > utcnow():
                return cached[1]
            cooldown = self.db.runtime_get("provider_cooldown")
            if cooldown and cooldown > iso():
                raise RateLimited("LUX MED ograniczył zapytania. Poczekaj na zakończenie przerwy.")
            try:
                session = await self._session()
                result = await self.provider.catalogs(session, city_id, service_id, mode)
                self._persist_session(session)
            except AuthenticationRequired as exc:
                self.authentication_lost(str(exc))
                raise
            except RateLimited as exc:
                self._rate_limit(exc)
                raise
            result.setdefault("modes", ["in_person", "phone", "video"])
            self.catalog_cache[key] = (utcnow() + timedelta(minutes=10), result)
            return result

    def _rate_limit(self, exc: RateLimited) -> None:
        until = iso(utcnow() + timedelta(seconds=exc.retry_after))
        self.db.runtime_set("provider_cooldown", until)
        self.db.runtime_set("next_scan_at", until)
        self.db.event("rate_limit", "LUX MED ograniczył zapytania. Automatyczna przerwa zgodnie z odpowiedzią serwisu.", "warning")

    async def run(self) -> None:
        self.running = True
        try:
            while not self.stopping.is_set():
                try:
                    await self.tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Do not log request/response bodies, auth material, or personal data.
                    logger.error("Worker cycle failed; inspect sanitized events in the panel")
                try:
                    await asyncio.wait_for(self.stopping.wait(), timeout=5)
                except TimeoutError:
                    pass
        finally:
            self.running = False

    async def tick(self) -> None:
        async with self.lock:
            self.db.runtime_set("last_tick", iso())
            today = utcnow().astimezone(WARSAW).date().isoformat()
            for row in self.db.all("SELECT id,config_json FROM watches WHERE status='active'"):
                if json.loads(row["config_json"])["date_to"] < today:
                    self.db.execute("UPDATE watches SET status='expired',updated_at=? WHERE id=?", (iso(), row["id"]))
                    self.db.event("expired", "Zakres dat wyszukiwania zakończył się.", watch_id=row["id"])
            if self._row().get("status") != "connected":
                return
            next_scan = self.db.runtime_get("next_scan_at")
            if next_scan and next_scan > iso():
                await self._keep_session_alive()
                return
            row = self.db.one("SELECT * FROM watches WHERE account_key=? AND ((status='active' AND (next_check_at IS NULL OR next_check_at<=?)) OR (status='paused' AND check_requested=1)) ORDER BY check_requested DESC,COALESCE(next_check_at,created_at),created_at LIMIT 1",
                              (self.account_key(), iso()))
            if not row:
                return
            self.db.runtime_set("next_scan_at", iso(utcnow() + timedelta(seconds=self.settings.min_poll_seconds)))
            await self._scan(row)

    async def _scan(self, watch: dict) -> None:
        criteria = json.loads(watch["config_json"])
        interval = max(criteria["poll_interval_seconds"], self.settings.min_poll_seconds)
        next_time = iso(utcnow() + timedelta(seconds=interval + random.randint(0, max(1, interval // 10))))
        self.db.execute("UPDATE watches SET last_checked_at=?,next_check_at=?,check_count=check_count+1,check_requested=0,updated_at=? WHERE id=?",
                        (iso(), next_time, iso(), watch["id"]))
        try:
            session = await self._session()
            start = max(criteria["date_from"], utcnow().astimezone(WARSAW).date().isoformat())
            slots = await self.provider.search(session, criteria, start, criteria["date_to"])
            self._persist_session(session)
            accepted = sorted((slot for slot in slots if matches(slot, criteria)), key=lambda slot: parse_instant(slot.starts_at))
            now = iso()
            new_count = 0
            saved_ids = []
            with self.db.session(write=True) as con:
                con.execute("UPDATE slots SET available=0 WHERE watch_id=?", (watch["id"],))
                for slot in accepted:
                    slot_id = hashlib.sha256(f'{watch["id"]}|{slot.id}'.encode()).hexdigest()[:32]
                    previous = con.execute("SELECT id,rejected_until FROM slots WHERE id=?", (slot_id,)).fetchone()
                    available = not (previous and previous["rejected_until"] and previous["rejected_until"] > now)
                    if available:
                        saved_ids.append(slot_id)
                    data = asdict(slot)
                    raw = data.pop("raw")
                    new_count += not bool(previous)
                    con.execute("INSERT INTO slots(id,watch_id,provider_id,data_json,raw_enc,first_seen_at,last_seen_at,available) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json,raw_enc=excluded.raw_enc,last_seen_at=excluded.last_seen_at,available=excluded.available",
                                (slot_id, watch["id"], slot.id, json_dump(data), self.vault.encrypt(raw), now, now, int(available)))
                con.execute("UPDATE watches SET match_count=?,failure_count=0,last_error=NULL,updated_at=? WHERE id=?", (len(saved_ids), now, watch["id"]))
                # Bound event volume and data growth without deleting booking evidence.
                con.execute("DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT 10000)")
                con.execute("DELETE FROM slots WHERE available=0 AND last_seen_at<? AND id NOT IN (SELECT slot_id FROM bookings WHERE slot_id IS NOT NULL)",
                            (iso(utcnow() - timedelta(days=30)),))
            self.db.event("scan", f"Sprawdzono terminy. Pasujące: {len(saved_ids)}; nowe: {new_count}.", "success" if saved_ids else "info", watch["id"])
            if criteria["auto_book"] and saved_ids and watch["status"] == "active":
                if self.blocked_booking():
                    self.db.execute("UPDATE watches SET last_error=? WHERE id=?", ("Automatyczne rezerwacje wstrzymane do wyjaśnienia wcześniejszej rezerwacji.", watch["id"]))
                    return
                if not self.connection()["can_book"]:
                    raise AuthenticationRequired("Sesja pozwala wyszukiwać, ale rezerwacja wymaga pełnego logowania / tokenu aplikacji mobilnej do sprawdzenia istniejących wizyt.")
                for candidate_id in saved_ids[:3]:
                    try:
                        await self._book(watch, candidate_id, session)
                        break
                    except (SlotUnavailable, BookingPolicyRejected) as exc:
                        self._reject_slot(candidate_id, str(exc))
                        self.db.event("candidate_skipped", "Pominięto termin: " + str(exc), "warning", watch["id"])
        except AuthenticationRequired as exc:
            self.authentication_lost(str(exc))
        except RateLimited as exc:
            self._rate_limit(exc)
            self.db.execute("UPDATE watches SET last_error=?,next_check_at=? WHERE id=?", (str(exc), self.db.runtime_get("provider_cooldown"), watch["id"]))
        except BookingUncertain:
            # _book already persisted the exact state and explanatory event.
            pass
        except SlotUnavailable as exc:
            self.db.event("slot_unavailable", str(exc), "warning", watch["id"])
        except (ProviderError, StateConflict) as exc:
            self._scan_failure(watch, str(exc), permanent=isinstance(exc, SchemaChanged))
        except Exception:
            self._scan_failure(watch, "Nie udało się sprawdzić terminów. Sprawdź połączenie i spróbuj ponownie.")

    def _scan_failure(self, watch: dict, message: str, permanent: bool = False) -> None:
        count = watch["failure_count"] + 1
        seconds = min(3600, max(self.settings.min_poll_seconds, 60 * 2 ** min(count, 6)))
        self.db.execute("UPDATE watches SET failure_count=?,last_error=?,status=?,next_check_at=?,updated_at=? WHERE id=? AND status='active'",
                        (count, message, "error" if permanent or count >= 5 else "active", iso(utcnow() + timedelta(seconds=seconds)), iso(), watch["id"]))
        self.db.event("search_error", message, "error", watch["id"])

    def _load_slot(self, slot_id: str) -> tuple[dict, Slot]:
        row = self.db.one("SELECT * FROM slots WHERE id=?", (slot_id,))
        if not row:
            raise StateConflict("Nie znaleziono terminu. Uruchom wyszukiwanie ponownie.")
        data = json.loads(row["data_json"])
        data["raw"] = self.vault.decrypt(row["raw_enc"])
        return row, Slot(**data)

    def _reject_slot(self, slot_id: str, reason: str) -> None:
        self.db.execute("UPDATE slots SET available=0,rejected_until=?,rejection_reason=? WHERE id=?",
                        (iso(utcnow() + timedelta(minutes=15)), reason, slot_id))

    @staticmethod
    def _same_appointment(appointment: RemoteAppointment, slot: Slot) -> bool:
        try:
            same_time = parse_instant(appointment.starts_at) == parse_instant(slot.starts_at)
        except ValueError:
            return False
        # Ambiguous / missing identifiers never count as a successful reconciliation.
        service_matches = (appointment.service_id == slot.service_id if appointment.service_id else
                           bool(appointment.service_name) and appointment.service_name.casefold().strip() == slot.service_name.casefold().strip())
        actual_clinic = str(slot.raw.get("term", {}).get("clinicId", ""))
        facility_matches = appointment.facility_id in {slot.facility_id, actual_clinic} - {"", "0", "-1"}
        return (appointment.status == "confirmed" and same_time and bool(appointment.id)
                and service_matches and appointment.mode == slot.mode
                and slot.doctor_id not in {"", "0", "-1"} and appointment.doctor_id == slot.doctor_id
                and bool(slot.facility_id) and facility_matches)

    async def book(self, watch_id: str, slot_id: str) -> dict:
        async with self.lock:
            watch = self.db.one("SELECT * FROM watches WHERE id=?", (watch_id,))
            if not watch or watch["status"] not in {"active", "paused"}:
                raise StateConflict("To wyszukiwanie nie może teraz rezerwować wizyt.")
            session = await self._session()
            return await self._book(watch, slot_id, session)

    async def _book(self, watch: dict, slot_id: str, session: AuthSession) -> dict:
        if watch["account_key"] != self.account_key():
            raise StateConflict("To wyszukiwanie należy do innego konta pacjenta.")
        if self.blocked_booking():
            raise StateConflict("Najpierw zweryfikuj wynik poprzedniej rezerwacji.")
        if not self.connection()["can_book"]:
            raise StateConflict("Rezerwacja wymaga pełnej sesji z dostępem do listy wizyt. Zaloguj się ponownie w ustawieniach.")
        cooldown = self.db.runtime_get("provider_cooldown")
        if cooldown and cooldown > iso():
            raise RateLimited("Rezerwacja jest wstrzymana na czas ograniczenia zapytań przez LUX MED.")
        criteria = json.loads(watch["config_json"])
        row, slot = self._load_slot(slot_id)
        if row["watch_id"] != watch["id"] or not row["available"] or not matches(slot, criteria):
            raise StateConflict("Termin nie spełnia aktualnych kryteriów lub nie jest już dostępny.")
        if parse_instant(row["last_seen_at"]) < utcnow() - timedelta(minutes=15):
            raise StateConflict("Wynik jest starszy niż 15 minut. Najpierw odśwież wyszukiwanie.")
        # Read-only preflight. If it fails, do NOT initiate a new booking.
        candidate_day = parse_instant(slot.starts_at).astimezone(WARSAW).date()
        upcoming = await self.provider.appointments(session, date_from=(candidate_day - timedelta(days=1)).isoformat(),
                                                    date_to=(candidate_day + timedelta(days=1)).isoformat())
        self._persist_session(session)
        existing = next((item for item in upcoming if self._same_appointment(item, slot)), None)
        # Avoid creating an overlapping visit (also across independent watches).
        if not existing:
            start = parse_instant(slot.starts_at)
            end = parse_instant(slot.ends_at) if slot.ends_at else start + timedelta(minutes=30)
            for appointment in upcoming:
                if appointment.status != "confirmed":
                    continue
                other_start = parse_instant(appointment.starts_at)
                other_end = parse_instant(appointment.ends_at) if appointment.ends_at else other_start + timedelta(minutes=30)
                if start < other_end and other_start < end:
                    raise SlotUnavailable("Termin koliduje z wizytą już zapisaną na koncie LUX MED.")
        booking_id = uuid4().hex
        snapshot = asdict(slot)
        snapshot.pop("raw", None)
        snapshot["watch_name"] = criteria["name"]
        snapshot["phone"] = None  # Phone consultation uses the verified LUX MED profile number.
        with self.db.session(write=True) as con:
            if con.execute("SELECT id FROM bookings WHERE status IN ('pending','uncertain') LIMIT 1").fetchone():
                raise StateConflict("Inna rezerwacja wymaga weryfikacji.")
            current = con.execute("SELECT status FROM watches WHERE id=?", (watch["id"],)).fetchone()
            if current["status"] not in {"active", "paused"}:
                raise StateConflict("Stan wyszukiwania zmienił się.")
            con.execute("INSERT INTO bookings(id,watch_id,slot_id,account_key,status,provider_booking_id,snapshot_json,message,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (booking_id, watch["id"], slot_id, watch["account_key"], "pending", None,
                         json_dump(snapshot), "Trwa potwierdzanie rezerwacji.", iso(), iso()))
            con.execute("UPDATE watches SET status='verification_required',updated_at=? WHERE id=?", (iso(), watch["id"]))
        if existing:
            self._confirm(booking_id, watch, existing.id, "Ta wizyta była już zarezerwowana na koncie LUX MED.")
            return self.booking_output(booking_id)
        try:
            result = await self.provider.book(session, slot, None, package_only=criteria["package_only"], max_price=criteria["max_price"])
            if result.status != "confirmed" or not result.appointment_id:
                raise BookingUncertain("LUX MED nie zwrócił jednoznacznego potwierdzenia rezerwacji.")
            if getattr(result, "price", None) is not None:
                snapshot["price"] = result.price
                snapshot["currency"] = getattr(result, "currency", "PLN")
                self.db.execute("UPDATE bookings SET snapshot_json=? WHERE id=?", (json_dump(snapshot), booking_id))
            self._persist_session(session)
            self._confirm(booking_id, watch, result.appointment_id, result.message)
        except BookingUncertain as exc:
            self._uncertain(booking_id, watch["id"], str(exc))
            if getattr(exc, "retry_after", None):
                self._rate_limit(RateLimited(retry_after=exc.retry_after))
            raise
        except (SlotUnavailable, AuthenticationRequired, RateLimited, SchemaChanged, ProviderError) as exc:
            # ProviderError is contractually a failure before confirm or an explicit
            # provider rejection; any unknown outcome must be BookingUncertain.
            with self.db.session(write=True) as con:
                con.execute("UPDATE bookings SET status='failed',message=?,updated_at=? WHERE id=?", (str(exc), iso(), booking_id))
                con.execute("UPDATE watches SET status=?,last_error=?,updated_at=? WHERE id=?", (watch["status"], str(exc), iso(), watch["id"]))
                if isinstance(exc, (SlotUnavailable, BookingPolicyRejected)):
                    con.execute("UPDATE slots SET available=0,rejected_until=?,rejection_reason=? WHERE id=?",
                                (iso(utcnow() + timedelta(minutes=15)), str(exc), slot_id))
            self.db.event("booking_failed", str(exc), "warning", watch["id"])
            raise
        except (Exception, asyncio.CancelledError) as exc:
            self._uncertain(booking_id, watch["id"], "Nie można ustalić wyniku rezerwacji. Sprawdź Portal Pacjenta; aplikacja nie ponowi zapisu.")
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise BookingUncertain("Nieznany wynik rezerwacji. Wymagana weryfikacja.") from exc
        return self.booking_output(booking_id)

    def _confirm(self, booking_id: str, watch: dict, provider_id: str, message: str) -> None:
        criteria = json.loads(watch["config_json"])
        with self.db.session(write=True) as con:
            con.execute("UPDATE bookings SET status='confirmed',provider_booking_id=?,message=?,updated_at=? WHERE id=?", (provider_id, message, iso(), booking_id))
            con.execute("UPDATE watches SET status='booked',last_error=NULL,updated_at=? WHERE id=?", (iso(), watch["id"]))
            con.execute("UPDATE slots SET available=0 WHERE watch_id=?", (watch["id"],))
            # Searches for the same service often represent alternative locations.
            # Pause them after success; do not silently create several appointments.
            others = con.execute("SELECT id,config_json FROM watches WHERE account_key=? AND status='active' AND id<>?", (watch["account_key"], watch["id"])).fetchall()
            for other in others:
                if json.loads(other["config_json"])["service_id"] == criteria["service_id"]:
                    con.execute("UPDATE watches SET status='paused',last_error=?,updated_at=? WHERE id=?",
                                ("Wstrzymano po rezerwacji tej samej usługi w innym wyszukiwaniu.", iso(), other["id"]))
        self.db.event("booked", message, "success", watch["id"])

    def _uncertain(self, booking_id: str, watch_id: str, message: str) -> None:
        with self.db.session(write=True) as con:
            con.execute("UPDATE bookings SET status='uncertain',message=?,updated_at=? WHERE id=?", (message, iso(), booking_id))
            con.execute("UPDATE watches SET status='verification_required',last_error=?,updated_at=? WHERE id=?", (message, iso(), watch_id))
        self.db.event("booking_uncertain", message, "warning", watch_id)

    def booking_output(self, booking_id: str) -> dict:
        row = self.db.one("SELECT * FROM bookings WHERE id=?", (booking_id,))
        if not row:
            raise StateConflict("Nie znaleziono rezerwacji.")
        snapshot = json.loads(row["snapshot_json"])
        result = {key: value for key, value in snapshot.items() if key not in {"id", "raw", "phone"}}
        result.update({key: row[key] for key in ("id", "watch_id", "status", "provider_booking_id", "message", "created_at", "updated_at")})
        return result

    async def verify_booking(self, booking_id: str) -> dict:
        async with self.lock:
            row = self.db.one("SELECT * FROM bookings WHERE id=?", (booking_id,))
            if not row or row["status"] != "uncertain":
                raise StateConflict("Można weryfikować tylko rezerwacje o nieznanym wyniku.")
            if row["account_key"] != self.account_key():
                raise StateConflict("Połącz konto pacjenta, którego dotyczy rezerwacja.")
            _, slot = self._load_slot(row["slot_id"])
            candidate_day = parse_instant(slot.starts_at).astimezone(WARSAW).date()
            session = await self._session()
            upcoming = await self.provider.appointments(session, date_from=(candidate_day - timedelta(days=1)).isoformat(),
                                                        date_to=(candidate_day + timedelta(days=1)).isoformat())
            self._persist_session(session)
            matching = [item for item in upcoming if self._same_appointment(item, slot)]
            if len(matching) == 1:
                watch = self.db.one("SELECT * FROM watches WHERE id=?", (row["watch_id"],))
                self._confirm(booking_id, watch, matching[0].id, "Potwierdzono wizytę na podstawie listy rezerwacji LUX MED.")
            else:
                self.db.execute("UPDATE bookings SET message=?,updated_at=? WHERE id=?",
                                ("Nie znaleziono jednoznacznego potwierdzenia. Sprawdź Portal Pacjenta; brak na liście nie dowodzi niepowodzenia rezerwacji.", iso(), booking_id))
            return self.booking_output(booking_id)

    async def resolve_booking(self, booking_id: str) -> dict:
        async with self.lock:
            row = self.db.one("SELECT * FROM bookings WHERE id=?", (booking_id,))
            if not row or row["status"] != "uncertain":
                raise StateConflict("Ta rezerwacja nie wymaga ręcznego wyjaśnienia.")
            with self.db.session(write=True) as con:
                con.execute("UPDATE bookings SET status='not_booked',message=?,updated_at=? WHERE id=?",
                            ("Użytkownik sprawdził Portal Pacjenta i potwierdził brak rezerwacji.", iso(), booking_id))
                con.execute("UPDATE watches SET status='paused',last_error=NULL,updated_at=? WHERE id=?", (iso(), row["watch_id"]))
            self.db.event("manual_resolution", "Ręcznie potwierdzono brak rezerwacji. Wyszukiwanie pozostaje wstrzymane.", "warning", row["watch_id"])
            return self.booking_output(booking_id)
