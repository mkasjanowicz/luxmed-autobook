# Contributing

This project is maintained as a single-owner, self-hosted application. Contributions should preserve predictable appointment behavior and make provider assumptions visible.

## Set up

Use Python 3.12 or newer, create a virtual environment and install `requirements-dev.txt`. Generate `.env` with `python scripts/init_env.py --demo`. Development must use a separate data directory and the demo provider. Start one Uvicorn worker as described in the README.

Before opening a change:

```bash
python -m unittest discover -s tests -v
python -m compileall -q app scripts
for f in $(find app/static/js -name '*.js') app/static/sw.js app/static/sso-done.js; do node --check "$f"; done
node --test tests/js/*.test.mjs
```

Do not run live provider tests in public CI. No patient's credentials, real responses, browser session storage or medical records belong in the repository or a pull request.

## Scope and design

- Keep portal-specific code inside `app/providers/` and keep the panel API provider-neutral.
- Preserve the separation between discovered availability, attempted reservation and confirmed booking.
- Treat timeouts after a booking write as uncertain. Never resolve them by repeating the write.
- Check the payable price at reservation time. Never interpret a missing price as zero.
- Preserve per-account serialization and backoff. Performance changes must not increase uncontrolled request volume.
- Day and time filtering uses Europe/Warsaw. Add meaningful boundary tests for date, DST, weekday and lead-time changes.
- The live provider must not fall back silently to fabricated/demo data.
- Keep browser assets local. Render external labels as text, not trusted HTML.
- Keep public API examples and user documentation aligned with the implementation.

For new API behavior, identify the relevant upstream source or sanitized observed schema in `docs/LUXMED_API.md`, add controlled transport tests, and describe unsupported variants explicitly. Upstream code adaptations require preserving the original license and updating `THIRD_PARTY_NOTICES.md`.

## Bug reports

Include application version, deployment mode, the action you took, safe error code/message, and a minimal reproduction. Redact names, identifiers, telephone numbers, dates of actual appointments, tokens, cookies, passwords and full request/response bodies. Security-sensitive findings belong in a private channel; see `SECURITY.md`.

## Pull requests

Explain the concrete problem, what changes for the user and how the change was checked. Keep each contribution focused. Do not claim compatibility with the production portal based solely on mocked tests. By contributing, you agree to license your contribution under the project's MIT license, while retaining existing third-party attribution.

