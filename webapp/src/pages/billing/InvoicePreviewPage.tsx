import { useEffect, useMemo, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { SlipOut, StampOut } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { gstBillShareText, waDigits, whatsappBillHref } from "@/billing/billModel";
import { Button } from "@/components/Button";
import { IconCheck } from "@/components/icons";
import { formatPaise } from "@/components/Page";
import { brand, readBrandStorage } from "@/config/brand";
import { t } from "@/i18n";
import { androidBluetooth, printCancelled, printEscPos } from "@/print/bluetoothPrinter";
import { BillCompliance } from "@/pages/billing/BillCompliance";
import { SlipPreview } from "@/print/SlipPreview";
import "@/styles/invoice.css";

const STAMP_KEY = "barkat_last_stamp";
const STAMP_KEY_LEGACY = "saarthi_last_stamp";
const LAST_CUSTOMER_KEY = "barkat_last_customer";
const LAST_CUSTOMER_KEY_LEGACY = "saarthi_last_customer";

function readStamp(fromNav: StampOut | undefined, id: string | undefined): StampOut | null {
  if (fromNav) {
    try {
      sessionStorage.setItem(STAMP_KEY, JSON.stringify(fromNav));
    } catch {
      /* ignore */
    }
    return fromNav;
  }
  try {
    const raw = sessionStorage.getItem(STAMP_KEY) || sessionStorage.getItem(STAMP_KEY_LEGACY);
    if (!raw) return null;
    const s = JSON.parse(raw) as StampOut;
    if (id && String(s.instrument_id) !== String(id)) return null;
    return s;
  } catch {
    return null;
  }
}

function lastCustomerPhone(): string {
  try {
    const raw = readBrandStorage(LAST_CUSTOMER_KEY, LAST_CUSTOMER_KEY_LEGACY);
    if (!raw) return "";
    const c = JSON.parse(raw) as { phone?: string };
    return (c.phone || "").trim();
  } catch {
    return "";
  }
}

export function InvoicePreviewPage() {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const navStamp = (location.state as { stamp?: StampOut } | null)?.stamp;
  const sessionStamp = useMemo(() => readStamp(navStamp, id), [navStamp, id]);
  const justMade = Boolean(navStamp || sessionStamp);
  const [fetched, setFetched] = useState<StampOut | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [tax, setTax] = useState<{
    taxable: number;
    cgst: number;
    sgst: number;
    igst: number;
    grand: number;
    half: string;
  } | null>(null);
  const [slipView, setSlipView] = useState<SlipOut | null>(null);
  const [notice, setNotice] = useState("");
  const [detailPhone, setDetailPhone] = useState("");
  const [detailParty, setDetailParty] = useState("");
  const [gstBill, setGstBill] = useState(true);

  useEffect(() => {
    const n = Number(id);
    if (!n) return;
    let cancelled = false;
    api
      .getBill(n)
      .then((b) => {
        if (cancelled) return;
        if (!sessionStamp) {
          setFetched({
            instrument_id: b.instrument_id,
            number: b.number,
            dated: b.dated,
            kind: b.kind,
            pay_mode: b.pay_mode,
            grand_total_paise: b.grand_total_paise,
            pdf_url: b.pdf_url || "",
            already_stamped: true,
            party_name: b.draft?.party?.name,
            party_phone: b.party_phone,
          });
        }
        setDetailPhone(b.party_phone || "");
        setDetailParty(b.draft?.party?.name || "");
        setGstBill(b.draft?.gst_bill !== false);
        setCanEdit(b.can_edit);
        const rate = Number(
          b.draft?.lines?.[0]?.sku?.gst_rate ?? b.draft?.lines?.[0]?.gst_rate ?? 18,
        );
        const h = rate / 2;
        setTax({
          taxable: b.draft?.totals?.taxable_paise ?? 0,
          cgst: b.draft?.totals?.cgst_paise ?? 0,
          sgst: b.draft?.totals?.sgst_paise ?? 0,
          igst: b.draft?.totals?.igst_paise ?? 0,
          grand: b.grand_total_paise,
          half: Number.isInteger(h) ? String(h) : String(Number(h.toFixed(2))),
        });
        setLoadError("");
      })
      .catch((e) => {
        if (cancelled || sessionStamp) return;
        setLoadError(e instanceof Error ? e.message : t("bills.loadFail"));
      });
    return () => {
      cancelled = true;
    };
  }, [id, sessionStamp]);

  const stamp = sessionStamp || fetched;

  useEffect(() => {
    const billId = stamp?.instrument_id;
    if (!billId) return;
    let cancelled = false;
    api
      .slip(billId)
      .then((row) => {
        if (!cancelled) setSlipView(row);
      })
      .catch(() => {
        /* preview is optional; the bill stays stamped */
      });
    return () => {
      cancelled = true;
    };
  }, [stamp?.instrument_id]);

  const pdfUrl = stamp?.pdf_url || "";
  const shopName =
    slipView?.shop_name ||
    me?.businesses.find((b) => b.id === me.active_business_id)?.legal_name ||
    brand.nameHinglish;
  const partyPhone = stamp?.party_phone || detailPhone || lastCustomerPhone();
  const partyName = stamp?.party_name || detailParty;
  const waPhone = waDigits(partyPhone);
  const waHref = stamp
    ? whatsappBillHref(
        partyPhone,
        gstBillShareText({
          shop: shopName,
          number: stamp.number,
          party: partyName,
          gst: gstBill,
          lines: slipView?.lines.map((line) => ({
            name: line.name,
            qty: line.qty,
            amountPaise: line.amount_paise,
          })),
          taxablePaise: tax?.taxable,
          cgstPaise: tax?.cgst,
          sgstPaise: tax?.sgst,
          igstPaise: tax?.igst,
          grandPaise: stamp.grand_total_paise,
        }),
      )
    : "";

  async function printSlip() {
    if (!stamp) return;
    setError("");
    setNotice("");
    setBusy(true);
    try {
      if (androidBluetooth()) {
        const bytes = await api.slipBytes(stamp.instrument_id);
        await printEscPos(bytes);
        setNotice(t("invoice.slipSent"));
        return;
      }
      if (pdfUrl) {
        window.open(pdfUrl, "_blank", "noopener,noreferrer");
        return;
      }
      window.print();
    } catch (e) {
      if (printCancelled(e)) return;
      setError(t("invoice.slipFail"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="inv-page">
      {justMade ? (
        <div className="inv-success">
          <div className="inv-check" aria-hidden>
            <IconCheck size={36} />
          </div>
          <h1>{t("invoice.ready")}</h1>
          {stamp ? (
            <p className="inv-no">
              Invoice #{stamp.number}
              <br />
              {formatPaise(stamp.grand_total_paise)}
            </p>
          ) : null}
          <ul className="inv-checks">
            {stamp?.khata ? <li>{t("invoice.khataEntry")}</li> : null}
            {stamp?.stock_moved ? <li>{t("invoice.stockUpdated")}</li> : null}
            <li>{t("invoice.inTodayBooks")}</li>
          </ul>
        </div>
      ) : (
        <div className="inv-view">
          <h1>{t("invoice.taxTitle")}</h1>
          {stamp ? (
            <p className="inv-no">
              {stamp.number} · {formatPaise(stamp.grand_total_paise)}
            </p>
          ) : (
            <p>{loadError || t("common.loading")}</p>
          )}
        </div>
      )}

      {tax ? (
        <div className="inv-gst">
          <div className="confirm-row">
            <span>{t("invoice.taxableAmt")}</span>
            <strong>{formatPaise(tax.taxable)}</strong>
          </div>
          {tax.cgst ? (
            <div className="confirm-row">
              <span>CGST{tax.half ? ` (${tax.half}%)` : ""}</span>
              <strong>{formatPaise(tax.cgst)}</strong>
            </div>
          ) : null}
          {tax.sgst ? (
            <div className="confirm-row">
              <span>SGST{tax.half ? ` (${tax.half}%)` : ""}</span>
              <strong>{formatPaise(tax.sgst)}</strong>
            </div>
          ) : null}
          {tax.igst ? (
            <div className="confirm-row">
              <span>IGST</span>
              <strong>{formatPaise(tax.igst)}</strong>
            </div>
          ) : null}
          <div className="confirm-row">
            <span>{t("invoice.totalTax")}</span>
            <strong>{formatPaise(tax.cgst + tax.sgst + tax.igst)}</strong>
          </div>
          <div className="confirm-row">
            <span>{t("nb.grand")}</span>
            <strong>{formatPaise(tax.grand)}</strong>
          </div>
        </div>
      ) : null}

      {slipView ? <SlipPreview slip={slipView} /> : null}
      {stamp?.number ? (
        <BillCompliance number={stamp.number} kind={stamp.kind} />
      ) : null}

      {notice ? <p className="inv-hint">{notice}</p> : null}
      {error ? <p className="inv-err">{error}</p> : null}

      <div className="inv-actions">
        {waHref ? (
          <a className="inv-wa" href={waHref} target="_blank" rel="noopener noreferrer">
            {t("invoice.whatsapp")}
          </a>
        ) : null}
        {waHref ? (
          <p className="inv-hint">
            {waPhone
              ? t("invoice.whatsappReady", { phone: waPhone })
              : t("invoice.whatsappPick")}
          </p>
        ) : null}
        {justMade && stamp?.party_id ? (
          <Button variant="secondary" block onClick={() => navigate(`/customers/${stamp.party_id}`)}>
            {t("invoice.seeLedger")}
          </Button>
        ) : null}
        {justMade ? (
          <Button variant="secondary" block onClick={() => navigate("/home")}>
            {t("invoice.home")}
          </Button>
        ) : null}
        {pdfUrl ? (
          <Button
            variant="secondary"
            block
            onClick={() => window.open(pdfUrl, "_blank", "noopener,noreferrer")}
          >
            {t("invoice.pdf")}
          </Button>
        ) : null}
        <Button variant="secondary" block onClick={() => window.print()}>
          {t("invoice.print")}
        </Button>
        <Button
          variant="secondary"
          block
          disabled={busy || !stamp}
          onClick={() => void printSlip()}
        >
          {t("invoice.slip")}
        </Button>
        {!androidBluetooth() ? <p className="inv-hint">{t("invoice.slipPdf")}</p> : null}
        {stamp && canEdit ? (
          <Button
            variant="secondary"
            block
            onClick={() => navigate(`/invoice/new?edit=${stamp.instrument_id}`)}
          >
            {t("invoice.edit")}
          </Button>
        ) : null}
        {!justMade ? (
          <Button variant="ghost" block onClick={() => navigate("/home")}>
            {t("invoice.home")}
          </Button>
        ) : null}
      </div>
      <p className="inv-hint">{t("invoice.whatsappHint")}</p>
    </div>
  );
}
