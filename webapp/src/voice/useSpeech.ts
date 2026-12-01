import { useCallback, useEffect, useRef, useState } from "react";

type SttMode = "browser" | "local" | "sarvam";

type SpeechRecognitionLike = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((ev: {
    resultIndex: number;
    results: ArrayLike<{ 0: { transcript: string }; isFinal: boolean }>;
  }) => void) | null;
  onerror: ((ev: { error: string }) => void) | null;
  onend: (() => void) | null;
};

function getRecognition(): SpeechRecognitionLike | null {
  const w = window as unknown as {
    SpeechRecognition?: new () => SpeechRecognitionLike;
    webkitSpeechRecognition?: new () => SpeechRecognitionLike;
  };
  const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  return Ctor ? new Ctor() : null;
}

function pickMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
  return options.find((item) => MediaRecorder.isTypeSupported(item)) || "";
}

/** A line the rules can start on. Otherwise wait for the server ear. */
function readyToDraft(text: string): boolean {
  const said = text.trim();
  if (said.length >= 8) return true;
  return /\d/.test(said);
}

let confirmedMode: SttMode | null = null;

function loadSttMode(): Promise<SttMode> {
  if (confirmedMode) return Promise.resolve(confirmedMode);
  return fetch("/api/stt-mode", { credentials: "include" })
    .then(async (res) => {
      if (!res.ok) throw new Error("stt-mode");
      const data = (await res.json()) as { mode?: string };
      if (data.mode === "sarvam" || data.mode === "local") return data.mode;
      return "browser" as const;
    })
    .then((mode) => {
      confirmedMode = mode;
      return mode;
    })
    .catch(() => "browser" as const);
}

async function transcribeBlob(blob: Blob): Promise<string> {
  const res = await fetch("/api/transcribe", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": blob.type || "audio/webm" },
    body: blob,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof data?.detail === "string" ? data.detail : `Sun nahi paya (${res.status})`;
    throw new Error(detail);
  }
  const text = String(data?.text || "").trim();
  if (!text) throw new Error("Kuch suna nahi — phir se bolo");
  return text;
}

export type SpeechPhase = "idle" | "listening" | "writing";

type ListenOpts = {
  maxMs?: number;
  onInterim?: (text: string) => void;
};

function serverEar(mode: SttMode) {
  return mode === "sarvam" || mode === "local";
}

