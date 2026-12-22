"""Offline tests for closed-bar indicators, indicator memory, positioning and chat tools."""
from __future__ import annotations

import json
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import create_app
from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
from sika_x7_agent.indicators import (
    INTERVAL_MS,
    atr_series,
    boll_series,
    build_indicator_bundle,
    build_indicator_memory_rows,
    build_indicator_snapshot_from_bars,
    calc_vwap,
    ema_tv,
    macd_series,
    parse_closed_bars,
    positioning_period_for,
    rsi_series,
    summarize_indicator_memory,
    true_ranges,
)
from sika_x7_agent.judge.agent import Judge
from sika_x7_agent.market_data import MarketData
from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.tools.read_tools import (
    ROLE_TOOLS,
    derivatives_positioning,
    indicator_memory,
    technical_indicators,
)
from tests.helpers import make_digest
from tests.test_api import API_KEY, auth_headers, build_service
from tests.ui_source import ui_source_text

_H1 = INTERVAL_MS["1h"]
_BASE = 1_700_000_000_000 - (1_700_000_000_000 % _H1)


def _rows_from_closes(
    closes: list[float],
    *,
    interval: str = "1h",
    start: int = _BASE,
    vol: float = 100.0,
    last_vol: float | None = None,
) -> list[list]:
    ivm = INTERVAL_MS[interval]
    rows: list[list] = []
    prev = closes[0]
    for i, c in enumerate(closes):
        o = prev
        h = max(o, c) + 0.5
        low = min(o, c) - 0.5
        v = last_vol if (last_vol is not None and i == len(closes) - 1) else vol
        ts = start + i * ivm
        rows.append([ts, str(o), str(h), str(low), str(c), str(v), ts + ivm - 1])
        prev = c
    return rows


def _closes(n: int) -> list[float]:
    return [round(100 + i * 0.5 + ((i * 7) % 11 - 5) * 0.3, 4) for i in range(n)]


class FakeMarketRequest:
    """Whitelisted fake public client covering klines + futures positioning data."""

    def __init__(
        self,
        rows: list[list] | None = None,
        *,
        fail_paths: set[str] | None = None,
        error_paths: set[str] | None = None,
    ) -> None:
        self.rows = rows or []
        self.fail_paths = set(fail_paths or ())
        self.error_paths = set(error_paths or ())
        self.calls: list[tuple[str, dict]] = []

    def request(self, path: str, params: dict | None = None):
        assert path in PUBLIC_WHITELIST, path
        p = dict(params or {})
        self.calls.append((path, p))
        if path in self.fail_paths:
            raise RuntimeError("upstream unavailable")
        sym = p.get("symbol", "BTCUSDT")
        if path == "/fapi/v1/klines":
            return self.rows
        if path in self.error_paths:
            return {"code": -1121, "msg": "Invalid symbol."}
        if path == "/fapi/v1/ticker/24hr":
            return {
                "symbol": sym,
                "lastPrice": "100.0",
                "priceChangePercent": "2.5",
                "quoteVolume": "50000000",
            }
        if path == "/fapi/v1/premiumIndex":
            return {
                "symbol": sym,
                "markPrice": "100.1",
                "lastFundingRate": "0.00025",
                "nextFundingTime": 1_700_000_000_000,
            }
        base_ts = 1_700_000_000_000
        if path == "/futures/data/openInterestHist":
            items = [
                {
                    "symbol": sym,
                    "sumOpenInterest": str(1000 + i * 4),
                    "sumOpenInterestValue": str((1000 + i * 4) * 100),
                    "timestamp": base_ts + i * _H1,
                }
                for i in range(24)
            ]
            return list(reversed(items))
        if path == "/futures/data/topLongShortAccountRatio":
            return [
                {
                    "symbol": sym,
                    "longShortRatio": "2.0",
                    "longAccount": "0.66",
                    "shortAccount": "0.34",
                    "timestamp": base_ts + 4 * _H1,
                },
                {
                    "symbol": sym,
                    "longShortRatio": "2.5",
                    "longAccount": "0.72",
                    "shortAccount": "0.28",
                    "timestamp": base_ts + 5 * _H1,
                },
            ]
        if path == "/futures/data/topLongShortPositionRatio":
            return [
                {
                    "symbol": sym,
                    "longShortRatio": "1.5",
                    "longAccount": "0.60",
                    "shortAccount": "0.40",
                    "timestamp": base_ts + 4 * _H1,
                },
                {
                    "symbol": sym,
                    "longShortRatio": "1.8",
                    "longAccount": "0.64",
                    "shortAccount": "0.36",
                    "timestamp": base_ts + 5 * _H1,
                },
            ]
        if path == "/futures/data/globalLongShortAccountRatio":
            return [
                {
                    "symbol": sym,
                    "longShortRatio": "1.2",
                    "longAccount": "0.55",
                    "shortAccount": "0.45",
                    "timestamp": base_ts + 4 * _H1,
                },
                {
                    "symbol": sym,
                    "longShortRatio": "1.4",
                    "longAccount": "0.58",
                    "shortAccount": "0.42",
                    "timestamp": base_ts + 5 * _H1,
                },
            ]
        if path == "/futures/data/takerlongshortRatio":
            return [
                {
                    "symbol": sym,
                    "buySellRatio": "1.0",
                    "buyVol": "200",
                    "sellVol": "200",
                    "timestamp": base_ts + 4 * _H1,
                },
                {
                    "symbol": sym,
                    "buySellRatio": "1.2",
                    "buyVol": "300",
                    "sellVol": "250",
                    "timestamp": base_ts + 5 * _H1,
                },
            ]
        if path == "/fapi/v1/depth":
            return {
                "lastUpdateId": 1,
                "E": base_ts,
                "T": base_ts,
                "bids": [["99.9", "10"], ["99.8", "20"]],
                "asks": [["100.1", "5"]],
            }
        raise AssertionError(f"unexpected path {path}")


