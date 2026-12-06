"""Explicit configuration, validated before the application starts serving requests."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet


def load_dotenv(path: Path = Path(".env")) -> None:
    """Read our simple KEY=value file without executing or expanding shell code."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key.replace("_", "").isalnum():
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key, value)


def env_bool(key: str, default: bool) -> bool:
    value = os.getenv(key, str(default)).lower()
    if value not in {"true", "false", "1", "0", "yes", "no"}:
        raise ValueError(f"{key} must be true or false")
    return value in {"true", "1", "yes"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")
    secret_key: str = ""
    setup_token: str = ""
    app_url: str = "http://localhost:8000"
    cookie_secure: bool = False
    demo: bool = False
    poll_seconds: int = 300
    min_poll_seconds: int = 120
    worker_enabled: bool = True
    timezone: str = "Europe/Warsaw"
    session_hours: int = 8
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            data_dir=Path(os.getenv("APP_DATA_DIR", "data")),
            secret_key=os.getenv("APP_SECRET_KEY", ""),
            setup_token=os.getenv("APP_SETUP_TOKEN", ""),
            app_url=os.getenv("APP_URL", "http://localhost:8000").rstrip("/"),
            cookie_secure=env_bool("APP_COOKIE_SECURE", False),
            demo=env_bool("APP_DEMO", False),
            poll_seconds=int(os.getenv("APP_POLL_SECONDS", "300")),
            min_poll_seconds=int(os.getenv("APP_MIN_POLL_SECONDS", "120")),
            worker_enabled=env_bool("APP_WORKER_ENABLED", True),
            timezone=os.getenv("APP_TIMEZONE", "Europe/Warsaw"),
            log_level=os.getenv("APP_LOG_LEVEL", "INFO"),
        )

    def validate(self) -> None:
        if not self.secret_key or len(self.setup_token) < 24:
            raise ValueError("Missing APP_SECRET_KEY / APP_SETUP_TOKEN. Run: python scripts/init_env.py")
        Fernet(self.secret_key.encode("ascii"))
        parsed = urlparse(self.app_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.path not in {"", "/"}:
            raise ValueError("APP_URL must be an origin such as https://luxmed.example.com")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("APP_URL cannot contain credentials, query, or fragment")
        if self.cookie_secure and parsed.scheme != "https":
            raise ValueError("APP_COOKIE_SECURE=true requires https APP_URL")
        if parsed.scheme == "https" and not self.cookie_secure:
            raise ValueError("An HTTPS installation requires APP_COOKIE_SECURE=true")
        if not self.demo and not (120 <= self.min_poll_seconds <= 86400):
            raise ValueError("APP_MIN_POLL_SECONDS must be at least 120 seconds")
        if not (1 <= self.min_poll_seconds <= self.poll_seconds <= 86400):
            raise ValueError("Invalid polling intervals")
        if self.timezone != "Europe/Warsaw":
            raise ValueError("This adapter currently uses Europe/Warsaw appointment times")
        ZoneInfo(self.timezone)
