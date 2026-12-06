"""Configurable OIDC login and trusted-proxy header authentication.

Nothing here is tied to a particular product. Pocket ID, Authentik, Keycloak and
Tinyauth all work when the operator fills in the settings stored for this installation.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import time
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

import httpx
import jwt
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from app.db import Database, iso, json_dump
from app.models import AuthSettingsInput
from app.security import Vault

ALLOWED_ALGS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "PS384", "PS512"}
BLOCKED_HEADERS = {
    "authorization", "cookie", "host", "origin", "referer", "referrer", "content-type", "content-length",
    "x-requested-with", "x-csrf-token", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
    "x-real-ip", "forwarded", "connection", "upgrade",
}
PUBLIC_ERRORS = {"invalid", "denied", "not_linked", "disabled", "group", "login_required"}
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL = 3600


class SsoError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code if code in PUBLIC_ERRORS else "invalid"
        self.message = message


def clear_caches() -> None:
    _CACHE.clear()


@asynccontextmanager
async def http_client():
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0), follow_redirects=False) as client:
        yield client


def default_config() -> dict:
    return {
        "password_login": True,
        "oidc": {"enabled": False, "button_label": "Zaloguj przez SSO", "issuer": "", "client_id": "",
                 "scopes": "openid profile email", "required_group": ""},
        "header_auth": {"enabled": False, "header_name": "Remote-User", "trusted_proxies": [], "allowed_users": []},
    }


def _merge(saved: dict) -> dict:
    config = default_config()
    config["password_login"] = bool(saved.get("password_login", True))
    oidc = saved.get("oidc") if isinstance(saved.get("oidc"), dict) else {}
    header = saved.get("header_auth") if isinstance(saved.get("header_auth"), dict) else {}
    config["oidc"].update({key: oidc[key] for key in config["oidc"] if key in oidc})
    config["header_auth"].update({key: header[key] for key in config["header_auth"] if key in header})
    if not isinstance(config["header_auth"]["trusted_proxies"], list):
        config["header_auth"]["trusted_proxies"] = []
    if not isinstance(config["header_auth"]["allowed_users"], list):
        config["header_auth"]["allowed_users"] = []
    return config


def load_auth(db: Database) -> tuple[dict, str | None]:
    row = db.one("SELECT config_json, secret_enc FROM auth_settings WHERE id=1")
    if not row:
        return default_config(), None
    try:
        saved = json.loads(row["config_json"])
    except (TypeError, ValueError):
        saved = {}
    return _merge(saved if isinstance(saved, dict) else {}), row["secret_enc"]


def public_auth(db: Database, app_url: str, *, auth_method: str | None = None) -> dict:
    config, secret_enc = load_auth(db)
    identities = db.all("SELECT issuer, subject, email, linked_at FROM user_identities WHERE user_id=1 ORDER BY linked_at")
    return {
        "password_login": config["password_login"],
        "auth_method": auth_method or "password",
        "redirect_uri": app_url + "/api/auth/oidc/callback",
        "oidc": {**config["oidc"], "has_client_secret": bool(secret_enc)},
        "header_auth": config["header_auth"],
        "identities": identities,
    }


def normalize_issuer(value: str) -> str:
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower()
    local = host in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme not in {"https", "http"} or (parsed.scheme == "http" and not local) or not host:
        raise ValueError("Adres wystawcy musi używać HTTPS. Wyjątkiem jest localhost.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Adres wystawcy nie może zawierać hasła, parametrów ani fragmentu.")
    netloc = f"[{host}]" if ":" in host else host
    if parsed.port:
        netloc += f":{parsed.port}"
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{netloc}{path}"


def _normalize_proxy(value: str) -> str:
    try:
        network = ipaddress.ip_network(value.strip(), strict=False)
    except ValueError as exc:
        raise ValueError("Nieprawidłowy adres lub zakres proxy.") from exc
    if (network.version == 4 and network.prefixlen < 8) or (network.version == 6 and network.prefixlen < 16):
        raise ValueError("Zakres proxy jest zbyt szeroki. Podaj adres proxy albo węższą sieć.")
    return network.compressed


def _normalize_users(values: list[str]) -> list[str]:
    result, seen = [], set()
    for value in values:
        item = value.strip()
        if not item or len(item) > 80 or any(ord(char) < 32 for char in item):
            raise ValueError("Nieprawidłowa nazwa użytkownika na liście forward-auth.")
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _normalize_header(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,63}", name) or name.lower() in BLOCKED_HEADERS:
        raise ValueError("Nieprawidłowa nazwa nagłówka forward-auth.")
    return name


def _normalize_scopes(value: str, *, required: bool) -> str:
    parts = value.split()
    if any(not re.fullmatch(r"[A-Za-z0-9._:-]+", part) for part in parts):
        raise ValueError("Nieprawidłowy zakres OIDC.")
    if required and "openid" not in parts:
        raise ValueError("Zakres OIDC musi zawierać openid.")
    return " ".join(parts) or "openid"


def apply_auth_settings(db: Database, vault: Vault, data: AuthSettingsInput, app_url: str, *, session_method: str) -> dict:
    _config, secret_enc = load_auth(db)
    label = " ".join(data.oidc.button_label.split())
    if not label or any(ord(char) < 32 for char in label):
        raise ValueError("Podaj nazwę przycisku logowania.")
    issuer = normalize_issuer(data.oidc.issuer) if data.oidc.issuer else ""
    if data.oidc.enabled and not issuer:
        raise ValueError("Podaj adres wystawcy OIDC.")
    if data.oidc.enabled and (not data.oidc.client_id or any(char.isspace() for char in data.oidc.client_id)):
        raise ValueError("Podaj identyfikator klienta OIDC.")
    if data.oidc.required_group and any(ord(char) < 32 for char in data.oidc.required_group):
        raise ValueError("Nieprawidłowa wymagana grupa.")
    proxies = list(dict.fromkeys(_normalize_proxy(item) for item in data.header_auth.trusted_proxies))
    users = _normalize_users(data.header_auth.allowed_users)
    if data.header_auth.enabled and not proxies:
        raise ValueError("Podaj adres IP lub zakres CIDR zaufanego proxy.")
    if data.header_auth.enabled and not users:
        raise ValueError("Podaj co najmniej jedną nazwę użytkownika dopuszczoną przez forward-auth.")
    if not data.password_login and not (data.oidc.enabled or data.header_auth.enabled):
        raise ValueError("Najpierw włącz OIDC albo forward-auth. Inaczej utracisz dostęp do panelu.")
    if not data.password_login and session_method == "password":
        raise ValueError("Wyłączenie hasła wymaga bieżącej sesji SSO. Zaloguj się przez dostawcę albo proxy i spróbuj ponownie.")
    if data.oidc.clear_client_secret and not data.oidc.client_secret:
        secret_enc = None
    elif data.oidc.client_secret:
        secret_enc = vault.encrypt(data.oidc.client_secret)
    config = {
        "password_login": data.password_login,
        "oidc": {"enabled": data.oidc.enabled, "button_label": label, "issuer": issuer, "client_id": data.oidc.client_id,
                 "scopes": _normalize_scopes(data.oidc.scopes, required=data.oidc.enabled),
                 "required_group": data.oidc.required_group.strip()},
        "header_auth": {"enabled": data.header_auth.enabled, "header_name": _normalize_header(data.header_auth.header_name),
                        "trusted_proxies": proxies, "allowed_users": users},
    }
    db.execute(
        "INSERT INTO auth_settings(id,config_json,secret_enc,updated_at) VALUES(1,?,?,?) "
        "ON CONFLICT(id) DO UPDATE SET config_json=excluded.config_json, secret_enc=excluded.secret_enc, updated_at=excluded.updated_at",
        (json_dump(config), secret_enc, iso()),
    )
    return public_auth(db, app_url, auth_method=session_method)


def client_secret(vault: Vault, encrypted: str | None) -> str | None:
    if not encrypted:
        return None
    value = vault.decrypt(encrypted)
    if not isinstance(value, str) or not value:
        return None
    return value


def ip_allowed(host: str | None, networks: list[str]) -> bool:
    if not host:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    for item in networks:
        try:
            if address in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            continue
    return False


def header_username(headers: Any, config: dict, host: str | None) -> str | None:
    header = config["header_auth"]
    if not header["enabled"] or not ip_allowed(host, header["trusted_proxies"]):
        return None
    raw = headers.get(header["header_name"], "")
    value = raw.strip() if isinstance(raw, str) else ""
    if not value or len(value) > 80 or any(ord(char) < 32 for char in value):
        return None
    allowed = {item.casefold() for item in header["allowed_users"]}
    if value.casefold() not in allowed:
        return None
    return value


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def _same_host(issuer: str, url: str) -> None:
    base, target = urlparse(issuer), urlparse(url)
    if target.scheme != base.scheme or (target.hostname or "").lower() != (base.hostname or "").lower():
        raise SsoError("invalid", "Endpoint dostawcy wskazuje inny host niż adres wystawcy.")
    if target.username or target.password:
        raise SsoError("invalid", "Endpoint dostawcy zawiera dane logowania.")


def _cache_get(key: str) -> Any | None:
    item = _CACHE.get(key)
    if not item or item[0] < time.monotonic():
        _CACHE.pop(key, None)
        return None
    return item[1]


def _cache_set(key: str, value: Any) -> None:
    _CACHE[key] = (time.monotonic() + _CACHE_TTL, value)


async def discover(issuer: str, client: httpx.AsyncClient) -> dict:
    cached = _cache_get("discovery:" + issuer)
    if cached:
        return cached
    try:
        response = await client.get(issuer + "/.well-known/openid-configuration", headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise SsoError("invalid", "Nie można połączyć się z wystawcą OIDC.") from exc
    if response.status_code != 200 or len(response.content) > 100_000:
        raise SsoError("invalid", "Wystawca nie udostępnił konfiguracji OpenID.")
    try:
        document = response.json()
    except ValueError as exc:
        raise SsoError("invalid", "Konfiguracja OpenID nie jest poprawnym JSON.") from exc
    if not isinstance(document, dict) or str(document.get("issuer", "")).rstrip("/") != issuer:
        raise SsoError("invalid", "Pole issuer w konfiguracji nie zgadza się z ustawieniami.")
    for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not isinstance(document.get(key), str) or not document[key].startswith(("https://", "http://")):
            raise SsoError("invalid", "Konfiguracja OpenID jest niekompletna.")
    _same_host(issuer, document["authorization_endpoint"])
    _same_host(issuer, document["token_endpoint"])
    if urlparse(document["jwks_uri"]).scheme != "https" and urlparse(issuer).scheme == "https":
        raise SsoError("invalid", "Klucze JWKS muszą być pobierane przez HTTPS.")
    _cache_set("discovery:" + issuer, document)
    return document


async def fetch_jwks(uri: str, client: httpx.AsyncClient, *, refresh: bool = False) -> list[dict]:
    if refresh:
        _CACHE.pop("jwks:" + uri, None)
    cached = _cache_get("jwks:" + uri)
    if cached:
        return cached
    try:
        response = await client.get(uri, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise SsoError("invalid", "Nie można pobrać kluczy dostawcy.") from exc
    if response.status_code != 200 or len(response.content) > 200_000:
        raise SsoError("invalid", "Dostawca nie udostępnił kluczy JWKS.")
    try:
        keys = response.json().get("keys")
    except (ValueError, AttributeError) as exc:
        raise SsoError("invalid", "Nieprawidłowy dokument JWKS.") from exc
    if not isinstance(keys, list) or not keys:
        raise SsoError("invalid", "Dokument JWKS nie zawiera kluczy.")
    _cache_set("jwks:" + uri, keys)
    return keys


def _public_key(data: dict):
    raw = json.dumps(data)
    if data.get("kty") == "RSA":
        return RSAAlgorithm.from_jwk(raw)
    if data.get("kty") == "EC":
        return ECAlgorithm.from_jwk(raw)
    raise SsoError("invalid", "Nieobsługiwany typ klucza.")


def verify_id_token(token: str, keys: list[dict], *, issuer: str, audience: str, nonce: str) -> dict:
    if not isinstance(token, str) or token.count(".") != 2 or len(token) > 20000:
        raise SsoError("invalid", "Nieprawidłowy token tożsamości.")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise SsoError("invalid", "Nieprawidłowy token tożsamości.") from exc
    algorithm = header.get("alg")
    if algorithm not in ALLOWED_ALGS:
        raise SsoError("invalid", "Nieobsługiwany algorytm tokenu.")
    kid = header.get("kid")
    matches = [key for key in keys if not kid or key.get("kid") == kid]
    if not matches:
        raise SsoError("invalid", "Brak klucza do weryfikacji tokenu.")
    for key in matches:
        if key.get("alg") and key["alg"] != algorithm:
            continue
        try:
            payload = jwt.decode(token, _public_key(key), algorithms=[algorithm], audience=audience, issuer=issuer,
                                 leeway=60, options={"require": ["exp", "iat", "sub", "iss", "aud", "nonce"]})
        except (jwt.PyJWTError, SsoError, ValueError, TypeError):
            continue
        token_nonce = str(payload.get("nonce", ""))
        if len(token_nonce) != len(nonce) or not hmac.compare_digest(token_nonce, nonce):
            raise SsoError("invalid", "Niezgodny nonce.")
        subject = payload.get("sub")
        if not isinstance(subject, str) or not subject or len(subject) > 200:
            raise SsoError("invalid", "Nieprawidłowy identyfikator użytkownika.")
        return payload
    raise SsoError("invalid", "Nie udało się zweryfikować tokenu.")


def groups_of(payload: dict) -> set[str]:
    raw = payload.get("groups", payload.get("roles", []))
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    if not isinstance(raw, list):
        return set()
    return {item for item in raw if isinstance(item, str)}


def require_group(payload: dict, required: str) -> None:
    if required and required not in groups_of(payload):
        raise SsoError("group", "Konto nie należy do wymaganej grupy.")


def email_of(payload: dict) -> str | None:
    email = payload.get("email")
    if not isinstance(email, str):
        return None
    email = email.strip()
    if not email or len(email) > 200 or any(ord(char) < 32 for char in email):
        return None
    return email


async def exchange_code(client: httpx.AsyncClient, token_endpoint: str, *, code: str, redirect_uri: str,
                        client_id: str, client_secret_value: str | None, code_verifier: str) -> dict:
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
            "client_id": client_id, "code_verifier": code_verifier}
    auth = (client_id, client_secret_value) if client_secret_value else None
    try:
        response = await client.post(token_endpoint, data=data, auth=auth, headers={"Accept": "application/json"})
    except httpx.HTTPError as exc:
        raise SsoError("invalid", "Nie można wymienić kodu logowania.") from exc
    if response.status_code != 200 or len(response.content) > 100_000:
        raise SsoError("invalid", "Dostawca odrzucił kod logowania.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise SsoError("invalid", "Odpowiedź dostawcy nie jest poprawnym JSON.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("id_token"), str):
        raise SsoError("invalid", "Odpowiedź dostawcy nie zawiera tokenu tożsamości.")
    return payload


def safe_equal(left: str, right: str) -> bool:
    if len(left) != len(right):
        return False
    return hmac.compare_digest(left.encode(), right.encode())
