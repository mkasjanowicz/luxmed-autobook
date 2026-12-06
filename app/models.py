"""Validated user policies. All appointment rules use Europe/Warsaw local time."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Identifier = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:-]+$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TimeWindow(StrictModel):
    days: list[int] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^(?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)$")

    @field_validator("days")
    @classmethod
    def valid_days(cls, value: list[int]) -> list[int]:
        if any(day < 0 or day > 6 for day in value):
            raise ValueError("Dni tygodnia muszą mieścić się w zakresie 0–6.")
        return sorted(set(value))

    @model_validator(mode="after")
    def valid_range(self) -> "TimeWindow":
        if self.start >= self.end:
            raise ValueError("Godzina końcowa musi być późniejsza. Przedział przez północ podziel na dwa dni.")
        return self


class WatchInput(StrictModel):
    name: str = Field(min_length=2, max_length=100)
    service_id: Identifier
    service_name: str = Field(min_length=1, max_length=200)
    city_id: Identifier
    city_name: str = Field(min_length=1, max_length=120)
    facility_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    facility_names: list[str] = Field(default_factory=list, max_length=30)
    doctor_ids: list[Identifier] = Field(default_factory=list, max_length=30)
    doctor_names: list[str] = Field(default_factory=list, max_length=30)
    mode: Literal["in_person", "phone", "video"]
    date_from: date
    date_to: date
    time_windows: list[TimeWindow] = Field(min_length=1, max_length=21)
    excluded_dates: list[date] = Field(default_factory=list, max_length=90)
    auto_book: bool = True
    package_only: bool = True
    max_price: str = "0.00"
    min_notice_minutes: int = Field(default=120, ge=15, le=43200)
    phone: str | None = Field(default=None, max_length=30)
    poll_interval_seconds: int = Field(default=300, ge=120, le=86400)

    @model_validator(mode="after")
    def valid_policy(self) -> "WatchInput":
        if self.date_to < self.date_from or (self.date_to - self.date_from).days > 89:
            raise ValueError("Zakres musi zawierać od 1 do 90 dni.")
        try:
            price = Decimal(self.max_price)
        except InvalidOperation as exc:
            raise ValueError("Nieprawidłowa cena.") from exc
        if not price.is_finite() or price < 0 or price > 10000 or price.as_tuple().exponent < -2:
            raise ValueError("Cena musi wynosić od 0 do 10000 zł, z maksymalnie dwoma miejscami po przecinku.")
        if not self.package_only and price <= 0:
            raise ValueError("Dla płatnych wizyt podaj maksymalną kwotę większą od zera.")
        self.max_price = "0.00" if self.package_only else f"{price:.2f}"
        self.facility_ids = list(dict.fromkeys(self.facility_ids))
        self.doctor_ids = list(dict.fromkeys(self.doctor_ids))
        self.excluded_dates = sorted(set(self.excluded_dates))
        return self


class LoginInput(StrictModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=1, max_length=1024)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class SetupInput(LoginInput):
    setup_token: str = Field(min_length=1, max_length=200)


class PasswordInput(StrictModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ConnectionInput(LoginInput):
    remember_password: bool = False


class TokenInput(StrictModel):
    access_token: str = Field(min_length=10, max_length=20000)
    mobile_access_token: str | None = Field(default=None, max_length=20000)
    refresh_token: str | None = Field(default=None, max_length=20000)
    client_id: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")


class ResolveInput(StrictModel):
    outcome: Literal["not_booked"]


class CalendarSettingsInput(StrictModel):
    enabled: bool
    reminder_minutes: int = Field(default=60, ge=0, le=10080)
    include_doctor: bool = True


class OidcSettingsInput(StrictModel):
    enabled: bool = False
    button_label: str = Field(default="Zaloguj przez SSO", min_length=1, max_length=60)
    issuer: str = Field(default="", max_length=300)
    client_id: str = Field(default="", max_length=200)
    client_secret: str = Field(default="", max_length=500)
    clear_client_secret: bool = False
    scopes: str = Field(default="openid profile email", max_length=200)
    required_group: str = Field(default="", max_length=120)


class HeaderAuthInput(StrictModel):
    enabled: bool = False
    header_name: str = Field(default="Remote-User", max_length=64)
    trusted_proxies: list[str] = Field(default_factory=list, max_length=32)
    allowed_users: list[str] = Field(default_factory=list, max_length=20)


class AuthSettingsInput(StrictModel):
    password_login: bool = True
    oidc: OidcSettingsInput
    header_auth: HeaderAuthInput


class OidcTestInput(StrictModel):
    issuer: str = Field(default="", max_length=300)


class UpdatePreference(StrictModel):
    auto: bool
