"""
limits.py — the caps that make a public deployment survivable, in one place.

Everything here exists because the web app runs `dot` and a Penman parser on
input from anyone at all. None of it protects data — there is none on the
server — it protects the process from being made to work forever.

The rate limiter is a fixed window held in this process's memory. That is
honest defence in depth and nothing more: with N gunicorn workers a client
gets N times the stated allowance, and a restart forgets everything. Real
limiting belongs at the reverse proxy (nginx `limit_req_zone`), which sees all
requests; this is here so a deployment without a proxy is not defenceless.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

MB = 1024 * 1024


@dataclass(frozen=True)
class Limits:
    #: Rejected by Flask before a byte is read into memory.
    max_content_length: int = 8 * MB
    #: A corpus bigger than this is refused at ingest with a message saying so.
    max_sentences: int = 2000
    #: Graphs past this size are unreadable anyway; refusing costs nothing.
    max_nodes: int = 300
    #: Wall-clock ceiling on one `dot` invocation.
    dot_timeout_s: float = 5.0
    #: Rendered SVGs kept in this process, keyed by a hash of the input.
    svg_cache_entries: int = 512
    #: Requests per minute per client address, per worker. 0 disables.
    rate_per_minute: int = 120

    @classmethod
    def from_env(cls, env=None) -> "Limits":
        env = os.environ if env is None else env

        def num(name: str, default, cast):
            raw = env.get(name)
            return cast(raw) if raw not in (None, "") else default

        return cls(
            max_content_length=num("AE_MAX_UPLOAD_MB", 8, int) * MB,
            max_sentences=num("AE_MAX_SENTENCES", 2000, int),
            max_nodes=num("AE_MAX_NODES", 300, int),
            dot_timeout_s=num("AE_DOT_TIMEOUT", 5.0, float),
            svg_cache_entries=num("AE_SVG_CACHE", 512, int),
            rate_per_minute=num("AE_RATE_PER_MINUTE", 120, int),
        )


class RateLimiter:
    """Fixed-window counter per client. Per process — see the module note."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[int, int]] = {}   # client -> (window, count)

    def allow(self, client: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        window = int((now if now is not None else time.time()) // 60)
        with self._lock:
            seen, count = self._windows.get(client, (window, 0))
            if seen != window:
                seen, count = window, 0
            count += 1
            self._windows[client] = (seen, count)
            if len(self._windows) > 10_000:      # bound the dict, not the traffic
                self._windows = {k: v for k, v in self._windows.items()
                                 if v[0] == window}
            return count <= self.per_minute
