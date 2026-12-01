import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { peek, remember } from "@/api/readCache";
import type { DashboardOut, DashboardSeriesPoint } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { BrandMark, initialOf } from "@/components/BrandMark";
import { SpeakButton } from "@/components/SpeakButton";
import { ThinkingMark } from "@/components/ThinkingMark";
import {
  IconBell,
  IconBill,
  IconBook,
  IconCash,
  IconChart,
  IconMenu,
  IconSearch,
  IconStock,
  IconUsers,
} from "@/components/icons";
import { useOpenMenu } from "@/layouts/AppShell";
import { formatPaise } from "@/components/Page";
import { LanguageSelect } from "@/components/LanguageSelect";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { prefetchCounter, prefetchPath } from "@/routes/prefetch";
import { useSpeech } from "@/voice/useSpeech";
import "@/styles/home.css";

function sparkHeights(series: DashboardSeriesPoint[] | undefined): number[] {
  const vals = (series || []).map((s) => s.amount_paise);
  if (!vals.length) return [8, 8, 8, 8, 8, 8, 8];
  const max = Math.max(...vals, 0);
  if (max <= 0) return vals.map(() => 8);
  return vals.map((v) => Math.max(8, Math.round((v / max) * 100)));
}

export function HomePage() {
  useLocale();
  const { me } = useAuth();
  const navigate = useNavigate();
  const openMenu = useOpenMenu();
  const { supported, phase, listen, stop, warm } = useSpeech();
  const [dash, setDash] = useState<DashboardOut | null>(() => peek<DashboardOut>("dashboard"));
  const [error, setError] = useState("");
  const [speakNote, setSpeakNote] = useState("");
  const [live, setLive] = useState("");

  const active = me?.businesses.find((b) => b.id === me.active_business_id);
  const name = active?.legal_name || me?.user.name || "";
  const rawBranch =
    active?.branches.find((b) => b.id === me?.active_branch_id)?.name ||
    active?.branches.find((b) => b.is_default)?.name ||
    t("home.mainBranch");
  const branch = !rawBranch || rawBranch === "Main" ? t("home.mainBranch") : rawBranch;

  useEffect(() => {
    api
      .dashboard()
      .then((data) => {
        remember("dashboard", data);
        setDash(data);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Dashboard fail"));
    const idle = window.setTimeout(() => prefetchCounter(), 300);
    return () => window.clearTimeout(idle);
  }, []);

  const speakLabel =
    phase === "listening"
      ? t("home.tapStop")
      : phase === "writing"
        ? t("home.tapWriting")
        : t("home.tapSpeak");

  function toggleSpeak() {
    setSpeakNote("");
    if (phase === "listening") {
      stop();
      return;
    }
    if (phase === "writing") return;
    if (!supported) {
      setSpeakNote(t("voice.micUnsupported"));
      return;
    }
    setLive("");
    listen(
      (text) => {
        const said = text.trim();
        if (!said) {
          setSpeakNote(t("voice.error"));
          return;
        }
        prefetchPath("/voice");
        navigate("/voice", { state: { utterance: said } });
      },
      (err) => setSpeakNote(err || t("voice.error")),
      { maxMs: 20000, onInterim: setLive },
    );
  }

  const heights = useMemo(() => sparkHeights(dash?.sales_series), [dash]);
  const actions = [
    { key: "home.newBill", to: "/invoice/new", icon: IconBill, tone: "green" as const },
    { key: "home.paymentIn", to: "/customers", icon: IconCash, tone: "green" as const },
    { key: "home.stock", to: "/stock", icon: IconStock, tone: "green" as const },
    { key: "home.customers", to: "/customers", icon: IconUsers, tone: "blue" as const },
    { key: "home.todayBooks", to: "/reports", icon: IconBook, tone: "blue" as const },
    { key: "home.reports", to: "/reports", icon: IconChart, tone: "blue" as const },
  ];

  const recent = dash?.recent_bills || [];

  return (
    <>
      <div className="home-mobile">
        <header className="home-topbar">
          <button type="button" className="icon-btn" aria-label={t("nav.more")} onClick={openMenu}>
            <IconMenu size={22} />
          </button>
          <div className="home-brand-wrap">
            <BrandMark compact />
          </div>
          <button
            type="button"
            className="icon-btn"
            aria-label={t("chrome.alerts")}
            onClick={() => navigate("/more")}
          >
            <IconBell size={22} />
          </button>
        </header>

        <div className="home-greet-block">
          <h2 className="home-greet">
            {t("home.greeting", { name })}
          </h2>
          <div className="home-greet-meta">
            <button type="button" className="home-branch" onClick={() => navigate("/more")}>
              {branch}
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden>
                <path d="M3 4.5L6 7.5L9 4.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
              </svg>
            </button>
            <LanguageSelect compact />
          </div>
        </div>

        {error ? <p className="home-error">{error}</p> : null}

        <section className="home-today-card" aria-label={t("home.today")}>
          <div>
            <p className="home-today-label">{t("home.today")}</p>
            <p className="home-today-value">{formatPaise(dash?.sales_today_paise ?? 0)}</p>
            <p
              className="home-today-bills"
              role="button"
              tabIndex={0}
              onClick={() => navigate("/bills")}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") navigate("/bills");
              }}
            >
              {t("home.bills", { n: dash?.bills_today ?? 0 })}
            </p>
          </div>
          <div className="home-spark" aria-hidden>
            {heights.map((h, i) => (
              <span key={i} style={{ height: `${h}%` }} />
            ))}
          </div>
        </section>

        <div className="home-voice-block">
          <SpeakButton phase={phase} size={96} label={speakLabel} onClick={toggleSpeak} onWarm={warm} />
          {live ? <p className="voice-live">{live}</p> : null}
          <p className={`home-voice-status is-${phase}`}>
            {phase === "writing" && !speakNote ? <ThinkingMark /> : null}
            <span>{speakNote || (live ? "" : speakLabel)}</span>
          </p>
        </div>

        <div className="home-actions">
          {actions.map((a) => (
            <button
              key={a.key}
              type="button"
              className="home-action"
              onPointerDown={() => prefetchPath(a.to)}
              onClick={() => navigate(a.to)}
            >
              <span className={`ico ${a.tone}`}>
                <a.icon size={22} />
              </span>
              <span className="lbl">{t(a.key)}</span>
            </button>
          ))}
        </div>

        <RecentBlock recent={recent} />
      </div>

      <div className="home-desktop">
        <div className="home-desk-header">
          <div className="home-desk-ident">
            <h1 className="home-greet">{t("home.greeting", { name })}</h1>
            <button type="button" className="home-branch" onClick={() => navigate("/more")}>
              {branch}
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden>
                <path d="M3 4.5L6 7.5L9 4.5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
              </svg>
            </button>
          </div>
          <label className="search-field home-desk-search">
            <IconSearch size={18} />
            <input
              type="search"
              placeholder={t("chrome.search")}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  const q = (e.target as HTMLInputElement).value.trim();
                  if (q) navigate(`/bills?q=${encodeURIComponent(q)}`);
                }
              }}
            />
          </label>
          <div className="workspace-topbar-actions">
            <LanguageSelect compact />
            <button
              type="button"
              className="icon-btn"
              aria-label={t("chrome.alerts")}
              onClick={() => navigate("/more")}
            >
              <IconBell size={20} />
            </button>
            <button
              type="button"
              className="avatar-btn"
              aria-label={name}
              onClick={() => navigate("/more")}
            >
              {initialOf(name)}
            </button>
          </div>
        </div>
        {error ? <p className="home-error">{error}</p> : null}

        <div className="home-metrics">
          <article className="home-metric tone-green">
            <div>
              <p className="home-today-label">{t("home.today")}</p>
              <p className="home-today-value">{formatPaise(dash?.sales_today_paise ?? 0)}</p>
              <p className="home-today-bills">{t("home.bills", { n: dash?.bills_today ?? 0 })}</p>
            </div>
            <div className="home-spark" aria-hidden>
              {heights.map((h, i) => (
                <span key={i} style={{ height: `${h}%` }} />
              ))}
            </div>
          </article>
          <article className="home-metric tone-orange">
            <div>
              <p className="home-today-label">{t("home.outstanding")}</p>
              <p className="home-today-value">{formatPaise(dash?.pending_paise ?? 0)}</p>
              <p className="home-today-bills">
                {t("home.udhaarCount", { n: dash?.pending_party_count ?? 0 })}
              </p>
            </div>
          </article>
          <article className="home-metric tone-blue">
            <div>
              <p className="home-today-label">{t("home.customersTotal")}</p>
              <p className="home-today-value">{dash?.customer_count ?? 0}</p>
              <p className="home-today-bills">
                {t("home.customersMonth", { n: dash?.customers_new_this_month ?? 0 })}
              </p>
            </div>
          </article>
          <article className="home-metric tone-red">
            <div>
              <p className="home-today-label">{t("home.stockTotal")}</p>
              <p className="home-today-value">{dash?.sku_count ?? 0}</p>
              <p className="home-today-bills">
                {t("home.lowStockCount", { n: dash?.low_stock_count ?? 0 })}
              </p>
            </div>
          </article>
        </div>

        <section className="home-hero">
          <SpeakButton phase={phase} size={96} label={speakLabel} onClick={toggleSpeak} onWarm={warm} />
          <div className="home-hero-copy">
            <p className="home-hero-quote">{t("home.heroQuote")}</p>
            {live ? <p className="voice-live">{live}</p> : null}
            <p className={`home-voice-status is-${phase}`}>
            {phase === "writing" && !speakNote ? <ThinkingMark /> : null}
            <span>{speakNote || (live ? "" : speakLabel)}</span>
          </p>
          </div>
        </section>

        <div className="home-desk-actions">
          {actions.map((a) => (
            <button
              key={a.key}
              type="button"
              className="home-action"
              onPointerDown={() => prefetchPath(a.to)}
              onClick={() => navigate(a.to)}
            >
              <span className={`ico ${a.tone}`}>
                <a.icon size={22} />
              </span>
              <span className="lbl">{t(a.key)}</span>
            </button>
          ))}
        </div>

        <div className="home-desk-lower">
          <RecentBlock recent={recent} />
          <aside className="home-side-card">
            <div className="home-recent-head">
              <h2>{t("home.lowStock")}</h2>
              <button type="button" onClick={() => navigate("/stock")}>
                {t("home.seeAllBills")}
              </button>
            </div>
            {!dash?.low_stock?.length ? (
              <p className="home-recent-empty">
                {(dash?.low_stock_count ?? 0) > 0
                  ? t("home.lowStockCount", { n: dash?.low_stock_count ?? 0 })
                  : (dash?.sku_count ?? 0) > 0
                    ? t("home.lowStockNone")
                    : t("stock.empty")}
              </p>
            ) : (
              dash.low_stock.map((s) => (
                <div key={s.product_id} className="home-side-row">
                  <span>{s.name}</span>
                  <strong className="money">
                    {s.current_quantity} {s.unit || ""}
                  </strong>
                </div>
              ))
            )}
          </aside>
        </div>
      </div>
    </>
  );
}

function RecentBlock({
  recent,
}: {
  recent: NonNullable<DashboardOut["recent_bills"]>;
}) {
  const navigate = useNavigate();
  return (
    <section className="home-recent" aria-label={t("home.recentBills")}>
      <div className="home-recent-head">
        <h2>{t("home.recentBills")}</h2>
        <button type="button" onClick={() => navigate("/bills")}>
          {t("home.seeAllBills")}
        </button>
      </div>
      {!recent.length ? (
        <p className="home-recent-empty">{t("bills.empty")}</p>
      ) : (
        <div className="home-recent-list">
          {recent.map((b) => (
            <div key={b.id} className="home-recent-row">
              <button
                type="button"
                className="home-recent-main"
                onClick={() => navigate(`/invoice/${b.id}`)}
              >
                <span className="home-recent-no">{b.invoice_number}</span>
                <span className="home-recent-party">{b.customer_name || "—"}</span>
                <span className="home-recent-amt">{formatPaise(b.total_paise)}</span>
              </button>
              <button
                type="button"
                className="home-recent-edit"
                onClick={() => navigate(`/invoice/new?edit=${b.id}`)}
              >
                {t("bills.edit")}
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
