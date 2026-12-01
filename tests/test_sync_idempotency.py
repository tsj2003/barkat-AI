"""Sync push is idempotent — same key returns the same result."""
from __future__ import annotations

from app import extract, kitab
from app.sync import SyncPushBody, push
from conftest import make_client


def test_hear_same_key_replays_same_draft():
    kitab.create_sku("Bag", aliases=["bag"], last_rate=100)
    first = push(SyncPushBody(
        idempotency_key="op-hear-bag-0001",
        kind="hear",
        text="walkin ko 1 bag 100 cash",
    ))
    assert first["replayed"] is False
    draft_id = first["result"]["draft_id"]
    assert draft_id
    second = push(SyncPushBody(
        idempotency_key="op-hear-bag-0001",
        kind="hear",
        text="walkin ko 99 bag 999 cash",  # different text must not re-hear
    ))
    assert second["replayed"] is True
    assert second["result"]["draft_id"] == draft_id


def test_stamp_same_key_does_not_double_bill():
    kitab.create_sku("Bag", aliases=["bag"], last_rate=100)
    d = extract.hear("walkin ko 1 bag 100 cash")
    a = push(SyncPushBody(
        idempotency_key="op-stamp-bag-0001",
        kind="stamp",
        draft_id=d.draft_id,
    ))
    assert a["replayed"] is False
    number = a["result"]["number"]
    instr = a["result"]["instrument_id"]
    b = push(SyncPushBody(
        idempotency_key="op-stamp-bag-0001",
        kind="stamp",
        draft_id=d.draft_id,
    ))
    assert b["replayed"] is True
    assert b["result"]["number"] == number
    assert b["result"]["instrument_id"] == instr
    from app.db import get_conn
    n = get_conn().execute(
        "SELECT COUNT(*) FROM instruments WHERE kind = 'sale'"
    ).fetchone()[0]
    assert n == 1


def test_sync_push_http():
    from app import accounts
    tok = accounts.signup(
        "9755512001", "2468", "Sync Dukaan",
        profile={"upi_id": "sy@upi"},
    )["token"]
    c = make_client(tok)
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 80})
    r1 = c.post("/api/sync/push", json={
        "idempotency_key": "http-hear-1-aaaa",
        "kind": "hear",
        "text": "walkin ko 1 bag 80 cash",
    })
    assert r1.status_code == 200, r1.text
    draft_id = r1.json()["result"]["draft_id"]
    r2 = c.post("/api/sync/push", json={
        "idempotency_key": "http-hear-1-aaaa",
        "kind": "hear",
        "text": "should not create another",
    })
    assert r2.json()["replayed"] is True
    assert r2.json()["result"]["draft_id"] == draft_id
    s1 = c.post("/api/sync/push", json={
        "idempotency_key": "http-stamp-1-bbbb",
        "kind": "stamp",
        "draft_id": draft_id,
    })
    assert s1.status_code == 200, s1.text
    s2 = c.post("/api/sync/push", json={
        "idempotency_key": "http-stamp-1-bbbb",
        "kind": "stamp",
        "draft_id": draft_id,
    })
    assert s2.json()["replayed"] is True
    assert s2.json()["result"]["number"] == s1.json()["result"]["number"]
