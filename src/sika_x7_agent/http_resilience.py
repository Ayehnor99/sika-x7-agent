"""Shared bounded-retry policy for ``requests``-based upstream calls.

Only idempotent methods (GET by default) are retried: YouTube/Tavily search and
LLM POSTs are quota/credit metered, so a blind POST retry could double spend.
Timeouts stay per-call in each module; this only bounds transient 429/5xx and
connection failures with exponential backoff.
"""
from __future__ import annotations

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RETRY_STATUS: tuple[int, ...] = (429, 500, 502, 503, 504)


def retrying_adapter(
    *,
    total: int = 2,
    backoff: float = 0.3,
    methods: frozenset[str] = frozenset({"GET"}),
) -> HTTPAdapter:
    """Return an adapter with a small, bounded, status-aware retry policy."""
    retries = Retry(
        total=max(0, int(total)),
        connect=min(2, max(0, int(total))),
        read=1,
        status=max(0, int(total)),
        backoff_factor=max(0.0, float(backoff)),
        status_forcelist=RETRY_STATUS,
        allowed_methods=methods,
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    return HTTPAdapter(max_retries=retries)
