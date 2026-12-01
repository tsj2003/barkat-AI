import { createElement, type ComponentType } from "react";

type PageModule = Record<string, unknown>;
type AnyPage = ComponentType;

type Entry = {
  status: "idle" | "pending" | "ready" | "error";
  component: AnyPage | null;
  promise: Promise<void> | null;
  error: unknown;
  load: () => Promise<void>;
};

const byPath = new Map<string, Entry>();

/**
 * Code-split a page, but render it synchronously once the chunk is in.
 * React.lazy always suspends on a fresh promise, so a prefetched tab
 * would flash the route-boot bar for a frame. This cache does not.
 */
export function lazyPage(
  prefetchKey: string | null,
  loader: () => Promise<PageModule>,
  exportName: string,
) {
  const entry: Entry = {
    status: "idle",
    component: null,
    promise: null,
    error: null,
    load: () => Promise.resolve(),
  };

  entry.load = () => {
    if (entry.status === "ready") return Promise.resolve();
    if (entry.promise) return entry.promise;
    entry.status = "pending";
    entry.promise = loader()
      .then((mod) => {
        const component = mod[exportName];
        if (typeof component !== "function") {
          throw new Error(`Missing page export ${exportName}`);
        }
        entry.component = component as AnyPage;
        entry.status = "ready";
      })
      .catch((err: unknown) => {
        entry.status = "error";
        entry.error = err;
        entry.promise = null;
        throw err;
      });
    return entry.promise;
  };

  if (prefetchKey) byPath.set(prefetchKey, entry);

  function Page() {
    if (entry.status === "ready" && entry.component) {
      return createElement(entry.component);
    }
    if (entry.status === "error") throw entry.error;
    throw entry.load();
  }

  Page.displayName = exportName;
  return Page;
}

export function preloadPath(path: string) {
  const key = [...byPath.keys()]
    .sort((a, b) => b.length - a.length)
    .find((item) => path === item || path.startsWith(`${item}/`));
  if (!key) return;
  void byPath.get(key)?.load();
}
