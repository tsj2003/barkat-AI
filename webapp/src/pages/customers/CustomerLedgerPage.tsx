import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { KhataLedgerOut } from "@/api/types";
import { Button } from "@/components/Button";
import { IconBack } from "@/components/icons";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/customers.css";

export function CustomerLedgerPage() {
  useLocale();
  const { id } = useParams();
  const navigate = useNavigate();
  const [ledger, setLedger] = useState<KhataLedgerOut | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!id) return;
    api
      .khataLedger(id)
      .then(setLedger)
      .catch((e) => setError(e instanceof Error ? e.message : "Ledger fail"));
  }, [id]);

  async function reminder() {
    if (!id) return;
    try {
      const h = await api.khataHisaab(id);
      window.open(h.wa_url, "_blank", "noopener,noreferrer");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reminder fail");
    }
  }

  const billed = ledger
    ? ledger.lines.filter((l) => l.entry_type === "debit").reduce((s, l) => s + l.amount_paise, 0)
    : 0;
  const paid = ledger
    ? ledger.lines.filter((l) => l.entry_type === "credit").reduce((s, l) => s + l.amount_paise, 0)
    : 0;

  return (
    <div className="cu-page cu-ledger">
      <button type="button" className="icon-btn" aria-label={t("common.back")} onClick={() => navigate("/customers")}>
        <IconBack />
      </button>
      <h1>{t("ledger.title")}</h1>
      {ledger ? (
        <div className="cu-hero">
          <span className="cu-av lg" aria-hidden>
            {ledger.name.slice(0, 1).toUpperCase()}
          </span>
          <div>
            <p className="cu-hero-name">{ledger.name}</p>
            <p className="cu-hero-meta">
              {[ledger.phone, ledger.place].filter(Boolean).join(" · ") || "—"}
            </p>
          </div>
        </div>
      ) : null}
      {error ? <p className="cu-error">{error}</p> : null}

      <div className="cu-stats">
        <div>
          <span>{t("ledger.totalBilled")}</span>
          <strong className="money">{formatPaise(billed)}</strong>
        </div>
        <div>
          <span>{t("ledger.totalPaid")}</span>
          <strong className="money">{formatPaise(paid)}</strong>
        </div>
        <div className="remain">
          <span>{t("ledger.balance")}</span>
          <strong className="money">{formatPaise(ledger?.balance_paise ?? 0)}</strong>
        </div>
      </div>

      <div className="cu-actions">
        <Button onClick={() => navigate("/voice")}>{t("ledger.paymentIn")}</Button>
        <Button variant="secondary" onClick={() => void reminder()}>
          {t("ledger.reminder")}
        </Button>
      </div>

      <div className="cu-lines">
        {ledger?.lines.map((ln, i) => (
          <div key={`${ln.number}-${i}`} className="cu-line">
            <div>
              <div className="cu-line-text">{ln.number || ln.text}</div>
              <div className="cu-line-date">
                {ln.dated}
                {ln.pay_mode ? ` · ${ln.pay_mode}` : ""}
              </div>
            </div>
            <div
              className="money"
              style={{
                color: ln.entry_type === "debit" ? "var(--danger)" : "var(--primary)",
                fontWeight: 700,
              }}
            >
              {formatPaise(ln.amount_paise)}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
