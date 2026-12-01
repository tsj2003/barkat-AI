"""The deterministic Delhi munim. This is OUR ear, not a plug.

Runs first on every utterance. If it resolves party, items, qty and rates,
no network call ever happens — see app.extract. What it cannot resolve, it
leaves as a question; it never invents a rate.

Handles: "Ramesh ko 40 bag 380 pe udhaar", "Gupta ji 2 box 1500 cash",
"Ramesh 10 bag aur 5 box 200 pe, udhaar" (one bhav for the lot),
"usko 20 piece, rate kal wala", "return 3 bag Ramesh",
number words like "dedh sau" (150), "paune chaar sau" (375), "aadha kg".
"""
from __future__ import annotations

import re

from app import matcher
from app.models import GOODS_KINDS, PartyRef, Sauda, SaudaLine, SkuRef

_DIGIT = re.compile(r"^\d+(?:\.\d+)?$")

NUM_WORDS = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5,
    "paanch": 5, "chhah": 6, "cheh": 6, "chhe": 6, "che": 6, "saat": 7,
    "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "terah": 13,
    "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18,
    "unnis": 19, "bees": 20, "ikis": 21, "baais": 22, "teis": 23,
    "chaubees": 24, "pachchees": 25, "chhabbees": 26, "sattaais": 27,
    "atthaais": 28, "unatis": 29, "tees": 30, "tis": 30, "chalees": 40,
    "chalis": 40, "pachaas": 50, "pachas": 50, "saath": 60, "sattar": 70,
    "assi": 80, "nabbe": 90, "sau": 100, "hazaar": 1000, "hajar": 1000,
}
# dedh sau = 150, dhaai sau = 250, paune chaar sau = 375, sava paanch sau = 525
MULT_MODS = {"dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "paune": -0.25, "sava": 0.25}
HALF = {"aadha": 0.5, "adha": 0.5}

RETURN_WORDS = {"return", "wapas", "vapas", "lauta", "lautaya"}
PRONOUN_PARTY = {"usko", "uske", "unko", "unke", "unki", "isko", "uska"}

# ---- stock (inventory) — "stock me daalo", "godown me aaya", "inventory" --
STOCK_WORDS = {"stock", "godown", "inventory"}
STOCK_IN_WORDS = {"daalo", "daala", "dala", "aaya", "aaye", "add", "jama"}
STOCK_ADJUST_STRONG = {"nikla", "nikal", "gum", "gayab", "kharab", "phata"}
# bina-bill loose maal: "2 biscuit chala gaya" — koi GST paper nahi
STOCK_OUT_PHRASES = (
    "chala gaya", "chal gaya", "chala gya", "chal gya",
    "nikal diya", "nikal gaya", "nikal gya",
    "stock se nikal", "godown se nikal",
)
GST_BILL_STOP = {"bina", "gst", "kachcha", "kacha", "kaccha", "nongst",
                 "without", "bill"}
BATCH_MARKERS = {"batch", "lot", "b.no", "bno"}
EXPIRY_MARKERS = {"expiry", "exp", "exp.", "exp:"}
SERIAL_MARKERS = {"serial", "sn", "s/n", "sr", "imei", "sl"}
BRAND_MARKERS = {"brand", "company", "compani"}
MODEL_MARKERS = {"model"}
UNIT_WORDS = {"piece", "pieces", "pcs", "tin", "pkt", "bag", "strip", "sheet",
              "box", "carton", "bottle", "ltr", "kg"}
STOCK_STOPWORDS = {"ki", "ka", "ko", "me", "mein", "se", "par", "hai", "yeh",
                   "ye", "wala", "wali", "daalo", "daala", "dala", "aaya",
                   "aaye", "add", "jama", "dena", "hua", "abhi", "kar",
                   "naya", "naye", "kam", "nikala", "chala", "chal", "gaya",
                   "gya", "diya", "loose", "khula", "bina", "bill"} \
    | STOCK_WORDS | STOCK_ADJUST_STRONG | BATCH_MARKERS | EXPIRY_MARKERS \
    | SERIAL_MARKERS | BRAND_MARKERS | MODEL_MARKERS | UNIT_WORDS
_SERIAL_CODE = re.compile(r"^[a-z][a-z0-9-]*\d[a-z0-9-]*$|^[a-z0-9-]*\d[a-z0-9-]*[a-z-][a-z0-9-]*$")

# ---- money moves (receipt / payment / contra) -----------------------------
# "Ramesh ne 5000 diye" = receipt;  "Ramesh ko 3000 diye" (no items) = payment;
# "50 hazaar bank mein dale" = contra deposit; "bank se nikaale" = withdrawal.
GIVEN_WORDS = {"diye", "diya", "di", "dee"}
CAME_WORDS = {"aaye", "aaya", "mila", "mile"}
JAMA_WORDS = {"jama", "jamaa"}                    # bank context -> deposit
CONTRA_WITHDRAW = {"nikaale", "nikale", "nikaal", "withdraw"}
CONTRA_DEPOSIT = {"dale", "daala", "deposit"} | JAMA_WORDS
MONEY_MOVE_WORDS = GIVEN_WORDS | CAME_WORDS | JAMA_WORDS | CONTRA_WITHDRAW \
    | CONTRA_DEPOSIT | {"bhugtan", "paid"}

# ---- goods coming IN (purchase / purchase_return) --------------------------
PURCHASE_WORDS = {"khareeda", "kharida", "khareed", "manga", "mangwaya",
                  "purchase"}
PAY_WORDS = {
    "cash": "cash", "nagd": "cash", "naqd": "cash",
    "udhaar": "udhaar", "udhar": "udhaar", "khate": "udhaar",
    "khaate": "udhaar", "credit": "udhaar",
    "bank": "bank", "transfer": "bank", "neft": "bank", "rtgs": "bank",
    "imps": "bank", "upi": "bank", "paytm": "bank", "gpay": "bank",
    "phonepe": "bank",
}
RATE_MARKERS_AFTER_NUM = {"pe", "per", "par", "mein", "me", "rupaye",
                          "rupaya", "rupiya", "ka"}
RATE_MARKERS_BEFORE_NUM = {"@", "rs", "rate", "bhav", "dam"}
# goods item me ye shabd nahi ghusate — "ek chiller di" ka "di"
GOODS_TAIL_WORDS = {"di", "dee", "de", "diya", "diye", "diyi", "karke", "kar",
                    "le lo", "supply", "supplied", "bech", "becha",
                    "dth supply"}
LAST_RATE_HINTS = ("kal", "purana", "purane", "wahi", "same", "last", "pehle")
WHEN_WORDS = {"kal", "aaj", "parso", "agle", "hafte"}
HITCH_WORDS = ("sample", "freight", "transport", "bhatta", "kaccha")


# ---- Devanagari → Roman: papa ji bolte hain, Chrome Devanagari likhta hai --
_DEV_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch",
             "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th",
             "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d",
             "ध": "dh", "न": "n", "प": "p", "फ": "ph", "ब": "b", "भ": "bh",
             "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
             "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh", "ग़": "g",
             "ज़": "z", "फ़": "f", "ड़": "r", "ढ़": "rh"}
