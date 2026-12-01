import type { CSSProperties, ReactNode } from "react";

export function formatPaise(paise: number): string {
  const rupees = (paise || 0) / 100;
  return `₹${rupees.toLocaleString("en-IN", {
    minimumFractionDigits: rupees % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}

export function Page({
  children,
  style,
}: {
  children: ReactNode;
  style?: CSSProperties;
  maxWidth?: number | string;
}) {
  return (
    <div
      className="page-stack"
      style={{
        width: "100%",
        padding: "12px 16px calc(var(--nav-h) + 24px)",
        display: "grid",
        gap: 16,
        ...style,
      }}
    >
      {children}
    </div>
  );
}
