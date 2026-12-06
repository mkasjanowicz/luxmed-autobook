"""Pure policy matching, independent from provider/network and from the worker."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from app.providers.base import Slot

WARSAW = ZoneInfo("Europe/Warsaw")


def parse_instant(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        # Never guess an ambiguous wall clock returned by a provider.
        raise ValueError("Appointment timestamp requires a timezone")
    return result


def matches(slot: Slot, criteria: dict, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    try:
        instant = parse_instant(slot.starts_at)
    except (TypeError, ValueError):
        return False
    local = instant.astimezone(WARSAW)
    day = local.date().isoformat()
    if not criteria["date_from"] <= day <= criteria["date_to"]:
        return False
    if day in criteria.get("excluded_dates", []):
        return False
    if instant < now + timedelta(minutes=criteria.get("min_notice_minutes", 120)):
        return False
    if str(slot.service_id) != str(criteria["service_id"]) or slot.mode != criteria["mode"]:
        return False
    if criteria.get("facility_ids") and slot.facility_id not in criteria["facility_ids"]:
        return False
    if criteria.get("doctor_ids") and slot.doctor_id not in criteria["doctor_ids"]:
        return False
    minute = local.hour * 60 + local.minute
    second = minute * 60 + local.second
    accepted_time = False
    for window in criteria["time_windows"]:
        start_h, start_m = map(int, window["start"].split(":"))
        end_h, end_m = map(int, window["end"].split(":"))
        if local.weekday() in window["days"] and (start_h * 60 + start_m) * 60 <= second < (end_h * 60 + end_m) * 60:
            accepted_time = True
            break
    if not accepted_time:
        return False
    if slot.currency != "PLN":
        return False
    # Provider only returns binding valuation after reserving a short lock. Unknown
    # here is allowed; final max-price validation is mandatory BEFORE confirmation.
    if slot.price is not None:
        try:
            price = Decimal(slot.price)
            limit = Decimal("0") if criteria["package_only"] else Decimal(criteria["max_price"])
            if not price.is_finite() or price < 0 or price > limit:
                return False
        except InvalidOperation:
            return False
    return True
