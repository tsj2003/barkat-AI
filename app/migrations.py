"""Schema lives in code. PRAGMA user_version walks MIGRATIONS top to bottom.

catalog/junia.json is the SEED brain of this shop, not the source of truth:
first boot copies it into parties/skus/aliases; after that the DB is truth
and `python -m app.seed` only ever INSERT-OR-IGNOREs new seed rows, so
aliases the owner taught us (source='learned') are never touched.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.settings import settings

CATALOG_PATH = Path(__file__).resolve().parent.parent / "catalog" / "junia.json"

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
CREATE TABLE parties (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    place          TEXT NOT NULL DEFAULT '',
    gstin          TEXT NOT NULL DEFAULT '',
    state_code     TEXT NOT NULL DEFAULT '07',
    khata_balance  INTEGER NOT NULL DEFAULT 0          -- paise; +ve = party owes
);

CREATE TABLE skus (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    unit       TEXT NOT NULL DEFAULT 'pcs',
    hsn        TEXT NOT NULL DEFAULT '',
    gst_rate   REAL NOT NULL DEFAULT 18,
    last_rate  REAL                                  -- rupees; NULL = unknown, ask
);

-- The dialect graph. Every confirmed stamp may add rows here.
-- One alias CAN point at several parties (two Rameshes) -> we ask.
-- A learned row outranks seed rows for the same alias (the pick compounds).
CREATE TABLE aliases (
    alias_norm  TEXT NOT NULL,
    kind        TEXT NOT NULL CHECK (kind IN ('party', 'sku')),
    entity_id   TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'seed' CHECK (source IN ('seed', 'learned')),
    PRIMARY KEY (alias_norm, kind, entity_id)
);

CREATE TABLE utterances (
    id           INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    raw_text     TEXT NOT NULL,
    lang_hint    TEXT NOT NULL DEFAULT 'hi-en',
    audio_file   TEXT,
    tokens_in    INTEGER,
    tokens_out   INTEGER                               -- LLM plug usage, else NULL
);

CREATE TABLE drafts (
    id              INTEGER PRIMARY KEY,
    utterance_id    INTEGER NOT NULL REFERENCES utterances(id),
    sauda_json      TEXT NOT NULL,
    confidence      REAL NOT NULL DEFAULT 0,
    questions_json  TEXT NOT NULL DEFAULT '[]',
    extractor       TEXT NOT NULL DEFAULT 'rules',
    status          TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'stamped', 'voided'))
);

CREATE TABLE instruments (
    id               INTEGER PRIMARY KEY,
    number           TEXT NOT NULL UNIQUE,            -- JUNIA-2026-00001
    fy_year          INTEGER NOT NULL,
    draft_id         INTEGER NOT NULL UNIQUE REFERENCES drafts(id),
    kind             TEXT NOT NULL DEFAULT 'sale' CHECK (kind IN ('sale', 'return')),
    party_id         TEXT REFERENCES parties(id),
    dated            TEXT NOT NULL,
    lines_json       TEXT NOT NULL,
    taxable_paise    INTEGER NOT NULL,
    cgst_paise       INTEGER NOT NULL,
    sgst_paise       INTEGER NOT NULL,
    igst_paise       INTEGER NOT NULL,
    round_off_paise  INTEGER NOT NULL,
    grand_total_paise INTEGER NOT NULL,
    pay_mode         TEXT NOT NULL CHECK (pay_mode IN ('cash', 'udhaar', 'bank')),
    pdf_path         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_instruments_dated ON instruments(dated);

CREATE TABLE khata_lines (
    id                 INTEGER PRIMARY KEY,
    party_id           TEXT NOT NULL REFERENCES parties(id),
    instrument_id      INTEGER NOT NULL REFERENCES instruments(id),
    entry_type         TEXT NOT NULL CHECK (entry_type IN ('debit', 'credit')),
    amount_paise       INTEGER NOT NULL,
    balance_after_paise INTEGER NOT NULL,
    ts                 TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_khata_party ON khata_lines(party_id);

-- Append-only. Never updated, never deleted.
CREATE TABLE events (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    kind          TEXT NOT NULL CHECK
                  (kind IN ('heard','drafted','questioned','edited','stamped','voided')),
    subject_type  TEXT NOT NULL DEFAULT '',
    subject_id    INTEGER,
    payload_json  TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE invoice_seq (
    fy_year  INTEGER PRIMARY KEY,
    last     INTEGER NOT NULL DEFAULT 0
);
""",
    ),
    (
        2,
        """
CREATE TABLE day_closes (
    id                   INTEGER PRIMARY KEY,
    dated                TEXT NOT NULL UNIQUE,
    cash_stamped_paise   INTEGER NOT NULL,
    counted_cash_paise   INTEGER NOT NULL,
    difference_paise     INTEGER NOT NULL,
    note                 TEXT NOT NULL DEFAULT '',
    ts                   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE events_new (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    kind          TEXT NOT NULL CHECK
                  (kind IN ('heard','drafted','questioned','edited','stamped','voided','day_closed')),
    subject_type  TEXT NOT NULL DEFAULT '',
    subject_id    INTEGER,
    payload_json  TEXT NOT NULL DEFAULT '{}'
);
INSERT INTO events_new (id, ts, kind, subject_type, subject_id, payload_json)
    SELECT id, ts, kind, subject_type, subject_id, payload_json FROM events;
DROP TABLE events;
ALTER TABLE events_new RENAME TO events;
""",
    ),
    (
        3,
        """
-- v3: the books. One dukaan (shop identity is DATA), every voucher kind
-- a counter actually speaks, stock qty, receipt FIFO settlements, per-series
-- numbering, and gold pairs for Bol-munim.
PRAGMA foreign_keys = OFF;

CREATE TABLE shop (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    legal_name      TEXT NOT NULL DEFAULT '',
    city            TEXT NOT NULL DEFAULT '',
    gstin           TEXT NOT NULL DEFAULT '',
    phone           TEXT NOT NULL DEFAULT '',
    state_code      TEXT NOT NULL DEFAULT '07',
    invoice_prefix  TEXT NOT NULL DEFAULT 'JUNIA',
    fy_start_month  INTEGER NOT NULL DEFAULT 4
);

CREATE TABLE instruments_new (
    id               INTEGER PRIMARY KEY,
    number           TEXT NOT NULL UNIQUE,
    fy_year          INTEGER NOT NULL,
    draft_id         INTEGER NOT NULL UNIQUE REFERENCES drafts(id),
    kind             TEXT NOT NULL DEFAULT 'sale' CHECK (kind IN
                     ('sale', 'return', 'receipt', 'payment',
                      'purchase', 'purchase_return', 'contra')),
    party_id         TEXT REFERENCES parties(id),
    dated            TEXT NOT NULL,
    lines_json       TEXT NOT NULL,
    taxable_paise    INTEGER NOT NULL,
    cgst_paise       INTEGER NOT NULL,
    sgst_paise       INTEGER NOT NULL,
    igst_paise       INTEGER NOT NULL,
    round_off_paise  INTEGER NOT NULL,
    grand_total_paise INTEGER NOT NULL,
    pay_mode         TEXT NOT NULL CHECK (pay_mode IN ('cash', 'udhaar', 'bank')),
    pdf_path         TEXT NOT NULL DEFAULT ''
);
INSERT INTO instruments_new SELECT * FROM instruments;
DROP TABLE instruments;
ALTER TABLE instruments_new RENAME TO instruments;
CREATE INDEX idx_instruments_dated ON instruments(dated);

ALTER TABLE skus ADD COLUMN qty REAL NOT NULL DEFAULT 0;

-- Receipt FIFO: which old udhaar bill did today's paisa strike off?
CREATE TABLE settlements (
    id                  INTEGER PRIMARY KEY,
    receipt_id          INTEGER NOT NULL REFERENCES instruments(id),
    sale_instrument_id  INTEGER NOT NULL REFERENCES instruments(id),
    amount_paise        INTEGER NOT NULL
);

-- One paper series per year: tax (sale+return) | receipt (+payment) |
-- purchase (+purchase_return) | contra. invoice_seq stays the tax series.
CREATE TABLE voucher_seq (
    series   TEXT NOT NULL,
    fy_year  INTEGER NOT NULL,
    last     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (series, fy_year)
);

-- Gold: ONLY confirmed stamps land here (raw utterance -> stamped sauda).
-- Voided drafts never do. No balances, no khata, no GSTIN dump — this
-- trains Bol-munim, never leaves for a vendor.
CREATE TABLE gold_pairs (
    id               INTEGER PRIMARY KEY,
    ts               TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    kind             TEXT NOT NULL DEFAULT '',
    raw_text         TEXT NOT NULL,
    sauda_json       TEXT NOT NULL,
    extractor        TEXT NOT NULL DEFAULT 'rules',
    shop_state_code  TEXT NOT NULL DEFAULT '07',
    audio_file       TEXT
);

CREATE TABLE events_new (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    kind          TEXT NOT NULL CHECK
                  (kind IN ('heard','drafted','questioned','edited','stamped',
                            'voided','day_closed','party_created',
                            'sku_created','shop_updated')),
    subject_type  TEXT NOT NULL DEFAULT '',
    subject_id    INTEGER,
    payload_json  TEXT NOT NULL DEFAULT '{}'
);
INSERT INTO events_new (id, ts, kind, subject_type, subject_id, payload_json)
    SELECT id, ts, kind, subject_type, subject_id, payload_json FROM events;
DROP TABLE events;
ALTER TABLE events_new RENAME TO events;

PRAGMA foreign_keys = ON;
""",
    ),
]


