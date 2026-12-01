"""AES-256-GCM for provider secrets. Key from COMPLIANCE_KEY only."""
from __future__ import annotations

import base64
import hashlib
import os

from app.settings import settings


class CryptoError(Exception):
    pass


def _key() -> bytes:
    raw = (settings.compliance_key or "").strip()
    if not raw:
        raise CryptoError("COMPLIANCE_KEY nahi — vault band")
    return hashlib.sha256(raw.encode("utf-8")).digest()


def encrypt(plain: str) -> tuple[str, str]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, (plain or "").encode("utf-8"), None)
    return base64.b64encode(nonce).decode("ascii"), base64.b64encode(ct).decode("ascii")


def decrypt(nonce_b64: str, ct_b64: str) -> str:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = base64.b64decode(nonce_b64)
    ct = base64.b64decode(ct_b64)
    return AESGCM(_key()).decrypt(nonce, ct, None).decode("utf-8")
