import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from app.models import TimeWindow, WatchInput
from app.providers.base import Slot
from app.scheduling import matches


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.criteria = {"date_from": "2026-12-07", "date_to": "2026-12-14", "service_id": "10", "mode": "in_person",
                         "facility_ids": ["20"], "doctor_ids": [], "time_windows": [{"days": [0, 1, 2, 3, 4], "start": "17:00", "end": "20:00"}],
                         "excluded_dates": [], "min_notice_minutes": 60, "package_only": True, "max_price": "0.00"}
        self.now = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
        self.slot = Slot("slot-1", "2026-12-07T17:00:00+01:00", None, "10", "Internista", "20", "Centrum", "30", "Lekarz", "in_person", "0.00")

    def test_inclusive_start_exclusive_end(self):
        self.assertTrue(matches(self.slot, self.criteria, self.now))
        self.slot.starts_at = "2026-12-07T19:59:59+01:00"
        self.assertTrue(matches(self.slot, self.criteria, self.now))
        self.slot.starts_at = "2026-12-07T20:00:00+01:00"
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_utc_timestamp_is_matched_in_warsaw(self):
        self.slot.starts_at = "2026-12-07T16:00:00Z"
        self.assertTrue(matches(self.slot, self.criteria, self.now))

    def test_weekday_and_multiple_independent_windows(self):
        self.criteria["time_windows"] = [{"days": [0], "start": "09:00", "end": "12:00"}, {"days": [1], "start": "17:00", "end": "20:00"}]
        self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.slot.starts_at = "2026-12-08T17:00:00+01:00"
        self.assertTrue(matches(self.slot, self.criteria, self.now))

    def test_excluded_date_wins(self):
        self.criteria["excluded_dates"] = ["2026-12-07"]
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_phone_and_inperson_are_not_interchangeable(self):
        self.slot.mode = "phone"
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_service_facility_and_doctor_are_strict(self):
        self.slot.service_id = "other"
        self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.slot.service_id = "10"
        self.slot.facility_id = "other"
        self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.slot.facility_id = "20"
        self.criteria["doctor_ids"] = ["different"]
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_lead_time_is_absolute_not_wall_clock(self):
        self.criteria["min_notice_minutes"] = 241
        self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.criteria["min_notice_minutes"] = 240
        self.assertTrue(matches(self.slot, self.criteria, self.now))

    def test_unknown_price_waits_for_binding_valuation(self):
        self.slot.price = None
        self.assertTrue(matches(self.slot, self.criteria, self.now))
        self.slot.price = "0.01"
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_paid_explicit_limit_and_currency(self):
        self.criteria.update(package_only=False, max_price="150.00")
        self.slot.price = "150.00"
        self.assertTrue(matches(self.slot, self.criteria, self.now))
        self.slot.price = "150.01"
        self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.slot.price, self.slot.currency = "10.00", "EUR"
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_nan_negative_and_naive_time_fail_closed(self):
        for price in ["NaN", "Infinity", "-1", "oops"]:
            self.slot.price = price
            self.assertFalse(matches(self.slot, self.criteria, self.now))
        self.slot.price = "0"
        self.slot.starts_at = "2026-12-07T17:00:00"
        self.assertFalse(matches(self.slot, self.criteria, self.now))

    def test_dst_fold_uses_aware_instant(self):
        self.criteria.update(date_from="2026-10-25", date_to="2026-10-25", time_windows=[{"days": [6], "start": "02:00", "end": "03:00"}], min_notice_minutes=60)
        now = datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc)
        self.slot.starts_at = "2026-10-25T02:30:00+02:00"
        self.assertFalse(matches(self.slot, self.criteria, now))  # only 30 minutes ahead
        self.slot.starts_at = "2026-10-25T02:30:00+01:00"
        self.assertTrue(matches(self.slot, self.criteria, now))  # 90 minutes ahead

    def test_validator_rejects_overnight_and_invalid_days(self):
        for value in [{"days": [0], "start": "22:00", "end": "06:00"}, {"days": [7], "start": "08:00", "end": "10:00"}]:
            with self.assertRaises(ValidationError):
                TimeWindow(**value)
        TimeWindow(days=[0], start="22:00", end="24:00")

    def test_watch_validates_price_and_horizon(self):
        data = dict(self.criteria, name="Internista", service_name="Internista", city_id="1", city_name="Warszawa")
        WatchInput(**data)
        for update in [{"package_only": False, "max_price": "0"}, {"max_price": "NaN"}, {"max_price": "10.001"}, {"date_to": "2027-12-01"}]:
            with self.assertRaises(ValidationError):
                WatchInput(**(data | update))


if __name__ == "__main__":
    unittest.main()
