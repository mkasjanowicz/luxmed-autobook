#!/usr/bin/env python3
"""Make a consistent SQLite online backup, including committed WAL changes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3


def main() -> None:
    data_dir = Path(os.environ.get("APP_DATA_DIR", "./data"))
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    parser = argparse.ArgumentParser(description="Wykonaj spójną kopię bazy SQLite.")
    parser.add_argument("--database", type=Path, default=data_dir / "app.db")
    parser.add_argument("--output", type=Path, default=data_dir / "backups" / f"app-{timestamp}.db")
    args = parser.parse_args()
    source = args.database.resolve()
    output = args.output.resolve()
    if not source.is_file():
        parser.error("Nie znaleziono bazy. Podaj --database albo ustaw APP_DATA_DIR.")
    if source == output:
        parser.error("Źródło i plik kopii muszą być różne.")
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        descriptor = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        parser.error("Plik docelowy już istnieje. Wybierz inną nazwę.")
    os.close(descriptor)
    try:
        source_connection = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=30)
        destination_connection = sqlite3.connect(output, timeout=30)
        try:
            source_connection.backup(destination_connection, pages=256, sleep=0.1)
            result = destination_connection.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError("Kontrola integralności kopii nie powiodła się.")
        finally:
            destination_connection.close()
            source_connection.close()
    except Exception:
        output.unlink(missing_ok=True)
        raise
    print(f"Kopia bazy: {output}")
    print("Zachowaj osobno prywatną kopię .env z APP_SECRET_KEY. Sama baza nie wystarczy do odtworzenia sekretów.")


if __name__ == "__main__":
    main()
