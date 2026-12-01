import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { peek, remember } from "@/api/readCache";
import type { BillRowOut } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { gstBillShareText, whatsappBillHref } from "@/billing/billModel";
import { formatPaise } from "@/components/Page";
import { brand } from "@/config/brand";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/bills.css";

function formatDated(iso: string): string {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function payLabel(mode: string): string {
  if (mode === "udhaar") return t("billing.credit");
  if (mode === "bank") return t("billing.upi");
  if (mode === "cash") return t("billing.cash");
  return mode;
}

const PAGE = 8;

export function BillsPage() {
  useLocale();
  const navigate = useNavigate();
  const { me } = useAuth();
  const shopName =
    me?.businesses.find((b) => b.id === me.active_business_id)?.legal_name ||
    brand.nameHinglish;

  function billHref(b: BillRowOut): string {
    return whatsappBillHref(
      b.party_phone || "",
      gstBillShareText({
        shop: shopName,
        number: b.number,
        party: b.party,
        grandPaise: b.grand_total_paise,
      }),
    );
  }
  const [params] = useSearchParams();
  const cachedBills = peek<{ bills: BillRowOut[]; total: number }>("bills");
  const [bills, setBills] = useState<BillRowOut[]>(cachedBills?.bills || []);
  const [total, setTotal] = useState(cachedBills?.total || 0);
  const [q, setQ] = useState(params.get("q") || "");
  const [pay, setPay] = useState("all");
  const [page, setPage] = useState(1);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!cachedBills);

  useEffect(() => {
    const tmr = window.setTimeout(() => {
      setLoading(true);
      api
        .billsHistory(q.trim(), 80, 0)
        .then((data) => {
          const next = { bills: data.bills || [], total: data.total || 0 };
          if (!q.trim()) remember("bills", next);
          setBills(next.bills);
          setTotal(next.total);
          setError("");
          setPage(1);
        })
        .catch((e) => {
          setError(e instanceof Error ? e.message : t("bills.loadFail"));
        })
        .finally(() => setLoading(false));
    }, q ? 280 : 0);
    return () => window.clearTimeout(tmr);
  }, [q]);

  const filtered = useMemo(() => {
    if (pay === "all") return bills;
    return bills.filter((b) => b.pay_mode === pay);
  }, [bills, pay]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE));
  const slice = filtered.slice((page - 1) * PAGE, page * PAGE);

  return (
    <div className="bl-page">
      <header className="bl-header">
        <div>
          <h1 className="bl-title">{t("bills.titleShort")}</h1>
          <p className="bl-sub">
            {loading ? t("common.loading") : t("bills.count", { n: total })}
          </p>
        </div>
        <button type="button" className="bl-new" onClick={() => navigate("/invoice/new")}>
          + {t("billing.new")}
        </button>
      </header>

      <div className="bl-filters">
        <input
          className="bl-search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("bills.search")}
          type="search"
          enterKeyHint="search"
        />
        <div className="bl-filter-row">
          <select className="bl-select" value={pay} onChange={(e) => setPay(e.target.value)}>
            <option value="all">{t("bills.allStatus")}</option>
            <option value="cash">{t("billing.cash")}</option>
            <option value="udhaar">{t("billing.credit")}</option>
            <option value="bank">{t("billing.upi")}</option>
          </select>
        </div>
      </div>

      {error ? <p className="bl-error">{error}</p> : null}

      {!loading && !filtered.length ? (
        <div className="bl-empty">
          <p>{q.trim() ? t("bills.noMatch") : t("bills.empty")}</p>
          {!q.trim() ? (
            <button type="button" className="bl-new" onClick={() => navigate("/invoice/new")}>
              {t("billing.new")}
            </button>
          ) : null}
        </div>
      ) : (
        <div className="bl-list">
          {slice.map((b) => (
            <article key={b.instrument_id} className="bl-card">
              <div className="bl-card-top">
                <div>
                  <span className="bl-no">{b.number}</span>
                  <span className="bl-date">{formatDated(b.dated)}</span>
                </div>
                <div className="bl-amt">{formatPaise(b.grand_total_paise)}</div>
              </div>
              <div className="bl-meta">
                <span className="bl-party">{b.party || "—"}</span>
                <span className={`pay-pill ${b.pay_mode}`}>{payLabel(b.pay_mode)}</span>
              </div>
              {b.edit_block && !b.can_edit ? <p className="bl-block">{b.edit_block}</p> : null}
              <div className="bl-actions">
                <a className="bl-btn wa" href={billHref(b)} target="_blank" rel="noopener noreferrer">
                  {t("invoice.whatsapp")}
                </a>
                <button type="button" className="bl-btn" onClick={() => navigate(`/invoice/${b.instrument_id}`)}>
                  {t("bills.view")}
                </button>
                <button
                  type="button"
                  className="bl-btn primary"
                  disabled={!b.can_edit}
                  onClick={() => navigate(`/invoice/new?edit=${b.instrument_id}`)}
                >
                  {t("bills.edit")}
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      <div className="bl-table-wrap">
        <table className="bl-table">
          <thead>
            <tr>
              <th>{t("bills.colNo")}</th>
              <th>{t("bills.colDate")}</th>
              <th>{t("bills.colParty")}</th>
              <th>{t("bills.colAmt")}</th>
              <th>{t("bills.colStatus")}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {slice.length ? (
              slice.map((b) => (
                <tr key={b.instrument_id}>
                  <td className="bl-no">{b.number}</td>
                  <td>{formatDated(b.dated)}</td>
                  <td>{b.party || "—"}</td>
                  <td className="bl-amt">{formatPaise(b.grand_total_paise)}</td>
                  <td>
                    <span className={`pay-pill ${b.pay_mode}`}>{payLabel(b.pay_mode)}</span>
                  </td>
                  <td>
                    <a className="bl-link" href={billHref(b)} target="_blank" rel="noopener noreferrer">
                      {t("invoice.whatsapp")}
                    </a>
                    <button type="button" className="bl-link" onClick={() => navigate(`/invoice/${b.instrument_id}`)}>
                      {t("bills.view")}
                    </button>
                    {b.can_edit ? (
                      <button
                        type="button"
                        className="bl-link"
                        style={{ marginLeft: 12 }}
                        onClick={() => navigate(`/invoice/new?edit=${b.instrument_id}`)}
                      >
                        {t("bills.edit")}
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={6} style={{ textAlign: "center", color: "var(--ink-muted)", padding: 40 }}>
                  {loading ? t("common.loading") : q.trim() ? t("bills.noMatch") : t("bills.empty")}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {pages > 1 ? (
        <div className="bl-pager">
          {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
            <button
              key={n}
              type="button"
              className={n === page ? "on" : undefined}
              onClick={() => setPage(n)}
            >
              {n}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
