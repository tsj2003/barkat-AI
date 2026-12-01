"""Inclusive plans. A higher plan contains every feature below it.

The modules on a card are part of that plan's price. Barkat extras
(khata, offline bills, quotations, e-invoice, e-way) are included too.
They are not a second bill.
"""
from __future__ import annotations

from app import accounts

# Stored ids. "shop" is the free plan so existing dukaan stay on it.
_RANK = {"shop": 0, "starter": 1, "business": 2, "enterprise": 3}

ALIASES = {
    "shop": "shop",
    "free": "shop",
    "starter": "starter",
    "gst_pro": "business",
    "business": "business",
    "business_pro": "business",
    "enterprise": "enterprise",
}

# branches / users: None means no cap. Bills are not metered.
_LIMITS = {
    "shop": {"branches": 1, "users": 5, "invoices": None},
    "starter": {"branches": 5, "users": 10, "invoices": None},
    "business": {"branches": 15, "users": 50, "invoices": None},
    "enterprise": {"branches": None, "users": None, "invoices": None},
}

_PRICE = {"shop": 0, "starter": 749, "business": 1699, "enterprise": 4999}

# Feature flags the server actually checks, plus the labels on the card.
# min rank: the plan where this becomes included. Higher plans keep it.
_FEATURES: tuple[tuple[str, int], ...] = (
    ("basic_billing", 0),
    ("reports", 0),
    ("expense", 0),
    ("voice", 0),
    ("ai", 0),
    ("ocr", 0),
    ("accounting", 0),
    ("pos", 0),
    ("sync", 0),
    ("barcode", 0),
    ("gst", 0),
    ("inventory", 0),
    ("whatsapp", 0),
    ("khata", 0),
    ("offline", 0),
    ("quotations", 0),
    ("einvoice", 0),
    ("eway", 0),
    ("staff", 1),
    ("multi_branch", 1),
    ("multi_user", 1),
    ("gst_reports", 2),
    ("advanced_reports", 2),
    ("recurring", 2),
    ("priority_support", 2),
    ("loyalty", 3),
    ("communication", 3),
    ("account_manager", 3),
)


def _copy(en: str, hi: str, hinglish: str) -> dict[str, str]:
    return {"en": en, "hi": hi, "hinglish": hinglish}


