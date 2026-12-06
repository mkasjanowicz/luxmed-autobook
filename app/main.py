"""ASGI application and authenticated same-origin JSON API."""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import hashlib
import hmac
import json
import logging
import re
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote, urlencode, urlparse
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import __version__, sso
from app.calendar import booking_to_event, feed_matches, load_calendar, render_calendar, rotate_calendar, save_calendar
from app.config import Settings
from app.db import Database, iso, json_dump, utcnow
from app.engine import Engine, StateConflict
from app.models import (AuthSettingsInput, CalendarSettingsInput, ConnectionInput, LoginInput, OidcTestInput,
                        PasswordInput, ResolveInput, SetupInput, TokenInput, UpdatePreference, WatchInput)
from app.updates import set_auto, sync as sync_update, watch as watch_updates
from app.providers.base import (AuthenticationRequired, BookingPolicyRejected, BookingUncertain, Provider,
                                ProviderError, RateLimited, SlotUnavailable)
from app.scheduling import WARSAW, parse_instant
from app.security import Auth, Vault, hash_password, token_hash, verify_password

STATIC = Path(__file__).parent / "static"
COOKIE_NAME = "autobook_session"
SHELL_PATTERN = re.compile(r'^\s*"(/[^"]*)",\s*$', re.MULTILINE)


def service_worker_shell(source: str) -> list[str]:
    return SHELL_PATTERN.findall(source.split("const SHELL = [", 1)[1].split("];", 1)[0])


def render_service_worker() -> str:
    """Stamp the worker with a hash of the shell it precaches, so each deploy triggers an update."""
    source = (STATIC / "sw.js").read_text(encoding="utf-8")
    digest = hashlib.sha256(source.encode("utf-8"))
    for path in service_worker_shell(source):
        file = STATIC / "index.html" if path == "/" else STATIC / path.removeprefix("/static/")
        digest.update(path.encode("utf-8"))
        digest.update(file.read_bytes())
    return source.replace("__BUILD__", digest.hexdigest()[:16])


def static_cache_control(path: str) -> bytes | None:
    if path.startswith(("/static/fonts/", "/static/icons/", "/static/vendor/")):
        return b"public, max-age=604800"
    if path.startswith("/static/"):
        return b"no-cache"
    return None


