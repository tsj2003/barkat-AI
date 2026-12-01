import { useState } from "react";
import { getLocale, setLocale, t, type Locale } from "@/i18n";

const LANG_OPTIONS: { id: Locale; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "en", label: "English" },
];

/** Forces re-render of parent when locale changes (pass setTick or use returned locale). */
export function OnboardingLangSwitcher({
  locale,
  onChange,
}: {
  locale: Locale;
  onChange: (next: Locale) => void;
}) {
  const label =
    LANG_OPTIONS.find((o) => o.id === locale)?.label ||
    (locale === "en" ? "English" : "हिंदी");

  return (
    <label className="ob-lang">
      <span className="sr-only">{t("auth.lang")}</span>
      <span className="ob-lang-face" aria-hidden>
        {label}
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
          <path
            d="M3 4.5L6 7.5L9 4.5"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      <select
        value={locale === "en" ? "en" : "hi"}
        onChange={(e) => onChange(e.target.value as Locale)}
        aria-label={t("auth.lang")}
      >
        {LANG_OPTIONS.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function useOnboardingLocale() {
  const [locale, setLoc] = useState<Locale>(() => {
    const cur = getLocale();
    return cur === "en" ? "en" : "hi";
  });

  function changeLocale(next: Locale) {
    const normalized: Locale = next === "en" ? "en" : "hi";
    setLocale(normalized);
    setLoc(normalized);
  }

  return { locale, changeLocale };
}
