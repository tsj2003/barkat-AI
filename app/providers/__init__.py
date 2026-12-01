"""OTP provider abstraction. Never fake production success."""
from __future__ import annotations

import abc
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass

from app.settings import settings


@dataclass
class OtpSendResult:
    ok: bool
    cooldown_seconds: int
    detail: str = ""
    # Dev only — never returned by production providers
    debug_code: str | None = None


class OTPProvider(abc.ABC):
    @abc.abstractmethod
    def send(self, phone: str, code: str) -> OtpSendResult:
        ...

    @abc.abstractmethod
    def configured(self) -> bool:
        ...


class DevOTPProvider(OTPProvider):
    """APP_ENV=development only. Fixed or random code; never for production."""

    def configured(self) -> bool:
        return (settings.app_env or "development").lower() == "development"

    def send(self, phone: str, code: str) -> OtpSendResult:
        if not self.configured():
            return OtpSendResult(
                ok=False, cooldown_seconds=0,
                detail="Dev OTP sirf APP_ENV=development me chalta hai",
            )
        return OtpSendResult(
            ok=True,
            cooldown_seconds=30,
            detail="dev OTP",
            debug_code=code if settings.otp_expose_dev_code else None,
        )


class UnconfiguredOTPProvider(OTPProvider):
    def configured(self) -> bool:
        return False

    def send(self, phone: str, code: str) -> OtpSendResult:
        return OtpSendResult(
            ok=False,
            cooldown_seconds=0,
            detail="OTP provider configure nahi hai — OTP_PROVIDER / API key set karo",
        )


def get_otp_provider() -> OTPProvider:
    name = (settings.otp_provider or "").strip().lower()
    if name in ("", "dev", "development"):
        if (settings.app_env or "development").lower() == "development":
            return DevOTPProvider()
        return UnconfiguredOTPProvider()
    # Future: msg91, twilio, etc.
    return UnconfiguredOTPProvider()


def hash_otp(code: str, salt: str = "") -> str:
    raw = f"{salt}:{code}".encode()
    return hashlib.sha256(raw).hexdigest()


def generate_otp(digits: int = 6) -> str:
    # cryptographically strong digits
    n = secrets.randbelow(10 ** digits)
    return str(n).zfill(digits)


def otp_still_valid(expires_ts: float) -> bool:
    return time.time() < expires_ts