# Included modules, in card order. extra=True is a Barkat module SpeakBill
# does not sell on that row.
_MODULES: tuple[dict, ...] = (
    {"id": "expense", "rank": 0, "extra": False, **_copy(
        "Expense tracking", "खर्चा", "Kharcha")},
    {"id": "voice", "rank": 0, "extra": False, **_copy(
        "Voice billing", "आवाज़ से बिल", "Awaaz se bill")},
    {"id": "ocr", "rank": 0, "extra": False, **_copy(
        "AI bill scan", "बिल स्कैन", "Bill scan")},
    {"id": "accounting", "rank": 0, "extra": False, **_copy(
        "Accounting", "हिसाब", "Hisaab")},
    {"id": "pos", "rank": 0, "extra": False, **_copy(
        "POS on phone, web, and desktop browser",
        "फोन, वेब और डेस्कटॉप ब्राउज़र पर बिल",
        "Phone, web, aur desktop browser par bill")},
    {"id": "barcode", "rank": 0, "extra": False, **_copy(
        "Barcode scanning", "बारकोड", "Barcode")},
    {"id": "gst", "rank": 0, "extra": True, **_copy(
        "GST billing", "GST बिल", "GST bill")},
    {"id": "inventory", "rank": 0, "extra": False, **_copy(
        "Product and inventory", "सामान और स्टॉक", "Samaan aur stock")},
    {"id": "whatsapp", "rank": 0, "extra": False, **_copy(
        "WhatsApp bill, ready to open",
        "WhatsApp बिल, खोलने को तैयार",
        "WhatsApp bill, kholne ko taiyar")},
    {"id": "khata", "rank": 0, "extra": True, **_copy(
        "Khata", "खाता", "Khata")},
    {"id": "offline", "rank": 0, "extra": True, **_copy(
        "Offline billing", "बिना नेट के बिल", "Bina net ke bill")},
    {"id": "quotations", "rank": 0, "extra": True, **_copy(
        "Quotations", "कोटेशन", "Quotation")},
    {"id": "einvoice", "rank": 0, "extra": True, **_copy(
        "E-invoice when the portal returns an IRN",
        "ई-इनवॉइस, जब पोर्टल IRN दे",
        "E-invoice, jab portal IRN de")},
    {"id": "eway", "rank": 0, "extra": True, **_copy(
        "E-way bill when the portal returns a number",
        "ई-वे बिल, जब पोर्टल नंबर दे",
        "E-way bill, jab portal number de")},
    {"id": "staff", "rank": 1, "extra": False, **_copy(
        "Branches and staff", "शाखा और स्टाफ", "Branch aur staff")},
    {"id": "gst_reports", "rank": 2, "extra": False, **_copy(
        "GST reports", "GST रिपोर्ट", "GST report")},
    {"id": "recurring", "rank": 2, "extra": False, **_copy(
        "Recurring bills (draft, then HAAN)",
        "बार-बार वाला बिल (ड्राफ्ट, फिर हाँ)",
        "Bar-bar wala bill (draft, phir HAAN)")},
    {"id": "priority_support", "rank": 2, "extra": False, **_copy(
        "Priority support", "प्राथमिक सहायता", "Pehle support")},
    {"id": "loyalty", "rank": 3, "extra": False, **_copy(
        "Loyalty points", "लॉयल्टी अंक", "Loyalty points")},
    {"id": "communication", "rank": 3, "extra": False, **_copy(
        "Customer messages", "ग्राहक संदेश", "Customer message")},
    {"id": "account_manager", "rank": 3, "extra": False, **_copy(
        "Account desk included", "अकाउंट डेस्क शामिल", "Account desk shamil")},
)

_HIGHLIGHTS: dict[str, tuple[dict[str, str], ...]] = {
    "shop": (
        _copy("Basic invoicing", "सादा बिल", "Basic bill"),
        _copy("1 branch", "1 शाखा", "1 branch"),
        _copy("Standard reports", "सामान्य रिपोर्ट", "Standard report"),
        _copy("Up to 5 people", "5 लोगों तक", "5 log tak"),
    ),
    "starter": (
        _copy("AI voice billing", "AI आवाज़ से बिल", "AI awaaz se bill"),
        _copy("POS on phone, web, and desktop browser",
              "फोन, वेब और डेस्कटॉप ब्राउज़र पर बिल",
              "Phone, web, aur desktop browser par bill"),
        _copy("5 branches", "5 शाखा", "5 branch"),
        _copy("10 people", "10 लोग", "10 log"),
        _copy("Sync on every signed-in device",
              "जिस डिवाइस पर लॉगिन हो, वहीं हिसाब",
              "Jis device par login ho, wahi hisaab"),
        _copy("Barcode scanning", "बारकोड", "Barcode"),
        _copy("GST billing", "GST बिल", "GST bill"),
        _copy("Product and inventory", "सामान और स्टॉक", "Samaan aur stock"),
    ),
    "business": (
        _copy("WhatsApp bill, ready to open",
              "WhatsApp बिल, खोलने को तैयार",
              "WhatsApp bill, kholne ko taiyar"),
        _copy("GST reports", "GST रिपोर्ट", "GST report"),
        _copy("Priority support", "प्राथमिक सहायता", "Pehle support"),
        _copy("15 branches", "15 शाखा", "15 branch"),
        _copy("50 people", "50 लोग", "50 log"),
        _copy("Recurring bills stay drafts until HAAN",
              "दोहरा बिल हाँ से पहले ड्राफ्ट रहता है",
              "Dohera bill HAAN se pehle draft rehta hai"),
    ),
    "enterprise": (
        _copy("Everything in Business Pro",
              "Business Pro की हर चीज़",
              "Business Pro ki har cheez"),
        _copy("Branches and people are unlimited",
              "शाखा और लोग बिना सीमा",
              "Branch aur log bina limit"),
        _copy("Bills are not charged per invoice",
              "बिल पर अलग शुल्क नहीं",
              "Bill par alag shulk nahi"),
        _copy("Loyalty points", "लॉयल्टी अंक", "Loyalty points"),
        _copy("Customer messages", "ग्राहक संदेश", "Customer message"),
        _copy("Account desk included", "अकाउंट डेस्क शामिल", "Account desk shamil"),
    ),
}

