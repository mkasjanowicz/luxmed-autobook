#!/usr/bin/env python3
"""Create a local environment file without installing application dependencies."""
from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit


def main() -> None:
    parser = argparse.ArgumentParser(description="Utwórz konfigurację Luxmed AutoBook.")
    parser.add_argument("--output", type=Path, default=Path(".env"))
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--port", type=int, default=8000, help="Lokalny port Docker Compose.")
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    parsed = urlsplit(args.url)
    try:
        parsed.port
    except ValueError:
        parser.error("Nieprawidłowy port w adresie --url.")
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or any(c.isspace() for c in args.url)
    ):
        parser.error("--url musi być adresem panelu, np. https://wizyty.example.org, bez ścieżki.")
    if not 1 <= args.port <= 65535:
        parser.error("--port musi mieścić się w zakresie 1–65535.")
    secret_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    setup_token = secrets.token_urlsafe(32)
    content = (
        "# Prywatna konfiguracja. Nie publikuj tego pliku.\n"
        f"APP_SECRET_KEY={secret_key}\n"
        f"APP_SETUP_TOKEN={setup_token}\n"
        "APP_DATA_DIR=./data\n"
        f"APP_URL={args.url.rstrip('/')}\n"
        f"APP_PORT={args.port}\n"
        f"APP_COOKIE_SECURE={'true' if parsed.scheme == 'https' else 'false'}\n"
        f"APP_DEMO={'true' if args.demo else 'false'}\n"
        "APP_POLL_SECONDS=300\n"
        "APP_MIN_POLL_SECONDS=120\n"
        "APP_WORKER_ENABLED=true\n"
        "APP_TIMEZONE=Europe/Warsaw\n"
        "APP_LOG_LEVEL=INFO\n"
    )
    try:
        descriptor = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        parser.error(f"Plik {args.output} już istnieje. Nie zmieniono istniejących sekretów.")
    except OSError as exc:
        parser.error(f"Nie można utworzyć pliku konfiguracji: {exc.strerror}.")
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(content)
    print(f"Utworzono: {args.output}")
    print(f"Panel: {args.url.rstrip('/')}")
    print(f"Token instalacyjny (do pierwszego formularza): {setup_token}")
    print("Zachowaj kopię pliku .env razem z kopią bazy. Klucz jest potrzebny do odtworzenia danych.")


if __name__ == "__main__":
    main()

