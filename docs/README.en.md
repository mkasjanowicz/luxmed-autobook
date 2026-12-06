<p align="center">
  <img src="../app/static/icons/mark.svg" width="84" alt="AutoBook mark">
</p>

# Luxmed AutoBook

A self-hosted panel that watches LUX MED appointments and can book one visit matching your dates, weekdays, time windows, facilities and doctors. Services come from the account's own catalog: in person, by phone, or by video when the portal labels the service that way.

**0.2.0 · Python 3.12+ · FastAPI · SQLite · Docker Compose · MIT**

[Polski](../README.md) · [Deployment guide (PL)](DEPLOYMENT.md) · [Architecture](ARCHITECTURE.md) · [Provider implementation](LUXMED_API.md) · [Security](../SECURITY.md)

This is an independent community project, not an official LUX MED application. Its adapter follows a private API described by existing open-source clients. The application and demo can be tested without patient credentials. No successful live reservation on a real patient account is claimed by this initial distribution; compatibility must be established for your own account and the current portal.

## Features

- First-owner setup, local login, server-side sessions, password change and logout.
- Separate patient-account connection with supported login/refresh and manual session import.
- Actual service, city, facility and doctor catalogs instead of hardcoded live identifiers.
- In-person, phone or video services from the live catalog, an inclusive date range, multiple weekday/time windows, excluded dates and minimum notice.
- Automatic booking or monitoring with a manual booking button.
- Free-of-charge default and explicit price cap for paid visits, checked against the final reservation valuation.
- Searches dashboard with pause/resume/check/edit/archive controls and discovered slots.
- Confirmed and uncertain booking history, event log and `.ics` calendar export.
- Persistent SQLite storage, demo provider, Docker Compose and offline automated tests.

The browser interface is in Polish, with light, dark and system themes, a desktop sidebar and a phone tab bar. It can be installed on a home screen. Assets are local and require no Node build or CDN. One installation has one owner and one LUX MED account, with several searches. Screenshots in [docs/screenshots](screenshots/) use synthetic demo data only.

## Start with Docker

From the project directory:

```bash
python3 scripts/init_env.py
docker compose up -d --build
```

Open **http://localhost:8000**. Use the setup token printed by the script to create the local owner account. Connect your LUX MED account in Settings, create a search and choose whether it may book automatically.

Compose binds to loopback. On a remote host use an SSH tunnel, or configure a private HTTPS reverse proxy. `APP_URL` must equal the browser's exact origin and `APP_COOKIE_SECURE` should be `true` for HTTPS. Restarting an existing container does not reload changed environment settings; use `docker compose up -d --force-recreate`.

### Demo

After generating `.env`:

```bash
docker compose -f compose.demo.yaml up -d --build
```

Open **http://localhost:8001**. The demo has a separate data volume and visible demo labels. It never calls LUX MED or creates real appointments. Its synthetic patient account connects automatically on startup. If you disconnect it, use dummy nonempty credentials to reconnect, never your real password. The local panel owner still requires normal setup.

## Booking semantics

All schedule windows use Europe/Warsaw and match the appointment's start time. A `17:00–20:00` window accepts 17:00 but excludes 20:00; it does not guarantee that the appointment ends before 20:00. Date endpoints are inclusive. Define separate windows for different weekday availability.

The application rechecks the payable price during the provider's reservation/lock stage. Search results may not contain a price. Unknown amounts must not be interpreted as zero. The free-of-charge option checks zero payable amount, not independent proof of subscription coverage. Paid bookings require an explicit cap; the app does not process a payment.

A found slot is not a booking. A confirmed booking requires a provider confirmation identifier and stops its originating search. If the confirmation result is ambiguous, including a network timeout after submitting the write, the attempt becomes **uncertain** and blocks further bookings on that account. Verification reads the appointment list; it does not repeat the write. Only after checking the official portal may the owner explicitly resolve the attempt as not booked. The search remains paused until resumed.

