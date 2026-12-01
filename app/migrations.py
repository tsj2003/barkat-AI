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
    (
        4,
        """
-- v4: the doorkeeper era. Nothing is hardcoded Junia anymore — every book
-- carries its own slug (login -> file mapping), and a bill can carry a
-- UPI QR. The legacy default book keeps slug 'junia'.
ALTER TABLE shop ADD COLUMN upi_id TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN slug    TEXT NOT NULL DEFAULT '';
UPDATE shop SET slug = 'junia' WHERE id = 1 AND slug = '';
""",
    ),
    (
        5,
        """
-- v5: PRODUCTION INVENTORY. Four trades, one engine. Shop identity gains
-- a trade (data, not code); skus gain tracking shape; stock lives in
-- lots (batch/expiry), serials (unique units), and an append-only moves
-- ledger. skus.qty stays the running total and MUST equal rebuild_qty.
ALTER TABLE shop ADD COLUMN trade TEXT NOT NULL DEFAULT 'kirana'
    CHECK (trade IN ('kirana','electronics','medical','plywood'));

ALTER TABLE skus ADD COLUMN brand        TEXT NOT NULL DEFAULT '';
ALTER TABLE skus ADD COLUMN model        TEXT NOT NULL DEFAULT '';
ALTER TABLE skus ADD COLUMN track        TEXT NOT NULL DEFAULT 'qty'
    CHECK (track IN ('qty','batch','serial'));
ALTER TABLE skus ADD COLUMN thickness_mm REAL;
ALTER TABLE skus ADD COLUMN length_ft    REAL;
ALTER TABLE skus ADD COLUMN width_ft     REAL;
ALTER TABLE skus ADD COLUMN schedule     TEXT NOT NULL DEFAULT '';

CREATE TABLE stock_lots (
    id         INTEGER PRIMARY KEY,
    sku_id     TEXT NOT NULL REFERENCES skus(id),
    batch_code TEXT NOT NULL,              -- as printed; leading zeros sacred
    mfg        TEXT NOT NULL DEFAULT '',   -- ISO date or empty
    expiry     TEXT NOT NULL DEFAULT '',
    qty        REAL NOT NULL,              -- remaining
    UNIQUE (sku_id, batch_code)
);

CREATE TABLE stock_serials (
    id          INTEGER PRIMARY KEY,
    sku_id      TEXT NOT NULL REFERENCES skus(id),
    serial_code TEXT NOT NULL COLLATE NOCASE,  -- S/N case-bhed nahi karta
    lot_id      INTEGER REFERENCES stock_lots(id),
    status      TEXT NOT NULL CHECK (status IN ('in','sold','void')),
    UNIQUE (sku_id, serial_code)           -- do Haier LED, ek S/N — kabhi nahi
);

CREATE TABLE stock_moves (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    sku_id        TEXT NOT NULL,
    qty           REAL NOT NULL,           -- + aaya, - gaya
    reason        TEXT NOT NULL CHECK (reason IN
                    ('opening','purchase','sale','return',
                     'purchase_return','adjust','ocr','speak')),
    batch_code    TEXT NOT NULL DEFAULT '',
    serial_code   TEXT NOT NULL DEFAULT '',
    instrument_id INTEGER,
    note          TEXT NOT NULL DEFAULT '',
    utterance_id  INTEGER
);

-- purani qty ko moves ki duniya me layein — warna rebuild_qty toot jata
INSERT INTO stock_moves (sku_id, qty, reason)
    SELECT id, qty, 'opening' FROM skus WHERE qty IS NOT NULL;
""",
    ),
    (
        6,
        """
-- v6: TAX-INCLUSIVE bill + poora invoice registration. Jo bhav bola wahi
-- KUL hai — GST uske andar se (Indian counter default). Paper par sab
-- dikhta hai: taxable, CGST, SGST/IGST, round off, grand.
ALTER TABLE shop ADD COLUMN trade_name    TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN owner_name    TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN address1      TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN address2      TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN pincode       TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN email         TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN pan           TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN tax_inclusive INTEGER NOT NULL DEFAULT 1;
ALTER TABLE shop ADD COLUMN default_gst   REAL NOT NULL DEFAULT 18;
ALTER TABLE shop ADD COLUMN logo_path     TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        7,
        """
-- v7: part payment. "500 ka maal, 300 abhi, 200 baad" — udhaar sale par
-- jo counter par mila wo cash drawer me, baaki khaate par trust. paid_paise
-- = abhi mila (down payment); khata net (grand - paid), settlement bhi
-- likhi jaati hai taaki aging/FIFO purani tarah chale.
ALTER TABLE instruments ADD COLUMN paid_paise INTEGER NOT NULL DEFAULT 0;
""",
    ),
    (
        8,
        """
-- v8: part payment ka drawer. 300 abhi cash aa sakta hai ya UPI/bank —
-- default cash (dukaan ki aam reality). paid_mode sirf cash|bank.
ALTER TABLE instruments ADD COLUMN paid_mode TEXT NOT NULL DEFAULT 'cash'
    CHECK (paid_mode IN ('cash', 'bank'));
""",
    ),
    (
        9,
        """
-- v9: dukaan OS — barcode billing, low-stock, e-way slip (paper, NIC nahi).
ALTER TABLE skus ADD COLUMN barcode TEXT NOT NULL DEFAULT '';
ALTER TABLE skus ADD COLUMN reorder_qty REAL NOT NULL DEFAULT 0;
CREATE TABLE eway_slips (
    id             INTEGER PRIMARY KEY,
    instrument_id  INTEGER NOT NULL REFERENCES instruments(id),
    vehicle        TEXT NOT NULL DEFAULT '',
    transporter    TEXT NOT NULL DEFAULT '',
    from_place     TEXT NOT NULL DEFAULT '',
    to_place       TEXT NOT NULL DEFAULT '',
    distance_km    REAL NOT NULL DEFAULT 0,
    pdf_path       TEXT NOT NULL DEFAULT ''
);
""",
    ),
    (
        10,
        """
-- v10: CA/owner handoff — imported IRN/EWB (user-supplied, Bol nahi ghadta).
CREATE TABLE external_compliance (
    instrument_id  INTEGER PRIMARY KEY REFERENCES instruments(id),
    status         TEXT NOT NULL DEFAULT 'NOT_SUBMITTED'
                   CHECK (status IN (
                       'NOT_REQUIRED','NOT_SUBMITTED','USER_SUBMITTED',
                       'EXTERNAL_IRN_IMPORTED','EXTERNAL_EWB_IMPORTED',
                       'EXTERNAL_BOTH_IMPORTED')),
    irn            TEXT NOT NULL DEFAULT '',
    ack_no         TEXT NOT NULL DEFAULT '',
    ack_date       TEXT NOT NULL DEFAULT '',
    signed_qr      TEXT NOT NULL DEFAULT '',
    ewb_number     TEXT NOT NULL DEFAULT '',
    ewb_date       TEXT NOT NULL DEFAULT '',
    source         TEXT NOT NULL DEFAULT 'user_import',
    imported_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
""",
    ),
    (
        11,
        """
-- v11: party opening khata (lena +ve). Discount lives on sauda_json, not here.
ALTER TABLE parties ADD COLUMN opening_paise INTEGER NOT NULL DEFAULT 0;
""",
    ),
    (
        12,
        """
-- v12: compliance layer — onboarding + encrypted secrets + jobs.
-- Live IRP only when operator credentials exist. Fake IRN nahi.
CREATE TABLE compliance_onboarding (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    state       TEXT NOT NULL DEFAULT 'DRAFT',
    gstin       TEXT NOT NULL DEFAULT '',
    environment TEXT NOT NULL DEFAULT 'sandbox',
    otp_sent_at TEXT NOT NULL DEFAULT '',
    otp_tries   INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
INSERT INTO compliance_onboarding (id) VALUES (1);

CREATE TABLE provider_secrets (
    kind        TEXT PRIMARY KEY,
    nonce_b64   TEXT NOT NULL,
    ct_b64      TEXT NOT NULL,
    key_version INTEGER NOT NULL DEFAULT 1,
    updated_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE compliance_jobs (
    id              INTEGER PRIMARY KEY,
    job_type        TEXT NOT NULL,
    number          TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'QUEUED'
                    CHECK (status IN ('QUEUED','PROCESSING','SUCCESS','FAILED',
                                      'UNKNOWN','DEAD')),
    error_class     TEXT NOT NULL DEFAULT '',
    error_message   TEXT NOT NULL DEFAULT '',
    attempt_count   INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT NOT NULL DEFAULT '',
    correlation_id  TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_cjobs_number ON compliance_jobs(number);
""",
    ),
    (
        13,
        """
-- v13: GST registrations, audit. Plan/RBAC live in accounts.db.
CREATE TABLE gst_registrations (
    id                INTEGER PRIMARY KEY,
    gstin             TEXT NOT NULL UNIQUE,
    legal_name        TEXT NOT NULL DEFAULT '',
    state_code        TEXT NOT NULL DEFAULT '',
    address           TEXT NOT NULL DEFAULT '',
    einvoice_enabled  INTEGER NOT NULL DEFAULT 0,
    ewb_enabled       INTEGER NOT NULL DEFAULT 0,
    updated_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE audit_log (
    id              INTEGER PRIMARY KEY,
    actor           TEXT NOT NULL DEFAULT '',
    action          TEXT NOT NULL,
    entity          TEXT NOT NULL DEFAULT '',
    entity_id       TEXT NOT NULL DEFAULT '',
    correlation_id  TEXT NOT NULL DEFAULT '',
    meta_json       TEXT NOT NULL DEFAULT '{}',
    ts              TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_audit_ts ON audit_log(ts);
""",
    ),
    (
        14,
        """
-- v14: business-account UPI often has no VPA — dukaan QR ki photo
-- bill par chhapti hai. Personal UPI ID ab bhi pehla rasta.
ALTER TABLE shop ADD COLUMN upi_qr_path TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        15,
        """
-- v15: free-launch invoice paper — A4 classic / thermal 3", bank, terms.
ALTER TABLE shop ADD COLUMN invoice_paper TEXT NOT NULL DEFAULT 'a4_classic';
ALTER TABLE shop ADD COLUMN bank_name TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN bank_account_name TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN bank_account_no TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN bank_ifsc TEXT NOT NULL DEFAULT '';
ALTER TABLE shop ADD COLUMN invoice_terms TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        16,
        """
-- v16: free billing — trade may be 'general' (any dukaan). SQLite cannot
-- ALTER a column CHECK, so rebuild shop with the widened constraint.
PRAGMA foreign_keys = OFF;
CREATE TABLE shop_v16 (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    legal_name TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    gstin TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    state_code TEXT NOT NULL DEFAULT '07',
    invoice_prefix TEXT NOT NULL DEFAULT 'JUNIA',
    fy_start_month INTEGER NOT NULL DEFAULT 4,
    upi_id TEXT NOT NULL DEFAULT '',
    slug TEXT NOT NULL DEFAULT '',
    trade TEXT NOT NULL DEFAULT 'general'
        CHECK (trade IN ('general','kirana','electronics','medical','plywood')),
    trade_name TEXT NOT NULL DEFAULT '',
    owner_name TEXT NOT NULL DEFAULT '',
    address1 TEXT NOT NULL DEFAULT '',
    address2 TEXT NOT NULL DEFAULT '',
    pincode TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    pan TEXT NOT NULL DEFAULT '',
    tax_inclusive INTEGER NOT NULL DEFAULT 1,
    default_gst REAL NOT NULL DEFAULT 18,
    logo_path TEXT NOT NULL DEFAULT '',
    upi_qr_path TEXT NOT NULL DEFAULT '',
    invoice_paper TEXT NOT NULL DEFAULT 'a4_classic',
    bank_name TEXT NOT NULL DEFAULT '',
    bank_account_name TEXT NOT NULL DEFAULT '',
    bank_account_no TEXT NOT NULL DEFAULT '',
    bank_ifsc TEXT NOT NULL DEFAULT '',
    invoice_terms TEXT NOT NULL DEFAULT ''
);
INSERT INTO shop_v16 SELECT
    id, legal_name, city, gstin, phone, state_code, invoice_prefix, fy_start_month,
    upi_id, slug, trade, trade_name, owner_name, address1, address2, pincode,
    email, pan, tax_inclusive, default_gst, logo_path, upi_qr_path,
    invoice_paper, bank_name, bank_account_name, bank_account_no, bank_ifsc,
    invoice_terms
FROM shop;
DROP TABLE shop;
ALTER TABLE shop_v16 RENAME TO shop;
PRAGMA foreign_keys = ON;
""",
    ),
    (
        17,
        """
-- v17: RAG index — FTS5 over shop chunks (sku/party/gold/faq). No balances.
CREATE VIRTUAL TABLE rag_chunks USING fts5(
    chunk_id UNINDEXED,
    kind UNINDEXED,
    entity_id UNINDEXED,
    title UNINDEXED,
    body,
    meta_json UNINDEXED,
    tokenize = 'unicode61'
);
CREATE TABLE rag_meta (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL DEFAULT ''
);
""",
    ),
    (
        18,
        """
-- v18: party phone + salutation so New Bill can reuse a saved customer.
ALTER TABLE parties ADD COLUMN phone TEXT NOT NULL DEFAULT '';
ALTER TABLE parties ADD COLUMN salutation TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        19,
        """
-- v19: shop bank account type — current / savings (invoice A/C line).
ALTER TABLE shop ADD COLUMN bank_account_type TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        20,
        """
-- v20: godowns (Warehouse analog) + bin cache. stock_moves stays the
-- ONE ledger — transfer_in/out are new reasons, not a second engine.
-- Default room 'main' is the shop counter; extra rooms are optional.
PRAGMA foreign_keys = OFF;

CREATE TABLE godowns (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
INSERT INTO godowns (id, name, is_default) VALUES ('main', 'Main', 1);

CREATE TABLE stock_moves_v20 (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    sku_id        TEXT NOT NULL,
    qty           REAL NOT NULL,
    reason        TEXT NOT NULL CHECK (reason IN
                    ('opening','purchase','sale','return',
                     'purchase_return','adjust','ocr','speak',
                     'transfer_in','transfer_out')),
    batch_code    TEXT NOT NULL DEFAULT '',
    serial_code   TEXT NOT NULL DEFAULT '',
    instrument_id INTEGER,
    note          TEXT NOT NULL DEFAULT '',
    utterance_id  INTEGER,
    godown_id     TEXT NOT NULL DEFAULT 'main'
);
INSERT INTO stock_moves_v20 (
    id, ts, sku_id, qty, reason, batch_code, serial_code,
    instrument_id, note, utterance_id, godown_id)
SELECT id, ts, sku_id, qty, reason, batch_code, serial_code,
    instrument_id, note, utterance_id, 'main'
FROM stock_moves;
DROP TABLE stock_moves;
ALTER TABLE stock_moves_v20 RENAME TO stock_moves;
CREATE INDEX idx_stock_moves_sku_godown ON stock_moves(sku_id, godown_id);

CREATE TABLE stock_lots_v20 (
    id         INTEGER PRIMARY KEY,
    sku_id     TEXT NOT NULL REFERENCES skus(id),
    godown_id  TEXT NOT NULL DEFAULT 'main',
    batch_code TEXT NOT NULL,
    mfg        TEXT NOT NULL DEFAULT '',
    expiry     TEXT NOT NULL DEFAULT '',
    qty        REAL NOT NULL,
    UNIQUE (sku_id, godown_id, batch_code)
);
INSERT INTO stock_lots_v20 (id, sku_id, godown_id, batch_code, mfg, expiry, qty)
SELECT id, sku_id, 'main', batch_code, mfg, expiry, qty FROM stock_lots;
DROP TABLE stock_lots;
ALTER TABLE stock_lots_v20 RENAME TO stock_lots;

ALTER TABLE stock_serials ADD COLUMN godown_id TEXT NOT NULL DEFAULT 'main';

CREATE TABLE stock_bins (
    sku_id    TEXT NOT NULL,
    godown_id TEXT NOT NULL,
    qty       REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (sku_id, godown_id)
);
INSERT INTO stock_bins (sku_id, godown_id, qty)
SELECT sku_id, godown_id, COALESCE(SUM(qty), 0)
FROM stock_moves
GROUP BY sku_id, godown_id;

PRAGMA foreign_keys = ON;
""",
    ),
    (
        21,
        """
-- v21: quotations (not instruments — no stock/khata until convert+HAAN),
-- sync idempotency acks, created_by on instruments.
CREATE TABLE quotations (
    id                       INTEGER PRIMARY KEY,
    number                   TEXT NOT NULL UNIQUE,
    fy_year                  INTEGER NOT NULL,
    status                   TEXT NOT NULL DEFAULT 'draft'
                             CHECK (status IN (
                                 'draft','sent','accepted','expired',
                                 'cancelled','converted')),
    party_id                 TEXT REFERENCES parties(id),
    party_name               TEXT NOT NULL DEFAULT '',
    party_place              TEXT NOT NULL DEFAULT '',
    party_gstin              TEXT NOT NULL DEFAULT '',
    party_state_code         TEXT NOT NULL DEFAULT '07',
    dated                    TEXT NOT NULL,
    valid_until              TEXT NOT NULL DEFAULT '',
    lines_json               TEXT NOT NULL,
    notes                    TEXT NOT NULL DEFAULT '',
    taxable_paise            INTEGER NOT NULL,
    cgst_paise               INTEGER NOT NULL,
    sgst_paise               INTEGER NOT NULL,
    igst_paise               INTEGER NOT NULL,
    round_off_paise          INTEGER NOT NULL,
    grand_total_paise        INTEGER NOT NULL,
    converted_instrument_id  INTEGER REFERENCES instruments(id),
    converted_draft_id       INTEGER,
    created_by               TEXT NOT NULL DEFAULT '',
    created_ts               TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    updated_ts               TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX idx_quotations_status ON quotations(status);
CREATE INDEX idx_quotations_dated ON quotations(dated);

CREATE TABLE quote_seq (
    fy_year INTEGER PRIMARY KEY,
    last    INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE sync_acks (
    idempotency_key TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    result_json     TEXT NOT NULL,
    created_ts      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

ALTER TABLE instruments ADD COLUMN created_by TEXT NOT NULL DEFAULT '';
""",
    ),
    (
        22,
        """
-- v22: UPI collect intent. Showing a QR does not mark this paid.
CREATE TABLE payment_intents (
    id              INTEGER PRIMARY KEY,
    instrument_id   INTEGER NOT NULL,
    bill_number     TEXT NOT NULL,
    shop_slug       TEXT NOT NULL DEFAULT '',
    amount_paise    INTEGER NOT NULL,
    upi_uri         TEXT NOT NULL DEFAULT '',
    provider        TEXT NOT NULL DEFAULT '',
    provider_ref    TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','paid','unknown')),
    created_ts      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX idx_pay_intent_bill ON payment_intents(bill_number);
""",
    ),
    (
        23,
        """
-- v23: plan modules. Repeat bills are drafts until HAAN.
CREATE TABLE IF NOT EXISTS expenses (
    id            INTEGER PRIMARY KEY,
    spent_on      TEXT NOT NULL,
    category      TEXT NOT NULL,
    amount_paise  INTEGER NOT NULL,
    note          TEXT NOT NULL DEFAULT '',
    pay_mode      TEXT NOT NULL DEFAULT 'cash',
    status        TEXT NOT NULL DEFAULT 'open'
                  CHECK (status IN ('open', 'void')),
    created_ts    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS recurring_bills (
    id            INTEGER PRIMARY KEY,
    spoken        TEXT NOT NULL,
    every_days    INTEGER NOT NULL,
    next_on       TEXT NOT NULL,
    active        INTEGER NOT NULL DEFAULT 1,
    last_draft_id INTEGER,
    created_ts    TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS loyalty_ledger (
    id          INTEGER PRIMARY KEY,
    party_id    TEXT NOT NULL,
    points      INTEGER NOT NULL,
    reason      TEXT NOT NULL,
    bill_number TEXT NOT NULL DEFAULT '',
    created_ts  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_loyalty_bill
    ON loyalty_ledger(bill_number) WHERE bill_number != '';

CREATE TABLE IF NOT EXISTS shop_messages (
    id         INTEGER PRIMARY KEY,
    body       TEXT NOT NULL,
    created_ts TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
""",
    ),
    (
        24,
        """
-- v24: opening cost on the same stock ledger. NULL = cost unknown.
-- Sale last_rate is never copied into this column.
ALTER TABLE stock_moves ADD COLUMN unit_cost_paise INTEGER;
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


def _pg_user_version(conn) -> int:
    from app.db_engine import table_exists

    if not table_exists(conn, "schema_meta"):
        return 0
    row = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'user_version'"
    ).fetchone()
    return int(row[0]) if row else 0


def _pg_set_version(conn, version: int) -> None:
    conn.execute(
        "INSERT INTO schema_meta (key, value) VALUES ('user_version', ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (str(version),),
    )


def run(conn, seed_catalog: bool = True) -> None:
    """Walk the schema to HEAD. The legacy default book keeps the Junia
    seed; every fresh signup book starts EMPTY — blank identity, no
    catalog. The owner's own mouth fills it (Kitab room)."""
    dialect = getattr(conn, "bol_dialect", "sqlite")
    if dialect == "postgres":
        from app.schema_postgres import SHOP_HEAD_DDL, SHOP_HEAD_VERSION

        current = _pg_user_version(conn)
        if current < SHOP_HEAD_VERSION:
            conn.executescript(SHOP_HEAD_DDL)
            _pg_set_version(conn, SHOP_HEAD_VERSION)
            current = SHOP_HEAD_VERSION
        for version, ddl in MIGRATIONS:
            if version <= current:
                continue
            conn.executescript(ddl)
            _pg_set_version(conn, version)
    else:
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        for version, ddl in MIGRATIONS:
            if version <= current:
                continue
            conn.executescript(ddl)
            conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
    if seed_catalog:
        seed(conn)
    else:
        conn.execute(
            "INSERT OR IGNORE INTO shop (id, legal_name, invoice_prefix)"
            " VALUES (1, '', 'BOL')"
        )
    conn.commit()          # seed's INSERTs must not leave a dangling txn
