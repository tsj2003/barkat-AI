import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, type ModulesSnap } from "@/api/client";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/modules.css";

const PLAN_NAME: Record<string, string> = {
  business: "Business Pro",
  enterprise: "Enterprise",
};

function rupees(paise: number) {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  return `${sign}₹${whole.toLocaleString("en-IN")}.${frac}`;
}

export function ModulesPage() {
  useLocale();
  const [snap, setSnap] = useState<ModulesSnap | null>(null);
  const [category, setCategory] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [spoken, setSpoken] = useState("");
  const [days, setDays] = useState("30");
  const [message, setMessage] = useState("");
  const [links, setLinks] = useState<{ name: string; url: string }[]>([]);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const data = await api.modules();
    setSnap(data);
  }

  useEffect(() => {
    void load().catch((e: Error) => setError(e.message));
  }, []);

  async function onExpense(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.addExpense({ category, amount, note, pay_mode: "cash" });
      setCategory("");
      setAmount("");
      setNote("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("common.retry"));
    }
  }

  async function onRepeat(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api.addRecurring(spoken, Number(days) || 30);
      setSpoken("");
      setStatus("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("common.retry"));
    }
  }

  return (
    <div className="mod-page">
      <h1>{t("modules.title")}</h1>
      {error ? <p className="mod-error">{error}</p> : null}
      {status ? <p className="mod-ok">{status}</p> : null}

      <section>
        <h2>{t("modules.expense")}</h2>
        <form onSubmit={(e) => void onExpense(e)} className="mod-form">
          <input
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            placeholder={t("modules.category")}
            aria-label={t("modules.category")}
            required
          />
          <input
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            inputMode="decimal"
            placeholder={t("modules.amount")}
            aria-label={t("modules.amount")}
            required
          />
          <input
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={t("modules.note")}
            aria-label={t("modules.note")}
          />
          <button type="submit">{t("modules.save")}</button>
        </form>
        <ul>
          {(snap?.expenses || []).map((row) => (
            <li key={row.id}>
              <span>{row.category}</span>
              <strong>{rupees(row.amount_paise)}</strong>
            </li>
          ))}
          {snap && !snap.expenses.length ? <li className="mod-empty">{t("modules.empty")}</li> : null}
        </ul>
      </section>

      <section>
        <h2>{t("modules.repeat")}</h2>
        {snap?.recurring ? (
          <>
            <form onSubmit={(e) => void onRepeat(e)} className="mod-form">
              <input
                value={spoken}
                onChange={(e) => setSpoken(e.target.value)}
                placeholder={t("modules.spoken")}
                aria-label={t("modules.spoken")}
                required
              />
              <input
                value={days}
                onChange={(e) => setDays(e.target.value)}
                inputMode="numeric"
                aria-label={t("modules.days")}
              />
              <button type="submit">{t("modules.save")}</button>
            </form>
            <button
              type="button"
              className="mod-secondary"
              onClick={async () => {
                setError("");
                try {
                  const made = await api.spawnRecurring();
                  setStatus(made.drafts.length ? t("modules.spawned") : t("modules.empty"));
                  await load();
                } catch (err) {
                  setError(err instanceof Error ? err.message : t("common.retry"));
                }
              }}
            >
              {t("modules.spawn")}
            </button>
            <ul>
              {(snap.recurring_bills || []).map((row) => (
                <li key={row.id}>
                  <span>{row.spoken}</span>
                  <strong>{row.next_on}</strong>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p>
            {t("modules.locked", { plan: "Business Pro" })}{" "}
            <Link to="/plans">{t("plans.see")}</Link>
          </p>
        )}
      </section>

      <section>
        <h2>{t("modules.points")}</h2>
        {snap?.loyalty ? (
          <ul>
            {(snap.points || []).map((row) => (
              <li key={row.party_id}>
                <span>{row.name}</span>
                <strong>{row.points}</strong>
                <button
                  type="button"
                  onClick={async () => {
                    setError("");
                    try {
                      await api.redeemPoint(row.party_id);
                      await load();
                    } catch (err) {
                      setError(err instanceof Error ? err.message : t("common.retry"));
                    }
                  }}
                >
                  {t("modules.redeem")}
                </button>
              </li>
            ))}
            {snap.points.length === 0 ? <li className="mod-empty">{t("modules.empty")}</li> : null}
          </ul>
        ) : (
          <p>
            {t("modules.locked", { plan: PLAN_NAME.enterprise })}{" "}
            <Link to="/plans">{t("plans.see")}</Link>
          </p>
        )}
      </section>

      <section>
        <h2>{t("modules.message")}</h2>
        {snap?.communication ? (
          <form
            className="mod-form"
            onSubmit={async (e) => {
              e.preventDefault();
              setError("");
              try {
                const made = await api.addMessage(message);
                setLinks(made.ready.map((row) => ({ name: row.name, url: row.url })));
                setStatus(t("modules.ready"));
                setMessage("");
                await load();
              } catch (err) {
                setError(err instanceof Error ? err.message : t("common.retry"));
              }
            }}
          >
            <input
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder={t("modules.message")}
              aria-label={t("modules.message")}
              required
            />
            <button type="submit">{t("modules.send")}</button>
          </form>
        ) : (
          <p>
            {t("modules.locked", { plan: PLAN_NAME.enterprise })}{" "}
            <Link to="/plans">{t("plans.see")}</Link>
          </p>
        )}
        <ul>
          {links.map((row) => (
            <li key={row.url}>
              <a href={row.url} target="_blank" rel="noreferrer">{row.name}</a>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
