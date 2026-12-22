import importlib.util
import math
import sys
import time
from pathlib import Path

import pytest

from sika_x7_agent.config import StrategyParams
from sika_x7_agent.perception.kernel import (
    FOUR_H_MS,
    calc_atr_14,
    calc_ema,
    calc_log_returns,
    closed_4h_bars,
    compute_coin_feature,
    compute_live_z,
    compute_regime,
    parse_klines,
    window_pair_stats,
)
from sika_x7_agent.perception.service import PerceptionService
from tests.helpers import NOW_MS, generate_market, raw_from_bars


def test_calc_ema_known_values():
    assert calc_ema([1, 2, 3, 4, 5], 3) == pytest.approx([1.0, 1.5, 2.25, 3.125, 4.0625])
    assert calc_ema([], 3) == []


def test_log_returns_skip_none_and_nonpositive():
    out = calc_log_returns([100.0, 110.0, None, 121.0, 0.0])
    assert out[0] is None
    assert out[1] == pytest.approx(math.log(1.1))
    assert out[2] is None
    assert out[3] is None  # previous close is None
    assert out[4] is None


def test_window_pair_stats_perfect_linear():
    xs = [0.01, -0.02, 0.03, 0.01, -0.01]
    ys = [2 * x for x in xs]
    beta, corr = window_pair_stats(xs, ys, len(xs) - 1, 5)
    assert beta == pytest.approx(2.0)
    assert corr == pytest.approx(1.0)

    # Beta is clamped to [0.3, 2.5]
    beta2, _ = window_pair_stats(xs, [10 * x for x in xs], len(xs) - 1, 5)
    assert beta2 == pytest.approx(2.5)


def test_calc_atr_14_constant_range():
    highs = [10.0] * 15
    lows = [9.0] * 15
    closes = [9.5] * 15
    # TR = max(1, |10-9.5|, |9-9.5|) = 1 for each of 14 bars
    assert calc_atr_14(highs, lows, closes) == pytest.approx(1.0)
    assert calc_atr_14(highs[:14], lows[:14], closes[:14]) is None


