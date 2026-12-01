from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True
    )

    # --- The ear. Rules are the product; every LLM below is an optional plug.
    # `local` is Bol-munim — OUR weights at local_llm_path. Missing file
    # behaves exactly like `none`. Rented drivers are scaffolding, default off.
    extractor_llm: Literal["none", "local", "openai", "openrouter", "sarvam"] = "none"
    llm_timeout_seconds: float = 12.0
    local_llm_path: str = "models/bol-munim.gguf"

    # Plug driver 0 (ours, when weights exist): a GGUF served/loaded locally.
    # No runtime is bundled; if the file or the lib is absent we say so.

    # Plug driver 1: any ChatGPT-compatible endpoint.
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    # Plug driver 2: OpenRouter / Ox Alpha. Optional, never required.
    openrouter_api_key: str = ""
    openrouter_model: str = "stealth/ox-alpha"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Voice plug. Default is the browser's own Web Speech, so the counter
    # works with zero keys. `local` is Bol-kaan — OUR ear at local_stt_path;
    # missing path falls back to browser. Sarvam **Saaras** is rented
    # scaffolding: if SARVAM_API_KEY is set, it wins (unless STT_DRIVER=local).
    stt_driver: Literal["browser", "local", "sarvam"] = "browser"
    local_stt_path: str = "models/bol-kaan"
    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_stt_model: str = "saaras:v3"
    # translit = Latin Hinglish the munim already parses ("jhalar 150 pe")
    sarvam_stt_mode: str = "translit"
    sarvam_language_code: str = "unknown"
    # Gap-filler for an unsure spoken line. Rules stay first. Same key as speech.
    sarvam_chat_model: str = "sarvam-105b"

    junia_legal_name: str = "Junia Trading Corporation"
    junia_city: str = "Delhi"
    junia_gstin: str = ""
    junia_phone: str = ""
    junia_state_code: str = "07"
    junia_invoice_prefix: str = "JUNIA"      # seed only; shop.invoice_prefix rules after
    database_path: str = "bol.db"

    # Postgres source of truth when set (Azure Flexible Server in prod,
    # local docker in dev). Empty = keep SQLite files. See docs/DATABASE.md.
    database_url: str = Field(default="", validation_alias="DATABASE_URL")
    bol_db: str = Field(default="auto", validation_alias="BOL_DB")
    redis_url: str = Field(default="", validation_alias="REDIS_URL")

    # The doorkeeper: one login = one dukaan = one sqlite book of its own.
    # The legacy default book (above) keeps its Junia seed; every signup
    # opens a fresh, empty book under shops_dir.
    accounts_db_path: str = "bol-accounts.db"
    shops_dir: str = "data/shops"

    # Compliance / IRP — empty = shop HAAN still works; no live IRN.
    # Never put these in frontend. Never invent a successful IRN.
    compliance_key: str = ""
    irp_provider: str = "iris"
    irp_env: Literal["sandbox", "production"] = "sandbox"
    irp_sandbox_url: str = ""
    irp_production_url: str = ""
    irp_portal_id: str = ""
    irp_client_id: str = ""
    irp_client_secret: str = ""
    irp_public_key: str = ""
    irp_username: str = ""
    irp_password: str = ""
    irp_timeout_seconds: float = 30.0
    irp_otp_send_url: str = ""
    irp_otp_verify_url: str = ""
    irp_ewb_path: str = ""
    platform_admin_phone: str = ""

    # Home/Books ad slot — OFF by default. Never on PDF / HAAN.
    ads_enabled: bool = Field(default=False, validation_alias="BOL_ADS_ENABLED")

    # App / auth (greenfield)
    app_env: str = Field(default="development", validation_alias="APP_ENV")
    otp_provider: str = Field(default="dev", validation_alias="OTP_PROVIDER")
    otp_dev_code: str = Field(default="123456", validation_alias="OTP_DEV_CODE")
    otp_expose_dev_code: bool = Field(
        default=True, validation_alias="OTP_EXPOSE_DEV_CODE")
    google_client_id: str = Field(default="", validation_alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(
        default="", validation_alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        default="", validation_alias="GOOGLE_REDIRECT_URI")
    public_app_url: str = Field(default="", validation_alias="PUBLIC_APP_URL")
    auth_secret: str = Field(default="", validation_alias="AUTH_SECRET")
    jwt_secret: str = Field(default="", validation_alias="JWT_SECRET")
    jwt_access_ttl_seconds: int = Field(
        default=900, validation_alias="JWT_ACCESS_TTL_SECONDS")
    cors_allow_origins: str = Field(
        default="", validation_alias="CORS_ALLOW_ORIGINS")
    session_cookie_name: str = Field(
        default="bol_session", validation_alias="SESSION_COOKIE_NAME")
    session_cookie_secure: bool = Field(
        default=False, validation_alias="SESSION_COOKIE_SECURE")

    # UPI collect. Empty secret = webhook off. A QR on the slip is not a receipt.
    payment_provider: Literal["", "razorpay", "cashfree"] = Field(
        default="", validation_alias="PAYMENT_PROVIDER")
    payment_webhook_secret: str = Field(
        default="", validation_alias="PAYMENT_WEBHOOK_SECRET")

    # Firebase Auth (phone SMS). Service account JSON string or file path.
    firebase_project_id: str = Field(
        default="", validation_alias="FIREBASE_PROJECT_ID")
    firebase_credentials_json: str = Field(
        default="", validation_alias="FIREBASE_CREDENTIALS_JSON")
    firebase_credentials_path: str = Field(
        default="", validation_alias="FIREBASE_CREDENTIALS_PATH")

    # Email OTP via SMTP (Gmail app password works). Empty = DevEmail in development.
    smtp_host: str = Field(default="", validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_user: str = Field(default="", validation_alias="SMTP_USER")
    smtp_password: str = Field(default="", validation_alias="SMTP_PASSWORD")
    smtp_from: str = Field(default="", validation_alias="SMTP_FROM")
    smtp_use_tls: bool = Field(default=True, validation_alias="SMTP_USE_TLS")


settings = Settings()
