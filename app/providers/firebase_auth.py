"""Firebase Admin — verify phone/email ID tokens server-side."""
from __future__ import annotations

import abc
from dataclasses import dataclass

from app.settings import settings


@dataclass
class FirebaseIdentity:
    uid: str
    phone: str | None = None
    email: str | None = None
    email_verified: bool = False
    name: str = ""


class FirebaseAuthProvider(abc.ABC):
    @abc.abstractmethod
    def configured(self) -> bool: ...

    @abc.abstractmethod
    def verify_id_token(self, id_token: str) -> FirebaseIdentity: ...


class UnconfiguredFirebase(FirebaseAuthProvider):
    def configured(self) -> bool:
        return False

    def verify_id_token(self, id_token: str) -> FirebaseIdentity:
        raise RuntimeError(
            "Firebase configure nahi hai — FIREBASE_CREDENTIALS_JSON "
            "ya FIREBASE_PROJECT_ID set karo"
        )


class FirebaseAdminProvider(FirebaseAuthProvider):
    def __init__(self) -> None:
        self._ready = False
        self._err: str | None = None
        self._init()

    def _init(self) -> None:
        if not settings.firebase_project_id and not settings.firebase_credentials_json:
            self._err = "missing project"
            return
        try:
            import firebase_admin
            from firebase_admin import credentials
            if firebase_admin._apps:  # noqa: SLF001
                self._ready = True
                return
            if settings.firebase_credentials_json:
                import json
                info = json.loads(settings.firebase_credentials_json)
                cred = credentials.Certificate(info)
                firebase_admin.initialize_app(cred, {
                    "projectId": settings.firebase_project_id or info.get("project_id"),
                })
            elif settings.firebase_credentials_path:
                cred = credentials.Certificate(settings.firebase_credentials_path)
                firebase_admin.initialize_app(cred, {
                    "projectId": settings.firebase_project_id or None,
                })
            else:
                # Application default credentials (GCP) or project-only fail soft
                self._err = "FIREBASE_CREDENTIALS_JSON or PATH required"
                return
            self._ready = True
        except Exception as e:  # noqa: BLE001
            self._err = str(e)
            self._ready = False

    def configured(self) -> bool:
        return self._ready

    def verify_id_token(self, id_token: str) -> FirebaseIdentity:
        if not self._ready:
            raise RuntimeError(self._err or "Firebase not ready")
        from firebase_admin import auth
        decoded = auth.verify_id_token(id_token)
        return FirebaseIdentity(
            uid=str(decoded["uid"]),
            phone=decoded.get("phone_number"),
            email=decoded.get("email"),
            email_verified=bool(decoded.get("email_verified")),
            name=str(decoded.get("name") or ""),
        )


_provider: FirebaseAuthProvider | None = None


def get_firebase_provider() -> FirebaseAuthProvider:
    global _provider
    if _provider is None:
        if settings.firebase_credentials_json or settings.firebase_credentials_path:
            _provider = FirebaseAdminProvider()
            if not _provider.configured():
                _provider = UnconfiguredFirebase()
        else:
            _provider = UnconfiguredFirebase()
    return _provider
