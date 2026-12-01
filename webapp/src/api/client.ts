import type {
  AuthMeOut,
  BusinessType,
  DashboardOut,
  SalesTrendOut,
  AdmitItemOut,
  DraftOut,
  GoogleAuthBody,
  KhataLedgerOut,
  KhataListOut,
  OtpRequestBody,
  OtpVerifyBody,
  StampOut,
  SlipOut,
  DibiyaOut,
  DayCloseOut,
  StockRow,
  StockSkuDetail,
  Godown,
  ShopProfile,
  BillDetailOut,
  BillsHistoryOut,
  QuotationOut,
  QuotationsListOut,
  QuoteConvertOut,
  QuoteLine,
  ReportOut,
  GstReturnsOut,
  Gstr2bMatchOut,
  ComplianceOffer,
  MunimOut,
} from "./types";

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (init.body && !headers.has("Content-Type") && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, {
    ...init,
    headers,
    credentials: "include",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail
              .map((d: { msg?: string }) => d.msg || JSON.stringify(d))
              .join("; ")
          : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data as T;
}

/** Decode any browser image blob → JPEG (max edge 1800). HEIC may fail → original. */
async function blobToJpeg(image: Blob): Promise<Blob> {
  const maxEdge = 1800;
  const drawToJpeg = (w0: number, h0: number, paint: (ctx: CanvasRenderingContext2D) => void) => {
    const scale = Math.min(1, maxEdge / Math.max(w0, h0, 1));
    const w = Math.max(1, Math.round(w0 * scale));
    const h = Math.max(1, Math.round(h0 * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    paint(ctx);
    return new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.9),
    );
  };

  try {
    if (typeof createImageBitmap === "function") {
      const bmp = await createImageBitmap(image);
      try {
        const out = await drawToJpeg(bmp.width, bmp.height, (ctx) => {
          ctx.drawImage(bmp, 0, 0, ctx.canvas.width, ctx.canvas.height);
        });
        if (out) return out;
      } finally {
        bmp.close();
      }
    }
  } catch {
    /* fall through to <img> */
  }

  try {
    const url = URL.createObjectURL(image);
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("image decode failed"));
      el.src = url;
    });
    URL.revokeObjectURL(url);
    const out = await drawToJpeg(img.naturalWidth || img.width, img.naturalHeight || img.height, (ctx) => {
      ctx.drawImage(img, 0, 0, ctx.canvas.width, ctx.canvas.height);
    });
    if (out) return out;
  } catch {
    /* keep original */
  }
  return image;
}

