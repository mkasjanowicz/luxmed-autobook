import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { escapeHtml, html, join as joinHtml, raw } from "../../app/static/js/core/html.js";
import { has, t } from "../../app/static/js/core/i18n.js";
import { addDays, daysBetween, localDay, weekdayIndex } from "../../app/static/js/core/format.js";
import { href, parse } from "../../app/static/js/core/router.js";
import pl from "../../app/static/js/locales/pl.js";

const JS_ROOT = join(dirname(fileURLToPath(import.meta.url)), "../../app/static/js");

function sources(dir = JS_ROOT) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return entry.name === "locales" ? [] : sources(path);
    return entry.name.endsWith(".js") ? [path] : [];
  });
}

test("html escapes interpolations and keeps nested SafeHtml", () => {
  const name = `<img src=x onerror="alert(1)">`;
  const out = html`<p title="${name}">${name}${html`<b>${"&"}</b>`}</p>`.toString();
  assert.equal(out, `<p title="&lt;img src=x onerror=&quot;alert(1)&quot;&gt;">&lt;img src=x onerror=&quot;alert(1)&quot;&gt;<b>&amp;</b></p>`);
  assert.equal(escapeHtml("`'"), "&#96;&#39;");
  assert.equal(html`${[1, "<", null, false, true, undefined]}`.toString(), "1&lt;");
  assert.equal(joinHtml(["a", "<b>", raw("<i>")], ", ").toString(), "a, &lt;b&gt;, <i>");
});

test("Polish plurals follow CLDR categories", () => {
  const form = (count) => t("search.slotCount", { count });
  assert.equal(form(1), "1 termin");
  assert.equal(form(2), "2 terminy");
  assert.equal(form(4), "4 terminy");
  assert.equal(form(5), "5 terminów");
  assert.equal(form(12), "12 terminów");
  assert.equal(form(22), "22 terminy");
  assert.equal(form(25), "25 terminów");
  assert.equal(form(0), "0 terminów");
});

test("missing keys fall back to the key and every literal key exists", () => {
  assert.equal(t("does.not.exist"), "does.not.exist");
  const missing = [];
  for (const file of sources()) {
    const text = readFileSync(file, "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of text.matchAll(/\bt\(\s*"([^"]+)"/g)) if (!has(match[1])) missing.push(`${file.slice(JS_ROOT.length)}: ${match[1]}`);
  }
  assert.deepEqual(missing, []);
});

test("locale values are strings or complete plural objects", () => {
  const problems = [];
  (function walk(node, path) {
    for (const [key, value] of Object.entries(node)) {
      const here = path ? `${path}.${key}` : key;
      if (typeof value === "string") continue;
      if (value && typeof value === "object" && "one" in value) {
        for (const category of ["one", "few", "many", "other"]) if (typeof value[category] !== "string") problems.push(`${here}.${category}`);
      } else if (value && typeof value === "object") walk(value, here);
      else problems.push(here);
    }
  })(pl, "");
  assert.deepEqual(problems, []);
});

test("calendar days are computed in Europe/Warsaw, across DST", () => {
  assert.equal(localDay(new Date("2026-03-28T23:30:00Z")), "2026-03-29");
  assert.equal(localDay(new Date("2026-10-24T22:30:00Z")), "2026-10-25");
  assert.equal(addDays("2026-03-28", 1), "2026-03-29");
  assert.equal(addDays("2026-10-24", 2), "2026-10-26");
  assert.equal(daysBetween("2026-03-01", "2026-05-29"), 89);
  assert.equal(weekdayIndex("2026-12-07"), 0);
  assert.equal(weekdayIndex("2026-12-06"), 6);
});

test("router parses every screen and survives in-page anchors", () => {
  assert.deepEqual(parse(""), { name: "overview", tab: "overview", depth: 0, params: {} });
  assert.equal(parse("#searches/new").name, "editor");
  assert.deepEqual(parse("#searches/a%2Fb/edit").params, { id: "a/b" });
  assert.deepEqual(parse("#searches/abc#results"), { name: "search", tab: "searches", depth: 1, params: { id: "abc" } });
  assert.equal(parse("#bookings/x").name, "booking");
  assert.deepEqual(parse("#settings/calendar").params, { section: "calendar" });
  assert.deepEqual(parse("#settings/unknown").params, { section: null });
  assert.equal(parse("#nope").name, "notFound");
  assert.equal(href("search", { id: "a/b" }), "#searches/a%2Fb");
  assert.equal(parse(href("editSearch", { id: "a/b" })).params.id, "a/b");
});
