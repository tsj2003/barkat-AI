/**
 * Offline queue with IndexedDB persistence.
 * Never claim synced unless the server acknowledged the op.
 */

export type SyncStatus =
  | "online"
  | "offline"
  | "syncing"
  | "synced"
  | "failed"
  | "pending";

export type QueuedOp = {
  id: string;
  type: "hear" | "stamp";
  payload: { text?: string; lang_hint?: string; draft_id?: number };
  idempotencyKey: string;
  createdAt: number;
  attempts: number;
  lastError?: string;
};

const DB_NAME = "bol_offline";
const STORE = "ops";
const DB_VERSION = 1;
const ACK_KEY = "bol_last_sync_ack";

let memoryFallback: QueuedOp[] = [];
let dbPromise: Promise<IDBDatabase> | null = null;
let flushing = false;

function openDb(): Promise<IDBDatabase> {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined") {
      reject(new Error("indexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("idb open fail"));
  });
  return dbPromise;
}

async function withStore<T>(
  mode: IDBTransactionMode,
  fn: (store: IDBObjectStore) => Promise<T> | T,
): Promise<T> {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE, mode);
    const store = tx.objectStore(STORE);
    Promise.resolve(fn(store)).then(resolve, reject);
    tx.onerror = () => reject(tx.error || new Error("idb tx fail"));
  });
}

function idbReq<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("idb req fail"));
  });
}

export function lastAckAt(): number | null {
  try {
    const raw = localStorage.getItem(ACK_KEY);
    if (!raw) return null;
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  } catch {
    return null;
  }
}

function setLastAck(ts: number) {
  try {
    localStorage.setItem(ACK_KEY, String(ts));
  } catch {
    /* ignore */
  }
}

export function getSyncStatus(): SyncStatus {
  const online = typeof navigator !== "undefined" && navigator.onLine;
  if (!online) return "offline";
  if (flushing) return "syncing";
  return "online";
}

export async function describeSync(): Promise<{
  status: SyncStatus;
  pending: number;
  failed: number;
  lastAckAt: number | null;
}> {
  const ops = await pendingOps();
  const failed = ops.filter((o) => (o.lastError || "") && o.attempts > 0).length;
  const pending = ops.length;
  const online = typeof navigator !== "undefined" && navigator.onLine;
  let status: SyncStatus;
  if (!online) status = "offline";
  else if (flushing) status = "syncing";
  else if (failed) status = "failed";
  else if (pending) status = "pending";
  else if (lastAckAt()) status = "synced";
  else status = "online";
  return { status, pending, failed, lastAckAt: lastAckAt() };
}

export async function enqueue(
  op: Omit<QueuedOp, "id" | "createdAt" | "attempts">,
): Promise<QueuedOp> {
  const full: QueuedOp = {
    ...op,
    id: `op_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    createdAt: Date.now(),
    attempts: 0,
  };
  try {
    await withStore("readwrite", (store) => idbReq(store.put(full)));
  } catch {
    memoryFallback.push(full);
  }
  return full;
}

export async function pendingOps(): Promise<QueuedOp[]> {
  try {
    return await withStore("readonly", (store) => idbReq(store.getAll()));
  } catch {
    return [...memoryFallback];
  }
}

/** Sync-status helper used by UI; length is best-effort. */
export function pendingOpsSync(): QueuedOp[] {
  return memoryFallback;
}

export async function removeOp(id: string): Promise<void> {
  try {
    await withStore("readwrite", (store) => idbReq(store.delete(id)));
  } catch {
    memoryFallback = memoryFallback.filter((o) => o.id !== id);
  }
}

export async function bumpAttempt(id: string, lastError?: string): Promise<void> {
  try {
    await withStore("readwrite", async (store) => {
      const cur = await idbReq<QueuedOp>(store.get(id));
      if (!cur) return;
      cur.attempts += 1;
      if (lastError) cur.lastError = lastError;
      await idbReq(store.put(cur));
    });
  } catch {
    memoryFallback = memoryFallback.map((o) =>
      o.id === id ? { ...o, attempts: o.attempts + 1, lastError } : o,
    );
  }
}

export async function flushQueue(): Promise<{
  ok: number;
  failed: number;
  acked: boolean;
}> {
  if (flushing) return { ok: 0, failed: 0, acked: false };
  if (typeof navigator !== "undefined" && !navigator.onLine) {
    return { ok: 0, failed: 0, acked: false };
  }
  flushing = true;
  let ok = 0;
  let failed = 0;
  try {
    const ops = await pendingOps();
    for (const op of ops) {
      try {
        const res = await fetch("/api/sync/push", {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            idempotency_key: op.idempotencyKey,
            kind: op.type,
            text: op.payload.text || "",
            lang_hint: op.payload.lang_hint || "hi-en",
            draft_id: op.payload.draft_id ?? null,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const detail =
            typeof data?.detail === "string" ? data.detail : `HTTP ${res.status}`;
          await bumpAttempt(op.id, detail);
          failed += 1;
          continue;
        }
        await removeOp(op.id);
        ok += 1;
        setLastAck(Date.now());
      } catch (e) {
        await bumpAttempt(op.id, e instanceof Error ? e.message : "network");
        failed += 1;
      }
    }
  } finally {
    flushing = false;
  }
  return { ok, failed, acked: ok > 0 };
}
