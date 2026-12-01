/** Last successful read for a screen. The next visit paints this, then refreshes. */

type Entry = { data: unknown };

export function peek<T>(key: string): T | null {
  try {
    const raw = sessionStorage.getItem(`bk:${key}`);
    if (!raw) return null;
    return (JSON.parse(raw) as Entry).data as T;
  } catch {
    return null;
  }
}

export function remember(key: string, data: unknown) {
  try {
    const raw = JSON.stringify({ data });
    if (raw.length > 180_000) return;
    sessionStorage.setItem(`bk:${key}`, raw);
  } catch {
    /* private mode or a full disk — the screen still loads from the network */
  }
}
