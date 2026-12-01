import type { ButtonHTMLAttributes, ReactNode } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: ReactNode;
  label: string;
  tone?: "default" | "voice";
};

export function QuickAction({ icon, label, tone = "default", style, ...rest }: Props) {
  const voice = tone === "voice";
  return (
    <button
      type="button"
      style={{
        minHeight: 72,
        padding: "12px 14px",
        borderRadius: "var(--radius-lg)",
        border: `1px solid ${voice ? "var(--voice)" : "var(--line)"}`,
        background: voice ? "var(--voice)" : "var(--surface)",
        color: voice ? "#fff" : "var(--ink)",
        display: "grid",
        gap: 8,
        justifyItems: "start",
        textAlign: "left",
        fontWeight: 600,
        fontSize: 14,
        cursor: "pointer",
        boxShadow: "var(--shadow-sm)",
        ...style,
      }}
      {...rest}
    >
      {icon ? <span aria-hidden style={{ fontSize: 20 }}>{icon}</span> : null}
      <span>{label}</span>
    </button>
  );
}
