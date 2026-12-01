import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { BillDetailOut, DraftOut, StockRow } from "@/api/types";
import {
  buildHearText,
  calcBill,
  emptyItem,
  halfGstLabel,
  mapOcrToFields,
  payUiToApi,
  BILL_UNITS,
  GST_STATES,
  SALUTATIONS,
  customerDisplayName,
  stateFromGstin,
  type BillCustomer,
  type BillItem,
  type GstMode,
  type PayUi,
} from "@/billing/billModel";
import { formatPaise } from "@/components/Page";
import { readBrandStorage } from "@/config/brand";
import { t } from "@/i18n";
import { useSpeech } from "@/voice/useSpeech";
import {
  IconBack,
  IconBox,
  IconCamera,
  IconDoc,
  IconEdit,
  IconMic,
  IconMore,
  IconNote,
  IconPlus,
  IconSave,
  IconScan,
  IconSearch,
  IconTrash,
  IconUser,
  IconWave,
} from "./newBillIcons";
import "@/styles/new-bill.css";

const GST_RATES = ["0", "5", "18", "40"];
const DRAFT_KEY = "barkat_new_bill_draft";
const DRAFT_KEY_LEGACY = "saarthi_new_bill_draft";
const LAST_CUSTOMER_KEY = "barkat_last_customer";
const LAST_CUSTOMER_KEY_LEGACY = "saarthi_last_customer";

type HsnHit = {
  hsn: string;
  gst_rate?: number;
  label: string;
  digits?: number;
  kind?: string;
  related?: string[];
};

type SavedDraft = {
  customer?: BillCustomer;
  items?: BillItem[];
  billNote?: string;
  payUi?: PayUi;
  draftId?: number | null;
};

type PartyRow = {
  id: string;
  name: string;
  place?: string;
  gstin?: string;
  phone?: string;
  salutation?: string;
  state_code?: string;
};

function emptyCustomer(stateCode = "07"): BillCustomer {
  return {
    salutation: "",
    name: "",
    phone: "",
    gstin: "",
    address: "",
    stateCode,
    shipSameAsBill: true,
    shipName: "",
    shipAddress: "",
  };
}

function readSavedDraft(): SavedDraft | null {
  try {
    const raw = readBrandStorage(DRAFT_KEY, DRAFT_KEY_LEGACY);
    if (!raw) return null;
    return JSON.parse(raw) as SavedDraft;
  } catch {
    return null;
  }
}

function readLastCustomer(): BillCustomer | null {
  try {
    const raw = readBrandStorage(LAST_CUSTOMER_KEY, LAST_CUSTOMER_KEY_LEGACY);
    if (!raw) return null;
    const c = JSON.parse(raw) as BillCustomer;
    if (!c?.name?.trim()) return null;
    return { ...emptyCustomer(), ...c };
  } catch {
    return null;
  }
}

function customerFromParty(p: PartyRow, prev: BillCustomer): BillCustomer {
  const gstin = (p.gstin || "").trim();
  return {
    ...prev,
    id: p.id,
    name: p.name || "",
    address: (p.place || "").trim(),
    gstin,
    phone: (p.phone || "").trim() || prev.phone,
    salutation: (p.salutation || "").trim() || prev.salutation,
    stateCode:
      (p.state_code || "").trim().slice(0, 2) ||
      stateFromGstin(gstin) ||
      prev.stateCode,
  };
}

function FieldLabel({
  label,
  required,
}: {
  label: string;
  required?: boolean;
}) {
  return (
    <span>
      {label}
      {required ? <span className="nb-req"> *</span> : null}
    </span>
  );
}

function billUnit(raw: string | null | undefined): string {
  const u = (raw || "PCS").trim().toUpperCase();
  if (BILL_UNITS.some((x) => x.code === u)) return u;
  if (u === "PACKET" || u === "PKT" || u === "PACK" || u === "PACKS") return "PAC";
  return "PCS";
}

function payFromDraft(payMode: string, notes: string): PayUi {
  if (payMode === "udhaar") return "credit";
  if (payMode === "bank") return "upi";
  if (payMode === "cash") return "cash";
  return notes.includes("[pay:cash]") ? "cash" : "";
}

function notesWithoutPayTag(notes: string): string {
  return (notes || "").replace(/\[pay:cash\]\s*/g, "").trim();
}

function mergeVoiceItems(prev: BillItem[], incoming: BillItem[]): BillItem[] {
  const local = prev.filter((i) => i.productName.trim());
  if (!local.length) return incoming.length ? incoming : prev;
  const prefixOk =
    incoming.length >= local.length &&
    incoming.slice(0, local.length).every(
      (line, i) =>
        line.productName.trim().toLowerCase() === local[i].productName.trim().toLowerCase(),
    );
  if (prefixOk) return [...local, ...incoming.slice(local.length)];
  const seen = new Set(local.map((i) => i.productName.trim().toLowerCase()));
  const extra = incoming.filter((i) => !seen.has(i.productName.trim().toLowerCase()));
  return extra.length ? [...local, ...extra] : local;
}

function itemsFromDraft(d: BillDetailOut["draft"]): BillItem[] {
  const gstMode: GstMode = d.tax_inclusive === false ? "exclusive" : "inclusive";
  const lines = (d.lines || []).filter((ln) =>
    (ln.sku?.name || ln.raw_name || ln.name || "").trim(),
  );
  if (!lines.length) return [emptyItem()];
  return lines.map((ln) => ({
    ...emptyItem(),
    productName: ln.sku?.name || ln.name || ln.raw_name || "",
    quantity: String(ln.qty ?? 1),
    unit: billUnit(ln.sku?.unit || ln.unit),
    price: ln.rate != null ? String(ln.rate) : "",
    discount: String(ln.discount ?? 0),
    gstRate: String(ln.sku?.gst_rate ?? ln.gst_rate ?? 18),
    gstMode,
    hsnSac: (ln.sku?.hsn || ln.hsn || "").trim(),
    serialNumber: (ln.serials || []).filter(Boolean).join(", "),
  }));
}

