"""Encrypted provider secrets. Never returned to the pad."""
from __future__ import annotations

from app import db
from app.compliance import crypto


class VaultError(Exception):
    pass


def put(kind: str, value: str) -> None:
    kind = (kind or "").strip()
    if not kind or not (value or "").strip():
        raise VaultError("khali secret nahi")
    try:
        nonce, ct = crypto.encrypt(value.strip())
    except crypto.CryptoError as e:
        raise VaultError(str(e)) from e
    with db.tx() as c:
        c.execute(
            "INSERT INTO provider_secrets (kind, nonce_b64, ct_b64)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT(kind) DO UPDATE SET nonce_b64=excluded.nonce_b64,"
            " ct_b64=excluded.ct_b64,"
            " updated_at=datetime('now', 'localtime')",
            (kind, nonce, ct),
        )


def get(kind: str) -> str:
    row = db.get_conn().execute(
        "SELECT nonce_b64, ct_b64 FROM provider_secrets WHERE kind = ?",
        (kind,),
    ).fetchone()
    if row is None:
        raise VaultError(f"secret nahi: {kind}")
    try:
        return crypto.decrypt(row["nonce_b64"], row["ct_b64"])
    except Exception as e:  # noqa: BLE001
        raise VaultError("secret khul nahi paya") from e


def has(kind: str) -> bool:
    row = db.get_conn().execute(
        "SELECT 1 FROM provider_secrets WHERE kind = ?", (kind,)
    ).fetchone()
    return row is not None


def masked_status() -> dict:
    rows = db.get_conn().execute(
        "SELECT kind, updated_at FROM provider_secrets"
    ).fetchall()
    return {r["kind"]: {"set": True, "updated_at": r["updated_at"]} for r in rows}
