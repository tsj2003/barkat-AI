import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { QuotationOut } from "@/api/types";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/bills.css";
import "@/styles/quotes.css";

export function QuotesPage() {
  useLocale();
  const navigate = useNavigate();
  const [rows, setRows] = useState<QuotationOut[]>([]);
  const [error, setError] = useState("");
  const [party, setParty] = useState("");
  const [item, setItem] = useState("");
  const [qty, setQty] = useState("1");
  const [rate, setRate] = useState("");
  const [busy, setBusy] = useState(false);

  async function load() {
    try {
      const data = await api.quotations();
      setRows(data.quotations || []);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.loadFail"));
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function createQuote() {
    if (!item.trim() || !rate) return;
    setBusy(true);
    try {
      const q = await api.createQuotation({
        party_name: party.trim(),
        lines: [
          {
            name: item.trim(),
            qty: Number(qty) || 1,
            rate: Number(rate) || 0,
            gst_rate: 18,
            unit: "pcs",
          },
        ],
      });
      setItem("");
      setRate("");
      navigate(`/quotes/${q.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("quotes.saveFail"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="bl-page">
      <header className="bl-header">
        <div>
          <h1 className="bl-title">{t("quotes.title")}</h1>
          <p className="bl-sub">{t("quotes.hint")}</p>
        </div>
      </header>

      <form
        className="qt-new"
        onSubmit={(e) => {
          e.preventDefault();
          void createQuote();
        }}
      >
        <p className="qt-new-label">{t("quotes.new")}</p>
        <input
          className="bl-search"
          placeholder={t("quotes.partyPh")}
          value={party}
          onChange={(e) => setParty(e.target.value)}
        />
        <div className="qt-new-row">
          <input
            className="bl-search"
            placeholder={t("quotes.itemPh")}
            value={item}
            onChange={(e) => setItem(e.target.value)}
            required
          />
          <input
            className="bl-search"
            placeholder={t("billing.qty")}
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            inputMode="decimal"
          />
          <input
            className="bl-search"
            placeholder={t("nb.rate")}
            value={rate}
            onChange={(e) => setRate(e.target.value)}
            inputMode="decimal"
            required
          />
        </div>
        <button type="submit" className="bl-new" disabled={busy}>
          {busy ? t("common.loading") : t("quotes.saveDraft")}
        </button>
      </form>

      {error ? <p className="bl-empty">{error}</p> : null}

      <ul className="qt-list">
        {rows.map((q) => (
          <li key={q.id}>
            <button
              type="button"
              className="qt-row"
              onClick={() => navigate(`/quotes/${q.id}`)}
            >
              <strong>{q.number}</strong>
              <span>{q.party_name || "—"}</span>
              <span>{formatPaise(q.grand_total_paise)}</span>
              <em className={`qt-st qt-st-${q.status}`}>{t(`quotes.status.${q.status}`)}</em>
            </button>
          </li>
        ))}
      </ul>
      {!rows.length && !error ? <p className="bl-empty">{t("quotes.empty")}</p> : null}
    </div>
  );
}