# -- closed-bar parsing and formula accuracy -------------------------------


def test_parse_closed_bars_drops_forming_sorts_and_dedupes():
    t0 = _BASE
    t1 = _BASE + _H1
    rows = [
        [t1, "20", "22", "19", "21", "5", t1 + _H1 - 1],  # forming at now
        [t0, "10", "12", "9", "11", "5", t0 + _H1 - 1],
        [t0, "10", "99", "9", "88", "5", t0 + _H1 - 1],  # duplicate open ts
        [t0 - _H1, "1", "2", "0.5", "1.5", "3"],  # close time derived
        ["bad", "1", "2", "0.5", "1.5", "3"],
        [t0 - 2 * _H1, "1", "2", "0.5", "-1", "3"],  # non-positive close
        [t0 - 2 * _H1, "1", "0.5", "2", "1", "3"],  # high < low
        [t0 - 2 * _H1, "1", "2", "0.5", "1", "-5"],  # negative volume
        [t0 - 2 * _H1, "1", "2", "0.5"],  # too short
    ]
    now = t1 + 500  # inside the t1 bar
    bars = parse_closed_bars(rows, "1h", now_ms=now)
    assert [int(b["ts"]) for b in bars] == [t0 - _H1, t0]
    assert bars[0]["ct"] == float(t0 - 1)
    assert bars[-1]["c"] == 11.0  # first duplicate wins
    assert bars[-1]["h"] == 12.0

    # Without now_ms the close-time filter is not applied.
    unfiltered = parse_closed_bars(rows, "1h")
    assert len(unfiltered) == 3

    with pytest.raises(ValueError, match="unsupported interval"):
        parse_closed_bars(rows, "2m", now_ms=now)


def test_rsi_macd_bollinger_ema_match_ui_reference_values():
    classic = [
        44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
        45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
    ]
    rsi = rsi_series(classic, 14)
    assert all(v is None for v in rsi[:14])
    assert rsi[14] == pytest.approx(70.4641, abs=1e-4)
    assert rsi[15] == pytest.approx(66.2496, abs=1e-4)
    assert rsi[19] == pytest.approx(57.9150, abs=1e-4)
    # Matches UI flat-series behaviour (losses == 0 -> 100).
    assert rsi_series([50.0] * 20, 14)[-1] == pytest.approx(100.0)
    assert all(v is None for v in rsi_series(classic[:14], 14))

    closes = _closes(45)
    macd = macd_series(closes, 12, 26, 9)
    assert macd["macd"][24] is None
    assert macd["macd"][25] == pytest.approx(3.5967667068, abs=1e-8)
    assert all(v is None for v in macd["signal"][:33])
    assert macd["signal"][33] == pytest.approx(3.5425286870, abs=1e-8)
    assert macd["hist"][33] == pytest.approx(-0.1423966683, abs=1e-8)
    assert macd["hist"][34] == pytest.approx(-0.0560828771, abs=1e-8)
    assert macd["hist"][44] == pytest.approx(-0.1118914128, abs=1e-8)

    ema20 = ema_tv(closes, 20)
    assert all(v is None for v in ema20[:19])
    assert ema20[19] == pytest.approx(sum(closes[:20]) / 20)
    assert ema20[-1] == pytest.approx(117.12364400427185, abs=1e-9)
    ema60 = ema_tv(closes + [130.0] * 20, 60)
    assert ema60[59] == pytest.approx(sum((closes + [130.0] * 20)[:60]) / 60)
    assert ema60[-1] == pytest.approx(117.9166598810086, abs=1e-9)

    bb = boll_series(list(range(1, 21)), 20, 2.0)
    assert bb["mid"][18] is None and bb["mid"][19] == pytest.approx(10.5)
    assert bb["up"][-1] == pytest.approx(22.032562594670797, abs=1e-9)
    assert bb["lo"][-1] == pytest.approx(-1.0325625946707966, abs=1e-9)


