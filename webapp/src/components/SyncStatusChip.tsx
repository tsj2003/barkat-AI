import { useEffect, useState } from "react";
import { describeSync, type SyncStatus } from "@/offline/queue";
import { t } from "@/i18n";

/** Honest sync chip — never claims synced unless a server ack exists. */
export function SyncStatusChip() {
  const [status, setStatus] = useState<SyncStatus>("online");
  const [pending, setPending] = useState(0);

  useEffect(() => {
    const tick = () => {
      void describeSync().then((s) => {
        setStatus(s.status);
        setPending(s.pending);
      });
    };
    tick();
    window.addEventListener("online", tick);
    window.addEventListener("offline", tick);
    return () => {
      window.removeEventListener("online", tick);
      window.removeEventListener("offline", tick);
    };
  }, []);

  return (
    <span
      style={{
        fontSize: 12,
        color:
          status === "offline" || status === "failed"
            ? "var(--danger)"
            : "var(--ink-muted)",
        fontWeight: 600,
      }}
      aria-live="polite"
    >
      {t(`offline.${status}`)}
      {pending ? ` (${pending})` : ""}
    </span>
  );
}
