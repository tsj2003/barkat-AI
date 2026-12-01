/** Small thinking mark shown while Barkat is listening or writing a line down. */
export function ThinkingMark({ onVoice = false }: { onVoice?: boolean }) {
  return (
    <span className={`think-mark${onVoice ? " on-voice" : ""}`} aria-hidden>
      <span />
      <span />
      <span />
      <span />
    </span>
  );
}
