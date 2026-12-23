"""Upstream resilience: bounded retries/backoff and explicit call timeouts."""
from __future__ import annotations

import email.message
import inspect
import urllib.error

import pytest

from sika_x7_agent import news_catalyst_tool, video_pulse_tool
from sika_x7_agent.clients import binance_public
from sika_x7_agent.clients.binance_public import BinancePublicClient
from sika_x7_agent.http_resilience import RETRY_STATUS, retrying_adapter
from sika_x7_agent.judge.agent import Judge


class _Resp:
    def __init__(self, payload: bytes = b"[]"):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        return self.payload


def _http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(
        "https://fapi.binance.com/fapi/v1/klines", code, "err", headers, None
    )


@pytest.fixture()
def no_sleep(monkeypatch):
    calls: list[float] = []
    monkeypatch.setattr(binance_public.time, "sleep", lambda s: calls.append(s))
    return calls


def test_binance_public_retries_transient_5xx_then_succeeds(monkeypatch, no_sleep):
    responses = [_http_error(503), _http_error(502), _Resp(b'[{"ok":true}]')]
    seen = []

    def fake_urlopen(req, timeout):
        seen.append(timeout)
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(binance_public.urllib.request, "urlopen", fake_urlopen)
    c = BinancePublicClient(timeout=7.0, retries=2, backoff=0.25)
    assert c.request("/fapi/v1/klines", {"symbol": "BTCUSDT"}) == [{"ok": True}]
    assert seen == [7.0, 7.0, 7.0]
    assert no_sleep == [0.25, 0.5]


def test_binance_public_does_not_retry_client_errors(monkeypatch, no_sleep):
    seen = []

    def fake_urlopen(req, timeout):
        seen.append(1)
        raise _http_error(400)

    monkeypatch.setattr(binance_public.urllib.request, "urlopen", fake_urlopen)
    c = BinancePublicClient(retries=2)
    with pytest.raises(RuntimeError, match="binance public error 400"):
        c.request("/fapi/v1/klines")
    assert len(seen) == 1
    assert no_sleep == []


def test_binance_public_retries_network_timeout(monkeypatch, no_sleep):
    seen = []

    def fake_urlopen(req, timeout):
        seen.append(1)
        if len(seen) == 1:
            raise urllib.error.URLError(TimeoutError("slow"))
        return _Resp(b"[]")

    monkeypatch.setattr(binance_public.urllib.request, "urlopen", fake_urlopen)
    c = BinancePublicClient(retries=1, backoff=0.1)
    assert c.request("/fapi/v1/openInterest", {"symbol": "BTCUSDT"}) == []
    assert len(seen) == 2


def test_binance_public_retry_after_is_clamped(monkeypatch, no_sleep):
    responses = [_http_error(429, "99"), _Resp(b"[]")]

    def urlopen(req, timeout):
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(binance_public.urllib.request, "urlopen", urlopen)
    assert BinancePublicClient(retries=1, backoff=0.1).request("/fapi/v1/klines") == []
    assert no_sleep == [2.0]


def test_retrying_adapter_is_get_only_and_bounded():
    retries = retrying_adapter().max_retries
    assert retries.total == 2
    assert retries.allowed_methods == frozenset({"GET"})
    assert set(retries.status_forcelist) == set(RETRY_STATUS)
    assert retries.respect_retry_after_header is True


def test_requests_sessions_use_the_retry_policy():
    for sess in (video_pulse_tool._get_session(), news_catalyst_tool.SESSION):
        adapter = sess.get_adapter("https://example.com/")
        assert adapter.max_retries.total == 2
        assert adapter.max_retries.allowed_methods == frozenset({"GET"})


def test_llm_calls_have_explicit_timeouts():
    judge_timeout = inspect.signature(Judge.judge_detailed).parameters["timeout"].default
    voice_timeout = inspect.signature(Judge.voice_script).parameters["timeout"].default
    assert 0 < judge_timeout <= 120
    assert 0 < voice_timeout <= 120
