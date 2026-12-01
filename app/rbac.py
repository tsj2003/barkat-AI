"""RBAC. Role from authenticated shop_users — never from the browser body."""
from __future__ import annotations

from fastapi import HTTPException, Request

ROLES = (
    "OWNER", "ADMIN", "ACCOUNTANT", "MUNIM", "SALES",
    "PURCHASE", "INVENTORY", "VIEWER", "CA",
)

_ALL = {
    "invoice.create", "invoice.edit", "invoice.finalize", "invoice.cancel",
    "invoice.export",
    "purchase.create", "purchase.edit",
    "payment.create", "receipt.create",
    "khata.view", "khata.edit",
    "inventory.view", "inventory.adjust",
    "gst.view", "gst.manage",
    "einvoice.view", "einvoice.generate", "einvoice.cancel",
    "eway.view", "eway.generate",
    "gstin.manage", "provider.manage", "credentials.manage",
    "users.manage", "roles.manage", "audit.view",
    "dibiya.close",
    "quotation.create", "quotation.convert",
    "expense.manage",
}

_PER_ROLE: dict[str, set[str]] = {
    "OWNER": set(_ALL),
    "ADMIN": set(_ALL) - {"credentials.manage"},
    "ACCOUNTANT": {
        "invoice.export", "khata.view", "gst.view", "gst.manage",
        "einvoice.view", "eway.view", "audit.view", "dibiya.close",
        "expense.manage",
    },
    "MUNIM": {
        "invoice.create", "invoice.edit", "invoice.finalize", "invoice.cancel",
        "payment.create", "receipt.create", "khata.view", "khata.edit",
        "inventory.view", "gst.view", "dibiya.close",
        "quotation.create", "quotation.convert",
        "expense.manage",
    },
    "SALES": {
        "invoice.create", "invoice.edit", "invoice.finalize",
        "payment.create", "khata.view", "inventory.view",
        "quotation.create", "quotation.convert",
    },
    "PURCHASE": {
        "purchase.create", "purchase.edit", "inventory.view", "inventory.adjust",
        "expense.manage",
    },
    "INVENTORY": {"inventory.view", "inventory.adjust"},
    "VIEWER": {"khata.view", "inventory.view", "gst.view", "einvoice.view", "eway.view"},
    "CA": {"invoice.export", "gst.view", "einvoice.view", "eway.view", "audit.view"},
}

# method + path prefix → permission. GET is open to any logged-in shop user.
_WRITES: list[tuple[str, str, str]] = [
    ("POST", "/api/hear", "invoice.create"),
    ("POST", "/api/transcribe", "invoice.create"),
    ("POST", "/api/drafts/", "invoice.edit"),
    ("POST", "/api/bills/", "invoice.edit"),
    ("POST", "/api/quotations", "quotation.create"),
    ("POST", "/api/sync/push", "invoice.create"),
    ("POST", "/api/skus", "inventory.adjust"),
    ("POST", "/api/stock/adjust", "inventory.adjust"),
    ("POST", "/api/stock/photo", "inventory.adjust"),
    ("POST", "/api/stock/transfer", "inventory.adjust"),
    ("POST", "/api/stock/parse", "inventory.adjust"),
    ("POST", "/api/godowns", "inventory.adjust"),
    ("DELETE", "/api/godowns", "inventory.adjust"),
    ("POST", "/api/parties", "khata.edit"),
    ("POST", "/api/ocr/read", "invoice.create"),
    ("POST", "/api/ocr", "invoice.create"),
    ("POST", "/api/dibiya/close", "dibiya.close"),
    ("POST", "/api/munim", "khata.view"),
    ("POST", "/api/gstin", "gstin.manage"),
    ("POST", "/api/compliance/gstin", "gstin.manage"),
    ("POST", "/api/compliance/secret", "credentials.manage"),
    ("POST", "/api/compliance/otp", "gstin.manage"),
    ("POST", "/api/compliance/auth", "gstin.manage"),
    ("POST", "/api/compliance/jobs", "einvoice.generate"),
    ("POST", "/api/einvoice/", "einvoice.generate"),
    ("POST", "/api/eway", "eway.generate"),
    ("POST", "/api/gst/returns", "gst.view"),
    ("POST", "/api/users", "users.manage"),
    ("POST", "/api/plan", "users.manage"),
    ("POST", "/api/expenses", "expense.manage"),
    ("POST", "/api/recurring", "invoice.create"),
    ("POST", "/api/loyalty", "khata.edit"),
    ("POST", "/api/messages", "invoice.create"),
    ("PUT", "/api/shop", "gst.manage"),
    ("POST", "/api/shop/logo", "gst.manage"),
    ("POST", "/api/shop/upi-qr", "gst.manage"),
]


def perms(role: str) -> set[str]:
    return set(_PER_ROLE.get((role or "VIEWER").upper(), _PER_ROLE["VIEWER"]))


def can(role: str, perm: str) -> bool:
    return perm in perms(role)


def require(request: Request, perm: str) -> None:
    role = getattr(request.state, "role", "VIEWER")
    if not can(role, perm):
        raise HTTPException(status_code=403, detail=f"role {role} ke paas {perm} nahi")


def gate_path(method: str, path: str, role: str) -> None:
    if method in ("GET", "HEAD", "OPTIONS"):
        return
    # stamp is a suffix path under /api/drafts/ — finalize, not edit
    if method == "POST" and "/stamp" in path:
        if not can(role, "invoice.finalize"):
            raise HTTPException(status_code=403, detail="HAAN is role ke liye nahi")
        return
    if method == "POST" and path.rstrip("/").endswith("/convert"):
        if "/api/quotations/" in path:
            if not can(role, "quotation.convert"):
                raise HTTPException(
                    status_code=403, detail=f"role {role} ke paas quotation.convert nahi")
            return
    # /void only kills OPEN drafts (pad NAHI). Needs invoice.edit via
    # /api/drafts/ below — SALES can discard; VIEWER cannot. Stamped
    # cancel is a separate Layer-2 ritual, not this route.
    for m, prefix, perm in _WRITES:
        if method == m and path.startswith(prefix):
            if not can(role, perm):
                raise HTTPException(
                    status_code=403, detail=f"role {role} ke paas {perm} nahi")
            return
