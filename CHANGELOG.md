# Changelog

## 0.2.0 — 2026-12-06

The browser panel was rebuilt. Installations can now see a newer GitHub release and, when the owner opts in, rebuild from that `vX.Y.Z` tag. The booking engine and database schema are unchanged.

- New visual system ("The Quiet Agenda", documented in `DESIGN.md`): deep navy ink, one blue for action, teal reserved for confirmed outcomes; local Onest typeface (OFL); light, dark and system themes; WCAG 2.2 AA contrast and focus.
- Rewritten as native ES modules without a build step or framework (`app/static/js/`), Polish copy in `js/locales/pl.js` ready for a second language.
- Desktop: sidebar with live monitoring status. Phone: large titles, bottom tab bar, bottom sheets, full-screen search editor, safe areas, 44px touch targets, no input zoom on iOS.
- Overview opens on time: attention items, next visit with a date leaf, running searches with a last → next check rhythm, recent events as sentences.
- Search editor with progressive disclosure: in person / phone / video, several facilities (list or map) and doctors, date range presets, multiple weekday/time windows, a tappable coverage calendar for excluded days, notice, price policy, automatic booking or monitoring only, unsaved-changes guard.
- Installable PWA: manifest, maskable icons, shortcuts, iOS install guide, optional app-icon badge, offline screen with automatic recovery, update prompt after each deployment. The service worker caches only the static shell and never touches `/api/` or `/calendar/`.
- Frontend unit tests (`node --test tests/js/`), PWA/cache tests, Chromium and WebKit end-to-end flows and a 9-viewport screenshot matrix (`scripts/ui_matrix.py`).
- Removed `app.js`, `styles.css`, `combobox.js`, `facility-map.js` and `logo.png` in favour of the module tree and `icons/`.
- Settings → About compares the installed version with the public GitHub release and can ask an optional, off-by-default Compose profile to rebuild from a `vX.Y.Z` tag when no booking is pending or uncertain. The default container still has no Docker socket.

## 0.1.0 — 2026-12-05

First packaged, independently maintained version. This is an alpha release with a tested offline application and an unofficial live adapter that still requires verification on the operator's own LUX MED account.

- Polish responsive web panel: dashboard, searches, bookings, activity, settings.
- One local owner, protected initial setup, password login/change, revocable sessions.
- Separate encrypted LUX MED session, supported direct login, refresh, explicit MFA challenge handling and advanced session import.
- Live catalogs for in-person services and phone consultations.
- Date ranges, selected weekdays, multiple hour windows, excluded dates, doctors/facilities, lead time and zero-cost/explicit-price policies.
- Serialized background searches and single-appointment automatic booking; manual booking for monitored matches.
- Final valuation before confirmation, bounded candidate selection, persistent uncertain outcomes and read-only reconciliation.
- Per-patient rules, conflict checks, duplicate-worker lock, account-wide cooldown, HTTP pacing.
- Persistent SQLite history, ICS downloads, online backups and isolated demo mode.
- Docker Compose, MIT license, upstream notices, contribution/security guidelines and CI.
- Offline provider, scheduler, engine, API and security tests; desktop/mobile browser workflow validation.

### Known boundaries

- No live account was available during development; fixture tests are not a guarantee of upstream API compatibility.
- Interactive SMS/MFA code submission has no verified implementation. Manual portal-token import alone is monitoring-only; full booking requires a compatible mobile session.
- One owner and one connected patient account per installation. Public registration, multi-tenant SaaS and distributed workers are not implemented.
- No payments, cancellation, automatic rescheduling, video-consultation UI, or external notification service.
- Preparation/referral/consent requirements and unknown API schemas stop confirmation rather than guessing.
