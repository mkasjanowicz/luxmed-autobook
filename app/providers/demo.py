"""Explicit offline simulator. It never imports or contacts the live provider."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.db import Database
from app.providers.base import AuthSession, BookingResult, RemoteAppointment, Slot, SlotUnavailable

TZ = ZoneInfo("Europe/Warsaw")


class DemoProvider:
    def __init__(self, db: Database):
        self.db = db

    async def login(self, username: str, password: str) -> AuthSession:
        return AuthSession(access_token="demo-offline-session", refresh_token="demo-offline-refresh",
                           expires_at=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
                           patient_id="demo-patient", display_name="Pacjent demonstracyjny",
                           metadata={"mobile_access_token": "demo-offline-mobile", "can_book": True})

    async def refresh(self, session: AuthSession) -> AuthSession:
        return await self.login("demo", "demo")

    async def validate_session(self, session: AuthSession) -> AuthSession:
        return await self.login("demo", "demo")

    async def catalogs(self, session: AuthSession, city_id: str | None = None,
                       service_id: str | None = None, mode: str | None = None) -> dict:
        if mode == "phone":
            services = [{"id": "phone-internist", "name": "Teleporada internisty (DEMO)"},
                        {"id": "phone-dermatologist", "name": "Teleporada dermatologa (DEMO)"}]
            facilities = [{"id": "demo-phone", "name": "Konsultacje telefoniczne — DEMO"}]
        elif mode == "video":
            services = [{"id": "video-psychiatrist", "name": "Konsultacja psychiatryczna - wideo (DEMO)"},
                        {"id": "video-psychologist", "name": "Konsultacja psychologiczna - wideo (DEMO)"}]
            facilities = [{"id": "demo-video", "name": "Wideokonsultacje — DEMO"}]
        else:
            services = [{"id": "internist", "name": "Konsultacja internisty (DEMO)"},
                        {"id": "dermatologist", "name": "Konsultacja dermatologa (DEMO)"},
                        {"id": "cardiologist", "name": "Konsultacja kardiologa (DEMO)"}]
            lat, lng = (50.0614, 19.9366) if city_id == "2" else (52.2297, 21.0122)
            facilities = [{"id": f"demo-{city_id or '1'}-1", "name": "Centrum medyczne • Centrum (DEMO)",
                           "latitude": lat, "longitude": lng},
                          {"id": f"demo-{city_id or '1'}-2", "name": "Centrum medyczne • Północ (DEMO)",
                           "latitude": lat + 0.035, "longitude": lng - 0.012}]
        return {"cities": [{"id": "1", "name": "Warszawa"}, {"id": "2", "name": "Kraków"}],
                "services": services,
                "facilities": facilities,
                "doctors": [{"id": "demo-doctor-1", "name": "Anna Przykładowa (DEMO)"},
                            {"id": "demo-doctor-2", "name": "Jan Przykładowy (DEMO)"}],
                "modes": ["in_person", "phone", "video"]}

    async def search(self, session: AuthSession, criteria: dict, date_from: str, date_to: str) -> list[Slot]:
        catalog = await self.catalogs(session, criteria["city_id"], criteria["service_id"], criteria["mode"])
        results = []
        start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
        existing = {appointment.id for appointment in await self.appointments(session)}
        for offset in range(min((end - start).days + 1, 90)):
            day = start + timedelta(days=offset)
            for index, (hour, minute) in enumerate([(8, 0), (10, 0), (12, 30), (16, 0), (17, 30), (18, 30)]):
                facility = catalog["facilities"][index % len(catalog["facilities"])]
                doctor = catalog["doctors"][index % 2]
                instant = datetime.combine(day, time(hour, minute), TZ)
                identity = f'{criteria["service_id"]}|{instant.isoformat()}|{facility["id"]}|{doctor["id"]}'
                slot_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
                if f"DEMO-{slot_id}" in existing:
                    continue
                results.append(Slot(id=slot_id, starts_at=instant.isoformat(),
                                    ends_at=(instant + timedelta(minutes=20)).isoformat(),
                                    service_id=criteria["service_id"], service_name=criteria["service_name"],
                                    facility_id=facility["id"], facility_name=facility["name"],
                                    doctor_id=doctor["id"], doctor_name=doctor["name"],
                                    mode=criteria["mode"], price="0.00", is_package=True,
                                    raw={"demo": True, "id": slot_id}))
        return results

    async def book(self, session: AuthSession, slot: Slot, phone: str | None = None, *,
                   package_only: bool = True, max_price: str = "0.00") -> BookingResult:
        appointments = await self.appointments(session)
        identity = f"DEMO-{slot.id}"
        if any(appointment.id == identity for appointment in appointments):
            raise SlotUnavailable("Ten demonstracyjny termin został już zarezerwowany.")
        appointment = RemoteAppointment(id=identity, starts_at=slot.starts_at, ends_at=slot.ends_at,
                                        service_id=slot.service_id, service_name=slot.service_name,
                                        facility_id=slot.facility_id, facility_name=slot.facility_name,
                                        doctor_id=slot.doctor_id, doctor_name=slot.doctor_name, mode=slot.mode)
        appointments.append(appointment)
        self.db.runtime_set("demo_appointments", json.dumps([asdict(item) for item in appointments]))
        return BookingResult(appointment_id=identity, message="Rezerwacja demonstracyjna. Nie utworzono prawdziwej wizyty.",
                             price="0.00", currency="PLN")

    async def appointments(self, session: AuthSession, *, date_from: str | None = None, date_to: str | None = None) -> list[RemoteAppointment]:
        raw = json.loads(self.db.runtime_get("demo_appointments", "[]"))
        return [RemoteAppointment(**item) for item in raw
                if (not date_from or item["starts_at"][:10] >= date_from)
                and (not date_to or item["starts_at"][:10] <= date_to)]

    async def close(self) -> None:
        pass
