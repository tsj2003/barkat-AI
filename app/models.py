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
PaidDrawer = Literal["cash", "bank"]          # part payment: abhi mila kis drawer me
SaudaKind = Literal[
    "sale", "return", "receipt", "payment",
    "purchase", "purchase_return", "contra",
    "stock_in", "stock_adjust",
]
PartyStatus = Literal["resolved", "unresolved", "ambiguous"]
SkuStatus = Literal["resolved", "unlisted", "ambiguous"]
RateSource = Literal["spoken", "last_rate"]

# Kinds that move money without items. Contra has no party either.
MONEY_KINDS = ("receipt", "payment", "contra")
# Kinds that move goods (and thus touch stock when the SKU is tracked)
GOODS_KINDS = ("sale", "return", "purchase", "purchase_return")


# ---------------------------------------------------------------- sauda


class SaudaLine(BaseModel):
    raw_name: str                      # what the shop's mouth said: "bag"
    qty: float = 0.0
    unit: str | None = None            # spoken unit, if heard
    rate: float | None = None          # None => a question, never an invention
    rate_source: RateSource | None = None
    wanted_last_rate: bool = False     # "kal wala" / "purana rate"
    gst_rate: float | None = None      # owner override; None = HSN/sku default
    hsn: str = ""                      # Tally-style: optional; owner/OCR, never guessed
    discount: float = 0.0              # chhoot ₹ on this line (not %)
    serials: list[str] = Field(default_factory=list)  # optional S/N(s) for this line


class PartyCandidate(BaseModel):
    id: str
    name: str


class SkuCandidate(BaseModel):
    id: str
    name: str
    brand: str = ""
    model: str = ""


class PartyRef(BaseModel):
    raw: str = ""
    id: str | None = None
    name: str = "(party?)"
    salutation: str = ""               # Mr / Ms / Dr / M/s … optional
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
    paid_paise: int = 0                # udhaar sale: abhi mila (down payment)
    paid_mode: PaidDrawer = "cash"     # wo paisa cash dibiya me ya UPI/bank me
    promised_when: str = ""            # "kal", "parso" — recorded, not acted on
    notes: str = ""                    # hitches verbatim: purana rate, sample...
    confidence: float = 0.0
    tax_inclusive: bool | None = None  # None = shop default (andar se)
    gst_bill: bool | None = None       # None = GST tax invoice; False = kachcha
    source_bill_no: str = ""           # supplier invoice no (OCR/paste, never invented)
    source_bill_date: str = ""         # supplier invoice date
    # ---- stock slots (stock_in / stock_adjust, and tracked sale/purchase) --
    brand: str = ""                    # "Haier", "Fortune", "Century"
    model: str = ""                    # "LE32K666"
    batch_code: str = ""               # as printed; leading zeros sacred
    expiry: str = ""                   # ISO date, ya jaisa bola ("parso mahine")
    serials: list[str] = Field(default_factory=list)   # S/N list — kabhi invent nahi
    allow_overdraw: bool = False       # "phir bhi becho" — qty track sale only
    # Explicit place of supply (2-digit). Empty = derive from GSTIN / shop.
    place_of_supply: str = ""
    # Optional ship-to (empty + ship_same_as_bill → use party name/place).
    ship_same_as_bill: bool = True
    ship_name: str = ""
    ship_place: str = ""
    # Set when this sauda was born from a quotation. Stamp marks it converted.
    quotation_id: int | None = None


# ------------------------------------------------------------- the draft


class SkuRef(BaseModel):
    id: str | None = None              # None => unlisted/ambiguous, owner must decide
    name: str
    unit: str = "pcs"
    hsn: str = ""
    gst_rate: float = 18.0
    status: SkuStatus = "resolved"
    track: str = "qty"                 # qty | batch | serial — pad dropdown
    brand: str = ""
    model: str = ""
    stock_qty: float = 0.0             # godown me kitna (recommendation)
    candidates: list[SkuCandidate] = Field(default_factory=list)


class DraftLine(BaseModel):
    """One sauda line after matching + deterministic money."""
    raw_name: str
    sku: SkuRef
    qty: float
    rate: float | None = None          # rupees; None while question open
    discount: float = 0.0              # chhoot ₹
    taxable_paise: int = 0
    gst_amount_paise: int = 0
    cgst_paise: int = 0
    sgst_paise: int = 0
    igst_paise: int = 0
    line_total_paise: int = 0
    serials: list[str] = Field(default_factory=list)  # line S/N(s) for PDF/print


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
    paid_paise: int = 0               # goods bill: counter par abhi mila (down payment)
    paid_mode: PaidDrawer = "cash"    # down payment ka drawer (cash / UPI bank)
    balance_paise: int = 0            # grand - paid; udhaar par khaate ka trust
    promised_when: str = ""
    notes: str = ""
    totals: Totals
    questions: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    # stock draft fields (stock_in / stock_adjust / tracked goods)
    brand: str = ""
    model: str = ""
    batch_code: str = ""
    expiry: str = ""
    serials: list[str] = Field(default_factory=list)
    tax_inclusive: bool = True         # how this draft's money was computed
    gst_bill: bool = True              # False = kachcha BILL, GST 0, no tax paper
    source_bill_no: str = ""
    source_bill_date: str = ""
    allow_overdraw: bool = False       # qty-track sale: stock kam, owner ne HAAN diya
    ship_same_as_bill: bool = True
    ship_name: str = ""
    ship_place: str = ""


