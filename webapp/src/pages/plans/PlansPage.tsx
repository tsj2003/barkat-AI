import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type PlanCard, type PlanCopy } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { t, type Locale } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/plans.css";

function words(row: PlanCopy, locale: Locale) {
  return row[locale] || row.en;
}

function rupees(n: number) {
  return `₹${n.toLocaleString("en-IN")}`;
}

export function PlansPage() {
  const { me } = useAuth();
  const { locale } = useLocale();
  const navigate = useNavigate();
  const [yearly, setYearly] = useState(false);
  const [cards, setCards] = useState<PlanCard[]>([]);
  const [current, setCurrent] = useState("");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let gone = false;
    api.plans().then((data) => {
      if (!gone) setCards(data.plans);
    }).catch((e: Error) => {
      if (!gone) setError(e.message);
    });
    return () => {
      gone = true;
    };
  }, []);

  useEffect(() => {
    if (!me) return;
    let gone = false;
    api.legacyMe().then((row) => {
      if (!gone) setCurrent(row.plan?.plan || "");
    }).catch(() => undefined);
    return () => {
      gone = true;
    };
  }, [me]);

  async function choose(id: string) {
    if (!me) {
      navigate("/");
      return;
    }
    setBusy(id);
    setError("");
    try {
      const next = await api.choosePlan(id);
      setCurrent(next.plan);
      setNote(t("plans.switched"));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("common.retry"));
    } finally {
      setBusy("");
    }
  }

  return (
    <main className="plans-page">
      <p className="plans-back">
        <Link to={me ? "/home" : "/"}>{t("plans.back")}</Link>
      </p>
      <h1>{t("plans.title")}</h1>
      <p className="plans-lead">{t("plans.lead")}</p>
      <div className="plans-toggle" role="group" aria-label={t("plans.title")}>
        <button
          type="button"
          className={!yearly ? "on" : ""}
          onClick={() => setYearly(false)}
        >
          {t("plans.monthly")}
        </button>
        <button
          type="button"
          className={yearly ? "on" : ""}
          onClick={() => setYearly(true)}
        >
          {t("plans.yearly")}
          <span>{t("plans.save")}</span>
        </button>
      </div>
      {error ? <p className="plans-error">{error}</p> : null}
      {note ? <p className="plans-note">{note}</p> : null}
      <div className="plans-grid">
        {cards.map((card) => {
          const price = yearly ? card.yearly_rupees : card.monthly_rupees;
          const on = current === card.id;
          return (
            <article key={card.id} className={`plans-card${card.badge === "best" ? " best" : ""}`}>
              {card.badge === "forever" ? <p className="plans-badge">{t("plans.forever")}</p> : null}
              {card.badge === "best" ? <p className="plans-badge best">{t("plans.best")}</p> : null}
              <h2>{words(card.name, locale)}</h2>
              <p className="plans-price">
                {yearly && card.monthly_rupees > 0 ? (
                  <s>{rupees(card.monthly_rupees)}</s>
                ) : null}
                <strong>{rupees(price)}</strong>
                <span>{t("plans.perMonth")}</span>
              </p>
              <ul className="plans-highlights">
                {card.highlights.map((item) => (
                  <li key={item.en}>{words(item, locale)}</li>
                ))}
              </ul>
              <h3>{t("plans.included")}</h3>
              <ul className="plans-modules">
                {card.modules.map((item) => (
                  <li key={item.id}>
                    <span>{words(item, locale)}</span>
                    {item.extra ? <em>{t("plans.extra")}</em> : null}
                  </li>
                ))}
              </ul>
              <button
                type="button"
                className="plans-choose"
                disabled={on || busy === card.id}
                onClick={() => void choose(card.id)}
              >
                {on ? t("plans.current") : me ? t("plans.choose") : t("plans.signIn")}
              </button>
            </article>
          );
        })}
      </div>
    </main>
  );
}
