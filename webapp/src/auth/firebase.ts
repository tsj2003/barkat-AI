/**
 * Firebase Auth client — phone SMS OTP.
 * Configure via VITE_FIREBASE_*. If missing, UI shows honest unavailable state.
 */
import { initializeApp, type FirebaseApp, getApps } from "firebase/app";
import {
  getAuth,
  RecaptchaVerifier,
  signInWithPhoneNumber,
  type Auth,
  type ConfirmationResult,
} from "firebase/auth";

export type FirebasePublicConfig = {
  apiKey: string;
  authDomain: string;
  projectId: string;
  appId: string;
  messagingSenderId?: string;
};

let app: FirebaseApp | null = null;
let auth: Auth | null = null;
let confirmation: ConfirmationResult | null = null;
let verifier: RecaptchaVerifier | null = null;
let containerId = "recaptcha-container";

export function firebaseConfigured(): boolean {
  return Boolean(
    import.meta.env.VITE_FIREBASE_API_KEY &&
      import.meta.env.VITE_FIREBASE_AUTH_DOMAIN &&
      import.meta.env.VITE_FIREBASE_PROJECT_ID &&
      import.meta.env.VITE_FIREBASE_APP_ID,
  );
}

export function getFirebaseConfig(): FirebasePublicConfig | null {
  if (!firebaseConfigured()) return null;
  return {
    apiKey: import.meta.env.VITE_FIREBASE_API_KEY!,
    authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN!,
    projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID!,
    appId: import.meta.env.VITE_FIREBASE_APP_ID!,
    messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID,
  };
}

function ensureAuth(): Auth {
  const cfg = getFirebaseConfig();
  if (!cfg) {
    throw new Error("Firebase configure nahi hai — VITE_FIREBASE_* set karo");
  }
  if (!app) {
    app = getApps().length ? getApps()[0]! : initializeApp(cfg);
    auth = getAuth(app);
  }
  return auth!;
}

function destroyVerifier() {
  if (verifier) {
    try {
      verifier.clear();
    } catch {
      /* ignore */
    }
    verifier = null;
  }
  const el = document.getElementById(containerId);
  if (el) el.innerHTML = "";
}

/** Fresh DOM node so Firebase never double-renders reCAPTCHA on the same element. */
function ensureRecaptchaHost(): string {
  destroyVerifier();
  let host = document.getElementById("recaptcha-host");
  if (!host) {
    host = document.createElement("div");
    host.id = "recaptcha-host";
    host.style.display = "none";
    document.body.appendChild(host);
  }
  host.innerHTML = "";
  containerId = `recaptcha-container-${Date.now()}`;
  const box = document.createElement("div");
  box.id = containerId;
  host.appendChild(box);
  return containerId;
}

export function clearPhoneConfirmation() {
  confirmation = null;
}

export async function sendFirebasePhoneOtp(e164Phone: string): Promise<void> {
  const a = ensureAuth();
  const id = ensureRecaptchaHost();
  verifier = new RecaptchaVerifier(a, id, { size: "invisible" });
  try {
    confirmation = await signInWithPhoneNumber(a, e164Phone, verifier);
  } catch (err) {
    destroyVerifier();
    throw err;
  }
}

export async function confirmFirebasePhoneOtp(code: string): Promise<string> {
  if (!confirmation) {
    throw new Error("pehle OTP maango");
  }
  const cred = await confirmation.confirm(code.trim());
  const token = await cred.user.getIdToken();
  clearPhoneConfirmation();
  destroyVerifier();
  return token;
}
