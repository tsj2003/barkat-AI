/**
 * Android Chrome only. Other phones keep the PDF / share path.
 * The device id is remembered so the next bill can skip the picker
 * when Chrome still has permission for that printer.
 */
import { chunkBytes, PRINTER_SERVICES } from "./escpos";

const DEVICE_KEY = "barkat_bt_printer";

type BtChar = {
  properties: { write?: boolean; writeWithoutResponse?: boolean };
  writeValue: (data: Uint8Array) => Promise<void>;
  writeValueWithoutResponse?: (data: Uint8Array) => Promise<void>;
};

type BtService = {
  getCharacteristics: () => Promise<BtChar[]>;
};

type BtServer = {
  getPrimaryService: (uuid: string) => Promise<BtService>;
};

type BtDevice = {
  id: string;
  gatt?: { connect: () => Promise<BtServer> };
};

type Bt = {
  getDevices?: () => Promise<BtDevice[]>;
  requestDevice: (opts: {
    acceptAllDevices?: boolean;
    optionalServices?: string[];
  }) => Promise<BtDevice>;
};

function bluetooth(): Bt | undefined {
  return (navigator as Navigator & { bluetooth?: Bt }).bluetooth;
}

export function androidBluetooth(): boolean {
  return Boolean(bluetooth()) && /Android/i.test(navigator.userAgent || "");
}

export function rememberedPrinterId(): string {
  try {
    return localStorage.getItem(DEVICE_KEY) || "";
  } catch {
    return "";
  }
}

function remember(id: string) {
  try {
    localStorage.setItem(DEVICE_KEY, id);
  } catch {
    /* private mode */
  }
}

export async function printEscPos(bytes: Uint8Array): Promise<void> {
  const bt = bluetooth();
  if (!bt || !androidBluetooth()) {
    throw new Error("bluetooth unavailable");
  }
  const saved = rememberedPrinterId();
  let device: BtDevice | undefined;
  if (saved && bt.getDevices) {
    const known = await bt.getDevices();
    device = known.find((d) => d.id === saved);
  }
  if (!device) {
    device = await bt.requestDevice({
      acceptAllDevices: true,
      optionalServices: [...PRINTER_SERVICES],
    });
    remember(device.id);
  }
  if (!device.gatt) throw new Error("no gatt");
  const server = await device.gatt.connect();
  let char: BtChar | undefined;
  for (const uuid of PRINTER_SERVICES) {
    try {
      const service = await server.getPrimaryService(uuid);
      const chars = await service.getCharacteristics();
      char = chars.find(
        (c) => c.properties.write || c.properties.writeWithoutResponse,
      );
      if (char) break;
    } catch {
      /* next advertised service */
    }
  }
  if (!char) throw new Error("no writable characteristic");
  for (const piece of chunkBytes(bytes)) {
    if (char.properties.writeWithoutResponse && char.writeValueWithoutResponse) {
      await char.writeValueWithoutResponse(piece);
    } else {
      await char.writeValue(piece);
    }
  }
}

export function printCancelled(err: unknown): boolean {
  return err instanceof DOMException && (err.name === "NotFoundError" || err.name === "AbortError");
}
