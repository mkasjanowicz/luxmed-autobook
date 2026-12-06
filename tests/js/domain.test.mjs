import { test } from "node:test";
import assert from "node:assert/strict";

import { buildPayload, checkProgress, coverage, defaultDraft, draftFromWatch, searchedDayCount, suggestedName, validateDraft } from "../../app/static/js/domain/watch.js";
import { actionableCount, attentionItems, eventMatches, groupBookings } from "../../app/static/js/domain/booking.js";
import { addDays } from "../../app/static/js/core/format.js";

const TODAY = "2026-12-07"; // Monday

function ready(overrides = {}) {
  return { ...defaultDraft({ today: TODAY }), service_id: "internist", service_name: "Konsultacja internisty", city_id: "1", city_name: "Warszawa", ...overrides };
}

test("a default draft with a service and city is valid", () => {
  assert.deepEqual(validateDraft(ready(), { today: TODAY }), {});
  assert.deepEqual(Object.keys(validateDraft(defaultDraft({ today: TODAY }), { today: TODAY })).sort(), ["city", "service"]);
});

test("date limits mirror the server: at most 90 days, ending within today + 89", () => {
  assert.deepEqual(validateDraft(ready({ date_to: addDays(TODAY, 89) }), { today: TODAY }), {});
  assert.ok(validateDraft(ready({ date_to: addDays(TODAY, 90) }), { today: TODAY }).dates);
  assert.ok(validateDraft(ready({ date_from: addDays(TODAY, 2), date_to: TODAY }), { today: TODAY }).dates);
  assert.ok(validateDraft(ready({ date_from: addDays(TODAY, -10), date_to: addDays(TODAY, -1) }), { today: TODAY }).dates);
});

test("time windows need days and a start before the end; 24:00 is allowed", () => {
  assert.ok(validateDraft(ready({ time_windows: [] }), { today: TODAY }).windows);
  assert.ok(validateDraft(ready({ time_windows: [{ days: [], start: "08:00", end: "10:00" }] }), { today: TODAY }).windows);
  assert.ok(validateDraft(ready({ time_windows: [{ days: [1], start: "10:00", end: "10:00" }] }), { today: TODAY }).windows);
  assert.deepEqual(validateDraft(ready({ time_windows: [{ days: [6], start: "20:00", end: "24:00" }] }), { today: TODAY }), {});
});

test("price, notice and poll interval limits", () => {
  assert.ok(validateDraft(ready({ package_only: false, max_price: "" }), { today: TODAY }).price);
  assert.ok(validateDraft(ready({ package_only: false, max_price: "10000.01" }), { today: TODAY }).price);
  assert.deepEqual(validateDraft(ready({ package_only: false, max_price: "150,5" }), { today: TODAY }), {});
  assert.ok(validateDraft(ready({ min_notice_minutes: 10 }), { today: TODAY }).notice);
  assert.ok(validateDraft(ready({ poll_interval_seconds: 119 }), { today: TODAY }).poll);
  assert.ok(validateDraft(ready({ poll_interval_seconds: 300 }), { today: TODAY, minPoll: 600 }).poll);
});

test("payload matches the API model", () => {
  const payload = buildPayload(ready({
    mode: "phone", facility_ids: ["f1"], facility_names: ["Placówka"],
    excluded_dates: ["2026-12-09", "2026-12-09", "2027-06-01"],
    time_windows: [{ days: [4, 0, 0], start: "08:00", end: "12:00" }],
    package_only: false, max_price: "99,9",
  }));
  assert.deepEqual(payload.facility_ids, []);
  assert.deepEqual(payload.facility_names, []);
  assert.deepEqual(payload.excluded_dates, ["2026-12-09"]);
  assert.deepEqual(payload.time_windows, [{ days: [0, 4], start: "08:00", end: "12:00" }]);
  assert.equal(payload.max_price, "99.90");
  assert.equal(payload.name, "Konsultacja internisty · Pn, Pt 08:00–12:00");
  assert.equal(buildPayload(ready()).max_price, "0.00");
  assert.equal(buildPayload(ready({ name: "  Mój  ", nameTouched: true })).name, "Mój");
  assert.equal(Object.hasOwn(payload, "id"), false);
});

