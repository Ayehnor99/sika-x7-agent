"""Authenticated, strictly whitelisted read-only market-data views.

All upstream calls go through the public client's path whitelist
(klines / ticker_24hr / premiumIndex / openInterest / depth / public futures
positioning series). The browser never talks to fapi.binance.com directly and
there is no generic proxy route. Short TTL caches keep the UI's polling from
multiplying upstream requests.
"""
from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Any

from .indicators import (
    INDICATOR_BARS,
    INTERVAL_MS,
    MEMORY_BACKFILL_BARS,
    POSITIONING_PERIODS,
    VALID_INTERVALS,
    build_indicator_bundle,
    parse_closed_bars,
)
from .perception.smc import SMC_BARS, build_chart_structure_snapshot

_MS_24H = 86_400_000
_MS_7D = 604_800_000

_KLINES_TTL_S = 2.0
_QUOTE_TTL_S = 2.0
_OI_TTL_S = 10.0
_MOVERS_TTL_S = 15.0
_POSITIONING_TTL_S = 30.0
_SPEC_TTL_S = 3600.0
_AGG_TRADES_TTL_S = 1.0
_AGG_TRADES_PAGE_LIMIT = 1000
_AGG_TRADES_MAX_PAGES = 4
_AGG_TRADES_BUDGET_S = 2.0
# Protect the shared Binance IP budget: /fapi/v1/aggTrades costs weight 20,
# so cap at 60 pages/min (1200 weight) — half of the documented 2400/min IP quota.
_AGG_BUDGET_WINDOW_S = 60.0
_AGG_BUDGET_MAX_PAGES = 60