_DEV_IND = {"अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
            "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऋ": "ri"}
_DEV_MATRA = {"ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "े": "e",
              "ै": "ai", "ो": "o", "ौ": "au", "ृ": "ri"}
_DEV_SIGN = {"ं": "n", "ँ": "n", "ः": "h", "्": "", "़": ""}
_DEV_DIG = {"०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5",
            "६": "6", "७": "7", "८": "8", "९": "9"}
# Pura-akshar shabd jahan generic translit phisal jaata hai
_DEV_WORDS = {"उधार": "udhaar", "उधर": "udhar", "नकद": "nakad", "रोकड़": "cash",
              "वापस": "vapas", "वापिस": "vapas", "रुपये": "rupaye",
              "रुपया": "rupaya", "रुपए": "rupaye", "स्टॉक": "stock",
              "स्टाक": "stock", "सीरियल": "serial", "बैंक": "bank",
              "जमा": "jama", "निकाले": "nikale", "निकाल": "nikal",
              "गोदाम": "godown", "बैच": "batch", "नंबर": "number",
              "हेलो": "hello", "नमस्ते": "namaste", "चावल": "chawal",
              "आटा": "atta", "तेल": "tel", "कितना": "kitna",
              "कितनी": "kitni", "महंगा": "mehnga", "सस्ता": "sasta",
              "चला": "chala", "गया": "gaya", "बिना": "bina", "बिल": "bill",
              "कच्चा": "kachcha", "कचचा": "kachcha", "यह": "yeh",
              "ये": "ye",
              # grammar words — EXACT chahiye, generic 'paar/koo' na bane
              "को": "ko", "का": "ka", "की": "ki", "के": "ke", "में": "mein",
              "पर": "par", "से": "se", "है": "hai", "हैं": "hai",
              "और": "aur", "ने": "ne", "क्या": "kya", "भी": "bhi"}

_FILLER = {"hello", "hallo", "namaste", "acha", "achha", "theek", "thik",
           "haan", "han", "ji", "ok", "okay", "please", "plz", "yaar"}

# STT background / bhajan / hukm — ye KABHI party naam nahi.
# "Rakho sharanai…" + bill = pehla shabd party mat banao.
_PARTY_NOISE = {
    "rakho", "rakh", "rakha", "sharan", "sharanai", "sharna", "sharnaee",
    "guru", "ramdas", "ram", "das", "waheguru", "satnam", "om", "jai",
    "bolo", "suno", "dekho", "karo", "karo", "batao", "sunao",
    "bhagwan", "allah", "ram ram", "radhe", "krishna",
    "background", "music", "song",
} | _FILLER

# "Raghav bhai ko" / "Doctor Paliwal sir ko" — honorific party ke baad
_PARTY_HONOR = {"bhai", "bhaiya", "ji", "sir", "sahab", "saheb", "sahib",
                "didi", "uncle", "aunty", "bhabhi"}
_PARTY_TITLE = {"doctor", "dr"}

# STT brand tod deta hai: "ever ready" → eveready
_BRAND_SPLITS = {
    ("ever", "ready"): "eveready",
    ("every", "ready"): "eveready",
}


def _translit_devanagari(word: str) -> str:
    """एक shabd Devanagari → Roman (Hinglish). Matra chhoti rakhi (ी→i),
    word ka aakhri inherent 'a' kaata — रमेश→ramesh, बाग→bag, उधार→udhar."""
    if word in _DEV_WORDS:
        return _DEV_WORDS[word]
    out, pending_a = [], False
    for ch in word:
        if ch in _DEV_DIG:
            out.append(_DEV_DIG[ch])
            pending_a = False
        elif ch in _DEV_CONS:
            out.append(_DEV_CONS[ch] + "a")
            pending_a = True
        elif ch in _DEV_IND:
            out.append(_DEV_IND[ch])
            pending_a = False
        elif ch in _DEV_MATRA:
            if pending_a and out:
                out[-1] = out[-1][:-1]          # inherent 'a' hatao
            out.append(_DEV_MATRA[ch])
            pending_a = False
        elif ch in _DEV_SIGN:
            if ch == "्" and pending_a and out:
                out[-1] = out[-1][:-1]          # virama: inherent 'a' kaat
            elif ch in ("ं", "ँ"):
                out.append("n")
            elif ch == "ः":
                out.append("h")
            pending_a = False
        else:
            out.append(ch)                       # Roman/Latin mix wala shabd
    w = "".join(out)
    if len(w) > 2 and w.endswith("a") and not w.endswith(("aa", "ia")):
        w = w[:-1]
    return w


