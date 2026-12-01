import { NavLink, useLocation } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { BrandMark, initialOf } from "@/components/BrandMark";
import {
  IconBill,
  IconHome,
  IconMic,
  IconMore,
  IconStock,
  IconUsers,
} from "@/components/icons";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { prefetchPath } from "@/routes/prefetch";

const items = [
  { to: "/home", key: "nav.home", icon: IconHome },
  { to: "/bills", key: "nav.billing", icon: IconBill },
  { to: "/stock", key: "nav.stock", icon: IconStock },
  { to: "/customers", key: "nav.customers", icon: IconUsers },
  { to: "/more", key: "nav.more", icon: IconMore },
];

function billingPath(pathname: string) {
  return pathname.startsWith("/bills") || pathname.startsWith("/invoice");
}

export function Sidebar() {
  useLocale();
  const { pathname } = useLocation();
  const { me } = useAuth();
  const active = me?.businesses.find((b) => b.id === me.active_business_id);
  const name = active?.legal_name || "";
  const rawBranch =
    active?.branches.find((b) => b.id === me?.active_branch_id)?.name ||
    active?.branches.find((b) => b.is_default)?.name ||
    t("home.mainBranch");
  const branch = !rawBranch || rawBranch === "Main" ? t("home.mainBranch") : rawBranch;

  return (
    <aside className="sidebar" aria-label={t("nav.home")}>
      <div style={{ padding: "4px 8px 16px" }}>
        <BrandMark />
      </div>
      <nav className="sidebar-nav">
        {items.map((it) => (
          <NavLink
            key={it.to}
            to={it.to}
            className={({ isActive }) =>
              `nav-item${
                isActive || (it.to === "/bills" && billingPath(pathname)) ? " active" : ""
              }`
            }
            onPointerDown={() => prefetchPath(it.to)}
          >
            <it.icon size={20} />
            <span>{t(it.key)}</span>
          </NavLink>
        ))}
      </nav>
      <NavLink to="/voice" className="sidebar-voice" onPointerDown={() => prefetchPath("/voice")}>
        <IconMic size={18} />
        {t("home.voiceBill")}
      </NavLink>
      <div className="sidebar-foot">
        <span className="avatar-chip" aria-hidden>
          {initialOf(name)}
        </span>
        <div>
          <strong>{name || "—"}</strong>
          <span>{branch}</span>
        </div>
      </div>
    </aside>
  );
}
