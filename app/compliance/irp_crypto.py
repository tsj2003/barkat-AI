"""NIC/IRP transport crypto. Official algorithms only — not vault GCM.

FAQ: RSA/ECB/PKCS1Padding + AES-256/ECB/PKCS5Padding (PKCS7) with SEK.
https://einv-apisandbox.nic.in/FaqsonAPI.html
"""
from __future__ import annotations

import base64
import json
import os

from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.padding import PKCS7
from cryptography.hazmat.primitives.serialization import load_pem_public_key


class IrpCryptoError(Exception):
    pass


def new_app_key() -> bytes:
    return os.urandom(32)


def rsa_encrypt(public_pem: str, data: bytes) -> bytes:
    pem = (public_pem or "").strip().encode("utf-8")
    if not pem:
        raise IrpCryptoError("IRP_PUBLIC_KEY nahi — auth encrypt nahi")
    try:
        pub = load_pem_public_key(pem)
    except Exception as e:  # noqa: BLE001
        raise IrpCryptoError("IRP public key PEM galat") from e
    try:
        return pub.encrypt(data, padding.PKCS1v15())
    except Exception as e:  # noqa: BLE001
        raise IrpCryptoError("RSA encrypt fail") from e


def encrypt_auth_data(public_pem: str, username: str, password: str,
                      app_key: bytes, force_refresh: bool = False) -> str:
    """JSON → Base64 → RSA PKCS1. Auth request `Data` field."""
    inner = json.dumps({
        "UserName": username,
        "Password": password,
        "AppKey": base64.b64encode(app_key).decode("ascii"),
        "ForceRefreshAccessToken": bool(force_refresh),
    }, separators=(",", ":"))
    b64 = base64.b64encode(inner.encode("utf-8"))
    return base64.b64encode(rsa_encrypt(public_pem, b64)).decode("ascii")


def aes_ecb_encrypt(key: bytes, plain: bytes) -> bytes:
    if len(key) not in (16, 24, 32):
        raise IrpCryptoError("AES key length galat")
    padder = PKCS7(128).padder()
    padded = padder.update(plain) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(padded) + enc.finalize()


def aes_ecb_decrypt(key: bytes, blob: bytes) -> bytes:
    if len(key) not in (16, 24, 32):
        raise IrpCryptoError("AES key length galat")
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    padded = dec.update(blob) + dec.finalize()
    unpad = PKCS7(128).unpadder()
    try:
        return unpad.update(padded) + unpad.finalize()
    except Exception as e:  # noqa: BLE001
        raise IrpCryptoError("AES padding galat") from e


def decrypt_sek(app_key: bytes, sek_b64: str) -> bytes:
    raw = aes_ecb_decrypt(app_key, base64.b64decode(sek_b64))
    # NIC sometimes returns 32-byte SEK, sometimes base64-of-key still wrapped
    if len(raw) == 32:
        return raw
    try:
        inner = base64.b64decode(raw)
        if len(inner) == 32:
            return inner
    except Exception:  # noqa: BLE001
        pass
    raise IrpCryptoError("SEK decrypt ke baad 32 byte nahi")


def encrypt_payload(sek: bytes, obj: dict) -> str:
    blob = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(aes_ecb_encrypt(sek, blob)).decode("ascii")


def decrypt_payload(sek: bytes, data_b64: str) -> dict:
    raw = aes_ecb_decrypt(sek, base64.b64decode(data_b64))
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        raise IrpCryptoError("payload JSON nahi khula") from e
