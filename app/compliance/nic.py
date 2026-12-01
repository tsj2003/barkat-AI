"""NIC e-Invoice HTTP adapter. Paths from docs/IRP_CONTRACT.md.

Never invent Irn. Timeout → ProviderError(transient=True). Tests inject transport.
"""
from __future__ import annotations

import json
from typing import Callable

from app.compliance import irp_crypto, vault
from app.compliance.errors import ProviderError
from app.settings import settings

# Official relative paths (NIC sandbox API endpoint page, 2026-09-01).
PATH_AUTH = "/eivital/v1.04/auth"
PATH_GENERATE = "/eicore/v1.03/Invoice"
PATH_CANCEL = "/eicore/v1.03/Invoice/Cancel"
PATH_GET_IRN = "/eicore/v1.03/Invoice/irn/{irn}"
PATH_GET_DOC = "/eicore/v1.03/Invoice/irnbydocdetails"

Transport = Callable[[str, str, dict, dict | None], tuple[int, dict]]
_transport: Transport | None = None


def set_transport(fn: Transport | None) -> None:
    """Tests only. Production leaves this None → httpx."""
    global _transport
    _transport = fn


def _base() -> str:
    url = (settings.irp_sandbox_url if settings.irp_env == "sandbox"
           else settings.irp_production_url).strip().rstrip("/")
    return url


def _secret(kind: str, fallback: str = "") -> str:
    if vault.has(kind):
        try:
            return vault.get(kind)
        except vault.VaultError:
            pass
    mapping = {
        "irp_client_id": settings.irp_client_id,
        "irp_client_secret": settings.irp_client_secret,
        "irp_username": getattr(settings, "irp_username", ""),
        "irp_password": getattr(settings, "irp_password", ""),
    }
    return (mapping.get(kind) or fallback or "").strip()


def configured() -> bool:
    return bool(_base() and _secret("irp_client_secret"))


def callable_now(gstin: str = "") -> bool:
    return bool(
        configured()
        and (settings.irp_public_key or "").strip()
        and _secret("irp_username")
        and _secret("irp_password")
        and (gstin or "").strip()
    )


def _headers(gstin: str, token: str = "", username: str = "") -> dict:
    h = {
        "client_id": _secret("irp_client_id") or settings.irp_client_id,
        "client_secret": _secret("irp_client_secret"),
        "Gstin": gstin,
        "Content-Type": "application/json",
    }
    if username:
        h["user_name"] = username
    if token:
        h["AuthToken"] = token
    return {k: v for k, v in h.items() if v}


def _http(method: str, url: str, headers: dict, body: dict | None) -> tuple[int, dict]:
    if _transport is not None:
        return _transport(method, url, headers, body)
    import httpx

    timeout = float(getattr(settings, "irp_timeout_seconds", 30) or 30)
    try:
        r = httpx.request(method, url, headers=headers, json=body, timeout=timeout)
    except httpx.TimeoutException as e:
        raise ProviderError("IRP_TIMEOUT", "IRP timeout — UNKNOWN, generate dubara nahi",
                            transient=True) from e
    except httpx.HTTPError as e:
        raise ProviderError("IRP_NETWORK", f"IRP network: {e}", transient=True) from e
    try:
        payload = r.json() if r.content else {}
    except Exception:
        payload = {"raw": (r.text or "")[:300]}
    if r.status_code >= 500:
        raise ProviderError("IRP_5XX", f"IRP HTTP {r.status_code}", transient=True)
    return r.status_code, payload if isinstance(payload, dict) else {"Data": payload}


_mem_session: dict = {}


def _session() -> dict:
    if vault.has("irp_auth_token") and vault.has("irp_sek"):
        try:
            import base64
            return {
                "token": vault.get("irp_auth_token"),
                "sek": base64.b64decode(vault.get("irp_sek")),
                "expiry": vault.get("irp_token_expiry") if vault.has("irp_token_expiry") else "",
            }
        except vault.VaultError:
            pass
    if _mem_session.get("token") and _mem_session.get("sek"):
        return dict(_mem_session)
    return {}


def _store_session(token: str, sek: bytes, expiry: str) -> None:
    import base64
    try:
        vault.put("irp_auth_token", token)
        vault.put("irp_sek", base64.b64encode(sek).decode("ascii"))
        if expiry:
            vault.put("irp_token_expiry", expiry)
        return
    except vault.VaultError:
        pass
    _mem_session.clear()
    _mem_session.update({"token": token, "sek": sek, "expiry": expiry})


