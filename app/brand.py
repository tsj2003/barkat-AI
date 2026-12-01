"""Brand config — server surfaces (PDF footer, manifest, emails).

Mirrors webapp/src/config/brand.ts. Override via BRAND_* env vars.
Never hardcode the product name in handlers — import from here.
Customer-facing name is Barkat / बरकत. Internal package remains bol.
"""
from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class BrandSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    name: str = Field(default="BARKAT", validation_alias="BRAND_NAME")
    name_hindi: str = Field(default="बरकत", validation_alias="BRAND_NAME_HINDI")
    name_hinglish: str = Field(default="Barkat", validation_alias="BRAND_NAME_HINGLISH")
    short_name: str = Field(default="Barkat", validation_alias="BRAND_SHORT")
    tagline_hindi: str = "आपके कारोबार की बरकत।"
    tagline_voice: str = "बोलिए। काम हो जाएगा।"
    tagline_english: str = "Voice-first Business OS for Indian Businesses"
    tagline_script: str = "Bade Sapno ka Hisaab Ab Aasaan."
    features_line: str = (
        "Billing | GST | Inventory | Khata | Payments | "
        "Barcode | OCR | Reports | Offline"
    )
    made_in_india_text: str = "भारत में बनाया गया"
    footer_text: str = "आपके कारोबार की बरकत।"
    support_email: str = Field(default="", validation_alias="BRAND_SUPPORT_EMAIL")
    support_phone: str = Field(default="", validation_alias="BRAND_SUPPORT_PHONE")
    website: str = Field(default="", validation_alias="BRAND_WEBSITE")


brand = BrandSettings()


def as_dict() -> dict:
    return {
        "name": brand.name,
        "nameHindi": brand.name_hindi,
        "nameHinglish": brand.name_hinglish,
        "shortName": brand.short_name,
        "taglineHindi": brand.tagline_hindi,
        "taglineVoice": brand.tagline_voice,
        "taglineEnglish": brand.tagline_english,
        "taglineScript": brand.tagline_script,
        "featuresLine": brand.features_line,
        "madeInIndiaText": brand.made_in_india_text,
        "footerText": brand.footer_text,
        "supportEmail": brand.support_email,
        "supportPhone": brand.support_phone,
        "website": brand.website,
    }
