# Panel API (v1)

Same-origin JSON API under `/api`. Browser requests set `X-Requested-With: LuxmedAutoBook`; all authenticated writes also set `X-CSRF-Token` from `/auth/me`. Session is an HttpOnly cookie. Errors: `{ "detail": "Polski komunikat", "code": "optional_code" }` (validation may return an array).

## Authentication

- `GET /auth/status` → `{setup_required:bool, demo:bool, version:string, password_login:bool, oidc_enabled:bool, oidc_label:string, header_auth:bool}`. When a trusted proxy header authenticates the owner, the response also includes the `/auth/me` fields and sets the session cookie.
- `POST /auth/setup` `{username,password,setup_token}` → same as me
- `POST /auth/login` `{username,password}` → same as me. `403` when password login is disabled.
- `GET /auth/me` → `{user:{id,username},csrf_token:string,demo:bool,auth_method:"password"|"oidc"|"header"}` (401 when signed out). A trusted proxy header can create the session here.
- `POST /auth/logout` → `{ok:true}`
- `POST /auth/password` `{current_password,new_password}` → `{ok:true}` (signs out all sessions)
- `GET /auth/oidc/start` → redirect to the configured issuer (PKCE S256, state, nonce).
- `GET /auth/oidc/link` → same, but the signed-in owner binds the returned `iss`+`sub` to the panel. Email is not used for linking.
- `GET /auth/oidc/callback` → verifies the id token (signature, issuer, audience, expiry, nonce, optional `groups` claim) and redirects to `/static/sso-done.html`, which returns to the panel. Failures redirect to `/?sso_error=`.
- `POST /auth/oidc/unlink` → `{ok:true}`. Refused when it would remove the last way in.
- `GET /settings/auth` → public configuration: password flag, OIDC fields except the secret (`has_client_secret`), header-auth fields, redirect URI, linked identities, current `auth_method`.
- `PUT /settings/auth` → same shape as the form. `client_secret` empty keeps the stored secret; `clear_client_secret:true` removes it. Issuer must be HTTPS, except `localhost` / `127.0.0.1`. Proxy networks wider than a /8 (IPv4) or /16 (IPv6) are rejected. Password login can be disabled only from an `oidc` or `header` session, and only when the other method is enabled.
- `POST /settings/auth/oidc/test` `{issuer?:string}` → discovered issuer and endpoints, or an error. Nothing is saved.

## Dashboard

- `GET /dashboard` → `{stats:{active,booked,found,attention},connection:{status,mode,username,expires_at,last_error,has_refresh_token},worker:{running,last_tick,interval_seconds},recent_events:[Event],upcoming_bookings:[Booking],demo:bool}`
- `GET /connection` → same connection object. status: `disconnected|connected|needs_auth|error`; mode `demo|live`.
- `POST /connection/login` `{username,password,remember_password:false}` → connection
- `POST /connection/token` `{access_token,refresh_token?:string,mobile_access_token?:string,client_id?:string}` → connection. Full login / mobile token is required for preflight/reconciliation and booking; a portal-only session can monitor. Refreshing an imported mobile session also requires its original client_id and a valid refresh token. Connection exposes `can_book`, `account_label`, and `remember_password`, never secrets.
- `DELETE /connection` → `{ok:true}`
- `GET /catalogs?city_id=...&service_id=...&mode=phone` → `{cities:[{id,name}],services:[{id,name}],facilities:[{id,name}],doctors:[{id,name}],modes:["in_person","phone"]}`. Dependent facility/doctor catalogs require city and service. IDs are strings. Do not invent catalogs when live.

## Watches (search rules)

- `GET /watches?include_archived=false` → `[Watch]`
- `POST /watches` → Watch; `PUT /watches/{id}` → Watch (same full input)
- `POST /watches/{id}/pause`, `/resume`, `/check` → Watch. Check queues a scan, respects rate limits.
- `DELETE /watches/{id}` → `{ok:true}`; history retained, watch archived.
- `GET /watches/{id}/slots` → `[Slot]`
- `POST /watches/{id}/slots/{slot_id}/book` → Booking. Slot IDs are URL-safe strings from API.

Watch input:

```json
{
 "name":"Internista po pracy", "service_id":"123", "service_name":"Konsultacja internisty",
 "city_id":"1", "city_name":"Warszawa", "facility_ids":["45"], "facility_names":["Przykładowa placówka"],
 "doctor_ids":[], "doctor_names":[], "mode":"in_person",
 "date_from":"2026-12-07", "date_to":"2026-12-21",
 "time_windows":[{"days":[0,1,2,3,4],"start":"17:00","end":"20:00"}],
 "excluded_dates":[], "auto_book":true, "package_only":true,
 "max_price":"0.00", "min_notice_minutes":120,
 "poll_interval_seconds":300
}
```

