import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BarkatLogo, BrandFooter } from "@/brand";
import { setLocale as persistLocale, t, type Locale } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { api } from "@/api/client";
import {
  firebaseConfigured,
  sendFirebasePhoneOtp,
} from "@/auth/firebase";
import { GOOGLE_START_PATH, googleSignInLocked } from "@/pages/auth/googleSignIn";
import "@/styles/landing.css";

type Channel = "phone" | "email";
type Providers = {
  phone: string;
  email: string;
  google: boolean;
  firebase: boolean;
};

const LANG_OPTIONS: { id: Locale; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "en", label: "English" },
];

function GoogleMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden>
      <path
        fill="#FFC107"
        d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.3 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 8 3.1l5.7-5.7C34.2 6.1 29.4 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.6-.4-3.9z"
      />
      <path
        fill="#FF3D00"
        d="M6.3 14.7l6.6 4.8C14.7 16 19 12 24 12c3.1 0 5.8 1.2 8 3.1l5.7-5.7C34.2 6.1 29.4 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"
      />
      <path
        fill="#4CAF50"
        d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.3 35.3 26.8 36 24 36c-5.3 0-9.7-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"
      />
      <path
        fill="#1976D2"
        d="M43.6 20.1H42V20H24v8h11.3c-1.1 3.2-3.5 5.7-6.5 7.1l.1.1 6.2 5.2C36.8 41.3 44 36 44 24c0-1.3-.1-2.6-.4-3.9z"
      />
    </svg>
  );
}

function formatPhoneDisplay(digits: string): string {
  if (digits.length <= 5) return digits;
  return `${digits.slice(0, 5)} ${digits.slice(5)}`;
}