def _tokens(text: str) -> list[str]:
    t = text.lower().replace("₹", " rs ").replace("rs.", " rs ")
    t = re.sub(r"[,\?!;—]", " ", t)
    toks = []
    for raw in t.split():
        tok = raw.strip("-")
        if any(ch in tok for ch in "कखगघचछजझटठडढतथदधनपफबभमयरलवशषसहऋएऐओऔअइउऊंँ़्०१२३४५६७८९क़ख़ग़ज़फ़ड़ढ़"):
            tok = _DEV_WORDS.get(tok) or _translit_devanagari(tok)
        if tok and tok not in _FILLER:
            toks.append(tok)
    return toks


def parse_number_text(s: str) -> float | None:
    """Pure helper: 'dedh sau' -> 150, 'paune chaar sau' -> 375, '40' -> 40."""
    toks = _tokens(s)
    return _read_number(toks, 0)[0] if toks else None


def _read_number(toks: list[str], i: int) -> tuple[float | None, int]:
    """One number (digits or spoken) at i -> (value, next_index).
    Handles X sau / X hazaar / dedh-dhaai-paune-sava / aadha."""
    if i >= len(toks):
        return None, i
    tok = toks[i]
    if _DIGIT.match(tok):
        base = float(tok)
        if i + 1 < len(toks) and toks[i + 1] in ("sau", "hazaar", "hajar"):
            return base * NUM_WORDS[toks[i + 1]], i + 2     # "10 hazaar"
        return base, i + 1
    if tok in HALF:
        return HALF[tok], i + 1
    if tok in MULT_MODS:
        mod = MULT_MODS[tok]
        if i + 1 < len(toks) and toks[i + 1] in ("sau", "hazaar", "hajar"):
            return mod * NUM_WORDS[toks[i + 1]], i + 2
        # 'paune chaar sau' — a number word sits between mod and scale
        if (i + 2 < len(toks) and toks[i + 1] in NUM_WORDS
                and toks[i + 2] in ("sau", "hazaar", "hajar")):
            return ((NUM_WORDS[toks[i + 1]] + mod)
                    * NUM_WORDS[toks[i + 2]], i + 3)
        return mod, i + 1
    if tok in NUM_WORDS:
        base = NUM_WORDS[tok]
        if i + 1 < len(toks) and toks[i + 1] in ("sau", "hazaar", "hajar"):
            return base * NUM_WORDS[toks[i + 1]], i + 2
        return float(base), i + 1
    return None, i


def _is_number_start(tok: str) -> bool:
    return (
        bool(_DIGIT.match(tok))
        or tok in NUM_WORDS
        or tok in MULT_MODS
        or tok in HALF
    )


_POSTPOS = ("ko", "ka", "ki", "ke", "se", "ne", "me", "mein")


def _split_glued(toks: list[str]) -> list[str]:
    """STT jod deta hai: 'rajko' = 'raj ko', 'rupeemem' = 'rupee mein'.
    Stem (>=2 akshar) + postposition alag karo — warna party 'एक' jaisa
    jhooth bolta hai."""
    out = []
    for tok in toks:
        matched = False
        if tok.isalpha() and len(tok) > 2:
            for pp in _POSTPOS:
                if tok.endswith(pp) and len(tok) - len(pp) >= 2 \
                        and tok not in NUM_WORDS and tok not in _FILLER \
                        and tok[:-len(pp)].isalpha():
                    out.extend([tok[:-len(pp)], pp])
                    matched = True
                    break
        if not matched:
            out.append(tok)
    return out


def _glue_brand_parts(parts: list[str]) -> str:
    """'ever ready torch' → 'eveready torch'."""
    out: list[str] = []
    i = 0
    while i < len(parts):
        if i + 1 < len(parts) and (parts[i], parts[i + 1]) in _BRAND_SPLITS:
            out.append(_BRAND_SPLITS[(parts[i], parts[i + 1])])
            i += 2
            continue
        out.append(parts[i])
        i += 1
    return " ".join(out)


def _party_from_ko(toks: list[str], conn) -> tuple[PartyRef, list[str]] | None:
    """Sabse mazboot signal: 'Raghav bhai ko' / 'Ramesh ko' / 'Doctor X sir ko'."""
    for i, t in enumerate(toks):
        if t != "ko" or i < 1:
            continue
        end = i
        j = i - 1
        while j >= 0 and toks[j] in _PARTY_HONOR:
            j -= 1
        if j < 0:
            continue
        start = j
        if start > 0 and toks[start - 1] in _PARTY_TITLE:
            start -= 1
        span = toks[start:end]
        if not span or any(_is_number_start(x) or x in NUM_WORDS for x in span):
            continue
        if all(x in _PARTY_HONOR | _PARTY_TITLE for x in span):
            continue
        raw = " ".join(span)
        ref = matcher.match_party(raw, conn)
        if ref.status not in ("resolved", "ambiguous"):
            core = " ".join(x for x in span if x not in _PARTY_HONOR)
            if core and core != raw:
                ref2 = matcher.match_party(core, conn)
                if ref2.status in ("resolved", "ambiguous"):
                    ref = ref2
                    raw = core
            if ref.status not in ("resolved", "ambiguous"):
                ref = PartyRef(raw=raw, name=raw.title(), status="unresolved")
        ref.raw = raw
        return ref, toks[:start] + toks[end + 1:]
    return None