def load_seed() -> dict | None:
    if not CATALOG_PATH.exists():
        return None
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    from app.matcher import norm  # late import: matcher owns normalization

    return norm(text)


def seed(conn) -> None:
    """INSERT OR IGNORE — safe on every boot, gentle to learned aliases."""
    data = load_seed()
    if not data:
        return
    # shop identity is data: one row, id=1, seeded once, owner-editable later
    conn.execute(
        "INSERT OR IGNORE INTO shop (id, legal_name, city, gstin, phone,"
        " state_code, invoice_prefix, fy_start_month)"
        " VALUES (1, ?, ?, ?, ?, ?, ?, 4)",
        (
            data.get("legal_name") or settings.junia_legal_name,
            data.get("city") or settings.junia_city,
            settings.junia_gstin,
            settings.junia_phone,
            data.get("state_code") or settings.junia_state_code,
            settings.junia_invoice_prefix,
        ),
    )
    for p in data.get("parties", []):
        conn.execute(
            "INSERT OR IGNORE INTO parties (id, name, place, gstin) VALUES (?,?,?,?)",
            (p["id"], p["name"], p.get("place", ""), p.get("gstin", "")),
        )
        for alias in [p["name"], *p.get("aliases", [])]:
            conn.execute(
                "INSERT OR IGNORE INTO aliases (alias_norm, kind, entity_id, source)"
                " VALUES (?, 'party', ?, 'seed')",
                (_norm(alias), p["id"]),
            )
    for s in data.get("items", []):
        conn.execute(
            "INSERT OR IGNORE INTO skus (id, name, unit, hsn, gst_rate, last_rate)"
            " VALUES (?,?,?,?,?,?)",
            (
                s["id"],
                s["name"],
                s.get("unit", "pcs"),
                s.get("hsn", ""),
                float(s.get("gst_rate", data.get("default_gst_rate", 18))),
                s.get("last_rate") or None,
            ),
        )
        for alias in [s["name"], *s.get("aliases", [])]:
            conn.execute(
                "INSERT OR IGNORE INTO aliases (alias_norm, kind, entity_id, source)"
                " VALUES (?, 'sku', ?, 'seed')",
                (_norm(alias), s["id"]),
            )


def run(conn) -> None:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version, ddl in MIGRATIONS:
        if version <= current:
            continue
        conn.executescript(ddl)
        conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    seed(conn)
    conn.commit()          # seed's INSERTs must not leave a dangling txn
