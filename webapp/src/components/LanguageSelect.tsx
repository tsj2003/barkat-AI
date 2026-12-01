import { LOCALES, LOCALE_LABELS, t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { IconChevronDown, IconGlobe } from "@/components/icons";
import { useEffect, useRef, useState } from "react";
import "@/styles/language.css";

export function LanguageSelect({ compact = false }: { compact?: boolean }) {
  const { locale, setLocale } = useLocale();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  if (!compact) {
    return (
      <div className="lang-picks" role="listbox" aria-label={t("more.language")}>
        {LOCALES.map((l) => (
          <button
            key={l}
            type="button"
            role="option"
            aria-selected={l === locale}
            className={l === locale ? "lang-pick on" : "lang-pick"}
            onClick={() => setLocale(l)}
          >
            {LOCALE_LABELS[l]}
          </button>
        ))}
      </div>
    );
  }

  return (
    <div className="lang-dd lang-dd--compact" ref={ref}>
      <button
        type="button"
        className="lang-dd-btn"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={t("more.language")}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="lang-dd-btn-face">
          <IconGlobe size={16} />
          {LOCALE_LABELS[locale]}
        </span>
        <IconChevronDown size={16} />
      </button>
      {open ? (
        <ul className="lang-dd-menu" role="listbox">
          {LOCALES.map((l) => (
            <li key={l}>
              <button
                type="button"
                role="option"
                aria-selected={l === locale}
                className={l === locale ? "on" : undefined}
                onClick={() => {
                  setLocale(l);
                  setOpen(false);
                }}
              >
                {LOCALE_LABELS[l]}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
