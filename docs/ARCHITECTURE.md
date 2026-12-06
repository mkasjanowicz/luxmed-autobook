# Architecture

## Runtime shape

One Python process serves a same-origin browser panel and runs a background scheduler. SQLite stores installation state, the owner account, sessions, search rules, discoveries, booking attempts and events. The live provider is an isolated adapter; demo and transport tests exercise the same application boundary without contacting LUX MED.

```mermaid
flowchart TD
  UI["Browser panel"] --> API["FastAPI application"]
  API --> DB["SQLite and encrypted secrets"]
  API --> Worker["Serialized worker"]
  Worker --> DB
  Worker --> Provider["Provider interface"]
  API --> Provider
  Provider --> Live["LUX MED adapter"]
  Provider --> Demo["Demo adapter"]
```

Frontend files are served from `app/static`. They require no external asset host, framework runtime or compilation step. All normal panel operations use the JSON API documented in [API_CONTRACT.md](API_CONTRACT.md).

## Browser panel

The panel is a set of native ES modules loaded by `index.html` (one classic `boot.js` that applies the saved theme before first paint, then `js/main.js` as a module). The strict Content Security Policy is unchanged: no inline scripts or styles, no `eval`; dynamic values such as progress widths are set through the CSSOM.

| Directory | Role |
| --- | --- |
| `js/core/` | Escaping `html` template tag, i18n with Polish plurals, Europe/Warsaw formatting, the API client (CSRF and `X-Requested-With` headers), a small store, hash router, theme and PWA registration. |
| `js/domain/` | Pure logic shared by screens and tests: rule drafts and validation mirroring server limits, coverage calendar, check rhythm, booking grouping and attention items. |
| `js/ui/` | Icons (inline SVG), components, dialogs and bottom sheets, combobox, facility map (Leaflet), coverage grid. |
| `js/views/` | One module per screen with `render`, `mount` and optional `canLeave` for unsaved-change guards. |
| `js/locales/pl.js` | All user-facing text; a second locale only needs a parallel file. |
| `css/` | `tokens.css` (light, dark, touch), `base.css`, `layout.css`, `components.css`, `screens.css`. The visual system is described in [DESIGN.md](../DESIGN.md). |

Browser storage holds preferences only: `autobook.theme`, `autobook.facilityMap` and `autobook.badge` in `localStorage`. Credentials, session data, patient details and API responses never enter browser storage.

### Installable app and offline behaviour

`/manifest.webmanifest` and `/sw.js` make the panel installable (standalone display, maskable icons, shortcuts). The server stamps the service worker with a hash of the shell files, so each deployment installs a new worker and the panel offers a reload. The worker:

- precaches only the static shell (HTML, CSS, modules, fonts, icons) and serves it network-first, falling back to the cache when offline;
- never handles `/api/`, `/calendar/` or `/sw.js`, and handles same-origin `GET` only, so authentication, session, CSRF and patient data are always fetched from the server;
- removes older shell caches on activation.

Offline, the panel shows a "Brak połączenia" screen and reloads by itself when the network returns. Monitoring and booking always run on the server. Push notifications are not implemented; the optional app-icon badge only reflects items needing attention while the panel is open.

Cache headers: `/api/*` and `/` are `no-store`; fonts, icons and vendor files are cached for a week; other static files are revalidated (`no-cache`).

## Authentication boundaries

The installation has one owner. Bootstrap requires a random setup token from the local configuration. Once the owner exists, the setup path cannot register additional users. Local authentication and the patient's LUX MED session remain distinct.

The owner can keep password login, add a generic OpenID Connect provider, or accept a username header from a reverse proxy. OIDC settings (issuer, client id, optional secret, scopes, optional group) and the proxy header settings live in the database, editable from the panel. They are not compiled into the application. The client secret is encrypted with the same vault as provider tokens. Only an identity the owner has explicitly linked can sign in; matching an email address is not enough. The proxy header is honored only when the TCP peer is one of the configured trusted addresses. It is not read from `X-Forwarded-For`. Password login can be turned off only while the current session itself came from OIDC or the proxy, so a mistake cannot lock the owner out. `scripts/reset_auth.py` turns password login back on and disables both SSO methods.

The panel uses a server-side session with an HttpOnly cookie. Authenticated mutations require a matching CSRF token. A custom request header and origin validation protect write endpoints, including initial authentication operations. Passwords are hashed with scrypt rather than stored reversibly. Provider tokens and stored provider secrets use authenticated Fernet encryption with a persistent application key.

That encryption protects selected database fields if only the database is copied. It does not encrypt all appointment information and cannot protect a host whose runtime and key have both been compromised. The application is intended for a trusted private deployment.

