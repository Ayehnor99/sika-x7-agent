"""Perception kernel: pure-stdlib Radar v1.2 math (ccxt/pandas reference parity).

The formulas match the BTC-Correlation 4H Live Radar v1.2 reference exactly
(verified against both its pandas implementation and the pure-Python
``sika_x7.py`` port). No third-party dependencies. Bars are dicts with keys
``ts, o, h, l, c, v`` where ``ts`` is the bar open time in milliseconds.
"""
from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, ConfigDict

FOUR_H_MS = 4 * 3600 * 1000
DAY_MS = 24 * 3600 * 1000


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def calc_ema(values: list[float], span: int) -> list[float]:
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out = [values[0]]
    prev = values[0]
    for x in values[1:]:
        prev = alpha * x + (1.0 - alpha) * prev
        out.append(prev)
    return out


def calc_log_returns(closes: list[float | None]) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    for i in range(1, n):
        c0, c1 = closes[i - 1], closes[i]
        if c0 is not None and c1 is not None and c0 > 0.0 and c1 > 0.0:
            out[i] = math.log(c1 / c0)
    return out


def window_pair_stats(
    xs: list[float | None], ys: list[float | None], end_idx: int, win: int
) -> tuple[float | None, float | None]:
    """Return (beta, corr) over the inclusive window ending at end_idx."""
    start = end_idx - win + 1
    if start < 0:
        return None, None
    px: list[float] = []
    py: list[float] = []
    for k in range(start, end_idx + 1):
        xv, yv = xs[k], ys[k]
        if xv is None or yv is None:
            return None, None
        px.append(xv)
        py.append(yv)

    n = len(px)
    if n < win:
        return None, None
    mx, my = sum(px) / n, sum(py) / n
    s_xx = s_yy = s_xy = 0.0
    for k in range(n):
        dx, dy = px[k] - mx, py[k] - my
        s_xx += dx * dx
        s_yy += dy * dy
        s_xy += dx * dy

    beta = clamp(s_xy / s_xx, 0.3, 2.5) if s_xx > 0.0 else None
    corr = (s_xy / math.sqrt(s_xx * s_yy)) if (s_xx > 0.0 and s_yy > 0.0) else None
    return beta, corr


def calc_atr_14(
    highs: list[float | None], lows: list[float | None], closes: list[float | None]
) -> float | None:
    n = len(closes)
    if n < 15:
        return None
    trs: list[float] = []
    for i in range(n - 14, n):
        h, low, pc = highs[i], lows[i], closes[i - 1]
        if h is None or low is None or pc is None:
            return None
        trs.append(max(h - low, abs(h - pc), abs(low - pc)))
    return sum(trs) / 14.0


def parse_klines(raw: list[list[Any]]) -> list[dict[str, float | int]]:
    """Convert Binance /fapi/v1/klines rows to bar dicts."""
    out: list[dict[str, float | int]] = []
    for row in raw:
        out.append(
            {
                "ts": int(row[0]),
                "o": float(row[1]),
                "h": float(row[2]),
                "l": float(row[3]),
                "c": float(row[4]),
                "v": float(row[5]),
            }
        )
    return out