function customerFromSpoken(d: DraftOut): Partial<BillCustomer> {
  const p = d.party as DraftOut["party"] & { raw?: string };
  const named = (p?.name || "").trim();
  const name = !named || named === "(party?)" ? (p?.raw || "").trim() : named;
  return {
    id: p?.id || undefined,
    name,
    gstin: (p?.gstin || "").trim(),
    address: (p?.place || "").trim(),
    stateCode:
      (p?.state_code || "").trim().slice(0, 2) ||
      stateFromGstin(p?.gstin || "") ||
      "07",
  };
}

export function NewInvoicePage() {
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const spokenDraft =
    (location.state as { spokenDraft?: DraftOut } | null)?.spokenDraft ?? null;
  const { supported, listening, phase, listen, stop, mode: sttMode } = useSpeech();
  const hearing = listening || phase === "listening" || phase === "writing";
  const editParam = Number(params.get("edit") || "") || 0;
  const saved = useMemo(
    () => (editParam || spokenDraft ? null : readSavedDraft()),
    [editParam, spokenDraft],
  );
  const lastCustomer = useMemo(
    () => (editParam || spokenDraft ? null : readLastCustomer()),
    [editParam, spokenDraft],
  );
  const spokenCustomer = spokenDraft ? customerFromSpoken(spokenDraft) : null;
  const bootCustomer = spokenCustomer?.name
    ? spokenCustomer
    : saved?.customer?.name?.trim()
      ? saved.customer
      : lastCustomer;

  const [customer, setCustomer] = useState<BillCustomer>(() => ({
    ...emptyCustomer(),
    ...(bootCustomer || {}),
    salutation: bootCustomer?.salutation || "",
    name: bootCustomer?.name || "",
    phone: bootCustomer?.phone || "",
    gstin: bootCustomer?.gstin || "",
    address: bootCustomer?.address || "",
    stateCode:
      bootCustomer?.stateCode ||
      stateFromGstin(bootCustomer?.gstin || "") ||
      "07",
    shipSameAsBill: bootCustomer?.shipSameAsBill !== false,
    shipName: bootCustomer?.shipName || "",
    shipAddress: bootCustomer?.shipAddress || "",
    id: bootCustomer?.id,
  }));
  const [editingCustomer, setEditingCustomer] = useState(false);
  const [payUi, setPayUi] = useState<PayUi>(() => {
    if (spokenDraft) return payFromDraft(spokenDraft.pay_mode || "", spokenDraft.notes || "");
    return typeof saved?.payUi === "string" ? (saved.payUi as PayUi) : "";
  });
  const [items, setItems] = useState<BillItem[]>(() => {
    if (spokenDraft) return itemsFromDraft(spokenDraft);
    if (!saved?.items?.length) return [emptyItem()];
    return saved.items.map((it) => ({
      ...emptyItem(),
      ...it,
      unit: billUnit(it.unit),
      id: it.id || emptyItem().id,
    }));
  });
  const [billNote, setBillNote] = useState(() =>
    spokenDraft ? notesWithoutPayTag(spokenDraft.notes || "") : saved?.billNote || "",
  );
  const [voiceHint, setVoiceHint] = useState(() => spokenDraft?.spoken || "");
  const [toast, setToast] = useState(() =>
    spokenDraft &&
    (spokenDraft.questions || []).some((q) => /list me nahi|naya banao/i.test(q))
      ? t("nb.fromVoiceNew")
      : "",
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(() => Boolean(editParam));
  const [draftId, setDraftId] = useState<number | null>(() =>
    spokenDraft?.draft_id ?? (typeof saved?.draftId === "number" ? saved.draftId : null),
  );
  const [editingId, setEditingId] = useState<number | null>(() => editParam || null);
  const [editNumber, setEditNumber] = useState("");
  const [editBlocked, setEditBlocked] = useState("");
  const [hsnHits, setHsnHits] = useState<HsnHit[]>([]);
  const [hsnSource, setHsnSource] = useState("");
  const [hsnOpenFor, setHsnOpenFor] = useState<string | null>(null);
  const [parties, setParties] = useState<PartyRow[]>([]);
  const [stockRows, setStockRows] = useState<StockRow[]>([]);
  const [savingSku, setSavingSku] = useState<string | null>(null);
  const [partySuggestOpen, setPartySuggestOpen] = useState(false);
  const voiceBooted = useRef(false);
  const skipFirstSave = useRef(true);
  const hsnTimer = useRef(0);
  const hsnReq = useRef(0);

  const scanTarget = useRef<{
    itemId: string;
    mode: "full" | "serial" | "barcode";
  } | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const totals = useMemo(() => calcBill(items), [items]);
  const itemCount = items.filter((i) => i.productName.trim()).length || items.length;

  useEffect(() => {
    api.parties().then((rows) => setParties(rows || [])).catch(() => {});
    api.stock().then((rows) => setStockRows(rows || [])).catch(() => {});
    if (!saved?.customer?.stateCode && !lastCustomer?.stateCode) {
      api
        .getShop()
        .then((s) => {
          const code = (s.state_code || "").trim();
          if (code.length >= 2) {
            setCustomer((c) =>
              c.stateCode && c.stateCode !== "07" ? c : { ...c, stateCode: code.slice(0, 2) },
            );
          }
        })
        .catch(() => {});
    }
    return () => window.clearTimeout(hsnTimer.current);
  }, [saved?.customer?.stateCode, lastCustomer?.stateCode]);

  // Autosave so refresh keeps customer / items / pay / notes.
  useEffect(() => {
    if (editingId) return;
    if (skipFirstSave.current) {
      skipFirstSave.current = false;
      return;
    }
    const tmr = window.setTimeout(() => {
      try {
        localStorage.setItem(
          DRAFT_KEY,
          JSON.stringify({
            customer,
            items,
            billNote,
            payUi,
            draftId,
            savedAt: Date.now(),
          }),
        );
      } catch {
        /* quota — ignore */
      }
    }, 350);
    return () => window.clearTimeout(tmr);
  }, [customer, items, billNote, payUi, draftId, editingId]);

  useEffect(() => {
    if (!editParam) {
      setEditingId(null);
      setEditNumber("");
      setEditBlocked("");
      return;
    }
    let cancelled = false;
    setBusy(true);
    setError("");
    setDraftId(null);
    api
      .getBill(editParam)
      .then((b) => {
        if (cancelled) return;
        setEditingId(b.instrument_id);
        setEditNumber(b.number);
        if (!b.can_edit) {
          setEditBlocked(b.edit_block || t("bills.cannotEdit"));
          setError(b.edit_block || t("bills.cannotEdit"));
        } else {
          setEditBlocked("");
        }
        const d = b.draft;
        const party = d.party;
        setCustomer({
          ...emptyCustomer(),
          id: party?.id || undefined,
          salutation: (party?.salutation || "").trim(),
          name: (party?.name || "").trim(),
          phone: (b.party_phone || "").trim(),
          gstin: (party?.gstin || "").trim(),
          address: (party?.place || "").trim(),
          stateCode:
            (party?.state_code || "").trim().slice(0, 2) ||
            stateFromGstin(party?.gstin || "") ||
            "07",
          shipSameAsBill: d.ship_same_as_bill !== false,
          shipName: (d.ship_name || "").trim(),
          shipAddress: (d.ship_place || "").trim(),
        });
        setEditingCustomer(!(party?.name || "").trim());
        setPayUi(payFromDraft(d.pay_mode || b.pay_mode, d.notes || ""));
        setItems(itemsFromDraft(d));
        setBillNote(notesWithoutPayTag(d.notes || ""));
      })
      .catch((e) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : t("bills.loadFail"));
      })
      .finally(() => {
        if (!cancelled) setBusy(false);
      });
    return () => {
      cancelled = true;
    };
  }, [editParam]);

  useEffect(() => {
    if (params.get("voice") !== "1" || voiceBooted.current) return;
    if (!supported) return;
    voiceBooted.current = true;
    const tmr = window.setTimeout(() => startVoice(), 400);
    return () => window.clearTimeout(tmr);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [supported, sttMode]);

  function patchItem(id: string, patch: Partial<BillItem>) {
    setItems((prev) => prev.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  }

  function addItem() {
    setItems((prev) => [...prev, emptyItem()]);
  }

  function removeItem(id: string) {
    setItems((prev) => (prev.length <= 1 ? [emptyItem()] : prev.filter((i) => i.id !== id)));
  }

  function saveDraftLocal() {
    try {
      localStorage.setItem(
        DRAFT_KEY,
        JSON.stringify({
          customer,
          items,
          billNote,
          payUi,
          draftId,
          savedAt: Date.now(),
        }),
      );
      setToast(t("nb.draftSaved"));
      window.setTimeout(() => setToast(""), 2500);
    } catch {
      setError(t("nb.draftFail"));
    }
  }

  async function applyVoiceText(text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    setVoiceHint((hint) => (hint ? `${hint} · ${trimmed}` : trimmed));
    setBusy(true);
    setError("");
    try {
      const filled = items.filter((i) => i.productName.trim());
      let id = draftId;
      if (!id && filled.length) {
        const snap = await api.hear(buildHearText(customer, filled));
        id = snap.draft_id;
        setDraftId(id);
      }
      if (id && filled.length) {
        const d = await api.appendHeard(id, trimmed);
        setDraftId(d.draft_id);
        setItems((prev) => mergeVoiceItems(prev, itemsFromDraft(d)));
        setToast(t("nb.voiceAdded"));
        window.setTimeout(() => setToast(""), 2000);
        return;
      }
      const d = await api.hear(trimmed);
      setDraftId(d.draft_id);
      const incomingName = (d.party?.name || "").trim();
      if (!customer.name.trim() && incomingName) {
        setCustomer({
          id: d.party?.id,
          salutation: customer.salutation,
          name: incomingName,
          phone: customer.phone,
          gstin: d.party?.gstin || customer.gstin,
          address: d.party?.place || customer.address,
          stateCode:
            d.party?.state_code ||
            stateFromGstin(d.party?.gstin || customer.gstin) ||
            customer.stateCode ||
            "07",
          shipSameAsBill: customer.shipSameAsBill,
          shipName: customer.shipName,
          shipAddress: customer.shipAddress,
        });
      }
      if (d.lines?.length) {
        setItems((prev) => mergeVoiceItems(prev, itemsFromDraft(d)));
      }
      if (d.notes && !billNote.trim()) setBillNote(notesWithoutPayTag(d.notes));
      setToast(t("nb.voiceFilled"));
      window.setTimeout(() => setToast(""), 2500);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("voice.error"));
    } finally {
      setBusy(false);
    }
  }

  function startVoice() {
    setError("");
    if (!supported) {
      setError(t("voice.micUnsupported"));
      return;
    }
    if (hearing) {
      stop();
      return;
    }
    if (sttMode === "sarvam" || sttMode === "local") {
      setToast(t("voice.listening"));
    }
    listen(
      (text) => void applyVoiceText(text),
      (err) => setError(err || t("voice.error")),
    );
  }

  function openScanner(
    itemId: string,
    mode: "full" | "serial" | "barcode",
  ) {
    scanTarget.current = { itemId, mode };
    fileRef.current?.click();
  }

  async function onScanFile(file: File | null) {
    if (!file || !scanTarget.current) return;
    const { itemId, mode } = scanTarget.current;
    setBusy(true);
    setError("");
    try {
      const data = await api.ocrRead(file);
      if (mode === "barcode") {
        const code = (data.barcode || data.ean || "").trim();
        if (code) patchItem(itemId, { skuOrBarcode: code });
        else setError(t("nb.ocrNoBarcode"));
      } else {
        let patch = mapOcrToFields(data, mode === "serial" ? "serial" : "full");
        if (Object.keys(patch).length === 0 && (data.raw || "").trim()) {
          const line = (data.raw || "")
            .split(/\n/)
            .map((l) => l.trim())
            .find((l) => l.length >= 3);
          if (line) patch = { productName: line.slice(0, 80) };
        }
        if (Object.keys(patch).length === 0) {
          setError(t("nb.ocrEmpty"));
        } else {
          patchItem(itemId, patch);
          setToast(t("nb.ocrOk"));
          window.setTimeout(() => setToast(""), 2500);
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : t("nb.ocrFail"));
    } finally {
      setBusy(false);
      scanTarget.current = null;
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  function queryHsn(item: BillItem, raw: string) {
    setHsnOpenFor(item.id);
    window.clearTimeout(hsnTimer.current);
    hsnTimer.current = window.setTimeout(() => {
      const q = raw.trim() || item.productName.trim();
      const req = ++hsnReq.current;
      api
        .hsnSearch(q)
        .then((r) => {
          if (req !== hsnReq.current) return;
          setHsnHits(r.options || []);
          setHsnSource(r.source?.primary || "");
        })
        .catch(() => {});
    }, 160);
  }

  function applyHsn(itemId: string, o: HsnHit, currentGst: string) {
    patchItem(itemId, {
      hsnSac: o.hsn,
      gstRate: o.gst_rate != null ? String(o.gst_rate) : currentGst,
    });
    setHsnOpenFor(null);
  }

  function suggestHsn(item: BillItem) {
    const q = item.productName.trim() || item.hsnSac.trim();
    setHsnOpenFor(item.id);
    const req = ++hsnReq.current;
    api
      .hsnSearch(q)
      .then((r) => {
        if (req !== hsnReq.current) return;
        const opts = r.options || [];
        setHsnHits(opts);
        setHsnSource(r.source?.primary || "");
        const match = opts[0];
        if (match?.hsn && q) {
          applyHsn(item.id, match, item.gstRate);
          setToast(t("nb.hsnSuggested"));
          window.setTimeout(() => setToast(""), 2000);
        }
      })
      .catch(() => {});
  }

  function knownSku(name: string) {
    const n = name.trim().toLowerCase();
    if (!n) return null;
    return (
      stockRows.find(
        (r) =>
          (r.name || "").toLowerCase() === n ||
          (r.barcode || "").toLowerCase() === n ||
          (r.id || "").toLowerCase() === n,
      ) || null
    );
  }

  async function saveAndAdd(it: BillItem) {
    const name = it.productName.trim();
    const qty = Number(it.quantity);
    if (!name) return;
    if (!Number.isFinite(qty) || qty <= 0) {
      setError(t("nb.needQty"));
      return;
    }
    setSavingSku(it.id);
    setError("");
    try {
      let id = draftId;
      if (!id) {
        const snap = await api.hear(
          buildHearText(customer, items.filter((i) => i.productName.trim())),
        );
        id = snap.draft_id;
        setDraftId(id);
      }
      const serials = it.serialNumber
        .split(/[,\s]+/)
        .map((s) => s.trim())
        .filter((s) => s.length >= 4);
      const rateText = it.price.trim();
      const gst = it.gstRate.trim() ? Number(it.gstRate) : null;
      const idx = Math.max(0, items.findIndex((x) => x.id === it.id));
      const out = await api.admitMissingItem(id, {
        name,
        qty,
        rate: rateText ? Number(rateText) : null,
        serials,
        line_index: idx,
        hsn: it.hsnSac.trim(),
        unit: (it.unit || "pcs").toLowerCase(),
        gst_rate: gst != null && Number.isFinite(gst) ? gst : null,
      });
      setDraftId(out.draft.draft_id);
      const rows = await api.stock();
      setStockRows(rows || []);
      setToast(t("nb.savedSku"));
      window.setTimeout(() => setToast(""), 2000);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("nb.saveSkuFail"));
    } finally {
      setSavingSku(null);
    }
  }

  async function saveAsQuote() {
    const valid = items.filter((i) => i.productName.trim());
    if (!valid.length) {
      setError(t("nb.needItem"));
      return;
    }
    setBusy(true);
    try {
      const q = await api.createQuotation({
        party_id: customer.id,
        party_name: customer.name.trim(),
        notes: billNote,
        lines: valid.map((it) => ({
          name: it.productName.trim(),
          qty: Number(it.quantity) || 1,
          rate: Number(it.price) || 0,
          gst_rate: Number(it.gstRate) || 18,
          hsn: it.hsnSac.trim(),
          unit: (it.unit || "pcs").toLowerCase(),
          discount: Number(it.discount) || 0,
        })),
      });
      navigate(`/quotes/${q.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.saveFail"));
    } finally {
      setBusy(false);
    }
  }

  async function prepareBill() {
    const valid = items.filter((i) => i.productName.trim());
    if (!valid.length) {
      setError(t("nb.needItem"));
      return;
    }
    for (const it of valid) {
      if (!it.quantity.trim() || Number(it.quantity) <= 0) {
        setError(t("nb.needQty"));
        return;
      }
      if (!it.price.trim() || Number(it.price) < 0) {
        setError(t("nb.needRate"));
        return;
      }
      if (!it.gstRate.trim()) {
        setError(t("nb.needGst"));
        return;
      }
    }

    setBusy(true);
    setError("");
    try {
      if (editingId && editBlocked) {
        setError(editBlocked);
        return;
      }
      let id = editingId ? null : draftId;
      if (!id) {
        const d = await api.hear(buildHearText(customer, valid));
        id = d.draft_id;
        if (!editingId) setDraftId(id);
      }
      if (!id) {
        throw new Error(t("nb.prepareFail"));
      }

      const taxInclusive = valid.every((i) => i.gstMode === "inclusive");
      const { pay_mode, cashBanner } = payUiToApi(payUi);
      const notesParts = [
        cashBanner ? "[pay:cash]" : "",
        billNote.trim(),
      ].filter(Boolean);
      const notes = notesParts.length ? notesParts.join("\n") : null;

      let partyPick: string | undefined = customer.id;
      if (customer.name.trim()) {
        const p = await api.createParty(
          customer.name.trim(),
          customer.address.trim(),
          customer.gstin.trim(),
          customer.phone.trim(),
          customer.salutation.trim(),
        );
        partyPick = p.id;
        setCustomer((c) => ({ ...c, id: p.id }));
        setParties((rows) => {
          const next: PartyRow = {
            id: p.id,
            name: p.name || customer.name.trim(),
            place: customer.address.trim(),
            gstin: customer.gstin.trim(),
            phone: customer.phone.trim(),
            salutation: customer.salutation.trim(),
            state_code: customer.stateCode,
          };
          const rest = rows.filter((r) => r.id !== p.id);
          return [next, ...rest];
        });
      }

      let current = await api.editDraft(id, {
        party_raw: customer.name.trim() || null,
        party_pick_id: partyPick || null,
        create_party: false,
        party_state_code: customer.stateCode || null,
        party_salutation: customer.salutation.trim() || null,
        ship_same_as_bill: customer.shipSameAsBill,
        ship_name: customer.shipSameAsBill
          ? null
          : customer.shipName.trim() || null,
        ship_place: customer.shipSameAsBill
          ? null
          : customer.shipAddress.trim() || null,
        notes,
        tax_inclusive: taxInclusive,
        // S/N per line — flat draft.serials pehli item pe dump ho jata tha
        serials: [],
        gst_bill: true,
        pay_mode,
        lines: [],
      });

      // Drop extras from the end (pop order matters)
      if (current.lines.length > valid.length) {
        const drops = [];
        for (let i = current.lines.length - 1; i >= valid.length; i -= 1) {
          drops.push({ index: i, drop: true as const });
        }
        current = await api.editDraft(id, { lines: drops });
      }

      // Append missing lines
      while (current.lines.length < valid.length) {
        const idx = current.lines.length;
        const it = valid[idx];
        const sn = it.serialNumber.trim();
        current = await api.editDraft(id, {
          lines: [
            {
              index: idx,
              name: it.productName.trim(),
              qty: Number(it.quantity) || 1,
              rate: Number(it.price) || 0,
              gst_rate: Number(it.gstRate) || 18,
              hsn: it.hsnSac.trim() || null,
              unit: (it.unit || "PCS").trim() || "PCS",
              discount: Number(it.discount) || 0,
              serials: sn ? [sn] : [],
            },
          ],
        });
      }

      // Patch all lines (each line keeps its own S/N)
      await api.editDraft(id, {
        lines: valid.map((it, index) => {
          const sn = it.serialNumber.trim();
          return {
            index,
            name: it.productName.trim(),
            qty: Number(it.quantity) || 1,
            rate: Number(it.price) || 0,
            gst_rate: Number(it.gstRate) || 18,
            hsn: it.hsnSac.trim() || null,
            unit: (it.unit || "PCS").trim() || "PCS",
            discount: Number(it.discount) || 0,
            serials: sn ? [sn] : [],
            make_item: true,
          };
        }),
      });

      const stamped = editingId
        ? await api.reviseBill(editingId, id)
        : await api.stamp(id);
      try {
        if (customer.name.trim()) {
          localStorage.setItem(
            LAST_CUSTOMER_KEY,
            JSON.stringify({ ...customer, id: partyPick || customer.id }),
          );
        }
        localStorage.removeItem(DRAFT_KEY);
        localStorage.removeItem(DRAFT_KEY_LEGACY);
      } catch {
        /* ignore */
      }
      navigate(`/invoice/${stamped.instrument_id}`, { state: { stamp: stamped } });
    } catch (e) {
      setError(e instanceof Error ? e.message : t("nb.prepareFail"));
    } finally {
      setBusy(false);
    }
  }

  const halfRates = [...totals.byRate.keys()].filter((r) => r > 0);
  const singleHalf =
    halfRates.length === 1 ? halfGstLabel(halfRates[0]) : null;

  const partyHits = useMemo(() => {
    const q = customer.name.trim().toLowerCase();
    const rows = parties.filter((p) => (p.name || "").trim());
    const matched = q
      ? rows.filter((p) => {
          const blob = `${p.name} ${p.place || ""} ${p.phone || ""} ${p.gstin || ""}`.toLowerCase();
          return blob.includes(q);
        })
      : rows;
    return matched.slice(0, 8);
  }, [parties, customer.name]);

  return (
    <div className="nb-page">
      <header className="nb-header">
        <button
          type="button"
          className="nb-icon-btn"
          aria-label={t("common.back")}
          onClick={() => {
            if (editingId) navigate("/bills");
            else navigate(-1);
          }}
        >
          <IconBack />
        </button>
        <div>
          <h1 className="nb-header-title">
            {editingId && editNumber
              ? t("bills.editing", { n: editNumber })
              : t("billing.new")}
          </h1>
          <p className="nb-header-sub">
            {customerDisplayName(customer) ||
              (editingId ? t("bills.editHint") : t("nb.subtitle"))}
          </p>
        </div>
        <div className="nb-header-actions">
          {editingId ? null : (
            <button type="button" className="nb-draft-btn" onClick={saveDraftLocal}>
              <IconSave size={18} />
              {t("nb.saveDraft")}
            </button>
          )}
          <button
            type="button"
            className="nb-icon-btn"
            aria-label={t("nav.more")}
            onClick={() => navigate("/more")}
          >
            <IconMore />
          </button>
        </div>
      </header>

      <div className="nb-body">
        {toast ? <p className="nb-toast">✓ {toast}</p> : null}
        {error ? <p className="nb-error">{error}</p> : null}

        <section>
          <p className="nb-section-label">
            <IconUser size={16} />
            {t("billing.customer")}
          </p>
          <div className="nb-card">
            <div className="nb-customer-row">
              <div className="nb-avatar">
                <IconUser size={20} />
              </div>
              <div>
                <p className="nb-customer-name">
                  {customerDisplayName(customer) || t("nb.pickCustomer")}
                </p>
                <p className="nb-customer-meta">
                  {t("nb.mobileShort")}: {customer.phone.trim() || "—"}
                  {" | "}
                  GST: {customer.gstin.trim() || "—"}
                  {" | "}
                  {t("nb.placeOfSupply")}:{" "}
                  {GST_STATES.find((s) => s.code === customer.stateCode)?.label ||
                    customer.stateCode ||
                    "—"}
                  {customer.address.trim()
                    ? ` | ${t("nb.billingAddress")}: ${customer.address.trim()}`
                    : ""}
                  {!customer.shipSameAsBill &&
                  (customer.shipName.trim() || customer.shipAddress.trim())
                    ? ` | ${t("nb.shipTo")}: ${
                        customer.shipName.trim() || customer.name.trim() || "—"
                      }${
                        customer.shipAddress.trim()
                          ? ` · ${customer.shipAddress.trim()}`
                          : ""
                      }`
                    : ""}
                </p>
              </div>
              <button
                type="button"
                className="nb-change-btn"
                onClick={() => setEditingCustomer((v) => !v)}
              >
                <IconEdit size={16} />
                {t("nb.change")}
              </button>
            </div>
            {editingCustomer ? (
              <div className="nb-customer-edit">
                <div
                  className="nb-row-3"
                  style={{ gridTemplateColumns: "110px 1fr" }}
                >
                  <label className="nb-field">
                    <span>{t("nb.salutation")}</span>
                    <select
                      className="nb-select"
                      value={customer.salutation}
                      onChange={(e) =>
                        setCustomer((c) => ({
                          ...c,
                          salutation: e.target.value,
                        }))
                      }
                    >
                      {SALUTATIONS.map((s) => (
                        <option key={s.code || "none"} value={s.code}>
                          {s.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="nb-field">
                    <FieldLabel label={t("billing.customer")} required />
                    <div className="nb-suggest-wrap">
                      <input
                        className="nb-input"
                        value={customer.name}
                        onChange={(e) => {
                          setCustomer((c) => ({
                            ...c,
                            name: e.target.value,
                            id: undefined,
                          }));
                          setPartySuggestOpen(true);
                        }}
                        onFocus={() => setPartySuggestOpen(true)}
                        onBlur={() => {
                          window.setTimeout(() => setPartySuggestOpen(false), 180);
                        }}
                        placeholder={t("nb.customerPh")}
                        autoComplete="off"
                      />
                      {partySuggestOpen && partyHits.length ? (
                        <ul className="nb-suggest" role="listbox">
                          {partyHits.map((p) => (
                            <li key={p.id}>
                              <button
                                type="button"
                                className="nb-suggest-item"
                                onMouseDown={(e) => e.preventDefault()}
                                onClick={() => {
                                  setCustomer((c) => customerFromParty(p, c));
                                  setPartySuggestOpen(false);
                                }}
                              >
                                <span className="nb-suggest-name">{p.name}</span>
                                <span className="nb-suggest-meta">
                                  {[p.phone, p.place, p.gstin]
                                    .map((x) => (x || "").trim())
                                    .filter(Boolean)
                                    .join(" · ") || "Saved customer"}
                                </span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  </label>
                </div>
                <label className="nb-field">
                  <span>{t("nb.billingAddress")}</span>
                  <textarea
                    className="nb-textarea"
                    value={customer.address}
                    onChange={(e) =>
                      setCustomer((c) => ({ ...c, address: e.target.value }))
                    }
                    placeholder={t("nb.addressPh")}
                    rows={2}
                  />
                </label>
                <div className="nb-row-3" style={{ gridTemplateColumns: "1fr 1fr" }}>
                  <label className="nb-field">
                    <span>{t("nb.mobile")}</span>
                    <input
                      className="nb-input"
                      value={customer.phone}
                      onChange={(e) =>
                        setCustomer((c) => ({ ...c, phone: e.target.value }))
                      }
                      inputMode="tel"
                      placeholder="9876543210"
                    />
                  </label>
                  <label className="nb-field">
                    <span>GSTIN</span>
                    <input
                      className="nb-input"
                      value={customer.gstin}
                      onChange={(e) => {
                        const gstin = e.target.value.toUpperCase();
                        const fromGst = stateFromGstin(gstin);
                        setCustomer((c) => ({
                          ...c,
                          gstin,
                          stateCode: fromGst || c.stateCode,
                        }));
                      }}
                      placeholder="27ABCDE1234F1Z5"
                    />
                  </label>
                </div>
                <label className="nb-field">
                  <FieldLabel label={t("nb.placeOfSupply")} required />
                  <select
                    className="nb-select"
                    value={customer.stateCode || "07"}
                    onChange={(e) =>
                      setCustomer((c) => ({ ...c, stateCode: e.target.value }))
                    }
                  >
                    {GST_STATES.map((s) => (
                      <option key={s.code} value={s.code}>
                        {s.label}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="nb-ship-block">
                  <p className="nb-ship-title">{t("nb.shipTo")}</p>
                  <label className="nb-check">
                    <input
                      type="checkbox"
                      checked={customer.shipSameAsBill}
                      onChange={(e) => {
                        const on = e.target.checked;
                        setCustomer((c) => ({
                          ...c,
                          shipSameAsBill: on,
                          ...(on ? { shipName: "", shipAddress: "" } : {}),
                        }));
                      }}
                    />
                    <span>{t("nb.shipSameAsBill")}</span>
                  </label>
                  {!customer.shipSameAsBill ? (
                    <>
                      <label className="nb-field">
                        <span>{t("nb.shipName")}</span>
                        <input
                          className="nb-input"
                          value={customer.shipName}
                          onChange={(e) =>
                            setCustomer((c) => ({
                              ...c,
                              shipName: e.target.value,
                              shipSameAsBill: false,
                            }))
                          }
                          placeholder={t("nb.shipNamePh")}
                        />
                      </label>
                      <label className="nb-field">
                        <span>{t("nb.shipAddress")}</span>
                        <input
                          className="nb-input"
                          value={customer.shipAddress}
                          onChange={(e) =>
                            setCustomer((c) => ({
                              ...c,
                              shipAddress: e.target.value,
                              shipSameAsBill: false,
                            }))
                          }
                          placeholder={t("nb.shipAddressPh")}
                        />
                      </label>
                    </>
                  ) : (
                    <p className="nb-ship-hint">{t("nb.shipSameHint")}</p>
                  )}
                </div>
              </div>
            ) : null}
          </div>
        </section>

        <section>
          <p className="nb-section-label">{t("nb.payment")}</p>
          <div className="nb-pay-seg" role="group" aria-label={t("nb.payment")}>
            {(
              [
                ["", "nb.payBlank"],
                ["cash", "nb.payCash"],
                ["credit", "nb.payCredit"],
                ["upi", "nb.payUpi"],
                ["bank", "nb.payBank"],
              ] as const
            ).map(([val, key]) => (
              <button
                key={val || "blank"}
                type="button"
                className={payUi === val ? "active" : undefined}
                onClick={() => setPayUi(val)}
              >
                {t(key)}
              </button>
            ))}
          </div>
        </section>

        <div className="nb-voice-bar">
          <p className="nb-voice-prompt">
            <IconMic size={18} />
            {voiceHint
              ? `“${voiceHint}”`
              : t("nb.voicePrompt")}
          </p>
          <button
            type="button"
            className="nb-voice-btn"
            aria-pressed={hearing}
            onClick={startVoice}
            disabled={busy}
          >
            <IconWave size={16} />
            {hearing ? t("voice.listening") : t("nb.voiceAdd")}
          </button>
        </div>

        <div className="nb-quick">
          <button
            type="button"
            className="nb-quick-btn"
            onClick={() => {
              const id = items[0]?.id || emptyItem().id;
              if (!items.length) setItems([emptyItem()]);
              openScanner(items[0]?.id || id, "full");
            }}
          >
            <span className="ico">
              <IconCamera size={20} />
            </span>
            <strong>{t("nb.scan")}</strong>
            <span>{t("nb.scanSub")}</span>
          </button>
          <button type="button" className="nb-quick-btn" onClick={addItem}>
            <span className="ico">
              <IconPlus size={20} />
            </span>
            <strong>{t("nb.manual")}</strong>
            <span>{t("nb.manualSub")}</span>
          </button>
        </div>

        <section>
          <div className="nb-items-head">
            <p className="nb-section-label">
              <IconBox size={16} />
              {t("nb.items", { n: itemCount })}
            </p>
            <button type="button" className="nb-link-add" onClick={addItem}>
              + {t("nb.addItem")}
            </button>
          </div>

          {items.map((it, idx) => (
            <div className="nb-item-card" key={it.id}>
              <div className="nb-item-top">
                <span className="nb-item-num">{idx + 1}</span>
                <button
                  type="button"
                  className="nb-trash"
                  aria-label={t("nb.deleteItem")}
                  onClick={() => removeItem(it.id)}
                >
                  <IconTrash size={18} />
                </button>
              </div>

              <label className="nb-field">
                <FieldLabel label={t("nb.productName")} required />
                <input
                  className="nb-input"
                  value={it.productName}
                  onChange={(e) => patchItem(it.id, { productName: e.target.value })}
                  placeholder="Crompton LED Bulb 9W"
                />
              </label>
              {it.productName.trim() && !knownSku(it.productName) ? (
                <button
                  type="button"
                  className="nb-link-add"
                  disabled={savingSku === it.id}
                  onClick={() => void saveAndAdd(it)}
                >
                  {savingSku === it.id ? t("common.loading") : t("nb.saveAndAdd")}
                </button>
              ) : null}

              <div className="nb-row-4">
                <label className="nb-field">
                  <FieldLabel label={t("billing.qty")} required />
                  <input
                    className="nb-input"
                    value={it.quantity}
                    onChange={(e) => patchItem(it.id, { quantity: e.target.value })}
                    inputMode="decimal"
                  />
                </label>
                <label className="nb-field">
                  <FieldLabel label={t("billing.unit")} required />
                  <select
                    className="nb-select"
                    value={it.unit || "PCS"}
                    onChange={(e) => patchItem(it.id, { unit: e.target.value })}
                  >
                    {BILL_UNITS.map((u) => (
                      <option key={u.code} value={u.code}>
                        {u.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="nb-field">
                  <FieldLabel label={t("nb.rate")} required />
                  <input
                    className="nb-input"
                    value={it.price}
                    onChange={(e) => patchItem(it.id, { price: e.target.value })}
                    inputMode="decimal"
                  />
                </label>
                <label className="nb-field">
                  <span>{t("nb.discount")}</span>
                  <input
                    className="nb-input"
                    value={it.discount}
                    onChange={(e) => patchItem(it.id, { discount: e.target.value })}
                    inputMode="decimal"
                  />
                </label>
              </div>

              <div className="nb-row-4">
                <label className="nb-field">
                  <FieldLabel label={t("nb.gstRate")} required />
                  <select
                    className="nb-select"
                    value={it.gstRate}
                    onChange={(e) => patchItem(it.id, { gstRate: e.target.value })}
                  >
                    {GST_RATES.map((r) => (
                      <option key={r} value={r}>
                        {r}%
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="nb-gst-mode">
                <span>{t("nb.gstMode")}</span>
                <div className="nb-seg">
                  <button
                    type="button"
                    className={it.gstMode === "exclusive" ? "active" : undefined}
                    onClick={() => patchItem(it.id, { gstMode: "exclusive" })}
                  >
                    {it.gstMode === "exclusive" ? "✓ " : ""}
                    {t("nb.gstExclusive")}
                  </button>
                  <button
                    type="button"
                    className={it.gstMode === "inclusive" ? "active" : undefined}
                    onClick={() => patchItem(it.id, { gstMode: "inclusive" })}
                  >
                    {it.gstMode === "inclusive" ? "✓ " : ""}
                    {t("nb.gstInclusive")}
                  </button>
                </div>
              </div>

              <div className="nb-row-3">
                <label className="nb-field">
                  <span>{t("nb.sku")}</span>
                  <div className="nb-input-wrap">
                    <input
                      className="nb-input"
                      value={it.skuOrBarcode}
                      onChange={(e) =>
                        patchItem(it.id, { skuOrBarcode: e.target.value })
                      }
                      placeholder={t("nb.scanOrEnter")}
                    />
                    <button
                      type="button"
                      className="nb-input-ico"
                      aria-label={t("nb.scan")}
                      onClick={() => openScanner(it.id, "barcode")}
                    >
                      <IconScan size={18} />
                    </button>
                  </div>
                </label>
                <label className="nb-field">
                  <span>{t("nb.hsn")}</span>
                  <div className="nb-input-wrap">
                    <input
                      className="nb-input"
                      value={it.hsnSac}
                      onChange={(e) => {
                        patchItem(it.id, { hsnSac: e.target.value });
                        queryHsn(it, e.target.value);
                      }}
                      placeholder={t("nb.searchOrEnter")}
                      onFocus={() => queryHsn(it, it.hsnSac || it.productName)}
                    />
                    <button
                      type="button"
                      className="nb-input-ico"
                      aria-label={t("nb.searchHsn")}
                      onClick={() => suggestHsn(it)}
                    >
                      <IconSearch size={18} />
                    </button>
                  </div>
                  {hsnOpenFor === it.id && hsnHits.length ? (
                    <div className="nb-hsn-panel">
                      {hsnSource ? (
                        <p className="nb-hsn-src">{t("nb.hsnHint")}</p>
                      ) : null}
                      {hsnHits.map((o) => (
                        <button
                          type="button"
                          key={`${o.hsn}-${o.label}`}
                          className="nb-hsn-opt"
                          onClick={() => applyHsn(it.id, o, it.gstRate)}
                        >
                          <span>
                            {o.hsn} · {o.label}
                            {o.gst_rate != null ? ` (${o.gst_rate}%)` : ""}
                          </span>
                          {o.related?.length ? (
                            <span className="nb-hsn-rel">
                              {t("nb.hsnRelated")}: {o.related.slice(0, 4).join(" / ")}
                            </span>
                          ) : o.digits ? (
                            <span className="nb-hsn-rel">{o.digits}-digit</span>
                          ) : null}
                        </button>
                      ))}
                    </div>
                  ) : null}
                </label>
                <label className="nb-field">
                  <span>{t("nb.serial")}</span>
                  <div className="nb-input-wrap">
                    <input
                      className="nb-input"
                      value={it.serialNumber}
                      onChange={(e) =>
                        patchItem(it.id, { serialNumber: e.target.value })
                      }
                      placeholder={t("nb.scanOrEnter")}
                    />
                    <button
                      type="button"
                      className="nb-input-ico"
                      aria-label={t("nb.scanSerial")}
                      onClick={() => openScanner(it.id, "serial")}
                    >
                      <IconScan size={18} />
                    </button>
                  </div>
                </label>
              </div>

              <label className="nb-field">
                <span>{t("nb.itemNote")}</span>
                <textarea
                  className="nb-textarea"
                  value={it.note}
                  onChange={(e) => patchItem(it.id, { note: e.target.value })}
                  placeholder={t("nb.itemNotePh")}
                  rows={2}
                />
              </label>
            </div>
          ))}

          <button type="button" className="nb-add-more" onClick={addItem}>
            + {t("nb.addAnother")}
          </button>
        </section>

        <div className="nb-footer-grid">
          <label className="nb-field">
            <span className="nb-section-label" style={{ marginBottom: 0 }}>
              <IconNote size={14} />
              {t("nb.billNote")}
            </span>
            <textarea
              className="nb-textarea"
              value={billNote}
              onChange={(e) => setBillNote(e.target.value)}
              placeholder={t("nb.billNotePh")}
              rows={3}
            />
          </label>

          <div className="nb-totals">
            <div className="nb-total-row">
              <span>{t("nb.taxable")}</span>
              <strong>{formatPaise(totals.taxablePaise)}</strong>
            </div>
            {totals.cgstPaise > 0 || totals.sgstPaise > 0 ? (
              <>
                <div className="nb-total-row">
                  <span>
                    {singleHalf
                      ? `CGST ${singleHalf}%`
                      : "CGST"}
                  </span>
                  <strong>{formatPaise(totals.cgstPaise)}</strong>
                </div>
                <div className="nb-total-row">
                  <span>
                    {singleHalf
                      ? `SGST ${singleHalf}%`
                      : "SGST"}
                  </span>
                  <strong>{formatPaise(totals.sgstPaise)}</strong>
                </div>
              </>
            ) : null}
            {totals.roundOffPaise ? (
              <div className="nb-total-row">
                <span>{t("nb.roundOff")}</span>
                <strong>{formatPaise(totals.roundOffPaise)}</strong>
              </div>
            ) : null}
            <div className="nb-grand">
              <span>{t("nb.grand")}</span>
              <strong>{formatPaise(totals.totalPaise)}</strong>
            </div>
          </div>
        </div>
      </div>

      <div className="nb-cta-wrap">
        <button
          type="button"
          className="nb-cta"
          disabled={busy || Boolean(editBlocked)}
          onClick={() => void prepareBill()}
        >
          <IconDoc size={20} />
          {busy
            ? t("common.loading")
            : editingId
              ? t("bills.saveEdit")
              : t("billing.ready")}
        </button>
        {!editingId ? (
          <button
            type="button"
            className="nb-add-more"
            disabled={busy}
            onClick={() => void saveAsQuote()}
          >
            {t("quotes.saveFromBill")}
          </button>
        ) : null}
      </div>

      <input
        ref={fileRef}
        className="nb-hidden-file"
        type="file"
        accept="image/*,image/jpeg,image/png,image/webp"
        onChange={(e) => void onScanFile(e.target.files?.[0] || null)}
      />
    </div>
  );
}
