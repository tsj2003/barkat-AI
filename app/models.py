"""Layer 0 — the commercial utterance.

A sauda is not a bag of NER entities. It is who, what, how many, at what
bhav, on what promise, when, and any hitch. The model (if any plug is on)
may propose party/item TEXT, qty, and rate hints — never money math.
Every *_paise field in this file is computed by app.gst in Python.

Conventions:
  - rates are rupees per unit (float ok while parsing)
  - all stored/returned money totals are INTEGER PAISE
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

PayMode = Literal["cash", "udhaar", "bank"]
SaudaKind = Literal[
    "sale", "return", "receipt", "payment",
    "purchase", "purchase_return", "contra",
]
PartyStatus = Literal["resolved", "unresolved", "ambiguous"]
RateSource = Literal["spoken", "last_rate"]

# Kinds that move money without items. Contra has no party either.
MONEY_KINDS = ("receipt", "payment", "contra")


# ---------------------------------------------------------------- sauda


class SaudaLine(BaseModel):
    raw_name: str                      # what the shop's mouth said: "bag"
    qty: float = 0.0
    unit: str | None = None            # spoken unit, if heard
    rate: float | None = None          # None => a question, never an invention
    rate_source: RateSource | None = None
    wanted_last_rate: bool = False     # "kal wala" / "purana rate"


class PartyCandidate(BaseModel):
    id: str
    name: str


class PartyRef(BaseModel):
    raw: str = ""
    id: str | None = None
    name: str = "(party?)"
    place: str = ""
    gstin: str = ""
    state_code: str = "07"
    status: PartyStatus = "unresolved"
    candidates: list[PartyCandidate] = Field(default_factory=list)


class Sauda(BaseModel):
    kind: SaudaKind = "sale"
    party: PartyRef = Field(default_factory=PartyRef)
    lines: list[SaudaLine] = Field(default_factory=list)
    pay_mode: PayMode = "cash"
    amount: float | None = None        # rupees for money kinds; never invented
    promised_when: str = ""            # "kal", "parso" — recorded, not acted on
    notes: str = ""                    # hitches verbatim: purana rate, sample...
    confidence: float = 0.0


# ------------------------------------------------------------- the draft


class SkuRef(BaseModel):
    id: str | None = None              # None => unlisted, owner must decide
    name: str
    unit: str = "pcs"
    hsn: str = ""
    gst_rate: float = 18.0
    status: Literal["resolved", "unlisted"] = "resolved"


class DraftLine(BaseModel):
    """One sauda line after matching + deterministic money."""
    raw_name: str
    sku: SkuRef
    qty: float
    rate: float | None = None          # rupees; None while question open
    taxable_paise: int = 0
    gst_amount_paise: int = 0
    line_total_paise: int = 0


class Totals(BaseModel):
    taxable_paise: int = 0
    cgst_paise: int = 0
    sgst_paise: int = 0
    igst_paise: int = 0
    round_off_paise: int = 0
    grand_total_paise: int = 0


class DraftOut(BaseModel):
    draft_id: int
    utterance_id: int
    spoken: str
    extractor: Literal["rules", "llm"]
    kind: SaudaKind
    party: PartyRef
    lines: list[DraftLine]
    pay_mode: PayMode
    amount_paise: int = 0              # money kinds only (receipt/payment/contra)
    promised_when: str = ""
    notes: str = ""
    totals: Totals
    questions: list[str] = Field(default_factory=list)
    confidence: float = 0.0


# ---------------------------------------------------------- wire bodies


class HearBody(BaseModel):
    text: str = Field(min_length=1)
    lang_hint: str = "hi-en"


class LineEdit(BaseModel):
    index: int
    name: str | None = None            # re-matched against catalog
    qty: float | None = None
    rate: float | None = None          # rupees, from the owner's fingers
    make_item: bool = False            # "+ naya banao": new SKU from raw_name


class PartyCreateBody(BaseModel):
    name: str = Field(min_length=1)
    place: str = ""
    gstin: str = ""


class SkuCreateBody(BaseModel):
    name: str = Field(min_length=1)
    unit: str = "pcs"
    hsn: str = ""
    gst_rate: float | None = None      # None -> catalog default
    aliases: list[str] = Field(default_factory=list)
    last_rate: float | None = None


class ShopBody(BaseModel):
    legal_name: str = Field(min_length=1)
    city: str = ""
    gstin: str = ""
    phone: str = ""
    state_code: str = "07"
    invoice_prefix: str = "JUNIA"
    fy_start_month: int = 4


class EditBody(BaseModel):
    party_raw: str | None = None       # re-match; may pair with pick/create below
    party_pick_id: str | None = None   # resolve an ambiguity on purpose
    create_party: bool = False         # new ledger ONLY on explicit owner say-so
    lines: list[LineEdit] = Field(default_factory=list)
    pay_mode: PayMode | None = None
    kind: SaudaKind | None = None
    amount: float | None = None        # money kinds — the owner's fingers fix it
    notes: str | None = None


# ------------------------------------------------------------ instruments


class KhataLineOut(BaseModel):
    entry_type: Literal["debit", "credit"]
    amount_paise: int
    balance_after_paise: int
    text: str                          # "Ramesh Hardware udhaar 17,240"


class StampOut(BaseModel):
    instrument_id: int
    number: str                        # JUNIA-2026-00001
    dated: str
    kind: SaudaKind
    pay_mode: PayMode
    grand_total_paise: int
    pdf_url: str
    khata: KhataLineOut | None = None
    already_stamped: bool = False      # true when the double-click hit the same bill


class TodayBill(BaseModel):
    instrument_id: int
    number: str
    party: str
    party_id: str = ""
    kind: SaudaKind
    pay_mode: PayMode
    grand_total_paise: int
    pdf_url: str = ""                  # empty when the kind needs no paper
    stamped_at: str


class TodayOut(BaseModel):
    date: str
    bills: list[TodayBill]
    cash_paise: int
    udhaar_paise: int
    bank_paise: int
    count: int


# ------------------------------------------------------------- day close


class CloseBody(BaseModel):
    counted_rupees: float              # what the dibiya actually holds
    note: str = ""


class DayCloseOut(BaseModel):
    dated: str
    cash_stamped_paise: int            # book cash from stamped instruments
    counted_cash_paise: int
    difference_paise: int              # counted - book; minus = kam hai
    note: str = ""
    already_closed: bool = False       # second POST on the same date


class DibiyaOut(BaseModel):
    date: str
    cash_paise: int
    udhaar_paise: int
    bank_paise: int
    count: int
    last_close: DayCloseOut | None = None
    closed_today: bool = False


# ----------------------------------------------------------------- khata


class KhataListRow(BaseModel):
    party_id: str
    name: str
    place: str
    balance_paise: int             # running khata — every bill moves it
    outstanding_udhaar_paise: int  # udhaar-only, net of return credits (FIFO)
    last_bill_number: str = ""
    last_bill_dated: str = ""
    aging: dict[str, int] = Field(default_factory=dict)   # "0-7"/"8-30"/"31-60"/"60+"


class KhataListOut(BaseModel):
    total_balance_paise: int
    parties: list[KhataListRow]


class KhataLedgerLine(BaseModel):
    ts: str
    entry_type: Literal["debit", "credit"]
    amount_paise: int
    balance_after_paise: int
    number: str                        # JUNIA-2026-00001
    dated: str
    kind: SaudaKind
    pay_mode: PayMode
    text: str                          # "JUNIA-2026-00001 · udhaar ₹15,200"


class KhataLedgerOut(BaseModel):
    party_id: str
    name: str
    place: str
    balance_paise: int
    outstanding_udhaar_paise: int
    aging: dict[str, int] = Field(default_factory=dict)
    lines: list[KhataLedgerLine]