## Search rules and time

A rule identifies a service and visit mode, optionally constrains facilities and doctors, specifies an inclusive calendar date range, and has one or more weekday/time windows. It can also exclude individual dates, require minimum advance notice, constrain payment and select monitoring or automatic booking.

All comparisons use timezone-aware appointment datetimes and Europe/Warsaw for local schedule rules. A time window includes its start and excludes its end. It applies to the appointment's starting time. Different windows may select different weekdays. Invalid or unrecognized provider values must not silently match a rule.

The scheduler serializes account work. A shared interval limits scan starts across rules; rule-level intervals determine when a particular rule is due. Queueing a manual scan does not bypass this policy. Catalog buffering avoids repeating identical lookups unnecessarily. Provider rate-limit responses trigger backoff.

Only one process and one application replica are supported. A filesystem worker lock is a defense against accidental duplicate workers on one data volume. It is not a distributed lease or a promise of safe operation across multiple hosts.

## Booking as a state transition

Availability and confirmation are different facts. A discovered slot is stored for display, but only a successful provider confirmation can create a confirmed booking.

```mermaid
stateDiagram-v2
  [*] --> Discovered
  Discovered --> AttemptRecorded: Policy accepts slot
  AttemptRecorded --> Confirmed: Provider confirms identifier
  AttemptRecorded --> Failed: Explicit safe rejection
  AttemptRecorded --> Uncertain: Result ambiguous
  Uncertain --> Confirmed: Remote appointment matched
  Uncertain --> NotBooked: Owner verifies absence
  Confirmed --> [*]
  Failed --> [*]
  NotBooked --> [*]
```

Before confirmation, the adapter obtains the current term valuation and checks it against the rule's payment policy. Missing or unknown prices are not assumed to be free. The default allows zero payable amount; a positive amount requires the explicit configured cap. Unsupported consent requirements, referrals or conflicts stop the attempt instead of being accepted implicitly.

The local booking attempt is persisted before issuing the final external write. A timeout after that write cannot prove that the appointment failed to be created. Such attempts are held as uncertain and prevent further account bookings until reconciled. The worker must not attempt a different slot while this uncertainty remains.

Reconciliation reads the provider's appointment list and matches stable identifiers and slot attributes. It does not send the booking request again. Failure to find a match immediately is not proof of failure; the user can check the official portal and explicitly resolve an absent booking. A successful booking ends the originating rule, while a manually resolved uncertain attempt leaves the rule paused.

## Provider boundary

`app/providers/base.py` defines `AuthSession`, `Slot`, `BookingResult`, `RemoteAppointment`, typed provider failures and the asynchronous protocol. The application never exposes provider raw payloads to the frontend.

The live adapter follows observed upstream endpoints and payload shapes. It needs both web and mobile session capabilities for the full workflow. A manually imported web token may permit availability reads without supporting appointment reconciliation. Unsupported authentication states are surfaced rather than invented. See [LUXMED_API.md](LUXMED_API.md) for precise source revisions, endpoint behavior and limitations.

Telemedicine is a distinct service classification in the upstream catalog. A mode toggle filters those services rather than adding an arbitrary delivery field to ordinary appointment payloads. The adapter does not alter the patient's registered telephone number.

## Persistence and operations

SQLite is appropriate for the intended single-owner, single-process workload. Database state survives restarts through the Docker volume. Use the supplied online-backup script instead of copying a live database file without its WAL state.

The health endpoint reports application availability without personal data. User-facing events contain safe operation summaries. Provider credentials, full upstream bodies and authorization headers must never be logged. The default container disables Uvicorn access logs to reduce incidental request metadata.

Confirmed visits can be downloaded as one `.ics` file or published as a secret iCalendar URL. The URL is unguessable, stored only as a hash plus an encrypted copy so the panel can show it again, and can be rotated. Subscribing to it in Google Calendar, Apple Calendar or Outlook does not use OAuth. Google refreshes subscribed calendars on its own schedule, so each confirmed visit also has a link that opens a prefilled Google Calendar event immediately.

The following are deliberately outside the product scope: multi-tenant SaaS, horizontal worker scaling, unattended MFA bypass, payment processing, automatic cancellation or rescheduling of existing visits, OAuth access to a Google or Microsoft account, and messaging integrations.

## Verification

Tests use isolated databases, a deterministic demo adapter and mocked HTTP responses. The important invariants are authentication/CSRF boundaries, time and price matching, single-booking transitions, ambiguity handling and real adapter request parsing. Browser flows should be checked against the running demo before releases.

Offline verification is reproducible and does not create appointments. It cannot certify production API compatibility. A release must distinguish these checks from any separately authorized, account-specific live validation.

