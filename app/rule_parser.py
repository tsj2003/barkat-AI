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
from app.models import PartyRef, Sauda, SaudaLine, SkuRef

_DIGIT = re.compile(r"^\d+(?:\.\d+)?$")

NUM_WORDS = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5,
    "paanch": 5, "chhah": 6, "cheh": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14,
    "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19,
    "bees": 20, "ikis": 21, "baais": 22, "teis": 23, "chaubees": 24,
    "pachchees": 25, "chhabbees": 26, "sattaais": 27, "atthaais": 28,
    "unatis": 29, "tees": 30, "tis": 30, "chalees": 40, "chalis": 40,
    "pachaas": 50, "pachas": 50, "saath": 60, "sattar": 70, "assi": 80,
    "nabbe": 90, "sau": 100, "hazaar": 1000, "hajar": 1000,
}
# dedh sau = 150, dhaai sau = 250, paune chaar sau = 375, sava paanch sau = 525
MULT_MODS = {"dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "paune": -0.25, "sava": 0.25}
HALF = {"aadha": 0.5, "adha": 0.5}

RETURN_WORDS = {"return", "wapas", "vapas", "lauta", "lautaya"}
PRONOUN_PARTY = {"usko", "uske", "unko", "unke", "unki", "isko", "uska"}

# ---- money moves (receipt / payment / contra) -----------------------------
# "Ramesh ne 5000 diye" = receipt;  "Ramesh ko 3000 diye" (no items) = payment;
# "50 hazaar bank mein dale" = contra deposit; "bank se nikaale" = withdrawal.
GIVEN_WORDS = {"diye", "diya"}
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
RATE_MARKERS_AFTER_NUM = {"pe", "per"}
RATE_MARKERS_BEFORE_NUM = {"@", "rs", "rate", "bhav", "dam"}
LAST_RATE_HINTS = ("kal", "purana", "purane", "wahi", "same", "last", "pehle")
WHEN_WORDS = {"kal", "aaj", "parso", "agle", "hafte"}
HITCH_WORDS = ("sample", "freight", "transport", "bhatta", "kaccha")


def _tokens(text: str) -> list[str]:
    t = text.lower().replace("₹", " rs ").replace("rs.", " rs ")
    t = re.sub(r"[,\?!;—]", " ", t)
    return t.split()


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


def _find_party(toks: list[str], conn) -> tuple[PartyRef, list[str]]:
    """Longest valid alias window wins; matched words leave the stream.
    A valid span holds no numbers and no sku words — 'bag Ramesh' is an
    item and a party, never one name."""
    sku_words = {r["alias_norm"] for r in conn.execute(
        "SELECT alias_norm FROM aliases WHERE kind='sku'")}
    for size in (3, 2, 1):
        for start in range(0, len(toks) - size + 1):
            span = toks[start:start + size]
            if any(_is_number_start(t) for t in span):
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
    # No alias, no pronoun: the first plain noun is probably who it's for.
    # Keep the name so the question can say 'Mahesh' instead of 'party'.
    # Postpositions and markers are never names — 'pe' is not a Ramesh.
    skip = (
        PRONOUN_PARTY | set(PAY_WORDS) | RETURN_WORDS | WHEN_WORDS
        | set(LAST_RATE_HINTS) | RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
        | set(matcher.STOPWORDS)
        | {"aur", "phir", "ab", "toh", "wala", "wali"}
    )
    for i, tok in enumerate(toks):
        if (_is_number_start(tok) or not tok.isalpha()
                or matcher.norm(tok) in sku_words or tok in skip):
            continue
        return PartyRef(raw=tok, name=tok.title(), status="unresolved"), \
            toks[:i] + toks[i + 1:]
    return PartyRef(raw="", name="(party?)", status="unresolved"), toks


def _read_sku(toks: list[str], i: int, conn) -> tuple[SkuRef | None, int]:
    """Two-word sku name first ('suraksha kavach'), never swallowing numbers."""
    if i + 1 < len(toks) and not _is_number_start(toks[i + 1]):
        two = matcher.match_sku(f"{toks[i]} {toks[i + 1]}", conn)
        if two.status == "resolved":
            return two, i + 2
    one = matcher.match_sku(toks[i], conn)
    if one.status == "resolved":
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


def parse(text: str, conn) -> tuple[Sauda, list[str]]:
    """Utterance in, sauda + open questions out. Zero network here.

    Money moves (receipt/payment/contra) are detected first — a wrong stamp
    is worse than a question. Goods saudas follow: sale, return, purchase,
    purchase_return by direction words ('se' = came from, 'ko' + vapas =
    went back to the supplier).
    """
    toks = _tokens(text)
    sauda = Sauda()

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
    i = 0
    while i < len(toks):
        tok = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else ""

        if tok in RATE_MARKERS_BEFORE_NUM and _is_number_start(nxt):
            val, ni = _read_number(toks, i + 1)
            _flush(pending, lines, val)
            i = ni
            continue

        if _is_number_start(tok):
            val, ni = _read_number(toks, i)
            after = toks[ni] if ni < len(toks) else ""
            if after in RATE_MARKERS_AFTER_NUM:            # "380 pe"
                _flush(pending, lines, val)
                i = ni + 1
                continue
            if after in RATE_MARKERS_BEFORE_NUM:           # "380 @", "1500 rate"
                _flush(pending, lines, val)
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

        sku, ni = _read_sku(toks, i, conn)
        if sku is not None:
            raw = " ".join(toks[i:ni])
            pending.append(SaudaLine(raw_name=raw, qty=current_qty or 0.0,
                                     unit=sku.unit))
            current_qty = None
            i = ni
            continue

        # An unknown word sitting where an item belongs ("2 chattai") becomes
        # an unlisted line — the owner sees '(?)' and can '+ naya banao' it.
        if current_qty is not None and tok.isalpha() and tok not in (
            RATE_MARKERS_AFTER_NUM | RATE_MARKERS_BEFORE_NUM
            | set(PAY_WORDS) | WHEN_WORDS | set(LAST_RATE_HINTS)
        ):
            pending.append(SaudaLine(raw_name=tok, qty=current_qty or 0.0))
            current_qty = None

        i += 1

    _flush(pending, lines, None)                           # no bhav heard for the tail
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
        label = (sauda.party.raw.title() if sauda.party.raw else "") \
            or sauda.party.name or "party"
        questions.append(f"'{label}' ye kaun? Party chuno ya nayi banao.")
    for ln in lines:
        if ln.qty <= 0:
            questions.append(f"'{ln.raw_name}' ki matra (qty)?")
    return sauda, questions
