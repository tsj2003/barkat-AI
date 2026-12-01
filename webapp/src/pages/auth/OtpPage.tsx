import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { OtpBoxes } from "@/components/OtpBoxes";
import { BarkatLogo } from "@/brand";
import { api } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { setLocale as persistLocale, t, type Locale } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import {
  confirmFirebasePhoneOtp,
  firebaseConfigured,
  sendFirebasePhoneOtp,
} from "@/auth/firebase";
import "@/styles/otp.css";

type LocState = {
  channel?: "phone" | "email";
  dest?: string;
  debug_code?: string;
};

const LANG_OPTIONS: { id: Locale; label: string }[] = [
  { id: "hi", label: "हिंदी" },
  { id: "en", label: "English" },
];

function formatDest(channel: string, dest: string): string {
  if (channel === "phone" && /^\d{10}$/.test(dest)) {
    return `+91 ${dest.slice(0, 5)} ${dest.slice(5)}`;
  }
  return dest;
}

function formatCooldown(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function ShieldIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3z"
        fill="currentColor"
      />
      <path
        d="M9.5 12.2l1.8 1.8 3.7-3.8"
        stroke="#fff"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function OtpPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { setMe, refresh } = useAuth();
  const { locale, setLocale: setCtxLocale } = useLocale();
  const state = (location.state || {}) as LocState;
  const channel = state.channel || "phone";
  const dest = state.dest || "";

  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [info, setInfo] = useState(
    state.debug_code ? `Dev OTP: ${state.debug_code}` : "",
  );
  const [cooldown, setCooldown] = useState(30);

  useEffect(() => {
    if (!dest) navigate("/", { replace: true });
  }, [dest, navigate]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const tmr = setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => clearTimeout(tmr);
  }, [cooldown]);

  function changeLocale(next: Locale) {
    const normalized: Locale = next === "en" ? "en" : "hi";
    persistLocale(normalized);
    setCtxLocale(normalized);
  }

  async function verify() {
    if (otp.length < 6) return;
    setBusy(true);
    setError("");
    try {
      let me;
      if (channel === "phone") {
        const providers = await api.authProviders().catch(() => null);
        if (providers?.phone === "firebase" && firebaseConfigured()) {
          const idToken = await confirmFirebasePhoneOtp(otp);
          me = await api.firebaseAuth({ id_token: idToken });
        } else {
          me = await api.otpVerify({ phone: dest, code: otp });
        }
      } else {
        me = await api.emailOtpVerify({ email: dest, code: otp });
      }
      setMe(me);
      await refresh();
      if (me.needs_onboarding || !me.active_business_id) {
        navigate("/business/new", { replace: true });
      } else {
        navigate("/home", { replace: true });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "OTP galat");
      setOtp("");
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    if (cooldown > 0) return;
    setError("");
    try {
      if (channel === "phone") {
        const providers = await api.authProviders().catch(() => null);
        if (providers?.phone === "firebase" && firebaseConfigured()) {
          await sendFirebasePhoneOtp(`+91${dest}`);
          setInfo("");
        } else {
          const r = await api.otpRequest({ phone: dest });
          setInfo(r.debug_code ? `Dev OTP: ${r.debug_code}` : t("auth.otpSent"));
        }
      } else {
        const r = await api.emailOtpRequest({ email: dest });
        setInfo(r.debug_code ? `Dev OTP: ${r.debug_code}` : t("auth.otpSent"));
      }
      setCooldown(30);
      setOtp("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Resend fail");
    }
  }

  useEffect(() => {
    if (otp.length === 6) void verify();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [otp]);

  const displayDest = formatDest(channel, dest);
  const langLabel =
    LANG_OPTIONS.find((o) => o.id === locale)?.label ||
    (locale === "en" ? "English" : "हिंदी");

  return (
    <div className="otp-page">
      <div className="otp-top">
        <button
          type="button"
          className="otp-back"
          onClick={() => navigate("/")}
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

        <BarkatLogo compact />

        <label className="otp-lang">
          <span className="sr-only">{t("auth.lang")}</span>
          <span className="otp-lang-face" aria-hidden>
            {langLabel}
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
            value={locale}
            onChange={(e) => changeLocale(e.target.value as Locale)}
            aria-label={t("auth.lang")}
          >
            {LANG_OPTIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="otp-main">
        <h1 className="otp-title">{t("auth.otpTitle")}</h1>
        <p className="otp-sub">{t("auth.otpSentTo", { dest: displayDest })}</p>

        <OtpBoxes value={otp} onChange={setOtp} disabled={busy} />

        {info ? <p className="otp-dev">{info}</p> : null}
        {error ? <p className="otp-error">{error}</p> : null}

        <button
          type="button"
          className="otp-resend"
          disabled={cooldown > 0}
          onClick={() => void resend()}
        >
          {cooldown > 0
            ? t("auth.otpResendIn", { time: formatCooldown(cooldown) })
            : t("auth.otpResend")}
        </button>
      </div>

      <div className="otp-secure">
        <span className="otp-secure-icon">
          <ShieldIcon />
        </span>
        <div>
          <strong>{t("auth.secureLogin")}</strong>
          <p>{t("auth.secureLoginHint")}</p>
        </div>
      </div>
    </div>
  );
}
