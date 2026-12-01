import { NavLink, useLocation } from "react-router-dom";
import {
  IconBill,
  IconHome,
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

export function BottomNav() {
  useLocale();
  const { pathname } = useLocation();
  return (
    <nav className="bottom-nav" aria-label="Primary">
      {items.map((it) => (
        <NavLink
          key={it.to}
          to={it.to}
          className={({ isActive }) =>
            isActive || (it.to === "/bills" && billingPath(pathname)) ? "active" : undefined
          }
          onPointerDown={() => prefetchPath(it.to)}
        >
          <it.icon size={22} />
          <span>{t(it.key)}</span>
        </NavLink>
      ))}
    </nav>
  );
}
