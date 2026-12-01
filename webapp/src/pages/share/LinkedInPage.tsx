import { Link } from "react-router-dom";
import { BarkatLogo, BrandFooter } from "@/brand";
import { LanguageSelect } from "@/components/LanguageSelect";
import { t } from "@/i18n";
import "@/styles/linkedin.css";

const JOBS = [
  { k: "in.jobBill", hint: "in.jobBillHint" },
  { k: "in.jobStock", hint: "in.jobStockHint" },
  { k: "in.jobKhata", hint: "in.jobKhataHint" },
] as const;

const SHOPS = ["in.shopKirana", "in.shopElectronics", "in.shopClothes", "in.shopHardware"] as const;

export function LinkedInPage() {
  return (
    <div className="in-page">
      <header className="in-top">
        <BarkatLogo compact />
        <LanguageSelect compact />
      </header>

      <main className="in-main">
        <p className="in-kicker">{t("in.kicker")}</p>
        <h1 className="in-headline">{t("in.headline")}</h1>
        <p className="in-lede">{t("in.lede")}</p>

        <div className="in-diary" aria-hidden="false">
          <span className="in-diary-label">{t("in.diaryLabel")}</span>
          <p className="in-diary-line">{t("brand.voice")}</p>
        </div>

        <Link className="in-cta" to="/">
          {t("in.cta")}
        </Link>
        <p className="in-cta-note">{t("in.ctaNote")}</p>

        <section className="in-jobs" aria-labelledby="in-jobs-h">
          <h2 id="in-jobs-h">{t("in.jobsTitle")}</h2>
          <ul>
            {JOBS.map((job) => (
              <li key={job.k}>
                <strong>{t(job.k)}</strong>
                <span>{t(job.hint)}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="in-shops" aria-labelledby="in-shops-h">
          <h2 id="in-shops-h">{t("in.shopsTitle")}</h2>
          <p className="in-shops-row">
            {SHOPS.map((k) => (
              <span key={k}>{t(k)}</span>
            ))}
          </p>
        </section>

        <ol className="in-steps">
          <li>{t("in.step1")}</li>
          <li>{t("in.step2")}</li>
          <li>{t("in.step3")}</li>
        </ol>
      </main>

      <BrandFooter className="in-foot" />
    </div>
  );
}
