/** Shared API contracts — mirror backend Pydantic models. */

export type Role =
  | "OWNER"
  | "ADMIN"
  | "ACCOUNTANT"
  | "MUNIM"
  | "SALES"
  | "PURCHASE"
  | "INVENTORY"
  | "VIEWER"
  | "CA";

export interface UserOut {
  id: string;
  name: string;
  phone?: string | null;
  email?: string | null;
  has_pin: boolean;
}

export interface BranchOut {
  id: string;
  business_id: string;
  name: string;
  is_default: boolean;
}

export interface BusinessOut {
  id: string;
  slug: string;
  legal_name: string;
  trade_type?: string | null;
  role: Role;
  branches: BranchOut[];
}

export interface AuthMeOut {
  user: UserOut;
  businesses: BusinessOut[];
  active_business_id?: string | null;
  active_branch_id?: string | null;
  needs_onboarding: boolean;
  access_token?: string;
  token_type?: string;
  expires_in?: number;
}

export interface OtpRequestBody {
  phone: string;
}

export interface OtpVerifyBody {
  phone: string;
  code: string;
}

export interface GoogleAuthBody {
  id_token: string;
}

export interface DashboardSeriesPoint {
  bucket: string;
  amount_paise: number;
  bill_count: number;
}

export interface DashboardRecentBill {
  id: number;
  invoice_number: string;
  customer_name: string;
  total_paise: number;
  payment_status: string;
  dated: string;
}

export interface DashboardLowStock {
  product_id: string;
  name: string;
  current_quantity: number;
  min_quantity: number;
  unit?: string;
}

export interface DashboardPendingParty {
  party_id: string;
  name: string;
  outstanding_paise: number;
}

export interface DashboardOut {
  business_id?: string;
  branch_id?: string | null;
  date?: string;
  business_name: string;
  sales_today_paise: number;
  bills_today: number;
  collected_today_paise?: number;
  pending_paise: number;
  pending_party_count?: number;
  credit_bills_today?: number;
  customer_count?: number;
  customers_new_this_month?: number;
  sku_count?: number;
  low_stock_count: number;
  sales_series?: DashboardSeriesPoint[];
  recent_bills?: DashboardRecentBill[];
  low_stock?: DashboardLowStock[];
  pending_parties?: DashboardPendingParty[];
}

export interface SalesTrendOut {
  business_id?: string;
  branch_id?: string | null;
  period: string;
  days: number;
  series: DashboardSeriesPoint[];
}

export interface BusinessType {
  id: string;
  label_hi: string;
  label_en: string;
}

export interface PartyRef {
  id: string;
  name: string;
  salutation?: string;
  place?: string;
  gstin?: string;
  state_code?: string;
}

export interface DraftLine {
  raw_name?: string;
  name?: string;
  unit?: string | null;
  sku?: {
    id?: string;
    name?: string;
    hsn?: string;
    gst_rate?: number;
    unit?: string;
    track?: string;
    status?: string;
  };
  qty: number;
  rate?: number | null;
  gst_rate?: number | null;
  discount?: number;
  line_total_paise?: number;
  hsn?: string;
  sku_id?: string | null;
  serials?: string[];
}

export interface Totals {
  taxable_paise: number;
  cgst_paise: number;
  sgst_paise: number;
  igst_paise: number;
  grand_total_paise: number;
}

export interface AdmitItemOut {
  draft: DraftOut;
  bill_pending: boolean;
  sku_id: string;
  stock_qty: number;
}

export interface DraftOut {
  draft_id: number;
  utterance_id: number;
  spoken: string;
  extractor: "rules" | "llm";
  kind: string;
  party: PartyRef;
  lines: DraftLine[];
  pay_mode: string;
  amount_paise: number;
  paid_paise: number;
  balance_paise: number;
  notes: string;
  totals: Totals;
  questions: string[];
  confidence: number;
  serials?: string[];
  batch_code?: string;
  gst_bill: boolean;
  tax_inclusive?: boolean;
  ship_same_as_bill?: boolean;
  ship_name?: string;
  ship_place?: string;
}

export interface SlipLineOut {
  name: string;
  qty: string;
  amount_paise: number;
}

