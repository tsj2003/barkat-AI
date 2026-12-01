import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ProgressIndicator } from "@/components/ProgressIndicator";
import {
  OnboardingLangSwitcher,
  useOnboardingLocale,
} from "@/components/OnboardingLangSwitcher";
import { TypeIcon } from "@/components/TypeIcon";
import { api } from "@/api/client";
import type { BusinessType } from "@/api/types";
import { useAuth } from "@/auth/AuthContext";
import { t } from "@/i18n";
import { continueGap, trackBusinessCreate } from "@/pages/onboarding/continueGate";

const NAME_KEY = "onboarding_business_name";
const TYPE_KEY = "onboarding_business_type";

export function BusinessTypePage() {
  const navigate = useNavigate();
  const { setMe } = useAuth();
  const { locale, changeLocale } = useOnboardingLocale();
  const [types, setTypes] = useState<BusinessType[]>([]);
  const [selected, setSelected] = useState(
    () => sessionStorage.getItem(TYPE_KEY) || "",
  );
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!sessionStorage.getItem(NAME_KEY)) {
      navigate("/business/new", { replace: true });
      return;
    }
    api
      .businessTypes()
      .then(setTypes)
      .catch(() =>
        setTypes([
          { id: "kirana", label_hi: "किराना", label_en: "Kirana" },
          { id: "electronics", label_hi: "इलेक्ट्रॉनिक्स", label_en: "Electronics" },
          { id: "other", label_hi: "अन्य", label_en: "Other" },
        ]),
      );
  }, [navigate]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return types;
    return types.filter(
      (x) =>
        x.label_en.toLowerCase().includes(needle) ||
        x.label_hi.includes(q) ||
        x.id.includes(needle),
    );
  }, [types, q]);

  function continueOnboard() {
    const name = sessionStorage.getItem(NAME_KEY) || "";
    const gap = continueGap(name, selected);
    if (gap === "type") {
      setError(t("onboarding.needType"));
      return;
    }
    if (gap === "name") {
      setError(t("onboarding.needName"));
      return;
    }
    setBusy(true);
    setError("");
    sessionStorage.setItem(TYPE_KEY, selected);
    const job = trackBusinessCreate(api.createBusiness(name.trim(), selected));
    job.then((me) => setMe(me)).catch(() => {});
    navigate("/business/details");
  }

  return (
    <div className="ob-page ob-page-type">
      <ProgressIndicator
        step={2}
        total={4}
        onBack={() => navigate("/business/new")}
        backLabel={t("common.back")}
        end={
          <OnboardingLangSwitcher locale={locale} onChange={changeLocale} />
        }
      />
      <div className="ob-body">
        <h1 className="ob-ask ob-ask-left">{t("onboarding.askType")}</h1>
        <label className="ob-search">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden>
            <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="2" />
            <path
              d="M20 20l-3.5-3.5"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
          <input
            placeholder={t("onboarding.searchType")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-label={t("onboarding.searchType")}
          />
        </label>
        <div className="ob-type-grid">
          {filtered.map((bt) => (
            <button
              key={bt.id}
              type="button"
              className={`ob-type-tile${selected === bt.id ? " selected" : ""}`}
              onClick={() => setSelected(bt.id)}
            >
              <span className="ico">
                <TypeIcon id={bt.id} />
              </span>
              <span className="lbl">
                {locale === "en" ? bt.label_en : bt.label_hi}
              </span>
            </button>
          ))}
        </div>
        {!selected ? <p className="ob-hint">{t("onboarding.needType")}</p> : null}
        {error ? <p className="ob-error">{error}</p> : null}
      </div>
      <button
        type="button"
        className={`ob-cta${busy ? " is-working" : ""}`}
        disabled={!selected}
        aria-busy={busy || undefined}
        onClick={continueOnboard}
      >
        {t("common.next")}
      </button>
    </div>
  );
}