export function useSpeech() {
  const [mode, setMode] = useState<SttMode>(confirmedMode || "browser");
  const [supported, setSupported] = useState(
    typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia,
  );
  const [listening, setListening] = useState(false);
  const [phase, setPhase] = useState<SpeechPhase>("idle");
  const recRef = useRef<SpeechRecognitionLike | null>(null);
  const generation = useRef(0);
  const liveText = useRef("");
  const onFinalRef = useRef<(text: string) => void>(() => undefined);
  const onErrorRef = useRef<((msg: string) => void) | undefined>(undefined);
  const onInterimRef = useRef<((text: string) => void) | undefined>(undefined);
  const handed = useRef(false);
  const earRef = useRef<SttMode>(confirmedMode || "browser");
  const session = useRef(0);
  const awaitingEar = useRef(false);
  const warmStream = useRef<MediaStream | null>(null);
  const stopServerListen = useRef<(() => void) | null>(null);

  useEffect(() => {
    let cancelled = false;
    void loadSttMode().then((next) => {
      if (cancelled) return;
      setMode(next);
      const micOk = !!navigator.mediaDevices?.getUserMedia;
      setSupported(next === "browser" ? !!getRecognition() || micOk : micOk);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const warm = useCallback(() => {
    if (warmStream.current || !navigator.mediaDevices?.getUserMedia) return;
    void navigator.mediaDevices
      .getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      })
      .then((stream) => {
        if (warmStream.current) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        warmStream.current = stream;
      })
      .catch(() => undefined);
  }, []);

  const takeStream = useCallback(async () => {
    const ready = warmStream.current;
    warmStream.current = null;
    if (ready) return ready;
    return navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
    });
  }, []);

  const deliver = useCallback((text: string) => {
    const said = text.trim();
    if (!said || handed.current) return;
    handed.current = true;
    setPhase("idle");
    setListening(false);
    onFinalRef.current(said);
  }, []);

  const stopServer = useCallback(() => {
    stopServerListen.current?.();
    stopServerListen.current = null;
  }, []);

  const listenServer = useCallback(
    async (maxMs: number) => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setPhase("idle");
        return;
      }
      const gen = generation.current;
      setPhase("listening");
      setListening(true);
      try {
        const stream = await takeStream();
        if (gen !== generation.current || handed.current) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        const mime = pickMime();
        if (!mime || typeof MediaRecorder === "undefined") {
          stream.getTracks().forEach((track) => track.stop());
          setListening(false);
          setPhase("idle");
          return;
        }
        const recorder = new MediaRecorder(stream, { mimeType: mime });
        const parts: Blob[] = [];
        recorder.ondataavailable = (ev) => {
          if (ev.data.size) parts.push(ev.data);
        };
        let finished = false;
        const finish = async () => {
          if (finished) return;
          finished = true;
          stopServerListen.current = null;
          stream.getTracks().forEach((track) => track.stop());
          if (handed.current) {
            setListening(false);
            setPhase("idle");
            return;
          }
          setListening(false);
          setPhase("writing");
          const blob = new Blob(parts, { type: recorder.mimeType || mime });
          if (blob.size < 700) {
            setPhase("idle");
            if (!handed.current) onErrorRef.current?.("Awaaz nahi mili — phir se bolo");
            return;
          }
          try {
            const text = await transcribeBlob(blob);
            deliver(text);
          } catch (e) {
            setPhase("idle");
            setListening(false);
            onErrorRef.current?.(e instanceof Error ? e.message : "Sun nahi paya");
          }
        };
        recorder.onstop = () => {
          void finish();
        };
        stopServerListen.current = () => {
          if (recorder.state !== "inactive") recorder.stop();
          else void finish();
        };
        recorder.start(200);
        window.setTimeout(() => {
          if (gen === generation.current && stopServerListen.current) {
            stopServerListen.current();
          }
        }, maxMs);
      } catch {
        if (gen !== generation.current) return;
        setListening(false);
        setPhase("idle");
      }
    },
    [deliver, takeStream],
  );

  const listenBrowser = useCallback((maxMs: number) => {
    const rec = getRecognition();
    if (!rec) {
      void listenServer(maxMs);
      return;
    }
    recRef.current = rec;
    rec.lang = "hi-IN";
    rec.interimResults = true;
    rec.continuous = true;
    rec.onresult = (ev) => {
      let said = "";
      for (let i = 0; i < ev.results.length; i++) {
        said += `${ev.results[i]?.[0]?.transcript || ""} `;
      }
      liveText.current = said.trim();
      onInterimRef.current?.(liveText.current);
    };
    rec.onerror = (ev) => {
      const err = ev.error || "";
      if (err === "not-allowed" || err === "service-not-allowed") {
        setListening(false);
        setPhase("idle");
        return;
      }
      void listenServer(maxMs);
    };
    rec.onend = () => {
      if (handed.current) return;
      if (liveText.current && readyToDraft(liveText.current)) {
        deliver(liveText.current);
        return;
      }
      setListening(false);
      setPhase((current) => (current === "writing" ? current : "idle"));
    };
    setPhase("listening");
    setListening(true);
    try {
      rec.start();
    } catch {
      setListening(false);
      void listenServer(maxMs);
      return;
    }
    window.setTimeout(() => {
      if (handed.current) return;
      try {
        rec.stop();
      } catch {
        /* already stopped */
      }
    }, maxMs);
  }, [deliver, listenServer]);

  const beginServer = useCallback(
    (maxMs: number) => {
      const ear = getRecognition();
      if (ear) {
        recRef.current = ear;
        ear.lang = "hi-IN";
        ear.interimResults = true;
        ear.continuous = true;
        ear.onresult = (ev) => {
          let said = "";
          for (let i = 0; i < ev.results.length; i++) {
            said += `${ev.results[i]?.[0]?.transcript || ""} `;
          }
          const line = said.trim();
          liveText.current = line;
          onInterimRef.current?.(line);
        };
        ear.onerror = () => undefined;
        ear.onend = () => undefined;
        try {
          ear.start();
        } catch {
          /* the recording still goes to Sarvam */
        }
      }
      void listenServer(maxMs);
    },
    [listenServer],
  );

  const listen = useCallback(
    (onFinal: (text: string) => void, onError?: (msg: string) => void, opts?: ListenOpts) => {
      const maxMs = opts?.maxMs ?? 8000;
      const id = ++session.current;
      awaitingEar.current = true;
      handed.current = false;
      liveText.current = "";
      onFinalRef.current = (text) => {
        try {
          onFinal(text);
        } catch (e) {
          onError?.(e instanceof Error ? e.message : "Sun nahi paya");
        }
      };
      onErrorRef.current = onError;
      onInterimRef.current = opts?.onInterim;
      setPhase("listening");
      void loadSttMode().then((next) => {
        if (id !== session.current || handed.current) return;
        awaitingEar.current = false;
        earRef.current = next;
        setMode(next);
        if (serverEar(next)) {
          beginServer(maxMs);
          return;
        }
        listenBrowser(maxMs);
      });
    },
    [beginServer, listenBrowser],
  );

  const stop = useCallback(() => {
    session.current += 1;
    generation.current += 1;
    if (awaitingEar.current) {
      awaitingEar.current = false;
      setListening(false);
      setPhase("idle");
      return;
    }
    const upload = serverEar(earRef.current);
    try {
      recRef.current?.stop();
    } catch {
      /* recognition was not running */
    }
    if (upload) {
      if (stopServerListen.current) {
        stopServer();
        return;
      }
      setListening(false);
      setPhase("idle");
      onErrorRef.current?.("Awaaz nahi mili — phir se bolo");
      return;
    }
    const said = liveText.current.trim();
    if (said && readyToDraft(said)) {
      handed.current = true;
      setPhase("idle");
      setListening(false);
      onFinalRef.current(said);
      return;
    }
    if (said) deliver(said);
    else {
      setListening(false);
      setPhase((current) => (current === "writing" ? current : "idle"));
    }
  }, [deliver, stopServer]);

  return { supported, listening, phase, listen, stop, warm, mode };
}
