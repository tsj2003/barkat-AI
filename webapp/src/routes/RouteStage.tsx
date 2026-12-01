import { Suspense, useEffect, useRef } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { t } from "@/i18n";

export function RouteBoot() {
  return <div className="route-boot" role="status" aria-label={t("common.loading")} />;
}

/**
 * Enter animation for the page body only. The shell (bottom nav, drawer)
 * stays outside this node, so it does not travel with the route.
 * The first screen paints still; later pathnames rise and fade in.
 * A cold chunk still suspends to the boot bar — a warm chunk does not.
 */
export function RouteStage() {
  const { pathname } = useLocation();
  const seen = useRef(false);
  const play = seen.current;
  useEffect(() => {
    seen.current = true;
  }, []);

  return (
    <Suspense fallback={<RouteBoot />}>
      <div key={pathname} className={play ? "route-stage" : "route-stage is-first"}>
        <Outlet />
      </div>
    </Suspense>
  );
}
