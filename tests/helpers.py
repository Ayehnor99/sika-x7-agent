"""Deterministic synthetic market fixtures for offline tests."""
from __future__ import annotations

import math
import random
from typing import Any

from sika_x7_agent.contracts import PatternDigest, Verdict
from sika_x7_agent.perception.digest import make_fingerprint
from sika_x7_agent.perception.kernel import FOUR_H_MS

NOW_MS = 1_800_000_000_000  # aligned-ish timestamp; bucket computed inside
NOW_MS = (NOW_MS // FOUR_H_MS) * FOUR_H_MS + 2 * 3600 * 1000  # mid-bucket


def make_bar(ts: int, o: float, h: float, low: float, c: float, v: float) -> dict[str, float | int]:
    return {"ts": ts, "o": o, "h": h, "l": low, "c": c, "v": v}


def bars_from_closes(closes: list[float], *, start_ts: int, vol: float = 1000.0) -> list[dict[str, Any]]:
    out = []
    prev = closes[0]
    for i, c in enumerate(closes):
        o = prev
        spread = max(c, o) * 0.004
        h = max(c, o) + spread
        low = min(c, o) - spread
        out.append({"ts": start_ts + i * FOUR_H_MS, "o": o, "h": h, "l": low, "c": c, "v": vol})
        prev = c
    return out


def raw_from_bars(bars: list[dict[str, Any]]) -> list[list[Any]]:
    return [
        [int(b["ts"]), str(b["o"]), str(b["h"]), str(b["l"]), str(b["c"]), str(b["v"])]
        for b in bars
    ]


def generate_market(
    *,
    now_ms: int = NOW_MS,
    n: int = 220,
    seed: int = 42,
    beta: float = 1.6,
    last6_resid: float = -0.012,
) -> dict[str, list[dict[str, Any]]]:
    """Generate BTC + alts whose last 6 residual returns are strongly negative."""
    rng = random.Random(seed)
    bucket = (now_ms // FOUR_H_MS) * FOUR_H_MS
    start_ts = bucket - n * FOUR_H_MS

    btc_closes = [30_000.0]
    btc_rets: list[float] = [0.0]
    for _ in range(1, n):
        r = 0.0015 + rng.gauss(0.0, 0.008)  # gentle uptrend -> BULL
        btc_rets.append(r)
        btc_closes.append(btc_closes[-1] * math.exp(r))
    btc_bars = bars_from_closes(btc_closes, start_ts=start_ts, vol=5000.0)

    markets: dict[str, list[dict[str, Any]]] = {"BTCUSDT": btc_bars}
    for sym, base, sseed in (("SOLUSDT", 150.0, seed + 1), ("DOGEUSDT", 0.12, seed + 2)):
        arng = random.Random(sseed)
        closes = [base]
        for i in range(1, n):
            eps = arng.gauss(0.0, 0.004)
            if i >= n - 6:
                eps = last6_resid
            r = beta * btc_rets[i] + eps
            closes.append(closes[-1] * math.exp(r))
        # Volume chosen so last 6 bars' c*v sum is comfortably > 30M.
        avg_c = sum(closes[-6:]) / 6.0
        vol = (8_000_000.0 / avg_c) if base == 150.0 else (8_000_000.0 / 0.12)
        markets[sym] = bars_from_closes(closes, start_ts=start_ts, vol=vol)
    return markets


class FakeMarketClient:
    """In-memory MarketClient implementation. No network."""

    def __init__(self, markets: dict[str, list[dict[str, Any]]], *, funding: float = 0.0001):
        self.markets = markets
        self.funding = funding
        self.base_assets = {
            "BTCUSDT": "BTC",
            "SOLUSDT": "SOL",
            "DOGEUSDT": "DOGE",
        }

    def exchange_info(self) -> dict[str, Any]:
        return {
            "symbols": [
                {
                    "symbol": sym,
                    "status": "TRADING",
                    "contractType": "PERPETUAL",
                    "quoteAsset": "USDT",
                    "marginAsset": "USDT",
                    "baseAsset": self.base_assets.get(sym, sym.replace("USDT", "")),
                }
                for sym in self.markets
            ]
        }

    def ticker_24hr(self) -> list[dict[str, Any]]:
        out = []
        for sym, bars in self.markets.items():
            out.append(
                {
                    "symbol": sym,
                    "lastPrice": str(bars[-1]["c"]),
                    "quoteVolume": "120000000" if sym != "BTCUSDT" else "999000000",
                }
            )
        return out

    def premium_index(self) -> list[dict[str, Any]]:
        return [{"symbol": sym, "lastFundingRate": str(self.funding)} for sym in self.markets]

    def klines(
        self, symbol: str, interval: str = "4h", limit: int = 220, start_time: int | None = None
    ) -> list[list[Any]]:
        bars = self.markets[symbol]
        if start_time is not None:
            bars = [b for b in bars if int(b["ts"]) >= int(start_time)]
        return raw_from_bars(bars[-limit:])


def make_digest(**overrides: Any) -> PatternDigest:
    data: dict[str, Any] = {
        "symbol": "SOLUSDT",
        "regime": "BULL",
        "residual_z": -2.2,
        "corr60": 0.82,
        "corr180": 0.78,
        "beta": 1.65,
        "structure": ["BOS_UP", "FVG_BULL"],
        "funding_8h_pct": 0.01,
        "stop_dist_pct": 3.0,
        "memory_edge": None,
        "chg_24h_pct": 1.2,
        "chg_7d_pct": 3.4,
        "atr_pct": 1.8,
        "dvol_24h_musd": 120.0,
        "vol_ratio_7d": 1.1,
        "vol_trend_pct": 5.0,
        "range_pos_7d": 0.65,
        "range_7d_pct": 8.5,
    }
    data.update(overrides)
    if "fingerprint" not in overrides:
        data["fingerprint"] = make_fingerprint(
            regime=data["regime"],
            z=float(data["residual_z"]),
            beta=float(data["beta"]),
            funding_rate=float(data["funding_8h_pct"]) / 100.0,
            stop_dist_pct=float(data["stop_dist_pct"]),
            structure=list(data["structure"]),
        )
    return PatternDigest(**data)


def make_verdict(**overrides: Any) -> Verdict:
    data: dict[str, Any] = {
        "action": "ENTER_LONG",
        "confidence": 0.8,
        "evidence": ["residual_z", "beta"],
        "reason": "Deep negative residual z in BULL with strong beta.",
    }
    data.update(overrides)
    return Verdict(**data)


def make_position(**overrides: Any) -> Any:
    from sika_x7_agent.contracts import Position

    data: dict[str, Any] = {
        "symbol": "SOLUSDT",
        "side": "LONG",
        "qty": 10.0,
        "entry_px": 100.0,
        "stop_px": 97.0,
        "notional": 1000.0,
        "beta": 1.5,
        "fingerprint": "BULL|z<=-1.5|b1.5-2|fundOK|atr2-4%|NONE",
        "decision_id": 1,
        "entry_ts_ms": NOW_MS,
        "opened_at": "2026-12-16T00:00:00+00:00",
        "mode": "paper",
        "status": "OPEN",
        "order_id": "PAPER-1",
        "stop_order_id": "PAPERSTOP-2",
    }
    data.update(overrides)
    return Position(**data)
