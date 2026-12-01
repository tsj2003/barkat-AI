/**
 * Barkat customer-facing brand map.
 * Product remains BOL internally; screens import from here, never hardcode names.
 */

export const brand = {
  name: import.meta.env.VITE_BRAND_NAME ?? "BARKAT",
  nameHindi: import.meta.env.VITE_BRAND_NAME_HINDI ?? "बरकत",
  nameHinglish: import.meta.env.VITE_BRAND_NAME_HINGLISH ?? "Barkat",
  shortName: import.meta.env.VITE_BRAND_SHORT ?? "Barkat",
  taglineHindi: "आपके कारोबार की बरकत।",
  taglineVoice: "बोलिए। काम हो जाएगा।",
  taglineEnglish: "Voice-first Business OS for Indian Businesses",
  taglineScript: "Bade Sapno ka Hisaab Ab Aasaan.",
  featuresLine:
    "Billing | GST | Inventory | Khata | Payments | Barcode | OCR | Reports | Offline",
  madeInIndiaText: "भारत में बनाया गया",
  forIndiaText: "भारत के कारोबारों के लिए",
  supportEmail: import.meta.env.VITE_SUPPORT_EMAIL ?? "",
  supportPhone: import.meta.env.VITE_SUPPORT_PHONE ?? "",
  website: import.meta.env.VITE_WEBSITE ?? "",
  logoAsset: import.meta.env.VITE_LOGO_ASSET ?? "",
  favicon: import.meta.env.VITE_FAVICON ?? "/favicon.svg",
} as const;

export type Brand = typeof brand;

/** Hindi बरकत · English BARKAT · Hinglish Barkat — name is never translated. */
export function brandWordmark(locale: "en" | "hi" | "hinglish"): string {
  if (locale === "hi") return brand.nameHindi;
  if (locale === "hinglish") return brand.nameHinglish;
  return brand.name;
}

export function readBrandStorage(...keys: string[]): string | null {
  try {
    for (const key of keys) {
      const v = localStorage.getItem(key);
      if (v) return v;
    }
  } catch {
    /* ignore */
  }
  return null;
}