test("suggested names drop the DEMO suffix and stay within 100 characters", () => {
  assert.equal(suggestedName(ready({ service_name: "Konsultacja dermatologa (DEMO)" })), "Konsultacja dermatologa · Pn–Pt 16:00–20:00");
  assert.ok(suggestedName(ready({ service_name: "x".repeat(140) })).length <= 100);
});

test("editing round-trips a stored watch", () => {
  const watch = {
    id: "w1", name: "Kardiolog", mode: "in_person", service_id: 7, service_name: "Kardiolog", city_id: 1, city_name: "Warszawa",
    facility_ids: [3], facility_names: ["A"], doctor_ids: [], doctor_names: [], date_from: TODAY, date_to: addDays(TODAY, 10),
    time_windows: [{ days: [1], start: "07:00", end: "09:00" }], excluded_dates: [], auto_book: false, package_only: false, max_price: "120.00",
    min_notice_minutes: 240, poll_interval_seconds: 600,
  };
  const payload = buildPayload(draftFromWatch(watch));
  assert.equal(payload.service_id, "7");
  assert.deepEqual(payload.facility_ids, ["3"]);
  assert.equal(payload.max_price, "120.00");
  assert.equal(payload.auto_book, false);
  assert.equal(payload.name, "Kardiolog");
});

test("coverage starts on Monday and marks searched, excluded and idle days", () => {
  const draft = ready({ date_from: "2026-12-09", date_to: "2026-12-15", excluded_dates: ["2026-12-10"], time_windows: [{ days: [0, 1, 2, 3, 4], start: "08:00", end: "10:00" }] });
  const days = coverage(draft, TODAY);
  assert.equal(days.length, 14);
  assert.equal(days[0].day, "2026-12-07");
  assert.equal(days[0].inRange, false);
  const byDay = Object.fromEntries(days.map((day) => [day.day, day]));
  assert.equal(byDay["2026-12-09"].searched, true);
  assert.equal(byDay["2026-12-10"].excluded, true);
  assert.equal(byDay["2026-12-12"].idle, true);
  assert.equal(searchedDayCount(draft, TODAY), 4);
});

test("check rhythm is a 0–1 position only for active searches", () => {
  const watch = { status: "active", last_checked_at: "2026-12-07T10:00:00Z", next_check_at: "2026-12-07T10:10:00Z" };
  assert.equal(checkProgress(watch, Date.parse("2026-12-07T10:05:00Z")), 0.5);
  assert.equal(checkProgress(watch, Date.parse("2026-12-07T11:00:00Z")), 1);
  assert.equal(checkProgress({ ...watch, status: "paused" }), null);
});

test("attention lists decisions first and keeps info out of the badge count", () => {
  const now = Date.parse("2026-12-07T10:00:00Z");
  const items = attentionItems({
    connection: { status: "needs_auth" },
    watches: [{ id: "w1", name: "A", status: "error" }, { id: "w2", name: "B", status: "paused", account_mismatch: true }],
    bookings: [{ id: "b1", status: "uncertain", service_name: "Internista", starts_at: "2026-12-08T08:00:00Z" }],
    dashboard: { worker: { running: true, cooldown_until: "2026-12-07T11:00:00Z" } },
  }, now);
  assert.deepEqual(items.map((item) => item.id), ["connection", "booking-b1", "watch-w1", "mismatch-w2", "cooldown"]);
  assert.equal(actionableCount(items), 4);
  assert.deepEqual(attentionItems({ connection: { status: "connected", can_book: true }, dashboard: { worker: { running: true } } }, now), []);
});

test("bookings split into upcoming and past; history filters", () => {
  const now = Date.parse("2026-12-07T10:00:00Z");
  const groups = groupBookings([
    { id: "a", status: "confirmed", starts_at: "2026-12-09T08:00:00Z" },
    { id: "b", status: "confirmed", starts_at: "2026-12-01T08:00:00Z" },
    { id: "c", status: "confirmed", starts_at: "2026-12-08T08:00:00Z" },
  ], now);
  assert.deepEqual(groups.upcoming.map((item) => item.id), ["c", "a"]);
  assert.ok(groups.past.some((item) => item.id === "b"));
  assert.equal(eventMatches({ kind: "booked", level: "info" }, "bookings"), true);
  assert.equal(eventMatches({ kind: "check", level: "warning" }, "problems"), true);
  assert.equal(eventMatches({ kind: "check", level: "info" }, "problems"), false);
});
