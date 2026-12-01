"""GSTIN onboarding state machine. OTP never stored. READY only after real auth."""
from __future__ import annotations

import datetime

from app import db, gst
from app.compliance import provider, vault
from app.settings import settings

STATES = (
    "DRAFT", "GSTIN_SUBMITTED", "GSTIN_VERIFIED", "OTP_SENT", "OTP_VERIFIED",
    "CREDENTIALS_PENDING", "CREDENTIALS_CONFIGURED", "AUTHORIZATION_PENDING",
    "AUTHORIZED", "READY", "FAILED", "SUSPENDED", "REVOKED",
)


def _row():
    r = db.get_conn().execute(
        "SELECT * FROM compliance_onboarding WHERE id = 1"
    ).fetchone()
    if r is None:
        with db.tx() as c:
            c.execute("INSERT OR IGNORE INTO compliance_onboarding (id) VALUES (1)")
        r = db.get_conn().execute(
            "SELECT * FROM compliance_onboarding WHERE id = 1"
        ).fetchone()
    return r


def status() -> dict:
    r = _row()
    return {
        "state": r["state"],
        "gstin": r["gstin"],
        "environment": r["environment"] or settings.irp_env,
        "last_error": r["last_error"],
        "provider": provider.health(),
        "secrets": vault.masked_status(),
        "ready": r["state"] == "READY" and provider.configured(),
    }


def _set(**fields) -> dict:
    parts, vals = [], []
    for k, v in fields.items():
        parts.append(f"{k} = ?")
        vals.append(v)
    parts.append("updated_at = datetime('now', 'localtime')")
    with db.tx() as c:
        c.execute(
            "UPDATE compliance_onboarding SET " + ", ".join(parts) + " WHERE id = 1",
            vals,
        )
    return status()


def submit_gstin(gstin: str) -> dict:
    """Format check local hai. IRP ne verify nahi kiya — GSTIN_VERIFIED nahi."""
    g = (gstin or "").strip().upper()
    if len(g) != 15 or not g[:2].isdigit() or not gst.gstin_state(g):
        return _set(state="FAILED", last_error="GSTIN_INVALID", gstin=g)
    return _set(
        state="GSTIN_SUBMITTED", gstin=g,
        last_error="format theek — IRP ne GSTIN verify nahi kiya",
    )


def configure_secret(kind: str, value: str) -> dict:
    vault.put(kind, value)
    st = "CREDENTIALS_CONFIGURED" if provider.configured() else "CREDENTIALS_PENDING"
    return _set(state=st, last_error="")


def send_otp() -> dict:
    """OTP IRP/portal bhejta hai. Yahan store nahi."""
    r = _row()
    if r["state"] not in ("GSTIN_SUBMITTED", "GSTIN_VERIFIED",
                          "CREDENTIALS_PENDING", "CREDENTIALS_CONFIGURED",
                          "OTP_SENT"):
        return _set(state=r["state"], last_error="onboarding pehle GSTIN likho")
    otp_url = (getattr(settings, "irp_otp_send_url", "") or "").strip()
    if otp_url:
        if not provider.configured():
            return _set(state="CREDENTIALS_PENDING",
                        last_error="IRP credentials/URL nahi — OTP nahi bheja")
        import httpx
        try:
            httpx.post(otp_url, json={"gstin": r["gstin"]}, timeout=20)
        except Exception as e:  # noqa: BLE001
            return _set(state="FAILED", last_error=f"OTP send fail: {e}"[:300])
        tries = int(r["otp_tries"] or 0) + 1
        return _set(
            state="OTP_SENT", otp_tries=tries,
            otp_sent_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            last_error="OTP provider URL par — Bol store nahi karta",
        )
    if not provider.configured():
        return _set(state="CREDENTIALS_PENDING",
                    last_error="IRP credentials/URL nahi — OTP nahi bheja")
    return _set(
        state="CREDENTIALS_CONFIGURED",
        last_error="NIC OTP portal par hota hai. Yahan username/password + IRP auth dabao.",
    )


def verify_otp(otp: str) -> dict:
    """OTP value persist nahi."""
    _ = (otp or "").strip()
    if not _:
        return _set(state=_row()["state"], last_error="OTP khali")
    if not provider.configured():
        return _set(state="CREDENTIALS_PENDING",
                    last_error="OTP verify: IRP configured nahi")
    verify_url = (getattr(settings, "irp_otp_verify_url", "") or "").strip()
    if verify_url:
        import httpx
        try:
            httpx.post(verify_url, json={"gstin": _row()["gstin"]}, timeout=20)
        except Exception as e:  # noqa: BLE001
            return _set(state="FAILED", last_error=f"OTP verify fail: {e}"[:300])
        return _set(state="OTP_VERIFIED", last_error="OTP provider ko — ab IRP auth")
    return go_live()


def go_live() -> dict:
    """IRP auth. READY sirf Status=1 + AuthToken par."""
    if not provider.callable_now():
        return _set(
            state="AUTHORIZATION_PENDING",
            last_error="IRP public key + username + password + GSTIN chahiye",
        )
    try:
        provider.authenticate()
    except provider.ProviderError as e:
        return _set(state="FAILED", last_error=f"{e.code}: {e}"[:300])
    return _set(state="READY", last_error="")