def _looks_like_party_slot(toks: list[str], i: int) -> bool:
    """Pehla random shabd ≠ party. Sirf jab structure bole:
    'Ramesh ko…' / 'Gupta ji…' / 'Ramesh 10 bag'.
    'ke' mat lo — 'do bread ke packet' me bread party ban jaata tha."""
    nxt = toks[i + 1] if i + 1 < len(toks) else ""
    if nxt in ("ko", "ji", "ne"):
        return True
    if nxt in _PARTY_HONOR and i + 2 < len(toks) and toks[i + 2] == "ko":
        return True
    if nxt and (_is_number_start(nxt) or nxt in NUM_WORDS or nxt in HALF):
        # "2 switch 150 pe" is qty + item + rate, not "Switch" the party.
        prev = toks[i - 1] if i else ""
        if prev and (_is_number_start(prev) or prev in NUM_WORDS or prev in HALF):
            return False
        if _is_number_start(nxt):
            _, ni = _read_number(toks, i + 1)
            after = toks[ni] if ni < len(toks) else ""
            if after in RATE_MARKERS_AFTER_NUM or after in RATE_MARKERS_BEFORE_NUM:
                return False
        return True
    return False


def _find_party(toks: list[str], conn) -> tuple[PartyRef, list[str]]:
    """Longest valid alias window wins; matched words leave the stream.
    A valid span holds no numbers and no sku words — 'bag Ramesh' is an
    item and a party, never one name."""
    toks = _split_glued(toks)
    ko_hit = _party_from_ko(toks, conn)
    if ko_hit is not None:
        return ko_hit
    sku_words = {r["alias_norm"] for r in conn.execute(
        "SELECT alias_norm FROM aliases WHERE kind='sku'")}
    for size in (3, 2, 1):
        for start in range(0, len(toks) - size + 1):
            span = toks[start:start + size]
            if any(_is_number_start(t) for t in span):
                continue
            if any(_looks_serial(t) for t in span):
                continue
            if any(t in NUM_WORDS for t in span):
                continue
            if any(t in _PARTY_NOISE for t in span):
                continue
            if any(matcher.norm(t) in sku_words for t in span):
                continue
            ref = matcher.match_party(" ".join(span), conn)
            if ref.status in ("resolved", "ambiguous"):
                ref.raw = " ".join(span)
                return ref, toks[:start] + toks[start + size:]
    for i, tok in enumerate(toks):
        if tok in PRONOUN_PARTY:
            return PartyRef(raw="wo", name="(kaun?)", status="unresolved"), \
                toks[:i] + toks[i + 1:]
    # No alias, no pronoun: pehla plain noun SIRF jab slot dikhe
    # (ko/ji/qty). Warna chant/noise pehla shabd party ban jaata hai.
    skip = (
        PRONOUN_PARTY | set(PAY_WORDS) | RETURN_WORDS | WHEN_WORDS
        | set(LAST_RATE_HINTS) | RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
        | set(matcher.STOPWORDS) | set(NUM_WORDS) | _FILLER | GOODS_TAIL_WORDS
        | _PARTY_NOISE | set(GIVEN_WORDS) | set(CAME_WORDS) | set(MONEY_MOVE_WORDS)
        | _PARTY_HONOR
        | {"aur", "phir", "ab", "toh", "wala", "wali", "rs", "baad", "packet",
           "packets", "pkt", "rupaye", "rupaya", "rupee", "rupees", "rs", "ki",
           "ka", "ke"}
    )
    for i, tok in enumerate(toks):
        if (_is_number_start(tok) or not tok.isalpha()
                or matcher.norm(tok) in sku_words or tok in skip):
            continue
        if not _looks_like_party_slot(toks, i):
            continue
        # "Raghav bhai ko" yahan aa sakta hai agar ko-pass miss — 2-token
        if (i + 1 < len(toks) and toks[i + 1] in _PARTY_HONOR
                and i + 2 < len(toks) and toks[i + 2] == "ko"):
            raw = f"{tok} {toks[i + 1]}"
            return PartyRef(raw=raw, name=raw.title(), status="unresolved"), \
                toks[:i] + toks[i + 3:]
        return PartyRef(raw=tok, name=tok.title(), status="unresolved"), \
            toks[:i] + toks[i + 1:]
    return PartyRef(raw="", name="", status="unresolved"), toks


def _sku_exact(name: str, conn) -> SkuRef | None:
    """Poore naam ka EXACT alias hit — lambi windows ke liye (fuzzy yahan
    'ramesh ko 40' jaise nucshe nigal leta). Do hits = ambiguous, silent nahi."""
    ref = matcher.match_sku(name, conn, exact_only=True)
    if ref.status in ("resolved", "ambiguous"):
        return ref
    return None


def _sku_window_skip() -> set[str]:
    """'ka'/'pe'/'ko' kabhi item-naam ki shuruaat nahi — warna
    'tees rupaye ka switch' fuzzy se 'ka switch' ban jaata hai."""
    return (RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
            | set(PAY_WORDS) | WHEN_WORDS | set(LAST_RATE_HINTS)
            | set(matcher.STOPWORDS) | set(NUM_WORDS) | _FILLER
            | GOODS_TAIL_WORDS | {"aur", "phir", "ab", "toh"})


def _implied_qty(current_qty: float | None) -> float:
    """Bol diya, matra nahi — ek piece. Vyapar jaisa; 0 par pad atak jaata."""
    return float(current_qty) if current_qty is not None else 1.0


def _read_sku(toks: list[str], i: int, conn) -> tuple[SkuRef | None, int]:
    """Sabse lamba naam jeetta hai ('suraksha kavach', 'century 18mm 8x4')
    — 4/3-token windows EXACT alias par, phir fuzzy 2/1. Number kabhi
    swallow nahi hota."""
    if toks[i] in _sku_window_skip():
        return None, i
    for n in (4, 3):
        if i + n <= len(toks) and not any(
                _is_number_start(t) for t in toks[i:i + n]):
            win = _sku_exact(" ".join(toks[i:i + n]), conn)
            if win is not None:
                return win, i + n
    if i + 1 < len(toks) and not _is_number_start(toks[i + 1]) \
            and toks[i + 1] not in _sku_window_skip():
        two = matcher.match_sku(f"{toks[i]} {toks[i + 1]}", conn)
        if two.status in ("resolved", "ambiguous"):
            return two, i + 2
    one = matcher.match_sku(toks[i], conn)
    if one.status in ("resolved", "ambiguous"):
        return one, i + 1
    return None, i