_NAMES = {
    "shop": _copy("Free Forever", "हमेशा मुफ़्त", "Hamesha free"),
    "starter": _copy("Starter Plus", "स्टार्टर प्लस", "Starter Plus"),
    "business": _copy("Business Pro", "बिज़नेस प्रो", "Business Pro"),
    "enterprise": _copy("Enterprise", "एंटरप्राइज़", "Enterprise"),
}


class PlanError(Exception):
    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


def resolve(plan: str) -> str:
    key = (plan or "").strip().lower()
    if key not in ALIASES:
        raise PlanError("ye plan nahi hai")
    return ALIASES[key]


def rank_of(plan: str) -> int:
    try:
        return _RANK[resolve(plan)]
    except PlanError:
        return 0


def features_of(plan: str) -> set[str]:
    rank = rank_of(plan)
    return {name for name, min_rank in _FEATURES if rank >= min_rank}


def limits_for(plan: str) -> dict:
    try:
        key = resolve(plan)
    except PlanError:
        key = "shop"
    return dict(_LIMITS[key])


def yearly_rupees(monthly: int) -> int:
    """20% off the monthly price, as a whole-rupee monthly equivalent."""
    return (int(monthly) * 4) // 5


def _modules_for(plan: str) -> list[dict]:
    rank = rank_of(plan)
    out = []
    for row in _MODULES:
        if row["rank"] > rank:
            continue
        out.append({
            "id": row["id"],
            "extra": row["extra"],
            "en": row["en"],
            "hi": row["hi"],
            "hinglish": row["hinglish"],
        })
    return out


def describe(plan: str) -> dict:
    key = resolve(plan) if (plan or "").strip().lower() in ALIASES else "shop"
    monthly = _PRICE[key]
    limits = dict(_LIMITS[key])
    return {
        "id": key,
        "name": dict(_NAMES[key]),
        "monthly_rupees": monthly,
        "yearly_rupees": yearly_rupees(monthly),
        "save_percent": 0 if monthly == 0 else 20,
        "limits": limits,
        "badge": "forever" if key == "shop" else ("best" if key == "business" else ""),
        "highlights": [dict(item) for item in _HIGHLIGHTS[key]],
        "modules": _modules_for(key),
        "features": sorted(features_of(key)),
    }


def catalog() -> list[dict]:
    return [describe(plan) for plan in ("shop", "starter", "business", "enterprise")]


def of_slug(slug: str) -> dict:
    row = accounts.subscription_of(slug) if slug else None
    raw = (row.get("plan") if row else "shop") or "shop"
    status = (row.get("status") if row else "active") or "active"
    try:
        key = resolve(raw)
    except PlanError:
        key = "shop"
    card = describe(key)
    return {
        "plan": key,
        "status": status,
        "features": card["features"] if status == "active" else [],
        "limits": card["limits"] if status == "active" else {
            "branches": 0, "users": 0, "invoices": 0,
        },
        "monthly_rupees": card["monthly_rupees"],
        "yearly_rupees": card["yearly_rupees"],
    }


def allows(slug: str, feature: str) -> bool:
    sub = of_slug(slug)
    if sub["status"] != "active":
        return False
    return feature in features_of(sub["plan"])


def assert_under(slug: str, kind: str, current: int) -> None:
    """Refuse another branch or user once the plan's included cap is full."""
    cap = of_slug(slug)["limits"].get(kind)
    if cap is None:
        return
    if current >= int(cap):
        if kind == "branches":
            raise PlanError(f"is plan mein {cap} branch tak")
        raise PlanError(f"is plan mein {cap} log tak")
