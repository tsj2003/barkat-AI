import { IconMic } from "@/components/icons";
import { ThinkingMark } from "@/components/ThinkingMark";
import type { SpeechPhase } from "@/voice/useSpeech";

export function SpeakButton({
  phase,
  size = 112,
  label,
  onClick,
  onWarm,
}: {
  phase: SpeechPhase;
  size?: number;
  label: string;
  onClick: () => void;
  onWarm?: () => void;
}) {
  const live = phase === "listening";
  return (
    <button
      type="button"
      className={`speak-hit is-${phase}`}
      aria-pressed={live}
      aria-label={label}
      disabled={phase === "writing"}
      onPointerDown={onWarm}
      onClick={onClick}
    >
      <span className="speak-orb" style={{ width: size, height: size }}>
        <span className="speak-ring" aria-hidden />
        <span className="speak-ring r2" aria-hidden />
        <span className="speak-glyph" aria-hidden>
          {phase === "writing" ? (
            <ThinkingMark onVoice />
          ) : (
            <>
              <IconMic size={Math.round(size * 0.34)} />
              <span className="speak-stop" />
            </>
          )}
        </span>
      </span>
    </button>
  );
}