def _flush(pending: list[SaudaLine], lines: list[SaudaLine],
           rate: float | None) -> None:
    """One bhav covers everything said since the last bhav — the lot."""
    for ln in pending:
        if rate is not None:
            ln.rate, ln.rate_source = rate, "spoken"
        lines.append(ln)
    pending.clear()


def _se_before_number(toks: list[str]) -> bool:
    """'mill se 100 bag…' — goods coming FROM someone is a purchase."""
    return any(toks[i] == "se" and i + 1 < len(toks)
               and _is_number_start(toks[i + 1])
               for i in range(len(toks)))


def _detect_money_move(toks: list[str], conn) -> tuple[str | None,
                                                      float | None,
                                                      str | None]:
    """Receipt / payment / contra detection. Returns (kind, amount, pay_tok).

    'ne … diye' = receipt; 'ko … diye' with no items = payment; bank +
    dale/jama = deposit; bank + nikaale = withdrawal (contra). Items or a
    rate marker in the sentence mean it is a goods sauda, not a money move.
    """
    has_bank = "bank" in toks
    withdraw = next((t for t in toks if t in CONTRA_WITHDRAW), None)
    deposit = next((t for t in toks if t in CONTRA_DEPOSIT), None)
    if has_bank and (withdraw or deposit):
        return "contra", _first_amount(toks), None

    given = any(t in GIVEN_WORDS for t in toks)
    came = any(t in CAME_WORDS for t in toks)
    jama = any(t in JAMA_WORDS for t in toks)
    paid = "bhugtan" in toks or "paid" in toks
    if not (given or came or jama or paid):
        return None, None, None
    # items or a bhav marker anywhere -> it is a goods sauda after all
    if any(t in RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM for t in toks):
        return None, None, None
    if _has_sku_word(toks, conn):
        return None, None, None

    # "harjot ko 600 mein dth di" — ko aur di ke BEECH item-noun hai to ye
    # GOODS hai, payment nahi (JTC-P galti se payment bana tha)
    given_i = next((i for i, t in enumerate(toks) if t in GIVEN_WORDS), None)
    if given is True and given_i is not None:
        anchor = next((toks.index(m) for m in ("ko", "ne") if m in toks), None)
        lo = (anchor + 1) if anchor is not None else 0
        between = [t for t in toks[lo:given_i]
                   if t.isalpha() and not _is_number_start(t)
                   and t not in RATE_MARKERS_AFTER_NUM
                   and t not in RATE_MARKERS_BEFORE_NUM
                   and t not in PAY_WORDS and t not in NUM_WORDS
                   and t not in _FILLER and t not in GOODS_TAIL_WORDS
                   and t not in ("ne", "ko")]
        if between:
            return None, None, None                 # goods sauda aage banega

    amount = _first_amount(toks)
    pay_tok = next((t for t in toks if t in PAY_WORDS), None)
    if has_bank and (withdraw or deposit):          # unreachable; kept explicit
        return "contra", amount, pay_tok
    if came or jama or paid:
        return "receipt", amount, pay_tok
    if "ne" in toks:
        return "receipt", amount, pay_tok
    if "ko" in toks:
        return "payment", amount, pay_tok
    return "receipt", amount, pay_tok               # bare 'diye': money came


def _first_amount(toks: list[str]) -> float | None:
    for i in range(len(toks)):
        val, ni = _read_number(toks, i)
        if val is not None and ni > i:
            return val
    return None


def _has_sku_word(toks: list[str], conn) -> bool:
    sku_words = {r["alias_norm"] for r in conn.execute(
        "SELECT alias_norm FROM aliases WHERE kind='sku'")}
    return any(matcher.norm(t) in sku_words for t in toks)


def _stock_out_utterance(toks: list[str]) -> bool:
    """'ye biscuit chala gaya' / 'nikal diya' — bina bill stock OUT."""
    j = " ".join(toks)
    if any(p in j for p in STOCK_OUT_PHRASES):
        return True
    for a, b in zip(toks, toks[1:]):
        if a in ("chala", "chal") and b in ("gaya", "gya"):
            return True
    return False


def _looks_priced_goods(toks: list[str]) -> bool:
    """Rate / cash / udhaar → ye BILL hai, silent stock-out nahi."""
    if any(t in PAY_WORDS for t in toks):
        return True
    if any(t in RATE_MARKERS_AFTER_NUM or t in RATE_MARKERS_BEFORE_NUM
           for t in toks):
        return True
    return False


def _gst_bill_flag(toks: list[str]) -> bool | None:
    """None = shop default (GST bill). False = kachcha / bina GST."""
    j = " ".join(toks)
    if any(p in j for p in ("bina gst", "without gst", "non gst")):
        return False
    if any(t in toks for t in ("kachcha", "kacha", "kaccha", "nongst")):
        return False
    if "gst bill" in j:
        return True
    return None


def fold_size_tokens(toks: list[str]) -> list[str]:
    """Plywood: '18mm 8 by 4' → '18mm 8x4' taaki 8 qty na ban jaaye."""
    clean: list[str] = []
    skip = 0
    for i, tok in enumerate(toks):
        if skip:
            skip -= 1
            continue
        if re.fullmatch(r"\d{1,2}mm", tok):
            clean.append(tok)
            rest = toks[i + 1:i + 4]
            if len(rest) == 3 and rest[0].isdigit() \
                    and rest[1] in ("by", "x") and rest[2].isdigit():
                clean.append(f"{rest[0]}x{rest[2]}")
                skip = 3
            continue
        clean.append(tok)
    return clean


