import en from "./en.json";
import hi from "./hi.json";
import hinglish from "./hinglish.json";

export type Locale = "en" | "hi" | "hinglish";

const catalogs: Record<Locale, Record<string, string>> = {
  en,
  hi,
  hinglish,
};

let current: Locale = "hi";

export function setLocale(locale: Locale) {
  current = locale;
  try {
    localStorage.setItem("app_locale", locale);
  } catch {
    /* ignore */
  }
}

export function getLocale(): Locale {
  return current;
}

export function initLocale() {
  try {
    const saved = localStorage.getItem("app_locale") as Locale | null;
    if (saved && catalogs[saved]) current = saved;
  } catch {
    /* ignore */
  }
}

/** Replace `{name}` style placeholders. */
export function t(key: string, vars?: Record<string, string | number>): string {
  const table = catalogs[current] || catalogs.hi;
  let out = table[key] ?? catalogs.en[key] ?? key;
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      out = out.replaceAll(`{${k}}`, String(v));
    }
  }
  return out;
}

export const LOCALES: Locale[] = ["hi", "hinglish", "en"];

/** Native names — do not translate these labels. */
export const LOCALE_LABELS: Record<Locale, string> = {
  hi: "हिन्दी",
  en: "English",
  hinglish: "Hinglish",
};
