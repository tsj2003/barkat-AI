"""Munim on the pad — Hinglish sawaal, local jawab.

Ledger numbers yahi process me padhe jaate hain (Khata / explain).
Cloud ko kabhi khata, balance, GSTIN list nahi.
Explain (app.explain) pehle: kaise / SN trail / stock moves / aaj cash.
"""
from __future__ import annotations

import re

from app import attention, explain, gst, khata, matcher

FAQ: list[tuple[tuple[str, ...], str]] = [
    (("bill", "invoice", "haan", "stamp", "chapo"),
     "Bolo ya type karo. Draft dikhe. Naam, qty, bhav check. HAAN = bill + PDF + khata. NAHI = kachra."),
    (("hsn", "sac"),
     "HSN optional hai. Carton pe 'HSN: 8536' ho to photo/paste, warna khali. Table se ghadte nahi."),
    (("udhaar", "khata", "lena", "baaki"),
     "UDHAAR chip + party. 300 abhi 200 baad: 'abhi mila' me 300, CASH ya UPI chuno. Baaki khaate par. 'Ramesh ka paisa kaise?' = evidence."),
    (("stock", "godown", "ocr", "carton", "serial", "batch"),
     "Stock room: paste ya photo. Serial/batch jo rec pe likha hai wahi. HAAN ke baad stock hilta hai. 'SN111 ka kya hua?' / 'bag stock kaise?' = trail."),
    (("gst", "cgst", "sgst", "igst", "gstr"),
     "Jo bhav bola wahi KUL. GST andar se. GSTR Bol nahi file karta — GST/CA room se CSV/XML CA ko do."),
    (("eway", "e-way", "gaadi", "truck"),
     "e-Way room: bill + gaadi → preparation slip. EWB number portal deta hai — yahan chipka sakte ho."),
    (("einvoice", "e-invoice", "irn", "irp"),
     "e-Invoice room: unsigned JSON utaro. IRN Bol nahi mangwata. Portal/CA se aaye to import karo."),
    (("barcode", "scan"),
     "Kitab me item ka barcode likho. Pad par barcode box me scan/type — item draft me aa jaaye."),
    (("upi", "qr", "whatsapp"),
     "Shop me personal UPI ID *ya* business QR photo. Bill par payment QR (sarkar ka signed QR nahi). WhatsApp se PDF/hisaab."),
    (("dibiya", "cash", "band"),
     "Raat ko Dibiya: gin ke cash likho. Book vs dibiya ka farak dikhe. 'aaj cash kyun?' = bill evidence."),
]

_HISAAB = (
    "khata kitna", "kitna lena", "lena kitna", "kitna dena", "dena kitna",
    "kitna udhaar", "udhaar kitna", "outstanding", "balance", "hisaab",
)
_STOP = {
    "ka", "ki", "ke", "ko", "ne", "se", "kaun", "kitna", "kitni", "udhaar",
    "lena", "dena", "hisaab", "balance", "outstanding", "batao", "bata",
    "dikhao", "dikha", "pura", "hai", "the", "of", "party", "ji",
}


def _party_needle(q: str) -> str:
    cleaned = q
    for p in _HISAAB:
        cleaned = cleaned.replace(p, " ")
    toks = [t for t in re.findall(r"\w+", cleaned, re.UNICODE)
            if t not in _STOP and not t.isdigit()]
    return " ".join(toks).strip()


def local_hisaab(text: str) -> dict | None:
    """Deterministic Khata lookup. Cloud kabhi nahi."""
    q = (text or "").strip().lower()
    if "gstin list" in q:
        return {"answer": "GSTIN list yahan nahi. Shop / Kitab me dekho.",
                "source": "rules"}
    if not any(p in q for p in _HISAAB):
        return None
    needle = _party_needle(q)
    if not needle:
        return {"answer": "kis party ka hisaab? naam bolo, ya Khata room kholo.",
                "source": "khata"}
    ref = matcher.match_party(needle)
    if ref.status == "ambiguous":
        names = " / ".join(c.name for c in ref.candidates)
        return {"answer": f"kaunsa '{needle}'? — {names}", "source": "khata"}
    if ref.status != "resolved" or not ref.id:
        return {"answer": f"'{needle}' khata me nahi. Kitab me party banao.",
                "source": "khata"}
    led = khata.ledger(ref.id)
    lena = led.outstanding_udhaar_paise
    bal = led.balance_paise
    aging = " · ".join(f"{k} {gst.format_rs(v)}"
                       for k, v in (led.aging or {}).items() if v)
    bits = [f"{led.name}: khata {gst.format_rs(bal)}"]
    if lena:
        bits.append(f"udhaar baaki {gst.format_rs(lena)}")
    if aging:
        bits.append(aging)
    if led.lines:
        last = led.lines[-1]
        bits.append(f"aakhri {last.number} ({last.dated})")
    bits.append("(kitab se — cloud ko nahi bheja)")
    return {"answer": " · ".join(bits), "source": "khata"}


def answer(text: str, catalog_brief: dict | None = None) -> dict:
    q = (text or "").strip().lower()
    if not q:
        return {"answer": "sawaal likho — 'aaj kya dhyan?', 'purchase draft', "
                          "'Ramesh ka paisa kaise?', 'bag stock kaise?'…",
                "source": "rules"}
    # 0a) LOW_STOCK → purchase draft (HAAN still separate)
    buy = attention.try_purchase_action(text)
    if buy is not None:
        return buy
    # 0b) exception feed (deterministic attention)
    att = attention.try_attention(text)
    if att is not None:
        return att
    # 1) explainable business state (deterministic SQLite facts)
    explained = explain.try_explain(text)
    if explained is not None:
        explained.setdefault("query", True)
        return explained
    # 2) short khata snapshot (legacy hisaab phrases without "kaise")
    hit = local_hisaab(text)
    if hit is not None:
        hit.setdefault("query", True)
        return hit
    # 3) static how-to FAQ
    for keys, reply in FAQ:
        if any(k in q for k in keys):
            return {"answer": reply, "source": "rules"}
    # 4) RAG — retrieve THIS shop's chunks, then answer (no invented paisa)
    from app import rag as rag_mod
    try:
        got = rag_mod.retrieve(text, limit=8)
        rag_ans = rag_mod.answer_from_hits(text, got.get("hits") or [])
        if rag_ans:
            return {
                "answer": rag_ans,
                "source": "rag",
                "hits": [
                    {"kind": h.get("kind"), "title": h.get("title"),
                     "entity_id": h.get("entity_id")}
                    for h in (got.get("hits") or [])[:5]
                ],
            }
    except Exception:  # noqa: BLE001
        pass
    from app.extractors import llm
    if llm.available() and catalog_brief is not None:
        try:
            brief = rag_mod.enrich_catalog_brief(text, catalog_brief)
            prop, _, _ = llm.propose_sauda(
                "HELP: " + text[:200],
                {"help": True, "aliases": brief.get("aliases") or [],
                 "rag_context": brief.get("rag_context") or ""})
            if prop and isinstance(prop.get("notes"), str) and prop["notes"].strip():
                return {"answer": prop["notes"].strip()[:400], "source": "llm"}
        except Exception:  # noqa: BLE001
            pass
    return {"answer": "samajh nahi aaya. Try: 'aaj kya dhyan?', 'kyun 1', "
                      "'Ramesh ka paisa kaise?', 'bag stock kaise?', 'SN111?' — "
                      "ya Pad / Stock / Khata room.",
            "source": "rules"}