export interface SlipOut {
  instrument_id: number;
  number: string;
  dated: string;
  shop_name: string;
  pay_mode: string;
  lines: SlipLineOut[];
  taxable_paise: number;
  cgst_paise: number;
  sgst_paise: number;
  igst_paise: number;
  round_off_paise: number;
  grand_total_paise: number;
  upi_uri: string;
  payment_status: string;
  payment_confirmed: boolean;
}

export interface DayCloseOut {
  dated: string;
  cash_stamped_paise: number;
  counted_cash_paise: number;
  difference_paise: number;
  note: string;
  already_closed: boolean;
}

export interface DibiyaOut {
  date: string;
  cash_paise: number;
  udhaar_paise: number;
  bank_paise: number;
  count: number;
  last_close: DayCloseOut | null;
  closed_today: boolean;
}

export interface StampOut {
  instrument_id: number;
  number: string;
  dated: string;
  kind: string;
  pay_mode: string;
  grand_total_paise: number;
  pdf_url: string;
  already_stamped: boolean;
  party_name?: string;
  party_phone?: string;
  party_id?: string;
  stock_moved?: boolean;
  khata?: {
    entry_type: "debit" | "credit";
    amount_paise: number;
    balance_after_paise: number;
    text: string;
  } | null;
}

export interface BillRowOut {
  instrument_id: number;
  number: string;
  dated: string;
  kind: string;
  pay_mode: string;
  party: string;
  party_id?: string;
  party_phone?: string;
  grand_total_paise: number;
  pdf_url?: string;
  can_edit: boolean;
  edit_block?: string;
}

export interface BillsHistoryOut {
  bills: BillRowOut[];
  total: number;
}

export interface BillDetailOut {
  instrument_id: number;
  number: string;
  dated: string;
  kind: string;
  pay_mode: string;
  grand_total_paise: number;
  pdf_url?: string;
  can_edit: boolean;
  edit_block?: string;
  party_phone?: string;
  draft: DraftOut;
}

export interface KhataListRow {
  party_id: string;
  name: string;
  place?: string;
  balance_paise: number;
}

export interface KhataListOut {
  total_balance_paise: number;
  parties: KhataListRow[];
}

export interface KhataLedgerLine {
  ts: string;
  entry_type: "debit" | "credit";
  amount_paise: number;
  balance_after_paise: number;
  number: string;
  dated: string;
  kind: string;
  pay_mode: string;
  text: string;
}

export interface KhataLedgerOut {
  party_id: string;
  name: string;
  place: string;
  phone?: string;
  balance_paise: number;
  outstanding_udhaar_paise: number;
  aging: Record<string, number>;
  lines: KhataLedgerLine[];
}

export interface StockLot {
  id?: number;
  batch_code: string;
  mfg?: string;
  expiry?: string;
  qty: number;
  godown_id?: string;
  expired?: boolean;
  expiry_soon?: boolean;
}

export interface StockBin {
  id: string;
  name: string;
  is_default?: boolean;
  qty: number;
}

export interface Godown {
  id: string;
  name: string;
  is_default?: boolean;
}

export interface StockMove {
  ts: string;
  qty: number;
  reason: string;
  batch_code?: string;
  serial_code?: string;
  note?: string;
  instrument_id?: number | null;
  godown_id?: string;
}

export interface StockRow {
  id: string;
  name: string;
  qty?: number | null;
  unit?: string | null;
  last_rate?: number | null;
  sale_rate?: number | null;
  hsn?: string | null;
  barcode?: string | null;
  reorder_qty?: number | null;
  track?: string | null;
  value_paise?: number | null;
  value_sourced?: boolean;
  unit_cost_paise?: number | null;
  expiry_flags?: number;
  lots?: StockLot[];
  serials_in?: number | string[];
  bins?: StockBin[];
}

export interface StockSkuDetail extends StockRow {
  brand?: string;
  model?: string;
  lots: StockLot[];
  serials_in: string[];
  moves: StockMove[];
  bins: StockBin[];
  godowns?: Godown[];
  value_method?: string;
}

