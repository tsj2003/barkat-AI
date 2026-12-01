"""Email delivery for email-OTP. SMTP when configured; DevEmail logs in development."""
from __future__ import annotations

import abc
import logging
import smtplib
from email.message import EmailMessage

from app.settings import settings

log = logging.getLogger("bol.email")


class EmailProvider(abc.ABC):
    @abc.abstractmethod
    def configured(self) -> bool: ...

    @abc.abstractmethod
    def send(self, to: str, subject: str, body: str) -> None: ...


class DevEmailProvider(EmailProvider):
    def configured(self) -> bool:
        return (settings.app_env or "development").lower() == "development"

    def send(self, to: str, subject: str, body: str) -> None:
        log.warning("DEV EMAIL to=%s subject=%s\n%s", to, subject, body)


class SmtpEmailProvider(EmailProvider):
    def configured(self) -> bool:
        return bool(settings.smtp_host and settings.smtp_from)

    def send(self, to: str, subject: str, body: str) -> None:
        if not self.configured():
            raise RuntimeError("SMTP configure nahi hai")
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = settings.smtp_from
        msg["To"] = to
        msg.set_content(body)
        host = settings.smtp_host
        port = int(settings.smtp_port or 587)
        with smtplib.SMTP(host, port, timeout=20) as s:
            if settings.smtp_use_tls:
                s.starttls()
            user = (settings.smtp_user or "").strip()
            if user:
                s.login(user, settings.smtp_password or "")
            s.send_message(msg)


def get_email_provider() -> EmailProvider:
    if settings.smtp_host and settings.smtp_from:
        return SmtpEmailProvider()
    if (settings.app_env or "development").lower() == "development":
        return DevEmailProvider()
    return SmtpEmailProvider()  # configured() False → caller explains