def _looks_serial(tok: str) -> bool:
    """SN111, AB12-X, imei-356… — akshar+ank ka mila-jula code. Pure number,
    18mm/8x4 jaisi size, ya pure chhota shabd serial NAHI."""
    if len(tok) < 4 or tok.isdigit():
        return False
    if re.fullmatch(r"\d{1,3}(mm|cm|ft|ltr|kg)?", tok) or re.fullmatch(
            r"\d+x\d+", tok):
        return False
    return bool(_SERIAL_CODE.match(tok))


def _parse_stock(toks: list[str], conn) -> tuple[Sauda, list[str]]:
    """Stock utterance: slots uthao jo sunai de, baaki sawaal ban jaayenge.
    'Haier ki LED 2 piece serial SN111 SN222 stock me daalo'
    'Fortune tel 10 tin batch 2408 stock me'
    'Century 18mm 8 by 4, 20 sheet stock me'   (size naam ka hissa hai)
    'do bag kam nikla' (adjust — kam)"""
    sauda = Sauda()
    adjust = any(t in STOCK_ADJUST_STRONG for t in toks) \
        or _stock_out_utterance(toks)
    sauda.kind = "stock_adjust" if adjust else "stock_in"

    toks = fold_size_tokens(toks)

    qty: float | None = None
    unit: str | None = None
    item_toks: list[str] = []
    i = 0
    while i < len(toks):
        tok = toks[i]
        # MARKERS pehle — warna stopword check unko nigal jaata hai
        if tok in BATCH_MARKERS and i + 1 < len(toks):
            sauda.batch_code = toks[i + 1]
            i += 2
            continue
        if tok in EXPIRY_MARKERS:
            phrase = []
            j = i + 1
            while j < len(toks) and toks[j] not in STOCK_STOPWORDS \
                    and toks[j] not in STOCK_IN_WORDS and len(phrase) < 3:
                phrase.append(toks[j])
                j += 1
            sauda.expiry = " ".join(phrase)
            i = j
            continue
        if tok in SERIAL_MARKERS:
            j = i + 1
            while j < len(toks) and toks[j] not in STOCK_STOPWORDS \
                    and toks[j] not in STOCK_IN_WORDS \
                    and not _is_number_start(toks[j]):
                sauda.serials.append(toks[j])
                j += 1
            i = j
            continue
        if tok in BRAND_MARKERS and i + 1 < len(toks):
            sauda.brand = toks[i + 1]
            i += 2
            continue
        if tok in MODEL_MARKERS and i + 1 < len(toks):
            sauda.model = toks[i + 1]
            i += 2
            continue
        if tok == "ki" and i > 0 and toks[i - 1] not in UNIT_WORDS \
                and not _is_number_start(toks[i - 1]):
            sauda.brand = toks[i - 1]                    # "Haier ki LED"
            if item_toks and item_toks[-1] == toks[i - 1]:
                item_toks.pop()
            i += 1
            continue
        if tok in UNIT_WORDS:
            unit = unit or tok
            i += 1
            continue
        if tok in STOCK_STOPWORDS or tok in STOCK_IN_WORDS:
            i += 1
            continue
        if _is_number_start(tok):
            if qty is None:
                val, ni = _read_number(toks, i)   # ni ABSOLUTE index hai
                if val is not None:
                    qty = val
                    i = ni
                    continue
            i += 1
            continue
        if _looks_serial(tok):
            sauda.serials.append(tok)
            i += 1
            continue
        item_toks.append(tok)
        i += 1

    qty = qty or 0.0
    if adjust:
        qty = abs(qty) if qty else 1.0       # "chala gaya" = 1 piece OUT
        qty = -qty
    name = " ".join(item_toks[:4])
    if not name and unit:
        name, unit = unit, None              # "2 bag chala gaya" — bag hi maal
    if sauda.brand and sauda.brand not in name:
        name = (sauda.brand + " " + name).strip()
    sauda.lines = [SaudaLine(raw_name=name or "(saman?)", qty=qty, unit=unit)]
    conf = 0.5 + (0.15 if qty else 0.0) + (0.15 if name else 0.0) \
        + (0.1 if bool(sauda.batch_code or sauda.serials) else 0.0)
    sauda.confidence = round(min(conf, 0.95), 2)
    questions: list[str] = []
    if not name:
        questions.append("kya saaman? naam bolo.")
    if qty == 0:
        questions.append("kitna stock? gin ke bolo.")
    return sauda, questions


