import { afterEach, describe, expect, it } from "vitest";
import { LOCALES, LOCALE_LABELS, setLocale, t } from "./index";

describe("shop language options", () => {
  afterEach(() => {
    setLocale("hi");
  });

  it("offers Hindi, English, and Hinglish", () => {
    expect(LOCALES).toEqual(["hi", "hinglish", "en"]);
    expect(LOCALE_LABELS.hi).toBe("हिन्दी");
    expect(LOCALE_LABELS.en).toBe("English");
    expect(LOCALE_LABELS.hinglish).toBe("Hinglish");
  });

  it("English switches nav, home, reports, and more via i18n", () => {
    setLocale("en");
    expect(t("nav.home")).toBe("Home");
    expect(t("nav.billing")).toBe("Bills");
    expect(t("nav.stock")).toBe("Stock");
    expect(t("nav.customers")).toBe("Parties");
    expect(t("nav.more")).toBe("More");
    expect(t("home.greeting", { name: "jtc" })).toBe("Hello, jtc");
    expect(t("home.today")).toBe("Today's business");
    expect(t("home.newBill")).toBe("New bill");
    expect(t("reports.title")).toBe("Reports");
    expect(t("reports.field.taxable")).toBe("Taxable");
    expect(t("reports.field.grand_total")).toBe("Grand Total");
    expect(t("more.language")).toBe("Language");
  });

  it("labels Google sign-in clearly in hi, en, and hinglish", () => {
    setLocale("hi");
    expect(t("auth.google")).toBe("Google से जारी रखें");
    setLocale("en");
    expect(t("auth.google")).toBe("Continue with Google");
    setLocale("hinglish");
    expect(t("auth.google")).toBe("Google se continue karein");
  });

  it("says GST filing sends the return, not the shop book", () => {
    setLocale("en");
    expect(t("reports.gstPrivacy").toLowerCase()).not.toContain("your own computer");
    expect(t("reports.gstPrivacy")).toContain("return");
    setLocale("hi");
    expect(t("reports.gstPrivacy")).toContain("रिटर्न");
    setLocale("hinglish");
    expect(t("reports.gstPrivacy")).toContain("return");
  });

  it("keeps Barkat untranslated and uses one voice line on home", () => {
    setLocale("hi");
    expect(t("brand.master")).toBe("आपके कारोबार की बरकत।");
    expect(t("brand.voice")).toBe("बोलिए। काम हो जाएगा।");
    expect(t("home.heroQuote")).toBe("बोलिए। काम हो जाएगा।");
    setLocale("en");
    expect(t("brand.voice")).toBe("Speak. It'll get done.");
    expect(t("home.heroQuote")).toBe("Speak. It'll get done.");
    expect(t("auth.heroTitle")).toBe("Speak. It'll get done.");
    setLocale("hinglish");
    expect(t("brand.master")).toContain("Barkat");
    expect(t("home.heroQuote")).toBe("Boliye. Kaam ho jayega.");
  });
});
