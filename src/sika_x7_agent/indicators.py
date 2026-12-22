"""Closed-bar technical indicators and compact memory rows (pure stdlib).

Formulas deliberately mirror the terminal UI's ``SikaCore`` JavaScript so the
read-only copilot quotes the same RSI/MACD/Bollinger/VWAP/ATR numbers the
trader sees on the chart. Every input passes through :func:`parse_closed_bars`,
which drops the still-forming candle (close time >= ``now_ms``), sorts by open
time and deduplicates, so indicators never repaint on an unclosed bar.

No raw series leave this module: snapshots are scalar facts and memory rows are
compact per-bar records stored in the SQLite ledger, not candles.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

VALID_INTERVALS: frozenset[str] = frozenset(
    {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1M"}
)
INTERVAL_MS: dict[str, int] = {
    "1m": 60_000,
    "3m": 180_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "2h": 7_200_000,
    "4h": 14_400_000,
    "6h": 21_600_000,
    "12h": 43_200_000,
    "1d": 86_400_000,
    "1w": 604_800_000,
    "1M": 2_592_000_000,
}
_MS_DAY = 86_400_000

INDICATOR_BARS = 300
MEMORY_BACKFILL_BARS = 200

POSITIONING_PERIODS: frozenset[str] = frozenset(
    {"5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"}
)


def positioning_period_for(interval: str | None) -> str:
    """Map a chart timeframe to the closest Binance futures-data period."""
    if interval in POSITIONING_PERIODS:
        return str(interval)
    if interval in ("1m", "3m"):
        return "5m"
    if interval in ("1w", "1M"):
        return "1d"
    return "1h"


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _round_price(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    a = abs(value)
    if a >= 1000:
        return round(value, 2)
    if a >= 1:
        return round(value, 4)
    if a == 0:
        return 0.0
    # Preserve precision for sub-dollar / micro-priced symbols (6 sig figs).
    return float(f"{value:.6g}")


def _round_sig(value: float | None, digits: int = 6) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    if value == 0:
        return 0.0
    return float(f"{value:.{digits}g}")


def _empty_snapshot(symbol: str, interval: str, reason: str, bars: int = 0) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "interval": interval,
        "available": False,
        "reason": reason,
        "bars": int(bars),
    }


def parse_closed_bars(
    rows: list[Any] | None, interval: str, *, now_ms: int | None = None
) -> list[dict[str, float]]:
    """Parse Binance kline rows into sorted closed bars (forming bar dropped).

    A row is closed only when its close time (row[6], or open+interval-1 when
    absent) is strictly before ``now_ms``. Duplicate open times keep the first
    row, matching the perception kernel's de-duplication rule.
    """
    if interval not in INTERVAL_MS:
        raise ValueError("unsupported interval")
    ivm = INTERVAL_MS[interval]
    by_ts: dict[int, dict[str, float]] = {}
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        ts = _number(row[0])
        o = _number(row[1])
        h = _number(row[2])
        lo = _number(row[3])
        c = _number(row[4])
        v = _number(row[5])
        ct = _number(row[6]) if len(row) > 6 else None
        if ts is None or o is None or h is None or lo is None or c is None or v is None:
            continue
        if c <= 0 or h < lo or v < 0:
            continue
        close_time = ct if ct and ct > 0 else ts + ivm - 1
        if now_ms is not None and close_time >= int(now_ms):
            continue
        its = int(ts)
        if its in by_ts:
            continue
        by_ts[its] = {
            "ts": float(its),
            "o": float(o),
            "h": float(h),
            "l": float(lo),
            "c": float(c),
            "v": float(v),
            "ct": float(close_time),
        }
    return [by_ts[ts] for ts in sorted(by_ts)]


def ema_tv(values: list[float], period: int) -> list[float | None]:
    """TradingView-style EMA matching the UI's ``emaTV`` (SMA seed)."""
    n = len(values)
    out: list[float | None] = [None] * n
    if n == 0 or period < 1:
        return out
    k = 2.0 / (period + 1.0)
    if n < period:
        e = float(values[0])
        out[0] = e
        for i in range(1, n):
            e = float(values[i]) * k + e * (1.0 - k)
            out[i] = e
        return out
    e = sum(float(v) for v in values[:period]) / period
    out[period - 1] = e
    for i in range(period, n):
        e = float(values[i]) * k + e * (1.0 - k)
        out[i] = e
    return out


