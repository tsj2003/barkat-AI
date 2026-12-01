import { useNavigate } from "react-router-dom";
import { ProgressIndicator } from "@/components/ProgressIndicator";
import { t } from "@/i18n";

function MicIcon() {
  return (
    <svg width="40" height="40" viewBox="0 0 24 24" fill="none" aria-hidden>
      <rect x="9" y="2" width="6" height="11" rx="3" fill="#fff" />
      <path
        d="M5 11a7 7 0 0014 0"
        stroke="#fff"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path d="M12 18v3" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export function VoiceAhaPage() {
  const navigate = useNavigate();

  return (
    <div className="ob-voice">
      <ProgressIndicator
        step={4}
        total={4}
        onBack={() => navigate("/business/details")}
        backLabel={t("common.back")}
      />

      <div className="ob-voice-main">
        <h1 className="ob-hello">{t("onboarding.voiceTitle")}</h1>
        <p className="ob-hint">{t("onboarding.voiceHint")}</p>

        <div className="ob-mic-wrap">
          <span className="ob-mic-ring" aria-hidden />
          <span className="ob-mic-ring r2" aria-hidden />
          <button
            type="button"
            className="ob-mic"
            aria-label={t("voice.idle")}
            onClick={() => navigate("/voice")}
          >
            <MicIcon />
          </button>
        </div>
      </div>

      <div>
        <p className="ob-voice-quote">“{t("onboarding.voiceExample")}”</p>
        <button
          type="button"
          className="ob-skip"
          onClick={() => navigate("/home")}
        >
          {t("common.next")}
        </button>
      </div>
    </div>
  );
}
