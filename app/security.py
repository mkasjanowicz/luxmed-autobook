"""Password hashing, encrypted provider sessions, and opaque local sessions."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from datetime import timedelta
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.db import Database, iso, utcnow


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, dklen=32, maxmem=128 * 1024 * 1024)
    return "scrypt$32768$8$1$" + base64.urlsafe_b64encode(salt).decode() + "$" + base64.urlsafe_b64encode(digest).decode()


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, n, r, p, salt, expected = encoded.split("$")
        if algorithm != "scrypt" or (int(n), int(r), int(p)) != (32768, 8, 1):
            return False
        digest = hashlib.scrypt(password.encode(), salt=base64.urlsafe_b64decode(salt), n=32768, r=8, p=1,
                                dklen=32, maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(digest, base64.urlsafe_b64decode(expected))
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Vault:
    def __init__(self, key: str):
        self.cipher = Fernet(key.encode())

    def encrypt(self, value: Any) -> str:
        return self.cipher.encrypt(json.dumps(value, ensure_ascii=False).encode()).decode()

    def decrypt(self, value: str) -> Any:
        try:
            return json.loads(self.cipher.decrypt(value.encode()))
        except (InvalidToken, ValueError) as exc:
            raise ValueError("Nie można odszyfrować danych. Sprawdź APP_SECRET_KEY i kopię zapasową.") from exc


class Auth:
    def __init__(self, db: Database, session_hours: int):
        self.db = db
        self.session_hours = session_hours
        # A real hash for username misses avoids an obvious timing oracle.
        self.dummy_hash = hash_password(secrets.token_urlsafe(32))

    def new_session(self, user_id: int, method: str = "password") -> tuple[str, str]:
        if method not in {"password", "oidc", "header"}:
            raise ValueError("Nieznana metoda sesji.")
        token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        with self.db.session(write=True) as con:
            con.execute("DELETE FROM sessions WHERE expires_at<=?", (iso(),))
            con.execute(
                "INSERT INTO sessions(token_hash,user_id,csrf_token,expires_at,created_at,auth_method) VALUES(?,?,?,?,?,?)",
                (token_hash(token), user_id, csrf, iso(utcnow() + timedelta(hours=self.session_hours)), iso(), method),
            )
        return token, csrf

    def session(self, token: str | None) -> dict | None:
        if not token or len(token) > 200:
            return None
        return self.db.one("SELECT s.*,u.username FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=? AND expires_at>?",
                           (token_hash(token), iso()))

    def limited(self, key: str) -> bool:
        row = self.db.one("SELECT blocked_until FROM auth_failures WHERE key=?", (key,))
        return bool(row and row["blocked_until"] and row["blocked_until"] > iso())

    def failure(self, key: str) -> None:
        now = utcnow()
        with self.db.session(write=True) as con:
            row = con.execute("SELECT * FROM auth_failures WHERE key=?", (key,)).fetchone()
            cutoff = iso(now - timedelta(minutes=15))
            count = row["count"] + 1 if row and row["first_at"] > cutoff else 1
            first = row["first_at"] if row and row["first_at"] > cutoff else iso(now)
            blocked = iso(now + timedelta(minutes=15)) if count >= 5 else None
            con.execute("INSERT INTO auth_failures VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET count=excluded.count,first_at=excluded.first_at,blocked_until=excluded.blocked_until",
                        (key, count, first, blocked))
            con.execute("DELETE FROM auth_failures WHERE first_at<? AND (blocked_until IS NULL OR blocked_until<?)",
                        (iso(now - timedelta(days=1)), iso(now)))

    def clear_failure(self, key: str) -> None:
        self.db.execute("DELETE FROM auth_failures WHERE key=?", (key,))
