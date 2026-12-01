/** Stock-screen decisions that must not wait on a round trip. */

export type Room = { id: string; name: string; is_default?: boolean };

export function godownErrorKey(detail: string): string | null {
  const text = detail.trim();
  if (text.includes("mukhya godown")) return "stock.godownPrimary";
  if (text.includes("maal hai")) return "stock.godownHasStock";
  if (text.includes("pehle se hai")) return "stock.godownDuplicate";
  if (text.includes("naam likho")) return "stock.godownNameRequired";
  return null;
}

/** Photo failures never surface the server slogan. */
export function photoErrorKey(detail: string): "stock.scanOff" | "stock.scanFail" {
  const text = detail.toLowerCase();
  if (
    text.includes("plug off") ||
    text.includes("engine nahi") ||
    text.includes("ocr_unavailable")
  ) {
    return "stock.scanOff";
  }
  return "stock.scanFail";
}

export function stockStatusKey(
  qty: number,
  reorder = 0,
): "stock.in" | "stock.low" | "stock.out" {
  if (!(qty > 0)) return "stock.out";
  if (reorder > 0 && qty <= reorder) return "stock.low";
  return "stock.in";
}

/** Quantity × cost, integer paise. No cost → 0. Sale rate is not an input. */
export function openingValuePaise(qty: number, costPaise: number | null): number {
  if (costPaise == null || !Number.isFinite(qty) || !Number.isFinite(costPaise)) return 0;
  return Math.round(qty * costPaise);
}

export function showsRemove(room: Room): boolean {
  return !room.is_default;
}

export function planAddGodown(
  rooms: Room[],
  raw: string,
):
  | { ok: false; key: string }
  | { ok: true; name: string; pendingId: string; rooms: Room[] } {
  const name = raw.trim();
  if (!name) return { ok: false, key: "stock.godownNameRequired" };
  if (rooms.some((r) => r.name.trim().toLowerCase() === name.toLowerCase())) {
    return { ok: false, key: "stock.godownDuplicate" };
  }
  const pendingId = `pending:${name.toLowerCase()}`;
  return {
    ok: true,
    name,
    pendingId,
    rooms: [...rooms, { id: pendingId, name, is_default: false }],
  };
}

export function planRemoveGodown(
  room: Room,
): { ok: true } | { ok: false; key: string } {
  if (room.is_default) return { ok: false, key: "stock.godownPrimary" };
  return { ok: true };
}

export function planRenameGodown(
  rooms: Room[],
  id: string,
  raw: string,
):
  | { ok: false; key: string }
  | { ok: true; name: string; rooms: Room[] } {
  const name = raw.trim();
  if (!name) return { ok: false, key: "stock.godownNameRequired" };
  if (
    rooms.some(
      (r) => r.id !== id && r.name.trim().toLowerCase() === name.toLowerCase(),
    )
  ) {
    return { ok: false, key: "stock.godownDuplicate" };
  }
  return {
    ok: true,
    name,
    rooms: rooms.map((r) => (r.id === id ? { ...r, name } : r)),
  };
}
