"""Compare this install with the public GitHub release. No credentials are sent."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from app import __version__
from app.db import iso, utcnow

REPO = "mkasjanowicz/luxmed-autobook"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{REPO}/releases/tag/"
CACHE_KEY = "update_check"
AUTO_KEY = "auto_update"
REQUEST_NAME = "update-request.json"
HEARTBEAT_NAME = "updater-heartbeat"
VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
HEARTBEAT_FRESH = timedelta(seconds=90)
CHECK_INTERVAL = timedelta(hours=6)


def version_tuple(value: str) -> tuple[int, int, int] | None:
    match = VERSION.fullmatch(value.strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def release_from_tag(tag: str) -> dict | None:
    """Accept only a plain vX.Y.Z tag. The release page is built here, not taken from the response."""
    match = TAG.fullmatch(tag.strip())
    if not match:
        return None
    version = ".".join(match.groups())
    return {"version": version, "tag": f"v{version}", "url": RELEASE_PAGE + f"v{version}"}


def is_newer(latest: str, current: str = __version__) -> bool:
    found, installed = version_tuple(latest), version_tuple(current)
    return bool(found and installed and found > installed)


def manual_command(version: str) -> str | None:
    if not version_tuple(version):
        return None
    return f"git fetch --tags && git checkout v{version} && docker compose up -d --build"


def load_cache(db) -> dict:
    raw = db.runtime_get(CACHE_KEY)
    if not raw:
        return {}
    try:
        payload = json.loads(raw)
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def cache_age(payload: dict, now: datetime | None = None) -> timedelta | None:
    checked = payload.get("checked_at")
    if not isinstance(checked, str):
        return None
    try:
        then = datetime.fromisoformat(checked)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (now or utcnow()) - then


async def fetch_latest_release() -> dict:
    """Return a release dict, or {error: unavailable}. Never raises and never sends a token."""
    try:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=True) as client:
            response = await client.get(RELEASES_URL, headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "LuxmedAutoBook",
            })
    except httpx.HTTPError:
        return {"error": "unavailable"}
    if response.status_code != 200:
        return {"error": "unavailable"}
    try:
        payload = response.json()
    except ValueError:
        return {"error": "unavailable"}
    if not isinstance(payload, dict):
        return {"error": "unavailable"}
    parsed = release_from_tag(str(payload.get("tag_name") or ""))
    return parsed or {"error": "unavailable"}


def store_cache(db, payload: dict) -> dict:
    stored = {
        "version": payload.get("version"),
        "tag": payload.get("tag"),
        "url": payload.get("url"),
        "checked_at": iso(),
        "error": payload.get("error"),
    }
    db.runtime_set(CACHE_KEY, json.dumps(stored, separators=(",", ":")))
    return stored


async def refresh_cache(db, *, force: bool = False, max_age: timedelta = CHECK_INTERVAL, fetcher=None) -> dict:
    fetcher = fetcher or fetch_latest_release
    current = load_cache(db)
    age = cache_age(current)
    if not force and current.get("checked_at") and not current.get("error") and age is not None and age < max_age:
        return current
    fetched = await fetcher()
    if fetched.get("error") and current.get("version") and not current.get("error"):
        return current
    return store_cache(db, fetched)


def updater_ready(data_dir: Path, now: datetime | None = None) -> bool:
    path = data_dir / HEARTBEAT_NAME
    if not path.is_file():
        return False
    seen = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return (now or utcnow()) - seen <= HEARTBEAT_FRESH


def public_status(db, data_dir: Path, *, blocked: bool) -> dict:
    cached = load_cache(db)
    latest = cached.get("version") if not cached.get("error") else None
    available = bool(isinstance(latest, str) and is_newer(latest))
    url = f"{RELEASE_PAGE}v{latest}" if available else None
    return {
        "current": __version__,
        "latest": latest if available else None,
        "available": available,
        "url": url,
        "auto": db.runtime_get(AUTO_KEY) == "1",
        "can_apply": updater_ready(data_dir),
        "pending_booking": blocked,
        "checked_at": cached.get("checked_at"),
        "error": None if available else cached.get("error"),
        "command": manual_command(latest) if available and isinstance(latest, str) else None,
    }


def reconcile_request(data_dir: Path, status: dict) -> None:
    """Ask the updater to move only when the owner opted in and nothing is mid-booking."""
    path = data_dir / REQUEST_NAME
    version, tag = status.get("latest"), status.get("command") and f"v{status.get('latest')}"
    ready = bool(status.get("auto") and status.get("available") and not status.get("pending_booking")
                 and isinstance(version, str) and tag and release_from_tag(tag))
    if not ready:
        path.unlink(missing_ok=True)
        return
    payload = json.dumps({"version": version, "tag": tag}, separators=(",", ":"))
    temporary = data_dir / (REQUEST_NAME + ".tmp")
    temporary.write_text(payload + "\n", encoding="utf-8")
    os.chmod(temporary, 0o600)
    temporary.replace(path)


def set_auto(db, enabled: bool) -> None:
    db.runtime_set(AUTO_KEY, "1" if enabled else "0")


async def sync(app, *, force: bool = False, max_age: timedelta = timedelta(hours=1), fetcher=None) -> dict:
    await refresh_cache(app.state.db, force=force, max_age=max_age, fetcher=fetcher)
    status = public_status(app.state.db, app.state.settings.data_dir, blocked=app.state.engine.blocked_booking())
    reconcile_request(app.state.settings.data_dir, status)
    return status


async def watch(app, interval: float = 600) -> None:
    """Refresh a few times a day. The first wait keeps tests from calling GitHub."""
    while True:
        await asyncio.sleep(interval)
        try:
            await sync(app, max_age=CHECK_INTERVAL)
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger("autobook.update").warning("Sprawdzenie aktualizacji nie powiodło się.")