The app does not cancel or move existing appointments. Phone and video visits are separate catalog services; an in-person search is never rewritten into a remote one. A phone consultation uses the number already stored in the patient's LUX MED profile, and the adapter does not change it.

## Authentication limitations

Local panel credentials and patient credentials are separate. Provider secrets are encrypted with the persistent `APP_SECRET_KEY`; the SQLite database as a whole is not encrypted.

The adapter does **not** implement a complete interactive SMS/MFA flow. If the provider requests an additional authentication step, direct login stops. An advanced account owner may authenticate on the official portal and import their own active session. A web JWT alone can permit searching without providing the mobile API capability needed for appointment reconciliation and automatic booking. This fallback does not guarantee unattended operation for every MFA-enabled account. See [LUXMED_API.md](LUXMED_API.md) for exact supported session types.

Do not disable MFA or attempt to bypass account protections to make automation proceed. Never put tokens, cookies, passwords or real medical payloads into issue reports.

## Configuration and persistence

Generate real secrets with `scripts/init_env.py`; the template values are not usable credentials. Keep `.env` out of source control. The application reads it for local development; explicit environment variables take precedence.

The principal settings are:

| Variable | Purpose |
| --- | --- |
| `APP_SECRET_KEY` | Persistent Fernet encryption key generated by the setup script. |
| `APP_SETUP_TOKEN` | Required to create the first panel owner. |
| `APP_DATA_DIR` | `./data` locally; `/data` in Docker. |
| `APP_URL` | Exact public/browser origin. |
| `APP_COOKIE_SECURE` | Use `true` for HTTPS. |
| `APP_DEMO` | Selects the isolated demonstration provider. |
| `APP_POLL_SECONDS` | Default rule interval, 300 seconds. |
| `APP_MIN_POLL_SECONDS` | Shared minimum interval between scan starts, 120 seconds. |
| `APP_WORKER_ENABLED` | Enables the background worker. |

These intervals are application defaults, not an official provider allowance. More rules may take longer to cycle. A single scan can involve several HTTP calls. Do not increase request volume to bypass rate limits.

Run one Uvicorn process and one application replica. Data persists in a named volume. The supplied `scripts/backup.py` uses SQLite's online backup API; preserve both the database backup and a protected copy of the encryption key. Restore only with the application stopped, and inspect current portal appointments before resuming searches from an older backup.

Settings → About reports a newer public GitHub release. The container rebuilds itself only with the optional `auto-update` Compose profile and the in-app switch, and never while a booking is still pending or uncertain. Without that profile the panel only shows the manual command.

## Development and verification

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python scripts/init_env.py --demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

Use a separate data directory for development if the live configuration already exists. The setup script intentionally refuses to overwrite an existing file.

```bash
python -m unittest discover -s tests -v
python -m compileall -q app scripts
for f in $(find app/static/js -name '*.js') app/static/sw.js app/static/sso-done.js; do node --check "$f"; done
node --test tests/js/*.test.mjs
```

Tests use isolated databases and controlled providers. They do not call production LUX MED and cannot prove that the current live API is compatible. Node 22+ is only needed for the syntax check and the panel's unit tests (`node:test`, no npm packages). `python scripts/ui_smoke.py --engine chromium|webkit` drives the real panel against the offline demo provider, and `python scripts/ui_matrix.py --output ui-matrix` captures every screen and state at nine viewports in light and dark themes, reporting overflow, undersized touch targets and script errors.

## Attribution and license

The provider adapts protocol knowledge and implementation patterns from [dyrkin/luxmed-bot](https://github.com/dyrkin/luxmed-bot) and [pawliczka/LuxmedSniper](https://github.com/pawliczka/LuxmedSniper), both MIT licensed. Exact inspected revisions, attribution and original license notices are preserved in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). New project code is MIT licensed. LUX MED names and marks remain the property of their respective owners.

