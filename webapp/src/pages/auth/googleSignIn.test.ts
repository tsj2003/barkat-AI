import { describe, expect, it } from "vitest";
import { GOOGLE_START_PATH, googleSignInLocked } from "./googleSignIn";

describe("google sign-in button lock", () => {
  it("stays clickable while providers are loading", () => {
    expect(googleSignInLocked(null, false)).toBe(false);
  });

  it("stays clickable when google is true", () => {
    expect(googleSignInLocked({ google: true }, false)).toBe(false);
  });

  it("locks only after the API says google is false", () => {
    expect(googleSignInLocked({ google: false }, false)).toBe(true);
  });

  it("locks while a request is in flight", () => {
    expect(googleSignInLocked({ google: true }, true)).toBe(true);
  });

  it("starts OAuth on the server, not a frontend secret", () => {
    expect(GOOGLE_START_PATH).toBe("/api/auth/google/start");
  });
});
