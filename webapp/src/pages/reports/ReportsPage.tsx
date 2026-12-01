import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { peek, remember } from "@/api/readCache";
import type { ReportOut } from "@/api/types";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { GstReturnsPanel } from "./GstReturnsPanel";
import { isMoneyKey, reportLabel, visibleReportKeys } from "./reportDisplay";
import "@/styles/bills.css";
import "@/styles/reports.css";

const KINDS = ["sales", "stock", "outstanding", "gst"] as const;

function cell(key: string, v: unknown) {
  if (v == null || v === "") return "—";
  if (typeof v === "number" && isMoneyKey(key)) return formatPaise(v);
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v);
}

export function ReportsPage() {
  useLocale();
  const [params] = useSearchParams();
  const asked = params.get("tab");
  const [kind, setKind] = useState<(typeof KINDS)[number]>(
    asked && (KINDS as readonly string[]).includes(asked)
      ? (asked as (typeof KINDS)[number])
      : "sales",
  );
  const [data, setData] = useState<ReportOut | null>(() => peek<ReportOut>(`report:${kind}`));
  const [error, setError] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");

  useEffect(() => {
    setError("");
    if (!from && !to) {
      const hit = peek<ReportOut>(`report:${kind}`);
      if (hit) setData(hit);
    }
    api
      .reports(kind, from, to)
      .then((next) => {
        if (!from && !to) remember(`report:${kind}`, next);
        setData(next);
      })
      .catch((e) => setError(e instanceof Error ? e.message : t("reports.fail")));
  }, [kind, from, to]);

  const rows = data?.rows || [];
  const keys = visibleReportKeys(rows[0] as Record<string, unknown> | undefined);

  return (
    <div className="bl-page rp-page">
      <header className="bl-header">
        <div>
          <h1 className="bl-title">{t("reports.title")}</h1>
          <p className="bl-sub">{t("reports.hint")}</p>
        </div>
        <a className="bl-new" href={api.reportsCsvUrl(kind, from, to)}>
          {t("reports.csv")}
        </a>
      </header>

      <div className="rp-tabs">
        {KINDS.map((k) => (
          <button
            key={k}
            type="button"
            className={kind === k ? "on" : undefined}
            onClick={() => setKind(k)}
          >
            {t(`reports.${k}`)}
          </button>
        ))}
      </div>

      {kind !== "stock" && kind !== "outstanding" ? (
        <div className="rp-dates">
          <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          <input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </div>
      ) : null}

      {kind === "gst" ? <GstReturnsPanel /> : null}

      {error ? <p className="bl-empty">{error}</p> : null}

      {data?.totals ? (
        <div className="rp-totals">
          {Object.entries(data.totals).map(([k, v]) => (
            <div key={k}>
              <span>{reportLabel(k, t)}</span>
              <strong className={isMoneyKey(k) ? "money" : undefined}>
                {isMoneyKey(k) ? formatPaise(v) : v}
              </strong>
            </div>
          ))}
        </div>
      ) : null}

      <div className="rp-table-wrap">
        <table className="rp-table">
          <thead>
            <tr>
              {keys.map((k) => (
                <th key={k}>{reportLabel(k, t)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {keys.map((k) => (
                  <td key={k} className={isMoneyKey(k) ? "money" : undefined}>
                    {cell(k, r[k])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && data ? <p className="bl-empty">{t("reports.empty")}</p> : null}
      </div>

      <p className="rp-exports">
        <a href="/api/ca/purchase.csv">{t("reports.caPurchase")}</a>
        <a href="/api/ca/hsn.csv">{t("reports.caHsn")}</a>
        <a href="/api/ca/tally.xml">{t("reports.caTally")}</a>
      </p>
    </div>
  );
}