class HearBody(BaseModel):
    text: str = Field(min_length=1)
    lang_hint: str = "hi-en"


class LineEdit(BaseModel):
    index: int
    name: str | None = None            # re-matched against catalog
    qty: float | None = None
    rate: float | None = None          # rupees, from the owner's fingers
    gst_rate: float | None = None      # manual slab; omit = keep
    hsn: str | None = None             # optional HSN/SAC; blank = keep
    unit: str | None = None            # PCS / DOZ / BOX / NOS … GST UQC
    discount: float | None = None      # chhoot ₹
    serials: list[str] | None = None   # optional S/N(s) for THIS line only
    make_item: bool = False            # "+ naya banao": new SKU from raw_name
    sku_pick_id: str | None = None     # resolve SKU ambiguity on purpose
    drop: bool = False                 # "+ saaman" galti — row hatao


class PartyCreateBody(BaseModel):
    name: str = Field(min_length=1)
    place: str = ""
    gstin: str = ""
    opening: float = 0                 # opening khata ₹ (lena +ve)
    phone: str = ""
    salutation: str = ""


class SkuCreateBody(BaseModel):
    name: str = Field(min_length=1)
    unit: str = "pcs"
    hsn: str = ""
    gst_rate: float | None = None      # None -> catalog default
    aliases: list[str] = Field(default_factory=list)
    last_rate: float | None = None
    brand: str = ""
    model: str = ""
    track: str = "qty"                 # qty | batch | serial
    schedule: str = ""                 # medical: H / H1 / OTC flag
    thickness_mm: float | None = None
    length_ft: float | None = None
    width_ft: float | None = None
    barcode: str = ""
    reorder_qty: float = 0
    qty: float | None = None           # opening pieces; ledger move, not a silent qty write
    cost_rate: float | None = None     # purchase ₹ for opening value; never sale last_rate


class StockAdjustBody(BaseModel):
    """Stock room ginnti. business_id yahan nahi — doorkeeper ka book."""
    sku_id: str = Field(min_length=1)
    counted_qty: float
    note: str = Field(min_length=1)
    batch_code: str = ""
    serials: list[str] = Field(default_factory=list)
    godown_id: str = ""


class PhotoLineBody(BaseModel):
    """One confirmed row from a bill or product photo. Rate is integer paise."""
    name: str = Field(min_length=1, max_length=60)
    qty: str = Field(min_length=1, max_length=12)
    rate_paise: int | None = None
    hsn: str = ""
    barcode: str = ""
    unit: str = "pcs"
    batch_code: str = ""
    serials: list[str] = Field(default_factory=list)


class PhotoConfirmBody(BaseModel):
    """HAAN for a photo draft. The browser does not choose the tenant."""
    lines: list[PhotoLineBody] = Field(min_length=1, max_length=40)
    kind: str = "product"


class GodownCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class GodownRenameBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class StockTransferBody(BaseModel):
    """HAAN for a room-to-room move. Silent qty UPDATE mana hai."""
    sku_id: str = Field(min_length=1)
    qty: float
    from_godown_id: str = Field(min_length=1)
    to_godown_id: str = Field(min_length=1)
    note: str = Field(min_length=1)
    batch_code: str = ""
    serials: list[str] = Field(default_factory=list)


class ShopBody(BaseModel):
    legal_name: str = Field(min_length=1)
    trade_name: str = ""
    owner_name: str = ""
    address1: str = ""
    address2: str = ""
    city: str = ""
    pincode: str = ""
    gstin: str = ""
    pan: str = ""
    phone: str = ""
    email: str = ""
    state_code: str = "07"
    invoice_prefix: str = "BOL"
    upi_id: str = ""
    trade: str = "general"             # general | kirana | electronics | medical | plywood
    tax_inclusive: bool = True
    default_gst: float = 18
    fy_start_month: int = 4
    invoice_paper: str = "a4_classic"  # a4_classic | thermal_3inch
    bank_name: str = ""
    bank_account_name: str = ""
    bank_account_no: str = ""
    bank_account_type: str = ""  # ca | cc | sb | blank
    bank_ifsc: str = ""
    invoice_terms: str = ""


