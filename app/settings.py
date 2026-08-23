from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- The ear. Rules are the product; every LLM below is an optional plug.
    # `local` is Bol-munim — OUR weights at local_llm_path. Missing file
    # behaves exactly like `none`. Rented drivers are scaffolding, default off.
    extractor_llm: Literal["none", "local", "openai", "openrouter"] = "none"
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
    # missing path falls back to browser. Sarvam saarika is rented scaffolding.
    stt_driver: Literal["browser", "local", "sarvam"] = "browser"
    local_stt_path: str = "models/bol-kaan"
    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_stt_model: str = "saarika:v2"

    junia_legal_name: str = "Junia Trading Corporation"
    junia_city: str = "Delhi"
    junia_gstin: str = ""
    junia_phone: str = ""
    junia_state_code: str = "07"
    junia_invoice_prefix: str = "JUNIA"      # seed only; shop.invoice_prefix rules after
    database_path: str = "bol.db"


settings = Settings()
