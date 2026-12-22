"""Perception service: 4H BTC-correlation radar scan + live quote refresh.

Implements the pasted BTC-Correlation 4H Live Radar v1.2 reference pipeline
(ccxt/pandas version): USDT perpetual universe ranking, 40d/300-bar closed 4H
kline fetch, open-position extras, deterministic features and compact
PatternDigests. No ccxt dependency, JSON files, or web UI in the engine.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Protocol

from ..config import StrategyParams
from ..contracts import PatternDigest
from .digest import build_digest
from .kernel import (
    FOUR_H_MS,
    Candidate,
    candidate_funnel,
    closed_4h_bars,
    compute_coin_feature,
    compute_live_z,
    compute_regime,
    select_candidates,
)
from .smc import smc_structure_tags

FORTY_DAYS_MS = 40 * 24 * 3600 * 1000
REFERENCE_KLINE_LIMIT = 300

TRADFI_BLACKLIST = (
    "NVDA", "NVDL", "NVDX", "SOXL", "SOXS", "MU/", "SNDK", "SKHY", "SKHYNIX",
    "AAPL", "TSLA", "TSLL", "AMD", "INTC", "MSFT", "AMZN", "META", "GOOGL",
    "COIN", "MSTR", "ARM", "TSM", "PLTR", "NFLX", "HOOD", "BABA", "CRCL",
    "SPY", "QQQ", "TQQQ", "SQQQ", "IWM", "DIA", "EWY", "KORU", "SPCX",
    "SPXL", "SPXS", "UDOW", "SDOW", "LABU", "LABD", "UVXY",
    "XAU", "XAG", "PAXG", "GLD", "SLV", "USO",
    "USDC", "FDUSD", "USDE", "BUSD",
)


class MarketClient(Protocol):
    def exchange_info(self) -> dict[str, Any]: ...
    def ticker_24hr(self) -> list[dict[str, Any]]: ...
    def premium_index(self) -> list[dict[str, Any]]: ...
    def klines(
        self, symbol: str, interval: str = "4h", limit: int = 220, start_time: int | None = None
    ) -> list[list[Any]]: ...


def normalize_symbol(raw: str) -> str:
    """Normalize ccxt/Watch-style symbols (SOL/USDT:USDT) to SOLUSDT."""
    s = str(raw).strip().upper().replace(" ", "")
    if ":" in s:
        s = s.split(":", 1)[0]
    return s.replace("/", "")


def _is_blacklisted(symbol: str, base_asset: str, quote_asset: str = "USDT") -> bool:
    canonical = f"{base_asset}/{quote_asset}:USDT"
    return any(k in canonical or k in symbol for k in TRADFI_BLACKLIST)


def _btc_analytics(bars: list[dict[str, Any]]) -> dict[str, float]:
    """Compact BTC trend/range summaries for the LLM regime context."""
    closes = [float(b["c"]) for b in bars]
    highs = [float(b["h"]) for b in bars]
    lows = [float(b["l"]) for b in bars]
    last = closes[-1]
    prev6 = closes[-7] if len(closes) >= 7 else None
    prev42 = closes[-43] if len(closes) >= 43 else None
    chg_24 = ((last / prev6) - 1.0) * 100.0 if (prev6 and prev6 > 0) else 0.0
    chg_7d = ((last / prev42) - 1.0) * 100.0 if (prev42 and prev42 > 0) else 0.0
    if len(bars) >= 42 and last > 0:
        hi, lo = max(highs[-42:]), min(lows[-42:])
        range_pct = (hi - lo) / last * 100.0
        range_pos = min(1.0, max(0.0, (last - lo) / (hi - lo))) if hi > lo else 0.5
    else:
        range_pct, range_pos = 0.0, 0.5
    return {
        "chg_24h_pct": round(chg_24, 2),
        "chg_7d_pct": round(chg_7d, 2),
        "range_pos_7d": round(range_pos, 4),
        "range_7d_pct": round(range_pct, 2),
    }


class PerceptionService:
    def __init__(
        self,
        client: MarketClient,
        *,
        strategy: StrategyParams | None = None,
        symbol_limit: int | None = None,
    ):
        self.client = client
        self.strategy = strategy or StrategyParams()
        self.symbol_limit = symbol_limit
        self._lock = threading.RLock()
        self._features: dict[str, dict[str, Any]] = {}
        self._bars: dict[str, list[dict[str, Any]]] = {}
        self._structure: dict[str, list[str]] = {}
        self._tickers: dict[str, dict[str, Any]] = {}
        self._funding: dict[str, float] = {}
        self._btc_state: dict[str, Any] = {}
        self._universe: list[str] = []
        self._last_refresh_ms: int | None = None
        self._last_scan_ms: int | None = None
        self._scan_duration_ms: int = 0
        self._warnings: list[str] = []
        self._funnel: dict[str, int] = {}

    # -- quotes ------------------------------------------------------------
    def refresh_quotes(self, now_ms: int | None = None) -> dict[str, Any]:
        tickers_raw = self.client.ticker_24hr()
        prem_raw = self.client.premium_index()
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        tickers = {
            str(t["symbol"]): t for t in tickers_raw if isinstance(t, dict) and "symbol" in t
        }
        funding = {
            str(p["symbol"]): float(p.get("lastFundingRate") or 0.0)
            for p in prem_raw
            if isinstance(p, dict) and "symbol" in p
        }
        with self._lock:
            self._tickers = tickers
            self._funding = funding
            if self._btc_state:
                btc_live = (tickers.get("BTCUSDT") or {}).get("lastPrice")
                if btc_live:
                    self._btc_state["live_px"] = float(btc_live)
            self._last_refresh_ms = now
        return {"ts_ms": now, "tickers": len(tickers), "funding": len(funding)}

    # -- full 4H scan ------------------------------------------------------
    def scan(
        self,
        now_ms: int | None = None,
        *,
        force: bool = False,
        extra_symbols: list[str] | None = None,
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        extras: list[str] = []
        for raw in extra_symbols or []:
            sym = normalize_symbol(raw)
            if sym and sym not in extras:
                extras.append(sym)
        if not force and self.strategy.scan_cache_s > 0:
            with self._lock:
                last = self._last_scan_ms
                if (
                    last is not None
                    and 0 <= now - last < self.strategy.scan_cache_s * 1000
                    and all(sym in self._universe for sym in extras)
                ):
                    cached = self._state_unlocked()
                    cached["cached"] = True
                    return cached
        warnings: list[str] = []
        info = self.client.exchange_info()
        tickers_raw = self.client.ticker_24hr()
        try:
            prem_raw = self.client.premium_index()
        except Exception as e:  # noqa: BLE001 - funding is optional context in the reference
            prem_raw = []
            warnings.append(f"premiumIndex:{type(e).__name__}")
        tickers = {
            str(t["symbol"]): t for t in tickers_raw if isinstance(t, dict) and "symbol" in t
        }
        funding = {
            str(p["symbol"]): float(p.get("lastFundingRate") or 0.0)
            for p in prem_raw
            if isinstance(p, dict) and "symbol" in p
        }

        active: dict[str, dict[str, Any]] = {}
        ranked: list[tuple[str, float]] = []
        for m in info.get("symbols", []):
            if (
                m.get("status") == "TRADING"
                and m.get("contractType") == "PERPETUAL"
                and m.get("quoteAsset") == "USDT"
                and m.get("marginAsset") == "USDT"
            ):
                sym = str(m["symbol"])
                active[sym] = m
                if _is_blacklisted(sym, str(m.get("baseAsset") or "")):
                    continue
                vol = float((tickers.get(sym) or {}).get("quoteVolume") or 0.0)
                ranked.append((sym, vol))
        ranked.sort(key=lambda x: x[1], reverse=True)
        top_n = self.symbol_limit if self.symbol_limit is not None else self.strategy.top_n_coins
        symbols = [s for s, _ in ranked[:top_n]]
        if "BTCUSDT" not in symbols:
            symbols.insert(0, "BTCUSDT")
        # Reference adds open-position symbols so they stay monitored even
        # when they fall outside the top-N volume universe.
        for sym in extras:
            if sym not in symbols and sym in active:
                symbols.append(sym)

        raw_by_sym: dict[str, list[dict[str, Any]]] = {}
        curr_4h_open_ms = (now // FOUR_H_MS) * FOUR_H_MS
        since_ms = curr_4h_open_ms - FORTY_DAYS_MS

        def fetch(sym: str) -> tuple[str, list[dict[str, Any]], str | None]:
            try:
                k = self.client.klines(
                    sym,
                    interval="4h",
                    limit=REFERENCE_KLINE_LIMIT,
                    start_time=since_ms,
                )
                return sym, closed_4h_bars(k, now), None
            except Exception as e:  # noqa: BLE001 - one bad symbol must not abort the scan
                return sym, [], type(e).__name__

        with ThreadPoolExecutor(max_workers=max(1, self.strategy.max_workers)) as pool:
            for sym, bars, err in pool.map(fetch, symbols):
                raw_by_sym[sym] = bars
                if err:
                    warnings.append(f"{sym}:{err}")

        btc_bars = raw_by_sym.get("BTCUSDT") or []
        if len(btc_bars) < 185:
            raise RuntimeError(f"BTCUSDT has only {len(btc_bars)} closed 4H bars; need 185")
        btc_state = compute_regime(btc_bars)
        btc_state.update(_btc_analytics(btc_bars))
        btc_state.update(
            {
                "symbol": "BTCUSDT",
                "live_px": float((tickers.get("BTCUSDT") or {}).get("lastPrice") or btc_state["closed_px"]),
                "last_closed_ts_ms": int(btc_bars[-1]["ts"]),
                "curr_4h_open_ms": (now // FOUR_H_MS) * FOUR_H_MS,
            }
        )

        features: dict[str, dict[str, Any]] = {}
        for sym in symbols:
            if sym == "BTCUSDT":
                continue
            feat = compute_coin_feature(btc_bars, raw_by_sym.get(sym) or [])
            if feat is None:
                continue
            feat["symbol"] = sym
            features[sym] = feat

        funnel = candidate_funnel(features, tickers, btc_state, self.strategy)
        duration_ms = int((time.monotonic() - t0) * 1000)
        with self._lock:
            self._tickers = tickers
            self._funding = funding
            self._btc_state = btc_state
            self._features = features
            self._bars = {s: raw_by_sym.get(s) or [] for s in features}
            self._structure = {}
            self._universe = symbols
            self._last_refresh_ms = now
            self._last_scan_ms = now
            self._scan_duration_ms = duration_ms
            self._warnings = warnings
            self._funnel = funnel
            return self._state_unlocked()

    # -- queries -----------------------------------------------------------
    def _state_unlocked(self) -> dict[str, Any]:
        return {
            "btc_state": dict(self._btc_state),
            "features_count": len(self._features),
            "universe_count": len(self._universe),
            "last_scan_ms": self._last_scan_ms,
            "scan_duration_ms": self._scan_duration_ms,
            "warnings": list(self._warnings),
            "funnel": dict(self._funnel),
            "cached": False,
        }

    def data_age_s(self, now_ms: int | None = None) -> float:
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            if self._last_refresh_ms is None:
                return 1e9
            return max(0.0, (now - self._last_refresh_ms) / 1000.0)

    def scan_age_s(self, now_ms: int | None = None) -> float:
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        with self._lock:
            if self._last_scan_ms is None:
                return 1e9
            return max(0.0, (now - self._last_scan_ms) / 1000.0)

    def btc_state(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._btc_state)

    def feature(self, symbol: str) -> dict[str, Any] | None:
        with self._lock:
            f = self._features.get(symbol)
            return dict(f) if f else None

    def bars_for(self, symbol: str) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(b) for b in self._bars.get(symbol, [])]

    def latest_closed_ts_ms(self) -> int | None:
        with self._lock:
            ts = self._btc_state.get("last_closed_ts_ms")
            return int(ts) if ts is not None else None

    def live_price(self, symbol: str) -> float | None:
        with self._lock:
            t = self._tickers.get(symbol)
            if t is not None and t.get("lastPrice") is not None:
                return float(t["lastPrice"])
            f = self._features.get(symbol)
            return float(f["closed_px"]) if f else None

    def funding_rate(self, symbol: str) -> float:
        with self._lock:
            return float(self._funding.get(symbol) or 0.0)

    def live_z(self, symbol: str) -> float | None:
        with self._lock:
            feat = self._features.get(symbol)
            if not feat:
                return None
            live_px = float(
                (self._tickers.get(symbol) or {}).get("lastPrice") or feat["closed_px"]
            )
            btc_live = float(
                (self._tickers.get("BTCUSDT") or {}).get("lastPrice")
                or self._btc_state.get("closed_px", 1.0)
            )
            btc_closed = float(self._btc_state.get("closed_px") or 1.0)
            return compute_live_z(feat, live_px, btc_live, btc_closed)

    def structure(self, symbol: str) -> list[str]:
        with self._lock:
            if symbol in self._structure:
                return list(self._structure[symbol])
            bars = self._bars.get(symbol)
            if not bars:
                return []
            tags = smc_structure_tags(bars)
            self._structure[symbol] = tags
            return list(tags)

    def digest_for(self, symbol: str, *, memory_edge: float | None = None) -> PatternDigest:
        with self._lock:
            feat = self._features.get(symbol)
            if feat is None:
                raise KeyError(f"no features for {symbol}; run scan first")
            feat = dict(feat)
            live_px = float(
                (self._tickers.get(symbol) or {}).get("lastPrice") or feat["closed_px"]
            )
            regime = str(self._btc_state.get("regime") or "CHOP")
            fund = float(self._funding.get(symbol) or 0.0)
            atr = float(feat["atr_14"])
        structure = self.structure(symbol)
        stop_dist_pct = max(self.strategy.atr_stop_mult * atr / max(live_px, 1e-9) * 100.0, 1e-6)
        return build_digest(
            symbol=symbol,
            regime=regime,
            feat=feat,
            structure=structure,
            funding_8h_pct=fund * 100.0,
            stop_dist_pct=stop_dist_pct,
            memory_edge=memory_edge,
        )

    def candidates(
        self, *, open_symbols: set[str] | None = None, limit: int = 5
    ) -> list[Candidate]:
        with self._lock:
            features = {k: dict(v) for k, v in self._features.items()}
            tickers = dict(self._tickers)
            funding = dict(self._funding)
            btc_state = dict(self._btc_state)
        return select_candidates(
            features,
            tickers,
            funding,
            btc_state,
            self.strategy,
            open_symbols=open_symbols,
            limit=limit,
        )

    # -- UI read-only snapshot ---------------------------------------------
    def radar_snapshot(self) -> dict[str, Any]:
        """Immutable view of internal scan data for the local terminal UI.

        This never reaches the LLM; it is only used by authenticated API
        handlers to compute the display state from the same snapshot.
        """
        with self._lock:
            features: dict[str, dict[str, Any]] = {}
            for sym, feat in self._features.items():
                item = dict(feat)
                if "last_5_resid" in feat:
                    item["last_5_resid"] = list(feat["last_5_resid"])
                features[sym] = item
            return {
                "btc_state": dict(self._btc_state),
                "features": features,
                "tickers": {k: dict(v) for k, v in self._tickers.items()},
                "funding": dict(self._funding),
                "universe": list(self._universe),
                "last_scan_ms": self._last_scan_ms,
                "last_refresh_ms": self._last_refresh_ms,
                "scan_duration_ms": self._scan_duration_ms,
                "warnings": list(self._warnings),
                "funnel": dict(self._funnel),
            }

    def state(self) -> dict[str, Any]:
        with self._lock:
            st = self._state_unlocked()
            st["last_refresh_ms"] = self._last_refresh_ms
            st["regime"] = self._btc_state.get("regime", "CHOP")
            st["btc_live_px"] = self._btc_state.get("live_px")
            st["scan_age_s"] = self.scan_age_s()
            st["quote_age_s"] = self.data_age_s()
            return st
