/** Voice interaction FSM — success only after server confirms stamp. */
export type VoiceState =
  | "IDLE"
  | "LISTENING"
  | "TRANSCRIBING"
  | "EDITING"
  | "UNDERSTANDING"
  | "CONFIRMATION"
  | "STAMPING"
  | "SUCCESS"
  | "ANSWER"
  | "ERROR";

export type VoiceContext = {
  state: VoiceState;
  transcript: string;
  error?: string;
  draftId?: number;
  answer?: string;
};

export function initialVoice(): VoiceContext {
  return { state: "IDLE", transcript: "" };
}

export function reduceVoice(
  ctx: VoiceContext,
  event:
    | { type: "START" }
    | { type: "HEARD"; transcript: string }
    | { type: "EDIT"; transcript: string }
    | { type: "UNDERSTAND" }
    | { type: "UNDERSTOOD"; draftId: number }
    | { type: "ANSWERED"; answer: string }
    | { type: "STAMP" }
    | { type: "SUCCESS" }
    | { type: "FAIL"; error: string }
    | { type: "RESET" },
): VoiceContext {
  switch (event.type) {
    case "START":
      return { ...ctx, state: "LISTENING", error: undefined };
    case "HEARD":
      return {
        ...ctx,
        transcript: event.transcript,
        state: "EDITING",
        error: undefined,
      };
    case "EDIT":
      return { ...ctx, transcript: event.transcript, state: "EDITING" };
    case "UNDERSTAND":
      return { ...ctx, state: "UNDERSTANDING", error: undefined };
    case "UNDERSTOOD":
      return { ...ctx, state: "CONFIRMATION", draftId: event.draftId };
    case "ANSWERED":
      return { ...ctx, state: "ANSWER", answer: event.answer };
    case "STAMP":
      return { ...ctx, state: "STAMPING" };
    case "SUCCESS":
      return { ...ctx, state: "SUCCESS" };
    case "FAIL":
      return { ...ctx, state: "ERROR", error: event.error };
    case "RESET":
      return initialVoice();
    default:
      return ctx;
  }
}

export function statusLabel(state: VoiceState): string {
  switch (state) {
    case "LISTENING":
      return "voice.listening";
    case "TRANSCRIBING":
      return "voice.transcribing";
    case "UNDERSTANDING":
    case "STAMPING":
      return "voice.understanding";
    case "SUCCESS":
      return "voice.success";
    case "ANSWER":
      return "voice.answerTitle";
    case "ERROR":
      return "voice.error";
    default:
      return "voice.idle";
  }
}
