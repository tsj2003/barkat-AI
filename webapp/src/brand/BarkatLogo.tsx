import { brand, brandWordmark } from "@/config/brand";
import { useLocale } from "@/i18n/LocaleContext";
import { BarkatMark } from "./BarkatMark";
import { TricolorAccent } from "./TricolorAccent";

type Variant = "lockup" | "stacked" | "mark";

type Props = {
  compact?: boolean;
  variant?: Variant;
  className?: string;
};

export function BarkatLogo({ compact = false, variant, className }: Props) {
  const { locale } = useLocale();
  const mode: Variant = variant ?? "lockup";
  const hindiFirst = locale !== "en";
  const primary = hindiFirst ? brand.nameHindi : brandWordmark(locale);
  const secondary = hindiFirst ? brand.name : brand.nameHindi;

  if (mode === "mark") {
    return (
      <span className={`barkat-logo barkat-logo--mark${className ? ` ${className}` : ""}`}>
        <BarkatMark size={compact ? 28 : 36} title={primary} />
      </span>
    );
  }

  if (mode === "stacked") {
    return (
      <div className={`barkat-logo barkat-logo--stacked${className ? ` ${className}` : ""}`}>
        <BarkatMark size={compact ? 48 : 56} title={brand.name} />
        <div className="barkat-stacked-text">
          <span className="barkat-en">{brand.name}</span>
          <span className="barkat-hi">{brand.nameHindi}</span>
          <TricolorAccent className="barkat-rule" />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`barkat-logo barkat-logo--lockup${compact ? " is-compact" : ""}${className ? ` ${className}` : ""}`}
    >
      <BarkatMark size={compact ? 28 : 36} title={primary} />
      <span className="barkat-lockup-text">
        <span className={hindiFirst ? "barkat-hi" : "barkat-en"}>{primary}</span>
        {compact ? null : (
          <span className={hindiFirst ? "barkat-en barkat-en--sub" : "barkat-hi barkat-hi--sub"}>
            {secondary}
          </span>
        )}
      </span>
    </div>
  );
}
