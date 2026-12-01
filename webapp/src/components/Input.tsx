import type { CSSProperties, InputHTMLAttributes } from "react";

type Props = InputHTMLAttributes<HTMLInputElement> & {
  label?: string;
  hint?: string;
  error?: string;
};

export function Input({ label, hint, error, style, id, ...rest }: Props) {
  const inputId = id || rest.name;
  return (
    <label
      style={{
        display: "grid",
        gap: 6,
        fontSize: 14,
        color: "var(--ink-muted)",
      }}
    >
      {label ? <span style={{ fontWeight: 500, color: "var(--ink)" }}>{label}</span> : null}
      <input
        id={inputId}
        style={{
          minHeight: "var(--touch)",
          padding: "12px 14px",
          borderRadius: "var(--radius-md)",
          border: `1px solid ${error ? "var(--danger)" : "var(--line)"}`,
          background: "var(--paper)",
          color: "var(--ink)",
          fontSize: 16,
          width: "100%",
          ...(style as CSSProperties),
        }}
        {...rest}
      />
      {error ? (
        <span style={{ color: "var(--danger)", fontSize: 13 }}>{error}</span>
      ) : hint ? (
        <span style={{ fontSize: 13 }}>{hint}</span>
      ) : null}
    </label>
  );
}
