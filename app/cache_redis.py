"""Optional Redis cache with in-process fallback.

If REDIS_URL is unset or redis is unreachable, callers still work.
Never required for correctness — only for dashboard aggregate speed.
Never inventory, khata, GST, or invoice truth.
"""
from __future__ import annotations

import json
import os
import time
from threading import Lock
from typing import Any

_mem: dict[str, tuple[float, str]] = {}
_lock = Lock()
_client = None
_client_tried = False


def _redis():
    global _client, _client_tried
    if _client_tried:
        return _client
    _client_tried = True
    url = (os.environ.get("REDIS_URL") or "").strip()
    if not url:
        try:
            from app.settings import settings
            url = (getattr(settings, "redis_url", "") or "").strip()
        except Exception:  # noqa: BLE001
            url = ""
    if not url:
        return None
    try:
        import redis  # type: ignore

        c = redis.from_url(url, socket_connect_timeout=0.4, socket_timeout=0.6)
        c.ping()
        _client = c
    except Exception:  # noqa: BLE001 — degrade gracefully
        _client = None
    return _client


def get_json(key: str) -> Any | None:
    r = _redis()
    if r is not None:
        try:
            raw = r.get(key)
            if raw:
                return json.loads(raw)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        hit = _mem.get(key)
        if not hit:
            return None
        exp, payload = hit
        if exp < time.time():
            _mem.pop(key, None)
            return None
        return json.loads(payload)


def set_json(key: str, value: Any, ttl_seconds: int = 30) -> None:
    payload = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    r = _redis()
    if r is not None:
        try:
            r.setex(key, ttl_seconds, payload)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        _mem[key] = (time.time() + ttl_seconds, payload)


def delete_prefix(prefix: str) -> None:
    r = _redis()
    if r is not None:
        try:
            for k in r.scan_iter(match=f"{prefix}*", count=100):
                r.delete(k)
        except Exception:  # noqa: BLE001
            pass
    with _lock:
        dead = [k for k in _mem if k.startswith(prefix)]
        for k in dead:
            _mem.pop(k, None)


def invalidate_dashboard(business_id: str | None = None) -> None:
    if business_id:
        delete_prefix(f"dashboard:{business_id}:")
        delete_prefix(f"reports:{business_id}:")
    else:
        delete_prefix("dashboard:")
        delete_prefix("reports:")
