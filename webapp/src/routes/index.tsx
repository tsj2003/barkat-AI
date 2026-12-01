import { Suspense } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { useAuth } from "@/auth/AuthContext";
import { AuthLayout } from "@/layouts/AuthLayout";
import { OnboardingLayout } from "@/layouts/OnboardingLayout";
import { AppShell } from "@/layouts/AppShell";
import { RouteBoot } from "@/routes/RouteStage";
import {
  BillsPage,
  BusinessNamePage,
  BusinessTypePage,
  CustomerLedgerPage,
  CustomersPage,
  DayClosePage,
  HomePage,
  InvoicePreviewPage,
  LandingPage,
  ModulesPage,
  MorePage,
  NewInvoicePage,
  OtpPage,
  PlansPage,
  QuoteDetailPage,
  QuotesPage,
  ReportsPage,
  ShopDetailsPage,
  StockPage,
  StockSkuPage,
  VoiceAhaPage,
  VoicePage,
} from "@/routes/prefetch";

function Loading() {
  return <RouteBoot />;
}

function RequireAuth() {
  const { me, loading } = useAuth();
  if (loading) return <Loading />;
  if (!me) return <Navigate to="/" replace />;
  return <Outlet />;
}

function RequireBusiness() {
  const { me, loading } = useAuth();
  if (loading) return <Loading />;
  if (!me) return <Navigate to="/" replace />;
  if (me.needs_onboarding || !me.active_business_id) {
    return <Navigate to="/business/new" replace />;
  }
  return <Outlet />;
}

function PublicOnly() {
  const { me, loading } = useAuth();
  if (loading) return <Loading />;
  if (me) {
    if (me.needs_onboarding || !me.active_business_id) {
      return <Navigate to="/business/new" replace />;
    }
    return <Navigate to="/home" replace />;
  }
  return <Outlet />;
}

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
    <Routes>
      <Route path="/plans" element={<PlansPage />} />

      <Route element={<AuthLayout />}>
        <Route element={<PublicOnly />}>
          <Route path="/" element={<LandingPage />} />
          <Route path="/in" element={<LandingPage />} />
          <Route path="/auth/otp" element={<OtpPage />} />
        </Route>
      </Route>

      <Route element={<RequireAuth />}>
        <Route element={<OnboardingLayout />}>
          <Route path="/business/new" element={<BusinessNamePage />} />
          <Route path="/business/type" element={<BusinessTypePage />} />
          <Route path="/business/details" element={<ShopDetailsPage />} />
          <Route path="/onboarding/voice" element={<VoiceAhaPage />} />
        </Route>
      </Route>

      <Route element={<RequireBusiness />}>
        <Route element={<AppShell />}>
          <Route path="/home" element={<HomePage />} />
          <Route path="/voice" element={<VoicePage />} />
          <Route path="/bills" element={<BillsPage />} />
          <Route path="/quotes" element={<QuotesPage />} />
          <Route path="/quotes/:id" element={<QuoteDetailPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/invoice/new" element={<NewInvoicePage />} />
          <Route path="/invoice/:id" element={<InvoicePreviewPage />} />
          <Route path="/customers" element={<CustomersPage />} />
          <Route path="/customers/:id" element={<CustomerLedgerPage />} />
          <Route path="/stock" element={<StockPage />} />
          <Route path="/stock/:skuId" element={<StockSkuPage />} />
          <Route path="/more" element={<MorePage />} />
          <Route path="/modules" element={<ModulesPage />} />
          <Route path="/dibiya" element={<DayClosePage />} />
          <Route path="/shop" element={<ShopDetailsPage />} />
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}