export const api = {
  ping: () => request<{ ok: boolean }>("/api/ping"),
  me: () =>
    request<AuthMeOut>("/api/auth/me", { signal: AbortSignal.timeout(20000) }),
  otpRequest: (body: OtpRequestBody) =>
    request<{ ok: boolean; cooldown_seconds: number; debug_code?: string }>(
      "/api/auth/otp/request",
      { method: "POST", body: JSON.stringify(body) },
    ),
  otpVerify: (body: OtpVerifyBody) =>
    request<AuthMeOut>("/api/auth/otp/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  emailOtpRequest: (body: { email: string }) =>
    request<{ ok: boolean; cooldown_seconds: number; debug_code?: string }>(
      "/api/auth/email/request",
      { method: "POST", body: JSON.stringify(body) },
    ),
  emailOtpVerify: (body: { email: string; code: string }) =>
    request<AuthMeOut>("/api/auth/email/verify", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  firebaseAuth: (body: { id_token: string }) =>
    request<AuthMeOut>("/api/auth/firebase", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  authProviders: () =>
    request<{
      phone: string;
      email: string;
      google: boolean;
      firebase: boolean;
    }>("/api/auth/providers"),
  google: (body: GoogleAuthBody) =>
    request<AuthMeOut>("/api/auth/google", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  logout: () =>
    request<{ ok: boolean }>("/api/auth/logout", { method: "POST", body: "{}" }),
  refresh: () =>
    request<{ access_token: string; token_type: string; expires_in: number }>(
      "/api/auth/refresh",
      { method: "POST", body: "{}" },
    ),
  dashboard: () => request<DashboardOut>("/api/dashboard"),
  salesTrend: (period = "7d") =>
    request<SalesTrendOut>(`/api/dashboard/sales-trend?period=${encodeURIComponent(period)}`),
  businessTypes: () => request<BusinessType[]>("/api/business-types"),
  createBusiness: (legal_name: string, trade_type = "") =>
    request<AuthMeOut>("/api/businesses", {
      method: "POST",
      body: JSON.stringify({ legal_name, trade_type }),
    }),
  selectBusiness: (business_id: string, branch_id?: string) =>
    request<AuthMeOut>("/api/businesses/select", {
      method: "POST",
      body: JSON.stringify({ business_id, branch_id }),
    }),
  hear: (text: string, lang_hint = "hi-en") =>
    request<DraftOut>("/api/hear", {
      method: "POST",
      body: JSON.stringify({ text, lang_hint }),
    }),
  appendHeard: (draftId: number, text: string, lang_hint = "hi-en") =>
    request<DraftOut>(`/api/drafts/${draftId}/append`, {
      method: "POST",
      body: JSON.stringify({ text, lang_hint }),
    }),
  stamp: (draft_id: number) =>
    request<StampOut>(`/api/drafts/${draft_id}/stamp`, {
      method: "POST",
      body: "{}",
    }),
  billsHistory: (q = "", limit = 50, offset = 0) =>
    request<BillsHistoryOut>(
      `/api/bills/history?q=${encodeURIComponent(q)}&limit=${limit}&offset=${offset}`,
    ),
  getBill: (id: number) => request<BillDetailOut>(`/api/bills/${id}`),
  slip: (id: number) => request<SlipOut>(`/api/bills/${id}/slip.json`),
  slipBytes: async (id: number): Promise<Uint8Array> => {
    const res = await fetch(`/api/bills/${id}/slip`, { credentials: "include" });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      const detail =
        typeof data?.detail === "string" ? data.detail : `Request failed (${res.status})`;
      throw new Error(detail);
    }
    return new Uint8Array(await res.arrayBuffer());
  },
  dibiya: () => request<DibiyaOut>("/api/dibiya"),
  closeDibiya: (counted_rupees: number, note = "") =>
    request<DayCloseOut>("/api/dibiya/close", {
      method: "POST",
      body: JSON.stringify({ counted_rupees, note }),
    }),
  reviseBill: (instrumentId: number, draft_id: number) =>
    request<StampOut>(`/api/bills/${instrumentId}/revise`, {
      method: "POST",
      body: JSON.stringify({ draft_id }),
    }),
  voidDraft: (draft_id: number) =>
    request<{ ok: boolean }>(`/api/drafts/${draft_id}/void`, {
      method: "POST",
      body: "{}",
    }),
  parties: () =>
    request<
      Array<{
        id: string;
        name: string;
        place?: string;
        gstin?: string;
        phone?: string;
        salutation?: string;
        state_code?: string;
        balance_paise?: number;
      }>
    >("/api/parties"),
  createParty: (
    name: string,
    place = "",
    gstin = "",
    phone = "",
    salutation = "",
  ) =>
    request<{ id: string; name: string }>("/api/parties", {
      method: "POST",
      body: JSON.stringify({ name, place, gstin, phone, salutation }),
    }),
  khata: () => request<KhataListOut>("/api/khata"),
  khataLedger: (party_id: string) => request<KhataLedgerOut>(`/api/khata/${party_id}`),
  khataHisaab: (party_id: string) =>
    request<{ party_id: string; name: string; text: string; wa_url: string }>(
      `/api/khata/${party_id}/hisaab`,
    ),
  stock: () => request<StockRow[]>("/api/stock"),
  stockSku: (skuId: string) => request<StockSkuDetail>(`/api/stock/${encodeURIComponent(skuId)}`),
  stockLookup: (code: string) =>
    request<StockSkuDetail>(`/api/stock/lookup?code=${encodeURIComponent(code)}`),
  godowns: () => request<Godown[]>("/api/godowns"),
  createGodown: (name: string) =>
    request<Godown>("/api/godowns", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),
  deleteGodown: (id: string) =>
    request<{ ok: boolean; id: string; name: string }>(
      `/api/godowns/${encodeURIComponent(id)}`,
      { method: "DELETE" },
    ),
  renameGodown: (id: string, name: string) =>
    request<Godown>(`/api/godowns/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify({ name }),
    }),
  stockPhoto: (body: {
    kind: "bill" | "product";
    lines: Array<{
      name: string;
      qty: string;
      rate_paise: number | null;
      hsn?: string;
      barcode?: string;
      unit?: string;
      batch_code?: string;
      serials?: string[];
    }>;
  }) =>
    request<{
      added: Array<{
        sku_id: string;
        name: string;
        qty: string;
        created: boolean;
        rate_paise: number | null;
      }>;
    }>("/api/stock/photo", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  stockAdjust: (body: {
    sku_id: string;
    counted_qty: number;
    note: string;
    batch_code?: string;
    serials?: string[];
    godown_id?: string;
  }) =>
    request<StockSkuDetail>("/api/stock/adjust", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  stockTransfer: (body: {
    sku_id: string;
    qty: number;
    from_godown_id: string;
    to_godown_id: string;
    note: string;
    batch_code?: string;
    serials?: string[];
  }) =>
    request<StockSkuDetail>("/api/stock/transfer", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createSku: (body: {
    name: string;
    unit?: string;
    qty?: number;
    last_rate?: number;
    cost_rate?: number;
    barcode?: string;
    hsn?: string;
    brand?: string;
    track?: string;
    gst_rate?: number;
    reorder_qty?: number;
  }) =>
    request<{ id: string; created?: boolean }>("/api/skus", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getShop: () => request<ShopProfile>("/api/shop"),
  updateShop: (body: Partial<ShopProfile> & { legal_name: string }) =>
    request<ShopProfile>("/api/shop", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  admitMissingItem: (
    draftId: number,
    body: {
      name: string;
      qty: number;
      rate?: number | null;
      serials?: string[];
      batch_code?: string;
      line_index?: number;
      hsn?: string;
      unit?: string;
      gst_rate?: number | null;
    },
  ) =>
    request<AdmitItemOut>(`/api/drafts/${draftId}/admit-item`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  editDraft: (
    draft_id: number,
    body: {
      party_raw?: string | null;
      create_party?: boolean;
      party_pick_id?: string | null;
      party_state_code?: string | null;
      party_salutation?: string | null;
      ship_same_as_bill?: boolean | null;
      ship_name?: string | null;
      ship_place?: string | null;
      lines?: Array<{
        index: number;
        name?: string | null;
        qty?: number | null;
        rate?: number | null;
        gst_rate?: number | null;
        hsn?: string | null;
        unit?: string | null;
        discount?: number | null;
        serials?: string[] | null;
        drop?: boolean;
        make_item?: boolean;
      }>;
      notes?: string | null;
      tax_inclusive?: boolean | null;
      serials?: string[] | null;
      gst_bill?: boolean | null;
      pay_mode?: "cash" | "udhaar" | "bank" | null;
    },
  ) =>
    request<DraftOut>(`/api/drafts/${draft_id}/edit`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  ocrRead: async (image: Blob) => {
    // Always re-encode to JPEG so HEIC/WebP from phones don't break RapidOCR.
    const body = await blobToJpeg(image);
    const res = await fetch("/api/ocr/read", {
      method: "POST",
      body,
      credentials: "include",
      headers: { "Content-Type": "image/jpeg" },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail =
        typeof data?.detail === "string"
          ? data.detail
          : `OCR failed (${res.status})`;
      throw new Error(detail);
    }
    return data as {
      raw: string;
      reader?: "sarvam" | "local" | string;
      kind?: "bill" | "product" | string;
      lines?: Array<{
        name: string;
        qty: string;
        rate_paise: number | null;
        hsn: string;
        barcode: string;
        unit?: string;
        serials?: string[];
        batch_code?: string;
        uncertain?: string[];
        match_id?: string;
        match_name?: string;
        ambiguous?: boolean;
      }>;
      hsn: string;
      raw_name: string;
      qty: number;
      brand: string;
      model: string;
      ean: string;
      barcode: string;
      serials: string[];
      serial: string;
      rate_paise?: number | null;
      batch_code?: string;
      expiry?: string;
      uncertain?: string[];
    };
  },
  hsnSearch: (q = "", limit = 12) =>
    request<{
      source?: {
        primary?: string;
        search_url?: string;
        gstr1?: string;
        imported_at?: string;
        imported_rows?: number;
      };
      options: Array<{
        hsn: string;
        gst_rate?: number;
        label: string;
        digits?: number;
        kind?: string;
        related?: string[];
      }>;
    }>(
      `/api/hsn?q=${encodeURIComponent(q)}&limit=${encodeURIComponent(String(limit))}`,
    ),
  hsnOptions: () =>
    request<{
      source?: { primary?: string };
      options: Array<{ hsn: string; gst_rate?: number; label: string }>;
    }>("/api/hsn"),
  munim: (text: string) =>
    request<MunimOut>("/api/munim", {
      method: "POST",
      body: JSON.stringify({ text }),
    }),
  quotations: (status = "", q = "") =>
    request<QuotationsListOut>(
      `/api/quotations?status=${encodeURIComponent(status)}&q=${encodeURIComponent(q)}`,
    ),
  getQuotation: (id: number) => request<QuotationOut>(`/api/quotations/${id}`),
  createQuotation: (body: {
    party_id?: string;
    party_name?: string;
    notes?: string;
    valid_until?: string;
    lines: QuoteLine[];
  }) =>
    request<QuotationOut>("/api/quotations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  quoteSend: (id: number) =>
    request<QuotationOut>(`/api/quotations/${id}/send`, {
      method: "POST",
      body: "{}",
    }),
  quoteAccept: (id: number) =>
    request<QuotationOut>(`/api/quotations/${id}/accept`, {
      method: "POST",
      body: "{}",
    }),
  quoteCancel: (id: number) =>
    request<QuotationOut>(`/api/quotations/${id}/cancel`, {
      method: "POST",
      body: "{}",
    }),
  quoteConvert: (id: number, haan: boolean, pay_mode = "cash") =>
    request<QuoteConvertOut>(`/api/quotations/${id}/convert`, {
      method: "POST",
      body: JSON.stringify({ haan, pay_mode }),
    }),
  reports: (kind: string, dateFrom = "", dateTo = "") =>
    request<ReportOut>(
      `/api/reports?kind=${encodeURIComponent(kind)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`,
    ),
  reportsCsvUrl: (kind: string, dateFrom = "", dateTo = "") =>
    `/api/reports.csv?kind=${encodeURIComponent(kind)}&date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`,
  gstReturns: (month: string) =>
    request<GstReturnsOut>(`/api/gst/returns?month=${encodeURIComponent(month)}`),
  gstr1JsonUrl: (month: string) =>
    `/api/gst/returns/gstr1.json?month=${encodeURIComponent(month)}`,
  gstr1XlsxUrl: (month: string) =>
    `/api/gst/returns/gstr1.xlsx?month=${encodeURIComponent(month)}`,
  gstr3bUrl: (month: string) =>
    `/api/gst/returns/gstr3b.json?month=${encodeURIComponent(month)}`,
  gstr2bMatch: (month: string, text: string) =>
    request<Gstr2bMatchOut>("/api/gst/returns/gstr2b", {
      method: "POST",
      body: JSON.stringify({ month, text }),
    }),
  complianceOffer: (number: string) =>
    request<ComplianceOffer>(`/api/compliance/${encodeURIComponent(number)}/offer`),
  einvoiceGenerate: (number: string) =>
    request<ComplianceOffer>(`/api/einvoice/${encodeURIComponent(number)}/generate`, {
      method: "POST",
    }),
  ewayGenerate: (
    number: string,
    body: {
      moving_goods: boolean;
      vehicle: string;
      transporter: string;
      distance_km: number;
      ship_to: string;
    },
  ) =>
    request<ComplianceOffer>(`/api/eway/${encodeURIComponent(number)}/generate`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  skuLabelUrl: (skuId: string) => `/api/skus/${encodeURIComponent(skuId)}/label`,
  plans: () =>
    request<{
      inclusive: boolean;
      yearly_save_percent: number;
      plans: PlanCard[];
    }>("/api/plans"),
  legacyMe: () =>
    request<{ plan: { plan: string; features: string[] } }>("/api/me"),
  choosePlan: (plan: string) =>
    request<{ plan: string; features: string[] }>("/api/plan", {
      method: "POST",
      body: JSON.stringify({ plan }),
    }),
  modules: () => request<ModulesSnap>("/api/modules"),
  addExpense: (body: { category: string; amount: string; note?: string; pay_mode?: string }) =>
    request<ExpenseRow>("/api/expenses", { method: "POST", body: JSON.stringify(body) }),
  addRecurring: (spoken: string, every_days: number) =>
    request<RecurringRow>("/api/recurring", {
      method: "POST",
      body: JSON.stringify({ spoken, every_days }),
    }),
  spawnRecurring: () =>
    request<{ drafts: { id: number; draft_id: number }[] }>("/api/recurring/spawn", {
      method: "POST",
      body: "{}",
    }),
  redeemPoint: (party_id: string) =>
    request<{ party_id: string; points: number }>("/api/loyalty/redeem", {
      method: "POST",
      body: JSON.stringify({ party_id, points: 1 }),
    }),
  addMessage: (body: string) =>
    request<{
      body: string;
      status: string;
      ready: { name: string; phone: string; url: string; status: string }[];
    }>("/api/messages", { method: "POST", body: JSON.stringify({ body }) }),
};

export type PlanCopy = { en: string; hi: string; hinglish: string };

export type PlanCard = {
  id: string;
  name: PlanCopy;
  monthly_rupees: number;
  yearly_rupees: number;
  save_percent: number;
  limits: { branches: number | null; users: number | null; invoices: number | null };
  badge: string;
  highlights: PlanCopy[];
  modules: (PlanCopy & { id: string; extra: boolean })[];
  features: string[];
};

export type ExpenseRow = {
  id: number;
  spent_on: string;
  category: string;
  amount_paise: number;
  note: string;
  pay_mode: string;
};

export type RecurringRow = {
  id: number;
  spoken: string;
  every_days: number;
  next_on: string;
};

export type ModulesSnap = {
  plan: string;
  expense: boolean;
  recurring: boolean;
  loyalty: boolean;
  communication: boolean;
  expenses: ExpenseRow[];
  recurring_bills: RecurringRow[];
  points: { party_id: string; name: string; points: number }[];
  messages: { id: number; body: string }[];
};