def _number(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _single_or_match(raw: Any, symbol: str) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("symbol") == symbol:
                return item
    return {}


def _history_items(raw: Any) -> list[dict[str, Any]]:
    """Normalise a public futures-data series to timestamp-ascending dict rows."""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    items = [item for item in raw if isinstance(item, dict)]

    def _key(item: dict[str, Any]) -> float:
        ts = _number(item.get("timestamp"))
        if ts is None:
            ts = _number(item.get("time"))
        return ts if ts is not None else 0.0

    items.sort(key=_key)
    return items


def chart_brief_limit(interval: str) -> int:
    """Kline limit that covers up to 7 days of the interval (capped at 1500)."""
    if interval not in INTERVAL_MS:
        raise ValueError("unsupported interval")
    bars_7d = math.ceil(_MS_7D / INTERVAL_MS[interval])
    return max(30, min(1500, bars_7d + 2))


def _px(value: float) -> float:
    a = abs(value)
    if a >= 1000:
        return round(value, 2)
    if a >= 1:
        return round(value, 4)
    if a == 0:
        return 0.0
    return float(f"{value:.6g}")


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    seed = sum(values[:period]) / period
    k = 2.0 / (period + 1.0)
    out = seed
    for v in values[period:]:
        out = v * k + out * (1.0 - k)
    return out


def build_chart_brief(
    rows: list[Any],
    interval: str,
    *,
    now_ms: int | None = None,
    live_price: float | None = None,
    live_chg_24h_pct: float | None = None,
    live_high: float | None = None,
    live_low: float | None = None,
    live_quote_volume: float | None = None,
) -> dict[str, Any]:
    """Compact facts from closed candles of ``interval`` (never raw candles).

    The forming bar is dropped when ``now_ms`` is supplied and the row's
    close time is not yet in the past. Returns ``available: False`` when
    fewer than two closed bars remain.
    """
    if interval not in INTERVAL_MS:
        raise ValueError("unsupported interval")
    ivm = INTERVAL_MS[interval]
    bars = parse_closed_bars(rows, interval, now_ms=now_ms)
    if len(bars) < 2:
        return {
            "interval": interval,
            "available": False,
            "reason": "not_enough_closed_bars",
            "bars": len(bars),
        }
    closes = [b["c"] for b in bars]
    last = bars[-1]
    prev = bars[-2]
    last_close = last["c"]
    out: dict[str, Any] = {
        "interval": interval,
        "available": True,
        "source": "closed_klines",
        "bars": len(bars),
        "window_hours": round(len(bars) * ivm / 3_600_000.0, 1),
        "last_close": _px(last_close),
        "as_of_ms": int(last["ts"]),
        "chg_1bar_pct": round((last_close / prev["c"] - 1.0) * 100.0, 2),
    }
    steps_24h = max(1, round(_MS_24H / ivm))
    if len(bars) > steps_24h:
        base = bars[-1 - steps_24h]["c"]
        out["chg_24h_pct"] = round((last_close / base - 1.0) * 100.0, 2)
    steps_7d = max(1, round(_MS_7D / ivm))
    if len(bars) > steps_7d:
        base = bars[-1 - steps_7d]["c"]
        out["chg_7d_pct"] = round((last_close / base - 1.0) * 100.0, 2)
    # ATR(14) over closed bars, percent of last close.
    trs: list[float] = []
    for i in range(1, len(bars)):
        b, p = bars[i], bars[i - 1]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - p["c"]), abs(b["l"] - p["c"])))
    if trs:
        atr = sum(trs[-14:]) / len(trs[-14:])
        out["atr_pct"] = round(atr / last_close * 100.0, 2)
    # Volume: last closed bar vs mean of the previous up-to-20 bars.
    if len(bars) >= 3:
        prior = [b["v"] for b in bars[-21:-1]]
        avg_v = sum(prior) / len(prior)
        if avg_v > 0:
            out["vol_vs_avg20"] = round(last["v"] / avg_v, 2)
    for period in (20, 60):
        e = _ema(closes, period)
        if e is not None:
            out[f"vs_ema{period}_pct"] = round((last_close / e - 1.0) * 100.0, 2)
    # Range over up to 7 days (or all closed bars when history is shorter).
    window = min(len(bars), steps_7d)
    seg = bars[-window:]
    hi = max(b["h"] for b in seg)
    lo = min(b["l"] for b in seg)
    out["window_bars"] = window
    out["range_high"] = _px(hi)
    out["range_low"] = _px(lo)
    if hi > lo:
        out["range_pos"] = round((last_close - lo) / (hi - lo), 3)
        if lo > 0:
            out["range_pct"] = round((hi / lo - 1.0) * 100.0, 2)

    # ---- LIVE price / forming bar (never confuse with last closed close) ----
    forming: dict[str, float] | None = None
    if now_ms is not None:
        ref_ms = int(now_ms)
        for row in reversed(rows or []):
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                continue
            o = _number(row[1])
            h = _number(row[2])
            lo_b = _number(row[3])
            c = _number(row[4])
            v = _number(row[5])
            ts = _number(row[0])
            ct = _number(row[6]) if len(row) > 6 else None
            if None in (o, h, lo_b, c, v, ts):
                continue
            close_time = ct if ct and ct > 0 else ts + ivm - 1
            if close_time >= ref_ms and c > 0:
                qv = _number(row[7]) if len(row) > 7 else None
                forming = {"o": o, "h": h, "l": lo_b, "c": c, "v": v, "qv": qv or v * c}
                break
    lp = _number(live_price)
    if lp is not None and lp <= 0:
        lp = None
    if lp is None and forming and forming["c"] > 0:
        lp = forming["c"]
    if forming:
        out["live_bar_open"] = _px(forming["o"])
        out["live_bar_high"] = _px(forming["h"])
        out["live_bar_low"] = _px(forming["l"])
    if lp is not None and lp > 0:
        out["live_price"] = _px(lp)
        if live_price is not None and _number(live_price) is not None:
            out["live_price_source"] = "ticker"
        else:
            out["live_price_source"] = "forming_kline"
        if last_close > 0:
            out["live_chg_1bar_pct"] = round((lp / last_close - 1.0) * 100.0, 2)
        if forming and forming["o"] > 0:
            out["live_bar_chg_pct"] = round((lp / forming["o"] - 1.0) * 100.0, 2)
        pct24 = _number(live_chg_24h_pct)
        if pct24 is not None:
            out["live_chg_24h_pct"] = round(pct24, 2)
        for key, val in (("live_high", live_high), ("live_low", live_low)):
            num = _number(val)
            if num is not None and num > 0:
                out[key] = _px(num)
        qv_num = _number(live_quote_volume)
        if qv_num is not None and qv_num >= 0:
            out["live_quote_volume_24h"] = round(qv_num, 2)
    return out