def test_atr_and_vwap_session_anchors():
    bars = [
        {
            "ts": float(_BASE + i * _H1),
            "o": 100.0 + i,
            "h": 102.0 + i,
            "l": 98.0 + i,
            "c": 100.0 + i,
            "v": 100.0 + i,
            "ct": float(_BASE + (i + 1) * _H1 - 1),
        }
        for i in range(20)
    ]
    assert len(true_ranges(bars)) == 20
    atr = atr_series(bars, 14)
    assert atr[12] is None
    assert atr[13] == pytest.approx(4.0)
    assert atr[-1] == pytest.approx(4.0)

    day_ms = 86_400_000
    day_start = (_BASE // day_ms) * day_ms + 22 * 3_600_000
    hourly = [
        {"ts": float(day_start + k * _H1), "o": 10.0, "h": h, "l": low, "c": c, "v": v}
        for k, (h, low, c, v) in enumerate(
            [(12, 8, 10, 100), (14, 10, 12, 100), (16, 12, 14, 200)]
        )
    ]
    assert calc_vwap(hourly, "1h") == pytest.approx([10.0, 11.0, 14.0])

    def bar(ts: str, typical: float, v: float = 100.0) -> dict:
        h = typical + 1
        low = typical - 1
        dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        return {
            "ts": float(int(dt.timestamp() * 1000)),
            "o": typical,
            "h": h,
            "l": low,
            "c": typical,
            "v": v,
        }

    # 1d resets on UTC month change.
    monthly = [bar("2024-01-31T12:00:00Z", 10.0), bar("2024-02-01T12:00:00Z", 20.0)]
    assert calc_vwap(monthly, "1d") == pytest.approx([10.0, 20.0])
    # 1w resets on UTC year change.
    yearly = [bar("2024-12-31T12:00:00Z", 10.0), bar("2025-01-01T00:00:00Z", 20.0)]
    assert calc_vwap(yearly, "1w") == pytest.approx([10.0, 20.0])
    # 1M uses one all-history bucket.
    monthly_cont = [bar("2024-01-31T12:00:00Z", 10.0), bar("2024-02-01T12:00:00Z", 20.0)]
    assert calc_vwap(monthly_cont, "1M") == pytest.approx([10.0, 15.0])

    with pytest.raises(ValueError, match="unsupported interval"):
        calc_vwap(hourly, "2m")


# -- snapshots and memory rows --------------------------------------------


def test_bundle_snapshot_matches_formulas_and_drops_forming_bar():
    closes = _closes(70)
    rows = _rows_from_closes(closes, vol=100.0, last_vol=250.0)
    forming_ts = _BASE + 70 * _H1
    rows.append([forming_ts, "100", "9999", "50", "9999", "999999", forming_ts + _H1 - 1])
    now = forming_ts + 500

    snap, mem = build_indicator_bundle(rows, "solusdt", "1h", now_ms=now, memory_bars=200)

    assert snap["symbol"] == "SOLUSDT"
    assert snap["interval"] == "1h"
    assert snap["available"] is True
    assert snap["source"] == "closed_klines"
    assert snap["bars"] == 70
    assert snap["as_of_ms"] == _BASE + 69 * _H1
    assert snap["closed_at_ms"] == _BASE + 70 * _H1 - 1
    assert snap["last_close"] == pytest.approx(closes[-1])
    assert snap["warmup_complete"] is True
    assert "unavailable_indicators" not in snap
    assert snap["vol_vs_avg20"] == pytest.approx(2.5)

    rsi = rsi_series(closes, 14)
    assert snap["rsi14"] == pytest.approx(round(rsi[-1], 2))
    assert snap["rsi14_prev"] == pytest.approx(round(rsi[-2], 2))
    assert snap["rsi14_chg"] == pytest.approx(round(rsi[-1] - rsi[-2], 2))
    assert snap["rsi_zone"] in ("overbought", "oversold", "neutral")

    macd = macd_series(closes, 12, 26, 9)
    assert snap["macd"] == pytest.approx(macd["macd"][-1], rel=1e-5, abs=1e-5)
    assert snap["macd_signal"] == pytest.approx(macd["signal"][-1], rel=1e-5, abs=1e-5)
    assert snap["macd_hist"] == pytest.approx(macd["hist"][-1], rel=1e-5, abs=1e-5)
    assert snap["macd_state"] in ("bullish", "bearish")
    assert snap["macd_cross"] in ("none", "bull_cross", "bear_cross")

    bb = boll_series(closes, 20, 2.0)
    assert snap["bb_mid"] == pytest.approx(bb["mid"][-1], rel=1e-4, abs=1e-2)
    assert snap["bb_upper"] == pytest.approx(bb["up"][-1], rel=1e-4, abs=1e-2)
    assert snap["bb_lower"] == pytest.approx(bb["lo"][-1], rel=1e-4, abs=1e-2)
    assert snap["bb_pos"] == pytest.approx(
        round((closes[-1] - bb["lo"][-1]) / (bb["up"][-1] - bb["lo"][-1]), 3)
    )
    assert snap["bb_width_pct"] == pytest.approx(
        round((bb["up"][-1] - bb["lo"][-1]) / bb["mid"][-1] * 100.0, 2), abs=0.02
    )
    expected_vwap = calc_vwap(parse_closed_bars(rows, "1h", now_ms=now), "1h")[-1]
    assert snap["vwap"] == pytest.approx(expected_vwap, rel=1e-4)
    assert snap["vs_vwap_pct"] == pytest.approx(
        round((closes[-1] / expected_vwap - 1.0) * 100.0, 2), abs=0.02
    )
    assert snap["ema20"] == pytest.approx(ema_tv(closes, 20)[-1], rel=1e-4)
    assert snap["ema60"] == pytest.approx(ema_tv(closes, 60)[-1], rel=1e-4)
    assert snap["atr_pct"] > 0

    for raw_key in ("candles", "klines", "series", "closes", "ohlcv"):
        assert raw_key not in snap
    json.dumps(snap, allow_nan=False)
    assert len(json.dumps(snap)) < 1200

    # Memory rows cover every closed bar with a defined RSI (i >= 14).
    assert len(mem) == 70 - 14
    assert mem[0]["bar_ts"] == _BASE + 14 * _H1
    assert mem[-1]["bar_ts"] == _BASE + 69 * _H1
    assert mem[-1]["rsi"] == pytest.approx(round(rsi[-1], 4))
    assert mem[-1]["close"] == pytest.approx(closes[-1], rel=1e-9)
    assert mem[0]["ema20"] is None and mem[0]["ema60"] is None
    assert mem[5]["ema20"] is not None and mem[5]["ema60"] is None
    assert mem[45]["ema60"] is not None
    assert all(
        set(row) == {
            "bar_ts", "close", "rsi", "macd", "macd_signal", "macd_hist",
            "ema20", "ema60", "atr_pct",
        }
        for row in mem
    )

    _, bounded = build_indicator_bundle(rows, "SOLUSDT", "1h", now_ms=now, memory_bars=10)
    assert len(bounded) == 10 and bounded[-1]["bar_ts"] == mem[-1]["bar_ts"]
    bars = parse_closed_bars(rows, "1h", now_ms=now)
    assert build_indicator_memory_rows(bars, "1h", max_bars=0) == []


def test_short_history_and_flat_series_behaviour():
    rows = _rows_from_closes([100.0 + i for i in range(5)])
    snap, mem = build_indicator_bundle(
        rows, "BTCUSDT", "1h", now_ms=_BASE + 5 * _H1 + 100
    )
    assert snap["available"] is True
    assert snap["warmup_complete"] is False
    assert "rsi14" not in snap and "macd" not in snap and "ema60" not in snap
    assert "vwap" in snap
    assert set(snap["unavailable_indicators"]) >= {
        "rsi14", "macd", "bollinger", "ema60", "atr",
    }
    assert mem == []

    one = build_indicator_bundle(
        _rows_from_closes([100.0]), "BTCUSDT", "1h", now_ms=_BASE + _H1 + 100
    )
    assert one[0]["available"] is False
    assert one[0]["reason"] == "not_enough_closed_bars"
    assert one[0]["bars"] == 1
    assert build_indicator_snapshot_from_bars([], "BTCUSDT", "1h")["available"] is False

    flat_rows = _rows_from_closes([100.0] * 70)
    flat, _ = build_indicator_bundle(
        flat_rows, "BTCUSDT", "1h", now_ms=_BASE + 70 * _H1 + 100
    )
    assert flat["rsi14"] == pytest.approx(100.0)
    assert flat["rsi14_flat"] is True
    assert flat["rsi_zone"] == "flat"


# -- ledger memory persistence, dedupe, growth -----------------------------


def test_indicator_memory_persists_dedupes_and_grows(tmp_path):
    db = tmp_path / "indicator_memory.db"
    ledger = Ledger(db)
    closes = _closes(80)
    rows = _rows_from_closes(closes)
    now = _BASE + 80 * _H1 + 100
    _, mem = build_indicator_bundle(rows, "SOLUSDT", "1h", now_ms=now)
    assert len(mem) == 66

    try:
        assert ledger.record_indicator_memory("solusdt", "1h", mem, recorded_ms=1000) == 66
        # Idempotent: existing (symbol, interval, bar_ts) rows are ignored.
        assert ledger.record_indicator_memory("SOLUSDT", "1h", mem, recorded_ms=1500) == 0
        # Existing bars are never overwritten.
        changed = dict(mem[-1], close=999.0, rsi=99.0)
        assert ledger.record_indicator_memory("SOLUSDT", "1h", [changed]) == 0
        assert ledger.list_indicator_memory("SOLUSDT", "1h", limit=1)[0]["rsi"] == pytest.approx(
            mem[-1]["rsi"]
        )
        summary = ledger.indicator_memory_summary("SOLUSDT", "1h")
        assert summary["count"] == 66
        assert summary["first_bar_ts"] == mem[0]["bar_ts"]
        assert summary["last_bar_ts"] == mem[-1]["bar_ts"]
        assert summary["last_recorded_ms"] == 1000
        assert summary["rsi_min"] == pytest.approx(min(r["rsi"] for r in mem))
        assert summary["rsi_max"] == pytest.approx(max(r["rsi"] for r in mem))
        assert summary["rsi_avg"] == pytest.approx(
            sum(r["rsi"] for r in mem) / len(mem)
        )

        # A newly closed bar advances memory by one row.
        new_row = dict(
            mem[-1],
            bar_ts=mem[-1]["bar_ts"] + _H1,
            close=200.0,
            rsi=77.7,
            macd_hist=1.5,
        )
        assert ledger.record_indicator_memory("SOLUSDT", "1h", [new_row], recorded_ms=2000) == 1
        summary = ledger.indicator_memory_summary("SOLUSDT", "1h")
        assert summary["count"] == 67
        assert summary["last_bar_ts"] == new_row["bar_ts"]
        assert summary["last_recorded_ms"] == 2000
        latest = ledger.list_indicator_memory("SOLUSDT", "1h", limit=2)
        assert [r["bar_ts"] for r in latest] == [new_row["bar_ts"], mem[-1]["bar_ts"]]
        assert latest[0]["rsi"] == pytest.approx(77.7)

        # Batch duplicate keeps first row; malformed rows are skipped.
        dup_ts = new_row["bar_ts"] + _H1
        batch = [
            dict(new_row, bar_ts=dup_ts, close=201.0, rsi=60.0),
            dict(new_row, bar_ts=dup_ts, close=202.0, rsi=61.0),
            {"bar_ts": "bad", "close": 1.0},
            {"bar_ts": dup_ts + _H1, "close": -5.0},
            "not-a-row",
        ]
        assert ledger.record_indicator_memory("SOLUSDT", "1h", batch, recorded_ms=3000) == 1
        stored = ledger.list_indicator_memory("SOLUSDT", "1h", limit=1)[0]
        assert stored["bar_ts"] == dup_ts and stored["rsi"] == pytest.approx(60.0)
        assert ledger.record_indicator_memory("SOLUSDT", "1h", []) == 0

        # Isolation by symbol and interval.
        assert ledger.record_indicator_memory("SOLUSDT", "4h", [mem[-1]]) == 1
        assert ledger.record_indicator_memory("DOGEUSDT", "1h", [mem[-1]]) == 1
        assert ledger.indicator_memory_summary("SOLUSDT", "1h")["count"] == 68
        assert ledger.indicator_memory_summary("SOLUSDT", "4h")["count"] == 1
        assert ledger.indicator_memory_summary("DOGEUSDT", "1h")["count"] == 1
        assert ledger.indicator_memory_summary("ARKUSDT", "1h")["count"] == 0
    finally:
        ledger.close()

    reopened = Ledger(db)
    try:
        assert reopened.indicator_memory_summary("SOLUSDT", "1h")["count"] == 68
        assert len(reopened.list_indicator_memory("SOLUSDT", "1h", limit=500)) == 68
    finally:
        reopened.close()


def test_summarize_indicator_memory_compact_and_accurate():
    def row(i: int, **over: float) -> dict:
        base = {
            "bar_ts": _BASE + i * _H1,
            "close": 100.0 + i,
            "rsi": 50.0 + i,
            "macd": 1.0 + i * 0.1,
            "macd_signal": 0.5 + i * 0.05,
            "macd_hist": 0.5 + i * 0.05,
            "ema20": 101.0 + i,
            "ema60": 99.0 + i,
            "atr_pct": 1.5,
        }
        base.update(over)
        return base

    # Newest-first rows: indices 7..0, with rows[5] (5 bars before latest) rsi=60.
    rows = [row(7), row(6), row(5), row(4), row(3), row(2), row(1), row(0)]
    rows[5]["rsi"] = 60.0
    rows[0]["rsi"] = 75.0
    rows[1]["rsi"] = 70.0
    rows[0]["ema20"] = 120.0
    rows[0]["ema60"] = 100.0
    summary = {
        "count": 8,
        "first_bar_ts": rows[-1]["bar_ts"],
        "last_bar_ts": rows[0]["bar_ts"],
        "rsi_min": 40.0,
        "rsi_max": 75.0,
        "rsi_avg": 55.0,
        "last_recorded_ms": 1234,
    }
    out = summarize_indicator_memory(rows, summary, symbol="SOLUSDT", interval="1h", limit=3)
    assert out["available"] is True
    assert out["count"] == 8
    assert out["rsi"]["last"] == pytest.approx(75.0)
    assert out["rsi"]["prev"] == pytest.approx(70.0)
    assert out["rsi"]["chg_1bar"] == pytest.approx(5.0)
    assert out["rsi"]["chg_5bar"] == pytest.approx(15.0)
    assert out["rsi"]["zone"] == "overbought"
    assert out["rsi"]["min"] == pytest.approx(40.0)
    assert out["rsi"]["max"] == pytest.approx(75.0)
    assert out["rsi"]["avg"] == pytest.approx(55.0)
    assert out["macd_hist"]["last"] == pytest.approx(0.85)
    assert out["macd_hist"]["prev"] == pytest.approx(0.8)
    assert out["macd_hist"]["chg_1bar"] == pytest.approx(0.05, abs=1e-6)
    assert out["latest"]["trend"] == "up"
    assert out["latest"]["atr_pct"] == pytest.approx(1.5)
    # Recent rows are returned oldest -> newest and limited to 3.
    assert [r["bar_ts"] for r in out["recent"]] == [
        rows[2]["bar_ts"], rows[1]["bar_ts"], rows[0]["bar_ts"]
    ]
    json.dumps(out, allow_nan=False)

    empty = summarize_indicator_memory([], {"count": 0}, symbol="SOLUSDT", interval="1h")
    assert empty["count"] == 0 and empty["recent"] == [] and empty["available"] is True


# -- read tools role scoping and failure handling --------------------------


def test_new_tools_are_copilot_only_and_validate_inputs():
    for tool in ("technical_indicators", "indicator_memory", "derivatives_positioning"):
        assert tool in ROLE_TOOLS["copilot"]
        assert tool not in ROLE_TOOLS["judge"]
        assert tool not in ROLE_TOOLS["skeptic"]

    snap = {"symbol": "SOLUSDT", "interval": "1h", "available": True, "rsi14": 55.5}
    mem = {
        "available": True,
        "symbol": "SOLUSDT",
        "interval": "1h",
        "count": 2,
        "recent": [{"bar_ts": 1}, {"bar_ts": 2}, {"bar_ts": 3}],
    }
    pos = {"symbol": "SOLUSDT", "period": "1h", "available": True, "funding_8h_pct": 0.01}
    deps = {
        "chart_symbol": "SOLUSDT",
        "interval": "1h",
        "indicators": snap,
        "indicator_memory": mem,
        "positioning": pos,
    }
    assert technical_indicators(deps) == snap
    assert technical_indicators(deps, "SOLUSDT", "1h") == snap
    assert indicator_memory(deps, limit=2)["recent"] == [{"bar_ts": 2}, {"bar_ts": 3}]
    assert derivatives_positioning(deps) == pos

    calls = []

    def ind_loader(sym: str, iv: str) -> dict:
        calls.append(("ind", sym, iv))
        return {"symbol": sym, "interval": iv, "available": True, "rsi14": 42.0}

    def mem_loader(sym: str, iv: str, lim: int) -> dict:
        calls.append(("mem", sym, iv, lim))
        return {"symbol": sym, "interval": iv, "available": True, "count": 1, "recent": []}

    def pos_loader(sym: str, period: str) -> dict:
        calls.append(("pos", sym, period))
        return {"symbol": sym, "period": period, "available": True, "taker_flow": 1.0}

    deps.update(
        indicator_loader=ind_loader, memory_loader=mem_loader, positioning_loader=pos_loader
    )
    assert technical_indicators(deps, "dogeusdt", "4h")["rsi14"] == 42.0
    assert indicator_memory(deps, "DOGEUSDT", "4h", limit=99)["available"] is True
    assert derivatives_positioning(deps, "DOGEUSDT", "4h")["period"] == "4h"
    assert calls == [
        ("ind", "DOGEUSDT", "4h"),
        ("mem", "DOGEUSDT", "4h", 10),
        ("pos", "DOGEUSDT", "4h"),
    ]

    assert technical_indicators({}, None, "1h")["reason"] == "no_symbol"
    assert technical_indicators({"chart_symbol": "SOLUSDT"}, None, None)["reason"] == "no_interval"
    assert technical_indicators({"chart_symbol": "bad sym", "interval": "1h"})["reason"] == "invalid_symbol"
    assert technical_indicators(deps, "SOLUSDT", "2m")["reason"] == "unsupported_interval"
    assert indicator_memory(deps, "SOLUSDT", "7m")["reason"] == "unsupported_interval"
    bad_period = derivatives_positioning(deps, "SOLUSDT", "8h")
    assert bad_period["available"] is False and bad_period["reason"] == "unsupported_period"
    assert "1h" in bad_period["allowed_periods"]

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    err = technical_indicators({"indicator_loader": boom, "chart_symbol": "SOLUSDT", "interval": "1h"})
    assert err["available"] is False and err["reason"] == "indicators_failed"
    merr = indicator_memory({"memory_loader": boom, "chart_symbol": "SOLUSDT", "interval": "1h"})
    assert merr["available"] is False and merr["reason"] == "memory_failed"
    perr = derivatives_positioning(
        {"positioning_loader": boom, "chart_symbol": "SOLUSDT", "interval": "1h"}
    )
    assert perr["available"] is False and perr["reason"] == "positioning_failed"

    # Degrade gracefully when market data is not configured.
    offline = technical_indicators({"chart_symbol": "SOLUSDT", "interval": "1h"})
    assert offline["available"] is False and offline["reason"] == "market_data_unavailable"
    assert positioning_period_for("1m") == "5m"
    assert positioning_period_for("1h") == "1h"
    assert positioning_period_for("1w") == "1d"


# -- MarketData positioning proxy ------------------------------------------


def test_positioning_aggregates_public_proxy_fields_and_caches():
    fake = FakeMarketRequest()
    md = MarketData(fake)
    out = md.positioning("btcusdt", "1h")

    assert out["symbol"] == "BTCUSDT"
    assert out["period"] == "1h"
    assert out["available"] is True
    assert out["source"] == "binance_public_futures"
    assert out["missing"] == []
    assert out["last_price"] == pytest.approx(100.0)
    assert out["chg_24h_pct"] == pytest.approx(2.5)
    assert out["dvol_24h_musd"] == pytest.approx(50.0)
    assert out["mark_price"] == pytest.approx(100.1)
    assert out["funding_8h_pct"] == pytest.approx(0.025)
    assert out["open_interest"] == pytest.approx(1092.0)
    assert out["open_interest_usd_musd"] == round(109200.0 / 1_000_000.0, 2)
    assert out["oi_change_window_pct"] == pytest.approx(9.2)
    assert out["oi_change_last3_pct"] == pytest.approx((1092 / 1080 - 1) * 100, abs=0.01)
    assert out["oi_window_bars"] == 24 and out["oi_window_hours"] == pytest.approx(23.0)
    assert out["top_account_ratio"] == pytest.approx(2.5)
    assert out["top_account_ratio_prev"] == pytest.approx(2.0)
    assert out["top_account_ratio_chg"] == pytest.approx(0.5)
    assert out["top_account_long_pct"] == pytest.approx(72.0)
    assert out["top_account_short_pct"] == pytest.approx(28.0)
    assert out["top_position_ratio"] == pytest.approx(1.8)
    assert out["global_account_ratio"] == pytest.approx(1.4)
    assert out["taker_buy_sell_ratio"] == pytest.approx(1.2)
    assert out["taker_buy_sell_ratio_prev"] == pytest.approx(1.0)
    assert out["taker_buy_sell_ratio_chg"] == pytest.approx(0.2)
    assert out["taker_buy_vol"] == pytest.approx(300.0)
    assert out["taker_sell_vol"] == pytest.approx(250.0)
    assert out["best_bid"] == pytest.approx(99.9) and out["best_ask"] == pytest.approx(100.1)
    assert out["spread_pct"] == pytest.approx(0.2, abs=1e-4)
    assert out["book_bid_usd_musd"] == round(2995.0 / 1_000_000.0, 3)
    assert out["book_ask_usd_musd"] == round(500.5 / 1_000_000.0, 3)
    assert out["book_imbalance_pct"] == pytest.approx(
        (2995.0 - 500.5) / (2995.0 + 500.5) * 100.0, abs=0.02
    )
    assert out["book_depth_levels"] == 3
    assert "not individual whale identification" in out["note"].lower()
    assert all(path in PUBLIC_WHITELIST for path, _ in fake.calls)
    json.dumps(out, allow_nan=False)

    # Short TTL cache serves the repeat without extra upstream calls.
    before = len(fake.calls)
    assert md.positioning("BTCUSDT", "1h")["open_interest"] == pytest.approx(1092.0)
    assert len(fake.calls) == before

    with pytest.raises(ValueError, match="unsupported period"):
        md.positioning("BTCUSDT", "8h")


def test_positioning_reports_partial_and_total_failures_honestly():
    partial_client = FakeMarketRequest(
        fail_paths={"/futures/data/topLongShortPositionRatio", "/fapi/v1/depth"}
    )
    out = MarketData(partial_client).positioning("SOLUSDT", "4h")
    assert out["available"] is True
    assert set(out["missing"]) == {"top_position", "orderbook_depth"}
    assert out["top_account_ratio"] == pytest.approx(2.5)
    assert "top_position_ratio" not in out and "book_imbalance_pct" not in out

    # Error payload dicts must not be mistaken for data rows.
    err_client = FakeMarketRequest(
        error_paths={
            "/futures/data/openInterestHist",
            "/futures/data/topLongShortAccountRatio",
            "/futures/data/topLongShortPositionRatio",
            "/futures/data/globalLongShortAccountRatio",
            "/futures/data/takerlongshortRatio",
            "/fapi/v1/depth",
        }
    )
    err = MarketData(err_client).positioning("SOLUSDT", "1h")
    assert err["available"] is True  # ticker + premium/funding still usable
    assert "open_interest" not in err and "oi_window_bars" not in err
    assert "top_account_ratio" not in err and "taker_buy_sell_ratio" not in err
    assert set(err["missing"]) == {
        "open_interest_hist",
        "top_account",
        "top_position",
        "global_account",
        "taker_flow",
        "orderbook_depth",
    }

    # Ticker alone is not a positioning proxy; all flow blocks failing is unavailable.
    total_fail = FakeMarketRequest(
        fail_paths={
            "/fapi/v1/premiumIndex",
            "/futures/data/openInterestHist",
            "/futures/data/topLongShortAccountRatio",
            "/futures/data/topLongShortPositionRatio",
            "/futures/data/globalLongShortAccountRatio",
            "/futures/data/takerlongshortRatio",
            "/fapi/v1/depth",
        }
    )
    off = MarketData(total_fail).positioning("SOLUSDT", "1h")
    assert off["available"] is False
    assert off["reason"] == "flow_unavailable"
    assert off["last_price"] == pytest.approx(100.0)


# -- orchestrator context, persistence growth and tool wiring --------------


def test_orchestrator_chat_records_and_advances_indicator_memory():
    real_now = int(time.time() * 1000)
    bucket = (real_now // _H1) * _H1
    closes = _closes(80)
    rows = _rows_from_closes(closes, start=bucket - 80 * _H1)
    fake = FakeMarketRequest(rows)
    md = MarketData(fake)
    svc = build_service()
    svc.scan()
    now1 = bucket + 500

    snap1 = svc.market_indicators("SOLUSDT", "1h", market_data=md, now_ms=now1)
    assert snap1["available"] is True
    assert snap1["bars"] == 80
    summary1 = svc.ledger.indicator_memory_summary("SOLUSDT", "1h")
    assert summary1["count"] == 66
    assert summary1["last_bar_ts"] == snap1["as_of_ms"]
    # Repeat does not duplicate rows.
    svc.market_indicators("SOLUSDT", "1h", market_data=md, now_ms=now1 + 1000)
    assert svc.ledger.indicator_memory_summary("SOLUSDT", "1h")["count"] == 66

    # Next hour closes: add one closed bar plus one forming bar, then chat.
    new_close = closes[-1] + 3.0
    new_row = [
        bucket,
        str(closes[-1]),
        str(new_close + 0.5),
        str(closes[-1] - 0.5),
        str(new_close),
        "100",
        bucket + _H1 - 1,
    ]
    forming_ts = bucket + _H1
    forming_row = [
        forming_ts,
        str(new_close),
        "9999",
        "1",
        "9999",
        "999999",
        forming_ts + _H1 - 1,
    ]
    fake.rows = [*rows, new_row, forming_row]
    md.clear_cache()
    now2 = forming_ts + 500

    out = svc.chat(
        "What does RSI memory show for SOLUSDT?",
        symbol="SOLUSDT",
        interval="1h",
        now_ms=now2,
        market_data=md,
    )
    assert out["reply"]
    summary2 = svc.ledger.indicator_memory_summary("SOLUSDT", "1h")
    assert summary2["count"] == 67
    assert summary2["last_bar_ts"] == bucket
    snap2 = md.indicators("SOLUSDT", "1h", now_ms=now2)
    assert snap2["as_of_ms"] == bucket and snap2["bars"] == 81

    mem = svc.market_indicator_memory("SOLUSDT", "1h", limit=5)
    assert mem["summary"]["count"] == 67
    assert len(mem["recent"]) == 5
    assert mem["recent"][0]["bar_ts"] == bucket
    assert mem["recent"][0]["close"] == pytest.approx(new_close, rel=1e-9)
    assert mem["summary"]["last_recorded_ms"] == now2

    # Context helper also returns compact persisted memory.
    ctx = svc._indicator_memory_context("SOLUSDT", "1h", limit=5)
    assert ctx["available"] is True and ctx["count"] == 67
    assert ctx["rsi"]["last"] == pytest.approx(round(mem["recent"][0]["rsi"], 2))
    assert len(json.dumps(ctx)) < 2000


def test_orchestrator_degrades_without_market_data():
    svc = build_service()
    svc.scan()
    out = svc.chat(
        "Check RSI and flow.",
        symbol="SOLUSDT",
        interval="1h",
        market_data=None,
    )
    assert out["reply"]
    ctx = svc._indicator_context("SOLUSDT", "1h", None, 1_800_000_000_000)
    assert ctx is not None and ctx["available"] is False
    assert ctx["reason"] == "market_data_unavailable"
    mem = svc._indicator_memory_context("SOLUSDT", "1h")
    assert mem["count"] == 0 and mem["recent"] == []


@pytest.mark.parametrize(
    ("tool", "result"),
    [
        (
            "technical_indicators",
            {"symbol": "SOLUSDT", "interval": "1h", "available": True, "rsi14": 55.5},
        ),
        (
            "indicator_memory",
            {"symbol": "SOLUSDT", "interval": "1h", "available": True, "count": 3, "recent": []},
        ),
        (
            "derivatives_positioning",
            {"symbol": "SOLUSDT", "period": "1h", "available": True, "funding_8h_pct": 0.01},
        ),
    ],
)
def test_chat_model_can_call_new_tools_end_to_end(tool, result):
    calls = []

    def ti(sym: str, iv: str) -> dict:
        calls.append(("ind", sym, iv))
        return result

    def mem(sym: str, iv: str, lim: int = 5) -> dict:
        calls.append(("mem", sym, iv, lim))
        return result

    def pos(sym: str, period: str) -> dict:
        calls.append(("pos", sym, period))
        return result

    j = Judge(
        model_spec="test",
        chat_model_override=TestModel(custom_output_text="final answer", call_tools=[tool]),
        max_chat_chars=160,
    )
    run = j.chat(
        "Check the chart.",
        digest=make_digest(),
        chart_symbol="SOLUSDT",
        interval="1h",
        indicators=result if tool == "technical_indicators" else None,
        indicator_memory=result if tool == "indicator_memory" else None,
        indicator_loader=ti,
        memory_loader=mem,
        positioning_loader=pos,
    )
    assert run.reply.reply == "final answer"
    assert run.reply.requests >= 2
    returned = [
        part
        for msg in run.new_messages
        for part in getattr(msg, "parts", [])
        if isinstance(part, ToolReturnPart) and part.tool_name == tool
    ]
    assert returned and returned[0].content == result
    if tool == "indicator_memory":
        assert calls == [("mem", "SOLUSDT", "1h", 5)]
    elif tool == "derivatives_positioning":
        assert calls == [("pos", "SOLUSDT", "1h")]
    else:
        assert calls == []  # preloaded chart snapshot served without refetch


# -- authenticated API routes and UI wiring --------------------------------


def test_indicators_memory_and_positioning_api_routes():
    real_now = int(time.time() * 1000)
    bucket = (real_now // _H1) * _H1
    rows = _rows_from_closes(_closes(120), start=bucket - 120 * _H1)
    fake = FakeMarketRequest(rows)
    md = MarketData(fake)
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, market_data=md)
    paths = (
        "/api/market/indicators?symbol=SOLUSDT&interval=1h",
        "/api/market/positioning?symbol=SOLUSDT&period=1h",
        "/api/memory/indicators?symbol=SOLUSDT&interval=1h",
    )
    with TestClient(app) as c:
        for path in paths:
            assert c.get(path).status_code == 401, path

        # Validation matches existing market routes.
        assert c.get(
            "/api/market/indicators?symbol=solusdt&interval=1h", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/market/indicators?symbol=SOLUSDT&interval=2m", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/market/positioning?symbol=SOLUSDT&period=8h", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/memory/indicators?symbol=SOLUSDT&interval=1h&limit=0", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/memory/indicators?symbol=SOLUSDT&interval=1h&limit=501", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/market/anything?symbol=SOLUSDT", headers=auth_headers()
        ).status_code == 404

        ind = c.get(
            "/api/market/indicators?symbol=SOLUSDT&interval=1h", headers=auth_headers()
        )
        assert ind.status_code == 200, ind.text
        body = ind.json()
        assert body["available"] is True
        assert body["symbol"] == "SOLUSDT" and body["interval"] == "1h"
        assert body["source"] == "closed_klines" and body["bars"] == 120
        assert 0 <= body["rsi14"] <= 100
        assert "macd_hist" in body and "vwap" in body and "atr_pct" in body

        mem = c.get(
            "/api/memory/indicators?symbol=SOLUSDT&interval=1h&limit=5",
            headers=auth_headers(),
        )
        assert mem.status_code == 200
        mb = mem.json()
        assert mb["symbol"] == "SOLUSDT" and mb["interval"] == "1h"
        assert mb["summary"]["count"] == 106  # 120 closed bars minus RSI warmup 14
        assert mb["summary"]["last_bar_ts"] == body["as_of_ms"]
        assert mb["summary"]["last_recorded_ms"] is not None
        assert len(mb["recent"]) == 5
        assert mb["recent"][0]["bar_ts"] == body["as_of_ms"]
        assert mb["recent"][0]["rsi"] == pytest.approx(round(body["rsi14"], 4), abs=0.01)

        # Repeat indicator call dedupes memory rows; unknown symbol is empty.
        assert c.get(
            "/api/market/indicators?symbol=SOLUSDT&interval=1h", headers=auth_headers()
        ).status_code == 200
        mem2 = c.get(
            "/api/memory/indicators?symbol=SOLUSDT&interval=1h", headers=auth_headers()
        ).json()
        assert mem2["summary"]["count"] == 106
        empty = c.get(
            "/api/memory/indicators?symbol=ARKUSDT&interval=4h", headers=auth_headers()
        )
        assert empty.status_code == 200 and empty.json()["summary"]["count"] == 0

        pos = c.get(
            "/api/market/positioning?symbol=SOLUSDT&period=1h", headers=auth_headers()
        )
        assert pos.status_code == 200, pos.text
        pb = pos.json()
        assert pb["available"] is True and pb["period"] == "1h"
        assert pb["funding_8h_pct"] == pytest.approx(0.025)
        assert pb["open_interest"] == pytest.approx(1092.0)
        assert pb["missing"] == []
        assert all(path in PUBLIC_WHITELIST for path, _ in fake.calls)

    # All positioning flow failing -> 502, partial data -> 200.
    failing = FakeMarketRequest(
        fail_paths={
            "/fapi/v1/premiumIndex",
            "/futures/data/openInterestHist",
            "/futures/data/topLongShortAccountRatio",
            "/futures/data/topLongShortPositionRatio",
            "/futures/data/globalLongShortAccountRatio",
            "/futures/data/takerlongshortRatio",
            "/fapi/v1/depth",
        }
    )
    app_fail = create_app(svc, api_key=API_KEY, market_data=MarketData(failing))
    with TestClient(app_fail) as c:
        r = c.get(
            "/api/market/positioning?symbol=SOLUSDT&period=1h", headers=auth_headers()
        )
        assert r.status_code == 502 and r.json()["detail"] == "market_data_failed"

    # No market data configured -> 503 for market routes, memory still works.
    app_off = create_app(svc, api_key=API_KEY, market_data=None)
    with TestClient(app_off) as c:
        assert c.get(
            "/api/market/indicators?symbol=SOLUSDT&interval=1h", headers=auth_headers()
        ).status_code == 503
        assert c.get(
            "/api/market/positioning?symbol=SOLUSDT&period=1h", headers=auth_headers()
        ).status_code == 503
        assert c.get(
            "/api/memory/indicators?symbol=SOLUSDT&interval=1h", headers=auth_headers()
        ).status_code == 200


def test_ui_exposes_indicator_prompts_and_auto_memory_sync():
    html = ui_source_text()
    assert "RSI / MACD" in html and "Flow / positioning" in html
    assert "syncIndicatorMemory" in html
    assert "/market/indicators?symbol=" in html
