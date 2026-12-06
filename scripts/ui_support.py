"""Shared helpers for the browser checks: an isolated demo server and a small API client.

Nothing here touches an existing installation. The server runs on a free loopback port
with a temporary data directory, generated secrets and the offline demo provider.
"""

from __future__ import annotations

import contextlib
import secrets
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Iterator
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

BLANK_TILE = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)
USERNAME = "ui-demo-owner"


def wait_until(predicate: Callable[[], bool], description: str, timeout: float = 25) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.2)
    raise AssertionError(f"Timed out: {description}")


@dataclass
class DemoServer:
    origin: str
    setup_token: str
    password: str


@contextlib.contextmanager
def demo_server(*, worker: bool = True) -> Iterator[DemoServer]:
    """Start the real app with the offline demo provider on a free loopback port."""
    import uvicorn
    from cryptography.fernet import Fernet

    from app.config import Settings
    from app.main import create_app

    with tempfile.TemporaryDirectory(prefix="autobook-ui-") as temporary:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        settings = Settings(
            data_dir=Path(temporary) / "data", secret_key=Fernet.generate_key().decode(),
            setup_token=secrets.token_urlsafe(32), app_url=origin, demo=True,
            poll_seconds=120, min_poll_seconds=1, worker_enabled=worker, log_level="WARNING",
        )
        server = uvicorn.Server(uvicorn.Config(create_app(settings), host="127.0.0.1", log_level="warning", access_log=False))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            wait_until(lambda: server.started, "temporary demo server startup", timeout=15)
            yield DemoServer(origin, settings.setup_token, "UI-Test-Only-" + secrets.token_urlsafe(18))
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            listener.close()


def guard_requests(context, origin: str, blocked: list[str]) -> None:
    """Serve map tiles locally and refuse every other off-origin request."""

    def handle(route) -> None:
        parsed = urlparse(route.request.url)
        if parsed.hostname == "tile.openstreetmap.org":
            route.fulfill(status=200, content_type="image/png", body=BLANK_TILE)
        elif parsed.scheme in {"http", "https"} and f"{parsed.scheme}://{parsed.netloc}" != origin:
            blocked.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    context.route("**/*", handle)


class Api:
    """Same-origin JSON client with the panel's CSRF and request-boundary headers."""

    def __init__(self, playwright, server: DemoServer):
        self.server = server
        self.request = playwright.request.new_context(
            base_url=server.origin,
            extra_http_headers={"X-Requested-With": "LuxmedAutoBook", "Origin": server.origin},
        )
        self.csrf = ""

    def setup(self) -> None:
        body = {"username": USERNAME, "password": self.server.password, "setup_token": self.server.setup_token}
        self.csrf = self._ok(self.request.post("/api/auth/setup", data=body))["csrf_token"]

    def login(self) -> None:
        body = {"username": USERNAME, "password": self.server.password}
        self.csrf = self._ok(self.request.post("/api/auth/login", data=body))["csrf_token"]

    def storage_state(self) -> dict:
        return self.request.storage_state()

    def get(self, path: str):
        return self._ok(self.request.get(path))

    def send(self, method: str, path: str, body: dict | None = None):
        response = self.request.fetch(path, method=method, data=body, headers={"X-CSRF-Token": self.csrf})
        return self._ok(response)

    @staticmethod
    def _ok(response):
        if not response.ok:
            raise AssertionError(f"{response.request.method if hasattr(response, 'request') else ''} {response.url}: {response.status} {response.text()[:300]}")
        return response.json() if response.text() else None

    def catalog(self, mode: str, city: str | None = None, service: str | None = None) -> dict:
        query = f"/api/catalogs?mode={mode}" + (f"&city_id={city}&service_id={service}" if city else "")
        return self.get(query)

    def create_watch(self, name: str, *, mode: str = "in_person", service_index: int = 0, facilities: int = 0,
                     auto_book: bool = False, windows: list[dict] | None = None, days: int = 30) -> dict:
        catalog = self.catalog(mode)
        service, city = catalog["services"][service_index], catalog["cities"][0]
        detail = self.catalog(mode, city["id"], service["id"])
        chosen = detail.get("facilities", [])[:facilities]
        today = date.today()
        return self.send("POST", "/api/watches", {
            "name": name, "service_id": service["id"], "service_name": service["name"],
            "city_id": city["id"], "city_name": city["name"], "mode": mode,
            "facility_ids": [item["id"] for item in chosen], "facility_names": [item["name"] for item in chosen],
            "doctor_ids": [], "doctor_names": [],
            "date_from": today.isoformat(), "date_to": (today + timedelta(days=days)).isoformat(),
            "time_windows": windows or [{"days": [0, 1, 2, 3, 4], "start": "07:00", "end": "20:00"}],
            "excluded_dates": [(today + timedelta(days=9)).isoformat()],
            "auto_book": auto_book, "package_only": True, "max_price": "0.00",
            "min_notice_minutes": 120, "poll_interval_seconds": 300,
        })

    def close(self) -> None:
        self.request.dispose()
