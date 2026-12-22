"""Tests for the independent 3rd Eye surge/dump scanner and live-price context."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.market_data import build_chart_brief
from sika_x7_agent.third_eye import ThirdEyeScanner
from tests.test_api import API_KEY, auth_headers, build_service

_NOW_MS = int(time.time() * 1000)
_STEP = 300_000


def _mk_5m_rows(base_px: float, end_px: float, *, ramp_bars: int = 16, start_ts: int | None = None):
    start_ts = _NOW_MS - 96 * _STEP if start_ts is None else start_ts
    rows = []
    for i in range(96):
        ts = start_ts + i * _STEP
        # last row is the forming bar (close time in the future)
        if i >= 96 - ramp_bars:
            k = (i - (96 - ramp_bars) + 1) / ramp_bars
            c = base_px + (end_px - base_px) * k
        else:
            c = base_px
        o = c * 0.998
        h = c * 1.004
        lo = c * 0.996
        qv = 100_000.0 + (i * 2_000.0)
        ct = ts + _STEP - 1 if i < 95 else _NOW_MS + 60_000
        if i == 95:
            ts = _NOW_MS - 60_000
            ct = ts + _STEP - 1
        rows.append([ts, str(o), str(h), str(lo), str(c), "1000", ct, str(qv)])
    return rows


class _FakeThirdEyeMD:
    def __init__(self):
        self.tickers = [
            {"symbol": "HOMEUSDT", "lastPrice": "0.005563", "priceChangePercent": "81.5", "quoteVolume": "5200000"},
            {"symbol": "BTCUSDT", "lastPrice": "45000.0", "priceChangePercent": "0.4", "quoteVolume": "900000000"},
            {"symbol": "CALMUSDT", "lastPrice": "1.0", "priceChangePercent": "0.2", "quoteVolume": "8000000"},
        ]
        self.klines_map = {
            "HOMEUSDT": _mk_5m_rows(0.0030, 0.005563),
            "BTCUSDT": _mk_5m_rows(44900.0, 45000.0),
            "CALMUSDT": _mk_5m_rows(1.0, 1.0, ramp_bars=2),
        }
        self.calls = []

    def _cached_request(self, path, params=None, ttl_s=0.0):
        self.calls.append((path, params, ttl_s))
        if path == "/fapi/v1/ticker/24hr":
            return self.tickers
        raise RuntimeError("unexpected request")

    def klines(self, symbol, interval, limit):
        assert interval == "5m" and limit == 96
        return self.klines_map[symbol]


def test_third_eye_flags_pre_4h_surge_before_close():
    md = _FakeThirdEyeMD()
    scanner = ThirdEyeScanner(md, now_fn=lambda: _NOW_MS / 1000.0)
    res = scanner.scan(focus_symbol="HOMEUSDT", limit=5, pool_size=10, movers_each=5, workers=2)
    assert res["available"] is True
    assert res["engine"] == "third_eye_v1"
    assert res["scanned"] >= 2
    spikes = res["spikes"]
    assert spikes, res
    home = spikes[0]
    assert home["symbol"] == "HOMEUSDT"
    assert home["coin"] == "HOME"
    assert home["direction"] == "SURGE"
    assert home["price"] == 0.005563
    assert home["move1h"] > 5.0
    assert home["reasons"]
    assert all(s["symbol"] != "BTCUSDT" for s in spikes)  # calm coin not flagged
    # Scan result is cached briefly.
    res2 = scanner.scan(focus_symbol="HOMEUSDT", limit=5, pool_size=10, movers_each=5, workers=2)
    assert res2 is res


def test_third_eye_service_and_api_route():
    md = _FakeThirdEyeMD()
    svc = build_service()
    out = svc.third_eye_scan(symbol="HOMEUSDT", limit=5, market_data=md)
    assert out["spikes"] and out["spikes"][0]["symbol"] == "HOMEUSDT"
    audits = [a for a in svc.ledger.list_audit(limit=20) if a["event"] == "third_eye_scan"]
    assert audits

    svc2 = build_service()
    app = create_app(svc2, api_key=API_KEY, market_data=md)
    with TestClient(app) as c:
        assert c.get("/api/third-eye").status_code == 401
        r = c.get("/api/third-eye?symbol=HOMEUSDT&limit=5", headers=auth_headers())
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["available"] is True and body["spikes"][0]["symbol"] == "HOMEUSDT"


def test_chart_brief_and_compact_context_include_live_price():
    from sika_x7_agent.judge.agent import _compact_brief

    base_ts = _NOW_MS - 60 * 3_600_000
    rows = []
    for i in range(50):
        ts = base_ts + i * 3_600_000
        close = 100.0 + i
        rows.append([ts, str(close - 0.5), str(close + 1), str(close - 1), str(close), "10", ts + 3_600_000 - 1])
    # forming bar at the end
    fts = base_ts + 50 * 3_600_000
    rows.append([fts, "149", "999", "148", "500", "10", fts + 3_600_000 - 1])
    now = fts + 60_000
    brief = build_chart_brief(
        rows, "1h", now_ms=now,
        live_price=501.0, live_chg_24h_pct=12.5, live_high=510.0, live_low=140.0,
        live_quote_volume=5_000_000_000.0,
    )
    assert brief["available"] is True
    assert brief["last_close"] == 149.0          # last CLOSED bar
    assert brief["live_price"] == 501.0          # CURRENT live price
    assert brief["live_price_source"] == "ticker"
    assert brief["live_chg_1bar_pct"] == round((501.0 / 149.0 - 1.0) * 100.0, 2)
    assert brief["live_chg_24h_pct"] == 12.5
    assert brief["live_bar_open"] == 149.0
    assert brief["live_bar_high"] == 999.0
    assert brief["live_bar_low"] == 148.0
    compact = _compact_brief(brief)
    assert compact["live_price"] == 501.0
    assert compact["live_chg_1bar_pct"] == brief["live_chg_1bar_pct"]


def test_chat_instruction_mentions_live_price_and_ui_sends_it():
    from sika_x7_agent.api.app import UI_HTML_PATH
    from sika_x7_agent.judge.agent import CHAT_INSTRUCTIONS, LEAN_CHAT_INSTRUCTIONS

    assert "live_price" in CHAT_INSTRUCTIONS
    assert "live_price" in LEAN_CHAT_INSTRUCTIONS
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    assert "live_price: (+meta.last > 0 ? +meta.last : undefined)" in html
    assert "data-rtab=\"third\"" in html
