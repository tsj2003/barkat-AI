/** Bill line + GST helpers for New Bill screen (integer paise). */

export type GstMode = "exclusive" | "inclusive";

export type BillItem = {
  id: string;
  productName: string;
  quantity: string;
  unit: string;
  price: string;
  discount: string;
  gstRate: string;
  gstMode: GstMode;
  skuOrBarcode: string;
  hsnSac: string;
  serialNumber: string;
  note: string;
};

/** Common GST UQC codes for Indian dukaan billing. */
export const BILL_UNITS: Array<{ code: string; label: string }> = [
  { code: "PCS", label: "Piece (PCS)" },
  { code: "NOS", label: "Numbers (NOS)" },
  { code: "DOZ", label: "Dozen (DOZ)" },
  { code: "BOX", label: "Box (BOX)" },
  { code: "PAC", label: "Pack (PAC)" },
  { code: "BAG", label: "Bag (BAG)" },
  { code: "CTN", label: "Carton (CTN)" },
  { code: "BTL", label: "Bottle (BTL)" },
  { code: "SET", label: "Set (SET)" },
  { code: "PRS", label: "Pair (PRS)" },
  { code: "KGS", label: "Kilogram (KGS)" },
  { code: "GMS", label: "Gram (GMS)" },
  { code: "LTR", label: "Litre (LTR)" },
  { code: "MLT", label: "Millilitre (MLT)" },
  { code: "MTR", label: "Meter (MTR)" },
  { code: "UNT", label: "Unit (UNT)" },
  { code: "ROL", label: "Roll (ROL)" },
  { code: "BDL", label: "Bundle (BDL)" },
  { code: "OTH", label: "Other (OTH)" },
];

export type BillCustomer = {
  id?: string;
  salutation: string;
  name: string;
  phone: string;
  gstin: string;
  address: string;
  /** GST 2-digit place of supply state code */
  stateCode: string;
  /** When true, ship-to uses billing name/address (default). */
  shipSameAsBill: boolean;
  shipName: string;
  shipAddress: string;
};

/** Common Indian invoice salutations. */
export const SALUTATIONS: Array<{ code: string; label: string }> = [
  { code: "", label: "—" },
  { code: "Mr.", label: "Mr." },
  { code: "Ms.", label: "Ms." },
  { code: "Mrs.", label: "Mrs." },
  { code: "Miss", label: "Miss" },
  { code: "Dr.", label: "Dr." },
  { code: "Prof.", label: "Prof." },
  { code: "M/s", label: "M/s (Firm)" },
  { code: "Shri", label: "Shri" },
  { code: "Smt.", label: "Smt." },
  { code: "Adv.", label: "Adv." },
  { code: "CA", label: "CA" },
  { code: "Er.", label: "Er." },
];

export function customerDisplayName(c: {
  salutation?: string;
  name?: string;
}): string {
  const sal = (c.salutation || "").trim();
  const name = (c.name || "").trim();
  if (sal && name) {
    const low = name.toLowerCase();
    if (!low.startsWith(sal.toLowerCase().replace(/\.$/, ""))) {
      return `${sal} ${name}`;
    }
  }
  return name || sal;
}

/** Indian GST state codes for Place of Supply. */
export const GST_STATES: Array<{ code: string; label: string }> = [
  { code: "01", label: "Jammu & Kashmir (01)" },
  { code: "02", label: "Himachal Pradesh (02)" },
  { code: "03", label: "Punjab (03)" },
  { code: "04", label: "Chandigarh (04)" },
  { code: "05", label: "Uttarakhand (05)" },
  { code: "06", label: "Haryana (06)" },
  { code: "07", label: "Delhi (07)" },
  { code: "08", label: "Rajasthan (08)" },
  { code: "09", label: "Uttar Pradesh (09)" },
  { code: "10", label: "Bihar (10)" },
  { code: "11", label: "Sikkim (11)" },
  { code: "12", label: "Arunachal Pradesh (12)" },
  { code: "13", label: "Nagaland (13)" },
  { code: "14", label: "Manipur (14)" },
  { code: "15", label: "Mizoram (15)" },
  { code: "16", label: "Tripura (16)" },
  { code: "17", label: "Meghalaya (17)" },
  { code: "18", label: "Assam (18)" },
  { code: "19", label: "West Bengal (19)" },
  { code: "20", label: "Jharkhand (20)" },
  { code: "21", label: "Odisha (21)" },
  { code: "22", label: "Chhattisgarh (22)" },
  { code: "23", label: "Madhya Pradesh (23)" },
  { code: "24", label: "Gujarat (24)" },
  { code: "26", label: "Dadra & Nagar Haveli (26)" },
  { code: "27", label: "Maharashtra (27)" },
  { code: "29", label: "Karnataka (29)" },
  { code: "30", label: "Goa (30)" },
  { code: "31", label: "Lakshadweep (31)" },
  { code: "32", label: "Kerala (32)" },
  { code: "33", label: "Tamil Nadu (33)" },
  { code: "34", label: "Puducherry (34)" },
  { code: "35", label: "Andaman & Nicobar (35)" },
  { code: "36", label: "Telangana (36)" },
  { code: "37", label: "Andhra Pradesh (37)" },
  { code: "38", label: "Ladakh (38)" },
];

