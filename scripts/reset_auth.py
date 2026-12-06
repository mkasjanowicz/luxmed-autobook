#!/usr/bin/env python3
"""Włącz logowanie hasłem i wyłącz SSO. Ratunkowy dostęp, gdy panel jest odcięty."""
from __future__ import annotations

import json

from app.config import Settings
from app.db import Database, iso, json_dump


def main() -> None:
    settings = Settings.from_env()
    settings.validate()
    db = Database(settings.data_dir / "app.db")
    db.initialize()
    row = db.one("SELECT config_json FROM auth_settings WHERE id=1")
    if not row:
        print("Brak konfiguracji SSO. Logowanie hasłem jest dostępne.")
        return
    try:
        config = json.loads(row["config_json"])
    except (TypeError, ValueError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    config["password_login"] = True
    oidc = config.get("oidc") if isinstance(config.get("oidc"), dict) else {}
    header = config.get("header_auth") if isinstance(config.get("header_auth"), dict) else {}
    oidc["enabled"] = False
    header["enabled"] = False
    config["oidc"] = oidc
    config["header_auth"] = header
    db.execute("UPDATE auth_settings SET config_json=?, updated_at=? WHERE id=1", (json_dump(config), iso()))
    print("Włączono logowanie hasłem i wyłączono SSO. Zaloguj się hasłem właściciela.")


if __name__ == "__main__":
    main()
