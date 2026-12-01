"""SQLite job queue. Timeout ≠ success. UNKNOWN pe pehle lookup."""
from __future__ import annotations

import uuid

from app import db, sarkar
from app.compliance import onboarding, provider
from app.compliance.errors import ProviderError


def offer_after_stamp(number: str, kind: str) -> dict | None:
    """HAAN ke baad: READY + einvoice entitlement. Bill kabhi rollback nahi."""
    if kind not in ("sale", "return"):
        return None
    st = onboarding.status()
    if not st.get("ready"):
        return None
    try:
        from app import plans, shop as shop_row
        sh = shop_row.current()
        slug = ((sh["slug"] if sh else "") or "").strip()
        if slug and not plans.allows(slug, "einvoice"):
            return None
    except Exception:  # noqa: BLE001
        return None
    return enqueue("EINVOICE_GENERATE", number)


def enqueue(job_type: str, number: str) -> dict:
    key = f"{job_type}:{number}"
    hit = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE idempotency_key = ?"
        " AND status IN ('QUEUED','PROCESSING','SUCCESS','UNKNOWN')",
        (key,),
    ).fetchone()
    if hit:
        if hit["status"] == "UNKNOWN":
            return retry(int(hit["id"]))
        return dict(hit)
    cid = uuid.uuid4().hex[:12]
    with db.tx() as c:
        c.execute(
            "INSERT INTO compliance_jobs"
            " (job_type, number, status, idempotency_key, correlation_id)"
            " VALUES (?, ?, 'QUEUED', ?, ?)",
            (job_type, number, key, cid),
        )
        jid = int(c.execute("SELECT last_insert_rowid() AS i").fetchone()["i"])
    return process(jid)


def process(job_id: int) -> dict:
    row = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return {}
    if row["status"] == "SUCCESS":
        return dict(row)
    if row["status"] == "UNKNOWN":
        return reconcile(job_id)
    with db.tx() as c:
        c.execute(
            "UPDATE compliance_jobs SET status='PROCESSING',"
            " attempt_count=attempt_count+1,"
            " updated_at=datetime('now', 'localtime') WHERE id = ?",
            (job_id,),
        )
    try:
        if row["job_type"] == "EINVOICE_GENERATE":
            pack = sarkar.einvoice_json(row["number"])
            result = provider.generate_irn(pack)
            irn = (result.get("Irn") or result.get("irn") or "").strip()
            if not irn:
                raise ProviderError(
                    "IRP_VALIDATION_FAILED", "provider ne IRN nahi diya", False)
            sarkar.persist_official(
                row["number"], irn,
                str(result.get("AckNo") or result.get("ack_no") or ""),
                str(result.get("AckDt") or result.get("ack_date") or ""),
                str(result.get("SignedQR") or result.get("SignedQrCode") or ""),
            )
            return _finish(job_id, "SUCCESS", "", "")
        if row["job_type"] == "EWB_GENERATE":
            from app.compliance.document import (
                EWAY_THRESHOLD_PAISE, eway_job_payload,
            )
            payload = eway_job_payload(row["number"])
            if int(payload.get("_grand_paise") or 0) <= EWAY_THRESHOLD_PAISE:
                return _finish(
                    job_id, "FAILED", "PERMANENT",
                    "EWB_NOT_APPLICABLE: ₹50,000 se upar nahi — EWB nahi",
                )
            result = provider.generate_ewb(payload)
            ewb = (result.get("ewbNo") or result.get("EwbNo")
                   or result.get("ewb_number") or "").strip()
            if not ewb:
                raise ProviderError(
                    "EWB_VALIDATION_FAILED", "provider ne EWB nahi diya", False)
            sarkar.persist_official_ewb(
                row["number"], ewb,
                str(result.get("ewbDt") or result.get("ewb_date") or ""),
            )
            return _finish(job_id, "SUCCESS", "", "")
        if row["job_type"] == "EINVOICE_RECONCILE":
            return reconcile(job_id)
        return _finish(job_id, "FAILED", "PERMANENT", "unknown job")
    except ProviderError as e:
        klass = "TRANSIENT" if e.transient else "PERMANENT"
        status = "UNKNOWN" if e.transient else "FAILED"
        return _finish(job_id, status, klass, f"{e.code}: {e}")
    except Exception as e:  # noqa: BLE001 — job fail ≠ HAAN fail
        return _finish(job_id, "FAILED", "PERMANENT", str(e)[:400])


def reconcile(job_id: int) -> dict:
    """UNKNOWN ke baad: Get-by-document. Mili to SUCCESS. Nahi to UNKNOWN."""
    row = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    if row is None:
        return {}
    if row["status"] == "SUCCESS":
        return dict(row)
    if row["job_type"] == "EWB_GENERATE":
        # This adapter has no EWB get-by-document. Do not look up an IRN
        # and do not send another generate.
        return dict(row)
    try:
        pack = sarkar.einvoice_json(row["number"])
        doc = pack.get("DocDtls") or {}
        result = provider.get_by_document(
            str(doc.get("Typ") or "INV"),
            str(doc.get("No") or row["number"]),
            str(doc.get("Dt") or ""),
        )
        irn = (result.get("Irn") or result.get("irn") or "").strip()
        if not irn:
            return _finish(job_id, "UNKNOWN", "UNKNOWN",
                           "reconcile: IRP pe IRN nahi — generate dubara nahi")
        sarkar.persist_official(
            row["number"], irn,
            str(result.get("AckNo") or ""),
            str(result.get("AckDt") or ""),
            str(result.get("SignedQR") or result.get("SignedQrCode") or ""),
        )
        return _finish(job_id, "SUCCESS", "", "")
    except ProviderError as e:
        if e.code == "IRP_NOT_FOUND":
            return _finish(job_id, "UNKNOWN", "UNKNOWN",
                           "reconcile: document IRP pe nahi — generate tab jab safe retry")
        klass = "TRANSIENT" if e.transient else "PERMANENT"
        status = "UNKNOWN" if e.transient else "FAILED"
        return _finish(job_id, status, klass, f"{e.code}: {e}")
    except Exception as e:  # noqa: BLE001
        return _finish(job_id, "UNKNOWN", "UNKNOWN", str(e)[:400])


def retry(job_id: int) -> dict:
    """Pehle lookup. Not found hone par hi naya Generate. Timeout par nahi."""
    row = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    if row is not None and row["job_type"] == "EWB_GENERATE":
        return dict(row)
    rec = reconcile(job_id)
    if rec.get("status") == "SUCCESS":
        return rec
    if rec.get("status") == "FAILED":
        return rec
    msg = rec.get("error_message") or ""
    if rec.get("error_class") == "TRANSIENT" or "timeout" in msg.lower():
        return rec
    if "IRP_NOT_FOUND" not in msg and "document IRP pe nahi" not in msg:
        return rec
    with db.tx() as c:
        c.execute(
            "UPDATE compliance_jobs SET status='QUEUED',"
            " updated_at=datetime('now', 'localtime') WHERE id = ?",
            (job_id,),
        )
    return process(job_id)


def _finish(job_id: int, status: str, err_class: str, msg: str) -> dict:
    with db.tx() as c:
        c.execute(
            "UPDATE compliance_jobs SET status=?, error_class=?, error_message=?,"
            " updated_at=datetime('now', 'localtime') WHERE id = ?",
            (status, err_class, msg[:400], job_id),
        )
    row = db.get_conn().execute(
        "SELECT * FROM compliance_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    return dict(row) if row else {}


def recent(limit: int = 20) -> list[dict]:
    rows = db.get_conn().execute(
        "SELECT * FROM compliance_jobs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]
