"""Provider boundary. Values leaving this module contain no raw credentials."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(Exception):
    """A safe, user-facing provider failure (never embed response bodies)."""
    code = "provider_error"


class AuthenticationRequired(ProviderError):
    code = "authentication_required"


class MFARequired(AuthenticationRequired):
    code = "mfa_required"


class RateLimited(ProviderError):
    code = "rate_limited"
    def __init__(self, message: str = "LUX MED ograniczył liczbę zapytań.", retry_after: int = 900):
        super().__init__(message)
        self.retry_after = max(60, int(retry_after))


class SlotUnavailable(ProviderError):
    code = "slot_unavailable"


class BookingPolicyRejected(ProviderError):
    """A known pre-confirm condition is outside the configured booking policy."""
    code = "booking_policy_rejected"


class BookingUncertain(ProviderError):
    """A write may have succeeded. Do not retry until reconciled with appointments."""
    code = "booking_uncertain"

    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = max(60, int(retry_after)) if retry_after is not None else None


class SchemaChanged(ProviderError):
    code = "schema_changed"


@dataclass
class AuthSession:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    expires_at: str | None = None
    patient_id: str | None = None
    display_name: str | None = None
    phone: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class Slot:
    id: str
    starts_at: str
    ends_at: str | None
    service_id: str
    service_name: str
    facility_id: str
    facility_name: str
    doctor_id: str
    doctor_name: str
    mode: str
    price: str | None = None
    currency: str = "PLN"
    is_package: bool | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


@dataclass
class BookingResult:
    appointment_id: str
    status: str = "confirmed"
    message: str = "Wizyta została zarezerwowana."
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
    price: str | None = None
    currency: str = "PLN"


@dataclass
class RemoteAppointment:
    id: str
    starts_at: str
    ends_at: str | None
    service_id: str
    service_name: str
    facility_id: str
    facility_name: str
    doctor_id: str
    doctor_name: str
    mode: str
    status: str = "confirmed"
    raw: dict[str, Any] = field(default_factory=dict, repr=False)


class Provider(Protocol):
    async def login(self, username: str, password: str) -> AuthSession: ...
    async def refresh(self, session: AuthSession) -> AuthSession: ...
    async def validate_session(self, session: AuthSession) -> AuthSession: ...
    async def catalogs(self, session: AuthSession, city_id: str | None = None,
                       service_id: str | None = None, mode: str | None = None) -> dict[str, Any]: ...
    async def search(self, session: AuthSession, criteria: dict[str, Any],
                     date_from: str, date_to: str) -> list[Slot]: ...
    async def book(self, session: AuthSession, slot: Slot, phone: str | None = None,
                   *, package_only: bool = True, max_price: str = "0.00") -> BookingResult: ...
    async def appointments(self, session: AuthSession, *, date_from: str | None = None,
                           date_to: str | None = None) -> list[RemoteAppointment]: ...
    async def close(self) -> None: ...