def parse(text: str, conn) -> tuple[Sauda, list[str]]:
    """Utterance in, sauda + open questions out. Zero network here.

    Money moves (receipt/payment/contra) are detected first — a wrong stamp
    is worse than a question. Goods saudas follow: sale, return, purchase,
    purchase_return by direction words ('se' = came from, 'ko' + vapas =
    went back to the supplier).
    """
    toks = fold_size_tokens(_tokens(text))
    sauda = Sauda()

    # stock pehle — "stock me daalo" / "2 biscuit chala gaya"
    # priced sale ("30 pe cash") ko silent stock-out nahi banao
    stock_marked = bool(STOCK_WORDS & set(toks)
                        or STOCK_ADJUST_STRONG & set(toks))
    stock_out = _stock_out_utterance(toks)
    if stock_marked or (stock_out and not _looks_priced_goods(toks)):
        return _parse_stock(toks, conn)

    kind, amount, pay_tok = _detect_money_move(toks, conn)

    if kind == "contra":
        sauda.kind = "contra"
        sauda.amount = amount
        # pay_mode names the drawer the money LEFT: deposit -> cash,
        # withdrawal -> bank. dibiya reads it exactly that way.
        sauda.pay_mode = "bank" if any(t in CONTRA_WITHDRAW for t in toks) \
            else "cash"
        conf = 0.55 + (0.2 if amount is not None else 0.0) + 0.1
        sauda.confidence = round(min(conf, 0.95), 2)
        questions = [] if amount is not None else ["Kitni rakam? Bolo ya likho."]
        return sauda, questions

    if kind in ("receipt", "payment"):
        sauda.kind = kind
        sauda.amount = amount
        if pay_tok:
            sauda.pay_mode = PAY_WORDS[pay_tok]
        move_stripped = [t for t in toks
                         if t not in MONEY_MOVE_WORDS and t != "bank"]
        party, rest = _find_party(move_stripped, conn)
        sauda.party = party
        conf = 0.35 + (0.25 if amount is not None else 0.0)
        if party.status == "resolved":
            conf += 0.2
        if pay_tok:
            conf += 0.15
        sauda.confidence = round(min(conf, 0.95), 2)
        questions = []
        if amount is None:
            questions.append("Kitni rakam? Bolo ya likho.")
        if party.status == "ambiguous":
            names = " / ".join(c.name for c in party.candidates)
            questions.append(f"Kaunsa '{party.raw}'? — {names}")
        elif party.status == "unresolved":
            label = (party.raw.title() if party.raw else "") \
                or party.name or "party"
            questions.append(f"'{label}' ye kaun? Party chuno ya nayi banao.")
        return sauda, questions

    # ---- goods path --------------------------------------------------------
    is_return_word = any(t in RETURN_WORDS for t in toks)
    purchase_signal = bool(PURCHASE_WORDS & set(toks)) or _se_before_number(toks)
    ko_qty = any(toks[i] == "ko" and i + 1 < len(toks)
                 and _is_number_start(toks[i + 1])
                 for i in range(len(toks)))

    if is_return_word:
        sauda.kind = "purchase_return" if (purchase_signal or ko_qty) else "return"
    elif purchase_signal:
        sauda.kind = "purchase"
    else:
        sauda.kind = "sale"
    toks = [t for t in toks if t not in RETURN_WORDS]

    gst_flag = _gst_bill_flag(toks)
    if gst_flag is not None:
        sauda.gst_bill = gst_flag
        toks = [t for t in toks if t not in GST_BILL_STOP]
        if gst_flag is False:
            sauda.notes = ((sauda.notes + " " if sauda.notes else "")
                           + "kachcha / bina GST").strip()

    party, toks = _find_party(toks, conn)
    sauda.party = party

    pay_hits = [t for t in toks if t in PAY_WORDS]
    stated_pay = pay_hits[0] if pay_hits else None
    if stated_pay:
        sauda.pay_mode = PAY_WORDS[stated_pay]

    wanted_last_rate = any(
        tok == "rate" and any(h in toks[i:i + 4] for h in LAST_RATE_HINTS)
        for i, tok in enumerate(toks)
    ) or any(tok in LAST_RATE_HINTS and toks[i - 1] == "rate"
             for i, tok in enumerate(toks) if i > 0)

    when = [t for t in toks if t in WHEN_WORDS]
    if wanted_last_rate:
        when = [w for w in when if w != "kal"]      # "rate kal wala" is not delivery
    sauda.promised_when = " ".join(when[:3])

    hitches = [t for t in toks if any(h in t for h in HITCH_WORDS)]
    if hitches:
        sauda.notes = " ".join(hitches)

    lines: list[SaudaLine] = []
    pending: list[SaudaLine] = []
    current_qty: float | None = None
    standalone_rate: float | None = None   # "600 rupaye mein ek chiller di"
    i = 0
    while i < len(toks):
        tok = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else ""

        if tok in RATE_MARKERS_BEFORE_NUM and _is_number_start(nxt):
            val, ni = _read_number(toks, i + 1)
            if pending:
                _flush(pending, lines, val)
            else:
                standalone_rate = val
            i = ni
            continue

        # shabdon wale number ("chhe sau", "do bag") — digits jaisa hi
        if tok in NUM_WORDS and current_qty is None:
            val, ni = _read_number(toks, i)
            if val is None:
                i += 1
                continue
            after = toks[ni] if ni < len(toks) else ""
            if after in RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM:
                if pending:
                    _flush(pending, lines, val)
                else:
                    standalone_rate = val
                i = ni + (1 if after in RATE_MARKERS_AFTER_NUM else 0)
                continue
            if after and (after.isalpha() or _is_number_start(after)):
                current_qty = val
                i = ni
                continue
            i = ni
            continue

        if _is_number_start(tok):
            # barcode scan: 8–14 digits that match a SKU are saaman, not qty
            if tok.isdigit() and 8 <= len(tok) <= 14:
                bar = matcher.match_sku(tok, conn)
                if bar.status == "resolved":
                    rate = standalone_rate
                    standalone_rate = None
                    pending.append(SaudaLine(
                        raw_name=tok, qty=_implied_qty(current_qty),
                        unit=bar.unit, rate=rate,
                        rate_source="spoken" if rate is not None else None))
                    current_qty = None
                    i += 1
                    continue
            val, ni = _read_number(toks, i)
            after = toks[ni] if ni < len(toks) else ""
            if after in RATE_MARKERS_AFTER_NUM:            # "380 pe"
                if pending:
                    _flush(pending, lines, val)
                else:
                    standalone_rate = val
                i = ni + 1
                continue
            if after in RATE_MARKERS_BEFORE_NUM:           # "380 @", "1500 rate"
                if pending:
                    _flush(pending, lines, val)
                else:
                    standalone_rate = val
                i = ni
                continue
            # A word in item position (known OR not yet in the kitab) makes
            # this number a qty — "40 bag", but also "2 chattai (?)".
            after_item = (
                after.isalpha()
                and after not in RATE_MARKERS_AFTER_NUM
                | RATE_MARKERS_BEFORE_NUM | set(PAY_WORDS) | WHEN_WORDS
                | set(LAST_RATE_HINTS) | RETURN_WORDS
            )
            if (after and matcher.match_sku(after, conn).status == "resolved") \
                    or after_item:
                current_qty = val
                i = ni
                continue
            if pending:                                    # trailing bare rate: "2 box 1500 cash"
                _flush(pending, lines, val)
                i = ni
                continue
            current_qty = None                             # stray number
            i = ni
            continue

        if _looks_serial(tok):
            from app import stock as stockmod
            hits = stockmod.in_serials_named(conn, tok)
            if len(hits) == 1:
                sid = hits[0]["sku_id"]
                srow = conn.execute(
                    "SELECT name, unit FROM skus WHERE id = ?", (sid,)
                ).fetchone()
                raw = srow["name"] if srow else tok
                unit = srow["unit"] if srow else None
                rate = standalone_rate
                standalone_rate = None
                sauda.serials.append(hits[0]["serial_code"])
                pending.append(SaudaLine(
                    raw_name=raw, qty=_implied_qty(current_qty),
                    unit=unit, rate=rate,
                    rate_source="spoken" if rate is not None else None))
                current_qty = None
                i += 1
                continue

        sku, ni = _read_sku(toks, i, conn)
        if sku is not None:
            raw = " ".join(toks[i:ni])
            rate = standalone_rate                  # "600 mein ek chiller"
            standalone_rate = None
            pending.append(SaudaLine(raw_name=raw, qty=_implied_qty(current_qty),
                                     unit=sku.unit, rate=rate,
                                     rate_source="spoken" if rate is not None
                                     else None))
            current_qty = None
            i = ni
            continue

        # An unknown phrase where an item belongs ("ever ready ki torch",
        # "2 chattai") — multi-word + brand glue; '+ naya banao' baad me.
        if current_qty is not None and tok.isalpha() and tok not in (
            RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
            | set(PAY_WORDS) | WHEN_WORDS | set(LAST_RATE_HINTS)
            | GOODS_TAIL_WORDS | _PARTY_HONOR | {"ko", "ne"}
        ):
            stop = (
                RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
                | set(PAY_WORDS) | WHEN_WORDS | set(LAST_RATE_HINTS)
                | GOODS_TAIL_WORDS | _PARTY_HONOR | set(GIVEN_WORDS)
                | set(NUM_WORDS) | {"ko", "ne", "aur", "phir", "baad",
                                    "rupaye", "rupaya", "rupee", "rupees", "rs"}
            )
            parts = [tok]
            j = i + 1
            while j < len(toks):
                t2 = toks[j]
                if t2 in ("ki", "ka", "ke") and j + 1 < len(toks) \
                        and toks[j + 1].isalpha() and toks[j + 1] not in stop:
                    j += 1
                    continue
                if not t2.isalpha() or t2 in stop or _is_number_start(t2):
                    break
                parts.append(t2)
                j += 1
            raw = _glue_brand_parts(parts)
            rate = standalone_rate
            standalone_rate = None
            pending.append(SaudaLine(raw_name=raw, qty=_implied_qty(current_qty),
                                     rate=rate,
                                     rate_source="spoken" if rate is not None
                                     else None))
            current_qty = None
            i = j
            continue

        i += 1

    _flush(pending, lines, None)                           # no bhav heard for the tail

    # "ramesh ne 5000 di/diya" — koi saaman nahi, 'ne' + diya = RECEIPT
    if (sauda.kind == "sale" and not lines and not pending and sauda.party.raw
        and {"di", "diya", "diye"} & set(toks)
        and ("ne" in toks or (sauda.party.raw or "").endswith(" ne"))):
        amount = standalone_rate if standalone_rate is not None else current_qty
        if amount:
            sauda.kind = "receipt"
            sauda.amount = amount
            sauda.confidence = round(min(sauda.confidence + 0.2, 0.95), 2)
            return sauda, []

    # goods sauda kabhi zero-line NAHI lautega — Vyapar jaisa: hamesha ek
    # row, warna papa ji theek hi nahi kar sakta
    if sauda.kind in GOODS_KINDS and not lines:
        skipset = (RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
                   | set(PAY_WORDS) | WHEN_WORDS | set(LAST_RATE_HINTS)
                   | set(matcher.STOPWORDS) | set(NUM_WORDS) | _FILLER
                   | GOODS_TAIL_WORDS | {"aur", "phir", "ab", "toh"})
        nouns = [t for t in toks if t.isalpha() and t not in skipset
                 and t not in (sauda.party.raw or "").split()]
        lines.append(SaudaLine(
            raw_name=" ".join(nouns[:2]) or "(saman?)",
            qty=current_qty or 1.0,
            rate=standalone_rate,
            rate_source="spoken" if standalone_rate is not None else None))
        current_qty = None

    for ln in lines:
        ln.wanted_last_rate = wanted_last_rate
    sauda.lines = lines
    if wanted_last_rate:
        sauda.notes = (sauda.notes + " " if sauda.notes else "") + "rate: kal wala"

    conf = 0.35
    if sauda.party.status == "resolved":
        conf += 0.35
    if lines and all(ln.qty > 0 for ln in lines):
        conf += 0.15
    if lines and all(ln.rate is not None for ln in lines):
        conf += 0.15
    if stated_pay:
        conf += 0.10
    sauda.confidence = round(min(conf, 0.95), 2)

    questions: list[str] = []
    if sauda.party.status == "ambiguous":
        names = " / ".join(c.name for c in sauda.party.candidates)
        questions.append(f"Kaunsa '{sauda.party.raw}'? — {names}")
    elif sauda.party.status == "unresolved":
        from app.extract import needs_party_ledger
        if needs_party_ledger(sauda):
            label = (sauda.party.raw.title() if sauda.party.raw else "") \
                or sauda.party.name or "party"
            questions.append(f"'{label}' ye kaun? Party chuno ya nayi banao.")
    for ln in lines:
        if ln.qty <= 0:
            questions.append(f"'{ln.raw_name}' ki matra (qty)?")
    return sauda, questions
