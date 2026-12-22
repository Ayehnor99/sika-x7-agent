"""3rd Eye — independent pre-4h surge/dump scanner.

This module is deliberately separate from ``risk_intel.py``. It never changes
Market Weather, News Gatekeeper or Portfolio X-Ray logic; it scans short 5m
klines across liquid perps + top 24h movers + the focused chart symbol to flag
intra-bar surges/dumps before a 4h candle closes.

Read-only context only, never trade signals.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable

import numpy as np

from .risk_intel import EXCLUDED_SYMBOLS

log = logging.getLogger("sika_third_eye")

_THIRD_EYE_TTL_S = 10.0
_TICKER_REQ_TTL_S = 8.0
_THIRD_EYE_KLINE_LIMIT = 96  # 8 hours of 5m bars (covers the current 4h bar)
_FIVE_MIN_MS = 5 * 60 * 1000

# Thresholds for "something is moving right now" (intra-bar, before 4h close).
SPIKE_MOVE_5M_PCT = 1.5
SPIKE_MOVE_15M_PCT = 3.0
SPIKE_MOVE_1H_PCT = 5.0
SPIKE_MAX_5M_4H_PCT = 3.0
SPIKE_RANGE_4H_PCT = 8.0
SPIKE_Z = 4.0
SPIKE_VOL_RATIO = 1.5
MIN_QUOTE_VOLUME_24H = 500_000.0


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _round_px(v: float | None) -> float | None:
    if v is None or not math.isfinite(v) or v <= 0:
        return None
    a = abs(v)
    if a >= 1000:
        return round(v, 2)
    if a >= 1:
        return round(v, 4)
    if a >= 0.1:
        return round(v, 5)
    if a >= 0.001:
        return round(v, 6)
    return round(v, 9)


class ThirdEyeScanner:
    """Fast intra-bar surge/dump scanner over a whitelisted MarketData object."""

    def __init__(self, market_data: Any, *, now_fn: Callable[[], float] | None = None):
        if not hasattr(market_data, "klines"):
            raise TypeError("3rd Eye requires MarketData with klines()")
        self.md = market_data
        self._now = now_fn or time.time
        self._lock = threading.RLock()
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def _cache_get(self, key: str) -> dict[str, Any] | None:
        now = float(self._now())
        with self._lock:
            item = self._cache.get(key)
            if item is None:
                return None
            exp, val = item
            if now > exp:
                self._cache.pop(key, None)
                return None
            return val

    def _cache_set(self, key: str, val: dict[str, Any], ttl: float = _THIRD_EYE_TTL_S) -> None:
        with self._lock:
            self._cache[key] = (float(self._now()) + float(ttl), val)
            if len(self._cache) > 64:
                oldest = sorted(self._cache.items(), key=lambda kv: kv[1][0])[:16]
                for k, _ in oldest:
                    self._cache.pop(k, None)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _request(self, path: str, params: dict[str, Any] | None, ttl_s: float) -> Any:
        cached = getattr(self.md, "_cached_request", None)
        if callable(cached):
            return cached(path, params, ttl_s)
        return self.md.client.request(path, params)

    def _tickers(self) -> list[dict[str, Any]]:
        raw = self._request("/fapi/v1/ticker/24hr", None, _TICKER_REQ_TTL_S)
        return [t for t in raw if isinstance(t, dict)] if isinstance(raw, list) else []

    def _parse_5m(self, raw: list[Any], now_ms: int) -> tuple[list[dict[str, float]], dict[str, float] | None]:
        closed: list[dict[str, float]] = []
        forming: dict[str, float] | None = None
        for row in raw or []:
            if not isinstance(row, (list, tuple)) or len(row) < 7:
                continue
            try:
                ts = int(float(row[0]))
                o = float(row[1])
                h = float(row[2])
                lo = float(row[3])
                c = float(row[4])
                v = float(row[5])
                qv = float(row[7]) if len(row) > 7 and row[7] not in (None, "") else v * c
                ct = int(float(row[6])) if row[6] not in (None, "") else 0
            except (TypeError, ValueError):
                continue
            if not all(math.isfinite(x) for x in (o, h, lo, c, v, qv)) or c <= 0 or h < lo or qv < 0:
                continue
            close_time = ct if ct > 0 else ts + _FIVE_MIN_MS - 1
            rec = {
                "ts": ts, "o": o, "h": h, "l": lo, "c": c, "v": v, "qv": qv,
                "ct": close_time,
            }
            if close_time >= now_ms:
                forming = rec  # last/current bar
            else:
                closed.append(rec)
        closed.sort(key=lambda x: x["ts"])
        return closed, forming

    def _scan_symbol(
        self,
        sym: str,
        ticker: dict[str, Any] | None,
        now_ms: int,
    ) -> dict[str, Any] | None:
        try:
            raw = self.md.klines(sym, "5m", _THIRD_EYE_KLINE_LIMIT)
        except Exception:  # noqa: BLE001 - skip symbol
            return None
        closed, forming = self._parse_5m(raw, now_ms)
        if len(closed) < 12:
            return None
        closes = [b["c"] for b in closed]
        highs = [b["h"] for b in closed]
        lows = [b["l"] for b in closed]
        qvols = [b["qv"] for b in closed]
        ticker_px = _num((ticker or {}).get("lastPrice"))
        px = ticker_px if ticker_px and ticker_px > 0 else (forming["c"] if forming else closes[-1])
        if px <= 0 or not math.isfinite(px):
            return None

        def ret_pct(back: int) -> float:
            idx = max(0, len(closes) - back)
            base = closes[idx]
            return (px / base - 1.0) * 100.0 if base > 0 else 0.0

        move5 = ret_pct(1)
        move15 = ret_pct(min(4, len(closes)))
        move1h = ret_pct(min(13, len(closes)))
        move4h = ret_pct(min(49, len(closes)))

        rets = [
            (closes[i] / closes[i - 1] - 1.0) * 100.0
            for i in range(1, len(closes))
            if closes[i - 1] > 0
        ]
        base_rets = rets[-48:] if len(rets) > 48 else rets
        if not base_rets:
            return None
        arr = np.asarray(base_rets, dtype=float)
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med))) * 1.4826
        scale = max(mad, abs(med) * 0.5, 0.15)
        z5 = (move5 - med) / scale
        max5 = float(max([abs(r) for r in base_rets] + [abs(move5)]))

        seg_h = highs[-48:]
        seg_l = lows[-48:]
        hi = max(seg_h + [px])
        lo = min(seg_l + [px])
        if forming:
            hi = max(hi, forming["h"])
            lo = min(lo, forming["l"])
        range4h = ((hi / lo) - 1.0) * 100.0 if lo > 0 else 0.0

        # Volume expansion: latest closed 5m or current forming accumulator vs
        # the median of the previous 5m bars.
        qbase = qvols[-49:-1] if len(qvols) >= 49 else (qvols[:-1] or qvols)
        qbase_arr = np.asarray(qbase, dtype=float)
        qmed = float(np.median(qbase_arr)) if len(qbase_arr) else 1.0
        qmed = max(qmed, 1.0)
        sel_q = max(float(qvols[-1] if qvols else 0.0), float(forming["qv"] if forming else 0.0))
        vol_ratio = sel_q / qmed
        lv = np.log1p(qbase_arr)
        lv_med = float(np.median(lv)) if len(lv) else 0.0
        lv_mad = float(np.median(np.abs(lv - lv_med))) * 1.4826 if len(lv) else 0.0
        vol_z = (math.log1p(sel_q) - lv_med) / max(lv_mad, 0.25)

        reasons: list[str] = []
        if abs(move5) >= SPIKE_MOVE_5M_PCT:
            reasons.append(f"5m {move5:+.2f}%")
        if abs(move15) >= SPIKE_MOVE_15M_PCT:
            reasons.append(f"15m {move15:+.2f}%")
        if abs(move1h) >= SPIKE_MOVE_1H_PCT:
            reasons.append(f"1h {move1h:+.2f}%")
        if max5 >= SPIKE_MAX_5M_4H_PCT:
            reasons.append(f"5m spike {max5:.2f}%")
        if range4h >= SPIKE_RANGE_4H_PCT:
            reasons.append(f"4h range {range4h:.1f}%")
        if abs(z5) >= SPIKE_Z and vol_ratio >= SPIKE_VOL_RATIO:
            reasons.append(f"z {z5:+.1f} · vol×{vol_ratio:.1f}")
        if not reasons:
            return None

        dominant = move1h if abs(move1h) >= max(abs(move15), abs(move5)) else (
            move15 if abs(move15) >= abs(move5) else move5
        )
        direction = "SURGE" if dominant >= 0 else "DUMP"
        score = (
            abs(move5) * 1.8
            + abs(move15) * 1.2
            + abs(move1h) * 0.8
            + max5 * 1.5
            + range4h * 0.45
            + min(vol_ratio, 8.0) * 1.0
        )
        qv24 = _num((ticker or {}).get("quoteVolume"))
        pct24 = _num((ticker or {}).get("priceChangePercent"))
        last_closed = closed[-1]
        return {
            "coin": sym[:-4] if sym.endswith("USDT") else sym,
            "symbol": sym,
            "direction": direction,
            "price": _round_px(px),
            "move5m": round(move5, 2),
            "move15m": round(move15, 2),
            "move1h": round(move1h, 2),
            "move4h": round(move4h, 2),
            "max5m4h": round(max5, 2),
            "range4h": round(range4h, 1),
            "z5": round(z5, 1),
            "volRatio": round(vol_ratio, 1),
            "volZ": round(vol_z, 1),
            "chg24hPct": round(pct24, 2) if pct24 is not None else None,
            "quoteVol24hMusd": round(qv24 / 1_000_000.0, 1) if qv24 is not None else None,
            "reasons": reasons,
            "score": round(score, 1),
            "liveBar": bool(forming),
            "last5mUtc": datetime.fromtimestamp(
                last_closed["ts"] / 1000.0, tz=timezone.utc
            ).strftime("%H:%M UTC"),
        }

    def scan(
        self,
        *,
        focus_symbol: str | None = None,
        limit: int = 10,
        pool_size: int = 45,
        movers_each: int = 12,
        workers: int = 8,
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit), 30))
        pool_size = max(5, min(int(pool_size), 80))
        focus = str(focus_symbol or "").strip().upper()
        if focus and not focus.endswith("USDT"):
            focus += "USDT"
        cache_key = f"scan:{focus}:{limit}:{pool_size}:{movers_each}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached
        t0 = time.monotonic()
        now_ms = int(float(self._now()) * 1000)
        try:
            tickers = self._tickers()
        except Exception as exc:  # noqa: BLE001
            log.warning("3rd Eye ticker fetch failed: %s", type(exc).__name__)
            return {
                "available": False,
                "reason": "tickers_unavailable",
                "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "spikes": [],
            }
        by_sym: dict[str, dict[str, Any]] = {}
        valid_rows: list[dict[str, Any]] = []
        for t in tickers:
            sym = str(t.get("symbol") or "").upper()
            if not sym.endswith("USDT") or sym in EXCLUDED_SYMBOLS:
                continue
            px = _num(t.get("lastPrice"))
            pct = _num(t.get("priceChangePercent"))
            qv = _num(t.get("quoteVolume"))
            if px is None or px <= 0 or pct is None or qv is None:
                continue
            rec = {"symbol": sym, "ticker": t, "px": px, "pct": pct, "qv": qv}
            by_sym[sym] = rec
            if qv >= MIN_QUOTE_VOLUME_24H:
                valid_rows.append(rec)

        # Candidates: liquid pool + top gainers + top losers + focused chart coin.
        by_vol = sorted(valid_rows, key=lambda r: r["qv"], reverse=True)[:pool_size]
        movers_up = sorted(valid_rows, key=lambda r: r["pct"], reverse=True)[:movers_each]
        movers_dn = sorted(valid_rows, key=lambda r: r["pct"])[:movers_each]
        picked: dict[str, dict[str, Any]] = {r["symbol"]: r for r in by_vol + movers_up + movers_dn}
        if focus and focus not in picked:
            picked[focus] = by_sym.get(focus, {"symbol": focus, "ticker": None, "px": None, "pct": None, "qv": None})

        candidates = list(picked.values())[:120]
        spikes: list[dict[str, Any]] = []
        scanned = 0
        if candidates:
            try:
                with ThreadPoolExecutor(max_workers=max(1, min(int(workers), 16))) as ex:
                    futures = {
                        ex.submit(self._scan_symbol, c["symbol"], c.get("ticker"), now_ms): c
                        for c in candidates
                    }
                    for fut in as_completed(futures):
                        scanned += 1
                        try:
                            item = fut.result()
                        except Exception:  # noqa: BLE001 - skip bad symbol
                            item = None
                        if item:
                            spikes.append(item)
            except Exception as exc:  # noqa: BLE001
                log.warning("3rd Eye scan pool error: %s", type(exc).__name__)

        spikes.sort(key=lambda r: (r["score"], abs(r["move1h"])), reverse=True)
        top = spikes[:limit]
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        result = {
            "available": True,
            "engine": "third_eye_v1",
            "ts": datetime.fromtimestamp(self._now(), tz=timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S UTC"
            ),
            "scan_ms": elapsed_ms,
            "candidates": len(candidates),
            "scanned": scanned,
            "flagged": len(spikes),
            "spikes": top,
            "thresholds": {
                "move5mPct": SPIKE_MOVE_5M_PCT,
                "move15mPct": SPIKE_MOVE_15M_PCT,
                "move1hPct": SPIKE_MOVE_1H_PCT,
                "max5m4hPct": SPIKE_MAX_5M_4H_PCT,
                "range4hPct": SPIKE_RANGE_4H_PCT,
                "z": SPIKE_Z,
                "volRatio": SPIKE_VOL_RATIO,
            },
            "note": (
                "3rd Eye scans live 5m bars for surges/dumps before the 4h candle "
                "closes. Independent of the Risk Intel 4h engine. Research context "
                "only, never a trade signal."
            ),
        }
        self._cache_set(cache_key, result)
        return result
