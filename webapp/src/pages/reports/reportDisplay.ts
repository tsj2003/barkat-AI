/** Shop-facing report labels. API money fields stay *_paise (integer). */

const HIDDEN_KEYS = new Set(["party_id", "instrument_id", "sku_id"]);

const ACRONYMS: Record<string, string> = {
  cgst: "CGST",
  sgst: "SGST",
  igst: "IGST",
  gstin: "GSTIN",
  hsn: "HSN",
  sku: "SKU",
};

export function isHiddenReportKey(key: string): boolean {
  return HIDDEN_KEYS.has(key);
}

export function isMoneyKey(key: string): boolean {
  return key === "paise" || key.endsWith("_paise");
}

/** taxable_paise → taxable. Never leave "paise" in a shop label. */
export function displayFieldKey(key: string): string {
  return isMoneyKey(key) ? key.replace(/_?paise$/, "") : key;
}

export function fallbackLabel(key: string): string {
  const field = displayFieldKey(key);
  return field
    .split("_")
    .filter(Boolean)
    .map((part) => {
      const lower = part.toLowerCase();
      if (ACRONYMS[lower]) return ACRONYMS[lower];
      return part.charAt(0).toUpperCase() + part.slice(1);
    })
    .join(" ");
}

export function reportLabel(key: string, translate: (k: string) => string): string {
  const field = displayFieldKey(key);
  const i18nKey = `reports.field.${field}`;
  const translated = translate(i18nKey);
  return translated === i18nKey ? fallbackLabel(key) : translated;
}

export function visibleReportKeys(row: Record<string, unknown> | undefined): string[] {
  if (!row) return [];
  return Object.keys(row).filter((k) => !isHiddenReportKey(k));
}
