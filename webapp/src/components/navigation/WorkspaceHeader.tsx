import { useNavigate } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { initialOf } from "@/components/BrandMark";
import { LanguageSelect } from "@/components/LanguageSelect";
import { IconBell, IconSearch } from "@/components/icons";
import { SyncStatusChip } from "@/components/SyncStatusChip";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";

export function WorkspaceHeader() {
  useLocale();
  const navigate = useNavigate();
  const { me } = useAuth();
  const active = me?.businesses.find((b) => b.id === me.active_business_id);
  const name = active?.legal_name || me?.user.name || "";

  return (
    <header className="workspace-topbar">
      <label className="search-field">
        <IconSearch size={18} />
        <input
          type="search"
          placeholder={t("chrome.search")}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              const q = (e.target as HTMLInputElement).value.trim();
              if (q) navigate(`/bills?q=${encodeURIComponent(q)}`);
            }
          }}
        />
      </label>
      <div className="workspace-topbar-actions">
        <LanguageSelect compact />
        <SyncStatusChip />
        <button
          type="button"
          className="icon-btn"
          aria-label={t("chrome.alerts")}
          onClick={() => navigate("/more")}
        >
          <IconBell size={20} />
        </button>
        <button
          type="button"
          className="avatar-btn"
          aria-label={name}
          onClick={() => navigate("/more")}
        >
          {initialOf(name)}
        </button>
      </div>
    </header>
  );
}