export function stateFromGstin(gstin: string): string {
  const g = (gstin || "").trim().toUpperCase();
  if (g.length >= 2 && /^\d{2}/.test(g)) return g.slice(0, 2);
  return "";
}

/** New Bill payment chip → API pay_mode (+ optional cash banner mark). */
export type PayUi = "" | "cash" | "credit" | "upi" | "bank";

export function payUiToApi(pay: PayUi): {
  pay_mode: "cash" | "udhaar" | "bank";
  cashBanner: boolean;
} {
  switch (pay) {
    case "credit":
      return { pay_mode: "udhaar", cashBanner: false };
    case "upi":
    case "bank":
      return { pay_mode: "bank", cashBanner: false };
    case "cash":
      return { pay_mode: "cash", cashBanner: true };
    default:
      return { pay_mode: "cash", cashBanner: false };
  }
}

export type OcrFields = {
  productName?: string;
  barcode?: string;
  hsn?: string;
  serialNumber?: string;
  qty?: number;
  model?: string;
  brand?: string;
  raw?: string;
};

export function emptyItem(): BillItem {
  return {
    id: `item-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    productName: "",
    quantity: "1",
    unit: "PCS",
    price: "",
    discount: "0",
    gstRate: "18",
    gstMode: "exclusive",
    skuOrBarcode: "",
    hsnSac: "",
    serialNumber: "",
    note: "",
  };
}

function toNum(v: string): number {
  const n = Number(String(v).replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : 0;
}

/** Rupees → paise (rounded). */
export function rupeesToPaise(rs: number): number {
  return Math.round(rs * 100);
}

export function gstOn(taxablePaise: number, rate: number): number {
  return Math.round((taxablePaise * rate) / 100);
}

/** Reverse GST: exclusive paise inside an inclusive amount. */
export function exclusiveFromInclusive(totalPaise: number, gstPct: number): number {
  if (gstPct <= 0) return totalPaise;
  return Math.round((totalPaise * 100) / (100 + gstPct));
}

function isWholeQty(qty: number, discount: number): boolean {
  return discount === 0 && qty > 0 && Number.isInteger(qty);
}

export type LineMoney = {
  taxablePaise: number;
  gstPaise: number;
  cgstPaise: number;
  sgstPaise: number;
  totalPaise: number;
};

/** Intra-state split — odd paisa goes to SGST (exclusive path, same as app/gst.py). */
export function splitCgstSgst(gstPaise: number): { cgstPaise: number; sgstPaise: number } {
  const cgstPaise = Math.floor(gstPaise / 2);
  return { cgstPaise, sgstPaise: gstPaise - cgstPaise };
}

/** 18 → "9", 5 → "2.5" */
export function halfGstLabel(gstRate: number): string {
  const h = gstRate / 2;
  return Number.isInteger(h) ? String(h) : String(Number(h.toFixed(2)));
}

/** Per-line money from UI fields. Price is rate (₹), discount is ₹ off. */
export function calcLine(item: BillItem): LineMoney {
  const qty = Math.max(0, toNum(item.quantity));
  const rate = Math.max(0, toNum(item.price));
  const discount = Math.max(0, toNum(item.discount));
  const gstPct = Math.max(0, toNum(item.gstRate));
  const gross = Math.max(0, qty * rate - discount);

  let taxablePaise: number;
  let gstPaise: number;
  let totalPaise: number;
  let cgstPaise: number;
  let sgstPaise: number;

  if (item.gstMode === "inclusive" && gstPct > 0) {
    if (isWholeQty(qty, discount)) {
      const unitIncl = rupeesToPaise(rate);
      const unitExcl = exclusiveFromInclusive(unitIncl, gstPct);
      totalPaise = unitIncl * qty;
      taxablePaise = unitExcl * qty;
    } else {
      totalPaise = rupeesToPaise(gross);
      taxablePaise = exclusiveFromInclusive(totalPaise, gstPct);
    }
    const half = gstPct / 2;
    cgstPaise = gstOn(taxablePaise, half);
    sgstPaise = cgstPaise;
    gstPaise = cgstPaise + sgstPaise;
  } else {
    taxablePaise = rupeesToPaise(gross);
    gstPaise = gstOn(taxablePaise, gstPct);
    totalPaise = taxablePaise + gstPaise;
    const split = splitCgstSgst(gstPaise);
    cgstPaise = split.cgstPaise;
    sgstPaise = split.sgstPaise;
  }

  return {
    taxablePaise,
    gstPaise,
    cgstPaise,
    sgstPaise,
    totalPaise,
  };
}

export function calcBill(items: BillItem[]) {
  let taxablePaise = 0;
  let totalPaise = 0;
  let exclCgst = 0;
  let exclSgst = 0;
  const inclByRate = new Map<number, number>();
  const byRate = new Map<number, { gst: number; cgst: number; sgst: number }>();

  for (const it of items) {
    if (!it.productName.trim()) continue;
    const m = calcLine(it);
    taxablePaise += m.taxablePaise;
    totalPaise += m.totalPaise;
    const rate = toNum(it.gstRate);
    if (it.gstMode === "inclusive" && rate > 0) {
      inclByRate.set(rate, (inclByRate.get(rate) || 0) + m.taxablePaise);
    } else {
      exclCgst += m.cgstPaise;
      exclSgst += m.sgstPaise;
    }
    const prev = byRate.get(rate) || { gst: 0, cgst: 0, sgst: 0 };
    byRate.set(rate, {
      gst: prev.gst + m.gstPaise,
      cgst: prev.cgst + m.cgstPaise,
      sgst: prev.sgst + m.sgstPaise,
    });
  }

  let cgstPaise = exclCgst;
  let sgstPaise = exclSgst;
  for (const [rate, taxable] of inclByRate) {
    const c = gstOn(taxable, rate / 2);
    cgstPaise += c;
    sgstPaise += c;
  }
  const gstPaise = cgstPaise + sgstPaise;
  const roundOffPaise = totalPaise - (taxablePaise + cgstPaise + sgstPaise);

  return {
    taxablePaise,
    gstPaise,
    cgstPaise,
    sgstPaise,
    totalPaise,
    roundOffPaise,
    byRate,
  };
}

/** Map OCR API payload → field-aware product patch (never dumps raw text). */
export function mapOcrToFields(
  data: {
    raw_name?: string;
    brand?: string;
    model?: string;
    hsn?: string;
    ean?: string;
    barcode?: string;
    serial?: string;
    serials?: string[];
    qty?: number;
    raw?: string;
  },
  mode: "full" | "serial" = "full",
): Partial<BillItem> & { _toast?: string } {
  if (mode === "serial") {
    const serial =
      (data.serial || "").trim() ||
      (Array.isArray(data.serials) && data.serials[0]
        ? String(data.serials[0]).trim()
        : "");
    const cleaned = serial.replace(/^(S\/?N|SN|Serial(?:\s*No\.?|\s*Number)?)\s*[:.\-]?\s*/i, "");
    if (cleaned) return { serialNumber: cleaned };
    // Fallback: pick a long alphanumeric token from OCR lines
    const fromRaw = (data.raw || "")
      .split(/\n/)
      .map((l) => l.trim())
      .find((l) => /[A-Za-z0-9]{6,}/.test(l));
    return fromRaw
      ? {
          serialNumber: fromRaw.replace(
            /^(S\/?N|SN|Serial(?:\s*No\.?|\s*Number)?)\s*[:.\-]?\s*/i,
            "",
          ),
        }
      : {};
  }

  const parts = [data.brand, data.raw_name || data.model].filter(Boolean);
  let productName = "";
  if (data.raw_name && data.brand && !data.raw_name.toLowerCase().includes(data.brand.toLowerCase())) {
    productName = `${data.brand} ${data.raw_name}`.trim();
  } else if (data.raw_name) {
    productName = data.raw_name.trim();
  } else if (parts.length) {
    productName = parts.join(" ").trim();
  }

  // When structured extract is weak, use the strongest OCR line as name.
  if (!productName && data.raw) {
    const lines = data.raw
      .split(/\n/)
      .map((l) => l.trim())
      .filter((l) => l.length >= 3)
      .filter((l) => !/^(hsn|gst|mrp|qty|quantity|rs\.?|₹|total|invoice)/i.test(l));
    const best = [...lines].sort((a, b) => b.length - a.length)[0];
    if (best) productName = best.slice(0, 80);
  }

  const barcode = (data.barcode || data.ean || "").trim();
  const hsn = (data.hsn || "").trim();
  const serial =
    (data.serial || "").trim() ||
    (Array.isArray(data.serials) && data.serials[0]
      ? String(data.serials[0]).trim()
      : "");
  const cleanedSerial = serial.replace(
    /^(S\/?N|SN|Serial(?:\s*No\.?|\s*Number)?)\s*[:.\-]?\s*/i,
    "",
  );

  const patch: Partial<BillItem> = {};
  if (productName) patch.productName = productName;
  if (barcode) patch.skuOrBarcode = barcode;
  if (hsn) patch.hsnSac = hsn;
  if (cleanedSerial) patch.serialNumber = cleanedSerial;
  if (data.qty && Number(data.qty) > 0) patch.quantity = String(data.qty);

  return patch;
}

export function buildHearText(customer: BillCustomer, items: BillItem[]): string {
  const party = customer.name.trim();
  const lines = items.filter((i) => i.productName.trim());
  if (!lines.length) return party ? `${party} ko bill` : "naya bill";

  const chunks = lines.map((it) => {
    const qty = it.quantity.trim() || "1";
    const name = it.productName.trim();
    const rate = it.price.trim();
    return rate ? `${qty} ${name} ${rate} ke` : `${qty} ${name}`;
  });

  if (party) return `${party} ko ${chunks.join(" aur ")}`;
  return chunks.join(" aur ");
}

/** WhatsApp wa.me / api.whatsapp.com phone digits (IN 10-digit → 91). */
export function waDigits(phone: string): string {
  let d = (phone || "").replace(/\D/g, "");
  if (d.startsWith("00")) d = d.slice(2);
  if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
  if (d.length === 10) d = `91${d}`;
  return d;
}

/** Rupees for a customer-facing bill line. Always two paise digits. */
export function moneyPaise(paise: number): string {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(Math.round(paise || 0));
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  return `${sign}₹${whole.toLocaleString("en-IN")}.${frac}`;
}

export type BillShareLine = {
  name: string;
  qty: string;
  amountPaise: number;
};

/** GST bill words for a wa.me link. Opening the link is not a sent message. */
export function gstBillShareText(input: {
  shop: string;
  number: string;
  party?: string;
  gst?: boolean;
  lines?: BillShareLine[];
  taxablePaise?: number;
  cgstPaise?: number;
  sgstPaise?: number;
  igstPaise?: number;
  grandPaise: number;
}): string {
  const rows: string[] = [];
  const shop = input.shop.trim();
  if (shop) rows.push(shop);
  rows.push(`${input.gst === false ? "Bill" : "GST bill"} ${input.number}`);
  const party = (input.party || "").trim();
  if (party && party !== "(?)" && party !== "—") rows.push(party);
  const lines = (input.lines || []).filter((line) => line.name.trim()).slice(0, 6);
  if (lines.length) {
    rows.push("");
    for (const line of lines) {
      const qty = line.qty.trim();
      const name = line.name.trim();
      rows.push(
        `${qty ? `${qty} × ` : ""}${name}  ${moneyPaise(line.amountPaise)}`,
      );
    }
  }
  rows.push("");
  if (input.taxablePaise != null) rows.push(`Taxable: ${moneyPaise(input.taxablePaise)}`);
  if (input.cgstPaise) rows.push(`CGST: ${moneyPaise(input.cgstPaise)}`);
  if (input.sgstPaise) rows.push(`SGST: ${moneyPaise(input.sgstPaise)}`);
  if (input.igstPaise) rows.push(`IGST: ${moneyPaise(input.igstPaise)}`);
  rows.push(`Total: ${moneyPaise(input.grandPaise)}`);
  return rows.join("\n").replace(/\n{3,}/g, "\n\n");
}

/** Ready WhatsApp link. No phone means the shop still picks the chat. */
export function whatsappBillHref(phone: string, text: string): string {
  const digits = waDigits(phone);
  const q = encodeURIComponent(text);
  return digits ? `https://wa.me/${digits}?text=${q}` : `https://wa.me/?text=${q}`;
}
