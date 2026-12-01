import { describe, expect, it } from "vitest";
import { gstBillShareText, waDigits, whatsappBillHref } from "./billModel";

describe("GST bill WhatsApp link", () => {
  it("opens wa.me for the party phone with number, tax, and total", () => {
    const text = gstBillShareText({
      shop: "Speed Counter",
      number: "SB-12",
      party: "Ramesh",
      lines: [{ name: "Sugar", qty: "1", amountPaise: 100000 }],
      taxablePaise: 100000,
      cgstPaise: 9000,
      sgstPaise: 9000,
      grandPaise: 118000,
    });
    const href = whatsappBillHref("9876543210", text);
    expect(waDigits("98765 43210")).toBe("919876543210");
    expect(href.startsWith("https://wa.me/919876543210?text=")).toBe(true);
    const body = decodeURIComponent(href.split("text=")[1]);
    expect(body).toContain("GST bill SB-12");
    expect(body).toContain("Ramesh");
    expect(body).toContain("1 × Sugar  ₹1,000.00");
    expect(body).toContain("CGST: ₹90.00");
    expect(body).toContain("SGST: ₹90.00");
    expect(body).toContain("Total: ₹1,180.00");
    expect(body.toLowerCase()).not.toContain("sent");
  });

  it("still opens WhatsApp when the party has no phone", () => {
    const href = whatsappBillHref("", gstBillShareText({
      shop: "Speed Counter",
      number: "SB-1",
      grandPaise: 125050,
    }));
    expect(href.startsWith("https://wa.me/?text=")).toBe(true);
    expect(decodeURIComponent(href.split("text=")[1])).toContain("Total: ₹1,250.50");
  });
});
