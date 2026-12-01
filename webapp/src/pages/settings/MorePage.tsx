import { t } from "@/i18n";
import { useAuth } from "@/auth/AuthContext";
import { BrandFooter } from "@/brand";
import { LanguageSelect } from "@/components/LanguageSelect";
import {
  IconCamera,
  IconGlobe,
  IconLogout,
  IconSettings,
  IconWhatsApp,
  IconWifiOff,
  IconChart,
  IconBill,
} from "@/components/icons";
import {
  describeSync,
  flushQueue,
  pendingOps,
  type QueuedOp,
  type SyncStatus,
} from "@/offline/queue";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/more.css";

function statusKey(status: SyncStatus) {
  return `offline.${status}`;
}

export function MorePage() {
  useLocale();
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const [status, setStatus] = useState<SyncStatus>("online");
  const [pending, setPending] = useState(0);
  const [failed, setFailed] = useState(0);
  const [lastAck, setLastAck] = useState<number | null>(null);
  const [ops, setOps] = useState<QueuedOp[]>([]);
  const [flushing, setFlushing] = useState(false);

  async function tick() {
    const snap = await describeSync();
    setStatus(snap.status);
    setPending(snap.pending);
    setFailed(snap.failed);
    setLastAck(snap.lastAckAt);
    setOps(await pendingOps());
  }

  useEffect(() => {
    void tick();
    window.addEventListener("online", () => void tick());
    window.addEventListener("offline", () => void tick());
    return () => {
      window.removeEventListener("online", () => void tick());
      window.removeEventListener("offline", () => void tick());
    };
  }, []);

  const active = me?.businesses.find((b) => b.id === me.active_business_id);

  return (
    <div className="mo-page">
      <h1>{t("more.title")}</h1>
      <div className="mo-profile">
        <strong>{active?.legal_name || "—"}</strong>
        <span>{me?.user.phone || me?.user.email || me?.user.name}</span>
      </div>

      <section className="mo-lang" aria-label={t("more.language")}>
        <div className="mo-lang-head">
          <IconGlobe size={20} />
          <span>{t("more.language")}</span>
        </div>
        <LanguageSelect />
      </section>

      <div className="mo-list">
        <button type="button" className="mo-row" onClick={() => navigate("/plans")}>
          <IconChart size={20} />
          <span>{t("more.plans")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/modules")}>
          <IconBill size={20} />
          <span>{t("more.modules")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/shop")}>
          <IconSettings size={20} />
          <span>{t("more.gstSettings")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/reports?tab=gst")}>
          <IconChart size={20} />
          <span>{t("more.gstReturns")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/dibiya")}>
          <IconBill size={20} />
          <span>{t("more.dibiya")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/reports")}>
          <IconChart size={20} />
          <span>{t("reports.title")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/quotes")}>
          <IconBill size={20} />
          <span>{t("quotes.title")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/invoice/new")}>
          <IconCamera size={20} />
          <span>{t("more.ocr")}</span>
        </button>
        <button type="button" className="mo-row" onClick={() => navigate("/customers")}>
          <IconWhatsApp size={20} />
          <span>WhatsApp</span>
        </button>
      </div>

      <section className="mo-sync">
        <h2>
          <IconWifiOff size={18} /> {t("offline.center")}
        </h2>
        <p className={`mo-sync-st mo-sync-${status}`}>{t(statusKey(status))}</p>
        <p className="mo-sync-meta">
          {pending ? t("offline.pendingCount", { n: pending }) : t("offline.queueEmpty")}
          {failed ? ` · ${t("offline.failedCount", { n: failed })}` : ""}
        </p>
        {lastAck ? (
          <p className="mo-sync-meta">
            {t("offline.lastAck")}: {new Date(lastAck).toLocaleString()}
          </p>
        ) : (
          <p className="mo-sync-meta">{t("offline.neverAck")}</p>
        )}
        {ops.length ? (
          <ul className="mo-sync-ops">
            {ops.map((op) => (
              <li key={op.id}>
                {op.type} · {op.attempts} {op.lastError ? `· ${op.lastError}` : ""}
              </li>
            ))}
          </ul>
        ) : null}
        <button
          type="button"
          className="mo-sync-btn"
          disabled={flushing || !pending || status === "offline"}
          onClick={async () => {
            setFlushing(true);
            try {
              await flushQueue();
              await tick();
            } finally {
              setFlushing(false);
            }
          }}
        >
          {flushing ? t("offline.syncing") : t("offline.retry")}
        </button>
      </section>

      <button
        type="button"
        className="mo-logout"
        onClick={async () => {
          await logout();
          navigate("/", { replace: true });
        }}
      >
        <IconLogout size={18} />
        {t("common.logout")}
      </button>
      <BrandFooter className="mo-brand-foot" />
    </div>
  );
}