class SignupBody(BaseModel):
    shop_name: str = Field(min_length=1)          # legal / invoice name
    trade_name: str = ""
    owner_name: str = ""
    address1: str = ""
    address2: str = ""
    city: str = ""
    pincode: str = ""
    state_code: str = "07"
    phone: str
    email: str = ""
    gstin: str = ""
    pan: str = ""
    upi_id: str = ""                              # personal VPA; QR photo alag
    has_upi_qr: bool = False                      # business QR photo aayegi
    trade: str = "general"
    invoice_prefix: str = ""
    tax_inclusive: bool = True
    default_gst: float = 18
    pin: str


class LoginBody(BaseModel):
    phone: str
    pin: str


class EditBody(BaseModel):
    party_raw: str | None = None       # re-match; may pair with pick/create below
    party_pick_id: str | None = None   # resolve an ambiguity on purpose
    create_party: bool = False         # new ledger ONLY on explicit owner say-so
    party_state_code: str | None = None  # place of supply (02-digit GST state)
    party_salutation: str | None = None  # Mr / Ms / Dr / M/s …
    ship_same_as_bill: bool | None = None
    ship_name: str | None = None
    ship_place: str | None = None
    lines: list[LineEdit] = Field(default_factory=list)
    pay_mode: PayMode | None = None
    kind: SaudaKind | None = None
    amount: float | None = None        # money kinds — the owner's fingers fix it
    paid: float | None = None          # udhaar sale — abhi kitna mila (rupees)
    paid_mode: PaidDrawer | None = None  # wo paisa cash ya UPI/bank
    notes: str | None = None
    # stock draft edits — owner's mouth/fingers, never the model's invention
    brand: str | None = None
    model: str | None = None
    batch_code: str | None = None
    expiry: str | None = None
    serials: list[str] | None = None   # paste/typed serials replace the set
    tax_inclusive: bool | None = None  # andar se vs upar se jodo
    gst_bill: bool | None = None       # GST tax invoice vs bina-GST kachcha
    allow_overdraw: bool | None = None  # stock kam, phir bhi HAAN


class AdmitItemBody(BaseModel):
    """Owner confirmed a spoken item that was not in the list.

    Rate is rupees, same as a line edit. The bill's money stays paise.
    This confirm adds the stock row. It does not stamp a sale.
    """
    name: str = ""
    qty: float | None = None
    rate: float | None = None
    serials: list[str] = Field(default_factory=list)
    batch_code: str = ""
    line_index: int = 0
    hsn: str = ""
    unit: str = ""
    gst_rate: float | None = None


class AdmitItemOut(BaseModel):
    draft: DraftOut
    bill_pending: bool                 # sale still open — HAAN is a second confirm
    sku_id: str
    stock_qty: float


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
    party_name: str = ""
    party_phone: str = ""
    party_id: str = ""
    stock_moved: bool = False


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


class BillRowOut(BaseModel):
    """One row on the previous-bills list (all dates)."""
    instrument_id: int
    number: str
    dated: str
    kind: SaudaKind
    pay_mode: PayMode
    party: str
    party_id: str = ""
    party_phone: str = ""
    grand_total_paise: int
    pdf_url: str = ""
    can_edit: bool = False
    edit_block: str = ""


class BillsHistoryOut(BaseModel):
    bills: list[BillRowOut]
    total: int


class BillDetailOut(BaseModel):
    instrument_id: int
    number: str
    dated: str
    kind: SaudaKind
    pay_mode: PayMode
    grand_total_paise: int
    pdf_url: str = ""
    can_edit: bool = False
    edit_block: str = ""
    party_phone: str = ""
    draft: DraftOut


class ReviseBody(BaseModel):
    """HAAN on an existing sale: apply this OPEN draft onto the old number."""
    draft_id: int


class SlipLineOut(BaseModel):
    name: str
    qty: str
    amount_paise: int


class SlipOut(BaseModel):
    """Counter slip. Paise are the stamped bill's paise, not a second tax pass."""
    instrument_id: int
    number: str
    dated: str
    shop_name: str
    pay_mode: str
    lines: list[SlipLineOut]
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    igst_paise: int
    round_off_paise: int
    grand_total_paise: int
    upi_uri: str = ""
    payment_status: str = "none"
    payment_confirmed: bool = False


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
    phone: str = ""
    balance_paise: int
    outstanding_udhaar_paise: int
    aging: dict[str, int] = Field(default_factory=dict)
    lines: list[KhataLedgerLine]


class WhatsappHisaabOut(BaseModel):
    party_id: str
    name: str
    text: str
    wa_url: str


class MonthPulseOut(BaseModel):
    month: str                         # 2026-08
    becha_paise: int                   # sales this month
    khareeda_paise: int                # purchases this month
    aaya_paise: int                    # receipts
    diya_paise: int                    # payments
    lena_paise: int                    # open udhaar across parties

