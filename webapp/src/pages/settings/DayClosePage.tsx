import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { DayCloseOut, DibiyaOut } from "@/api/types";
import { Button } from "@/components/Button";
import { Input } from "@/components/Input";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import "@/styles/dibiya.css";

export function DayClosePage() {
  const [day, setDay] = useState<DibiyaOut | null>(null);
  const [close, setClose] = useState<DayCloseOut | null>(null);
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .dibiya()
      .then((row) => {
        if (cancelled) return;
        setDay(row);
        if (row.last_close && row.closed_today) setClose(row.last_close);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : t("dibiya.loadFail"));
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function submit() {
    const rupees = Number(counted);
    if (!Number.isFinite(rupees) || rupees < 0) {
      setError(t("dibiya.needCash"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      const row = await api.closeDibiya(rupees, note.trim());
      setClose(row);
      const fresh = await api.dibiya();
      setDay(fresh);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("dibiya.loadFail"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="db-page">
      <h1>{t("dibiya.title")}</h1>
      <p className="db-date">{day?.date || t("common.loading")}</p>
      {day ? (
        <section className="db-grid">
          <div>
            <span>{t("dibiya.bills")}</span>
            <strong>{day.count}</strong>
          </div>
          <div>
            <span>{t("dibiya.cash")}</span>
            <strong>{formatPaise(day.cash_paise)}</strong>
          </div>
          <div>
            <span>{t("dibiya.upi")}</span>
            <strong>{formatPaise(day.bank_paise)}</strong>
          </div>
          <div>
            <span>{t("dibiya.udhaar")}</span>
            <strong>{formatPaise(day.udhaar_paise)}</strong>
          </div>
        </section>
      ) : null}

      {close?.already_closed ? <p className="db-banner">{t("dibiya.closed")}</p> : null}

      {close ? (
        <section className="db-close">
          <div className="db-row">
            <span>{t("dibiya.bookCash")}</span>
            <strong>{formatPaise(close.cash_stamped_paise)}</strong>
          </div>
          <div className="db-row">
            <span>{t("dibiya.counted")}</span>
            <strong>{formatPaise(close.counted_cash_paise)}</strong>
          </div>
          <div className="db-row">
            <span>{t("dibiya.diff")}</span>
            <strong>{formatPaise(close.difference_paise)}</strong>
          </div>
          {close.note ? <p className="db-note">{close.note}</p> : null}
        </section>
      ) : null}

      <Input
        label={t("dibiya.counted")}
        inputMode="decimal"
        value={counted}
        onChange={(e) => setCounted(e.target.value)}
        placeholder="0"
      />
      <Input
        label={t("dibiya.note")}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      {error ? <p className="db-err">{error}</p> : null}
      <Button block disabled={busy || !day} onClick={() => void submit()}>
        {busy ? t("common.loading") : t("dibiya.close")}
      </Button>
    </div>
  );
}