def closed_4h_bars(raw: list[list[Any]], now_ms: int) -> list[dict[str, float | int]]:
    """Keep closed 4H bars, sorted and deduplicated by open time (first wins).

    Mirrors the reference pipeline's ``drop_duplicates("ts").sort_index()``
    after filtering out the still-forming bucket.
    """
    curr_open = (now_ms // FOUR_H_MS) * FOUR_H_MS
    by_ts: dict[int, dict[str, float | int]] = {}
    for row in raw:
        ts = int(row[0])
        if ts >= curr_open or ts in by_ts:
            continue
        by_ts[ts] = {
            "ts": ts,
            "o": float(row[1]),
            "h": float(row[2]),
            "l": float(row[3]),
            "c": float(row[4]),
            "v": float(row[5]),
        }
    return [by_ts[ts] for ts in sorted(by_ts)]


def compute_regime(btc_bars: list[dict[str, Any]]) -> dict[str, Any]:
    closes = [float(b["c"]) for b in btc_bars]
    ema20 = calc_ema(closes, 20)[-1]
    ema60 = calc_ema(closes, 60)[-1]
    closed_px = closes[-1]
    if closed_px > ema20 and ema20 > ema60:
        regime, label = "BULL", "BULL (Longs Only)"
    elif closed_px < ema20 and ema20 < ema60:
        regime, label = "BEAR", "BEAR (Shorts Only)"
    else:
        regime, label = "CHOP", "CHOP / TRANSITION (No New Entries)"
    return {
        "regime": regime,
        "label": label,
        "closed_px": closed_px,
        "ema20": ema20,
        "ema60": ema60,
    }


def compute_coin_feature(
    btc_bars: list[dict[str, Any]], alt_bars: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Compute the Radar v1.2 feature set for one altcoin, aligned to BTC bars.

    Mirrors the Radar v1.2 reference math exactly (EMA regime, log-return
    betas/clamped beta, 60/180-bar correlation, 42-bar residual std, ATR-14).
    Returns None when the coin does not have enough valid, non-stale aligned
    history.
    """
    if not btc_bars:
        return None
    btc_idx = [int(b["ts"]) for b in btc_bars]
    n_bars = len(btc_idx)
    if n_bars < 185:
        return None
    btc_closes = [float(b["c"]) for b in btc_bars]
    btc_rets = calc_log_returns(btc_closes)

    by_ts = {int(b["ts"]): b for b in alt_bars}
    h_arr: list[float | None] = [None] * n_bars
    l_arr: list[float | None] = [None] * n_bars
    c_arr: list[float | None] = [None] * n_bars
    v_arr: list[float | None] = [None] * n_bars
    valid_count = zero_ret_count = pair_count = 0
    prev_c: float | None = None

    for idx, ts in enumerate(btc_idx):
        b = by_ts.get(ts)
        if b is not None:
            h_arr[idx], l_arr[idx], c_arr[idx], v_arr[idx] = (
                float(b["h"]),
                float(b["l"]),
                float(b["c"]),
                float(b["v"]),
            )
            valid_count += 1
            if prev_c is not None and prev_c > 0:
                pair_count += 1
                if float(b["c"]) == prev_c:
                    zero_ret_count += 1
            prev_c = float(b["c"])

    if valid_count < 185 or (pair_count > 0 and (zero_ret_count / pair_count) > 0.10):
        return None

    dvol_24h = 0.0
    dvol_ok = True
    for idx in range(n_bars - 6, n_bars):
        cv, vv = c_arr[idx], v_arr[idx]
        if cv is None or vv is None:
            dvol_ok = False
            break
        dvol_24h += cv * vv
    if not dvol_ok:
        return None

    alt_rets = calc_log_returns(c_arr)
    resid_tail: list[float | None] = [None] * n_bars
    beta_latest: float | None = None
    for t in range(max(60, n_bars - 52), n_bars):
        b_t, _ = window_pair_stats(btc_rets, alt_rets, t, 60)
        if b_t is not None and alt_rets[t] is not None and btc_rets[t] is not None:
            resid_tail[t] = alt_rets[t] - b_t * btc_rets[t]
            if t == n_bars - 1:
                beta_latest = b_t

    _, corr10 = window_pair_stats(btc_rets, alt_rets, n_bars - 1, 60)
    _, corr30 = window_pair_stats(btc_rets, alt_rets, n_bars - 1, 180)
    atr_14 = calc_atr_14(h_arr, l_arr, c_arr)
    if beta_latest is None or corr10 is None or corr30 is None or atr_14 is None or atr_14 <= 0.0:
        return None

    res_24_list: list[float] = []
    res_ok = True
    for t in range(n_bars - 42, n_bars):
        s6 = 0.0
        for k in range(t - 5, t + 1):
            rv = resid_tail[k]
            if rv is None:
                res_ok = False
                break
            s6 += rv
        if not res_ok:
            break
        res_24_list.append(s6)
    if not res_ok or len(res_24_list) < 42:
        return None

    mean_42 = sum(res_24_list) / 42.0
    std_42 = math.sqrt(sum((x - mean_42) ** 2 for x in res_24_list) / 41.0)
    z_24_closed = res_24_list[-1] / (std_42 + 1e-9)

    rs_7d_vals = [resid_tail[t] for t in range(n_bars - 42, n_bars)]
    if any(v is None for v in rs_7d_vals):
        return None
    rs_7d = sum(v for v in rs_7d_vals if v is not None) * 100.0
    last_5_resid = [resid_tail[t] for t in range(n_bars - 5, n_bars)]
    c_last = c_arr[-1]
    c_43 = c_arr[-43] if n_bars >= 43 else None
    c_7d = ((c_last / c_43) - 1.0) * 100.0 if (c_last and c_43 and c_43 > 0) else 0.0
    c_prev6 = c_arr[-7] if n_bars >= 7 else None
    chg_24h = (
        ((c_last / c_prev6) - 1.0) * 100.0 if (c_last and c_prev6 and c_prev6 > 0) else 0.0
    )
    atr_pct = (atr_14 / c_last * 100.0) if c_last else 0.0

    # Closed-bar range and relative-volume summaries (no raw series leave this module).
    hi_42 = [x for x in h_arr[-42:] if x is not None]
    lo_42 = [x for x in l_arr[-42:] if x is not None]
    vols_42 = [x for x in v_arr[-42:] if x is not None]
    if len(hi_42) == 42 and len(lo_42) == 42 and c_last:
        hi7, lo7 = max(hi_42), min(lo_42)
        range_7d_pct = (hi7 - lo7) / c_last * 100.0
        range_pos_7d = ((c_last - lo7) / (hi7 - lo7)) if hi7 > lo7 else 0.5
    else:
        range_7d_pct, range_pos_7d = 0.0, 0.5
    if len(vols_42) == 42:
        last6 = sum(vols_42[-6:])
        prev6 = sum(vols_42[-12:-6])
        avg_daily = sum(vols_42) / 7.0
        vol_ratio_7d = (last6 / avg_daily) if avg_daily > 0 else 1.0
        vol_trend_pct = ((last6 - prev6) / prev6 * 100.0) if prev6 > 0 else 0.0
    else:
        vol_ratio_7d, vol_trend_pct = 1.0, 0.0

    return {
        "symbol": "",
        "closed_px": c_last,
        "last_bar_hi": h_arr[-1],
        "last_bar_lo": l_arr[-1],
        "last_bar_ts": btc_idx[-1],
        "dvol_24h": dvol_24h,
        "corr10": corr10,
        "corr30": corr30,
        "beta": beta_latest,
        "z_24h": z_24_closed,
        "std_42": std_42,
        "last_5_resid": last_5_resid,
        "rs_7d": rs_7d,
        "atr_14": atr_14,
        "c_7d": c_7d,
        "chg_24h_pct": chg_24h,
        "chg_7d_pct": c_7d,
        "atr_pct": atr_pct,
        "dvol_24h_musd": dvol_24h / 1_000_000.0,
        "vol_ratio_7d": vol_ratio_7d,
        "vol_trend_pct": vol_trend_pct,
        "range_pos_7d": clamp(range_pos_7d, 0.0, 1.0),
        "range_7d_pct": range_7d_pct,
    }


def compute_live_z(
    feat: dict[str, Any], live_px: float, btc_live_px: float, btc_closed_px: float
) -> float:
    """Informational intrabar Z estimate; never an entry/exit trigger."""
    closed_px = float(feat["closed_px"])
    if live_px <= 0 or closed_px <= 0 or btc_live_px <= 0 or btc_closed_px <= 0:
        return float(feat["z_24h"])
    btc_live_ret = math.log(btc_live_px / btc_closed_px)
    resid_live = math.log(live_px / closed_px) - float(feat["beta"]) * btc_live_ret
    return (sum(feat["last_5_resid"]) + resid_live) / (float(feat["std_42"]) + 1e-9)


class Candidate(BaseModel):
    """Deterministic prefilter result handed to the Judge as a digest."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    side: str
    trigger: str  # always "CLOSED": reference entries use closed 4H Z only
    score: float
    z_closed: float
    z_live: float
    atr: float
    price: float
    funding_8h_pct: float
    beta: float
    corr10: float
    corr30: float
    dvol_24h: float


_REQUIRED_FINITE = ("closed_px", "dvol_24h", "corr10", "corr30", "beta", "z_24h", "atr_14")


def feature_is_finite(feat: dict[str, Any]) -> bool:
    for key in _REQUIRED_FINITE:
        value = feat.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        if not math.isfinite(float(value)):
            return False
    return float(feat["closed_px"]) > 0.0 and float(feat["atr_14"]) > 0.0


def feature_passes_gates(feat: dict[str, Any], strategy: Any) -> bool:
    """Deterministic noise gate: finite, liquid, correlated, high-beta only."""
    if not feature_is_finite(feat):
        return False
    return (
        float(feat["dvol_24h"]) >= float(strategy.min_24h_vol_usdt)
        and float(feat["corr10"]) >= float(strategy.min_corr_10d)
        and float(feat["corr30"]) >= float(strategy.min_corr_30d)
        and float(feat["beta"]) >= float(strategy.min_beta_btc)
    )


def candidate_funnel(
    features: dict[str, dict[str, Any]],
    tickers: dict[str, dict[str, Any]],
    btc_state: dict[str, Any],
    strategy: Any,
    *,
    open_symbols: set[str] | None = None,
) -> dict[str, int]:
    """Count why each feature did or did not become a candidate.

    Exposed in radar state so signal noise (low volume, weak correlation, low
    beta, z inside the band, non-finite math) is observable instead of silent.
    """
    open_symbols = open_symbols or set()
    counts: dict[str, int] = {}

    def bump(key: str) -> None:
        counts[key] = counts.get(key, 0) + 1

    regime = btc_state.get("regime")
    if regime not in ("BULL", "BEAR"):
        counts["chop_regime"] = len(features)
        return counts

    # Reference Radar v1.2 entries trigger on the closed 4H residual Z only.
    thresh = float(strategy.z_entry_thresh)
    for sym, feat in features.items():
        if sym in open_symbols:
            bump("symbol_already_open")
            continue
        if not feature_is_finite(feat):
            bump("non_finite")
            continue
        if float(feat["dvol_24h"]) < float(strategy.min_24h_vol_usdt):
            bump("low_volume")
            continue
        if float(feat["corr10"]) < float(strategy.min_corr_10d):
            bump("low_corr10")
            continue
        if float(feat["corr30"]) < float(strategy.min_corr_30d):
            bump("low_corr30")
            continue
        if float(feat["beta"]) < float(strategy.min_beta_btc):
            bump("low_beta")
            continue
        z_closed = float(feat["z_24h"])
        if not math.isfinite(z_closed):
            bump("non_finite")
            continue
        triggered = (z_closed <= -thresh) if regime == "BULL" else (z_closed >= thresh)
        bump("candidate" if triggered else "z_inside_band")
    return counts


def select_candidates(
    features: dict[str, dict[str, Any]],
    tickers: dict[str, dict[str, Any]],
    funding_map: dict[str, float],
    btc_state: dict[str, Any],
    strategy: Any,
    *,
    open_symbols: set[str] | None = None,
    limit: int = 5,
) -> list[Candidate]:
    """Reference-faithful deterministic prefilter for the Judge.

    Only coins passing volume, 10d/30d correlation, and beta gates, in the
    BTC regime's trade direction, with the closed 4H residual Z at or beyond
    the entry threshold become candidates. CHOP regimes produce no candidates
    and intrabar/live Z never creates a signal (it is informational only).
    """
    open_symbols = open_symbols or set()
    regime = btc_state.get("regime")
    if regime not in ("BULL", "BEAR"):
        return []
    btc_closed = float(btc_state["closed_px"])
    btc_live = float(btc_state.get("live_px") or btc_closed)
    thresh = float(strategy.z_entry_thresh)
    out: list[Candidate] = []
    for sym, feat in features.items():
        if sym in open_symbols:
            continue
        if not feature_passes_gates(feat, strategy):
            continue
        z_closed = float(feat["z_24h"])
        if regime == "BULL" and z_closed <= -thresh:
            side = "LONG"
        elif regime == "BEAR" and z_closed >= thresh:
            side = "SHORT"
        else:
            continue
        live_px = float((tickers.get(sym) or {}).get("lastPrice") or feat["closed_px"])
        z_live = compute_live_z(feat, live_px, btc_live, btc_closed)
        if not math.isfinite(z_live):
            z_live = z_closed
        funding = float(funding_map.get(sym) or 0.0)
        out.append(
            Candidate(
                symbol=sym,
                side=side,
                trigger="CLOSED",
                score=abs(z_closed),
                z_closed=z_closed,
                z_live=z_live,
                atr=float(feat["atr_14"]),
                price=live_px,
                funding_8h_pct=funding * 100.0,
                beta=float(feat["beta"]),
                corr10=float(feat["corr10"]),
                corr30=float(feat["corr30"]),
                dvol_24h=float(feat["dvol_24h"]),
            )
        )
    out.sort(key=lambda c: c.score, reverse=True)
    return out[:limit]
