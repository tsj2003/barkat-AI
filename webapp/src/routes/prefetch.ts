import { lazyPage, preloadPath } from "@/routes/lazyPage";

export const LandingPage = lazyPage(null, () => import("@/pages/auth/LandingPage"), "LandingPage");
export const OtpPage = lazyPage(null, () => import("@/pages/auth/OtpPage"), "OtpPage");
export const BusinessNamePage = lazyPage(
  null,
  () => import("@/pages/onboarding/BusinessNamePage"),
  "BusinessNamePage",
);
export const BusinessTypePage = lazyPage(
  null,
  () => import("@/pages/onboarding/BusinessTypePage"),
  "BusinessTypePage",
);
export const ShopDetailsPage = lazyPage(
  null,
  () => import("@/pages/onboarding/ShopDetailsPage"),
  "ShopDetailsPage",
);
export const VoiceAhaPage = lazyPage(
  null,
  () => import("@/pages/onboarding/VoiceAhaPage"),
  "VoiceAhaPage",
);

export const HomePage = lazyPage("/home", () => import("@/pages/home/HomePage"), "HomePage");
export const VoicePage = lazyPage("/voice", () => import("@/pages/voice/VoicePage"), "VoicePage");
export const NewInvoicePage = lazyPage(
  "/invoice",
  () => import("@/pages/billing/NewInvoicePage"),
  "NewInvoicePage",
);
export const InvoicePreviewPage = lazyPage(
  null,
  () => import("@/pages/billing/InvoicePreviewPage"),
  "InvoicePreviewPage",
);
export const BillsPage = lazyPage("/bills", () => import("@/pages/billing/BillsPage"), "BillsPage");
export const QuotesPage = lazyPage("/quotes", () => import("@/pages/quotes/QuotesPage"), "QuotesPage");
export const QuoteDetailPage = lazyPage(
  null,
  () => import("@/pages/quotes/QuoteDetailPage"),
  "QuoteDetailPage",
);
export const ReportsPage = lazyPage(
  "/reports",
  () => import("@/pages/reports/ReportsPage"),
  "ReportsPage",
);
export const CustomersPage = lazyPage(
  "/customers",
  () => import("@/pages/customers/CustomersPage"),
  "CustomersPage",
);
export const CustomerLedgerPage = lazyPage(
  null,
  () => import("@/pages/customers/CustomerLedgerPage"),
  "CustomerLedgerPage",
);
export const StockPage = lazyPage("/stock", () => import("@/pages/stock/StockPage"), "StockPage");
export const StockSkuPage = lazyPage(
  null,
  () => import("@/pages/stock/StockSkuPage"),
  "StockSkuPage",
);
export const MorePage = lazyPage("/more", () => import("@/pages/settings/MorePage"), "MorePage");
export const DayClosePage = lazyPage(
  "/dibiya",
  () => import("@/pages/settings/DayClosePage"),
  "DayClosePage",
);
export const PlansPage = lazyPage("/plans", () => import("@/pages/plans/PlansPage"), "PlansPage");
export const ModulesPage = lazyPage(
  "/modules",
  () => import("@/pages/modules/ModulesPage"),
  "ModulesPage",
);

export function prefetchPath(path: string) {
  preloadPath(path);
}

export function prefetchCounter() {
  prefetchPath("/home");
  prefetchPath("/bills");
  prefetchPath("/stock");
  prefetchPath("/customers");
  prefetchPath("/more");
  prefetchPath("/invoice/new");
  prefetchPath("/voice");
  prefetchPath("/reports");
  warmStock();
}

/** Stock list for the next visit. Shell paints from this, then refreshes. */
export function warmStock() {
  try {
    if (sessionStorage.getItem("bk:stock")) return;
  } catch {
    return;
  }
  void import("@/api/client").then(({ api }) =>
    Promise.all([api.stock(), api.godowns()])
      .then(([rows, godowns]) => {
        try {
          const raw = JSON.stringify({ data: { rows, godowns } });
          if (raw.length > 180_000) return;
          sessionStorage.setItem("bk:stock", raw);
        } catch {
          /* private mode — the stock page still loads from the network */
        }
      })
      .catch(() => {}),
  );
}
