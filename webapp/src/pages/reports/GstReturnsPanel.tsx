import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { GstReturnsOut, Gstr2bMatchOut } from "@/api/types";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";

function thisMonth() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function statusLabel(status: Gstr2bMatchOut["rows"][number]["status"]) {
  if (status === "matched") return t("reports.gstr2bMatched");
  if (status === "mismatch") return t("reports.gstr2bMismatch");
  if (status === "missing_in_books") return t("reports.gstr2bMissingBooks");
  return t("reports.gstr2bMissing2b");
}

export function GstReturnsPanel() {
  useLocale();
  const [month, setMonth] = useState(thisMonth);
  const [data, setData] = useState<GstReturnsOut | null>(null);
  const [error, setError] = useState("");
  const [match, setMatch] = useState<Gstr2bMatchOut | null>(null);
  const [matchError, setMatchError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setError("");
    api
      .gstReturns(month)
      .then((row) => {
        if (!cancelled) setData(row);
      })
      .catch((e) => {
        if (!cancelled) {
          setData(null);
          setError(e instanceof Error ? e.message : t("reports.fail"));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [month]);

  async function onFile(file: File | undefined) {
    if (!file) return;
    setMatchError("");
    setMatch(null);
    try {
      const text = await file.text();
      setMatch(await api.gstr2bMatch(month, text));
    } catch (e) {
      setMatchError(e instanceof Error ? e.message : t("reports.fail"));
    }
  }

  const outward = data?.gstr3b.outward_taxable_paise;
  const itc = data?.gstr3b.itc_books_paise;

  return (
    <section className="gst-panel">
      <h2>{t("reports.gstrTitle")}</h2>
      <p className="gst-note">{t("reports.gstPrivacy")}</p>
      <label className="gst-month">
        {t("reports.period")}
        <input type="month" value={month} onChange={(e) => setMonth(e.target.value)} />
      </label>
      {error ? <p className="bl-empty">{error}</p> : null}

      {outward && itc ? (
        <div className="rp-totals">
          <div>
            <span>{t("reports.gstr3bOut")}</span>
            <strong className="money">{formatPaise(outward.taxable_paise)}</strong>
          </div>
          <div>
            <span>CGST</span>
            <strong className="money">{formatPaise(outward.cgst_paise)}</strong>
          </div>
          <div>
            <span>SGST</span>
            <strong className="money">{formatPaise(outward.sgst_paise)}</strong>
          </div>
          <div>
            <span>IGST</span>
            <strong className="money">{formatPaise(outward.igst_paise)}</strong>
          </div>
          <div>
            <span>{t("reports.gstr3bItc")}</span>
            <strong className="money">{formatPaise(itc.taxable_paise)}</strong>
          </div>
        </div>
      ) : null}
      <p className="gst-note">{t("reports.gstr3bItcNote")}</p>

      <div className="gst-downloads">
        <a href={api.gstr1JsonUrl(month)}>{t("reports.gstr1Json")}</a>
        <a href={api.gstr1XlsxUrl(month)}>{t("reports.gstr1Sheet")}</a>
        <a href={api.gstr3bUrl(month)}>{t("reports.gstr3b")}</a>
      </div>

      <h3>{t("reports.b2b")}</h3>
      <ul className="gst-list">
        {(data?.b2b || []).map((row) => (
          <li key={row.number}>
            <strong>{row.number}</strong>
            <span>{row.party}</span>
            <span>{row.gstin || "—"}</span>
            <b>{formatPaise(row.grand_total_paise)}</b>
          </li>
        ))}
      </ul>
      {data && !data.b2b.length ? <p className="bl-empty">{t("reports.empty")}</p> : null}

      <h3>{t("reports.b2c")}</h3>
      <ul className="gst-list">
        {(data?.b2c || []).map((row) => (
          <li key={`${row.pos}-${row.rate}-${row.supply}`}>
            <strong>{row.pos_label}</strong>
            <span>{row.rate}%</span>
            <b>{formatPaise(row.taxable_paise)}</b>
          </li>
        ))}
      </ul>
      {data && !data.b2c.length ? <p className="bl-empty">{t("reports.empty")}</p> : null}

      <h3>{t("reports.hsn")}</h3>
      <ul className="gst-list">
        {(data?.hsn || []).map((row) => (
          <li key={`${row.hsn}-${row.rate}`}>
            <strong>{row.hsn}</strong>
            <span>
              {row.qty} {row.uqc} · {row.rate}%
            </span>
            <b>{formatPaise(row.taxable_paise)}</b>
          </li>
        ))}
      </ul>

      <h3>{t("reports.purchases")}</h3>
      <ul className="gst-list">
        {(data?.purchases || []).map((row) => (
          <li key={row.number}>
            <strong>{row.source_bill_no || row.number}</strong>
            <span>{row.party}</span>
            <span>{row.gstin || "—"}</span>
            <b>{formatPaise(row.grand_total_paise)}</b>
          </li>
        ))}
      </ul>
      {data && !data.purchases.length ? <p className="bl-empty">{t("reports.empty")}</p> : null}

      <h3>{t("reports.gstr2b")}</h3>
      <p className="gst-note">{t("reports.gstr2bHint")}</p>
      <label className="gst-file">
        {t("reports.gstr2bPick")}
        <input
          type="file"
          accept=".json,.csv,application/json,text/csv"
          onChange={(e) => void onFile(e.target.files?.[0])}
        />
      </label>
      {matchError ? <p className="bl-empty">{matchError}</p> : null}
      {match ? (
        <ul className="gst-list">
          {match.rows.map((row) => (
            <li key={`${row.status}-${row.invoice_no}-${row.books_number}`}>
              <strong>{row.invoice_no}</strong>
              <span>{statusLabel(row.status)}</span>
              {row.status === "mismatch" ? (
                <b>{formatPaise(row.delta_taxable_paise)}</b>
              ) : (
                <b>{row.gstin || "—"}</b>
              )}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