def _ema_series_with_nulls(arr: list[float | None], period: int) -> list[float | None]:
    """EMA over the tail starting at the first non-null value (UI behaviour)."""
    out: list[float | None] = [None] * len(arr)
    first = next((i for i, v in enumerate(arr) if v is not None), None)
    if first is None:
        return out
    # MACD values are contiguous once defined; mirror emaTV(arr.slice(first)).
    sub = [float(v) for v in arr[first:] if v is not None]
    e = ema_tv(sub, period)
    for i, value in enumerate(e):
        out[first + i] = value
    return out


def macd_series(
    closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> dict[str, list[float | None]]:
    """MACD(12,26,9) using the UI's ``calcMACD`` EMA semantics."""
    ef = ema_tv(closes, fast)
    es = ema_tv(closes, slow)
    macd: list[float | None] = [
        (ef[i] - es[i]) if (ef[i] is not None and es[i] is not None) else None
        for i in range(len(closes))
    ]
    sig = _ema_series_with_nulls(macd, signal)
    hist: list[float | None] = [
        (macd[i] - sig[i]) if (macd[i] is not None and sig[i] is not None) else None
        for i in range(len(closes))
    ]
    return {"macd": macd, "signal": sig, "hist": hist}


def rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    """Wilder RSI matching the UI's ``rsi`` function exactly."""
    out: list[float | None] = [None] * len(closes)
    if period < 1 or len(closes) <= period:
        return out
    g = 0.0
    losses = 0.0
    for i in range(1, len(closes)):
        d = float(closes[i]) - float(closes[i - 1])
        u = d if d > 0 else 0.0
        n = -d if d < 0 else 0.0
        if i <= period:
            g += u
            losses += n
            if i == period:
                g /= period
                losses /= period
                out[i] = 100.0 if losses == 0 else 100.0 - 100.0 / (1.0 + g / losses)
        else:
            g = (g * (period - 1) + u) / period
            losses = (losses * (period - 1) + n) / period
            out[i] = 100.0 if losses == 0 else 100.0 - 100.0 / (1.0 + g / losses)
    return out


def sma_series(values: list[float | None], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period < 1:
        return out
    for i in range(period - 1, len(values)):
        win = values[i - period + 1 : i + 1]
        if any(v is None for v in win):
            continue
        total = 0.0
        for v in win:
            total += float(v)  # type: ignore[arg-type]
        out[i] = total / period
    return out


def boll_series(
    closes: list[float], period: int = 20, mult: float = 2.0
) -> dict[str, list[float | None]]:
    """Bollinger Bands matching the UI's ``boll`` (population std, /period)."""
    n = len(closes)
    mid: list[float | None] = [None] * n
    up: list[float | None] = [None] * n
    lo: list[float | None] = [None] * n
    for i in range(period - 1, n):
        win = [float(v) for v in closes[i - period + 1 : i + 1]]
        mu = sum(win) / period
        var = sum((v - mu) ** 2 for v in win) / period
        sd = math.sqrt(var)
        mid[i] = mu
        up[i] = mu + mult * sd
        lo[i] = mu - mult * sd
    return {"mid": mid, "up": up, "lo": lo}


def true_ranges(bars: list[dict[str, float]]) -> list[float]:
    out: list[float] = []
    for i, b in enumerate(bars):
        if i == 0:
            out.append(float(b["h"]) - float(b["l"]))
        else:
            pc = float(bars[i - 1]["c"])
            out.append(
                max(
                    float(b["h"]) - float(b["l"]),
                    abs(float(b["h"]) - pc),
                    abs(float(b["l"]) - pc),
                )
            )
    return out


def atr_series(bars: list[dict[str, float]], period: int = 14) -> list[float | None]:
    """Simple-average ATR matching the UI's ``calcATR``."""
    return sma_series(true_ranges(bars), period)


def calc_vwap(bars: list[dict[str, float]], interval: str) -> list[float]:
    """Session-anchored VWAP matching the UI's ``calcVWAP``."""
    if interval not in INTERVAL_MS:
        raise ValueError("unsupported interval")
    ivm = INTERVAL_MS[interval]
    out: list[float] = []
    cum_pv = 0.0
    cum_v = 0.0
    last_bucket: int | None = None
    for b in bars:
        ts = int(b["ts"])
        if ivm < _MS_DAY:
            bucket = ts // _MS_DAY
        elif ivm == _MS_DAY:
            dt = datetime.fromtimestamp(ts / 1000.0, tz=UTC)
            bucket = dt.year * 12 + dt.month
        elif interval == "1w":
            dt = datetime.fromtimestamp(ts / 1000.0, tz=UTC)
            bucket = dt.year
        else:
            bucket = 0
        if bucket != last_bucket:
            cum_pv = 0.0
            cum_v = 0.0
            last_bucket = bucket
        typical = (float(b["h"]) + float(b["l"]) + float(b["c"])) / 3.0
        cum_pv += typical * float(b["v"])
        cum_v += float(b["v"])
        out.append(cum_pv / cum_v if cum_v > 0 else float(b["c"]))
    return out


def _warmup_ok(series: list[float | None]) -> bool:
    return bool(series) and series[-1] is not None


def build_indicator_snapshot_from_bars(
    bars: list[dict[str, float]], symbol: str, interval: str
) -> dict[str, Any]:
    """Compact scalar indicator snapshot from already-filtered closed bars."""
    if len(bars) < 2:
        return _empty_snapshot(symbol, interval, "not_enough_closed_bars", len(bars))
    closes = [float(b["c"]) for b in bars]
    last = bars[-1]
    last_close = closes[-1]
    out: dict[str, Any] = {
        "symbol": symbol,
        "interval": interval,
        "available": True,
        "source": "closed_klines",
        "bars": len(bars),
        "as_of_ms": int(last["ts"]),
        "closed_at_ms": int(last["ct"]),
        "last_close": _round_price(last_close),
    }

    rsi = rsi_series(closes, 14)
    if rsi[-1] is not None:
        out["rsi14"] = round(float(rsi[-1]), 2)
        if len(rsi) > 1 and rsi[-2] is not None:
            out["rsi14_prev"] = round(float(rsi[-2]), 2)
            out["rsi14_chg"] = round(float(rsi[-1]) - float(rsi[-2]), 2)
        # The chart formula returns 100 when there are no losses; flag a fully
        # flat 15-bar window so the copilot does not call it overbought blindly.
        recent = closes[-15:]
        flat = len(recent) >= 15 and max(recent) == min(recent)
        if flat:
            out["rsi14_flat"] = True
        if out["rsi14"] >= 70:
            out["rsi_zone"] = "flat" if flat else "overbought"
        elif out["rsi14"] <= 30:
            out["rsi_zone"] = "oversold"
        else:
            out["rsi_zone"] = "neutral"

    # MACD needs 26 bars for the slow EMA and 34 for the 9-bar signal SMA seed;
    # publishing a short-seeded signal early would look warmed up when it is not.
    if len(closes) >= 34:
        macd = macd_series(closes, 12, 26, 9)
        m_last, s_last, h_last = macd["macd"][-1], macd["signal"][-1], macd["hist"][-1]
        if m_last is not None:
            out["macd"] = _round_sig(m_last)
        if s_last is not None:
            out["macd_signal"] = _round_sig(s_last)
        if h_last is not None:
            out["macd_hist"] = _round_sig(h_last)
            if len(macd["hist"]) > 1 and macd["hist"][-2] is not None:
                h_prev = float(macd["hist"][-2])  # type: ignore[arg-type]
                out["macd_hist_prev"] = _round_sig(h_prev)
                out["macd_hist_chg"] = _round_sig(float(h_last) - h_prev)
                out["macd_hist_rising"] = float(h_last) > h_prev
                if h_prev <= 0 < float(h_last):
                    out["macd_cross"] = "bull_cross"
                elif h_prev >= 0 > float(h_last):
                    out["macd_cross"] = "bear_cross"
                else:
                    out["macd_cross"] = "none"
        if m_last is not None and s_last is not None:
            out["macd_state"] = "bullish" if float(m_last) >= float(s_last) else "bearish"

    boll = boll_series(closes, 20, 2.0)
    mid, up, lo = boll["mid"][-1], boll["up"][-1], boll["lo"][-1]
    if mid is not None and up is not None and lo is not None:
        out["bb_mid"] = _round_price(mid)
        out["bb_upper"] = _round_price(up)
        out["bb_lower"] = _round_price(lo)
        if up > lo:
            out["bb_pos"] = round((last_close - lo) / (up - lo), 3)
        if mid:
            out["bb_width_pct"] = round((up - lo) / mid * 100.0, 2)

    vwap = calc_vwap(bars, interval)
    if vwap:
        out["vwap"] = _round_price(vwap[-1])
        if vwap[-1] > 0:
            out["vs_vwap_pct"] = round((last_close / vwap[-1] - 1.0) * 100.0, 2)

    for period, key in ((20, "ema20"), (60, "ema60")):
        if len(closes) < period:
            continue
        e = ema_tv(closes, period)[-1]
        if e is not None:
            out[key] = _round_price(e)
            if e > 0:
                out[f"vs_{key}_pct"] = round((last_close / e - 1.0) * 100.0, 2)

    atr = atr_series(bars, 14)[-1]
    if atr is not None and last_close > 0:
        out["atr_pct"] = round(float(atr) / last_close * 100.0, 2)

    if len(bars) >= 3:
        prior = [float(b["v"]) for b in bars[-21:-1]]
        avg_v = sum(prior) / len(prior)
        if avg_v > 0:
            out["vol_vs_avg20"] = round(float(last["v"]) / avg_v, 2)

    out["warmup_complete"] = all(
        key in out for key in ("rsi14", "macd_hist", "bb_mid", "atr_pct", "vwap", "ema60")
    )
    if not out["warmup_complete"]:
        out["unavailable_indicators"] = [
            name
            for name, keys in (
                ("rsi14", ("rsi14",)),
                ("macd", ("macd_hist",)),
                ("bollinger", ("bb_mid",)),
                ("vwap", ("vwap",)),
                ("ema60", ("ema60",)),
                ("atr", ("atr_pct",)),
            )
            if not any(k in out for k in keys)
        ]
    return out


def build_indicator_memory_rows(
    bars: list[dict[str, float]], interval: str, *, max_bars: int = MEMORY_BACKFILL_BARS
) -> list[dict[str, Any]]:
    """Compact per-bar RSI/MACD/EMA/ATR rows for persistent indicator memory.

    Only closed bars with a defined RSI are emitted; the most recent
    ``max_bars`` are returned so memory backfill stays bounded per fetch while
    the ledger keeps accumulating new bar_ts rows across sessions.
    """
    if interval not in INTERVAL_MS or len(bars) < 2 or max_bars <= 0:
        return []
    closes = [float(b["c"]) for b in bars]
    rsi = rsi_series(closes, 14)
    macd = macd_series(closes, 12, 26, 9)
    ema20 = ema_tv(closes, 20)
    ema60 = ema_tv(closes, 60)
    atrs = atr_series(bars, 14)
    start = max(0, len(bars) - int(max_bars))
    rows: list[dict[str, Any]] = []
    for i in range(start, len(bars)):
        if rsi[i] is None:
            continue
        close = closes[i]
        atr_pct = (
            round(float(atrs[i]) / close * 100.0, 4)
            if atrs[i] is not None and close > 0
            else None
        )
        rows.append(
            {
                "bar_ts": int(bars[i]["ts"]),
                "close": _round_sig(close, 10),
                "rsi": round(float(rsi[i]), 4),  # type: ignore[arg-type]
                "macd": _finite_round(macd["macd"][i]),
                "macd_signal": _finite_round(macd["signal"][i]),
                "macd_hist": _finite_round(macd["hist"][i]),
                "ema20": _finite_round(ema20[i]) if i >= 19 else None,
                "ema60": _finite_round(ema60[i]) if i >= 59 else None,
                "atr_pct": atr_pct,
            }
        )
    return rows


def _finite_round(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return _round_sig(float(value), 10)


def build_indicator_bundle(
    rows: list[Any] | None,
    symbol: str,
    interval: str,
    *,
    now_ms: int | None = None,
    memory_bars: int = MEMORY_BACKFILL_BARS,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return ``(compact snapshot, bounded memory rows)`` from raw klines."""
    sym = str(symbol or "").strip().upper()
    bars = parse_closed_bars(rows, interval, now_ms=now_ms)
    snapshot = build_indicator_snapshot_from_bars(bars, sym, interval)
    memory_rows = build_indicator_memory_rows(bars, interval, max_bars=memory_bars)
    return snapshot, memory_rows


def summarize_indicator_memory(
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    *,
    symbol: str,
    interval: str,
    limit: int = 5,
) -> dict[str, Any]:
    """Build the compact copilot-facing view of persisted indicator memory.

    ``rows`` are newest-first ledger rows; ``summary`` is the ledger aggregate.
    The returned payload stays scalar plus at most ten small recent records.
    """
    count = int((summary or {}).get("count") or 0)
    if not rows or count <= 0:
        return {
            "available": True,
            "symbol": symbol,
            "interval": interval,
            "count": 0,
            "recent": [],
            "note": "No closed-bar indicator memory stored yet for this symbol/timeframe.",
        }
    lim = max(1, min(10, int(limit)))
    latest = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    # rows are newest-first: index 5 is 5 closed bars before the latest.
    fifth = rows[5] if len(rows) > 5 else None

    def _f(row: dict[str, Any] | None, key: str) -> float | None:
        if not row:
            return None
        return _number(row.get(key))

    rsi_last = _f(latest, "rsi")
    rsi_prev = _f(prev, "rsi")
    rsi_5 = _f(fifth, "rsi")
    hist_last = _f(latest, "macd_hist")
    hist_prev = _f(prev, "macd_hist")
    ema20 = _f(latest, "ema20")
    ema60 = _f(latest, "ema60")
    rsi_zone: str | None = None
    if rsi_last is not None:
        if rsi_last >= 70:
            rsi_zone = "overbought"
        elif rsi_last <= 30:
            rsi_zone = "oversold"
        else:
            rsi_zone = "neutral"
    recent = [
        {
            "bar_ts": int(r["bar_ts"]),
            "close": _number(r.get("close")),
            "rsi": _number(r.get("rsi")),
            "macd_hist": _number(r.get("macd_hist")),
        }
        for r in reversed(rows[:lim])
    ]
    out: dict[str, Any] = {
        "available": True,
        "symbol": symbol,
        "interval": interval,
        "count": count,
        "first_bar_ts": summary.get("first_bar_ts"),
        "last_bar_ts": summary.get("last_bar_ts"),
        "last_recorded_ms": summary.get("last_recorded_ms"),
        "rsi": {
            "last": round(rsi_last, 2) if rsi_last is not None else None,
            "prev": round(rsi_prev, 2) if rsi_prev is not None else None,
            "chg_1bar": (
                round(rsi_last - rsi_prev, 2)
                if rsi_last is not None and rsi_prev is not None
                else None
            ),
            "chg_5bar": (
                round(rsi_last - rsi_5, 2)
                if rsi_last is not None and rsi_5 is not None
                else None
            ),
            "min": _finite_round(summary.get("rsi_min")),
            "max": _finite_round(summary.get("rsi_max")),
            "avg": _finite_round(summary.get("rsi_avg")),
            "zone": rsi_zone,
        },
        "macd_hist": {
            "last": _finite_round(hist_last),
            "prev": _finite_round(hist_prev),
            "chg_1bar": (
                _finite_round(hist_last - hist_prev)
                if hist_last is not None and hist_prev is not None
                else None
            ),
        },
        "latest": {
            "bar_ts": int(latest["bar_ts"]),
            "close": _finite_round(_f(latest, "close")),
            "ema20": _finite_round(ema20),
            "ema60": _finite_round(ema60),
            "atr_pct": _finite_round(_f(latest, "atr_pct")),
            "trend": (
                "up"
                if ema20 is not None and ema60 is not None and ema20 > ema60
                else "down"
                if ema20 is not None and ema60 is not None and ema20 < ema60
                else None
            ),
        },
        "recent": recent,
        "note": (
            "Persisted closed-bar RSI/momentum memory from the SIKA-X7 SQLite ledger; "
            "it advances as new bars close and grows as the trader explores symbols/timeframes."
        ),
    }
    return out
