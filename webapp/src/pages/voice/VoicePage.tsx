import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { DraftOut } from "@/api/types";
import { BrandMark } from "@/components/BrandMark";
import { SpeakButton } from "@/components/SpeakButton";
import { ThinkingMark } from "@/components/ThinkingMark";
import { IconBell, IconBack } from "@/components/icons";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import { enqueue } from "@/offline/queue";
import { initialVoice, reduceVoice, type VoiceContext } from "@/voice/fsm";
import { useSpeech } from "@/voice/useSpeech";
import "@/styles/home.css";
import "@/styles/voice.css";

function itemNotInStock(d: DraftOut): boolean {
  if ((d.questions || []).some((q) => /list me nahi|naya banao/i.test(q))) return true;
  return (d.lines || []).some((ln) => {
    const name = (ln.sku?.name || ln.name || ln.raw_name || "").trim();
    return Boolean(name) && !ln.sku?.id && !ln.sku_id;
  });
}

const BILL_KINDS = new Set(["sale", "purchase", "return", "purchase_return", "stock_adjust"]);

type AddOffer = {
  lineIndex: number;
  name: string;
  qty: string;
  rate: string;
  serials: string[];
  batch: string;
  askBatch: boolean;
  forceSerial: boolean;
  kind: string;
};

function lineName(ln: DraftOut["lines"][number] | undefined): string {
  const name = (ln?.sku?.name || ln?.name || ln?.raw_name || "").trim();
  return name === "(saman?)" ? "" : name;
}

function missingIndex(d: DraftOut): number {
  const lines = d.lines || [];
  const i = lines.findIndex((ln) => {
    const name = lineName(ln);
    return Boolean(name) && !ln.sku?.id && !ln.sku_id;
  });
  return i >= 0 ? i : 0;
}

function prefillAdd(d: DraftOut): AddOffer {
  const i = missingIndex(d);
  const ln = d.lines?.[i];
  const qty = Math.abs(Number(ln?.qty ?? 1)) || 1;
  return {
    lineIndex: i,
    name: lineName(ln),
    qty: String(qty),
    rate: ln?.rate != null ? String(ln.rate) : "",
    serials: (d.serials || []).map(String),
    batch: "",
    askBatch: false,
    forceSerial: false,
    kind: d.kind || "sale",
  };
}

function serialAsked(add: AddOffer, shopTrade: string, d: DraftOut | null): boolean {
  if (add.forceSerial) return true;
  if (shopTrade === "electronics") return true;
  if ((d?.serials || []).length > 0) return true;
  if ((d?.questions || []).some((q) => /serial|imei/i.test(q))) return true;
  return (d?.lines?.[add.lineIndex]?.sku?.track || "") === "serial";
}

function looksLikeQuery(text: string) {
  const q = text.toLowerCase();
  return /kitna|hisaab|kaise|kyun|kam stock|stock kam|aaj kitna|lena |dena |kya hua|batao|low stock/.test(
    q,
  );
}

