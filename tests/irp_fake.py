"""Test-only IRP. Production code never imports this."""
from __future__ import annotations

import base64
import json

from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding, NoEncryption, PrivateFormat, PublicFormat,
)

from app.compliance import irp_crypto
from app.compliance.errors import ProviderError
from app.compliance.nic import PATH_AUTH, PATH_CANCEL, PATH_GENERATE, PATH_GET_DOC


def make_keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()
    return key, pem


class FakeIrp:
    """Status=1 + Irn only when this fixture decides. Not used in production."""

    def __init__(self, key, irn: str = "C" * 64, timeout_generate: bool = False,
                 lookup_irn: str | None = None):
        self.key = key
        self.irn = irn
        self.timeout_generate = timeout_generate
        self.lookup_irn = lookup_irn
        self.sek = b"s" * 32
        self.calls: list[str] = []

    def __call__(self, method: str, url: str, headers: dict, body: dict | None):
        self.calls.append(f"{method} {url}")
        if PATH_AUTH in url:
            data_b64 = (body or {}).get("Data") or ""
            blob = self.key.decrypt(base64.b64decode(data_b64), padding.PKCS1v15())
            creds = json.loads(base64.b64decode(blob))
            app_key = base64.b64decode(creds["AppKey"])
            sek_ct = irp_crypto.aes_ecb_encrypt(app_key, self.sek)
            return 200, {
                "Status": 1,
                "Data": {
                    "AuthToken": "test-token",
                    "Sek": base64.b64encode(sek_ct).decode("ascii"),
                    "TokenExpiry": "2099-01-01 00:00:00",
                },
            }
        if PATH_GET_DOC in url:
            if not self.lookup_irn:
                return 200, {"Status": 0, "ErrorDetails": "not found"}
            return 200, {
                "Status": 1,
                "Data": irp_crypto.encrypt_payload(self.sek, {
                    "Irn": self.lookup_irn, "AckNo": "100", "AckDt": "01/09/2026",
                }),
            }
        if PATH_CANCEL in url:
            return 200, {"Status": 1, "Data": irp_crypto.encrypt_payload(self.sek, {"Irn": self.irn})}
        if self.timeout_generate and PATH_GENERATE in url:
            raise ProviderError("IRP_TIMEOUT", "timeout", transient=True)
        if PATH_GENERATE in url:
            return 200, {
                "Status": 1,
                "Data": irp_crypto.encrypt_payload(self.sek, {
                    "Irn": self.irn, "AckNo": "99", "AckDt": "01/09/2026",
                    "SignedQR": "signed-qr-from-irp",
                }),
            }
        return 404, {"Status": 0}
