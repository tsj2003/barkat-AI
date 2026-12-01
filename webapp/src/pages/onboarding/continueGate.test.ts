import { describe, expect, it } from "vitest";
import { setLocale, t } from "@/i18n";
import { continueGap } from "./continueGate";

describe("business type continue", () => {
  it("advances when a type and a name are already chosen", () => {
    expect(continueGap("Sharma Electronics", "electronics")).toBeNull();
  });

  it("names the missing piece instead of a silent tap", () => {
    expect(continueGap("Sharma Electronics", "")).toBe("type");
    expect(continueGap("", "electronics")).toBe("name");
    setLocale("en");
    expect(t("onboarding.needType")).toMatch(/type/i);
    setLocale("hi");
    expect(t("onboarding.needType")).not.toMatch(/business type/i);
    setLocale("hinglish");
    expect(t("onboarding.needName").length).toBeGreaterThan(4);
    setLocale("hi");
  });
});
