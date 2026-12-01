import { useEffect, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { api } from "@/api/client";
import { ProgressIndicator } from "@/components/ProgressIndicator";
import {
  OnboardingLangSwitcher,
  useOnboardingLocale,
} from "@/components/OnboardingLangSwitcher";
import { STATE_OPTIONS, stateFromGstin } from "@/lib/states";
import { t } from "@/i18n";
import { pendingBusinessCreate } from "@/pages/onboarding/continueGate";
import "@/styles/onboarding.css";

const NAME_KEY = "onboarding_business_name";

type Form = {
  legal_name: string;
  address1: string;
  address2: string;
  city: string;
  pincode: string;
  phone: string;
  email: string;
  gstin: string;
  state_code: string;
  upi_id: string;
  bank_account_name: string;
  bank_name: string;
  bank_account_no: string;
  bank_account_type: "ca" | "cc" | "sb" | "";
  bank_ifsc: string;
};

function mapAccountType(raw?: string): Form["bank_account_type"] {
  const t = (raw || "").trim().toLowerCase().replace(/[.\s_/]/g, "");
  if (t === "ca" || t === "current") return "ca";
  if (t === "cc" || t === "cashcredit") return "cc";
  if (t === "sb" || t === "sba" || t === "savings" || t === "saving") return "sb";
  return "";
}

const empty: Form = {
  legal_name: "",
  address1: "",
  address2: "",
  city: "",
  pincode: "",
  phone: "",
  email: "",
  gstin: "",
  state_code: "23",
  upi_id: "",
  bank_account_name: "",
  bank_name: "",
  bank_account_no: "",
  bank_account_type: "",
  bank_ifsc: "",
};

export function ShopDetailsPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const inOnboarding = location.pathname.startsWith("/business/");
  const { locale, changeLocale } = useOnboardingLocale();
  const [form, setForm] = useState<Form>(() => ({
    ...empty,
    legal_name: sessionStorage.getItem(NAME_KEY) || "",
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const dirty = useRef(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        await pendingBusinessCreate();
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Business create fail");
        }
      }
      if (cancelled) return;
      try {
        const shop = await api.getShop();
        if (cancelled || dirty.current) return;
        setForm({
          legal_name:
            shop.legal_name ||
            sessionStorage.getItem(NAME_KEY) ||
            "",
          address1: shop.address1 || "",
          address2: shop.address2 || "",
          city: shop.city || "",
          pincode: shop.pincode || "",
          phone: shop.phone || "",
          email: shop.email || "",
          gstin: shop.gstin || "",
          state_code: shop.state_code || "23",
          upi_id: shop.upi_id || "",
          bank_account_name: shop.bank_account_name || "",
          bank_name: shop.bank_name || "",
          bank_account_no: shop.bank_account_no || "",
          bank_account_type: mapAccountType(shop.bank_account_type),
          bank_ifsc: shop.bank_ifsc || "",
        });
      } catch {
        /* The name from the previous step stays on screen. */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  function patch<K extends keyof Form>(key: K, value: Form[K]) {
    dirty.current = true;
    setForm((f) => {
      const next = { ...f, [key]: value };
      if (key === "gstin") {
        const sc = stateFromGstin(String(value));
        if (sc) next.state_code = sc;
      }
      return next;
    });
  }

  async function save(andContinue: boolean) {
    const legal = form.legal_name.trim();
    if (legal.length < 2) {
      setError(
        locale === "en"
          ? "Business name is required"
          : "कारोबार का नाम जरूरी है",
      );
      return;
    }
    setBusy(true);
    setError("");
    try {
      await pendingBusinessCreate();
      await api.updateShop({
        legal_name: legal,
        address1: form.address1.trim(),
        address2: form.address2.trim(),
        city: form.city.trim(),
        pincode: form.pincode.trim(),
        phone: form.phone.trim(),
        email: form.email.trim(),
        gstin: form.gstin.trim().toUpperCase(),
        state_code: form.state_code || "07",
        upi_id: form.upi_id.trim(),
        bank_account_name: form.bank_account_name.trim(),
        bank_name: form.bank_name.trim(),
        bank_account_no: form.bank_account_no.trim(),
        bank_account_type: form.bank_account_type,
        bank_ifsc: form.bank_ifsc.trim().toUpperCase(),
      });
      sessionStorage.setItem(NAME_KEY, legal);
      if (andContinue) {
        navigate(inOnboarding ? "/onboarding/voice" : "/more");
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save fail");
    } finally {
      setBusy(false);
    }
  }

  const shell = inOnboarding ? "ob-page ob-page-shop" : "shop-edit-page";

  return (
    <div className={shell}>
      {inOnboarding ? (
        <ProgressIndicator
          step={3}
          total={4}
          onBack={() => navigate("/business/type")}
          backLabel={t("common.back")}
          end={
            <OnboardingLangSwitcher locale={locale} onChange={changeLocale} />
          }
        />
      ) : (
        <div className="ob-progress">
          <button
            type="button"
            className="ob-back"
            onClick={() => navigate("/more")}
            aria-label={t("common.back")}
          >
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
              <path
                d="M15 18l-6-6 6-6"
                stroke="currentColor"
                strokeWidth="2.2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
          <h1 className="shop-edit-title">{t("shop.title")}</h1>
          <OnboardingLangSwitcher locale={locale} onChange={changeLocale} />
        </div>
      )}

      <div className="ob-body shop-form-body">
        {inOnboarding ? (
          <>
            <h1 className="ob-ask ob-ask-left">{t("shop.title")}</h1>
            <p className="ob-hint">{t("shop.hint")}</p>
          </>
        ) : null}

        <div className="shop-fields">
            <label className="shop-field">
              <span>{t("shop.legalName")}</span>
              <input
                className="ob-input"
                value={form.legal_name}
                onChange={(e) => patch("legal_name", e.target.value)}
                autoComplete="organization"
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.address1")}</span>
              <input
                className="ob-input"
                value={form.address1}
                onChange={(e) => patch("address1", e.target.value)}
                placeholder={t("shop.address1Ph")}
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.address2")}</span>
              <input
                className="ob-input"
                value={form.address2}
                onChange={(e) => patch("address2", e.target.value)}
                placeholder={t("shop.address2Ph")}
              />
            </label>
            <div className="shop-row-2">
              <label className="shop-field">
                <span>{t("shop.city")}</span>
                <input
                  className="ob-input"
                  value={form.city}
                  onChange={(e) => patch("city", e.target.value)}
                />
              </label>
              <label className="shop-field">
                <span>{t("shop.pincode")}</span>
                <input
                  className="ob-input"
                  inputMode="numeric"
                  maxLength={6}
                  value={form.pincode}
                  onChange={(e) =>
                    patch("pincode", e.target.value.replace(/\D/g, "").slice(0, 6))
                  }
                />
              </label>
            </div>
            <label className="shop-field">
              <span>{t("shop.phone")}</span>
              <input
                className="ob-input"
                inputMode="tel"
                value={form.phone}
                onChange={(e) => patch("phone", e.target.value)}
                placeholder="98765 43210"
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.email")}</span>
              <input
                className="ob-input"
                type="email"
                value={form.email}
                onChange={(e) => patch("email", e.target.value)}
                placeholder="you@business.in"
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.gstin")}</span>
              <input
                className="ob-input"
                value={form.gstin}
                onChange={(e) =>
                  patch("gstin", e.target.value.toUpperCase().slice(0, 15))
                }
                placeholder="22AAAAA0000A1Z5"
                autoCapitalize="characters"
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.state")}</span>
              <select
                className="ob-input"
                value={form.state_code}
                onChange={(e) => patch("state_code", e.target.value)}
              >
                {STATE_OPTIONS.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>

            <p className="shop-section">{t("shop.optionalPay")}</p>
            <label className="shop-field">
              <span>{t("shop.upi")}</span>
              <input
                className="ob-input"
                value={form.upi_id}
                onChange={(e) => patch("upi_id", e.target.value)}
                placeholder={t("shop.upiPh")}
                autoCapitalize="none"
              />
              <span className="shop-field-hint">{t("shop.upiHint")}</span>
            </label>
            {form.upi_id.includes("@") ? (
              <div className="shop-upi-preview">
                <img
                  src={`/api/shop/upi-qr.png?pa=${encodeURIComponent(form.upi_id.trim())}&pn=${encodeURIComponent(form.legal_name.trim() || "Shop")}`}
                  alt="UPI QR"
                  width={140}
                  height={140}
                />
                <p>{t("shop.upiPreview")}</p>
              </div>
            ) : null}
            <label className="shop-field">
              <span>{t("shop.bankAccountName")}</span>
              <input
                className="ob-input"
                value={form.bank_account_name}
                onChange={(e) => patch("bank_account_name", e.target.value)}
                placeholder={t("shop.bankAccountNamePh")}
              />
            </label>
            <label className="shop-field">
              <span>{t("shop.bankName")}</span>
              <input
                className="ob-input"
                value={form.bank_name}
                onChange={(e) => patch("bank_name", e.target.value)}
                placeholder={t("shop.bankNamePh")}
              />
            </label>
            <div className="shop-row-2">
              <label className="shop-field">
                <span>{t("shop.bankAccountNo")}</span>
                <input
                  className="ob-input"
                  value={form.bank_account_no}
                  onChange={(e) => patch("bank_account_no", e.target.value)}
                  placeholder={t("shop.bankAccountNoPh")}
                  inputMode="numeric"
                />
                <div className="shop-ac-type" role="group" aria-label={t("shop.bankAccountType")}>
                  {(
                    [
                      ["ca", "shop.bankCA"],
                      ["cc", "shop.bankCC"],
                      ["sb", "shop.bankSB"],
                    ] as const
                  ).map(([code, key]) => (
                    <button
                      key={code}
                      type="button"
                      className={form.bank_account_type === code ? "active" : undefined}
                      onClick={() =>
                        patch(
                          "bank_account_type",
                          form.bank_account_type === code ? "" : code,
                        )
                      }
                    >
                      {t(key)}
                    </button>
                  ))}
                </div>
              </label>
              <label className="shop-field">
                <span>{t("shop.bankIfsc")}</span>
                <input
                  className="ob-input"
                  value={form.bank_ifsc}
                  onChange={(e) =>
                    patch("bank_ifsc", e.target.value.toUpperCase().slice(0, 11))
                  }
                  placeholder={t("shop.bankIfscPh")}
                  autoCapitalize="characters"
                />
              </label>
            </div>
          </div>
        {error ? <p className="ob-error">{error}</p> : null}
      </div>

      <div className="shop-actions">
        <button
          type="button"
          className="ob-cta"
          disabled={busy || form.legal_name.trim().length < 2}
          onClick={() => void save(true)}
        >
          {inOnboarding ? t("common.next") : t("shop.save")}
        </button>
        {inOnboarding ? (
          <button
            type="button"
            className="ob-skip"
            disabled={busy}
            onClick={() => navigate("/onboarding/voice")}
          >
            {t("shop.skip")}
          </button>
        ) : null}
      </div>
    </div>
  );
}