class RequestBoundary:
    """Body limit + JSON/custom-header origin boundary, independent of proxies."""
    def __init__(self, app, settings: Settings):
        self.app, self.settings = app, settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {key.lower(): value for key, value in scope["headers"]}
        path, method = scope.get("path", ""), scope.get("method", "GET")
        mutations = method in {"POST", "PUT", "PATCH", "DELETE"} and path.startswith("/api/")
        if mutations:
            origin = headers.get(b"origin", b"").decode("latin1")
            if origin and origin != self.settings.app_url:
                return await JSONResponse({"detail": "Niedozwolone źródło żądania."}, status_code=403)(scope, receive, send)
            if headers.get(b"x-requested-with") != b"LuxmedAutoBook":
                return await JSONResponse({"detail": "Wymagany nagłówek X-Requested-With."}, status_code=403)(scope, receive, send)
            chunks, length = [], 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                length += len(message.get("body", b""))
                if length > 65536:
                    return await JSONResponse({"detail": "Żądanie przekracza 64 KiB."}, status_code=413)(scope, receive, send)
                chunks.append(message.get("body", b""))
                if not message.get("more_body"):
                    break
            if length and headers.get(b"content-type", b"").split(b";", 1)[0].strip() != b"application/json":
                return await JSONResponse({"detail": "Wymagany JSON."}, status_code=415)(scope, receive, send)
            body = b"".join(chunks)
            consumed = False
            original_receive = receive

            async def body_receive():
                nonlocal consumed
                if consumed:
                    return await original_receive()
                consumed = True
                return {"type": "http.request", "body": body, "more_body": False}
            receive = body_receive

        async def security_send(message):
            if message["type"] == "http.response.start":
                response_headers = list(message.get("headers", []))
                response_headers += [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(self)"),
                    (b"content-security-policy", b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
                ]
                if path.startswith("/api/") or path in {"/", "/index.html"}:
                    response_headers.append((b"cache-control", b"no-store"))
                elif (cache := static_cache_control(path)) and not any(key.lower() == b"cache-control" for key, _ in response_headers):
                    response_headers.append((b"cache-control", cache))
                if self.settings.cookie_secure:
                    response_headers.append((b"strict-transport-security", b"max-age=31536000"))
                message["headers"] = response_headers
            await send(message)
        await self.app(scope, receive, security_send)


def create_app(settings: Settings | None = None, provider: Provider | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    cookie_name = "autobook_demo_session" if settings.demo else COOKIE_NAME

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.validate()
        logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        # httpx URLs may contain sensitive query parameters in other integrations.
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_file = (settings.data_dir / ".instance.lock").open("a")
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_file.close()
            raise RuntimeError("Another AutoBook process uses this data directory. Run exactly one uvicorn worker.")
        worker_task = None
        update_task = None
        actual_provider = provider
        try:
            db = Database(settings.data_dir / "app.db")
            db.initialize()
            vault, auth = Vault(settings.secret_key), Auth(db, settings.session_hours)
            if actual_provider is None:
                if settings.demo:
                    from app.providers.demo import DemoProvider
                    actual_provider = DemoProvider(db)
                else:
                    from app.providers.luxmed import LuxmedProvider
                    actual_provider = LuxmedProvider()
            engine = Engine(db, vault, actual_provider, settings)
            engine.initialize()
            app.state.db, app.state.vault, app.state.auth, app.state.engine = db, vault, auth, engine
            app.state.settings = settings
            # Validate encrypted storage before starting the background worker.
            engine.connection()
            if settings.demo and engine.connection()["status"] == "disconnected":
                await engine.connect("demo", "demo")
            if settings.worker_enabled:
                worker_task = asyncio.create_task(engine.run(), name="autobook-worker")
            update_task = asyncio.create_task(watch_updates(app), name="autobook-update")
            yield
        finally:
            if update_task:
                update_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await update_task
            if worker_task:
                app.state.engine.stopping.set()
                try:
                    await asyncio.wait_for(worker_task, timeout=15)
                except (TimeoutError, asyncio.CancelledError):
                    worker_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await worker_task
            if actual_provider:
                await actual_provider.close()
            fcntl.flock(lock_file, fcntl.LOCK_UN)
            lock_file.close()

    app = FastAPI(title="Luxmed AutoBook", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlparse(settings.app_url).hostname or "localhost"])
    app.add_middleware(RequestBoundary, settings=settings)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo passwords/tokens or request bodies in validation errors.
        issues = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in exc.errors()]
        return JSONResponse({"detail": issues}, status_code=422)

    @app.exception_handler(StateConflict)
    async def state_error(request: Request, exc: StateConflict):
        return JSONResponse({"detail": str(exc), "code": "state_conflict"}, status_code=409)

    @app.exception_handler(ProviderError)
    async def provider_error(request: Request, exc: ProviderError):
        if isinstance(exc, RateLimited):
            request.app.state.engine._rate_limit(exc)
            return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=429,
                                headers={"Retry-After": str(exc.retry_after)})
        # 401 is reserved for the local panel login, not the upstream provider.
        return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=409 if isinstance(exc, (AuthenticationRequired, BookingUncertain, BookingPolicyRejected, SlotUnavailable)) else 502)

    def state(request: Request):
        return request.app.state

    def authenticated(request: Request):
        auth = state(request).auth
        session = auth.session(request.cookies.get(cookie_name))
        if not session:
            raise HTTPException(401, "Zaloguj się do panelu.")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            csrf = request.headers.get("X-CSRF-Token", "")
            if not hmac.compare_digest(csrf.encode("utf-8"), session["csrf_token"].encode("utf-8")):
                raise HTTPException(403, "Nieprawidłowy token CSRF. Odśwież panel.")
        return session

    def set_session_cookie(response: Response, token: str) -> None:
        response.set_cookie(cookie_name, token, max_age=settings.session_hours * 3600,
                            httponly=True, secure=settings.cookie_secure, samesite="strict", path="/")

    def login_response(request: Request, username: str, method: str = "password") -> Response:
        token, csrf = state(request).auth.new_session(1, method)
        response = JSONResponse({"user": {"id": 1, "username": username}, "csrf_token": csrf,
                                 "demo": settings.demo, "auth_method": method})
        set_session_cookie(response, token)
        return response

    def session_payload(session: dict) -> dict:
        return {"user": {"id": session["user_id"], "username": session["username"]}, "csrf_token": session["csrf_token"],
                "demo": settings.demo, "auth_method": session.get("auth_method") or "password"}

    oidc_cookie = "autobook_demo_oidc" if settings.demo else "autobook_oidc"

    def clear_oidc_cookie(response: Response) -> None:
        response.delete_cookie(oidc_cookie, path="/api/auth/oidc", secure=settings.cookie_secure, httponly=True, samesite="lax")

    def sso_error(code: str) -> RedirectResponse:
        response = RedirectResponse(f"/?sso_error={code if code in sso.PUBLIC_ERRORS else 'invalid'}", status_code=303)
        clear_oidc_cookie(response)
        return response

    def sso_done(next_path: str, token: str | None = None) -> RedirectResponse:
        if not next_path.startswith("/") or next_path.startswith("//") or "\\" in next_path:
            next_path = "/"
        response = RedirectResponse("/static/sso-done.html?next=" + quote(next_path, safe=""), status_code=303)
        if token:
            set_session_cookie(response, token)
        clear_oidc_cookie(response)
        return response

    def header_login(request: Request):
        """Create a session when a trusted proxy already authenticated the owner."""
        auth = state(request).auth
        if auth.session(request.cookies.get(cookie_name)):
            return None
        if not state(request).db.one("SELECT id FROM users LIMIT 1"):
            return None
        config, _encrypted = sso.load_auth(state(request).db)
        host = request.client.host if request.client else None
        if not sso.header_username(request.headers, config, host):
            return None
        user = state(request).db.one("SELECT username FROM users WHERE id=1")
        token, _csrf = auth.new_session(1, "header")
        state(request).db.event("sso_login", "Zalogowano przez zaufany nagłówek proxy.", "success")
        return token, user["username"]

    def auth_keys(request: Request, username: str) -> list[str]:
        address = request.client.host if request.client else "unknown"
        # Never trust X-Forwarded-For supplied by clients.
        return ["ip:" + token_hash(address), "user:" + token_hash(username.casefold().strip())]

    def check_limits(request: Request, keys: list[str]) -> None:
        if any(state(request).auth.limited(key) for key in keys):
            raise HTTPException(429, "Zbyt wiele nieudanych prób. Spróbuj za 15 minut.", headers={"Retry-After": "900"})

    @app.get("/api/healthz")
    @app.get("/healthz")
    async def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/auth/status")
    async def auth_status(request: Request):
        config, _encrypted = sso.load_auth(state(request).db)
        payload = {"setup_required": not bool(state(request).db.one("SELECT id FROM users LIMIT 1")), "demo": settings.demo,
                   "version": __version__, "password_login": config["password_login"], "oidc_enabled": config["oidc"]["enabled"],
                   "oidc_label": config["oidc"]["button_label"], "header_auth": config["header_auth"]["enabled"]}
        issued = header_login(request)
        if not issued:
            return payload
        token, username = issued
        session = state(request).auth.session(token)
        response = JSONResponse(payload | session_payload(session))
        set_session_cookie(response, token)
        return response

    @app.post("/api/auth/setup")
    async def setup(data: SetupInput, request: Request):
        db, auth = state(request).db, state(request).auth
        keys = auth_keys(request, "setup")
        check_limits(request, keys)
        if db.one("SELECT id FROM users LIMIT 1"):
            raise HTTPException(409, "Konto administratora już istnieje.")
        if not hmac.compare_digest(data.setup_token.encode("utf-8"), settings.setup_token.encode("utf-8")):
            for key in keys:
                auth.failure(key)
            raise HTTPException(403, "Nieprawidłowy token pierwszego uruchomienia.")
        if len(data.password) < 12:
            raise HTTPException(422, "Hasło panelu musi mieć co najmniej 12 znaków.")
        username = data.username.strip()
        if len(username) < 3:
            raise HTTPException(422, "Nazwa użytkownika musi mieć co najmniej 3 znaki.")
        encoded = await asyncio.to_thread(hash_password, data.password)
        with db.session(write=True) as con:
            if con.execute("SELECT id FROM users").fetchone():
                raise HTTPException(409, "Konto administratora już istnieje.")
            con.execute("INSERT INTO users VALUES(1,?,?,?)", (username, encoded, iso()))
        db.event("setup", "Utworzono konto administratora panelu.", "success")
        return login_response(request, username)

    @app.post("/api/auth/login")
    async def login(data: LoginInput, request: Request):
        db, auth = state(request).db, state(request).auth
        keys = auth_keys(request, data.username)
        check_limits(request, keys)
        config, _encrypted = sso.load_auth(db)
        if not config["password_login"]:
            raise HTTPException(403, "Logowanie hasłem jest wyłączone.")
        user = db.one("SELECT * FROM users WHERE id=1")
        username_matches = bool(user and hmac.compare_digest(user["username"].casefold().encode("utf-8"), data.username.strip().casefold().encode("utf-8")))
        encoded = user["password_hash"] if username_matches else auth.dummy_hash
        valid = await asyncio.to_thread(verify_password, data.password, encoded)
        if not username_matches or not valid:
            for key in keys:
                auth.failure(key)
            raise HTTPException(401, "Nieprawidłowy login lub hasło.")
        for key in keys:
            auth.clear_failure(key)
        return login_response(request, user["username"])

    @app.get("/api/auth/me")
    async def me(request: Request):
        session = state(request).auth.session(request.cookies.get(cookie_name))
        if session:
            return session_payload(session)
        issued = header_login(request)
        if not issued:
            raise HTTPException(401, "Zaloguj się do panelu.")
        token, _username = issued
        response = JSONResponse(session_payload(state(request).auth.session(token)))
        set_session_cookie(response, token)
        return response

    @app.post("/api/auth/logout")
    async def logout(request: Request, session=Depends(authenticated)):
        state(request).db.execute("DELETE FROM sessions WHERE token_hash=?", (session["token_hash"],))
        response = JSONResponse({"ok": True})
        response.delete_cookie(cookie_name, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")
        return response

    @app.post("/api/auth/password")
    async def change_password(data: PasswordInput, request: Request, session=Depends(authenticated)):
        db = state(request).db
        user = db.one("SELECT * FROM users WHERE id=1")
        keys = ["password:" + str(session["user_id"])]
        check_limits(request, keys)
        if not await asyncio.to_thread(verify_password, data.current_password, user["password_hash"]):
            state(request).auth.failure(keys[0])
            raise HTTPException(422, "Bieżące hasło jest nieprawidłowe.")
        encoded = await asyncio.to_thread(hash_password, data.new_password)
        with db.session(write=True) as con:
            con.execute("UPDATE users SET password_hash=? WHERE id=1", (encoded,))
            con.execute("DELETE FROM sessions")
        db.event("password_changed", "Zmieniono hasło i wylogowano wszystkie sesje panelu.", "success")
        response = JSONResponse({"ok": True})
        response.delete_cookie(cookie_name, path="/", secure=settings.cookie_secure, httponly=True, samesite="strict")
        return response

    @app.get("/api/connection", dependencies=[Depends(authenticated)])
    async def get_connection(request: Request):
        return state(request).engine.connection()

    @app.post("/api/connection/login", dependencies=[Depends(authenticated)])
    async def connect(data: ConnectionInput, request: Request):
        check_limits(request, ["luxmed_login"])
        try:
            result = await state(request).engine.connect(data.username, data.password, data.remember_password)
        except ProviderError:
            state(request).auth.failure("luxmed_login")
            raise
        state(request).auth.clear_failure("luxmed_login")
        return result

    @app.post("/api/connection/token", dependencies=[Depends(authenticated)])
    async def import_token(data: TokenInput, request: Request):
        check_limits(request, ["luxmed_login"])
        try:
            result = await state(request).engine.import_token(data.access_token, data.refresh_token, data.mobile_access_token, data.client_id)
        except ProviderError:
            state(request).auth.failure("luxmed_login")
            raise
        state(request).auth.clear_failure("luxmed_login")
        return result

    @app.delete("/api/connection", dependencies=[Depends(authenticated)])
    async def disconnect(request: Request):
        await state(request).engine.disconnect()
        return {"ok": True}

    @app.get("/api/catalogs", dependencies=[Depends(authenticated)])
    async def catalogs(request: Request, city_id: str | None = None, service_id: str | None = None, mode: str = "in_person"):
        if mode not in {"in_person", "phone", "video"} or (city_id and len(city_id) > 120) or (service_id and len(service_id) > 120):
            raise HTTPException(422, "Nieprawidłowe parametry katalogu.")
        return await state(request).engine.catalogs(city_id, service_id, mode)

    def watch_output(row: dict, engine: Engine) -> dict:
        result = json.loads(row["config_json"])
        result.update({key: row[key] for key in ("id", "status", "created_at", "updated_at", "last_checked_at", "next_check_at", "check_count", "match_count", "last_error")})
        result["account_mismatch"] = row["account_key"] != engine.account_key()
        result["check_queued"] = bool(row["check_requested"])
        return result

    async def validate_watch(data: WatchInput, request: Request) -> tuple[dict, str]:
        engine = state(request).engine
        validated_account = engine.account_key()
        if engine.connection()["status"] != "connected":
            raise StateConflict("Najpierw połącz konto LUX MED w ustawieniach.")
        if data.auto_book and not engine.connection()["can_book"]:
            raise StateConflict("Automatyczna rezerwacja wymaga pełnej sesji LUX MED. Uzupełnij token aplikacji mobilnej lub wybierz samo monitorowanie.")
        today = utcnow().astimezone(WARSAW).date()
        if data.date_to < today or data.date_to > today + timedelta(days=89):
            raise HTTPException(422, "Wybierz terminy w ciągu najbliższych 90 dni.")
        effective_poll = data.poll_interval_seconds if "poll_interval_seconds" in data.model_fields_set else settings.poll_seconds
        if effective_poll < settings.min_poll_seconds:
            raise HTTPException(422, f"Minimalny odstęp w tej instalacji wynosi {settings.min_poll_seconds} sekund.")
        catalog = await engine.catalogs(data.city_id, data.service_id, data.mode)
        config = data.model_dump(mode="json")
        config["poll_interval_seconds"] = effective_poll
        for id_key, name_key, source in (("city_id", "city_name", "cities"), ("service_id", "service_name", "services")):
            found = next((item for item in catalog[source] if str(item["id"]) == config[id_key]), None)
            if not found:
                raise HTTPException(422, "Wybrana usługa lub miasto nie występuje w aktualnym katalogu konta.")
            config[name_key] = found["name"]
        for id_key, name_key, source in (("facility_ids", "facility_names", "facilities"), ("doctor_ids", "doctor_names", "doctors")):
            mapping = {str(item["id"]): item["name"] for item in catalog[source]}
            if any(identifier not in mapping for identifier in config[id_key]):
                raise HTTPException(422, "Wybrany lekarz lub placówka nie występuje w aktualnym katalogu.")
            config[name_key] = [mapping[identifier] for identifier in config[id_key]]
        config["phone"] = None  # The upstream service uses the LUX MED profile number.
        return config, validated_account

    @app.get("/api/watches", dependencies=[Depends(authenticated)])
    async def watches(request: Request, include_archived: bool = False):
        sql = "SELECT * FROM watches" + ("" if include_archived else " WHERE status<>'archived'") + " ORDER BY created_at DESC"
        return [watch_output(row, state(request).engine) for row in state(request).db.all(sql)]

    @app.post("/api/watches", status_code=201, dependencies=[Depends(authenticated)])
    async def create_watch(data: WatchInput, request: Request):
        config, validated_account = await validate_watch(data, request)
        engine, db = state(request).engine, state(request).db
        async with engine.lock:
            if db.one("SELECT COUNT(*) AS n FROM watches WHERE status<>'archived'")["n"] >= 50:
                raise HTTPException(422, "Możesz mieć maksymalnie 50 niearchiwalnych wyszukiwań.")
            if engine.connection()["status"] != "connected" or engine.account_key() != validated_account:
                raise StateConflict("Sesja zmieniła się. Połącz konto ponownie.")
            identifier = uuid4().hex
            db.execute("INSERT INTO watches(id,account_key,config_json,status,created_at,updated_at,next_check_at) VALUES(?,?,?,'active',?,?,?)",
                       (identifier, engine.account_key(), json_dump(config), iso(), iso(), iso()))
            db.event("watch_created", "Utworzono wyszukiwanie i dodano je do kolejki.", "success", identifier)
        return watch_output(db.one("SELECT * FROM watches WHERE id=?", (identifier,)), engine)

    @app.put("/api/watches/{watch_id}", dependencies=[Depends(authenticated)])
    async def update_watch(watch_id: str, data: WatchInput, request: Request):
        config, validated_account = await validate_watch(data, request)
        engine, db = state(request).engine, state(request).db
        async with engine.lock:
            row = db.one("SELECT * FROM watches WHERE id=?", (watch_id,))
            if not row:
                raise HTTPException(404, "Nie znaleziono wyszukiwania.")
            if row["status"] in {"booked", "verification_required", "archived"}:
                raise StateConflict("Nie można edytować zakończonego lub oczekującego wyszukiwania. Utwórz nowe.")
            if row["account_key"] != engine.account_key() or engine.account_key() != validated_account:
                raise StateConflict("Wyszukiwanie należy do innego konta pacjenta.")
            with db.session(write=True) as con:
                con.execute("UPDATE watches SET config_json=?,status=?,updated_at=?,next_check_at=?,last_error=NULL,match_count=0,failure_count=0 WHERE id=?",
                            (json_dump(config), "active" if row["status"] == "active" else "paused", iso(), iso(), watch_id))
                con.execute("UPDATE slots SET available=0,rejected_until=NULL,rejection_reason=NULL WHERE watch_id=?", (watch_id,))
            db.event("watch_updated", "Zapisano kryteria wyszukiwania.", watch_id=watch_id)
        return watch_output(db.one("SELECT * FROM watches WHERE id=?", (watch_id,)), engine)

    async def change_watch(watch_id: str, action: str, request: Request):
        engine, db = state(request).engine, state(request).db
        async with engine.lock:
            row = db.one("SELECT * FROM watches WHERE id=?", (watch_id,))
            if not row:
                raise HTTPException(404, "Nie znaleziono wyszukiwania.")
            if row["status"] in {"booked", "verification_required", "archived"}:
                raise StateConflict("To wyszukiwanie jest już zakończone lub oczekuje na weryfikację.")
            if action != "pause":
                if row["account_key"] != engine.account_key() or engine.connection()["status"] != "connected":
                    raise StateConflict("Połącz konto pacjenta przypisane do tego wyszukiwania.")
                if json.loads(row["config_json"])["date_to"] < utcnow().astimezone(WARSAW).date().isoformat():
                    raise StateConflict("Zakres dat minął. Najpierw zmień daty wyszukiwania.")
                if action == "resume" and json.loads(row["config_json"])["auto_book"] and not engine.connection()["can_book"]:
                    raise StateConflict("Pełna sesja LUX MED jest wymagana do automatycznej rezerwacji.")
            if action == "check":
                if row["status"] not in {"active", "paused"}:
                    raise StateConflict("Najpierw wznów wyszukiwanie.")
                db.execute("UPDATE watches SET check_requested=1,next_check_at=?,updated_at=? WHERE id=?", (iso(), iso(), watch_id))
                message = "Dodano sprawdzenie do kolejki z zachowaniem limitów konta."
            else:
                db.execute("UPDATE watches SET status=?,last_error=NULL,failure_count=0,check_requested=0,next_check_at=?,updated_at=? WHERE id=?",
                           ("paused" if action == "pause" else "active", iso(), iso(), watch_id))
                message = "Wstrzymano wyszukiwanie." if action == "pause" else "Wznowiono wyszukiwanie."
            db.event("watch_" + action, message, watch_id=watch_id)
        return watch_output(db.one("SELECT * FROM watches WHERE id=?", (watch_id,)), engine)

    @app.post("/api/watches/{watch_id}/pause", dependencies=[Depends(authenticated)])
    async def pause_watch(watch_id: str, request: Request):
        return await change_watch(watch_id, "pause", request)

    @app.post("/api/watches/{watch_id}/resume", dependencies=[Depends(authenticated)])
    async def resume_watch(watch_id: str, request: Request):
        return await change_watch(watch_id, "resume", request)

    @app.post("/api/watches/{watch_id}/check", dependencies=[Depends(authenticated)])
    async def check_watch(watch_id: str, request: Request):
        return await change_watch(watch_id, "check", request)

    @app.delete("/api/watches/{watch_id}", dependencies=[Depends(authenticated)])
    async def archive_watch(watch_id: str, request: Request):
        engine, db = state(request).engine, state(request).db
        async with engine.lock:
            row = db.one("SELECT * FROM watches WHERE id=?", (watch_id,))
            if not row:
                raise HTTPException(404, "Nie znaleziono wyszukiwania.")
            if row["status"] == "verification_required":
                raise StateConflict("Najpierw wyjaśnij wynik oczekującej rezerwacji.")
            with db.session(write=True) as con:
                con.execute("UPDATE watches SET status='archived',updated_at=? WHERE id=?", (iso(), watch_id))
                con.execute("UPDATE slots SET available=0 WHERE watch_id=?", (watch_id,))
            db.event("watch_archived", "Zarchiwizowano wyszukiwanie. Historia została zachowana.", watch_id=watch_id)
        return {"ok": True}

    @app.get("/api/watches/{watch_id}/slots", dependencies=[Depends(authenticated)])
    async def slots(watch_id: str, request: Request):
        db = state(request).db
        if not db.one("SELECT id FROM watches WHERE id=?", (watch_id,)):
            raise HTTPException(404, "Nie znaleziono wyszukiwania.")
        result = []
        for row in db.all("SELECT * FROM slots WHERE watch_id=? ORDER BY available DESC,last_seen_at DESC LIMIT 200", (watch_id,)):
            data = json.loads(row["data_json"])
            data.update({"id": row["id"], "watch_id": watch_id, "first_seen_at": row["first_seen_at"],
                         "last_seen_at": row["last_seen_at"], "available": bool(row["available"]), "rejection_reason": row["rejection_reason"]})
            result.append(data)
        return sorted(result, key=lambda item: (not item["available"], item["starts_at"]))

    @app.post("/api/watches/{watch_id}/slots/{slot_id}/book", dependencies=[Depends(authenticated)])
    async def book_slot(watch_id: str, slot_id: str, request: Request):
        try:
            return await state(request).engine.book(watch_id, slot_id)
        except AuthenticationRequired as exc:
            state(request).engine.authentication_lost(str(exc))
            raise

    @app.get("/api/bookings", dependencies=[Depends(authenticated)])
    async def bookings(request: Request):
        engine = state(request).engine
        return [engine.booking_output(row["id"]) for row in state(request).db.all("SELECT id FROM bookings ORDER BY created_at DESC LIMIT 1000")]

    @app.post("/api/bookings/{booking_id}/verify", dependencies=[Depends(authenticated)])
    async def verify_booking(booking_id: str, request: Request):
        try:
            return await state(request).engine.verify_booking(booking_id)
        except AuthenticationRequired as exc:
            state(request).engine.authentication_lost(str(exc))
            raise

    @app.post("/api/bookings/{booking_id}/resolve", dependencies=[Depends(authenticated)])
    async def resolve_booking(booking_id: str, data: ResolveInput, request: Request):
        return await state(request).engine.resolve_booking(booking_id)

    @app.get("/api/bookings/{booking_id}/calendar.ics", dependencies=[Depends(authenticated)])
    async def calendar(booking_id: str, request: Request):
        booking = state(request).engine.booking_output(booking_id)
        if booking["status"] != "confirmed":
            raise StateConflict("Kalendarz można pobrać dla potwierdzonej wizyty.")
        body = render_calendar([booking_to_event(booking, demo=settings.demo, include_doctor=True, reminder_minutes=0)])
        return Response(body, media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="wizyta-{booking_id}.ics"'})

    def confirmed_feed_events(request: Request, *, include_doctor: bool, reminder_minutes: int) -> list[dict]:
        cutoff = utcnow() - timedelta(days=90)
        events = []
        for row in state(request).db.all("SELECT id FROM bookings WHERE status='confirmed' ORDER BY created_at DESC LIMIT 1000"):
            booking = state(request).engine.booking_output(row["id"])
            if not booking.get("starts_at") or parse_instant(booking["starts_at"]) < cutoff:
                continue
            events.append(booking_to_event(booking, demo=settings.demo, include_doctor=include_doctor, reminder_minutes=reminder_minutes))
        return sorted(events, key=lambda item: item["start"])

    @app.get("/calendar/{filename}")
    async def calendar_feed(filename: str, request: Request):
        token = filename[:-4] if filename.endswith(".ics") else ""
        row = feed_matches(state(request).db, token)
        if not row:
            raise HTTPException(404, "Nie znaleziono kalendarza.")
        events = confirmed_feed_events(request, include_doctor=bool(row["include_doctor"]), reminder_minutes=row["reminder_minutes"])
        body = render_calendar(events)
        return Response(body, media_type="text/calendar; charset=utf-8",
                        headers={"Content-Disposition": 'inline; filename="wizyty.ics"', "Cache-Control": "private, max-age=300"})

    @app.get("/api/update", dependencies=[Depends(authenticated)])
    async def get_update(request: Request):
        return await sync_update(request.app, max_age=timedelta(hours=1))

    @app.post("/api/update/check", dependencies=[Depends(authenticated)])
    async def check_update(request: Request):
        return await sync_update(request.app, force=True)

    @app.put("/api/update", dependencies=[Depends(authenticated)])
    async def put_update(data: UpdatePreference, request: Request):
        set_auto(state(request).db, data.auto)
        return await sync_update(request.app, max_age=timedelta(hours=1))

    @app.get("/api/settings/calendar", dependencies=[Depends(authenticated)])
    async def get_calendar_settings(request: Request):
        return load_calendar(state(request).db, state(request).vault, settings.app_url)

    @app.put("/api/settings/calendar", dependencies=[Depends(authenticated)])
    async def put_calendar_settings(data: CalendarSettingsInput, request: Request):
        result = save_calendar(state(request).db, state(request).vault, settings.app_url, enabled=data.enabled,
                               reminder_minutes=data.reminder_minutes, include_doctor=data.include_doctor)
        state(request).db.event("calendar_settings", "Zapisano ustawienia kalendarza.", "success")
        return result

    @app.post("/api/settings/calendar/rotate", dependencies=[Depends(authenticated)])
    async def rotate_calendar_feed(request: Request):
        result = rotate_calendar(state(request).db, state(request).vault, settings.app_url)
        state(request).db.event("calendar_rotated", "Unieważniono poprzedni adres kalendarza i wygenerowano nowy.", "warning")
        return result

    @app.get("/api/settings/auth", dependencies=[Depends(authenticated)])
    async def get_auth_settings(request: Request, session=Depends(authenticated)):
        return sso.public_auth(state(request).db, settings.app_url, auth_method=session.get("auth_method") or "password")

    @app.put("/api/settings/auth", dependencies=[Depends(authenticated)])
    async def put_auth_settings(data: AuthSettingsInput, request: Request, session=Depends(authenticated)):
        try:
            result = sso.apply_auth_settings(state(request).db, state(request).vault, data, settings.app_url,
                                             session_method=session.get("auth_method") or "password")
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        state(request).db.event("auth_settings", "Zapisano ustawienia logowania do panelu.", "success")
        return result

    @app.post("/api/settings/auth/oidc/test", dependencies=[Depends(authenticated)])
    async def test_oidc(data: OidcTestInput, request: Request):
        check_limits(request, ["oidc-test"])
        config, _encrypted = sso.load_auth(state(request).db)
        issuer = data.issuer.strip() or config["oidc"]["issuer"]
        if not issuer:
            raise HTTPException(422, "Podaj adres wystawcy OIDC.")
        try:
            issuer = sso.normalize_issuer(issuer)
            async with sso.http_client() as client:
                document = await sso.discover(issuer, client)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except sso.SsoError as exc:
            state(request).auth.failure("oidc-test")
            raise HTTPException(502, exc.message) from exc
        state(request).auth.clear_failure("oidc-test")
        return {"issuer": document["issuer"], "authorization_endpoint": document["authorization_endpoint"],
                "token_endpoint": document["token_endpoint"]}

    async def begin_oidc(request: Request, *, purpose: str, user_id: int | None) -> RedirectResponse:
        db = state(request).db
        config, _encrypted = sso.load_auth(db)
        oidc = config["oidc"]
        if not oidc["enabled"] or not oidc["issuer"] or not oidc["client_id"]:
            return sso_error("disabled")
        keys = auth_keys(request, "sso")
        try:
            check_limits(request, keys)
        except HTTPException:
            return sso_error("invalid")
        try:
            async with sso.http_client() as client:
                document = await sso.discover(oidc["issuer"], client)
        except sso.SsoError:
            return sso_error("invalid")
        state_value, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier, challenge = sso.pkce_pair()
        db.execute("DELETE FROM oidc_states WHERE expires_at<=?", (iso(),))
        db.execute("INSERT INTO oidc_states(state_hash,nonce,code_verifier,purpose,user_id,expires_at,created_at) VALUES(?,?,?,?,?,?,?)",
                   (token_hash(state_value), nonce, verifier, purpose, user_id, iso(utcnow() + timedelta(minutes=10)), iso()))
        query = urlencode({"response_type": "code", "client_id": oidc["client_id"],
                           "redirect_uri": settings.app_url + "/api/auth/oidc/callback", "scope": oidc["scopes"],
                           "state": state_value, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256"})
        endpoint = document["authorization_endpoint"]
        location = endpoint + ("&" if "?" in endpoint else "?") + query
        response = RedirectResponse(location, status_code=303)
        response.set_cookie(oidc_cookie, state_value, max_age=600, httponly=True, secure=settings.cookie_secure,
                            samesite="lax", path="/api/auth/oidc")
        return response

    @app.get("/api/auth/oidc/start")
    async def oidc_start(request: Request):
        return await begin_oidc(request, purpose="login", user_id=None)

    @app.get("/api/auth/oidc/link")
    async def oidc_link(request: Request):
        session = state(request).auth.session(request.cookies.get(cookie_name))
        if not session:
            return sso_error("login_required")
        return await begin_oidc(request, purpose="link", user_id=session["user_id"])

    @app.get("/api/auth/oidc/callback")
    async def oidc_callback(request: Request):
        db, auth = state(request).db, state(request).auth
        keys = auth_keys(request, "sso")
        if request.query_params.get("error"):
            return sso_error("denied")
        cookie_state = request.cookies.get(oidc_cookie, "")
        query_state = request.query_params.get("state", "")
        code = request.query_params.get("code", "")
        if not code or not sso.safe_equal(cookie_state, query_state):
            for key in keys:
                auth.failure(key)
            return sso_error("invalid")
        with db.session(write=True) as con:
            row = con.execute("SELECT * FROM oidc_states WHERE state_hash=?", (token_hash(query_state),)).fetchone()
            con.execute("DELETE FROM oidc_states WHERE state_hash=?", (token_hash(query_state),))
            saved = dict(row) if row else None
        if not saved or saved["expires_at"] <= iso():
            return sso_error("invalid")
        config, encrypted = sso.load_auth(db)
        oidc = config["oidc"]
        try:
            async with sso.http_client() as client:
                document = await sso.discover(oidc["issuer"], client)
                tokens = await sso.exchange_code(client, document["token_endpoint"], code=code,
                                                 redirect_uri=settings.app_url + "/api/auth/oidc/callback",
                                                 client_id=oidc["client_id"],
                                                 client_secret_value=sso.client_secret(state(request).vault, encrypted),
                                                 code_verifier=saved["code_verifier"])
                keys_doc = await sso.fetch_jwks(document["jwks_uri"], client)
                try:
                    payload = sso.verify_id_token(tokens["id_token"], keys_doc, issuer=oidc["issuer"],
                                                  audience=oidc["client_id"], nonce=saved["nonce"])
                except sso.SsoError:
                    keys_doc = await sso.fetch_jwks(document["jwks_uri"], client, refresh=True)
                    payload = sso.verify_id_token(tokens["id_token"], keys_doc, issuer=oidc["issuer"],
                                                  audience=oidc["client_id"], nonce=saved["nonce"])
            sso.require_group(payload, oidc["required_group"])
        except sso.SsoError as exc:
            for key in keys:
                auth.failure(key)
            db.event("sso_failed", "Logowanie SSO nie powiodło się.", "warning")
            return sso_error(exc.code)
        for key in keys:
            auth.clear_failure(key)
        subject, email = payload["sub"], sso.email_of(payload)
        if saved["purpose"] == "link":
            db.execute(
                "INSERT INTO user_identities(issuer,subject,user_id,email,linked_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(issuer,subject) DO UPDATE SET user_id=excluded.user_id, email=excluded.email, linked_at=excluded.linked_at",
                (oidc["issuer"], subject, 1, email, iso()),
            )
            db.event("sso_linked", "Połączono konto SSO z właścicielem panelu.", "success")
            token, _csrf = auth.new_session(1, "oidc")
            return sso_done("/?sso=linked#settings", token)
        identity = db.one("SELECT user_id FROM user_identities WHERE issuer=? AND subject=?", (oidc["issuer"], subject))
        if not identity or identity["user_id"] != 1:
            db.event("sso_rejected", "Odrzucono logowanie SSO niepołączonego konta.", "warning")
            return sso_error("not_linked")
        user = db.one("SELECT username FROM users WHERE id=1")
        token, _csrf = auth.new_session(1, "oidc")
        db.event("sso_login", "Zalogowano przez SSO.", "success")
        return sso_done("/", token) if user else sso_error("invalid")

    @app.post("/api/auth/oidc/unlink", dependencies=[Depends(authenticated)])
    async def oidc_unlink(request: Request):
        config, _encrypted = sso.load_auth(state(request).db)
        if not config["password_login"] and not config["header_auth"]["enabled"]:
            raise HTTPException(409, "Najpierw włącz logowanie hasłem albo forward-auth. Inaczej utracisz dostęp do panelu.")
        state(request).db.execute("DELETE FROM user_identities WHERE user_id=1")
        state(request).db.event("sso_unlinked", "Odłączono konta SSO od panelu.", "warning")
        return {"ok": True}

    @app.get("/api/events", dependencies=[Depends(authenticated)])
    async def events(request: Request, limit: int = 100):
        return state(request).db.all("SELECT * FROM events ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),))

    @app.get("/api/dashboard", dependencies=[Depends(authenticated)])
    async def dashboard(request: Request):
        db, engine = state(request).db, state(request).engine
        stats = {"active": db.one("SELECT COUNT(*) AS n FROM watches WHERE status='active'")["n"],
                 "booked": db.one("SELECT COUNT(*) AS n FROM bookings WHERE status='confirmed'")["n"],
                 "found": db.one("SELECT COUNT(*) AS n FROM slots JOIN watches ON watches.id=slots.watch_id WHERE slots.available=1 AND watches.status IN ('active','paused')")["n"],
                 "attention": db.one("SELECT COUNT(*) AS n FROM watches WHERE status IN ('verification_required','needs_auth','error')")["n"]}
        bookings = [engine.booking_output(row["id"]) for row in db.all("SELECT id FROM bookings WHERE status='confirmed' ORDER BY created_at DESC LIMIT 1000")]
        upcoming = sorted((item for item in bookings if parse_instant(item["starts_at"]) > utcnow()), key=lambda item: item["starts_at"])
        return {"stats": stats, "connection": engine.connection(),
                "worker": {"running": engine.running, "last_tick": db.runtime_get("last_tick"),
                           "interval_seconds": settings.min_poll_seconds, "default_poll_seconds": settings.poll_seconds, "next_scan_at": db.runtime_get("next_scan_at"),
                           "cooldown_until": db.runtime_get("provider_cooldown"), "booking_blocked": engine.blocked_booking()},
                "recent_events": db.all("SELECT * FROM events ORDER BY id DESC LIMIT 12"),
                "upcoming_bookings": upcoming[:6], "demo": settings.demo}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html", media_type="text/html")

    service_worker = render_service_worker()

    @app.get("/sw.js", include_in_schema=False)
    async def sw():
        # Root scope lets the worker serve the offline shell for "/"; it never handles /api/.
        return Response(service_worker, media_type="text/javascript; charset=utf-8",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

    return app


app = create_app()
