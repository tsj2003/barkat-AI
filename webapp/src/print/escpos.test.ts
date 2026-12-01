import { describe, expect, it } from "vitest";
import { BLE_CHUNK, chunkBytes, SLIP_COLUMNS } from "./escpos";

describe("58 mm slip chunks", () => {
  it("keeps the 32-column profile and splits BLE writes", () => {
    expect(SLIP_COLUMNS).toBe(32);
    expect(BLE_CHUNK).toBe(160);
    const bytes = new Uint8Array(400);
    const parts = chunkBytes(bytes);
    expect(parts.map((p) => p.length)).toEqual([160, 160, 80]);
    expect(chunkBytes(new Uint8Array(0))).toEqual([]);
  });
});
