import { describe, expect, it } from "vitest";
import { formatPaise } from "@/components/Page";
import {
  displayFieldKey,
  fallbackLabel,
  isMoneyKey,
  reportLabel,
  visibleReportKeys,
} from "./reportDisplay";

describe("report money display", () => {
  it("treats *_paise keys as money and strips paise from labels", () => {
    for (const key of [
      "taxable_paise",
      "cgst_paise",
      "sgst_paise",
      "igst_paise",
      "grand_total_paise",
      "return_paise",
      "value_paise",
      "balance_paise",
      "lena_paise",
      "dena_paise",
      "total_balance_paise",
    ]) {
      expect(isMoneyKey(key)).toBe(true);
      expect(fallbackLabel(key).toLowerCase()).not.toContain("paise");
      expect(fallbackLabel(key).toLowerCase()).not.toContain("paisa");
      expect(displayFieldKey(key)).not.toContain("paise");
    }
  });

  it("uses GST acronyms, not title-cased Cgst", () => {
    expect(fallbackLabel("cgst_paise")).toBe("CGST");
    expect(fallbackLabel("sgst_paise")).toBe("SGST");
    expect(fallbackLabel("igst_paise")).toBe("IGST");
    expect(fallbackLabel("grand_total_paise")).toBe("Grand Total");
    expect(fallbackLabel("return_paise")).toBe("Return");
    expect(fallbackLabel("taxable_paise")).toBe("Taxable");
  });

  it("converts paise to rupees with ₹ and Indian grouping (paise / 100)", () => {
    expect(formatPaise(3626271)).toBe("₹36,262.71");
    expect(formatPaise(307516388)).toBe("₹30,75,163.88");
    expect(formatPaise(100)).toBe("₹1");
    expect(formatPaise(0)).toBe("₹0");
  });

  it("prefers i18n labels and never falls back to Paise", () => {
    const hi = (k: string) => (k === "reports.field.taxable" ? "करयोग्य" : k);
    expect(reportLabel("taxable_paise", hi)).toBe("करयोग्य");
    expect(reportLabel("cgst_paise", (k) => k)).toBe("CGST");
  });

  it("hides internal ids from shop tables", () => {
    expect(
      visibleReportKeys({
        instrument_id: 1,
        party_id: "p",
        sku_id: "s",
        taxable_paise: 100,
        number: "1",
      }),
    ).toEqual(["taxable_paise", "number"]);
  });
});
