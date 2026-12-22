"""Offline tests for the RiskIntel engine (Market Weather / News Gate / X-Ray).

All data comes from an in-memory fake of the whitelisted Binance public client;
nothing touches the network. The fixture builds 1450 closed 4h bars per coin
plus a still-forming bar, and engineers one volume-confirmed decoupled mover.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
from sika_x7_agent.risk_intel import (
    BTC_WORST5_FLUSH_PCT,
    CLIP_MAD,
    COOLDOWN_SECONDS,
    CRASH_DELTA_RHO,
    CRASH_GATE_FRAC,
    CRASH_VOL_MULT,
    DECOUPLED_Z_TRIGGER,
    EXCLUDED_SYMBOLS,
    MIN_VOL_Z,
    RiskIntel,
    _json_safe,
    compact_json,
    normalize_symbol,
    render_text,
)

FOUR_H_MS = 4 * 3600 * 1000
_RAW_NOW = 1_800_000_000_000
_BUCKET = (_RAW_NOW // FOUR_H_MS) * FOUR_H_MS
NOW_MS = _BUCKET + 2 * 3600 * 1000  # mid-bucket: latest closed bar ends at _BUCKET - 1
NOW_S = NOW_MS / 1000.0
N_CLOSED = 1450

SYMBOLS = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT",
    "ADAUSDT", "AVAXUSDT", "LINKUSDT", "DOTUSDT", "MATICUSDT", "LTCUSDT",
    "ATOMUSDT", "UNIUSDT", "NEARUSDT", "ARBUSDT", "OPUSDT", "APTUSDT",
]
MOVER = "SOLUSDT"

_BASE_PX = {
    "BTCUSDT": 60000.0, "ETHUSDT": 3000.0, "SOLUSDT": 150.0, "BNBUSDT": 600.0,
    "XRPUSDT": 0.6, "DOGEUSDT": 0.15, "ADAUSDT": 0.45, "AVAXUSDT": 35.0,
    "LINKUSDT": 15.0, "DOTUSDT": 7.0, "MATICUSDT": 0.8, "LTCUSDT": 80.0,
    "ATOMUSDT": 9.0, "UNIUSDT": 10.0, "NEARUSDT": 5.0, "ARBUSDT": 1.1,
    "OPUSDT": 2.0, "APTUSDT": 9.0,
}


def _build_klines() -> tuple[dict[str, list[list[float]]], dict[str, float]]:
    rng = np.random.default_rng(12345)
    betas = {
        s: (1.0 if s == "BTCUSDT" else round(0.5 + (i % 7) * 0.25, 2))
        for i, s in enumerate(SYMBOLS)
    }
    vol_base = {
        s: (1_000_000_000.0 if s == "BTCUSDT" else max(4e7, 3e8 / max(i, 1)))
        for i, s in enumerate(SYMBOLS)
    }
    factor = rng.normal(0.0002, 0.009, N_CLOSED)
    factor[-1] = 0.001
    rets = np.zeros((N_CLOSED, len(SYMBOLS)))
    for j, sym in enumerate(SYMBOLS):
        idio = rng.normal(0.0, 0.004, N_CLOSED)
        rets[:, j] = betas[sym] * factor + idio
        rets[0, j] = 0.0
        if sym == "BTCUSDT":
            rets[-1, j] = 0.001
        elif sym == MOVER:
            rets[-1, j] = betas[sym] * 0.001 - 0.12
        else:
            rets[-1, j] = betas[sym] * 0.001 + 0.00005

    first_open = _BUCKET - N_CLOSED * FOUR_H_MS
    rows_by_sym: dict[str, list[list[float]]] = {}
    for j, sym in enumerate(SYMBOLS):
        closes = _BASE_PX[sym] * np.exp(np.cumsum(rets[:, j]))
        noise_rng = np.random.default_rng(900 + j)
        rows: list[list[float]] = []
        prev = float(closes[0])
        for i in range(N_CLOSED):
            open_ms = first_open + i * FOUR_H_MS
            close_ms = open_ms + FOUR_H_MS - 1
            c = float(closes[i])
            o = prev
            qvol = vol_base[sym] * float(np.exp(noise_rng.normal(0.0, 0.08)))
            if sym == MOVER and i == N_CLOSED - 1:
                qvol *= 8.0
            vol = qvol / max(c, 1e-9)
            rows.append(
                [
                    open_ms, o, max(o, c) * 1.001, min(o, c) * 0.999, c,
                    vol, close_ms, qvol, 120, 0, 0, 0,
                ]
            )
            prev = c
        # Still-forming bar: close_time is in the future and must be filtered out.
        open_ms = _BUCKET
        close_ms = open_ms + FOUR_H_MS - 1
        c = float(closes[-1] * 1.01)
        o = float(closes[-1])
        qvol = vol_base[sym]
        rows.append(
            [
                open_ms, o, max(o, c) * 1.001, min(o, c) * 0.999, c,
                qvol / c, close_ms, qvol, 5, 0, 0, 0,
            ]
        )
        rows_by_sym[sym] = rows
    return rows_by_sym, vol_base


_ROWS_BY_SYM, _VOL_BASE = _build_klines()


class FakeRiskClient:
    """In-memory stand-in for BinancePublicClient.request (whitelist-checked)."""

    def __init__(self, *, rows_by_sym: dict[str, list[list[float]]] | None = None,
                 vol_base: dict[str, float] | None = None):
        self.rows_by_sym = rows_by_sym if rows_by_sym is not None else _ROWS_BY_SYM
        self.vol_base = vol_base if vol_base is not None else _VOL_BASE
        self.calls: list[tuple[str, dict]] = []
        self.paths: set[str] = set()

    def request(self, path: str, params: dict | None = None):
        assert path in PUBLIC_WHITELIST, f"non-whitelisted path {path}"
        params = dict(params or {})
        self.calls.append((path, params))
        self.paths.add(path)
        if path == "/fapi/v1/exchangeInfo":
            syms = [
                {
                    "symbol": s,
                    "status": "TRADING",
                    "contractType": "PERPETUAL",
                    "quoteAsset": "USDT",
                }
                for s in self.rows_by_sym
            ]
            # Excluded stablecoin + non-perpetual high-volume contracts must be ignored.
            syms += [
                {"symbol": "USDCUSDT", "status": "TRADING",
                 "contractType": "PERPETUAL", "quoteAsset": "USDT"},
                {"symbol": "OLDUSDT", "status": "TRADING",
                 "contractType": "CURRENT_QUARTER", "quoteAsset": "USDT"},
            ]
            return {"symbols": syms}
        if path == "/fapi/v1/ticker/24hr":
            out = [
                {"symbol": s, "quoteVolume": str(self.vol_base.get(s, 1e8))}
                for s in self.rows_by_sym
            ]
            out += [
                {"symbol": "USDCUSDT", "quoteVolume": "999999999999"},
                {"symbol": "OLDUSDT", "quoteVolume": "999999999999"},
            ]
            return out
        if path == "/fapi/v1/klines":
            sym = params["symbol"]
            if sym not in self.rows_by_sym:
                raise RuntimeError(f"unknown symbol {sym}")
            limit = int(params.get("limit", 220))
            return self.rows_by_sym[sym][-limit:]
        if path == "/futures/data/openInterestHist":
            sym = params["symbol"]
            if sym not in self.rows_by_sym:
                raise RuntimeError(f"unknown symbol {sym}")
            # 2.5% per 4h step -> oi1b ~= 2.5%, fresh_shorts on a down bar.
            return [
                {"symbol": sym, "sumOpenInterest": str(100.0 * (1.025 ** i))}
                for i in range(6)
            ]
        if path == "/fapi/v1/premiumIndex":
            sym = params.get("symbol")
            if sym:
                if sym not in self.rows_by_sym:
                    raise RuntimeError(f"unknown symbol {sym}")
                return {"symbol": sym, "lastFundingRate": "0.0001"}
            return [
                {"symbol": s, "lastFundingRate": "0.0001"} for s in self.rows_by_sym
            ]
        if path == "/fapi/v1/openInterest":
            return {"symbol": params.get("symbol"), "openInterest": "1000"}
        raise RuntimeError(f"unexpected path {path}")


class FakeRiskMD:
    """Minimal MarketData-like wrapper with call counters (no real-time TTL)."""

    def __init__(self, client: FakeRiskClient | None = None):
        self.client = client or FakeRiskClient()
        self.klines_calls = 0
        self.request_calls: list[tuple[str, dict]] = []

    def klines(self, symbol: str, interval: str = "4h", limit: int = 220,
               end_time: int | None = None):
        assert interval == "4h"
        self.klines_calls += 1
        return self.client.request(
            "/fapi/v1/klines",
            {"symbol": symbol, "interval": interval, "limit": int(limit)},
        )

    def _cached_request(self, path: str, params: dict | None, ttl_s: float):
        self.request_calls.append((path, dict(params or {})))
        return self.client.request(path, params)


def _engine() -> tuple[RiskIntel, FakeRiskMD]:
    md = FakeRiskMD()
    return RiskIntel(md, now_fn=lambda: NOW_S), md


# ---------------------------------------------------------------- constants

def test_calibration_constants_are_faithful():
    assert CRASH_DELTA_RHO == pytest.approx(0.11)
    assert CRASH_VOL_MULT == pytest.approx(1.49)
    assert BTC_WORST5_FLUSH_PCT == pytest.approx(93.8)
    assert CRASH_GATE_FRAC == pytest.approx(0.30)
    assert DECOUPLED_Z_TRIGGER == pytest.approx(2.5)
    assert MIN_VOL_Z == pytest.approx(0.5)
    assert COOLDOWN_SECONDS == 24 * 3600
    assert CLIP_MAD == 4.0
    assert {"USDCUSDT", "FDUSDUSDT", "TUSDUSDT"} <= EXCLUDED_SYMBOLS
    assert normalize_symbol("btc") == "BTCUSDT"
    assert normalize_symbol("eth/usdt") == "ETHUSDT"
    assert normalize_symbol("SOL-USDT") == "SOLUSDT"


def test_json_safe_and_compact_json_handle_numpy_and_nonfinite():
    payload = {
        "i": np.int64(7),
        "f": np.float64(1.25),
        "nan": float("nan"),
        "inf": float("inf"),
        "b": np.bool_(True),
        "nested": [np.float32(2.5), {"x": float("-inf")}],
    }
    out = _json_safe(payload)
    assert out == {
        "i": 7,
        "f": 1.25,
        "nan": None,
        "inf": None,
        "b": True,
        "nested": [2.5, {"x": None}],
    }
    encoded = compact_json(out)
    assert " " not in encoded and json.loads(encoded) == out
    json.dumps(out, allow_nan=False)


def test_risk_intel_requires_klines_capable_market_data():
    with pytest.raises(TypeError):
        RiskIntel(object())


# --------------------------------------------------------- data hygiene

def test_closed_klines_filter_form_bad_rows_dedupe_and_slim_rows():
    now_ms = 1_800_000_000_000
    rows = [
        # duplicate open_time: later row must replace earlier one (101 / 303 qvol)
        [now_ms - 8 * 3600_000, "90", "100", "90", "100", "2", now_ms - 4 * 3600_000, "250"],
        [now_ms - 8 * 3600_000, "90", "110", "90", "101", "3", now_ms - 4 * 3600_000, "303"],
        # slim 7-column row: quote volume falls back to base volume * close
        [now_ms - 12 * 3600_000, "40", "50", "40", "50", "4", now_ms - 8 * 3600_000],
        # still-forming candle: close_time >= now_ms, must be excluded
        [now_ms - 4 * 3600_000, "100", "999", "100", "999", "9", now_ms + 10],
        # malformed / non-finite / non-positive rows
        [now_ms - 16 * 3600_000, "1", "1"],
        ["bad", "1", "1", "1", "1", "1", now_ms - 12 * 3600_000],
        [now_ms - 20 * 3600_000, "1", "1", "1", "0", "1", now_ms - 16 * 3600_000],
        [now_ms - 20 * 3600_000, "1", "1", "1", "1", "nan", now_ms - 16 * 3600_000],
    ]

    class TinyMD:
        def __init__(self, data): self.data = data
        def klines(self, symbol, interval, limit, end_time=None): return self.data

    md = TinyMD(rows)
    eng = RiskIntel(md, now_fn=lambda: now_ms / 1000.0)
    df = eng._fetch_closed_klines("BTCUSDT", limit=10)
    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["close", "quote_vol"]
    assert len(df) == 2  # duplicate pair collapses to one + slim row
    assert list(df["close"]) == [50.0, 101.0]
    assert list(df["quote_vol"]) == [200.0, 303.0]
    assert df.index.is_monotonic_increasing

    empty = RiskIntel(TinyMD([]), now_fn=lambda: 1_800_000.0)._fetch_closed_klines("BTCUSDT")
    assert empty.empty


def test_request_uses_md_cached_request_or_client_fallback():
    md = FakeRiskMD()
    eng = RiskIntel(md, now_fn=lambda: NOW_S)
    out = eng._request("/fapi/v1/premiumIndex", {"symbol": "BTCUSDT"}, 1.0)
    assert out["symbol"] == "BTCUSDT"
    assert md.request_calls  # went through MarketData cache helper

    class _Client:
        def __init__(self): self.calls = []
        def request(self, path, params=None):
            self.calls.append((path, params))
            return {"ok": True}

    client = _Client()
    md2 = type("M", (), {"klines": lambda self, *a, **k: [], "client": client})()
    eng2 = RiskIntel(md2, now_fn=lambda: NOW_S)
    assert eng2._request("/fapi/v1/premiumIndex", {"symbol": "BTCUSDT"}, 1.0) == {"ok": True}
    assert client.calls == [("/fapi/v1/premiumIndex", {"symbol": "BTCUSDT"})]


# ------------------------------------------------------------ market weather

def test_market_weather_offline_fixture_and_whitelisted_paths():
    eng, md = _engine()
    w = eng.get_market_weather()
    json.dumps(w, allow_nan=False)

    assert w["core_n"] == len(SYMBOLS)  # excluded stablecoin + non-perp filtered out
    assert isinstance(w["btc_4h%"], float) and math.isfinite(w["btc_4h%"])
    assert w["spike_gate"] is False
    assert 0 <= w["blowout%"] < CRASH_GATE_FRAC * 100
    assert 0 <= w["ar3_pct6m"] <= 100
    assert 0 <= w["pc1_var%"] <= 100
    assert -1 <= w["avg_rho"] <= 1
    assert 1 <= w["core_true_bets"] <= w["core_n"]
    assert "93.8%" in w["fact"]
    assert w["regime"] in {"HIGH_FRAGILITY", "NORMAL", "CALM_DISPERSED"}
    if w["regime"] == "HIGH_FRAGILITY":
        assert w["ar3_pct6m"] >= 75
        assert "not a short signal" in w["note"]
    elif w["regime"] == "CALM_DISPERSED":
        assert w["ar3_pct6m"] <= 25

    movers = w["catalyst_watch"]
    sol = next(m for m in movers if m["coin"] == "SOL")
    assert sol["tier"] == "CORE"
    assert sol["ret%"] < 0 and sol["resid%"] < 0
    assert sol["z"] <= -DECOUPLED_Z_TRIGGER
    assert sol["volZ"] >= MIN_VOL_Z
    assert sol["oi1b%"] == pytest.approx(2.5, abs=0.1)
    assert sol["oi3b%"] == pytest.approx(7.7, abs=0.2)
    assert sol["fund_bp"] == pytest.approx(1.0, abs=0.1)
    assert sol["flow"] == "fresh_shorts"
    # No accidental random movers: only the engineered coin is reported.
    assert [m["coin"] for m in movers] == ["SOL"]

    # Only whitelisted public paths were requested, never account/trade endpoints.
    assert md.client.paths <= PUBLIC_WHITELIST
    assert "/fapi/v1/exchangeInfo" in md.client.paths
    assert "/fapi/v1/ticker/24hr" in md.client.paths
    assert "/fapi/v1/klines" in md.client.paths
    assert not any(
        bad in path
        for path in md.client.paths
        for bad in ("order", "account", "listenKey", "myTrades")
    )


def test_market_weather_cache_and_clear_cache_refetch():
    eng, md = _engine()
    w1 = eng.get_market_weather()
    calls_after_first = md.klines_calls
    assert calls_after_first == len(SYMBOLS)
    w2 = eng.get_market_weather()
    assert w2 == w1
    assert md.klines_calls == calls_after_first  # served from engine weather cache

    # Different parameters use a distinct weather cache key, while reusing the
    # per-symbol closed-kline cache for the smaller pool.
    w3 = eng.get_market_weather(max_movers=1, pool_size=6, core_n=4)
    assert w3["core_n"] == 4
    assert md.klines_calls == calls_after_first

    eng.clear_cache()
    before = md.klines_calls
    eng.get_market_weather()
    assert md.klines_calls == before + len(SYMBOLS)


def test_market_weather_propagates_unexpected_payload_errors():
    class BadClient(FakeRiskClient):
        def request(self, path, params=None):
            if path == "/fapi/v1/ticker/24hr":
                return {"not": "a list"}
            return super().request(path, params)

    eng = RiskIntel(FakeRiskMD(BadClient()), now_fn=lambda: NOW_S)
    with pytest.raises(RuntimeError, match="unexpected ticker payload"):
        eng.get_market_weather()


# ---------------------------------------------------------- news gatekeeper

def test_news_gate_preview_does_not_consume_and_consume_applies_cooldown():
    eng, _ = _engine()
    preview1 = eng.check_news_trigger(consume=False)
    assert preview1["wake_llm"] is True
    assert [t["coin"] for t in preview1["targets"]] == ["SOL"]
    assert eng._last_trigger == {}
    json.dumps(preview1, allow_nan=False)

    preview2 = eng.check_news_trigger(consume=False)
    assert preview2["wake_llm"] is True  # polling never steals the wake
    assert eng._last_trigger == {}

    wake = eng.check_news_trigger(consume=True)
    assert wake["wake_llm"] is True
    assert "SOL" in eng._last_trigger

    blocked = eng.check_news_trigger(consume=True)
    assert blocked["wake_llm"] is False
    assert blocked["reason"] == "no_fresh_high_vol_decoupling"
    assert "targets" not in blocked
    assert eng.check_news_trigger(consume=False)["wake_llm"] is False

    # Cooldown expiry: once the stored timestamp is older than 24h, it wakes again.
    eng._last_trigger["SOL"] = NOW_S - COOLDOWN_SECONDS - 1.0
    again = eng.check_news_trigger(consume=True)
    assert again["wake_llm"] is True
    assert [t["coin"] for t in again["targets"]] == ["SOL"]


def test_news_gate_thresholds_spike_gate_and_data_error_shape():
    eng, _ = _engine()
    fake_weather = {
        "ts": "2026-01-01 00:00 UTC",
        "regime": "NORMAL",
        "spike_gate": False,
        "blowout%": 5.0,
        "catalyst_watch": [
            {"coin": "AAA", "tier": "CORE", "ret%": 1.0, "resid%": 2.0,
             "z": 2.0, "volZ": 1.5, "oi1b%": 1.0, "oi3b%": 2.0,
             "fund_bp": 0.5, "flow": "new_longs"},
        ],
    }
    eng.get_market_weather = lambda **kwargs: fake_weather  # type: ignore[method-assign]

    assert eng.check_news_trigger(min_abs_z=3.0, min_vol_z=1.0, consume=True)["wake_llm"] is False
    assert eng.check_news_trigger(min_abs_z=1.0, min_vol_z=3.0, consume=True)["wake_llm"] is False
    woke = eng.check_news_trigger(min_abs_z=1.0, min_vol_z=1.0, consume=True)
    assert woke["wake_llm"] is True and woke["targets"][0]["coin"] == "AAA"

    # Market-wide spike gate suppresses per-coin news wakes even with movers present.
    eng2, _ = _engine()
    eng2.get_market_weather = lambda **kwargs: {  # type: ignore[method-assign]
        "ts": "2026-01-01 00:00 UTC",
        "regime": "HIGH_FRAGILITY",
        "spike_gate": True,
        "blowout%": 61.0,
        "catalyst_watch": [],
    }
    gated = eng2.check_news_trigger(consume=True)
    assert gated["wake_llm"] is False
    assert "market_spike_gate" in gated["reason"]
    assert "pure beta event" in gated["reason"]


# ---------------------------------------------------------- portfolio x-ray

def test_xray_math_euler_hedge_margin_and_render_text():
    eng, _ = _engine()
    weather = eng.get_market_weather()
    positions = {"BTC": 5000, "ETH": 3000, "SOL": -2000}
    r = eng.analyze_portfolio(
        positions, equity_usd=10000, daily_dd_limit_pct=2
    )
    json.dumps(r, allow_nan=False)
    assert "error" not in r
    assert r["window_bars"] == 180
    assert r["method"].startswith("shrink(")  # N=3 <= 15 and N/T < 0.15
    assert r["n_coins"] == 3
    assert r["gross"] == pytest.approx(10000, abs=1)
    assert r["net"] == pytest.approx(6000, abs=1)
    assert 1 <= r["true_bets"] <= 3
    assert r["swing_24h"] > 0 and r["crash_24h"] > r["swing_24h"]
    assert r["var99_norm"] == pytest.approx(2.33 * r["swing_24h"], rel=0.02)
    assert r["var99_crash"] == pytest.approx(2.33 * r["crash_24h"], rel=0.02)

    # Coins sorted by risk contribution; capital and exact Euler shares each sum to 100%.
    coins = r["coins"]
    rc_values = [c["rc%"] for c in coins]
    assert rc_values == sorted(rc_values, reverse=True)
    assert sum(c["cap%"] for c in coins) == pytest.approx(100.0, abs=0.4)
    assert sum(c["rc%"] for c in coins) == pytest.approx(100.0, abs=0.5)
    by_coin = {c["coin"]: c for c in coins}
    assert by_coin["BTC"]["rho_btc"] == 1.0
    assert by_coin["BTC"]["usd"] == 5000
    assert by_coin["SOL"]["usd"] == -2000
    # Exact Euler decomposition: signed contributions sum to portfolio 1-sigma swing.
    assert sum(c["rc_usd"] for c in coins) == pytest.approx(r["swing_24h"], abs=1.5)

    # Exact minimum-variance BTC hedge matches hidden BTC beta sign and reduces variance.
    h = r["hedge"]
    assert h["action"] == ("SHORT" if r["hidden_btc_usd"] > 0 else "LONG")
    assert h["usd"] == pytest.approx(abs(r["hidden_btc_usd"]), abs=1)
    assert 0 < h["var_cut%"] <= 100
    assert h["swing_after"] < r["swing_24h"]
    assert h["crash_after"] < r["crash_24h"]

    # Margin block: crash 99% day breaches a 2% DD cap on $10k equity.
    m = r["margin"]
    assert m["equity"] == 10000
    assert m["eff_lev"] == pytest.approx(1.0)
    assert m["var99_norm_eq%"] == pytest.approx(100 * r["var99_norm"] / 10000, abs=0.3)
    assert m["var99_crash_eq%"] == pytest.approx(100 * r["var99_crash"] / 10000, abs=0.3)
    assert m["dd_limit%"] == 2
    assert m["breaches_crash_dd"] is (r["var99_crash"] > 10000 * 0.02)
    assert 0 < m["safe_scale"] < 1

    # Weather tag reuses the warm weather cache (no extra weather computation).
    assert r["weather"] == {
        "regime": weather["regime"],
        "ar3_pct6m": weather["ar3_pct6m"],
    }

    tricks = r["tricks"]
    assert any(t.startswith("Exact hedge:") for t in tricks)
    assert any(t.startswith("Prop/margin danger:") for t in tricks)

    text = render_text(r)
    assert "Portfolio X-Ray" in text
    assert "Exact BTC Hedge" in text
    assert "True Bets" in text
    assert "BTC" in text and "SOL" in text
    assert render_text({"error": "boom"}) == "Error: boom"

    # A generous DD cap does not breach and produces the leverage-check trick.
    ok = eng.analyze_portfolio(
        positions, equity_usd=10000, daily_dd_limit_pct=20
    )
    assert ok["margin"]["breaches_crash_dd"] is False
    assert ok["margin"]["safe_scale"] == 1.0
    assert any(t.startswith("Leverage check:") for t in ok["tricks"])
    assert not any(t.startswith("Prop/margin danger:") for t in ok["tricks"])


def test_xray_rmt_method_single_asset_and_fake_diversification_trick():
    eng, _ = _engine()

    # >15 coins takes the RMT branch instead of small-N shrinkage.
    many = {s: 1000.0 for s in SYMBOLS[1:17]}
    rmt = eng.analyze_portfolio(many)
    assert rmt["method"].startswith("RMT(")
    assert rmt["n_coins"] == 16
    assert rmt["true_bets"] < 16 * 0.45
    assert any(t.startswith("Fake diversification:") for t in rmt["tricks"])

    single = eng.analyze_portfolio({"btc": 500, "BTCUSDT": 500})
    assert single["method"] == "single_asset"
    assert single["gross"] == pytest.approx(1000, abs=1)
    assert single["coins"][0]["coin"] == "BTC"
    assert single["hedge"]["action"] == "SHORT"
    assert single["hedge"]["usd"] == pytest.approx(1000, abs=1)
    assert single["hedge"]["var_cut%"] == pytest.approx(100.0, abs=0.1)


def test_xray_errors_and_skipped_symbols():
    eng, _ = _engine()
    assert "No non-zero" in eng.analyze_portfolio({})["error"]
    assert "No non-zero" in eng.analyze_portfolio({"BTC": 0})["error"]

    # Unknown symbols are reported in skipped; valid holdings still produce a result.
    partial = eng.analyze_portfolio({"ETH": 1000, "NOPE": 500})
    assert "error" not in partial
    assert partial["n_coins"] == 1 and partial["coins"][0]["coin"] == "ETH"
    assert partial["skipped"] and "NOPEUSDT" in partial["skipped"][0]

    # Without BTCUSDT history the X-Ray fails closed with a factual error.
    rows = dict(_ROWS_BY_SYM)
    rows["BTCUSDT"] = []
    bad_client = FakeRiskClient(rows_by_sym=rows)
    bad = RiskIntel(FakeRiskMD(bad_client), now_fn=lambda: NOW_S)
    res = bad.analyze_portfolio({"ETH": 1000})
    assert "Could not fetch BTCUSDT data." in res["error"]
    assert res.get("details")