function LanguageSwitcher({
  locale,
  onChange,
}: {
  locale: Locale;
  onChange: (next: Locale) => void;
}) {
  const label =
    LANG_OPTIONS.find((o) => o.id === locale)?.label ||
    (locale === "en" ? "English" : "हिंदी");

  return (
    <label className="landing-lang">
      <span className="sr-only">{t("auth.lang")}</span>
      <span className="landing-lang-face" aria-hidden>
        {label}
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
          <path
            d="M3 4.5L6 7.5L9 4.5"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      <select
        value={locale === "en" ? "en" : "hi"}
        onChange={(e) => onChange(e.target.value as Locale)}
        aria-label={t("auth.lang")}
      >
        {LANG_OPTIONS.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function LandingPage() {
  const navigate = useNavigate();
  const { locale, setLocale: setCtxLocale } = useLocale();
  // Email OTP is the free default (no SMS cost). Phone is opt-in when configured.
  const [channel, setChannel] = useState<Channel>("email");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [providers, setProviders] = useState<Providers | null>(null);
  const [providersError, setProvidersError] = useState(false);

  const phoneOk = useMemo(() => /^[6-9]\d{9}$/.test(phone), [phone]);
  const emailOk = useMemo(
    () => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim()),
    [email],
  );

  useEffect(() => {
    const err = new URLSearchParams(window.location.search).get("auth_error");
    if (err) setError(err);
  }, []);

  useEffect(() => {
    let cancelled = false;
    api
      .authProviders()
      .then((next) => {
        if (cancelled) return;
        setProvidersError(false);
        setProviders(next);
      })
      .catch(() => {
        if (cancelled) return;
        // Do not assume google:false — that greys out a working Google button
        // when the API is briefly unreachable on 127.0.0.1.
        setProvidersError(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function changeLocale(next: Locale) {
    const normalized: Locale = next === "en" ? "en" : "hi";
    persistLocale(normalized);
    setCtxLocale(normalized);
  }

  async function continueAuth() {
    setError("");
    setBusy(true);
    try {
      if (channel === "phone") {
        if (!phoneOk) {
          throw new Error(
            locale === "en"
              ? "Enter a valid 10-digit mobile number"
              : "Valid 10-digit mobile chahiye",
          );
        }
        const mode = providers?.phone || "none";
        let debug_code: string | undefined;
        if (mode === "firebase" && firebaseConfigured()) {
          await sendFirebasePhoneOtp(`+91${phone}`);
        } else if (mode === "dev") {
          const r = await api.otpRequest({ phone });
          debug_code = r.debug_code;
        } else {
          throw new Error(
            locale === "en"
              ? "Phone OTP not configured — use free email OTP"
              : "Phone OTP configure nahi — free email OTP use karo",
          );
        }
        navigate("/auth/otp", {
          state: { channel: "phone", dest: phone, debug_code },
        });
      } else {
        if (!emailOk) {
          throw new Error(
            locale === "en" ? "Enter a valid email" : "Valid email chahiye",
          );
        }
        const emailMode = providers?.email || "none";
        if (emailMode === "none") {
          throw new Error(
            locale === "en"
              ? "Email OTP not configured (set SMTP or APP_ENV=development)"
              : "Email OTP configure nahi (SMTP ya APP_ENV=development)",
          );
        }
        const r = await api.emailOtpRequest({ email: email.trim() });
        navigate("/auth/otp", {
          state: {
            channel: "email",
            dest: email.trim(),
            debug_code: r.debug_code,
          },
        });
      }
    } catch (e) {
      const host = window.location.hostname;
      let msg = e instanceof Error ? e.message : "OTP nahi bhej paye";
      if (
        typeof msg === "string" &&
        (msg.includes("captcha-check-failed") ||
          msg.includes("Hostname match") ||
          msg.includes("invalid-app-credential"))
      ) {
        msg =
          locale === "en"
            ? `Firebase blocked this host (“${host}”). Open http://127.0.0.1:5180/ and add 127.0.0.1 under Authentication → Settings → Authorized domains.`
            : `Firebase is host (“${host}”) ko block kar raha hai. http://127.0.0.1:5180/ kholo aur Authentication → Settings → Authorized domains me 127.0.0.1 add karo.`;
      }
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  const canSubmit = channel === "phone" ? phoneOk : emailOk;
  const emailReady = (providers?.email || "none") !== "none";
  const phoneReady = (providers?.phone || "none") !== "none";
  const googleOff = providers?.google === false;
  const googleLocked = googleSignInLocked(providers, busy);
  const googleLabelLang = locale === "hi" ? "hi" : "en";

  const authFields = (
    <>
      <p className="landing-channel-hint">
        {channel === "email" ? t("auth.emailHint") : t("auth.mobileHint")}
      </p>

      {channel === "phone" ? (
        <label className="landing-phone-field">
          <span className="cc">+91</span>
          <span className="sep" />
          <input
            inputMode="numeric"
            autoComplete="tel-national"
            maxLength={11}
            placeholder={t("auth.phonePlaceholder")}
            aria-label={t("auth.mobile")}
            value={formatPhoneDisplay(phone)}
            onChange={(e) =>
              setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))
            }
          />
        </label>
      ) : (
        <input
          className="landing-email-field"
          type="email"
          autoComplete="email"
          placeholder={t("auth.emailPlaceholder")}
          aria-label={t("auth.email")}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
      )}

      {error ? <p className="landing-error">{error}</p> : null}

      <button
        type="button"
        className="landing-primary-btn"
        disabled={
          busy ||
          !canSubmit ||
          (channel === "email" ? !emailReady : !phoneReady)
        }
        onClick={() => void continueAuth()}
      >
        {t("auth.continue")}
      </button>

      <div className="landing-or" aria-hidden>
        <span />
        {t("auth.or")}
        <span />
      </div>

      <button
        type="button"
        className="landing-google-btn"
        disabled={googleLocked}
        aria-label="Continue with Google"
        title={t("auth.google")}
        translate="no"
        onClick={() => {
          if (googleOff) {
            setError(t("auth.googleMissing"));
            return;
          }
          window.location.assign(GOOGLE_START_PATH);
        }}
      >
        <GoogleMark />
        <span lang={googleLabelLang} translate="no">
          {t("auth.google")}
        </span>
      </button>
      {googleOff ? (
        <p className="landing-google-reason">{t("auth.googleMissing")}</p>
      ) : providersError && !providers?.google ? (
        <p className="landing-google-reason">{t("auth.googleUnreachable")}</p>
      ) : null}

      <button
        type="button"
        className="landing-email-toggle"
        onClick={() => {
          setChannel((c) => (c === "phone" ? "email" : "phone"));
          setError("");
        }}
      >
        {channel === "email" ? t("auth.useMobile") : t("auth.useEmail")}
      </button>
    </>
  );

  return (
    <>
      {/* Mobile-first cream screen (mockup) */}
      <div className="landing-mobile">
        <LanguageSwitcher locale={locale} onChange={changeLocale} />
        <div className="landing-mobile-inner">
          <BarkatLogo variant="stacked" />
          <h1 className="landing-hero-title">{t("auth.heroTitle")}</h1>
          <div className="landing-mobile-form" role="form">
            {authFields}
          </div>
          <Link className="landing-plans" to="/plans">{t("plans.see")}</Link>
          <BrandFooter className="landing-brand-foot" />
        </div>
      </div>

      {/* Desktop: full-bleed image + compact card */}
      <div className="landing-stage">
        <img
          className="landing-bg"
          src="/login-bg.jpg"
          alt=""
          decoding="async"
          fetchPriority="high"
        />
        <LanguageSwitcher locale={locale} onChange={changeLocale} />
        <div className="landing-card-wrap">
          <div className="landing-signup-card" role="form" aria-label={t("auth.letsStart")}>
            <header>
              <BarkatLogo />
              <h1>{t("auth.letsStart")}</h1>
            </header>
            {authFields}
            <div className="landing-first">
              <p>{t("auth.firstTime")}</p>
              <Link to="/business/new">{t("auth.addBusiness")}</Link>
            </div>
            <Link className="landing-plans" to="/plans">{t("plans.see")}</Link>
            <BrandFooter />
          </div>
        </div>
      </div>
    </>
  );
}
