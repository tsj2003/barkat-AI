import { Card } from "./Card";

type Props = {
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "accent";
};

export function MetricCard({ label, value, hint, tone = "default" }: Props) {
  return (
    <Card
      style={{
        background: tone === "accent" ? "var(--primary-soft)" : "var(--surface)",
        minHeight: 88,
        display: "grid",
        alignContent: "center",
        gap: 4,
      }}
    >
      <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>{label}</div>
      <div className="money" style={{ fontSize: 22, fontWeight: 700, color: "var(--ink)" }}>
        {value}
      </div>
      {hint ? <div style={{ fontSize: 12, color: "var(--faint)" }}>{hint}</div> : null}
    </Card>
  );
}
