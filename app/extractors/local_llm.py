"""Bol-munim — OUR extractor, when the weights exist.

Honest v0: there are NO production weights on disk today. Missing file
means this plug is simply OFF (behaves exactly like `none`); the rule
parser is the munim until our own model beats it. When a GGUF lands at
LOCAL_LLM_PATH, a thin llama.cpp load goes here — no new pip dependency
until that file actually exists. It may see the utterance and catalog
aliases only. It never computes money. It never sees the ledger.

A UNIT checkpoint (scripts/train_munim.py --base unit — a directory with a
bol-munim-unit manifest) is the self-learn LOOP PROOF, not a munim. This
module refuses it loudly instead of pretending. Invalid = unavailable,
never a crash.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from app.settings import settings

log = logging.getLogger("bol.local_llm")


def _unit_manifest(path: str) -> dict | None:
    p = Path(path)
    if not p.is_dir():
        return None
    try:
        m = json.loads((p / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return m if m.get("format") == "bol-munim-unit" else None


def available() -> bool:
    """True only when EXTRACTOR_LLM=local AND a REAL GGUF exists. The unit
    loop-proof checkpoint is refused — honestly, with one log line."""
    if settings.extractor_llm != "local" or not settings.local_llm_path:
        return False
    path = settings.local_llm_path
    if os.path.isdir(path):
        if _unit_manifest(path) is not None:
            log.warning("bol-munim: unit checkpoint mila (%s) — ye loop "
                        "proof hai, munim nahi. Plug OFF, rules chalenge.",
                        path)
        return False                       # directories are never weights
    return os.path.isfile(path)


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
