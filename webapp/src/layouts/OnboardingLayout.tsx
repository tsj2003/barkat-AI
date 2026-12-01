import { RouteStage } from "@/routes/RouteStage";
import "@/styles/onboarding.css";

export function OnboardingLayout() {
  return (
    <div
      style={{
        minHeight: "100dvh",
        background: "#f6f0df",
        padding: "12px 20px 28px",
      }}
    >
      <RouteStage />
    </div>
  );
}
