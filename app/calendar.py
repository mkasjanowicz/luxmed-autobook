"""iCalendar export shared by single-visit downloads and the private subscription feed."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from app.db import Database, iso
from app.scheduling import parse_instant
from app.security import Vault, token_hash


def escape_text(value: str) -> str:
    return (value.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n")
            .replace(",", "\\,").replace(";", "\\;"))


def fold_line(line: str) -> list[str]:
    """RFC 5545 folds at 75 octets and never splits a UTF-8 code point."""
    folded: list[str] = []
    part = ""
    for character in line:
        if len((part + character).encode()) > 75:
            folded.append(part)
            part = " "
        part += character
    folded.append(part)
    return folded


def render_calendar(events: list[dict], *, calendar_name: str = "Luxmed AutoBook") -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Luxmed AutoBook//PL", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", "X-WR-CALNAME:" + escape_text(calendar_name)]
    for event in events:
        lines.extend(_event_lines(event))
    lines.append("END:VCALENDAR")
    folded: list[str] = []
    for line in lines:
        folded.extend(fold_line(line))
    return "\r\n".join(folded) + "\r\n"


def _event_lines(event: dict) -> list[str]:
    from datetime import timezone
    stamp = datetime.now(timezone.utc)
    lines = ["BEGIN:VEVENT", f"UID:{escape_text(event['uid'])}", f"DTSTAMP:{_utc(stamp)}",
             f"DTSTART:{_utc(event['start'])}", f"DTEND:{_utc(event['end'])}",
             "SUMMARY:" + escape_text(event["summary"]), "LOCATION:" + escape_text(event.get("location") or ""),
             "DESCRIPTION:" + escape_text(event.get("description") or ""), "STATUS:CONFIRMED"]
    minutes = int(event.get("reminder_minutes") or 0)
    if minutes > 0:
        lines.extend(["BEGIN:VALARM", f"TRIGGER:-PT{minutes}M", "ACTION:DISPLAY",
                      "DESCRIPTION:" + escape_text(event["summary"]), "END:VALARM"])
    lines.append("END:VEVENT")
    return lines


def _utc(value: datetime) -> str:
    from datetime import timezone
    return value.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def booking_to_event(booking: dict, *, demo: bool, include_doctor: bool, reminder_minutes: int) -> dict:
    start = parse_instant(booking["starts_at"])
    end = parse_instant(booking["ends_at"]) if booking.get("ends_at") else start + timedelta(minutes=30)
    summary = ("DEMO • " if demo else "") + (booking.get("service_name") or "Wizyta")
    doctor = booking.get("doctor_name") or ""
    description = booking.get("message") or ""
    if include_doctor and doctor:
        description = doctor + ("\n" + description if description else "")
    location = {"phone": "Telefon — numer w profilu LUX MED",
                "video": "Wideo — aplikacja lub Portal Pacjenta LUX MED"}.get(booking.get("mode"), booking.get("facility_name") or "")
    return {"uid": f"{booking['id']}@luxmed-autobook", "start": start, "end": end, "summary": summary,
            "location": location, "description": description, "reminder_minutes": reminder_minutes}


def _new_token(vault: Vault) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, vault.encrypt(token)


def load_calendar(db: Database, vault: Vault, app_url: str) -> dict:
    row = db.one("SELECT * FROM calendar_feed WHERE id=1")
    if not row:
        return {"enabled": False, "reminder_minutes": 60, "include_doctor": True, "url": None}
    url = None
    if row["token_enc"]:
        url = f"{app_url}/calendar/{vault.decrypt(row['token_enc'])}.ics"
    return {"enabled": bool(row["enabled"]), "reminder_minutes": row["reminder_minutes"],
            "include_doctor": bool(row["include_doctor"]), "url": url}


def save_calendar(db: Database, vault: Vault, app_url: str, *, enabled: bool, reminder_minutes: int,
                  include_doctor: bool) -> dict:
    row = db.one("SELECT * FROM calendar_feed WHERE id=1")
    token_hash_value = row["token_hash"] if row else None
    token_enc = row["token_enc"] if row else None
    if enabled and not token_enc:
        token, token_enc = _new_token(vault)
        token_hash_value = token_hash(token)
    _upsert(db, enabled, token_hash_value, token_enc, reminder_minutes, include_doctor)
    return load_calendar(db, vault, app_url)


def rotate_calendar(db: Database, vault: Vault, app_url: str) -> dict:
    """Replace the secret URL and leave the feed enabled so the new address works immediately."""
    row = db.one("SELECT * FROM calendar_feed WHERE id=1")
    token, token_enc = _new_token(vault)
    _upsert(db, True, token_hash(token), token_enc, row["reminder_minutes"] if row else 60,
            bool(row["include_doctor"]) if row else True)
    return load_calendar(db, vault, app_url)


def _upsert(db: Database, enabled: bool, token_hash_value: str | None, token_enc: str | None,
            reminder_minutes: int, include_doctor: bool) -> None:
    db.execute(
        "INSERT INTO calendar_feed(id,enabled,token_hash,token_enc,reminder_minutes,include_doctor,updated_at) "
        "VALUES(1,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled, token_hash=excluded.token_hash, "
        "token_enc=excluded.token_enc, reminder_minutes=excluded.reminder_minutes, "
        "include_doctor=excluded.include_doctor, updated_at=excluded.updated_at",
        (int(enabled), token_hash_value, token_enc, reminder_minutes, int(include_doctor), iso()),
    )


def feed_matches(db: Database, token: str) -> dict | None:
    import hmac
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,128}", token or ""):
        return None
    row = db.one("SELECT * FROM calendar_feed WHERE id=1 AND enabled=1")
    if not row or not row["token_hash"]:
        return None
    digest = token_hash(token)
    if not hmac.compare_digest(row["token_hash"], digest):
        return None
    return row