export function VoicePage() {
  useLocale();
  const navigate = useNavigate();
  const location = useLocation();
  const { supported, phase, listen, stop, warm } = useSpeech();
  const [ctx, setCtx] = useState<VoiceContext>(initialVoice);
  const [live, setLive] = useState("");
  const [draft, setDraft] = useState<DraftOut | null>(null);
  const [munim, setMunim] = useState("");
  const [busy, setBusy] = useState(false);
  const [typed, setTyped] = useState("");
  const [trade, setTrade] = useState("general");
  const [addOffer, setAddOffer] = useState<AddOffer | null>(null);
  const [addError, setAddError] = useState("");
  const [addedNote, setAddedNote] = useState("");
  const [moreText, setMoreText] = useState("");
  const seeded = useRef(false);
  const appendMode = useRef(false);
  const draftRef = useRef<DraftOut | null>(null);
  draftRef.current = draft;

  useEffect(() => {
    api.getShop().then((s) => setTrade((s.trade || "general").toLowerCase())).catch(() => {});
  }, []);

  useEffect(() => {
    const said = (location.state as { utterance?: string } | null)?.utterance?.trim();
    if (!said) return;
    let live = true;
    const tmr = window.setTimeout(() => {
      if (!live || seeded.current) return;
      seeded.current = true;
      void onHeard(said);
    }, 0);
    return () => {
      live = false;
      window.clearTimeout(tmr);
    };
    // The spoken line is handed off once, from the home tap.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function startListen() {
    setDraft(null);
    setAddOffer(null);
    setAddError("");
    setAddedNote("");
    setCtx((c) => reduceVoice(c, { type: "START" }));
    if (!supported) {
      setCtx((c) => reduceVoice(c, { type: "FAIL", error: t("voice.micUnsupported") }));
      return;
    }
    setLive("");
    listen(
      (text) => void onHeard(text),
      (err) =>
        setCtx((c) => reduceVoice(c, { type: "FAIL", error: err || t("voice.error") })),
      { maxMs: 20000, onInterim: setLive },
    );
  }

  function addMoreListen() {
    appendMode.current = true;
    setAddOffer(null);
    setAddError("");
    setCtx((c) => reduceVoice(c, { type: "START" }));
    if (!supported) {
      setCtx((c) => reduceVoice(c, { type: "FAIL", error: t("voice.micUnsupported") }));
      return;
    }
    setLive("");
    listen(
      (text) => void onHeard(text),
      (err) =>
        setCtx((c) => reduceVoice(c, { type: "FAIL", error: err || t("voice.error") })),
      { maxMs: 20000, onInterim: setLive },
    );
  }

  async function onHeard(text: string) {
    const keep = appendMode.current ? draftRef.current : null;
    appendMode.current = false;
    stop();
    if (!keep) {
      setDraft(null);
      setAddOffer(null);
      setAddedNote("");
      setMunim("");
    }
    setAddError("");
    setCtx((c) => reduceVoice(c, { type: "HEARD", transcript: text }));
    setCtx((c) => reduceVoice(c, { type: "UNDERSTAND" }));
    try {
      if (keep?.draft_id && !looksLikeQuery(text)) {
        const d = await api.appendHeard(keep.draft_id, text);
        setDraft(d);
        if (itemNotInStock(d)) setAddOffer(prefillAdd(d));
        else setAddOffer(null);
        setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: d.draft_id }));
        return;
      }
      if (looksLikeQuery(text)) {
        const ans = await api.munim(text);
        const isQuery =
          ans.query ||
          ans.source === "explain" ||
          ans.source === "khata" ||
          ans.source === "attention";
        if (isQuery && ans.answer) {
          setMunim(ans.answer);
          setCtx((c) => reduceVoice(c, { type: "ANSWERED", answer: ans.answer }));
          return;
        }
      }
      const d = await api.hear(text);
      if (itemNotInStock(d)) {
        setDraft(d);
        setAddOffer(prefillAdd(d));
        setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: d.draft_id }));
        return;
      }
      setDraft(d);
      setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: d.draft_id }));
    } catch (e) {
      if (keep?.draft_id) {
        setDraft(keep);
        setAddError(e instanceof Error ? e.message : t("voice.error"));
        setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: keep.draft_id }));
        return;
      }
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        await enqueue({
          type: "hear",
          payload: { text, lang_hint: "hi-en" },
          idempotencyKey: `hear_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
        });
        setCtx((c) =>
          reduceVoice(c, {
            type: "FAIL",
            error: t("offline.queued"),
          }),
        );
        return;
      }
      setCtx((c) =>
        reduceVoice(c, {
          type: "FAIL",
          error: e instanceof Error ? e.message : t("voice.error"),
        }),
      );
    }
  }

  async function confirmStamp() {
    if (!draft?.draft_id) return;
    setCtx((c) => reduceVoice(c, { type: "STAMP" }));
    setBusy(true);
    try {
      const stamped = await api.stamp(draft.draft_id);
      setCtx((c) => reduceVoice(c, { type: "SUCCESS" }));
      navigate(`/invoice/${stamped.instrument_id}`, { state: { stamp: stamped } });
    } catch (e) {
      const msg = e instanceof Error ? e.message : t("voice.error");
      if (draft && /list me nahi|naya banao|sawaal pehle/i.test(msg)) {
        setAddOffer(prefillAdd(draft));
        setAddError("");
        setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: draft.draft_id }));
        return;
      }
      setCtx((c) =>
        reduceVoice(c, {
          type: "FAIL",
          error: msg,
        }),
      );
    } finally {
      setBusy(false);
    }
  }

  async function admitItem() {
    if (!draft?.draft_id || !addOffer) return;
    const name = addOffer.name.trim();
    const qty = Number(addOffer.qty);
    if (name.length < 2) {
      setAddError(t("voice.addNeedName"));
      return;
    }
    if (!Number.isFinite(qty) || qty <= 0) {
      setAddError(t("voice.addNeedQty"));
      return;
    }
    const needsRate = ["sale", "purchase", "return", "purchase_return"].includes(addOffer.kind);
    const rateText = addOffer.rate.trim();
    if (needsRate && !rateText) {
      setAddError(t("voice.addNeedRate"));
      return;
    }
    const askSerial = serialAsked(addOffer, trade, draft);
    const pieces = Math.round(qty);
    const serials = askSerial
      ? pieces > 6
        ? addOffer.serials.join(" ").split(/[\s,]+/).map((s) => s.trim()).filter(Boolean)
        : Array.from({ length: pieces }, (_, i) => (addOffer.serials[i] || "").trim()).filter(Boolean)
      : [];
    if (askSerial && serials.length !== pieces) {
      setAddError(t("voice.addNeedSerial"));
      return;
    }
    setBusy(true);
    setAddError("");
    try {
      const out = await api.admitMissingItem(draft.draft_id, {
        name,
        qty,
        rate: rateText ? Number(rateText) : null,
        serials,
        batch_code: addOffer.batch.trim() || undefined,
        line_index: addOffer.lineIndex,
      });
      if (out.bill_pending && itemNotInStock(out.draft)) {
        setDraft(out.draft);
        setAddOffer(prefillAdd(out.draft));
        return;
      }
      if (out.bill_pending) {
        setDraft(out.draft);
        setAddOffer(null);
        setCtx((c) => reduceVoice(c, { type: "UNDERSTOOD", draftId: out.draft.draft_id }));
        return;
      }
      setDraft(null);
      setAddOffer(null);
      setAddedNote(t("voice.added"));
      setCtx(initialVoice());
    } catch (e) {
      const msg = e instanceof Error ? e.message : t("voice.error");
      if (/serial|imei/i.test(msg)) {
        setAddOffer((a) => (a ? { ...a, forceSerial: true } : a));
      }
      if (/batch|lot/i.test(msg)) {
        setAddOffer((a) => (a ? { ...a, askBatch: true } : a));
      }
      setAddError(msg);
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    stop();
    if (draft?.draft_id) {
      try {
        await api.voidDraft(draft.draft_id);
      } catch {
        /* draft may already be void */
      }
    }
    navigate("/home");
  }

  const confirming = ctx.state === "CONFIRMATION" || ctx.state === "STAMPING";
  const answering = ctx.state === "ANSWER";
  const askSerial = addOffer ? serialAsked(addOffer, trade, draft) : false;
  const serialSlots = askSerial ? Math.max(1, Math.round(Number(addOffer?.qty) || 1)) : 0;
  const needsRate = addOffer
    ? ["sale", "purchase", "return", "purchase_return"].includes(addOffer.kind)
    : false;

  return (
    <div className="voice-page">
      <header className="voice-top">
        <button type="button" className="icon-btn" aria-label={t("common.back")} onClick={cancel}>
          <IconBack />
        </button>
        <BrandMark compact />
        <button
          type="button"
          className="icon-btn"
          aria-label={t("chrome.alerts")}
          onClick={() => navigate("/more")}
        >
          <IconBell />
        </button>
      </header>

      {addOffer ? (
        <form
          className="voice-add"
          onSubmit={(e) => {
            e.preventDefault();
            void admitItem();
          }}
        >
          <h1>{t("voice.addTitle")}</h1>
          <p className="voice-hint">
            {BILL_KINDS.has(addOffer.kind) ? t("voice.addHintSale") : t("voice.addHintStock")}
          </p>
          {ctx.transcript ? <p className="voice-transcript-card">“{ctx.transcript}”</p> : null}
          <label>
            {t("voice.addName")}
            <input
              value={addOffer.name}
              onChange={(e) => setAddOffer({ ...addOffer, name: e.target.value })}
            />
          </label>
          <label>
            {t("voice.addQty")}
            <input
              value={addOffer.qty}
              inputMode="decimal"
              onChange={(e) => setAddOffer({ ...addOffer, qty: e.target.value })}
            />
          </label>
          {needsRate || addOffer.rate.trim() ? (
            <label>
              {t("voice.addRate")}
              <input
                value={addOffer.rate}
                inputMode="decimal"
                onChange={(e) => setAddOffer({ ...addOffer, rate: e.target.value })}
              />
            </label>
          ) : null}
          {askSerial ? (
            <>
              <p className="voice-hint">{t("voice.addSerialHint")}</p>
              {serialSlots > 6 ? (
                <label>
                  {t("voice.addSerial")}
                  <input
                    value={addOffer.serials.join(" ")}
                    autoCapitalize="characters"
                    onChange={(e) =>
                      setAddOffer({ ...addOffer, serials: e.target.value.split(/\s+/) })
                    }
                  />
                </label>
              ) : (
                Array.from({ length: serialSlots }, (_, i) => (
                  <label key={i}>
                    {t("voice.addSerial")}
                    {serialSlots > 1 ? ` ${i + 1}` : ""}
                    <input
                      value={addOffer.serials[i] || ""}
                      autoCapitalize="characters"
                      onChange={(e) => {
                        const serials = addOffer.serials.slice();
                        serials[i] = e.target.value;
                        setAddOffer({ ...addOffer, serials });
                      }}
                    />
                  </label>
                ))
              )}
            </>
          ) : null}
          {addOffer.askBatch ? (
            <label>
              {t("voice.addBatch")}
              <input
                value={addOffer.batch}
                onChange={(e) => setAddOffer({ ...addOffer, batch: e.target.value })}
              />
            </label>
          ) : null}
          {addError ? <p className="voice-form-error">{addError}</p> : null}
          <button type="submit" className="voice-primary" disabled={busy}>
            {busy ? t("common.loading") : t("voice.addItem")}
          </button>
          <button type="button" className="voice-cancel" onClick={() => void cancel()}>
            {t("voice.cancel")}
          </button>
        </form>
      ) : answering ? (
        <div className="voice-confirm">
          <h1>{t("voice.answerTitle")}</h1>
          <p className="voice-hint">{t("voice.answerHint")}</p>
          <p className="voice-transcript-card">{munim || ctx.answer}</p>
          <button type="button" className="voice-primary" onClick={startListen}>
            {t("voice.tapToSpeak")}
          </button>
          <button type="button" className="voice-cancel" onClick={() => void cancel()}>
            {t("voice.cancel")}
          </button>
        </div>
      ) : confirming && draft ? (
        <div className="voice-confirm">
          <h1>{t("voice.confirmTitle")}</h1>
          <p className="voice-hint">{t("voice.confirmHint")}</p>
          <div className="confirm-card">
            <div className="confirm-row">
              <span>{t("voice.party")}</span>
              <strong>{draft.party?.name || "—"}</strong>
            </div>
            {addError ? <p className="voice-form-error">{addError}</p> : null}
            {(draft.lines || []).map((ln, i) => (
              <div className="confirm-row" key={`${ln.raw_name}-${i}`}>
                <span>{ln.sku?.name || ln.raw_name || t("voice.item")}</span>
                <strong>
                  {ln.qty}
                  {ln.rate != null ? ` × ₹${ln.rate}` : ""}
                </strong>
              </div>
            ))}
            <div className="confirm-row">
              <span>{t("voice.total")}</span>
              <strong>{formatPaise(draft.totals?.grand_total_paise ?? draft.amount_paise)}</strong>
            </div>
          </div>
          <button
            type="button"
            className="voice-primary"
            disabled={busy}
            onClick={() => void confirmStamp()}
          >
            {busy ? t("common.loading") : t("voice.confirmBill")}
          </button>
          <button type="button" className="voice-secondary" onClick={addMoreListen}>
            {phase === "listening" ? t("voice.listening") : t("voice.addMore")}
          </button>
          <form
            className="voice-type"
            onSubmit={(e) => {
              e.preventDefault();
              const said = moreText.trim();
              if (!said || !draft.draft_id) return;
              setMoreText("");
              appendMode.current = true;
              void onHeard(said);
            }}
          >
            <input
              value={moreText}
              onChange={(e) => setMoreText(e.target.value)}
              placeholder={t("voice.addMorePh")}
              aria-label={t("voice.addMorePh")}
              enterKeyHint="go"
            />
          </form>
          <button
            type="button"
            className="voice-secondary"
            onClick={() => navigate("/invoice/new", { state: { spokenDraft: draft } })}
          >
            {t("voice.change")}
          </button>
          <button type="button" className="voice-cancel" onClick={() => void cancel()}>
            {t("voice.cancel")}
          </button>
        </div>
      ) : (
        <div className="voice-listen">
          <h1>{t("voice.idle")}</h1>
          <div className="home-voice-block">
            <SpeakButton
              phase={phase === "idle" && ctx.state === "UNDERSTANDING" ? "writing" : phase}
              size={124}
              label={
                phase === "listening"
                  ? t("home.tapStop")
                  : phase === "writing" || ctx.state === "UNDERSTANDING"
                    ? t("home.tapWriting")
                    : t("home.tapSpeak")
              }
              onWarm={warm}
              onClick={() => (phase === "listening" ? stop() : startListen())}
            />
            {live ? <p className="voice-live">{live}</p> : null}
            <p className={`home-voice-status is-${phase}`}>
              {phase === "listening" || phase === "writing" || ctx.state === "UNDERSTANDING" ? (
                <ThinkingMark />
              ) : null}
              <span>
                {phase === "listening"
                  ? t("home.tapStop")
                  : phase === "writing" || ctx.state === "UNDERSTANDING"
                    ? t("home.tapWriting")
                    : ctx.error || t("home.tapSpeak")}
              </span>
            </p>
            {ctx.transcript ? (
              <p className="voice-transcript-card">“{ctx.transcript}”</p>
            ) : null}
            {addedNote ? <p className="voice-transcript-card">{addedNote}</p> : null}
            <form
              className="voice-type"
              onSubmit={(e) => {
                e.preventDefault();
                const said = typed.trim();
                if (!said) return;
                setTyped("");
                void onHeard(said);
              }}
            >
              <input
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                placeholder={t("voice.typePh")}
                aria-label={t("voice.typePh")}
                enterKeyHint="go"
              />
            </form>
          </div>
          <button type="button" className="voice-cancel" onClick={() => void cancel()}>
            {t("voice.cancel")}
          </button>
        </div>
      )}
    </div>
  );
}
