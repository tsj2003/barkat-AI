import { describe, expect, it } from "vitest";
import { initialVoice, reduceVoice } from "./fsm";

describe("voice fsm", () => {
  it("never jumps to SUCCESS without stamp confirm", () => {
    let ctx = initialVoice();
    ctx = reduceVoice(ctx, { type: "START" });
    expect(ctx.state).toBe("LISTENING");
    ctx = reduceVoice(ctx, { type: "HEARD", transcript: "Ramesh ko switch" });
    expect(ctx.state).toBe("EDITING");
    ctx = reduceVoice(ctx, { type: "UNDERSTAND" });
    expect(ctx.state).toBe("UNDERSTANDING");
    ctx = reduceVoice(ctx, { type: "UNDERSTOOD", draftId: 1 });
    expect(ctx.state).toBe("CONFIRMATION");
    expect(ctx.state).not.toBe("SUCCESS");
    ctx = reduceVoice(ctx, { type: "STAMP" });
    expect(ctx.state).toBe("STAMPING");
    ctx = reduceVoice(ctx, { type: "SUCCESS" });
    expect(ctx.state).toBe("SUCCESS");
  });

  it("munim queries land on ANSWER not SUCCESS", () => {
    let ctx = initialVoice();
    ctx = reduceVoice(ctx, { type: "HEARD", transcript: "Ram ka hisaab" });
    ctx = reduceVoice(ctx, { type: "UNDERSTAND" });
    ctx = reduceVoice(ctx, { type: "ANSWERED", answer: "Ram: hisaab saaf" });
    expect(ctx.state).toBe("ANSWER");
    expect(ctx.state).not.toBe("SUCCESS");
    expect(ctx.answer).toContain("Ram");
  });
});