def authenticate(gstin: str, force_refresh: bool = False) -> dict:
    """POST auth. READY only after Status==1 and AuthToken+SEK."""
    if not callable_now(gstin):
        raise ProviderError(
            "IRP_UNAVAILABLE",
            "IRP URL/public key/username/password/GSTIN poora nahi",
            transient=False,
        )
    app_key = irp_crypto.new_app_key()
    try:
        data = irp_crypto.encrypt_auth_data(
            settings.irp_public_key,
            _secret("irp_username"),
            _secret("irp_password"),
            app_key,
            force_refresh=force_refresh,
        )
    except irp_crypto.IrpCryptoError as e:
        raise ProviderError("IRP_CRYPTO", str(e), transient=False) from e
    url = _base() + PATH_AUTH
    _code, body = _http("POST", url, _headers(gstin), {"Data": data})
    if int(body.get("Status") or 0) != 1:
        err = body.get("ErrorDetails") or body.get("error") or "auth fail"
        raise ProviderError("IRP_AUTH_FAILED", str(err)[:300], transient=False)
    block = body.get("Data") or {}
    if isinstance(block, str):
        try:
            block = json.loads(block)
        except json.JSONDecodeError:
            block = {}
    token = (block.get("AuthToken") or "").strip()
    sek_b64 = (block.get("Sek") or "").strip()
    if not token or not sek_b64:
        raise ProviderError("IRP_AUTH_FAILED", "AuthToken/SEK nahi aaya", transient=False)
    try:
        sek = irp_crypto.decrypt_sek(app_key, sek_b64)
    except irp_crypto.IrpCryptoError as e:
        raise ProviderError("IRP_CRYPTO", str(e), transient=False) from e
    _store_session(token, sek, str(block.get("TokenExpiry") or ""))
    return {"AuthToken": token, "TokenExpiry": block.get("TokenExpiry") or ""}


def _ensure_session(gstin: str) -> dict:
    sess = _session()
    if sess.get("token") and sess.get("sek"):
        return sess
    authenticate(gstin)
    sess = _session()
    if not sess.get("token"):
        raise ProviderError("IRP_AUTH_FAILED", "session nahi bani", transient=False)
    return sess


def _strip_private(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if not str(k).startswith("_")}


def _decrypted_data(sess: dict, body: dict) -> dict:
    data = body.get("Data")
    if data is None:
        return body
    if isinstance(data, dict):
        return data
    if isinstance(data, str) and data.strip():
        try:
            return irp_crypto.decrypt_payload(sess["sek"], data)
        except irp_crypto.IrpCryptoError:
            try:
                return json.loads(data)
            except json.JSONDecodeError as e:
                raise ProviderError("IRP_CRYPTO", "response Data nahi khula",
                                    transient=False) from e
    return {}


def generate_irn(gstin: str, payload: dict) -> dict:
    if not callable_now(gstin):
        raise ProviderError(
            "IRP_UNAVAILABLE",
            "IRP URL/credentials nahi. Bill kitab me hai — IRN nahi.",
            transient=False,
        )
    sess = _ensure_session(gstin)
    clean = _strip_private(payload)
    enc = irp_crypto.encrypt_payload(sess["sek"], clean)
    url = _base() + PATH_GENERATE
    headers = _headers(gstin, sess["token"], _secret("irp_username"))
    _code, body = _http("POST", url, headers, {"Data": enc})
    if int(body.get("Status") or 0) != 1:
        # Duplicate: lookup rather than invent
        raise ProviderError(
            "IRP_REJECTED",
            str(body.get("ErrorDetails") or body)[:300],
            transient=False,
        )
    parsed = _decrypted_data(sess, body)
    irn = (parsed.get("Irn") or parsed.get("irn") or "").strip()
    if not irn:
        raise ProviderError("IRP_VALIDATION_FAILED", "provider ne IRN nahi diya",
                            transient=False)
    return parsed