export interface ShopProfile {
  legal_name: string;
  trade_name?: string;
  owner_name?: string;
  address1?: string;
  address2?: string;
  city?: string;
  pincode?: string;
  gstin?: string;
  pan?: string;
  phone?: string;
  email?: string;
  state_code?: string;
  invoice_prefix?: string;
  upi_id?: string;
  trade?: string;
  bank_name?: string;
  bank_account_name?: string;
  bank_account_no?: string;
  bank_account_type?: string;
  bank_ifsc?: string;
}

export type ApiError = { detail: string };

export interface QuoteLine {
  name: string;
  qty: number;
  rate: number;
  gst_rate?: number;
  hsn?: string;
  unit?: string;
  discount?: number;
  sku_id?: string | null;
  taxable_paise?: number;
  line_total_paise?: number;
}

export interface QuotationOut {
  id: number;
  number: string;
  status: string;
  party_id?: string | null;
  party_name: string;
  dated: string;
  valid_until?: string;
  notes?: string;
  lines: QuoteLine[];
  taxable_paise: number;
  cgst_paise: number;
  sgst_paise: number;
  igst_paise: number;
  grand_total_paise: number;
  converted_instrument_id?: number | null;
  converted_draft_id?: number | null;
  moves_stock: boolean;
  moves_khata: boolean;
  is_sale: boolean;
}

export interface QuotationsListOut {
  quotations: QuotationOut[];
  total: number;
}

export interface QuoteConvertOut {
  quotation: QuotationOut;
  draft: DraftOut;
  stamped: StampOut | null;
}

export interface ReportRow {
  [key: string]: string | number | boolean | null | undefined;
}

export interface ReportOut {
  kind: string;
  from?: string;
  to?: string;
  source?: string;
  includes_quotations?: boolean;
  totals: Record<string, number>;
  rows: ReportRow[];
  by_hsn?: ReportRow[];
}

export interface GstMoney {
  taxable_paise: number;
  cgst_paise: number;
  sgst_paise: number;
  igst_paise: number;
  grand_total_paise?: number;
}

export interface GstDocRow extends GstMoney {
  number: string;
  dated: string;
  party: string;
  gstin: string;
  pos_label?: string;
  grand_total_paise: number;
}

export interface GstReturnsOut {
  month: string;
  fp: string;
  gstin: string;
  privacy: string;
  gstr2b: string;
  b2b: GstDocRow[];
  b2c: Array<GstMoney & { pos: string; pos_label: string; rate: number; supply: string }>;
  hsn: Array<GstMoney & { hsn: string; rate: number; qty: number; uqc: string; desc?: string }>;
  purchases: Array<GstMoney & {
    number: string;
    dated: string;
    party: string;
    gstin: string;
    source_bill_no?: string;
    grand_total_paise: number;
  }>;
  gstr3b: {
    outward_taxable_paise: GstMoney;
    itc_books_paise: GstMoney;
    itc_is_gstr2b: boolean;
  };
}

export interface Gstr2bRow {
  invoice_no: string;
  gstin: string;
  status: "matched" | "mismatch" | "missing_in_books" | "missing_in_2b";
  books_number: string;
  delta_taxable_paise: number;
  books_taxable_paise: number | null;
  portal_taxable_paise: number | null;
}

export interface Gstr2bMatchOut {
  month: string;
  generates_2b: boolean;
  matched: number;
  mismatch: number;
  missing_in_books: number;
  missing_in_2b: number;
  rows: Gstr2bRow[];
}

export interface ComplianceOffer {
  number: string;
  provider_configured: boolean;
  eway_configured: boolean;
  einvoice: {
    status: string;
    offer: boolean;
    detail_code: string;
    irn: string;
    ack_no: string;
    ack_date: string;
    signed_qr_present: boolean;
    qr_url: string;
  };
  eway: {
    status: string;
    offer: boolean;
    show: boolean;
    over_threshold: boolean;
    threshold_paise: number;
    grand_total_paise: number;
    detail_code: string;
    ewb_number: string;
    ewb_date: string;
    defaults: { ship_to: string; from_place: string; distance_km: number };
  };
}

export interface MunimOut {
  answer: string;
  source: string;
  kind?: string;
  query?: boolean;
  facts?: Array<{ text?: string }>;
  cash_paise?: number;
  balance_paise?: number;
  qty?: number;
}