Days: Monday=0…Sunday=6. `date_to` inclusive. Window start inclusive, end exclusive, applies to appointment START in Europe/Warsaw. At least one window; multiple windows supported with different weekdays. Phone consultations use the number saved in the official LUX MED profile. An optional `phone` property is ignored; the application does not update that number. Modes: `in_person|phone` (video reserved, not yet enabled). Max horizon 90 days. `package_only` means zero payable cost, not independently verified subscription coverage. `package_only=false` requires explicitly entered positive max_price; currency PLN. No automatic cancellation or rescheduling.

Watch output extends input with `{id,status,created_at,updated_at,last_checked_at,next_check_at,check_count,match_count,last_error,check_queued,account_mismatch}`. Status: `active|paused|booked|needs_auth|error|verification_required|expired|archived`. Editing a booked/uncertain watch must not silently restart it. One-off checks of paused searches do not resume automatic booking. Worker default_poll_seconds supplies the default rule interval; interval_seconds supplies the account-wide minimum.

Slot output: `{id,watch_id,starts_at,ends_at,service_id,service_name,facility_id,facility_name,doctor_id,doctor_name,mode,price,currency,is_package,first_seen_at,last_seen_at,available,rejection_reason}`. Timestamps ISO with timezone; price decimal string or null. Slot API never exposes provider raw data. At most three candidates are attempted per scan after definitive rejections; a rejected candidate is excluded for 15 minutes. An unknown booking result stops all new bookings immediately.

## Bookings and activity

- `GET /bookings` → `[Booking]`
- `GET /bookings/{id}/calendar.ics` → iCalendar download for one confirmed visit
- `GET /settings/calendar` → `{enabled, reminder_minutes, include_doctor, url}`. `url` is null until a token exists.
- `PUT /settings/calendar` `{enabled, reminder_minutes, include_doctor}` → same. Enabling creates a token when missing.
- `POST /settings/calendar/rotate` → new secret URL; the previous URL starts returning 404. The feed is left enabled.
- `GET /calendar/{token}.ics` → public iCalendar of confirmed visits from the last 90 days forward. Unknown, rotated or disabled tokens return 404. No session cookie is accepted or required.
- `POST /bookings/{id}/verify` → Booking (reconcile remote list, never re-send booking)
- `POST /bookings/{id}/resolve` `{outcome:"not_booked"}` → Booking (after user verified portal; releases attention block, watch remains paused)
- `GET /events?limit=100` → `[Event]`
- `GET /healthz` → `{status:"ok",version:...}` (public, no personal data)
- `GET /update` → installed version compared with the cached public GitHub release: `{current,latest,available,url,auto,can_apply,pending_booking,checked_at,error,command}`. `latest` and `url` are present only when a newer `vX.Y.Z` release is known. `command` is the manual git and Compose line for that tag. No credentials are sent to GitHub.
- `POST /update/check` → same, forcing a refresh of the public release. A failed refresh keeps the last successful cache.
- `PUT /update` `{auto:boolean}` → same, after saving the preference in the existing `runtime` table. A request file is written only when automatic update is on, a newer plain release is known, and no booking is `pending` or `uncertain`.

Booking: `{id,watch_id,watch_name,status,provider_booking_id,starts_at,ends_at,service_name,facility_name,doctor_name,mode,price,currency,created_at,message}`. Status: `confirmed|uncertain|failed|not_booked`. Only provider-confirmed responses become confirmed. Uncertain blocks new bookings account-wide until verified/resolved. UI action resolve must require explicit user confirmation.

Event: `{id,watch_id,level,kind,message,created_at}`; levels info/success/warning/error.

## Product and UI expectations

Polish polished responsive panel: Overview, Searches, Bookings, Activity, Settings. First-run local admin setup; separate Luxmed connection form; MFA explanation and manual authenticated token import. New/edit watch modal with dynamic catalogs, visit mode phone vs facility, multiple weekday/time windows, date exclusions, date range, min lead time, package/price choice, auto-book toggle. Active rules and past results persist. Pause/resume/check/archive; manual booking only for monitor-only available matches. Bookings has calendar export, uncertain states + verify action. Sidebar connection/worker status. No sample data silently in live mode; explicit prominent demo badge when APP_DEMO=true. Empty states work before connection. API requests via fetch; every mutation includes CSRF and handles errors. Escape all dynamic strings; no external CDN/assets.