def cancel_irn(gstin: str, irn: str, reason: str = "1", remark: str = "") -> dict:
    if not callable_now(gstin):
        raise ProviderError("IRP_UNAVAILABLE", "IRP cancel: credentials nahi",
                            transient=False)
    sess = _ensure_session(gstin)
    enc = irp_crypto.encrypt_payload(sess["sek"], {
        "Irn": irn, "CnlRsn": reason, "CnlRem": remark or "cancel",
    })
    url = _base() + PATH_CANCEL
    headers = _headers(gstin, sess["token"], _secret("irp_username"))
    _code, body = _http("POST", url, headers, {"Data": enc})
    if int(body.get("Status") or 0) != 1:
        raise ProviderError("IRP_REJECTED", str(body.get("ErrorDetails") or body)[:300],
                            transient=False)
    return _decrypted_data(sess, body)


def get_irn(gstin: str, irn: str) -> dict:
    if not callable_now(gstin):
        raise ProviderError("IRP_UNAVAILABLE", "IRP get: credentials nahi",
                            transient=False)
    sess = _ensure_session(gstin)
    url = _base() + PATH_GET_IRN.format(irn=irn)
    headers = _headers(gstin, sess["token"], _secret("irp_username"))
    _code, body = _http("GET", url, headers, None)
    if int(body.get("Status") or 0) != 1:
        raise ProviderError("IRP_NOT_FOUND", str(body.get("ErrorDetails") or body)[:300],
                            transient=False)
    parsed = _decrypted_data(sess, body)
    if not (parsed.get("Irn") or parsed.get("irn") or "").strip():
        raise ProviderError("IRP_NOT_FOUND", "get IRN: Irn field nahi", transient=False)
    return parsed


def get_by_document(gstin: str, doctype: str, docnum: str, docdate: str) -> dict:
    """Lookup. Not found is not success. Used after UNKNOWN timeout."""
    if not callable_now(gstin):
        raise ProviderError("IRP_UNAVAILABLE", "IRP lookup: credentials nahi",
                            transient=False)
    sess = _ensure_session(gstin)
    from urllib.parse import urlencode
    q = urlencode({"doctype": doctype, "docnum": docnum, "docdate": docdate})
    url = _base() + PATH_GET_DOC + "?" + q
    headers = _headers(gstin, sess["token"], _secret("irp_username"))
    _code, body = _http("GET", url, headers, None)
    if int(body.get("Status") or 0) != 1:
        raise ProviderError("IRP_NOT_FOUND", "document par IRN nahi mili",
                            transient=False)
    parsed = _decrypted_data(sess, body)
    if not (parsed.get("Irn") or parsed.get("irn") or "").strip():
        raise ProviderError("IRP_NOT_FOUND", "lookup: Irn nahi", transient=False)
    return parsed


def generate_ewb(gstin: str, payload: dict) -> dict:
    path = (getattr(settings, "irp_ewb_path", "") or "").strip()
    if not path:
        raise ProviderError(
            "EWB_UNAVAILABLE",
            "IRP_EWB_PATH khali — EWB HTTP nahi, number nahi ghadte",
            transient=False,
        )
    if not callable_now(gstin):
        raise ProviderError("EWB_UNAVAILABLE", "EWB: IRP credentials nahi",
                            transient=False)
    sess = _ensure_session(gstin)
    enc = irp_crypto.encrypt_payload(sess["sek"], _strip_private(payload))
    url = _base() + (path if path.startswith("/") else "/" + path)
    headers = _headers(gstin, sess["token"], _secret("irp_username"))
    _code, body = _http("POST", url, headers, {"Data": enc})
    parsed = _decrypted_data(sess, body)
    ewb = (parsed.get("ewbNo") or parsed.get("EwbNo") or parsed.get("ewb_number")
           or "").strip()
    if int(body.get("Status") or 0) != 1 or not ewb:
        raise ProviderError("EWB_VALIDATION_FAILED", "provider ne EWB nahi diya",
                            transient=False)
    return parsed


def health() -> dict:
    return {
        "provider": settings.irp_provider,
        "environment": settings.irp_env,
        "configured": configured(),
        "callable": callable_now(_onboard_gstin()),
        "ok": bool(_session().get("token")),
        "contract": "docs/IRP_CONTRACT.md",
        "detail": ("session hai" if _session().get("token")
                   else "live IRP tab jab URL + PEM + username/password + GSTIN hon"),
    }


def _onboard_gstin() -> str:
    try:
        from app import db
        r = db.get_conn().execute(
            "SELECT gstin FROM compliance_onboarding WHERE id = 1"
        ).fetchone()
        return (r["gstin"] if r else "") or ""
    except Exception:  # noqa: BLE001
        return ""