class MarketData:
    """Read-only market views over a whitelisted public client."""

    def __init__(self, client: Any):
        if not hasattr(client, "request"):
            raise TypeError("market data client must implement request(path, params)")
        self.client = client
        self._cache: dict[tuple[str, tuple[tuple[str, Any], ...]], tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._agg_budget: deque[float] = deque()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _cached_request(
        self, path: str, params: dict[str, Any] | None, ttl_s: float
    ) -> Any:
        key = (path, tuple(sorted((params or {}).items())))
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit is not None and now - hit[0] < ttl_s:
                return hit[1]
        raw = self.client.request(path, params)
        with self._lock:
            if len(self._cache) > 512:
                self._cache.clear()
            self._cache[key] = (time.monotonic(), raw)
        return raw

    @staticmethod
    def _kline_params(
        symbol: str, interval: str, limit: int, end_time: int | None = None
    ) -> dict[str, Any]:
        if interval not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        if limit < 1 or limit > 1500:
            raise ValueError("limit out of range")
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": int(limit)}
        if end_time is not None:
            if int(end_time) <= 0:
                raise ValueError("endTime must be positive")
            params["endTime"] = int(end_time)
        return params

    def klines(
        self, symbol: str, interval: str, limit: int, end_time: int | None = None
    ) -> list[Any]:
        raw = self._cached_request(
            "/fapi/v1/klines",
            self._kline_params(symbol, interval, limit, end_time),
            _KLINES_TTL_S,
        )
        if not isinstance(raw, list):
            raise RuntimeError("unexpected klines payload")
        return raw

    def _consume_agg_page_budget(self) -> bool:
        """Reserve one upstream aggTrades page from the rolling per-process budget."""
        now = time.monotonic()
        with self._lock:
            while self._agg_budget and now - self._agg_budget[0] >= _AGG_BUDGET_WINDOW_S:
                self._agg_budget.popleft()
            if len(self._agg_budget) >= _AGG_BUDGET_MAX_PAGES:
                return False
            self._agg_budget.append(now)
            return True

    def agg_trades_backfill(
        self,
        symbol: str,
        interval: str,
        bar_open: int | None = None,
        *,
        now_ms: int | None = None,
        max_pages: int = _AGG_TRADES_MAX_PAGES,
    ) -> dict[str, Any]:
        """Backfill the current (or supplied) bar from its open via aggTrades.

        Bounded by ``max_pages`` (1000 trades/page), a wall-clock budget and a
        rolling per-process page budget so short timeframes cannot hammer the
        upstream rate limit. Returns ``complete: False`` with the prefix of
        trades retrieved whenever a cap is hit; the UI then marks the bar
        partial instead of pretending it has complete order flow.
        """
        if interval not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        sym = str(symbol).upper()
        ivm = INTERVAL_MS[interval]
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        if now <= 0:
            raise ValueError("now_ms must be positive")
        if bar_open is None:
            start_ms = (now // ivm) * ivm
        else:
            start_ms = int(bar_open)
            if start_ms <= 0 or start_ms > now:
                raise ValueError("barOpen out of range")
            # Only the active/recent bar is eligible (also covers 1w/1M opens).
            if now - start_ms > ivm * 2:
                raise ValueError("barOpen too old")

        pages = max(1, min(int(max_pages), 10))
        deadline = time.monotonic() + _AGG_TRADES_BUDGET_S
        trades: list[dict[str, Any]] = []
        complete = False
        cursor: int | None = None
        last_id = 0

        for page_no in range(pages):
            if time.monotonic() >= deadline:
                break
            if not self._consume_agg_page_budget():
                break
            params: dict[str, Any] = {
                "symbol": sym,
                "limit": _AGG_TRADES_PAGE_LIMIT,
            }
            if cursor is None:
                params["startTime"] = start_ms
            else:
                params["fromId"] = cursor
            raw = self._cached_request(
                "/fapi/v1/aggTrades", params, _AGG_TRADES_TTL_S
            )
            if not isinstance(raw, list):
                raise RuntimeError("unexpected aggTrades payload")
            if not raw:
                complete = True
                break

            page_last_a = 0
            page_last_t = 0
            for item in raw:
                if not isinstance(item, dict):
                    continue
                try:
                    aid = int(item.get("a"))
                    price = float(item.get("p"))
                    qty = float(item.get("q"))
                    ts = int(item.get("T"))
                except (TypeError, ValueError):
                    continue
                if aid <= 0 or ts < start_ms or price <= 0 or qty <= 0:
                    continue
                if not math.isfinite(price) or not math.isfinite(qty):
                    continue
                trades.append(
                    {
                        "a": aid,
                        "p": str(item.get("p")),
                        "q": str(item.get("q")),
                        "T": ts,
                        "m": bool(item.get("m")),
                    }
                )
                if aid > page_last_a:
                    page_last_a = aid
                if ts > page_last_t:
                    page_last_t = ts

            if len(raw) < _AGG_TRADES_PAGE_LIMIT:
                complete = True
                break
            if page_last_a <= last_id:
                break
            last_id = page_last_a
            if page_last_t >= now:
                complete = True
                break
            cursor = page_last_a + 1
            if page_no == pages - 1:
                break

        # De-duplicate defensively in case of overlapping pages/upstream retries.
        seen: set[int] = set()
        unique: list[dict[str, Any]] = []
        for tr in trades:
            if tr["a"] in seen:
                continue
            seen.add(tr["a"])
            unique.append(tr)
        unique.sort(key=lambda tr: tr["a"])
        return {
            "symbol": sym,
            "interval": interval,
            "bar_open": start_ms,
            "from_ts": start_ms,
            "to_ts": now,
            "trades": unique,
            "count": len(unique),
            "complete": complete,
        }

    def chart_brief(
        self, symbol: str, interval: str, *, now_ms: int | None = None
    ) -> dict[str, Any]:
        """Read-only compact brief for the selected chart timeframe."""
        if interval not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        rows = self.klines(symbol, interval, chart_brief_limit(interval))
        live_price = live_chg24 = live_high = live_low = live_qv = None
        try:
            t = self._ticker(symbol.upper())
            live_price = _number(t.get("lastPrice"))
            live_chg24 = _number(t.get("priceChangePercent"))
            live_high = _number(t.get("highPrice"))
            live_low = _number(t.get("lowPrice"))
            live_qv = _number(t.get("quoteVolume"))
        except Exception:  # noqa: BLE001 - live price is best-effort context
            pass
        brief = build_chart_brief(
            rows,
            interval,
            now_ms=now_ms,
            live_price=live_price,
            live_chg_24h_pct=live_chg24,
            live_high=live_high,
            live_low=live_low,
            live_quote_volume=live_qv,
        )
        brief["symbol"] = symbol.upper()
        return brief

    def indicator_bundle(
        self,
        symbol: str,
        interval: str,
        *,
        now_ms: int | None = None,
        memory_bars: int = MEMORY_BACKFILL_BARS,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Closed-bar indicator snapshot plus compact memory rows (never raw series)."""
        if interval not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        sym = symbol.upper()
        rows = self.klines(sym, interval, min(500, max(100, INDICATOR_BARS)))
        return build_indicator_bundle(
            rows, sym, interval, now_ms=now_ms, memory_bars=memory_bars
        )

    def indicators(
        self, symbol: str, interval: str, *, now_ms: int | None = None
    ) -> dict[str, Any]:
        """Read-only closed-bar technical indicator snapshot for the chart."""
        snapshot, _ = self.indicator_bundle(symbol, interval, now_ms=now_ms, memory_bars=0)
        return snapshot

    def smc_structure(
        self, symbol: str, interval: str, *, now_ms: int | None = None
    ) -> dict[str, Any]:
        """Closed-bar SMC structure matching the chart UI (OB, FVG, EQH/EQL)."""
        if interval not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        sym = symbol.upper()
        now = int(time.time() * 1000) if now_ms is None else int(now_ms)
        rows = self.klines(sym, interval, SMC_BARS)
        bars = parse_closed_bars(rows, interval, now_ms=now)
        return build_chart_structure_snapshot(bars, sym, interval)

    def positioning(self, symbol: str, period: str = "1h") -> dict[str, Any]:
        """Public futures positioning/flow/liquidity proxy (no account data).

        Aggregates funding, open-interest history, taker flow, top-trader and
        global long/short ratios, and order-book depth. These are cohort and
        flow proxies, not individual whale identification or on-chain data.
        Partial upstream failures are reported in ``missing`` rather than
        fabricating missing fields.
        """
        if period not in POSITIONING_PERIODS:
            raise ValueError("unsupported period")
        sym = symbol.upper()
        out: dict[str, Any] = {
            "symbol": sym,
            "period": period,
            "available": True,
            "source": "binance_public_futures",
            "missing": [],
        }
        missing: list[str] = out["missing"]
        filled = 0
        flow_filled = 0

        try:
            t = self._ticker(sym)
            px = _number(t.get("lastPrice"))
            pct = _number(t.get("priceChangePercent"))
            qv = _number(t.get("quoteVolume"))
            if px is not None and px > 0:
                out["last_price"] = _px(px)
            if pct is not None:
                out["chg_24h_pct"] = round(pct, 2)
            if qv is not None:
                out["dvol_24h_musd"] = round(qv / 1_000_000.0, 2)
            if any(k in out for k in ("last_price", "chg_24h_pct", "dvol_24h_musd")):
                filled += 1
            else:
                missing.append("ticker")
        except Exception:  # noqa: BLE001 - partial context is still useful
            missing.append("ticker")

        try:
            p = self._premium(sym)
            mark = _number(p.get("markPrice"))
            rate = _number(p.get("lastFundingRate"))
            nft = _number(p.get("nextFundingTime"))
            if mark is not None and mark > 0:
                out["mark_price"] = _px(mark)
            if rate is not None:
                out["funding_8h_pct"] = round(rate * 100.0, 5)
            if nft is not None and nft > 0:
                out["next_funding_ms"] = int(nft)
            if any(k in out for k in ("mark_price", "funding_8h_pct")):
                filled += 1
                flow_filled += 1
            else:
                missing.append("premium")
        except Exception:  # noqa: BLE001
            missing.append("premium")

        try:
            raw = self._cached_request(
                "/futures/data/openInterestHist",
                {"symbol": sym, "period": period, "limit": 24},
                _POSITIONING_TTL_S,
            )
            items = _history_items(raw)
            valid = [it for it in items if _number(it.get("sumOpenInterest")) is not None]
            if not valid:
                missing.append("open_interest_hist")
            else:
                last, first = valid[-1], valid[0]
                oi = _number(last.get("sumOpenInterest"))
                oiv = _number(last.get("sumOpenInterestValue"))
                if oi is not None and oi >= 0:
                    out["open_interest"] = round(oi, 3)
                if oiv is not None and oiv >= 0:
                    out["open_interest_usd_musd"] = round(oiv / 1_000_000.0, 2)
                base = _number(first.get("sumOpenInterest"))
                if oi is not None and base is not None and base > 0:
                    out["oi_change_window_pct"] = round((oi / base - 1.0) * 100.0, 2)
                if len(valid) >= 4 and oi is not None:
                    recent_base = _number(valid[-4].get("sumOpenInterest"))
                    if recent_base is not None and recent_base > 0:
                        out["oi_change_last3_pct"] = round(
                            (oi / recent_base - 1.0) * 100.0, 2
                        )
                out["oi_window_bars"] = len(valid)
                out["oi_window_hours"] = round(
                    (len(valid) - 1) * INTERVAL_MS[period] / 3_600_000.0, 2
                )
                ts = _number(last.get("timestamp"))
                if ts is not None:
                    out["oi_as_of_ms"] = int(ts)
                filled += 1
                flow_filled += 1
        except Exception:  # noqa: BLE001
            missing.append("open_interest_hist")

        def _ratio_block(path: str, prefix: str) -> None:
            nonlocal filled, flow_filled
            try:
                raw = self._cached_request(
                    path,
                    {"symbol": sym, "period": period, "limit": 6},
                    _POSITIONING_TTL_S,
                )
                items = [
                    it
                    for it in _history_items(raw)
                    if _number(it.get("longShortRatio")) is not None
                    or _number(it.get("longAccount")) is not None
                ]
                if not items:
                    missing.append(prefix)
                    return
                last = items[-1]
                prev = items[-2] if len(items) > 1 else None
                ratio = _number(last.get("longShortRatio"))
                if ratio is not None:
                    out[f"{prefix}_ratio"] = round(ratio, 3)
                    if prev is not None:
                        prev_ratio = _number(prev.get("longShortRatio"))
                        if prev_ratio is not None:
                            out[f"{prefix}_ratio_prev"] = round(prev_ratio, 3)
                            out[f"{prefix}_ratio_chg"] = round(ratio - prev_ratio, 3)
                long_acc = _number(last.get("longAccount"))
                short_acc = _number(last.get("shortAccount"))
                if long_acc is not None:
                    out[f"{prefix}_long_pct"] = round(long_acc * 100.0, 2)
                if short_acc is not None:
                    out[f"{prefix}_short_pct"] = round(short_acc * 100.0, 2)
                ts = _number(last.get("timestamp"))
                if ts is not None:
                    out[f"{prefix}_as_of_ms"] = int(ts)
                filled += 1
                flow_filled += 1
            except Exception:  # noqa: BLE001
                missing.append(prefix)

        _ratio_block("/futures/data/topLongShortAccountRatio", "top_account")
        _ratio_block("/futures/data/topLongShortPositionRatio", "top_position")
        _ratio_block("/futures/data/globalLongShortAccountRatio", "global_account")

        try:
            raw = self._cached_request(
                "/futures/data/takerlongshortRatio",
                {"symbol": sym, "period": period, "limit": 6},
                _POSITIONING_TTL_S,
            )
            items = [
                it
                for it in _history_items(raw)
                if _number(it.get("buySellRatio")) is not None
                or _number(it.get("buyVol")) is not None
            ]
            if not items:
                missing.append("taker_flow")
            else:
                last = items[-1]
                prev = items[-2] if len(items) > 1 else None
                bsr = _number(last.get("buySellRatio"))
                if bsr is not None:
                    out["taker_buy_sell_ratio"] = round(bsr, 3)
                    if prev is not None:
                        prev_bsr = _number(prev.get("buySellRatio"))
                        if prev_bsr is not None:
                            out["taker_buy_sell_ratio_prev"] = round(prev_bsr, 3)
                            out["taker_buy_sell_ratio_chg"] = round(bsr - prev_bsr, 3)
                buy_vol = _number(last.get("buyVol"))
                sell_vol = _number(last.get("sellVol"))
                if buy_vol is not None:
                    out["taker_buy_vol"] = round(buy_vol, 3)
                if sell_vol is not None:
                    out["taker_sell_vol"] = round(sell_vol, 3)
                ts = _number(last.get("timestamp"))
                if ts is not None:
                    out["taker_as_of_ms"] = int(ts)
                filled += 1
                flow_filled += 1
        except Exception:  # noqa: BLE001
            missing.append("taker_flow")

        try:
            raw = self._cached_request(
                "/fapi/v1/depth", {"symbol": sym, "limit": 20}, _POSITIONING_TTL_S
            )
            if not isinstance(raw, dict):
                missing.append("orderbook_depth")
            else:
                def _side(rows: Any) -> list[tuple[float, float]]:
                    out_rows: list[tuple[float, float]] = []
                    if not isinstance(rows, list):
                        return out_rows
                    for row in rows:
                        if isinstance(row, (list, tuple)) and len(row) >= 2:
                            p = _number(row[0])
                            q = _number(row[1])
                            if p is not None and q is not None and p > 0 and q > 0:
                                out_rows.append((p, q))
                    return out_rows

                bids = _side(raw.get("bids"))
                asks = _side(raw.get("asks"))
                if not bids or not asks:
                    missing.append("orderbook_depth")
                else:
                    best_bid, best_ask = bids[0][0], asks[0][0]
                    mid = (best_bid + best_ask) / 2.0
                    if mid > 0:
                        out["best_bid"] = _px(best_bid)
                        out["best_ask"] = _px(best_ask)
                        out["spread_pct"] = round((best_ask - best_bid) / mid * 100.0, 4)
                    bid_usd = sum(p * q for p, q in bids)
                    ask_usd = sum(p * q for p, q in asks)
                    out["book_bid_usd_musd"] = round(bid_usd / 1_000_000.0, 3)
                    out["book_ask_usd_musd"] = round(ask_usd / 1_000_000.0, 3)
                    if bid_usd + ask_usd > 0:
                        out["book_imbalance_pct"] = round(
                            (bid_usd - ask_usd) / (bid_usd + ask_usd) * 100.0, 2
                        )
                    out["book_depth_levels"] = len(bids) + len(asks)
                    ts = _number(raw.get("T")) or _number(raw.get("E"))
                    if ts is not None:
                        out["book_as_of_ms"] = int(ts)
                    filled += 1
                    flow_filled += 1
        except Exception:  # noqa: BLE001
            missing.append("orderbook_depth")

        if flow_filled == 0:
            out["available"] = False
            out["reason"] = (
                "positioning_unavailable" if filled == 0 else "flow_unavailable"
            )
        out["note"] = (
            "Public futures positioning/flow proxy (cohort ratios, taker flow, open interest, "
            "order book). Not individual whale identification, on-chain flows, or liquidation data."
        )
        return out

    def _ticker(self, symbol: str) -> dict[str, Any]:
        raw = self._cached_request("/fapi/v1/ticker/24hr", {"symbol": symbol}, _QUOTE_TTL_S)
        return _single_or_match(raw, symbol)

    def _premium(self, symbol: str) -> dict[str, Any]:
        raw = self._cached_request("/fapi/v1/premiumIndex", {"symbol": symbol}, _QUOTE_TTL_S)
        return _single_or_match(raw, symbol)

    def open_interest(self, symbol: str) -> dict[str, Any]:
        raw = self._cached_request("/fapi/v1/openInterest", {"symbol": symbol}, _OI_TTL_S)
        if not isinstance(raw, dict):
            raise RuntimeError("unexpected openInterest payload")
        return raw

    def symbol_spec(self, symbol: str) -> dict[str, Any]:
        """Tick/lot precision for the footprint terminal (cached exchangeInfo)."""
        sym = str(symbol).upper()
        raw = self._cached_request("/fapi/v1/exchangeInfo", None, _SPEC_TTL_S)
        if not isinstance(raw, dict):
            raise RuntimeError("unexpected exchangeInfo payload")
        for item in raw.get("symbols", []):
            if not isinstance(item, dict) or item.get("symbol") != sym:
                continue
            if item.get("contractType") != "PERPETUAL" or item.get("status") != "TRADING":
                continue
            tick_str, step_str = "0.1", "0.001"
            for flt in item.get("filters", []):
                if not isinstance(flt, dict):
                    continue
                if flt.get("filterType") == "PRICE_FILTER":
                    tick_str = str(flt.get("tickSize") or tick_str)
                elif flt.get("filterType") == "LOT_SIZE":
                    step_str = str(flt.get("stepSize") or step_str)

            def _unit(raw: str, fallback: str) -> tuple[str, int]:
                text = str(raw or fallback).strip()
                if "." in text:
                    text = text.rstrip("0").rstrip(".")
                text = text or fallback
                decimals = len(text.split(".")[1]) if "." in text else 0
                return text, decimals

            tick, tick_dec = _unit(tick_str, "0.1")
            step, lot_dec = _unit(step_str, "1")
            return {
                "symbol": sym,
                "tickSize": tick,
                "stepSize": step,
                "pricePrec": tick_dec,
                "lotDecimals": lot_dec,
            }
        raise ValueError("unknown symbol")

    def snapshot(
        self, symbol: str, interval: str, limit: int, end_time: int | None = None
    ) -> dict[str, Any]:
        klines = self.klines(symbol, interval, limit, end_time)
        ticker = self._ticker(symbol)
        premium = self._premium(symbol)
        if not ticker or not premium:
            raise RuntimeError("missing ticker/premium for symbol")
        try:
            oi: dict[str, Any] = self.open_interest(symbol)
        except Exception:  # noqa: BLE001 - OI is optional context for the chart header
            oi = {}
        return {"klines": klines, "ticker": ticker, "premium": premium, "openInterest": oi}

    def movers(
        self, *, min_volume: float = 10_000_000.0, limit: int = 500
    ) -> list[dict[str, Any]]:
        raw = self._cached_request("/fapi/v1/ticker/24hr", None, _MOVERS_TTL_S)
        if not isinstance(raw, list):
            raise RuntimeError("unexpected ticker payload")
        out: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            symbol = str(item.get("symbol") or "")
            if not symbol.endswith("USDT"):
                continue
            px = _number(item.get("lastPrice"))
            pct = _number(item.get("priceChangePercent"))
            qv = _number(item.get("quoteVolume"))
            if px is None or px <= 0 or pct is None or qv is None or qv < min_volume:
                continue
            out.append(
                {
                    "symbol": symbol,
                    "lastPrice": px,
                    "priceChangePercent": pct,
                    "quoteVolume": qv,
                }
            )
        out.sort(key=lambda row: abs(row["priceChangePercent"]), reverse=True)
        return out[:limit]
