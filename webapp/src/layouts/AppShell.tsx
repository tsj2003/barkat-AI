import { createContext, useContext, useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { BrandMark } from "@/components/BrandMark";
import { LanguageSelect } from "@/components/LanguageSelect";
import { IconHome, IconMic, IconMore, IconStock, IconUsers } from "@/components/icons";
import { BottomNav } from "@/components/navigation/BottomNav";
import { Sidebar } from "@/components/navigation/Sidebar";
import { WorkspaceHeader } from "@/components/navigation/WorkspaceHeader";
import { t } from "@/i18n";
import { RouteStage } from "@/routes/RouteStage";
import { prefetchCounter } from "@/routes/prefetch";
import { useLocale } from "@/i18n/LocaleContext";

const MenuCtx = createContext<() => void>(() => undefined);
export function useOpenMenu() {
  return useContext(MenuCtx);
}

function flowPath(pathname: string) {
  return (
    pathname.startsWith("/voice") ||
    pathname.startsWith("/invoice") ||
    /^\/customers\/[^/]+/.test(pathname)
  );
}

export function AppShell() {
  useLocale();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const [drawer, setDrawer] = useState(false);
  useEffect(() => {
    prefetchCounter();
  }, []);
  const flow = flowPath(pathname);
  const onHome = pathname === "/home";
  const active = me?.businesses.find((b) => b.id === me.active_business_id);

  return (
    <MenuCtx.Provider value={() => setDrawer(true)}>
      <div className={`app-shell${flow ? " flow" : ""}${onHome ? " on-home" : ""}`}>
        <Sidebar />
        <div className="app-workspace">
          <WorkspaceHeader />
          <div className="app-workspace-body">
            <RouteStage />
          </div>
        </div>
        <BottomNav />
        {drawer ? (
          <>
            <button
              type="button"
              className="mobile-drawer-scrim"
              aria-label={t("common.back")}
              onClick={() => setDrawer(false)}
            />
            <aside className="mobile-drawer" role="dialog" aria-label={t("nav.more")}>
              <BrandMark />
              <p style={{ margin: "8px 0 16px", fontWeight: 700 }}>{active?.legal_name}</p>
              {[
                { to: "/home", icon: IconHome, key: "nav.home" },
                { to: "/voice", icon: IconMic, key: "home.voiceBill" },
                { to: "/stock", icon: IconStock, key: "nav.stock" },
                { to: "/customers", icon: IconUsers, key: "nav.customers" },
                { to: "/more", icon: IconMore, key: "nav.more" },
              ].map((it) => (
                <button
                  key={it.to}
                  type="button"
                  className="icon-btn"
                  style={{
                    width: "100%",
                    justifyContent: "flex-start",
                    display: "flex",
                    gap: 12,
                    padding: "0 12px",
                    minHeight: 48,
                  }}
                  onClick={() => {
                    setDrawer(false);
                    navigate(it.to);
                  }}
                >
                  <it.icon size={20} />
                  {t(it.key)}
                </button>
              ))}
              <div style={{ marginTop: 16 }}>
                <p style={{ margin: "0 0 8px", fontWeight: 700 }}>{t("more.language")}</p>
                <LanguageSelect />
              </div>
            </aside>
          </>
        ) : null}
      </div>
    </MenuCtx.Provider>
  );
}
