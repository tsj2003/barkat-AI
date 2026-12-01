/** Continue on the type step must not wait for business creation. */

let pending: Promise<unknown> | null = null;

export function continueGap(name: string, selected: string): "type" | "name" | null {
  if (!selected.trim()) return "type";
  if (name.trim().length < 2) return "name";
  return null;
}

export function trackBusinessCreate<T>(job: Promise<T>): Promise<T> {
  const wrapped = job.finally(() => {
    if (pending === wrapped) pending = null;
  });
  pending = wrapped;
  return wrapped;
}

export function pendingBusinessCreate(): Promise<unknown> | null {
  return pending;
}
