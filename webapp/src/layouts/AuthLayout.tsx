import { RouteStage } from "@/routes/RouteStage";

export function AuthLayout() {
  return (
    <div style={{ minHeight: "100dvh", background: "transparent" }}>
      <RouteStage />
    </div>
  );
}