def test_closed_4h_bars_filters_forming_bar():
    now = NOW_MS
    bucket = (now // FOUR_H_MS) * FOUR_H_MS
    raw = [
        [bucket - 2 * FOUR_H_MS, "1", "2", "0.5", "1.5", "10"],
        [bucket - FOUR_H_MS, "1.5", "2", "1", "1.8", "10"],
        [bucket, "1.8", "2", "1", "1.9", "10"],  # forming bar
    ]
    closed = closed_4h_bars(raw, now)
    assert [b["ts"] for b in closed] == [bucket - 2 * FOUR_H_MS, bucket - FOUR_H_MS]


def test_closed_4h_bars_sorts_and_dedupes_first_wins():
    now = NOW_MS
    bucket = (now // FOUR_H_MS) * FOUR_H_MS
    raw = [
        [bucket - 2 * FOUR_H_MS, "1", "2", "0.5", "1.5", "10"],
        [bucket, "9", "9", "9", "9", "9"],
        [bucket - FOUR_H_MS, "2", "3", "1", "2.5", "20"],
        [bucket - 2 * FOUR_H_MS, "7", "7", "7", "7", "70"],  # duplicate; first wins
    ]
    closed = closed_4h_bars(raw, now)
    assert [b["ts"] for b in closed] == [bucket - 2 * FOUR_H_MS, bucket - FOUR_H_MS]
    assert closed[0]["c"] == 1.5 and closed[0]["v"] == 10.0
    assert closed[1]["c"] == 2.5


def test_compute_regime_bull_bear_chop():
    up = [{"c": float(100 + i)} for i in range(80)]
    assert compute_regime(up)["regime"] == "BULL"
    down = [{"c": float(200 - i)} for i in range(80)]
    assert compute_regime(down)["regime"] == "BEAR"
    flat = [{"c": 100.0} for _ in range(80)]
    assert compute_regime(flat)["regime"] == "CHOP"


def test_compute_coin_feature_and_live_z_on_fixture():
    m = generate_market(now_ms=NOW_MS)
    btc_bars = m["BTCUSDT"]
    alt_bars = m["SOLUSDT"]
    feat = compute_coin_feature(btc_bars, alt_bars)
    assert feat is not None
    assert feat["corr10"] >= 0.65
    assert feat["corr30"] >= 0.65
    assert feat["beta"] >= 1.15
    assert feat["dvol_24h"] > 30_000_000
    assert feat["atr_14"] > 0
    assert feat["z_24h"] <= -1.5

    # Live Z combines the last 5 stored residuals plus the live-forming residual.
    px, btc_px = feat["closed_px"], btc_bars[-1]["c"]
    z_same = compute_live_z(feat, px, btc_px, btc_px)
    expected_live = sum(feat["last_5_resid"]) / (feat["std_42"] + 1e-9)
    assert z_same == pytest.approx(expected_live)
    # Crash in live price makes LONG residual more negative.
    z_crash = compute_live_z(feat, feat["closed_px"] * 0.98, btc_bars[-1]["c"], btc_bars[-1]["c"])
    assert z_crash < z_same


def test_parse_klines_roundtrip():
    bars = parse_klines([[1000, "1", "2", "0.5", "1.5", "42"]])
    assert bars[0] == {"ts": 1000, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 42.0}


def test_parity_with_reference_sika_x7_kernel():
    ref_path = Path("/home/btclord/Music/sniper_v7/sika_x7.py")
    if not ref_path.exists():
        pytest.skip("reference sika_x7.py not present")
    spec = importlib.util.spec_from_file_location("sika_x7_ref", ref_path)
    assert spec and spec.loader
    ref = importlib.util.module_from_spec(spec)
    sys.modules["sika_x7_ref"] = ref
    spec.loader.exec_module(ref)

    vals = [100.0 + i * 0.7 + (i % 3) for i in range(30)]
    assert calc_ema(vals, 20) == pytest.approx(ref.calc_ema(vals, 20), abs=1e-12)
    rets = calc_log_returns(vals)
    assert [x for x in rets if x is not None] == pytest.approx(
        [x for x in ref.calc_log_returns(vals) if x is not None], abs=1e-12
    )
    assert window_pair_stats(rets, rets, 29, 20) == pytest.approx(
        ref.window_pair_stats(rets, rets, 29, 20), abs=1e-12
    )

    highs = [v + 1 for v in vals]
    lows = [v - 1 for v in vals]
    assert calc_atr_14(highs, lows, vals) == pytest.approx(
        ref.calc_atr_14(highs, lows, vals), abs=1e-12
    )


def test_full_feature_parity_with_reference_radar(tmp_path):
    ref_path = Path("/home/btclord/Music/sniper_v7/sika_x7.py")
    if not ref_path.exists():
        pytest.skip("reference sika_x7.py not present")
    spec = importlib.util.spec_from_file_location("sika_x7_ref", ref_path)
    assert spec and spec.loader
    ref = importlib.util.module_from_spec(spec)
    sys.modules["sika_x7_ref"] = ref
    spec.loader.exec_module(ref)

    now = int(time.time() * 1000)
    markets = generate_market(now_ms=now)
    raw = {sym: raw_from_bars(bars) for sym, bars in markets.items()}

    class FakeRefClient:
        def get_json(self, path, params=None, timeout=None):
            if path == "/fapi/v1/exchangeInfo":
                return {
                    "symbols": [
                        {
                            "symbol": s,
                            "status": "TRADING",
                            "contractType": "PERPETUAL",
                            "quoteAsset": "USDT",
                            "marginAsset": "USDT",
                            "baseAsset": s.replace("USDT", ""),
                        }
                        for s in raw
                    ]
                }
            if path == "/fapi/v1/ticker/24hr":
                return [
                    {
                        "symbol": s,
                        "lastPrice": str(bars[-1]["c"]),
                        "quoteVolume": "120000000",
                    }
                    for s, bars in markets.items()
                ]
            if path == "/fapi/v1/premiumIndex":
                return [{"symbol": s, "lastFundingRate": "0.0001"} for s in raw]
            if path == "/fapi/v1/klines":
                sym = params["symbol"]
                start = params.get("startTime", 0)
                rows = [r for r in raw[sym] if int(r[0]) >= start]
                return rows[-int(params.get("limit", 300)):]
            raise KeyError(path)

        # Same fake exposed through PerceptionService's narrow client interface.
        def exchange_info(self):
            return self.get_json("/fapi/v1/exchangeInfo")

        def ticker_24hr(self):
            return self.get_json("/fapi/v1/ticker/24hr")

        def premium_index(self):
            return self.get_json("/fapi/v1/premiumIndex")

        def klines(self, symbol, interval="4h", limit=220, start_time=None):
            params = {"symbol": symbol, "interval": interval, "limit": limit}
            if start_time is not None:
                params["startTime"] = int(start_time)
            return self.get_json("/fapi/v1/klines", params=params)

    engine = ref.RadarEngine(FakeRefClient(), str(tmp_path))
    engine.full_scan()
    ref_features = engine._universe_cache["coin_features"]
    assert set(ref_features) == {"SOLUSDT", "DOGEUSDT"}

    btc_bars = closed_4h_bars(raw["BTCUSDT"], now)
    keys = (
        "closed_px", "last_bar_hi", "last_bar_lo", "dvol_24h", "corr10", "corr30",
        "beta", "z_24h", "std_42", "rs_7d", "atr_14", "c_7d",
    )
    for sym in ("SOLUSDT", "DOGEUSDT"):
        ours = compute_coin_feature(btc_bars, closed_4h_bars(raw[sym], now))
        theirs = ref_features[sym]
        assert ours is not None
        for key in keys:
            assert ours[key] == pytest.approx(theirs[key], rel=1e-12, abs=1e-12), (sym, key)
        assert ours["last_5_resid"] == pytest.approx(theirs["last_5_resid"], rel=1e-12, abs=1e-12)

    # Service-level scan uses the same 40d/300-bar fetch window, symbol
    # universe, EMA regime and closed-Z candidate set as the reference.
    svc = PerceptionService(FakeRefClient(), strategy=StrategyParams())
    state = svc.scan(now_ms=now, force=True)
    uc = engine._universe_cache
    expected_regime = (
        "BULL" if "BULL" in uc["regime"] else ("BEAR" if "BEAR" in uc["regime"] else "CHOP")
    )
    assert state["btc_state"]["regime"] == expected_regime
    assert svc.btc_state()["ema20"] == pytest.approx(uc["btc_ema20"], rel=1e-12, abs=1e-12)
    assert svc.btc_state()["ema60"] == pytest.approx(uc["btc_ema60"], rel=1e-12, abs=1e-12)
    for sym in ("SOLUSDT", "DOGEUSDT"):
        ours = svc.feature(sym)
        theirs = ref_features[sym]
        assert ours is not None
        for key in keys:
            assert ours[key] == pytest.approx(theirs[key], rel=1e-12, abs=1e-12), ("svc", sym, key)
    ref_signal_symbols = {s["coin"] for s in engine.get_state()["signals"]}
    assert {c.symbol for c in svc.candidates()} == ref_signal_symbols
    assert all(c.trigger == "CLOSED" for c in svc.candidates())
