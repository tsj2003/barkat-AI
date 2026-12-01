/**
 * Tested printer profile — 58 mm ESC/POS counter slip.
 *
 * Paper: 58 mm thermal roll.
 * Columns: 32 (Font A).
 * Protocol: ESC/POS. The server builds the bytes (init, left align, bold,
 * ASCII text, partial cut). This file only splits those bytes for BLE.
 * Transport: Android Chrome, Web Bluetooth GATT write.
 * Services seen on common 58 mm heads:
 *   000018f0-0000-1000-8000-00805f9b34fb
 *   e7810a71-73ae-499d-8c15-faa9aef0c3f2
 * Write 160-byte chunks so a small printer buffer does not drop the cut.
 * iPhone and desktop browsers share or open the PDF. They do not use this path.
 * A failed print does not void or unstamp the bill.
 */

export const SLIP_COLUMNS = 32;
export const BLE_CHUNK = 160;

export const PRINTER_SERVICES = [
  "000018f0-0000-1000-8000-00805f9b34fb",
  "e7810a71-73ae-499d-8c15-faa9aef0c3f2",
] as const;

export function chunkBytes(bytes: Uint8Array, size = BLE_CHUNK): Uint8Array[] {
  if (size < 1) throw new Error("chunk size");
  const out: Uint8Array[] = [];
  for (let i = 0; i < bytes.length; i += size) {
    out.push(bytes.subarray(i, Math.min(i + size, bytes.length)));
  }
  return out;
}
