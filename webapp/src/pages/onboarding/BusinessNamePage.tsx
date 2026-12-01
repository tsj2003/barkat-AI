import { useNavigate } from "react-router-dom";
import { ProgressIndicator } from "@/components/ProgressIndicator";
import {
  OnboardingLangSwitcher,
  useOnboardingLocale,
} from "@/components/OnboardingLangSwitcher";
import { t } from "@/i18n";
import { useState } from "react";

const DRAFT_KEY = "onboarding_business_name";

export function BusinessNamePage() {
  const navigate = useNavigate();
  const { locale, changeLocale } = useOnboardingLocale();
  const [name, setName] = useState(() => sessionStorage.getItem(DRAFT_KEY) || "");

  function next() {
    const trimmed = name.trim();
    if (trimmed.length < 2) return;
    sessionStorage.setItem(DRAFT_KEY, trimmed);
    navigate("/business/type");
  }

  return (
    <div className="ob-page ob-page-name">
      <ProgressIndicator
        step={1}
        total={4}
        onBack={() => navigate("/")}
        backLabel={t("common.back")}
        end={
          <OnboardingLangSwitcher locale={locale} onChange={changeLocale} />
        }
      />
      <div className="ob-body ob-body-center">
        <h1 className="ob-hello">{t("onboarding.hello")}</h1>
        <p className="ob-ask">{t("onboarding.askName")}</p>
        <input
          className="ob-input"
          placeholder={t("onboarding.namePlaceholder")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          autoFocus
          autoComplete="organization"
          onKeyDown={(e) => {
            if (e.key === "Enter") next();
          }}
        />
      </div>
      <button
        type="button"
        className="ob-cta"
        disabled={name.trim().length < 2}
        onClick={next}
      >
        {t("common.next")}
      </button>
    </div>
  );
}
