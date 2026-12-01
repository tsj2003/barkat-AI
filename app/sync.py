"""Offline sync idempotency — same key, same result.

Never claim synced without this ack. Client IndexedDB queue posts here.
Hear / stamp only; HAAN still required for stamp payloads.
"""
from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import db, extract, stamping


class SyncError(Exception):
    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status = status


class SyncPushBody(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    kind: Literal["hear", "stamp"]
    text: str = ""
    lang_hint: str = "hi-en"
    draft_id: int | None = None


def _dump(obj: Any) -> str:
    if hasattr(obj, "model_dump"):
        return json.dumps(obj.model_dump(), ensure_ascii=False)
    return json.dumps(obj, ensure_ascii=False)


def push(body: SyncPushBody, actor: str = "") -> dict:
    key = (body.idempotency_key or "").strip()
    if not key:
        raise SyncError("idempotency_key chahiye")
    conn = db.get_conn()
    hit = conn.execute(
        "SELECT result_json, kind FROM sync_acks WHERE idempotency_key = ?",
        (key,),
    ).fetchone()
    if hit is not None:
        stored = json.loads(hit["result_json"])
        return {
            "idempotency_key": key,
            "kind": hit["kind"],
            "replayed": True,
            "result": stored,
        }

    if body.kind == "hear":
        text = (body.text or "").strip()
        if not text:
            raise SyncError("hear ke liye text chahiye")
        out = extract.hear(text, body.lang_hint)
        payload = json.loads(_dump(out))
    elif body.kind == "stamp":
        if not body.draft_id:
            raise SyncError("stamp ke liye draft_id chahiye")
        out = stamping.stamp(int(body.draft_id), actor=actor)
        payload = json.loads(_dump(out))
    else:
        raise SyncError("kind hear ya stamp ho")

    with db.tx() as c:
        c.execute(
            "INSERT OR IGNORE INTO sync_acks (idempotency_key, kind, result_json)"
            " VALUES (?, ?, ?)",
            (key, body.kind, json.dumps(payload, ensure_ascii=False)),
        )
        # Lost the race — return the winner's payload.
        row = c.execute(
            "SELECT result_json FROM sync_acks WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
        payload = json.loads(row["result_json"])
    return {
        "idempotency_key": key,
        "kind": body.kind,
        "replayed": False,
        "result": payload,
    }
