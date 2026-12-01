"""IRP/GSP facade. Live work in nic.py. No fake IRN."""
from __future__ import annotations

from app.compliance.errors import ProviderError
from app.compliance import nic, vault

__all__ = ["ProviderError", "configured", "callable_now", "generate_irn",
           "cancel_irn", "get_irn", "get_by_document", "generate_ewb",
           "authenticate", "health", "gstin"]


def gstin() -> str:
    from app import db, shop as shop_row
    r = db.get_conn().execute(
        "SELECT gstin FROM compliance_onboarding WHERE id = 1"
    ).fetchone()
    g = (r["gstin"] if r else "") or ""
    if g.strip():
        return g.strip().upper()
    sh = shop_row.current()
    return ((sh["gstin"] if sh else "") or "").strip().upper()


def configured() -> bool:
    return nic.configured()


def callable_now() -> bool:
    return nic.callable_now(gstin())


def authenticate(force_refresh: bool = False) -> dict:
    return nic.authenticate(gstin(), force_refresh=force_refresh)


def generate_irn(payload: dict) -> dict:
    return nic.generate_irn(gstin(), payload)


def cancel_irn(irn: str, reason: str = "1", remark: str = "") -> dict:
    return nic.cancel_irn(gstin(), irn, reason, remark)


def get_irn(irn: str) -> dict:
    return nic.get_irn(gstin(), irn)


def get_by_document(doctype: str, docnum: str, docdate: str) -> dict:
    return nic.get_by_document(gstin(), doctype, docnum, docdate)


def generate_ewb(payload: dict) -> dict:
    return nic.generate_ewb(gstin(), payload)


def health() -> dict:
    h = nic.health()
    h["gstin"] = gstin()
    h["secrets"] = vault.masked_status()
    h["ok"] = bool(h.get("ok"))
    if not h["configured"]:
        h["detail"] = "IRP URL/credentials nahi. HAAN phir bhi chalta hai."
    return h
