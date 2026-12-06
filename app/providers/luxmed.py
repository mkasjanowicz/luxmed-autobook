"""Unofficial LUX MED adapter, adapted from MIT-licensed upstream projects.

Protocol provenance and limitations: docs/LUXMED_API.md and THIRD_PARTY_NOTICES.md.
No request/response body, cookies or token is logged. A confirmation write is never
retried automatically, even after a timeout or a malformed success response.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
import time
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from .base import (
    AuthSession, AuthenticationRequired, BookingPolicyRejected, BookingResult, BookingUncertain,
    MFARequired, ProviderError, RateLimited, RemoteAppointment, SchemaChanged,
    Slot, SlotUnavailable,
)

ORIGIN = "https://portalpacjenta.luxmed.pl"
PORTAL = f"{ORIGIN}/PatientPortal"
MOBILE = f"{ORIGIN}/PatientPortalMobileAPI/api"
WARSAW = ZoneInfo("Europe/Warsaw")
COMMON_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
    "User-Agent": "LuxMed-AutoBook/0.1 (self-hosted; unofficial)",
}
# These protocol headers follow dyrkin/luxmed-bot's actual mobile API adapter.
MOBILE_HEADERS = {
    "X-Api-Client-Identifier": "Android",
    "Custom-User-Agent": "Patient Portal; 5.8.0; 12345678-54b1-4c07-ba09-a3db8daea24b; Android; 33; Samsung Galaxy S23",
}


def _dt(value: Any) -> datetime:
    if not isinstance(value, str) or not value:
        raise SchemaChanged("LUX MED zwrócił termin bez prawidłowej daty.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise SchemaChanged("LUX MED zmienił format daty terminu.") from None
    if parsed.tzinfo is None:
        a, b = parsed.replace(tzinfo=WARSAW, fold=0), parsed.replace(tzinfo=WARSAW, fold=1)
        if a.utcoffset() != b.utcoffset():
            raise SchemaChanged("Data LUX MED jest niejednoznaczna podczas zmiany czasu.")
        parsed = a
    return parsed.astimezone(WARSAW)


def _id(value: Any) -> str:
    if not isinstance(value, (str, int)) or isinstance(value, bool) or not str(value).strip():
        raise SchemaChanged("W odpowiedzi LUX MED brakuje identyfikatora.")
    return str(value)


def _number(value: Any) -> int:
    if isinstance(value, bool):
        raise SchemaChanged("Nieprawidłowy identyfikator LUX MED.")
    try:
        result = int(str(value))
    except (ValueError, TypeError):
        raise SchemaChanged("Nieprawidłowy identyfikator LUX MED.") from None
    if result < 0:
        raise SchemaChanged("Nieprawidłowy identyfikator LUX MED.")
    return result


def _money(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        return None
    return result if result.is_finite() and result >= 0 else None


def _coordinates(row: dict[str, Any]) -> dict[str, float]:
    lat, lng = row.get("latitude"), row.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lng, (int, float)) and not isinstance(lat, bool) and not isinstance(lng, bool) \
            and -90 <= lat <= 90 and -180 <= lng <= 180 and (lat, lng) != (0, 0):
        return {"latitude": float(lat), "longitude": float(lng)}
    return {}


def _mode(name: str, telemedicine: Any = None) -> str:
    # Stationary exams such as "Wideodermatoskopia" contain "wideo" in their names.
    if telemedicine is False:
        return "in_person"
    label = name.casefold()
    if re.search(r"\b(wideo|video)\b|wideokonsultac|videokonsultac", label):
        return "video"
    if any(term in label for term in ("telefon", "telephone", "teleporad", "phone consultation")):
        return "phone"
    # isTelemedicine alone does not distinguish phone from a video consultation.
    return "unknown"


def _doctor_name(doctor: dict[str, Any]) -> str:
    return " ".join(str(doctor.get(k) or "").strip() for k in ("academicTitle", "firstName", "lastName")).strip()


def _jwt_info(token: str) -> dict[str, Any]:
    """Display/expiration hints only. Remote validation is still mandatory."""
    try:
        segment = token.split(".")[1]
        payload = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
        return payload if isinstance(payload, dict) else {}
    except (ValueError, IndexError, UnicodeDecodeError):
        return {}


def _expires(token: str, seconds: Any = None) -> str | None:
    candidates: list[datetime] = []
    info = _jwt_info(token)
    try:
        if info.get("exp"):
            candidates.append(datetime.fromtimestamp(float(info["exp"]), UTC))
        if seconds is not None:
            candidates.append(datetime.now(UTC) + timedelta(seconds=max(0, int(seconds))))
    except (ValueError, TypeError, OverflowError):
        pass
    return min(candidates).isoformat() if candidates else None


def _mfa(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    for k, v in payload.items():
        key = k.replace("_", "").casefold()
        if key in {"mfarequired", "requiresmfa", "requirestwofactorauthentication", "requires2fa", "requiresotp"} and v:
            return True
        if key in {"mfatoken", "mfachallenge", "challengeid", "otptoken"} and v:
            return True
        if key in {"error", "code", "errorcode", "errordescription", "message"} and isinstance(v, str):
            if any(s in v.casefold() for s in ("mfa", "two.factor", "two-factor", "dwuskładnik", "dwuetap", "otp_required")):
                return True
    return False


class LuxmedProvider:
    def __init__(self, client: httpx.AsyncClient | None = None, *, login_method: str = "mobile",
                 min_request_interval_seconds: float = 1.0):
        if login_method not in {"mobile", "web"}:
            raise ValueError("login_method must be mobile or web")
        self.client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=False,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
        )
        self._owns_client = client is None
        self.login_method = login_method
        self._cache: dict[str, tuple[float, Any]] = {}
        self.min_request_interval_seconds = max(0.0, float(min_request_interval_seconds))
        self._pacing_lock = asyncio.Lock()
        self._last_request_started = 0.0

    async def close(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    async def _request(self, method: str, url: str, session: AuthSession | None = None,
                       *, mobile: bool = False, bootstrap: bool = False,
                       confirm: bool = False, accept_redirect: bool = False,
                       headers: dict[str, str] | None = None, **kwargs: Any) -> httpx.Response:
        if not url.startswith(ORIGIN + "/"):
            raise ValueError("Only the fixed LUX MED origin is allowed")
        request_headers = dict(COMMON_HEADERS)
        request_headers["Custom-User-Agent"] = MOBILE_HEADERS["Custom-User-Agent"]
        if mobile or bootstrap:
            request_headers.update(MOBILE_HEADERS)
        if mobile:
            request_headers["User-Agent"] = "okhttp/4.9.0"
        if session:
            if mobile or bootstrap:
                old_token = session.metadata.get("mobile_access_token")
                if not old_token:
                    raise AuthenticationRequired(
                        "Do synchronizacji wizyt potrzebna jest pełna sesja LUX MED. Połącz konto loginem i hasłem albo zaimportuj również token API mobilnego."
                    )
                request_headers["Authorization"] = str(old_token) if bootstrap else f"Bearer {old_token}"
            else:
                request_headers["authorization-token"] = f"Bearer {session.access_token}"
            if bootstrap:
                request_headers["X-Requested-With"] = "pl.luxmed.pp"
        if headers:
            request_headers.update(headers)
        # Do not let httpx's shared cookie jar leak one user's cookies into another
        # user's request. Session storage is owned by the application.
        request = self.client.build_request(method, url, headers=request_headers, **kwargs)
        request.headers.pop("Cookie", None)
        cookies = (session.metadata.get("cookies", {}) if session else {})
        if isinstance(cookies, dict) and cookies:
            safe = {str(k): str(v) for k, v in cookies.items()
                    if re.fullmatch(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+", str(k))
                    and not any(c in str(v) for c in "\r\n;")}
            if safe:
                request.headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in safe.items())
        async with self._pacing_lock:
            delay = self.min_request_interval_seconds - (time.monotonic() - self._last_request_started)
            if delay > 0:
                await asyncio.sleep(delay)
            self._last_request_started = time.monotonic()
        try:
            response = await self.client.send(request, follow_redirects=False)
        except httpx.TransportError:
            if confirm:
                raise BookingUncertain("Brak odpowiedzi po zatwierdzeniu wizyty. Sprawdź rezerwacje przed ponowną próbą.") from None
            raise ProviderError("Nie udało się połączyć z LUX MED. Spróbujemy ponownie po przerwie.") from None
        if session:
            saved = dict(session.metadata.get("cookies", {}))
            saved.update({c.name: c.value for c in response.cookies.jar})
            session.metadata["cookies"] = saved
        payload = None
        try:
            payload = response.json()
        except ValueError:
            pass
        if _mfa(payload):
            if confirm:
                raise BookingUncertain("LUX MED zażądał ponownego uwierzytelnienia podczas zatwierdzania. Sprawdź historię rezerwacji.")
            raise MFARequired("LUX MED wymaga dodatkowego uwierzytelnienia. Zaloguj się w oficjalnym Portalu Pacjenta i zaimportuj własną sesję; nie wyłączaj MFA.")
        if response.status_code == 429:
            retry = 900
            raw = response.headers.get("Retry-After", "")
            try:
                retry = int(raw)
            except ValueError:
                try:
                    retry = int((parsedate_to_datetime(raw) - datetime.now(UTC)).total_seconds())
                except (ValueError, TypeError):
                    pass
            if confirm:
                raise BookingUncertain("LUX MED ograniczył zapytania w trakcie zatwierdzania. Zweryfikuj, czy rezerwacja powstała.", retry_after=retry)
            raise RateLimited(retry_after=retry)
        if response.status_code in {401, 403}:
            if confirm:
                raise BookingUncertain("Sesja wygasła podczas zatwierdzania. Sprawdź, czy rezerwacja powstała.")
            raise AuthenticationRequired("Sesja LUX MED wygasła lub wymaga ponownego uwierzytelnienia.")
        if 300 <= response.status_code < 400:
            location = response.headers.get("Location", "").casefold()
            if accept_redirect and not any(k in location for k in ("logon", "login", "universallink", "mfa")):
                return response
            if confirm:
                raise BookingUncertain("Przekierowanie podczas zatwierdzania. Zweryfikuj rezerwacje przed ponowną próbą.")
            raise AuthenticationRequired("LUX MED przekierował do logowania. Połącz konto ponownie.")
        if response.status_code >= 500:
            if confirm:
                raise BookingUncertain("Błąd LUX MED po wysłaniu potwierdzenia. Zweryfikuj rezerwacje przed ponowną próbą.")
            raise ProviderError("LUX MED jest chwilowo niedostępny.")
        if response.status_code in {400, 409, 422}:
            if "/token" in url or "/LogIn" in url:
                raise AuthenticationRequired("LUX MED odrzucił logowanie. Sprawdź dane i wymagane potwierdzenia w Portalu Pacjenta.")
            if "/reservation/" in url:
                raise SlotUnavailable("Nie można zarezerwować terminu. Mógł zostać zajęty lub wymaga dodatkowej zgody w LUX MED.")
        if response.status_code >= 400:
            if confirm:
                raise BookingUncertain("Nieoczekiwany błąd podczas zatwierdzania. Zweryfikuj rezerwacje.")
            raise ProviderError(f"LUX MED zwrócił błąd HTTP {response.status_code}.")
        return response

    @staticmethod
    def _json(response: httpx.Response, *, confirm: bool = False) -> Any:
        try:
            return response.json()
        except ValueError:
            if confirm:
                raise BookingUncertain("Odpowiedź potwierdzająca wizytę ma nieznany format. Sprawdź rezerwacje.") from None
            raise SchemaChanged("LUX MED zwrócił nieoczekiwany format odpowiedzi.") from None

    async def login(self, username: str, password: str) -> AuthSession:
        if self.login_method == "web":
            return await self.login_web(username, password)
        client_id = str(uuid.uuid4())
        response = await self._request("POST", f"{MOBILE}/token", mobile=True, data={
            "client_id": client_id, "grant_type": "password", "username": username, "password": password,
        })
        data = self._json(response)
        if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
            raise AuthenticationRequired("LUX MED nie zwrócił tokenu logowania. Dokończ logowanie w Portalu Pacjenta.")
        session = AuthSession(access_token="", refresh_token=data.get("refresh_token"), metadata={
            "mobile_access_token": data["access_token"], "client_id": client_id,
            "cookies": {c.name: c.value for c in response.cookies.jar}, "auth_method": "mobile",
        })
        await self._bootstrap(session)
        session.expires_at = _expires(session.access_token, data.get("expires_in"))
        return await self.validate_session(session)

    async def login_web(self, username: str, password: str) -> AuthSession:
        response = await self._request("POST", f"{PORTAL}/Account/LogIn", json={"login": username, "password": password})
        data = self._json(response)
        if not isinstance(data, dict) or not isinstance(data.get("token"), str):
            raise AuthenticationRequired("LUX MED nie zwrócił tokenu logowania. Możliwe jest wymagane MFA; sprawdź Portal Pacjenta.")
        session = AuthSession(access_token=data["token"], expires_at=_expires(data["token"]), metadata={
            "cookies": {c.name: c.value for c in response.cookies.jar}, "auth_method": "web",
        })
        return await self.validate_session(session)

    async def _bootstrap(self, session: AuthSession) -> None:
        # Never mistake an expired JWT cookie left from a prior session for the
        # newly issued token after refresh.
        session.metadata.setdefault("cookies", {}).pop("Authorization-Token", None)
        first = await self._request("GET", f"{PORTAL}/Account/LogInToApp", session, bootstrap=True,
                                    accept_redirect=True, params={"app": "search", "client": "3", "lang": "pl"})
        session.metadata.setdefault("cookies", {})["GlobalLang"] = "pl"
        second = await self._request("GET", f"{PORTAL}/NewPortal/Page/Reservation", session,
                                     bootstrap=True, accept_redirect=True)
        token = session.metadata.get("cookies", {}).get("Authorization-Token")
        for response in (second, first):
            token = token or response.headers.get("authorization-token")
            if not token:
                for pattern in (
                    r'"[Aa]uthorization[_-]?[Tt]oken"\s*:\s*"([^"\r\n]+)"',
                    r'"(?:access_token|token)"\s*:\s*"([^"\r\n]+)"',
                    r"['\"]Authorization['\"]\s*,\s*['\"]([^'\"\r\n]+)['\"]",
                ):
                    found = re.search(pattern, response.text)
                    if found:
                        token = found.group(1)
                        break
        if not isinstance(token, str) or not token:
            raise AuthenticationRequired("Nie udało się uzyskać sesji Portalu Pacjenta. Wymagane może być dodatkowe uwierzytelnienie.")
        session.access_token = token.removeprefix("Bearer ").removeprefix("bearer ")

    async def refresh(self, session: AuthSession) -> AuthSession:
        if not session.refresh_token or not session.metadata.get("client_id"):
            raise AuthenticationRequired("Sesja wymaga ponownego zalogowania do LUX MED.")
        response = await self._request("POST", f"{MOBILE}/token", mobile=True, data={
            "client_id": str(session.metadata["client_id"]), "grant_type": "refresh_token",
            "refresh_token": session.refresh_token,
        })
        data = self._json(response)
        if not isinstance(data, dict) or not isinstance(data.get("access_token"), str):
            raise AuthenticationRequired("Nie udało się odświeżyć sesji LUX MED. Połącz konto ponownie.")
        session.metadata["mobile_access_token"] = data["access_token"]
        session.metadata.setdefault("cookies", {}).update({c.name: c.value for c in response.cookies.jar})
        session.refresh_token = data.get("refresh_token") or session.refresh_token
        await self._bootstrap(session)
        session.expires_at = _expires(session.access_token, data.get("expires_in"))
        return await self.validate_session(session)

    async def validate_session(self, session: AuthSession) -> AuthSession:
        if session.metadata.get("mobile_access_token") and not session.metadata.get("auth_method"):
            # Bind an imported mobile token to the portal session it actually
            # produces. A user must not accidentally combine two patients' tokens.
            session.metadata["cookies"] = {}
            await self._bootstrap(session)
            session.metadata["auth_method"] = "mobile_import"
        session.access_token = session.access_token.removeprefix("Bearer ").removeprefix("bearer ").strip()
        if not session.access_token or any(c in session.access_token for c in "\r\n"):
            raise AuthenticationRequired("Brak prawidłowego tokenu LUX MED.")
        await self._services(session, force=True)
        claims = _jwt_info(session.access_token)
        subject = (claims.get("patientId") or claims.get("sub") or claims.get("userId")
                   or claims.get("nameid") or claims.get("unique_name")
                   or claims.get("http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier"))
        session.patient_id = str(subject) if isinstance(subject, (str, int)) and not isinstance(subject, bool) else None
        session.metadata["patient_id_source"] = "validated_portal_token_claim" if session.patient_id else "unavailable"
        session.expires_at = session.expires_at or _expires(session.access_token)
        return session

    def _cache_key(self, session: AuthSession, section: str) -> str:
        return hashlib.sha256(session.access_token.encode()).hexdigest() + ":" + section

    async def _services(self, session: AuthSession, force: bool = False) -> list[dict[str, Any]]:
        key = self._cache_key(session, "services")
        item = self._cache.get(key)
        if item and item[0] > time.monotonic() and not force:
            return item[1]
        response = await self._request("GET", f"{PORTAL}/NewPortal/Dictionary/serviceVariantsGroups", session)
        tree = self._json(response)
        if not isinstance(tree, list):
            raise SchemaChanged("LUX MED zmienił format katalogu usług.")
        services: dict[str, dict[str, Any]] = {}
        def visit(nodes: list[Any], group: str = "") -> None:
            for node in nodes:
                if not isinstance(node, dict):
                    raise SchemaChanged("Nieprawidłowy katalog usług LUX MED.")
                children = node.get("children", [])
                if not isinstance(children, list):
                    raise SchemaChanged("Nieprawidłowy katalog usług LUX MED.")
                if children:
                    visit(children, str(node.get("name", group)))
                elif node.get("actionCode"):
                    continue  # Special workflows (home visits/NFZ) are not ordinary bookings.
                elif node.get("type", 0) == 0:
                    sid = _id(node.get("id"))
                    name = str(node.get("name") or "")
                    services[sid] = {"id": sid, "name": name, "mode": _mode(name, node.get("isTelemedicine")),
                                     "category": group, "is_telemedicine": node.get("isTelemedicine")}
        visit(tree)
        result = sorted(services.values(), key=lambda row: row["name"].casefold())
        self._cache[key] = (time.monotonic() + 900, result)
        if len(self._cache) > 200:
            self._cache = {k: v for k, v in self._cache.items() if v[0] > time.monotonic()}
        return result

    async def catalogs(self, session: AuthSession, city_id: str | None = None,
                       service_id: str | None = None, mode: str | None = None) -> dict[str, Any]:
        key = self._cache_key(session, "cities")
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            cities = cached[1]
        else:
            response = await self._request("GET", f"{PORTAL}/NewPortal/Dictionary/cities", session)
            data = self._json(response)
            if not isinstance(data, list):
                raise SchemaChanged("LUX MED zmienił format katalogu miast.")
            cities = [{"id": _id(row.get("id")), "name": str(row.get("name", ""))}
                      for row in data if isinstance(row, dict)]
            self._cache[key] = (time.monotonic() + 3600, cities)
        services = await self._services(session)
        result = {"cities": cities, "services": [s for s in services if not mode or mode == "any" or s["mode"] == mode],
                  "facilities": [], "doctors": []}
        if city_id and service_id:
            response = await self._request("GET", f"{PORTAL}/NewPortal/Dictionary/facilitiesAndDoctors", session,
                                           params={"cityId": _number(city_id), "serviceVariantId": _number(service_id)})
            data = self._json(response)
            if not isinstance(data, dict) or not isinstance(data.get("facilities"), list) or not isinstance(data.get("doctors"), list):
                raise SchemaChanged("LUX MED zmienił format placówek i lekarzy.")
            result["facilities"] = [{"id": _id(r.get("id")), "name": str(r.get("name", "")), **_coordinates(r)}
                                    for r in data["facilities"]]
            result["doctors"] = [{"id": _id(r.get("id")), "name": _doctor_name(r),
                                   "facility_ids": [str(i) for i in r.get("facilityGroupIds", [])]}
                                  for r in data["doctors"]]
        return result

    async def search(self, session: AuthSession, criteria: dict[str, Any], date_from: str, date_to: str) -> list[Slot]:
        try:
            start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
        except ValueError:
            raise ProviderError("Nieprawidłowy zakres dat wyszukiwania.") from None
        if end < start or (end - start).days > 89:
            raise ProviderError("Zakres jednego wyszukiwania może obejmować najwyżej 90 dni.")
        service_id = str(criteria.get("service_id", ""))
        services = await self._services(session)
        service = next((s for s in services if s["id"] == service_id), None)
        if service is None:
            raise SchemaChanged("Wybrana usługa zniknęła z katalogu LUX MED. Wybierz ją ponownie.")
        wanted_mode = criteria.get("mode", "in_person")
        if service["mode"] not in {"in_person", "phone", "video"}:
            raise SchemaChanged("Nie można jednoznacznie ustalić formy wybranej usługi LUX MED.")
        if wanted_mode not in {service["mode"], "any"}:
            raise ProviderError("Wybrana usługa LUX MED nie odpowiada formie wizyty. Wybierz usługę z właściwego katalogu.")
        process_id = str(uuid.uuid4())
        params: dict[str, Any] = {
            "searchPlace.id": _number(criteria.get("city_id")), "searchPlace.type": 0,
            "serviceVariantId": _number(service_id), "languageId": _number(criteria.get("language_id", 10)),
            "searchDateFrom": start.isoformat(), "searchDateTo": end.isoformat(),
            "searchDatePreset": 0, "processId": process_id, "serviceVariantSource": 0,
            "nextSearch": "false", "searchByMedicalSpecialist": "false", "delocalized": "false",
        }
        facility_ids = [str(x) for x in criteria.get("facility_ids", [])]
        doctor_ids = [str(x) for x in criteria.get("doctor_ids", [])]
        if facility_ids:
            params["facilitiesIds"] = [_number(i) for i in facility_ids]
        if doctor_ids:
            params["doctorsIds"] = [_number(i) for i in doctor_ids]
        response = await self._request("GET", f"{PORTAL}/NewPortal/terms/index", session, params=params)
        body = self._json(response)
        if not isinstance(body, dict) or not isinstance(body.get("termsForService"), dict):
            raise SchemaChanged("LUX MED zmienił format wyników wyszukiwania.")
        grouped = body["termsForService"]
        if grouped.get("serviceVariantId") is not None and str(grouped["serviceVariantId"]) != service_id:
            raise SchemaChanged("LUX MED zwrócił terminy dla innej usługi niż zamówiona.")
        days = grouped.get("termsForDays")
        if not isinstance(days, list):
            raise SchemaChanged("Brakuje listy dni w wynikach LUX MED.")
        additional = grouped.get("additionalData", {})
        if not isinstance(additional, dict):
            raise SchemaChanged("Nieprawidłowe informacje o przygotowaniu do wizyty.")
        loaded: dict[str, list[Any]] = {}
        for day in days:
            if not isinstance(day, dict) or not isinstance(day.get("terms"), list):
                raise SchemaChanged("Nieprawidłowe terminy dzienne LUX MED.")
            loaded[_dt(day.get("day")).date().isoformat()] = day["terms"]
        # The portal often returns counters for later days instead of actual slots.
        # Load those days using the existing oneDayTerms endpoint, never mistake
        # a partial multi-day response for 'no appointments'.
        infos = grouped.get("termsInfoForDays", [])
        if not isinstance(infos, list):
            raise SchemaChanged("Nieprawidłowe liczniki terminów LUX MED.")
        for info in infos:
            if not isinstance(info, dict):
                raise SchemaChanged("Nieprawidłowe liczniki terminów LUX MED.")
            day_key = _dt(info.get("day")).date().isoformat()
            if day_key < date_from or day_key > date_to:
                continue
            counter = info.get("termsCounter") or {}
            count = _number(counter.get("termsNumber", 0))
            if count > len(loaded.get(day_key, [])):
                day_params = dict(params)
                day_params.update(searchDateFrom=day_key, searchDateTo=day_key, expectedTermsNumber=count)
                day_response = await self._request("GET", f"{PORTAL}/NewPortal/terms/oneDayTerms", session, params=day_params)
                day_body = self._json(day_response)
                single = day_body.get("termsForDay") if isinstance(day_body, dict) else None
                if not isinstance(single, dict) or not isinstance(single.get("terms"), list):
                    raise SchemaChanged("Nie udało się pobrać pełnej listy terminów dla dnia.")
                loaded[day_key] = single["terms"]
        slots: dict[str, Slot] = {}
        for terms in loaded.values():
            for term in terms:
                slot = self._slot(term, additional, service)
                local_date = _dt(slot.starts_at).date()
                if not start <= local_date <= end:
                    continue
                if facility_ids and slot.facility_id not in facility_ids:
                    continue
                if doctor_ids and slot.doctor_id not in doctor_ids:
                    continue
                if slot.mode != service["mode"]:
                    continue
                slots[slot.id] = slot
        return sorted(slots.values(), key=lambda slot: (_dt(slot.starts_at), slot.id))

    @staticmethod
    def _slot(term: Any, additional: dict[str, Any], service: dict[str, Any]) -> Slot:
        if not isinstance(term, dict) or not isinstance(term.get("doctor"), dict):
            raise SchemaChanged("Nieprawidłowy rekord terminu LUX MED.")
        if any(not isinstance(term.get(flag), bool) for flag in ("isAdditional", "isImpediment")):
            raise SchemaChanged("Brakuje wymaganych informacji o warunkach terminu LUX MED.")
        if not isinstance(additional.get("isPreparationRequired"), bool) or not isinstance(additional.get("preparationItems"), list):
            raise SchemaChanged("Brakuje jednoznacznych warunków przygotowania do wizyty.")
        doctor = term["doctor"]
        start, end = _dt(term.get("dateTimeFrom")), _dt(term.get("dateTimeTo"))
        if end <= start:
            raise SchemaChanged("LUX MED zwrócił nieprawidłowy czas trwania wizyty.")
        tele = term.get("isTelemedicine")
        mode = service["mode"]
        if tele is True and mode == "in_person" or tele is False and mode in {"phone", "video"}:
            mode = "unknown"
        elif not isinstance(tele, bool):
            raise SchemaChanged("Brakuje jednoznacznej formy wizyty w odpowiedzi LUX MED.")
        raw = {"term": term, "additional": additional, "service_mode": service["mode"]}
        identity = "|".join([_id(term.get("scheduleId")), _id(term.get("clinicId")),
                             _id(term.get("serviceId")), _id(doctor.get("id")), start.isoformat()])
        return Slot(
            id=hashlib.sha256(identity.encode()).hexdigest()[:32], starts_at=start.isoformat(), ends_at=end.isoformat(),
            service_id=str(service["id"]), service_name=service["name"],
            facility_id=_id(term.get("clinicGroupId")), facility_name=str(term.get("clinic") or "Teleporada"),
            doctor_id=_id(doctor.get("id")), doctor_name=_doctor_name(doctor), mode=mode,
            price=None, is_package=None, raw=raw,
        )

    async def book(self, session: AuthSession, slot: Slot, phone: str | None = None,
                   *, package_only: bool = True, max_price: str = "0.00") -> BookingResult:
        # The actual booking API has no phone-override field. It calls the phone
        # number held in the official patient's profile; never invent a payload.
        if phone and session.phone and re.sub(r"\D", "", phone) != re.sub(r"\D", "", session.phone):
            raise ProviderError("Teleporada korzysta z numeru zapisanego w LUX MED. Zmień numer w oficjalnym profilu pacjenta.")
        ceiling = Decimal("0") if package_only else _money(max_price)
        if ceiling is None:
            raise ProviderError("Nieprawidłowy limit ceny wizyty.")
        raw = slot.raw
        term, additional = raw.get("term"), raw.get("additional", {})
        if not isinstance(term, dict) or not isinstance(additional, dict):
            raise SchemaChanged("Brakuje danych potrzebnych do rezerwacji. Wyszukaj termin ponownie.")
        if slot.mode not in {"in_person", "phone", "video"}:
            raise ProviderError("Forma wizyty nie została jednoznacznie potwierdzona.")
        if term.get("isImpediment") or additional.get("isPreparationRequired"):
            raise BookingPolicyRejected("Ta wizyta wymaga zapoznania się z dodatkowymi warunkami w Portalu Pacjenta.")
        start, end = _dt(slot.starts_at), _dt(slot.ends_at)
        if start <= datetime.now(WARSAW):
            raise SlotUnavailable("Termin wizyty już minął.")
        doctor = term.get("doctor")
        if not isinstance(doctor, dict):
            raise SchemaChanged("Brakuje danych lekarza.")
        payload = {
            "date": start.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "doctor": doctor, "doctorId": _number(doctor.get("id")),
            "facilityId": _number(term.get("clinicId")), "roomId": _number(term.get("roomId")),
            "scheduleId": _number(term.get("scheduleId")), "serviceVariantId": _number(term.get("serviceId")),
            "timeFrom": start.strftime("%H:%M"), "timeTo": end.strftime("%H:%M"),
            "impedimentText": term.get("impedimentText") or "", "isAdditional": term.get("isAdditional") is True,
            "isImpediment": False, "isPreparationRequired": False,
            "isTelemedicine": term.get("isTelemedicine") is True,
            "preparationItems": additional.get("preparationItems", []),
            "eReferralId": None, "referralId": None, "referralTypeId": None, "parentReservationId": None,
        }
        token_response = await self._request("GET", f"{PORTAL}/security/getforgerytoken", session)
        token_payload = self._json(token_response)
        if not isinstance(token_payload, dict) or not isinstance(token_payload.get("token"), str):
            raise SchemaChanged("Nie udało się uzyskać tokenu zabezpieczającego rezerwację.")
        headers = {"xsrf-token": token_payload["token"]}
        lock_response = await self._request("POST", f"{PORTAL}/NewPortal/reservation/lockterm", session, headers=headers, json=payload)
        locked = self._json(lock_response)
        if not isinstance(locked, dict):
            raise SchemaChanged("Nieprawidłowa odpowiedź blokady terminu.")
        if locked.get("hasErrors") is True or locked.get("errors"):
            raise SlotUnavailable("LUX MED nie zablokował terminu. Mógł go zająć inny pacjent.")
        value = locked.get("value")
        if not isinstance(value, dict):
            raise SchemaChanged("Brakuje wyceny i identyfikatora blokady terminu.")
        reservation_id = _number(value.get("temporaryReservationId"))
        try:
            if locked.get("hasErrors") is not False or not isinstance(locked.get("hasWarnings"), bool):
                raise SchemaChanged("Niepełna odpowiedź blokady terminu. Nie potwierdzono wizyty.")
            if not isinstance(value.get("changeTermAvailable"), bool) or not isinstance(value.get("relatedVisits"), list):
                raise SchemaChanged("Niepełna informacja o kolidujących rezerwacjach.")
            if locked.get("hasWarnings") or locked.get("warnings") or value.get("askForReferral"):
                raise BookingPolicyRejected("Rezerwacja wymaga dodatkowej decyzji w Portalu Pacjenta.")
            if value.get("conflictedVisit") or value.get("changeTermAvailable") or value.get("relatedVisits"):
                raise BookingPolicyRejected("LUX MED wykrył istniejącą lub kolidującą wizytę. Nie zmieniono żadnej rezerwacji.")
            valuations = value.get("valuations")
            if not isinstance(valuations, list):
                raise SchemaChanged("Brakuje potwierdzonej ceny wizyty.")
            eligible = []
            for valuation in valuations:
                if not isinstance(valuation, dict):
                    continue
                price = _money(valuation.get("price"))
                if price is None or price > ceiling:
                    continue
                if valuation.get("isReferralRequired") is not False or valuation.get("requireReferralForPP") is not False:
                    continue
                if valuation.get("currency", "PLN") != "PLN":
                    continue
                eligible.append((price, valuation))
            if not eligible:
                raise BookingPolicyRejected("Brak wyceny zgodnej z limitem kosztu lub wizyta wymaga skierowania. Nic nie zarezerwowano.")
            price, valuation = min(eligible, key=lambda pair: pair[0])
        except ProviderError:
            await self._release(session, headers, reservation_id)
            raise
        confirm_payload = {key: payload[key] for key in ("date", "doctorId", "facilityId", "roomId", "scheduleId", "serviceVariantId", "timeFrom")}
        confirm_payload.update(temporaryReservationId=reservation_id, valuation=valuation)
        # Once this call starts, ambiguous outcomes must not trigger release/retry.
        response = await self._request("POST", f"{PORTAL}/NewPortal/reservation/confirm", session,
                                       headers=headers, json=confirm_payload, confirm=True)
        confirmed = self._json(response, confirm=True)
        if not isinstance(confirmed, dict):
            raise BookingUncertain("Nieznana odpowiedź po zatwierdzeniu. Zweryfikuj rezerwacje.")
        if confirmed.get("hasErrors") is True or confirmed.get("errors"):
            await self._release(session, headers, reservation_id)
            raise SlotUnavailable("LUX MED odrzucił potwierdzenie wizyty. Sprawdź warunki w Portalu Pacjenta.")
        if confirmed.get("hasErrors") is not False:
            raise BookingUncertain("Niepełna odpowiedź po zatwierdzeniu. Zweryfikuj rezerwacje.")
        info = confirmed.get("value")
        if not isinstance(info, dict):
            raise BookingUncertain("Brak identyfikatora po potwierdzeniu. Zweryfikuj rezerwacje przed kolejną próbą.")
        try:
            confirmed_id = _number(info.get("reservationId"))
            if confirmed_id <= 0:
                raise SchemaChanged("Nieprawidłowy identyfikator.")
        except SchemaChanged:
            raise BookingUncertain("Brak prawidłowego identyfikatora po potwierdzeniu. Zweryfikuj rezerwacje przed kolejną próbą.") from None
        return BookingResult(appointment_id=str(confirmed_id), price=format(price, ".2f"),
                             raw={"service_instance_id": info.get("serviceInstanceId"), "price": format(price, ".2f")})

    async def _release(self, session: AuthSession, headers: dict[str, str], reservation_id: int) -> None:
        try:
            await self._request("POST", f"{PORTAL}/NewPortal/reservation/releaseterm", session,
                                headers=headers, params={"reservationId": reservation_id}, json={})
        except RateLimited:
            # Respect a new account-wide cooldown even when a temporary hold
            # cannot be released. Never continue to the next candidate on 429.
            raise
        except ProviderError:
            # This releases only the short-lived unconfirmed hold. Failure cannot
            # cause a second reservation; it expires on the provider's side.
            pass

    async def appointments(self, session: AuthSession, *, date_from: str | None = None,
                           date_to: str | None = None) -> list[RemoteAppointment]:
        now = datetime.now(WARSAW)
        try:
            first_day = date.fromisoformat(date_from) if date_from else (now - timedelta(days=1)).date()
            last_day = date.fromisoformat(date_to) if date_to else (now + timedelta(days=365)).date()
        except ValueError:
            raise ProviderError("Nieprawidłowy zakres dat historii wizyt.") from None
        if last_day < first_day or (last_day - first_day).days > 366:
            raise ProviderError("Nieprawidłowy zakres dat historii wizyt.")
        start = datetime.combine(first_day, datetime.min.time(), tzinfo=WARSAW)
        end = datetime.combine(last_day + timedelta(days=1), datetime.min.time(), tzinfo=WARSAW) - timedelta(seconds=1)
        response = await self._request("GET", f"{MOBILE}/Events", session, mobile=True, params={
            "filter.filterDateFrom": start.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "filter.filterDateTo": end.strftime("%Y-%m-%dT%H:%M:%S%z"),
        })
        data = self._json(response)
        if not isinstance(data, dict) or not isinstance(data.get("Events"), list):
            raise SchemaChanged("LUX MED zmienił format listy zarezerwowanych wizyt.")
        if data.get("IsEndOfList") is False:
            raise SchemaChanged("LUX MED zwrócił niepełną listę wizyt. Automatyczna rezerwacja jest wstrzymana, aby uniknąć duplikatu.")
        result = []
        for event in data["Events"]:
            if not isinstance(event, dict):
                raise SchemaChanged("Nieprawidłowa pozycja historii wizyt LUX MED.")
            if event.get("Status") not in {"Reserved", "Confirmed"}:
                continue
            clinic, doctor = event.get("Clinic") or {}, event.get("Doctor") or {}
            title = str(event.get("Title") or "Wizyta")
            is_remote = event.get("EventType") == "Telemedicine"
            mode = _mode(title, is_remote)
            starts = _dt(event.get("Date")).isoformat()
            ends = _dt(event["DateTo"]).isoformat() if event.get("DateTo") else None
            result.append(RemoteAppointment(
                id=_id(event.get("EventId")), starts_at=starts, ends_at=ends,
                service_id=str(event.get("ServiceVariantId") or event.get("ServiceId") or ""), service_name=title,
                facility_id=str(clinic.get("Id") or ""), facility_name=str(clinic.get("Name") or ("Teleporada" if is_remote else "")),
                doctor_id=str(doctor.get("Id") or ""),
                doctor_name=" ".join(str(doctor.get(k) or "").strip() for k in ("Title", "Name", "Lastname")).strip(),
                mode=mode, raw={"event_type": event.get("EventType"), "clinic_id": clinic.get("Id")},
            ))
        return sorted(result, key=lambda item: _dt(item.starts_at))
