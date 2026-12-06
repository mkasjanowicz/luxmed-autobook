# Security policy

## Scope

Luxmed AutoBook handles credentials, appointment searches and healthcare-related personal data. It is designed for a private, single-owner installation. This repository has not undergone an independent security audit. It is not a multi-tenant medical platform.

Application controls include local password hashing, server-side sessions, CSRF checks, encrypted provider secrets, explicit booking state transitions and a single booking worker. These controls do not replace host security or a review of the deployed version.

## Deployment boundary

- Bind the application to loopback and access it through a private network, SSH tunnel or authenticated HTTPS proxy.
- Use HTTPS for a remotely accessed panel and set `APP_COOKIE_SECURE=true` and the exact `APP_URL`.
- Keep `.env`, the database, backups and private logs out of the web root and source control.
- The application key belongs outside backups that may be shared. Retain a protected copy for recovery.
- Use separate data directories for demo, tests and live operation. Do not paste real LUX MED credentials into demo.
- Update the host, container base and dependencies. Dependency pins improve reproducibility; they are not a permanent guarantee against vulnerabilities.

The database contains appointment information in readable form. Encrypting tokens does **not** encrypt the entire SQLite database or protect against an attacker who controls the running host and its key. Use appropriate host/disk and backup encryption.

## Session and account behavior

Local panel credentials and LUX MED credentials are separate. A local password change invalidates existing panel sessions. Provider logout/disconnection removes the stored connection; already confirmed appointments are not cancelled.

MFA, CAPTCHA and account blocks must be completed or resolved with the official service. This project does not bypass them. Token import is for the account owner's authenticated session; treat the imported token as a password. Do not send it to issue trackers or public support channels.

If the provider changes its schema or a reservation result is ambiguous, halt the affected operation. Do not weaken validation or disable uncertainty handling to make a booking proceed.

## Reporting a vulnerability

If the repository is published with GitHub private vulnerability reporting enabled, use **Security → Report a vulnerability**. Otherwise contact the repository maintainer privately through the contact method listed on the published project. No maintainer address is embedded in this initial source distribution.

Do not open a public issue containing an exploit against a live deployment, credentials or patient data. Include a minimal sanitized reproduction, the affected revision, impact and proposed fix when available. Do not test against another person's account or production medical infrastructure without authorization.

## Supported versions

This is the initial `0.1.0` source release. Security fixes target the latest source revision; no long-term support branch or response-time commitment is currently established.

