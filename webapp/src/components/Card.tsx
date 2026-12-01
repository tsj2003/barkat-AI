import type { CSSProperties, HTMLAttributes, ReactNode } from "react";

type Props = HTMLAttributes<HTMLDivElement> & {
  children: ReactNode;
  padding?: number | string;
};

export function Card({ children, padding = 16, style, ...rest }: Props) {
  return (
    <div
      style={{
        background: "var(--surface)",
        border: "1px solid var(--line)",
        borderRadius: "var(--radius-lg)",
        boxShadow: "var(--shadow-sm)",
        padding,
        ...(style as CSSProperties),
      }}
      {...rest}
    >
      {children}
    </div>
  );
}
