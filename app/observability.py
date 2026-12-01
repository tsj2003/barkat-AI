"""Lightweight observability — Prometheus text when available, else in-process.

Business dashboard numbers NEVER come from here. These counters only track
API/cache health (CLAUDE.md observability).
"""
from __future__ import annotations

import time
from collections import defaultdict
from threading import Lock

_lock = Lock()
_counters: dict[str, float] = defaultdict(float)
_hist_sum: dict[str, float] = defaultdict(float)
_hist_count: dict[str, int] = defaultdict(int)

try:
    from prometheus_client import (  # type: ignore
        CONTENT_TYPE_LATEST,
        Counter,
        Histogram,
        generate_latest,
    )

    _PROM = True
    HTTP_REQUESTS = Counter(
        "saarthi_http_requests_total",
        "HTTP requests",
        ["method", "path", "status"],
    )
    HTTP_LATENCY = Histogram(
        "saarthi_http_request_duration_seconds",
        "HTTP request latency",
        ["method", "path"],
    )
    DASH_QUERY = Histogram(
        "saarthi_dashboard_query_duration_seconds",
        "Dashboard aggregation latency",
    )
    DASH_CACHE_HITS = Counter(
        "saarthi_dashboard_cache_hits_total",
        "Dashboard cache hits",
    )
    DASH_CACHE_MISSES = Counter(
        "saarthi_dashboard_cache_misses_total",
        "Dashboard cache misses",
    )
except ImportError:  # plug OFF — still export a text scrape
    _PROM = False
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"
    HTTP_REQUESTS = HTTP_LATENCY = DASH_QUERY = None  # type: ignore
    DASH_CACHE_HITS = DASH_CACHE_MISSES = None  # type: ignore


def inc(name: str, amount: float = 1.0) -> None:
    with _lock:
        _counters[name] += amount
    if name == "dashboard_cache_hits" and DASH_CACHE_HITS is not None:
        DASH_CACHE_HITS.inc(amount)
    elif name == "dashboard_cache_misses" and DASH_CACHE_MISSES is not None:
        DASH_CACHE_MISSES.inc(amount)


def observe(name: str, seconds: float) -> None:
    with _lock:
        _hist_sum[name] += seconds
        _hist_count[name] += 1
    if name == "dashboard_query" and DASH_QUERY is not None:
        DASH_QUERY.observe(seconds)


class timer:
    def __init__(self, name: str):
        self.name = name
        self._t0 = 0.0

    def __enter__(self):
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        observe(self.name, time.perf_counter() - self._t0)


def render_prometheus() -> tuple[bytes, str]:
    if _PROM:
        return generate_latest(), CONTENT_TYPE_LATEST
    lines = [
        "# HELP saarthi_app_info Barkat process",
        "# TYPE saarthi_app_info gauge",
        'saarthi_app_info{app="bol"} 1',
    ]
    with _lock:
        for k, v in sorted(_counters.items()):
            safe = k.replace("-", "_")
            lines.append(f"# TYPE saarthi_{safe} counter")
            lines.append(f"saarthi_{safe} {v}")
        for k, total in sorted(_hist_sum.items()):
            n = _hist_count[k] or 1
            safe = k.replace("-", "_")
            lines.append(f"# TYPE saarthi_{safe}_seconds summary")
            lines.append(f"saarthi_{safe}_seconds_sum {total}")
            lines.append(f"saarthi_{safe}_seconds_count {n}")
    body = ("\n".join(lines) + "\n").encode("utf-8")
    return body, CONTENT_TYPE_LATEST
