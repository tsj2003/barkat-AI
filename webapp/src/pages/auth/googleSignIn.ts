/** Google button lock — never treat a failed/pending providers fetch as google:false. */
export function googleSignInLocked(
  providers: { google: boolean } | null,
  busy: boolean,
): boolean {
  if (busy) return true;
  return providers?.google === false;
}

export const GOOGLE_START_PATH = "/api/auth/google/start";
