import { t } from "@/i18n";
import { TricolorAccent } from "./TricolorAccent";

/** Master tagline + tricolour — login/more only, never on every card. */
export function BrandFooter({ className }: { className?: string }) {
  return (
    <div className={`brand-footer${className ? ` ${className}` : ""}`}>
      <TricolorAccent />
      <p>{t("brand.master")}</p>
    </div>
  );
}
