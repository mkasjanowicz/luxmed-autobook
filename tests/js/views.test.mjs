import { test } from "node:test";
import assert from "node:assert/strict";

import { eventRow, scanCounts } from "../../app/static/js/views/parts.js";
import { recentEvents } from "../../app/static/js/views/overview.js";

const scan = (id, watch, matches, fresh) => ({ id, watch_id: watch, kind: "scan", level: matches ? "success" : "info", message: `Sprawdzono terminy. Pasujące: ${matches}; nowe: ${fresh}.`, created_at: "2026-12-07T10:00:00Z" });

test("scan events are parsed from the engine message and other events are left alone", () => {
  assert.deepEqual(scanCounts(scan(1, "a", 63, 4)), { matches: 63, fresh: 4 });
  assert.equal(scanCounts({ kind: "booked", message: "Pasujące: 1; nowe: 1." }), null);
  assert.equal(scanCounts({ kind: "scan", message: "Inny format" }), null);
});

test("the overview keeps only the newest scan per search that found new slots", () => {
  const booked = { id: 9, watch_id: "a", kind: "booked", level: "success", message: "Zarezerwowano", created_at: "2026-12-07T10:00:00Z" };
  const events = [scan(8, "a", 5, 2), booked, scan(7, "a", 5, 3), scan(6, "b", 5, 0), scan(5, "c", 0, 0), scan(4, "b", 4, 4)];
  assert.deepEqual(recentEvents(events).map((event) => event.id), [8, 9, 4]);
  assert.equal(recentEvents(events, 2).length, 2);
});

test("routine successes render neutral; only real outcomes keep the success tone", () => {
  const routine = String(eventRow(scan(1, null, 63, 63), { showWatch: false }));
  assert.match(routine, /tone-info/);
  assert.match(routine, /Znaleziono 63 nowe terminy/);
  assert.match(String(eventRow(scan(2, null, 5, 0), { showWatch: false })), /Bez nowych terminów, 5 nadal pasuje/);
  assert.match(String(eventRow(scan(3, null, 0, 0), { showWatch: false })), /brak pasujących terminów/);
  const booked = String(eventRow({ id: 4, kind: "booked", level: "success", message: "Zarezerwowano wizytę.", created_at: "2026-12-07T10:00:00Z" }, { showWatch: false }));
  assert.match(booked, /tone-success/);
});
