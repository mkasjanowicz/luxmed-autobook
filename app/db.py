"""SQLite persistence. Every write is short and atomic; network I/O stays outside transactions."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None = None) -> str:
    return (value or utcnow()).astimezone(timezone.utc).isoformat(timespec="seconds")


def json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL UNIQUE,
 password_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
 token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 csrf_token TEXT NOT NULL, expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
 auth_method TEXT NOT NULL DEFAULT 'password'
);
CREATE TABLE IF NOT EXISTS auth_failures (
 key TEXT PRIMARY KEY, count INTEGER NOT NULL, first_at TEXT NOT NULL, blocked_until TEXT
);
CREATE TABLE IF NOT EXISTS connection (
 id INTEGER PRIMARY KEY CHECK(id=1), status TEXT NOT NULL DEFAULT 'disconnected',
 mode TEXT NOT NULL, username TEXT, account_key TEXT, auth_enc TEXT,
 credentials_enc TEXT, expires_at TEXT, last_error TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS watches (
 id TEXT PRIMARY KEY, account_key TEXT NOT NULL, config_json TEXT NOT NULL,
 status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 last_checked_at TEXT, next_check_at TEXT, check_count INTEGER NOT NULL DEFAULT 0,
 match_count INTEGER NOT NULL DEFAULT 0, failure_count INTEGER NOT NULL DEFAULT 0, last_error TEXT,
 check_requested INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS watches_due ON watches(status,next_check_at);
CREATE TABLE IF NOT EXISTS slots (
 id TEXT PRIMARY KEY, watch_id TEXT NOT NULL REFERENCES watches(id), provider_id TEXT NOT NULL,
 data_json TEXT NOT NULL, raw_enc TEXT NOT NULL, first_seen_at TEXT NOT NULL,
 last_seen_at TEXT NOT NULL, available INTEGER NOT NULL DEFAULT 1,
 rejected_until TEXT, rejection_reason TEXT
);
CREATE INDEX IF NOT EXISTS slots_watch ON slots(watch_id,available,last_seen_at);
CREATE TABLE IF NOT EXISTS bookings (
 id TEXT PRIMARY KEY, watch_id TEXT NOT NULL REFERENCES watches(id), slot_id TEXT REFERENCES slots(id),
 account_key TEXT NOT NULL, status TEXT NOT NULL, provider_booking_id TEXT,
 snapshot_json TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS bookings_status ON bookings(status);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, watch_id TEXT, level TEXT NOT NULL,
 kind TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_time ON events(created_at);
CREATE TABLE IF NOT EXISTS runtime (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS auth_settings (
 id INTEGER PRIMARY KEY CHECK(id=1), config_json TEXT NOT NULL,
 secret_enc TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_identities (
 issuer TEXT NOT NULL, subject TEXT NOT NULL, user_id INTEGER NOT NULL REFERENCES users(id),
 email TEXT, linked_at TEXT NOT NULL, PRIMARY KEY (issuer, subject)
);
CREATE TABLE IF NOT EXISTS oidc_states (
 state_hash TEXT PRIMARY KEY, nonce TEXT NOT NULL, code_verifier TEXT NOT NULL,
 purpose TEXT NOT NULL, user_id INTEGER, expires_at TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calendar_feed (
 id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL DEFAULT 0,
 token_hash TEXT, token_enc TEXT, reminder_minutes INTEGER NOT NULL DEFAULT 60,
 include_doctor INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL
);
"""

SCHEMA_VERSION = 2


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA busy_timeout=10000")
        return con

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.session() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
            versions = con.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
            if versions is not None and versions > SCHEMA_VERSION:
                raise RuntimeError("Database belongs to a newer application version")
            con.execute("INSERT OR IGNORE INTO schema_version VALUES(1,?)", (iso(),))
            self._migrate(con, versions or 0)
        os.chmod(self.path, 0o600)

    def _migrate(self, con: sqlite3.Connection, current: int) -> None:
        columns = {row[1] for row in con.execute("PRAGMA table_info(sessions)")}
        if "auth_method" not in columns:
            con.execute("ALTER TABLE sessions ADD COLUMN auth_method TEXT NOT NULL DEFAULT 'password'")
        if current < SCHEMA_VERSION:
            con.execute("INSERT OR IGNORE INTO schema_version VALUES(?,?)", (SCHEMA_VERSION, iso()))

    @contextmanager
    def session(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        con = self.connect()
        try:
            if write:
                con.execute("BEGIN IMMEDIATE")
            yield con
            if write:
                con.commit()
        except BaseException:
            if write:
                con.rollback()
            raise
        finally:
            con.close()

    def one(self, sql: str, args: tuple = ()) -> dict | None:
        with self.session() as con:
            row = con.execute(sql, args).fetchone()
            return dict(row) if row is not None else None

    def all(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.session() as con:
            return [dict(row) for row in con.execute(sql, args).fetchall()]

    def execute(self, sql: str, args: tuple = ()) -> None:
        with self.session(write=True) as con:
            con.execute(sql, args)

    def event(self, kind: str, message: str, level: str = "info", watch_id: str | None = None) -> None:
        self.execute("INSERT INTO events(watch_id,level,kind,message,created_at) VALUES(?,?,?,?,?)",
                     (watch_id, level, kind, message, iso()))

    def runtime_get(self, key: str, default: str | None = None) -> str | None:
        row = self.one("SELECT value FROM runtime WHERE key=?", (key,))
        return row["value"] if row else default

    def runtime_set(self, key: str, value: str) -> None:
        self.execute("INSERT INTO runtime(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
