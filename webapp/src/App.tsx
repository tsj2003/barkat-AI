import { BrowserRouter } from "react-router-dom";
import { useEffect } from "react";
import { AuthProvider } from "@/auth/AuthContext";
import { brandWordmark } from "@/config/brand";
import { initLocale } from "@/i18n";
import { LocaleProvider, useLocale } from "@/i18n/LocaleContext";
import { AppRoutes } from "@/routes";
import "@/styles/global.css";
import "@/styles/otp.css";

initLocale();

function DocumentTitle() {
  const { locale } = useLocale();
  useEffect(() => {
    document.title = brandWordmark(locale);
  }, [locale]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <LocaleProvider>
        <DocumentTitle />
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </LocaleProvider>
    </BrowserRouter>
  );
}
