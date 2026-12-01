import { afterEach, describe, expect, it } from "vitest";
import { setLocale, t } from "@/i18n";
import {
  godownErrorKey,
  openingValuePaise,
  photoErrorKey,
  planAddGodown,
  planRemoveGodown,
  planRenameGodown,
  showsRemove,
  stockStatusKey,
} from "./stockCopy";

describe("stock copy follows the active language", () => {
  afterEach(() => setLocale("hi"));

  it("maps the server Hindi refusals onto catalog keys", () => {
    expect(godownErrorKey("ye mukhya godown hai — hata nahi sakte")).toBe(
      "stock.godownPrimary",
    );
    expect(godownErrorKey("is godown me maal hai — pehle shift karo, phir hatao")).toBe(
      "stock.godownHasStock",
    );
    expect(godownErrorKey("ye godown pehle se hai")).toBe("stock.godownDuplicate");
    expect(godownErrorKey("godown ka naam likho")).toBe("stock.godownNameRequired");
  });

  it("english never shows the hardcoded Hindi godown or OCR slogan", () => {
    setLocale("en");
    expect(t("stock.godownPrimary")).toBe(
      "This is the main godown — it cannot be removed",
    );
    expect(t("stock.godownPrimary")).not.toMatch(/mukhya|hata nahi/);
    expect(t("stock.scanOff")).not.toMatch(/engine nahi|plug off/);
    expect(t("stock.in")).toBe("In stock");
    expect(t("stock.costPh")).toBe("Cost (₹)");
    setLocale("hi");
    expect(t("stock.in")).not.toBe("In stock");
    setLocale("hinglish");
    expect(t("stock.godownDuplicate")).toBe("ye godown pehle se hai");
    expect(t("stock.godownPrimary")).toMatch(/mukhya/);
  });

  it("hides Remove on the primary room and drops an empty extra immediately", () => {
    const main = { id: "main", name: "Main", is_default: true };
    const ghar = { id: "ghar", name: "ghar", is_default: false };
    expect(showsRemove(main)).toBe(false);
    expect(showsRemove(ghar)).toBe(true);
    expect(planRemoveGodown(main)).toEqual({
      ok: false,
      key: "stock.godownPrimary",
    });
    expect(planRemoveGodown(ghar).ok).toBe(true);
  });

  it("shows a new godown chip before the server answers, and a duplicate at once", () => {
    const rooms = [{ id: "main", name: "Main", is_default: true }];
    const added = planAddGodown(rooms, "ghar");
    expect(added.ok).toBe(true);
    if (!added.ok) return;
    expect(added.rooms.map((r) => r.name)).toEqual(["Main", "ghar"]);
    expect(planAddGodown(added.rooms, "Ghar")).toEqual({
      ok: false,
      key: "stock.godownDuplicate",
    });
  });

  it("renames inline and refuses an empty or duplicate name", () => {
    const rooms = [
      { id: "main", name: "Main", is_default: true },
      { id: "ghar", name: "ghar", is_default: false },
    ];
    expect(planRenameGodown(rooms, "main", "  ")).toEqual({
      ok: false,
      key: "stock.godownNameRequired",
    });
    expect(planRenameGodown(rooms, "main", "ghar")).toEqual({
      ok: false,
      key: "stock.godownDuplicate",
    });
    const renamed = planRenameGodown(rooms, "main", "Counter");
    expect(renamed.ok).toBe(true);
    if (!renamed.ok) return;
    expect(renamed.rooms[0]).toMatchObject({
      id: "main",
      name: "Counter",
      is_default: true,
    });
  });

  it("turns a missing OCR engine into the off-key, never the slogan", () => {
    expect(photoErrorKey("ocr plug off — engine nahi hai; paste karo")).toBe(
      "stock.scanOff",
    );
    expect(photoErrorKey("ocr_unavailable")).toBe("stock.scanOff");
    expect(photoErrorKey("ocr_empty")).toBe("stock.scanFail");
  });

  it("fills status from quantity and stock value from cost only", () => {
    expect(stockStatusKey(4, 0)).toBe("stock.in");
    expect(stockStatusKey(0, 0)).toBe("stock.out");
    expect(stockStatusKey(2, 5)).toBe("stock.low");
    expect(stockStatusKey(6, 5)).toBe("stock.in");
    expect(openingValuePaise(4, null)).toBe(0);
    expect(openingValuePaise(10, 2550)).toBe(25500);
  });
});
