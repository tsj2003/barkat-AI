"""Bol-munim — OUR extractor, when the weights exist.

Honest v0: there are NO trained weights on disk today. Missing file means
this plug is simply OFF (behaves exactly like `none`); the rule parser is
the munim until our own model beats it. When a GGUF lands at
LOCAL_LLM_PATH, a thin llama.cpp load goes here — no new pip dependency
until that file actually exists. It may see the utterance and catalog
aliases only. It never computes money. It never sees the ledger.
"""
from __future__ import annotations

import os

from app.settings import settings


def available() -> bool:
    """True only when EXTRACTOR_LLM=local AND the weights file exists."""
    return (
        settings.extractor_llm == "local"
        and bool(settings.local_llm_path)
        and os.path.isfile(settings.local_llm_path)
    )


def propose_sauda(text: str, catalog_brief: dict) -> tuple[dict | None, int, int]:
    """Same interface as the rented plugs. Weights absent -> RuntimeError,
    which the caller treats as 'plug off' and keeps the rule draft."""
    if not available():
        raise RuntimeError("bol-munim weights absent — rules are the munim")
    try:
        import llama_cpp  # noqa: F401  (optional runtime, never bundled)
    except ImportError as e:  # pragma: no cover - needs real weights+lib
        raise RuntimeError(
            "GGUF present but no local runtime wired yet") from e
    raise RuntimeError("bol-munim inference not implemented yet")  # pragma: no cover
