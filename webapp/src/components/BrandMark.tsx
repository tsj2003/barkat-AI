import { BarkatLogo } from "@/brand/BarkatLogo";

export function BrandMark({ compact = false }: { compact?: boolean }) {
  return <BarkatLogo compact={compact} />;
}

export function initialOf(name: string): string {
  const n = (name || "").trim();
  if (!n) return "ब";
  return n[0]!.toUpperCase();
}
