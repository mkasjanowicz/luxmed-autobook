#!/usr/bin/env python3
"""End-to-end check of the real panel and worker against an isolated, offline demo account.

    python scripts/ui_smoke.py
    python scripts/ui_smoke.py --output ui-results
    python scripts/ui_smoke.py --engine webkit

Starts its own FastAPI instance on a free loopback port with temporary data and generated
secrets, drives the interface the way a person would (forms, pickers, sheets, keyboard) and
verifies the outcome through the API. The demo provider never contacts LUX MED, so every
"booking" here is simulated. Screenshots and a JSON report are written only with --output.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

from ui_support import USERNAME, Api, demo_server, guard_requests, wait_until

ALLOWED_STORAGE = {"autobook.theme", "autobook.facilityMap", "autobook.badge"}


def shot(page: Page, output: Path | None, name: str, report: dict) -> None:
    if output is None:
        return
    page.wait_for_timeout(200)
    page.screenshot(path=str(output / name), animations="disabled")
    report["screenshots"].append(name)


def no_overflow(page: Page) -> None:
    assert page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1"), "horizontal overflow"


def exercise(page: Page, server, api: Api, output: Path | None, report: dict) -> None:
    origin = server.origin
    title = page.locator("[data-page-title]")

    def check(text: str) -> None:
        report["checks"].append(text)

    def records(path: str):
        return page.request.get(origin + path).json()

    # First run: create the owner through the form.
    page.goto(origin + "/")
    expect(page.get_by_role("heading", name="Pierwsze uruchomienie")).to_be_visible()
    page.locator("#auth-username").fill(USERNAME)
    page.locator("#auth-password").fill(server.password)
    page.locator("#setup-token").fill(server.setup_token)
    page.get_by_role("button", name="Utwórz konto", exact=True).click()
    expect(page.get_by_role("heading", name="Pierwsze kroki")).to_be_visible()
    shot(page, output, "overview-empty.png", report)
    check("Owner setup and first-run onboarding")

    # Keyboard shortcut opens the editor.
    page.locator("body").press("n")
    expect(title).to_have_text("Nowe wyszukiwanie")

    def pick(picker: str, query: str, option: str) -> None:
        field = page.locator(f"#pick-{picker}")
        field.click()
        field.fill(query)
        page.get_by_role("option", name=option).click()
        page.keyboard.press("Escape")

    # Monitor-only search: two facilities, two windows, one excluded day, custom name.
    pick("service", "derma", "Konsultacja dermatologa (DEMO)")
    pick("city", "warsz", "Warszawa")
    expect(page.locator("[data-catalog-status]")).not_to_have_text(re.compile("Pobieram"), timeout=10_000)
    pick("facilities", "półn", "Centrum medyczne • Północ (DEMO)")
    pick("facilities", "centr", "Centrum medyczne • Centrum (DEMO)")
    page.get_by_role("button", name="Dodaj przedział").click()
    window = page.locator("[data-window='1']")
    for day in ("poniedziałek", "wtorek", "środa", "czwartek", "piątek"):
        window.get_by_role("button", name=day, exact=True).click()
    window.get_by_role("button", name="sobota", exact=True).click()
    page.locator("#window-1-start").fill("08:00")
    page.locator("#window-1-end").fill("12:00")
    first_searched = page.locator(".coverage-day.is-searched").first
    excluded_day = first_searched.get_attribute("data-day")
    first_searched.click()
    expect(page.locator(f'.coverage-day[data-day="{excluded_day}"]')).to_have_attribute("aria-pressed", "true")
    page.locator("label.choice", has_text="Tylko pokazuj terminy").click()
    page.locator(".form-more > summary").click()
    page.locator("#watch-name").fill("Dermatolog — przegląd znamion")
    shot(page, output, "editor-desktop.png", report)
    page.get_by_role("button", name="Uruchom wyszukiwanie").first.click()
    expect(title).to_have_text("Dermatolog — przegląd znamion")
    watch = next(item for item in records("/api/watches") if item["name"] == "Dermatolog — przegląd znamion")
    assert watch["auto_book"] is False and len(watch["facility_ids"]) == 2, watch
    assert len(watch["time_windows"]) == 2 and watch["time_windows"][1] == {"days": [5], "start": "08:00", "end": "12:00"}, watch["time_windows"]
    assert watch["excluded_dates"] == [excluded_day], watch["excluded_dates"]
    check("Editor: pickers, multiple facilities, two time windows, excluded day, monitor-only")

    # Phone consultation hides facilities and is saved without them.
    page.get_by_role("link", name="Nowe wyszukiwanie").first.click()
    page.locator("label.choice", has_text="Teleporada").click()
    expect(page.locator("[data-facility-field]")).to_be_hidden()
    pick("service", "intern", "Teleporada internisty (DEMO)")
    expect(page.locator("[data-catalog-status]")).not_to_have_text(re.compile("Pobieram"), timeout=10_000)
    page.locator("label.choice", has_text="Tylko pokazuj terminy").click()
    page.get_by_role("button", name="Uruchom wyszukiwanie").first.click()
    expect(title).to_contain_text("Teleporada internisty")
    phone = next(item for item in records("/api/watches") if item["mode"] == "phone")
    assert phone["facility_ids"] == [] and phone["name"].startswith("Teleporada internisty"), phone
    check("Phone consultation search with a suggested name")

    # Results appear; manual booking with confirmation.
    page.goto(origin + f"/#searches/{watch['id']}")
    wait_until(lambda: any(item["id"] == watch["id"] and item["match_count"] > 0 for item in records("/api/watches")), "demo matches")
    book = page.locator('[data-action="book-slot"]').first
    expect(book).to_be_visible(timeout=20_000)
    book.click()
    sheet = page.locator("dialog[open]")
    expect(sheet).to_contain_text("Tryb demonstracyjny")
    shot(page, output, "book-confirm.png", report)
    sheet.get_by_role("button", name="Zarezerwuj", exact=True).click()
    expect(title).to_contain_text("Konsultacja dermatologa")
    expect(page.locator(".visit-hero")).to_contain_text("Potwierdzona")
    confirmed = [item for item in records("/api/bookings") if item["status"] == "confirmed"]
    assert len(confirmed) == 1 and confirmed[0]["watch_id"] == watch["id"], confirmed
    assert next(item for item in records("/api/watches") if item["id"] == watch["id"])["status"] == "booked"
    shot(page, output, "booking-confirmed.png", report)
    check("Manual booking through the confirmation sheet; search marked booked")

    # Pause from the row menu, then resume from the detail page.
    page.get_by_role("link", name="Wyszukiwania").first.click()
    page.get_by_role("button", name=re.compile(r"^Więcej działań: Teleporada")).click()
    page.get_by_role("menuitem", name="Wstrzymaj").click()
    wait_until(lambda: next(item for item in records("/api/watches") if item["id"] == phone["id"])["status"] == "paused", "paused")
    page.goto(origin + f"/#searches/{phone['id']}")
    page.get_by_role("button", name="Wznów").first.click()
    wait_until(lambda: next(item for item in records("/api/watches") if item["id"] == phone["id"])["status"] == "active", "resumed")
    check("Pause from the list menu and resume from the detail page")

    # Unsaved edits are guarded.
    page.goto(origin + f"/#searches/{phone['id']}/edit")
    expect(title).to_have_text("Edytuj wyszukiwanie")
    page.locator('[data-action="range-preset"][data-days="30"]').click()
    page.get_by_role("link", name="Przegląd").first.click()
    leave = page.locator("dialog[open]")
    expect(leave).to_contain_text("Odrzucić zmiany?")
    leave.get_by_role("button", name="Anuluj").click()
    expect(title).to_have_text("Edytuj wyszukiwanie")
    page.get_by_role("button", name="Zapisz zmiany").first.click()
    expect(title).to_contain_text("Teleporada internisty")
    updated = next(item for item in records("/api/watches") if item["id"] == phone["id"])
    assert updated["date_from"] != updated["date_to"], updated
    check("Unsaved-changes guard and saving an edit")

    # Theme preference is the only kind of thing kept in the browser.
    page.goto(origin + "/#settings/appearance")
    page.locator("label", has_text="Ciemny").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    keys = set(page.evaluate("() => Object.keys(localStorage)"))
    assert keys <= ALLOWED_STORAGE, keys
    assert page.evaluate("() => sessionStorage.length") == 0
    page.locator("label", has_text="Systemowy").click()
    check("Theme switch; browser storage holds preferences only")

    # Phone layout.
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(origin + "/#overview")
    expect(page.locator(".tabbar")).to_be_visible()
    expect(page.locator(".sidebar")).to_be_hidden()
    no_overflow(page)
    page.locator(".tabbar").get_by_role("link", name="Ustawienia").click()
    expect(page.locator(".settings-nav")).to_be_visible()
    page.locator(".settings-nav").get_by_role("link", name=re.compile("Kalendarz")).click()
    expect(page.get_by_role("heading", name="Kalendarz")).to_be_visible()
    no_overflow(page)
    shot(page, output, "settings-calendar-phone.png", report)
    page.goto(origin + "/#searches/new")
    page.locator('[data-picker="service"] .picker-field').click()
    picker = page.locator("dialog[open]")
    picker.get_by_role("combobox").fill("kardio")
    picker.get_by_role("option", name="Konsultacja kardiologa (DEMO)").click()
    expect(page.locator('[data-picker="service"]')).to_contain_text("kardiologa")
    no_overflow(page)
    check("390×844: tab bar, settings sections, full-screen picker sheet, no horizontal scroll")

    # Sign out and back in.
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(origin + "/#overview")
    page.locator("dialog[open]").get_by_role("button", name="Odrzuć zmiany").click()
    expect(title).to_have_text(re.compile("Dzień dobry|Dobry wieczór|Dobranoc|Witaj"))
    page.get_by_role("button", name="Wyloguj się").click()
    expect(page.get_by_role("heading", name="Zaloguj się")).to_be_visible()
    page.locator("#auth-username").fill(USERNAME)
    page.locator("#auth-password").fill(server.password)
    page.get_by_role("button", name="Zaloguj się", exact=True).click()
    expect(page.locator(".sidebar")).to_be_visible()
    assert len([item for item in records("/api/bookings") if item["status"] == "confirmed"]) == 1
    check("Sign out and sign in with history preserved")


def run(engine: str, output: Path | None) -> dict:
    report: dict = {"status": "running", "engine": engine, "provider": "offline_demo", "checks": [],
                    "page_errors": [], "console_errors": [], "blocked_external_requests": [], "screenshots": []}
    if output is not None:
        output.mkdir(parents=True, exist_ok=True)
    try:
        with demo_server() as server, sync_playwright() as playwright:
            api = Api(playwright, server)
            browser = getattr(playwright, engine).launch()
            report["browser_version"] = browser.version
            context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="pl-PL", timezone_id="Europe/Warsaw",
                                          service_workers="block", reduced_motion="reduce")
            guard_requests(context, server.origin, report["blocked_external_requests"])
            page = context.new_page()
            page.on("pageerror", lambda error: report["page_errors"].append(str(error)))
            page.on("console", lambda message: report["console_errors"].append(message.text)
                    if message.type == "error" and "status of 401" not in message.text else None)
            try:
                exercise(page, server, api, output, report)
                assert not report["page_errors"], report["page_errors"]
                assert not report["console_errors"], report["console_errors"]
                assert not report["blocked_external_requests"], report["blocked_external_requests"]
                report["status"] = "passed"
            except Exception:
                if output is not None:
                    page.screenshot(path=str(output / "failure.png"))
                raise
            finally:
                browser.close()
                api.close()
    except Exception as error:
        report["status"] = "failed"
        report["error"] = f"{type(error).__name__}: {error}"
    if output is not None:
        (output / "ui-validation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", choices=["chromium", "webkit", "firefox"], default="chromium")
    parser.add_argument("--output", type=Path, metavar="DIRECTORY", help="Optional directory for screenshots and ui-validation.json.")
    args = parser.parse_args()
    report = run(args.engine, args.output.resolve() if args.output else None)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
