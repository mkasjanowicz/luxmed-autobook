#!/usr/bin/env python3
"""Screenshot matrix for every screen and state, across viewports, themes and engines.

    python scripts/ui_matrix.py --output ui-matrix
    python scripts/ui_matrix.py --output ui-matrix --engines chromium --viewports 390x844,1440x900

Starts its own demo server (temporary data, offline demo provider, generated secrets) and
never contacts LUX MED or an existing installation. Every capture is also checked for
horizontal overflow, undersized touch targets on touch viewports and script errors; the
findings are written to report.json next to the screenshots.

WebKit needs system libraries that some Linux hosts lack. The official Playwright image
has them:

    mkdir -p ui-matrix && docker run --rm -v "$PWD":/src:ro -v "$PWD/ui-matrix":/out -w /src \\
      -e PYTHONDONTWRITEBYTECODE=1 mcr.microsoft.com/playwright/python:v1.62.0-noble \\
      sh -c "pip install -q -r requirements.txt -r requirements-ui.txt && python scripts/ui_matrix.py --output /out; chown -R $(id -u):$(id -g) /out"

Browsers only reach the temporary server; any other request is aborted and reported.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from ui_support import Api, demo_server, guard_requests, wait_until

VIEWPORTS = ["320x568", "375x667", "390x844", "402x874", "440x956", "768x1024", "1024x768", "1440x900", "1920x1080"]

# Interactive controls that must be at least 44×44 CSS px on touch screens.
# The seven weekday toggles share one row, so on the narrowest phones they keep
# the full 44px height but only need the WCAG 2.5.8 minimum of 24px width.
TARGETS = """() => {
  const out = [];
  const nodes = document.querySelectorAll('button, [role="button"], select, input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]), .btn, .tab, .nav-link, .back-link, .choice');
  for (const node of nodes) {
    if (node.closest('[hidden], [inert], .sr-only')) continue;
    const box = node.getBoundingClientRect();
    if (!box.width || !box.height || box.bottom < 0 || box.top > innerHeight) continue;
    const style = getComputedStyle(node);
    if (style.visibility === 'hidden' || style.display === 'none' || Number(style.opacity) === 0) continue;
    const minWidth = node.matches('.days > .day') ? 24 : 43.5;
    if (box.height < 43.5 || box.width < minWidth) out.push(`${node.tagName.toLowerCase()}.${[...node.classList].join('.')} "${(node.getAttribute('aria-label') || node.textContent || '').trim().slice(0, 40)}" ${Math.round(box.width)}×${Math.round(box.height)}`);
  }
  return out;
}"""


def capture(page, out: Path, name: str, report: dict, key: str, touch: bool) -> None:
    page.wait_for_timeout(250)
    path = out / f"{name}.png"
    page.screenshot(path=str(path), animations="disabled", caret="hide")
    overflow = page.evaluate("() => document.documentElement.scrollWidth - innerWidth")
    entry = {"screen": name, "file": str(path.relative_to(report["root"]))}
    if overflow > 1:
        entry["overflow_px"] = overflow
    if touch:
        small = page.evaluate(TARGETS)
        if small:
            entry["small_targets"] = small
    report["captures"].setdefault(key, []).append(entry)


def go(page, route: str) -> None:
    page.evaluate("(hash) => { location.hash = hash; }", route)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(200)


def run(args) -> dict:
    output: Path = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report: dict = {"root": str(output), "status": "running", "captures": {}, "failures": [], "page_errors": [], "blocked": []}
    engines = args.engines.split(",")
    viewports = args.viewports.split(",")
    schemes = args.schemes.split(",")

    with demo_server() as server, sync_playwright() as playwright:
        api = Api(playwright, server)
        browsers = {name: getattr(playwright, name).launch() for name in engines}
        report["browsers"] = {name: browser.version for name, browser in browsers.items()}

        def each(phase: str, screens, *, logged_in: bool = True, setup=None):
            for engine, browser in browsers.items():
                for viewport in viewports:
                    width, height = map(int, viewport.split("x"))
                    phone, touch = width < 600, width < 1100
                    for scheme in schemes:
                        options = dict(viewport={"width": width, "height": height}, color_scheme=scheme, locale="pl-PL",
                                       timezone_id="Europe/Warsaw", device_scale_factor=2 if width < 1100 else 1,
                                       has_touch=touch, service_workers="block", reduced_motion="reduce")
                        if phone:
                            options["is_mobile"] = True
                        if logged_in:
                            options["storage_state"] = api.storage_state()
                        context = browser.new_context(**options)
                        guard_requests(context, server.origin, report["blocked"])
                        page = context.new_page()
                        page.on("pageerror", lambda error, e=engine, v=viewport: report["page_errors"].append(f"{e} {v} {phase}: {error}"))
                        if setup:
                            setup(context, page)
                        out = output / engine / scheme / viewport
                        out.mkdir(parents=True, exist_ok=True)
                        key = f"{engine}/{scheme}/{viewport}"
                        try:
                            screens(page, lambda name: capture(page, out, f"{phase}-{name}", report, key, touch), phone)
                        except Exception as error:
                            failure = out / f"{phase}-FAILED.png"
                            page.screenshot(path=str(failure))
                            report["failures"].append({"key": key, "phase": phase, "error": str(error).splitlines()[0],
                                                       "file": str(failure.relative_to(output))})
                        finally:
                            context.unroute_all(behavior="ignoreErrors")
                            context.close()
            print(f"phase {phase} done", file=sys.stderr, flush=True)

        def open_app(page, route: str = "") -> None:
            page.goto(server.origin + "/" + route)
            page.wait_for_load_state("networkidle")
            page.locator("[data-page-title], .auth-title").first.wait_for()
            page.wait_for_timeout(300)

        # 1. First run: owner setup form.
        each("setup", lambda page, shot, phone: (open_app(page), shot("form")), logged_in=False)
        api.setup()

        # 2. Signed in, nothing created yet.
        def empty(page, shot, phone):
            open_app(page)
            shot("overview")
            go(page, "#searches")
            shot("searches")
            go(page, "#bookings")
            shot("bookings")
        each("empty", empty)
        each("auth", lambda page, shot, phone: (open_app(page), shot("login")), logged_in=False)

        # 3. Loading skeleton: API calls never answer.
        def hang(context, page):
            context.route("**/api/dashboard", lambda route: None)
        def loading(page, shot, phone):
            page.goto(server.origin + "/")
            page.wait_for_timeout(700)
            shot("overview")
        each("loading", loading, setup=hang)

        # 4. Populated: monitor-only searches with results, an automatic booking, a paused search.
        api.create_watch("Dermatolog — przegląd znamion", service_index=1, auto_book=False,
                         windows=[{"days": [0, 2, 4], "start": "07:00", "end": "12:00"}, {"days": [5], "start": "08:00", "end": "14:00"}])
        api.create_watch("Kardiolog — teleporada", mode="phone", auto_book=False)
        api.create_watch("Internista — po pracy", facilities=2, auto_book=True,
                         windows=[{"days": [0, 1, 2, 3, 4], "start": "16:00", "end": "20:00"}])
        paused = api.create_watch("Psychiatra — wideo", mode="video", auto_book=False)
        api.send("POST", f"/api/watches/{paused['id']}/pause")
        wait_until(lambda: any(b["status"] == "confirmed" for b in api.get("/api/bookings")), "demo automatic booking")
        wait_until(lambda: all(w["last_checked_at"] for w in api.get("/api/watches") if w["status"] == "active"), "first checks")
        watches = api.get("/api/watches")
        monitor = next(w for w in watches if w["name"].startswith("Dermatolog"))
        booking = next(b for b in api.get("/api/bookings") if b["status"] == "confirmed")

        def populated(page, shot, phone):
            open_app(page)
            shot("overview")
            go(page, "#searches")
            shot("searches")
            go(page, f"#searches/{monitor['id']}")
            shot("search")
            page.evaluate("() => document.querySelector('#results')?.scrollIntoView()")
            shot("search-results")
            page.locator('[data-action="book-slot"]').first.click()
            page.locator("dialog[open]").wait_for()
            shot("book-confirm")
            page.keyboard.press("Escape")
            page.locator("dialog[open]").wait_for(state="hidden")
            go(page, "#searches/new")
            shot("editor")
            page.evaluate("() => document.querySelector('#when')?.scrollIntoView()")
            shot("editor-when")
            if phone:
                page.locator('[data-picker="service"] .picker-field').click()
                page.locator("dialog[open]").wait_for()
                shot("editor-picker")
                page.keyboard.press("Escape")
            go(page, "#bookings")
            shot("bookings")
            go(page, f"#bookings/{booking['id']}")
            shot("booking-confirmed")
            go(page, "#activity")
            shot("activity")
            go(page, "#settings" if phone else "#settings/account")
            shot("settings")
            go(page, "#settings/appearance")
            shot("settings-appearance")
        each("populated", populated)

        # 5. Offline after loading, and a server that fails during start-up.
        def offline(page, shot, phone):
            open_app(page)
            page.context.set_offline(True)
            page.evaluate("() => window.dispatchEvent(new Event('offline'))")
            page.wait_for_timeout(400)
            shot("overview")
        each("offline", offline)

        def broken(context, page):
            context.route("**/api/auth/status", lambda route: route.fulfill(status=503, content_type="application/json", body='{"detail":"Serwer chwilowo niedostępny."}'))
        each("error", lambda page, shot, phone: (page.goto(server.origin + "/"), page.wait_for_timeout(900), shot("startup")), setup=broken)

        # 6. Patient account disconnected.
        api.send("DELETE", "/api/connection")

        def disconnected(page, shot, phone):
            open_app(page)
            shot("overview")
            go(page, "#searches/new")
            shot("editor")
            go(page, "#settings/account")
            shot("settings-account")
        each("disconnected", disconnected)

        for browser in browsers.values():
            browser.close()
        api.close()

    issues = {key: [entry for entry in entries if "overflow_px" in entry or "small_targets" in entry] for key, entries in report["captures"].items()}
    report["issues"] = {key: value for key, value in issues.items() if value}
    report["total"] = sum(len(entries) for entries in report["captures"].values())
    report["status"] = "passed" if not report["failures"] and not report["page_errors"] and not report["blocked"] and not any(
        "overflow_px" in entry or "small_targets" in entry for entries in report["captures"].values() for entry in entries) else "failed"
    (output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, required=True, metavar="DIRECTORY")
    parser.add_argument("--engines", default="chromium,webkit")
    parser.add_argument("--viewports", default=",".join(VIEWPORTS))
    parser.add_argument("--schemes", default="light,dark")
    args = parser.parse_args()
    started = time.monotonic()
    report = run(args)
    summary = {key: report[key] for key in ("status", "total", "browsers", "failures", "page_errors", "blocked")}
    summary["issues"] = {key: len(value) for key, value in report["issues"].items()}
    summary["seconds"] = round(time.monotonic() - started)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
