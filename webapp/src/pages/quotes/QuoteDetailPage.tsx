import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { QuotationOut } from "@/api/types";
import { IconBack } from "@/components/icons";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/bills.css";
import "@/styles/quotes.css";

export function QuoteDetailPage() {
  useLocale();
  const { id } = useParams();
  const navigate = useNavigate();
  const [q, setQ] = useState<QuotationOut | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [pay, setPay] = useState<"cash" | "udhaar" | "bank">("cash");

  async function load() {
    if (!id) return;
    try {
      setQ(await api.getQuotation(Number(id)));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.loadFail"));
    }
  }

  useEffect(() => {
    void load();
  }, [id]);

  async function act(fn: () => Promise<unknown>) {
    setBusy("1");
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.saveFail"));
    } finally {
      setBusy("");
    }
  }

  async function convert(haan: boolean) {
    if (!q) return;
    setBusy(haan ? "haan" : "draft");
    try {
      const out = await api.quoteConvert(q.id, haan, pay);
      if (haan && out.stamped?.instrument_id) {
        navigate(`/invoice/${out.stamped.instrument_id}`, {
          state: { stamp: out.stamped },
        });
        return;
      }
      setQ(out.quotation);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.saveFail"));
    } finally {
      setBusy("");
    }
  }

  const open = q && !["converted", "cancelled", "expired"].includes(q.status);

  return (
    <div className="bl-page">
      <header className="bl-header">
        <button
          type="button"
          className="icon-btn"
          aria-label={t("common.back")}
          onClick={() => navigate("/quotes")}
        >
          <IconBack />
        </button>
        <div>
          <h1 className="bl-title">{q?.number || t("quotes.title")}</h1>
          <p className="bl-sub">
            {q ? t(`quotes.status.${q.status}`) : t("common.loading")}
          </p>
        </div>
      </header>
      {error ? <p className="bl-empty">{error}</p> : null}
      {q ? (
        <>
          <div className="qt-card">
            <p>
              <strong>{q.party_name || "—"}</strong>
            </p>
            <p>{formatPaise(q.grand_total_paise)}</p>
            <p className="qt-note">{t("quotes.noStock")}</p>
            <ul className="qt-lines">
              {(q.lines || []).map((ln, i) => (
                <li key={i}>
                  {ln.name} · {ln.qty} × ₹{ln.rate}
                </li>
              ))}
            </ul>
          </div>
          {open ? (
            <div className="qt-actions">
              {q.status === "draft" ? (
                <button
                  type="button"
                  className="bl-new"
                  disabled={Boolean(busy)}
                  onClick={() => void act(() => api.quoteSend(q.id))}
                >
                  {t("quotes.send")}
                </button>
              ) : null}
              {q.status === "sent" ? (
                <button
                  type="button"
                  className="bl-new"
                  disabled={Boolean(busy)}
                  onClick={() => void act(() => api.quoteAccept(q.id))}
                >
                  {t("quotes.accept")}
                </button>
              ) : null}
              <label className="qt-pay">
                {t("nb.payment")}
                <select
                  value={pay}
                  onChange={(e) => setPay(e.target.value as typeof pay)}
                >
                  <option value="cash">{t("billing.cash")}</option>
                  <option value="bank">{t("billing.upi")}</option>
                  <option value="udhaar">{t("billing.credit")}</option>
                </select>
              </label>
              <button
                type="button"
                className="qt-haan"
                disabled={Boolean(busy)}
                onClick={() => void convert(true)}
              >
                {busy === "haan" ? t("common.loading") : t("quotes.haanBill")}
              </button>
              <button
                type="button"
                className="qt-cancel"
                disabled={Boolean(busy)}
                onClick={() => void act(() => api.quoteCancel(q.id))}
              >
                {t("quotes.cancel")}
              </button>
            </div>
          ) : q.converted_instrument_id ? (
            <button
              type="button"
              className="bl-new"
              onClick={() => navigate(`/invoice/${q.converted_instrument_id}`)}
            >
              {t("quotes.openBill")}
            </button>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
