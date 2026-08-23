"""Optional language plug behind one interface. Default driver: none.

The ear is app.rule_parser — ours. This plug is consulted ONLY when the
rules came back with open questions and EXTRACTOR_LLM names a driver:
  local       -> Bol-munim, OUR weights (app/extractors/local_llm.py);
                 missing file behaves exactly like `none`
  openai      -> OPENAI_API_KEY + OPENAI_BASE_URL (any ChatGPT-compatible endpoint)
  openrouter  -> OPENROUTER_API_KEY + stealth/ox-alpha
Cloud drivers speak plain /chat/completions over httpx. Timeout, retry once,
then the rule parser's draft stands — the counter never shows a cloud error
as UI.

What crosses the wire: catalog aliases + the utterance. Never the ledger,
never balances, never khata.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from app.extractors import local_llm
from app.settings import settings

log = logging.getLogger("bol.llm")

SYSTEM_PROMPT = (
    "Tum ek Delhi vyapari ke munim ho. Counter par bola gaya sauda "
    "(Hinglish/Hindi/English) JSON me likhna hai.\n"
    "Sirf yeh JSON do, aur kuch nahi:\n"
    '{"kind":"sale|return","party_raw":"<jaisa bola>","lines":[{"raw_name":"<item '
    'jaisa bola>","qty":<number>,"rate":<number ya null>}],"pay_mode":"cash|udhaar|'
    'bank","promised_when":"","notes":""}\n'
    "Niyam:\n"
    "- Bhav sunai nahi diya to rate null. Rate sochna mana hai.\n"
    "- Qty sunai nahi diya to 0.\n"
    "- Party/item ke naam jaise bole gaye waise hi likho. Match karne ki "
    "zimmedari dukaan ki apni system ki hai.\n"
    "- 'wapas/return' ho to kind=return.\n"
    "- Sirf JSON, koi explanation nahi."
)


def _driver() -> tuple[str, str, str] | None:
    """(base_url, api_key, model) or None when unplugged."""
    which = settings.extractor_llm
    if which == "openai" and settings.openai_api_key:
        return (settings.openai_base_url.rstrip("/"),
                settings.openai_api_key, settings.openai_model)
    if which == "openrouter" and settings.openrouter_api_key:
        return (settings.openrouter_base_url.rstrip("/"),
                settings.openrouter_api_key, settings.openrouter_model)
    return None


def available() -> bool:
    if settings.extractor_llm == "local":
        return local_llm.available()
    return _driver() is not None


def extractor_mode() -> str:
    """Honest label for the pad: 'local' only when weights really exist."""
    if settings.extractor_llm == "local":
        return "local" if local_llm.available() else "none"
    return settings.extractor_llm if _driver() is not None else "none"


def propose_sauda(text: str, catalog_brief: dict) -> tuple[dict | None, int, int]:
    """-> (sauda proposal dict | None, tokens_in, tokens_out).
    Raises after timeout + one retry; the caller keeps walking on rules."""
    if settings.extractor_llm == "local":
        return local_llm.propose_sauda(text, catalog_brief)
    drv = _driver()
    if drv is None or not text.strip():
        return None, 0, 0
    base, key, model = drv
    payload = {
        "model": model,
        "temperature": 0,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user",
             "content": json.dumps({"utterance": text, "catalog": catalog_brief},
                                   ensure_ascii=False)},
        ],
    }
    headers = {"Authorization": f"Bearer {key}"}
    url = f"{base}/chat/completions"
    last_err: Exception | None = None
    for attempt in (1, 2):
        try:
            resp = httpx.post(url, json=payload, headers=headers,
                              timeout=settings.llm_timeout_seconds)
            if resp.status_code >= 500:
                raise RuntimeError(f"upstream {resp.status_code}")
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {}) or {}
            return (_parse_json(content),
                    int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0))
        except Exception as e:  # noqa: BLE001 — any plug failure falls back
            last_err = e
            log.warning("llm plug attempt %d failed: %s", attempt, e)
    raise RuntimeError(f"llm plug failed twice: {last_err}")


def _parse_json(content: str) -> dict:
    s = content.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    lo, hi = s.find("{"), s.rfind("}")
    if lo >= 0 and hi > lo:
        s = s[lo:hi + 1]
    return json.loads(s)
