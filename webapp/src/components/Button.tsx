import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "voice";

const styles: Record<Variant, CSSProperties> = {
  primary: {
    background: "var(--primary)",
    color: "#fff",
    border: "1px solid var(--primary)",
  },
  secondary: {
    background: "var(--surface)",
    color: "var(--ink)",
    border: "1px solid var(--line)",
  },
  ghost: {
    background: "transparent",
    color: "var(--ink)",
    border: "1px solid transparent",
  },
  danger: {
    background: "var(--danger)",
    color: "#fff",
    border: "1px solid var(--danger)",
  },
  voice: {
    background: "var(--voice)",
    color: "#fff",
    border: "1px solid var(--voice)",
  },
};

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  children: ReactNode;
  block?: boolean;
};

export function Button({
  variant = "primary",
  children,
  block,
  style,
  disabled,
  ...rest
}: Props) {
  return (
    <button
      type="button"
      disabled={disabled}
      style={{
        minHeight: "var(--touch)",
        padding: "12px 18px",
        borderRadius: "var(--radius-md)",
        fontWeight: 600,
        fontSize: 16,
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.45 : 1,
        width: block ? "100%" : undefined,
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        gap: 8,
        ...styles[variant],
        ...style,
      }}
      {...rest}
    >
      {children}
    </button>
  );
}
