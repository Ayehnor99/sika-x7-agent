"""Risk & structure intelligence: Market Weather, News Gatekeeper and X-Ray.

Faithful Python port of the 4-year calibrated ``risk_intel_tool.py`` (2023-2026
Binance Futures empirical audit), adapted to SIKA-X7's whitelisted read-only
``MarketData`` path instead of direct HTTP calls:

- 93.8% of major alts drop RED on BTC worst-5% 4h bars (<= -1.50%).
- Worst-10% 5-day selloff regime: Δρ ≈ +0.11 (capped 0.95), daily vol ≈ 1.49x.
- PC2+ appears only 1.63% of the time (clean 1-factor market mode).
- High Top-3 Absorption Ratio (>=75th 6m pct): moderate caution signal
  (2023-2026: avg 3.78% vol & -2.15%/wk vs 3.17% & +0.12%/wk calm; risk sizing,
  NOT a short signal).
- Blind 4h breakout/fade & Low-ρ chop rules were falsified over 2023-2026 and
  removed; movers are context / news-check triggers, never directional signals.

All upstream calls go through the whitelisted public client via ``MarketData``
(klines / exchangeInfo / ticker / premiumIndex / openInterestHist). Nothing is
fetched at import or construction time.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# ========================
# CONSTANTS & 4-YR CALIBRATION
# ========================
INTERVAL = "4h"
TRAIN_WINDOW = 180              # 30 days of 4h bars
CLIP_MAD = 4.0                  # winsorizing only for correlation estimation
CRASH_DELTA_RHO = 0.11          # 4-yr measured multi-day crash ρ shift
CRASH_VOL_MULT = 1.49           # 4-yr measured multi-day crash vol multiplier
BTC_WORST5_FLUSH_PCT = 93.8     # 4-yr measured % of majors red on BTC worst 5% 4h bars
CRASH_GATE_FRAC = 0.30          # >=30% of Core blowing out ±2σ -> market-wide spike
DECOUPLED_Z_TRIGGER = 2.5
MIN_VOL_Z = 0.5
COOLDOWN_SECONDS = 24 * 3600    # 24h per coin for news-analyzer wake gate

# Exact base-asset blacklist (matched via sym[:-4], NEVER substring matching).
# TradFi equities/ETFs, leveraged/inverse products, metals/oil, stablecoins,
# fiat and wrapped-commodity tokens are never part of the CORE risk universe.
TRADFI_BASE_BLACKLIST = frozenset({
    "NVDA", "NVDL", "NVDX", "SOXL", "SOXS", "MU", "SNDK", "SKHY", "SKHYNIX",
    "AAPL", "TSLA", "TSLL", "AMD", "INTC", "MSFT", "AMZN", "META", "GOOGL",
    "COIN", "MSTR", "ARM", "TSM", "PLTR", "NFLX", "HOOD", "BABA", "CRCL",
    "SPY", "QQQ", "TQQQ", "SQQQ", "IWM", "DIA", "EWY", "KORU", "SPCX",
    "SPXL", "SPXS", "UDOW", "SDOW", "LABU", "LABD", "UVXY", "XAU", "XAG",
    "PAXG", "GLD", "SLV", "USO", "USDC", "FDUSD", "USDE", "BUSD", "TUSD",
    "USDP", "DAI", "EUR", "XAUT",
})

EXCLUDED_SYMBOLS = {
    "USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "BUSDUSDT", "USDPUSDT",
    "DAIUSDT", "EURUSDT", "PAXGUSDT", "XAUTUSDT", "USDEUSDT",
    "USDCUSDT",
}

MIN_CORE_MEDIAN_QVOL_30D = 30_000_000.0
MAX_CORE_ZERO_RET_FRAC = 0.10
_INSPECT_TTL_S = 900.0
_WAKE_JOURNAL_ENV = "WAKE_JOURNAL_DB_PATH"


def _is_blacklisted_symbol(symbol: str) -> bool:
    sym = str(symbol or "").strip().upper()
    if not sym:
        return False
    base = sym[:-4] if sym.endswith("USDT") and len(sym) > 4 else sym
    return base in TRADFI_BASE_BLACKLIST


def _default_wake_journal_path() -> str:
    env = os.environ.get(_WAKE_JOURNAL_ENV, "").strip()
    if env:
        return env
    project_root = Path(__file__).resolve().parents[2]
    return str(project_root / "data" / "wake_journal.sqlite")


WAKE_JOURNAL_COLUMNS = (
    "ts_utc", "coin", "tier", "regime", "ar3_pct6m", "ret4h", "resid4h",
    "z", "volZ", "oi1b", "oi3b", "fund_bp", "flow", "price_t",
)


def _wake_journal_connect(path: str | None = None) -> sqlite3.Connection:
    db_path = path or _default_wake_journal_path()
    if db_path != ":memory:":
        Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=15, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS wake_journal (
            ts_utc TEXT NOT NULL,
            coin TEXT NOT NULL,
            tier TEXT,
            regime TEXT,
            ar3_pct6m REAL,
            ret4h REAL,
            resid4h REAL,
            z REAL,
            volZ REAL,
            oi1b REAL,
            oi3b REAL,
            fund_bp REAL,
            flow TEXT,
            price_t REAL
        )"""
    )
    conn.commit()
    return conn


def append_wake_journal_rows(rows: list[dict[str, Any]], path: str | None = None) -> int:
    if not rows:
        return 0
    conn = _wake_journal_connect(path)
    try:
        placeholders = ",".join("?" for _ in WAKE_JOURNAL_COLUMNS)
        # Column names come from WAKE_JOURNAL_COLUMNS; values are parameterized.
        sql = f"INSERT INTO wake_journal ({','.join(WAKE_JOURNAL_COLUMNS)}) VALUES ({placeholders})"  # nosec B608
        vals = [tuple(r.get(c) for c in WAKE_JOURNAL_COLUMNS) for r in rows]
        conn.executemany(sql, vals)
        conn.commit()
        return len(vals)
    finally:
        conn.close()


def read_wake_journal_rows(path: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    conn = _wake_journal_connect(path)
    try:
        lim = max(1, min(1000, int(limit)))
        cols = ",".join(WAKE_JOURNAL_COLUMNS)
        rows = conn.execute(
            f"SELECT {cols} FROM wake_journal ORDER BY rowid DESC LIMIT ?",  # nosec B608
            (lim,)
        ).fetchall()
        return [dict(zip(WAKE_JOURNAL_COLUMNS, r, strict=False)) for r in rows]
    finally:
        conn.close()

_KLINE_COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume", "close_time",
    "quote_vol", "trades", "taker_base", "taker_quote", "ignore",
]
_WEATHER_TTL_S = 1800.0
_KLINE_CACHE_TTL_S = 900.0
_WEATHER_KLINE_TTL_S = 1800.0
_PCTX_TTL_S = 600.0
_CTX_REQUEST_TTL_S = 30.0


def _norm_sym(ticker: str) -> str:
    s = str(ticker).strip().upper().replace("/", "").replace("-", "")
    return s if s.endswith("USDT") else f"{s}USDT"


# Public alias for validation layers (tools / API / orchestrator).
normalize_symbol = _norm_sym


def compact_json(payload: dict) -> str:
    """Minify JSON to minimize LLM token usage."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _json_safe(obj: Any) -> Any:
    """Convert numpy scalars and non-finite floats into JSON-safe primitives."""
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return f if math.isfinite(f) else None
    return obj


def _mad_scale(arr: np.ndarray, axis: int = 0) -> tuple[np.ndarray, np.ndarray]:
    med = np.median(arr, axis=axis, keepdims=True)
    mad = np.median(np.abs(arr - med), axis=axis, keepdims=True)
    return med, np.maximum(1.4826 * mad, 1e-10)


def _winsorize_mad(X: np.ndarray, n_mad: float = CLIP_MAD) -> np.ndarray:
    med, sig = _mad_scale(X, axis=0)
    return np.clip(X, med - n_mad * sig, med + n_mad * sig)


def _classify_flow(ret_pct: float, oi_pct: float | None) -> str:
    if oi_pct is None:
        return "unknown"
    if ret_pct > 0 and oi_pct >= 2.0:
        return "new_longs"
    if ret_pct > 0 and oi_pct <= -2.0:
        return "short_squeeze"
    if ret_pct < 0 and oi_pct >= 2.0:
        return "fresh_shorts"
    if ret_pct < 0 and oi_pct <= -2.0:
        return "longs_exiting"
    return "spot_churn"


def _make_psd_corr(C: np.ndarray) -> np.ndarray:
    C = 0.5 * (C + C.T)
    ev, eq = np.linalg.eigh(C)
    if ev.min() < 1e-8:
        ev = np.maximum(ev, 1e-8)
        C = (eq * ev) @ eq.T
        inv_d = 1.0 / np.sqrt(np.maximum(np.diag(C), 1e-12))
        C = C * np.outer(inv_d, inv_d)
    np.fill_diagonal(C, 1.0)
    return C


def _empty_klines() -> pd.DataFrame:
    idx = pd.DatetimeIndex([], name="ts")
    return pd.DataFrame({"close": pd.Series(dtype=float), "quote_vol": pd.Series(dtype=float)}, index=idx)


class RiskIntel:
    """Read-only risk engine over a whitelisted ``MarketData`` instance."""

    def __init__(
        self,
        market_data: Any,
        *,
        now_fn: Callable[[], float] | None = None,
        wake_journal_path: str | None = None,
    ):
        if not hasattr(market_data, "klines"):
            raise TypeError("risk intel requires MarketData with klines()")
        self.md = market_data
        self._now = now_fn or time.time
        self._wake_journal_path = wake_journal_path
        self._journal_lock = threading.Lock()
        self._cache: dict[str, tuple[float, Any]] = {}
        self._lock = threading.RLock()
        self._weather_lock = threading.RLock()
        self._last_trigger: dict[str, float] = {}
        self._trigger_lock = threading.Lock()
        self._last_weather_key: str | None = None

    # ---- TTL cache -------------------------------------------------------
    def _cache_get(self, key: str) -> Any:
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

    def _cache_set(self, key: str, val: Any, ttl_sec: float) -> None:
        with self._lock:
            self._cache[key] = (float(self._now()) + float(ttl_sec), val)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._last_weather_key = None
        with self._trigger_lock:
            self._last_trigger.clear()

    # ---- whitelisted data access ----------------------------------------
    def _request(self, path: str, params: dict[str, Any] | None = None, ttl_s: float = _CTX_REQUEST_TTL_S) -> Any:
        key = (path, params)
        cached = getattr(self.md, "_cached_request", None)
        if callable(cached):
            return cached(key[0], key[1], ttl_s)
        return self.md.client.request(key[0], key[1])

    def _fetch_closed_klines(
        self, symbol: str, limit: int = 220, ttl_sec: float = _KLINE_CACHE_TTL_S
    ) -> pd.DataFrame:
        key = f"kl:{symbol}:{INTERVAL}:{limit}"
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        now_ms = int(float(self._now()) * 1000)
        raw = self.md.klines(symbol, INTERVAL, limit)
        if not isinstance(raw, list) or not raw:
            out = _empty_klines()
            self._cache_set(key, out, ttl_sec)
            return out
        recs: list[tuple[int, float, float, int]] = []
        for row in raw:
            if not isinstance(row, (list, tuple)) or len(row) < 7:
                continue
            try:
                open_ms = int(float(row[0]))
                close_ms = int(float(row[6]))
                close = float(row[4])
                vol = float(row[5])
                if len(row) > 7 and row[7] not in (None, ""):
                    qvol = float(row[7])
                else:
                    qvol = vol * close
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(close) and math.isfinite(qvol) and math.isfinite(vol)):
                continue
            if close <= 0 or qvol < 0:
                continue
            recs.append((open_ms, close, qvol, close_ms))
        if not recs:
            out = _empty_klines()
            self._cache_set(key, out, ttl_sec)
            return out
        df = pd.DataFrame(recs, columns=["open_time", "close", "quote_vol", "close_time"])
        df = df[df["close_time"] < now_ms]  # strictly CLOSED candles
        if df.empty:
            out = _empty_klines()
            self._cache_set(key, out, ttl_sec)
            return out
        df = df.drop_duplicates(subset="open_time", keep="last")
        df["ts"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
        out = df.set_index("ts")[["close", "quote_vol"]].sort_index()
        self._cache_set(key, out, ttl_sec)
        return out

    def _fetch_perp_context(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for sym in symbols:
            key = f"pctx:{sym}"
            cached = self._cache_get(key)
            if cached is not None:
                out[sym] = cached
                continue
            oi_1b, oi_3b, fund_bp = None, None, None
            try:
                oi = self._request(
                    "/futures/data/openInterestHist",
                    {"symbol": sym, "period": INTERVAL, "limit": 6},
                    _CTX_REQUEST_TTL_S,
                )
                if isinstance(oi, list) and len(oi) >= 4:
                    vals = [float(x["sumOpenInterest"]) for x in oi]
                    oi_1b = round(100.0 * (vals[-1] / vals[-2] - 1.0), 1)
                    oi_3b = round(100.0 * (vals[-1] / vals[-4] - 1.0), 1)
            except Exception:  # noqa: BLE001 - context field is optional
                pass
            try:
                raw_pm = self._request(
                    "/fapi/v1/premiumIndex", {"symbol": sym}, _CTX_REQUEST_TTL_S
                )
                pm = raw_pm
                if isinstance(raw_pm, list):
                    pm = next(
                        (x for x in raw_pm if isinstance(x, dict) and x.get("symbol") == sym),
                        {},
                    )
                fund_bp = round(10000.0 * float(pm["lastFundingRate"]), 1)
            except Exception:  # noqa: BLE001 - context field is optional
                pass
            rec = {"oi1b": oi_1b, "oi3b": oi_3b, "fund_bp": fund_bp}
            self._cache_set(key, rec, _PCTX_TTL_S)
            out[sym] = rec
        return out

    # ========================
    # TOOL 1: MARKET WEATHER & DECOUPLED MOVERS
    # ========================
    def get_market_weather(
        self, max_movers: int = 3, pool_size: int = 55, core_n: int = 30
    ) -> dict[str, Any]:
        """Cached 4h snapshot of correlation fragility + volume-confirmed movers.

        Uses 1 single limit=1400 request per coin -> full 6-month (180d)
        Absorption Ratio percentile. Output is context only, never a signal.
        """
        max_movers = max(0, int(max_movers))
        pool_size = max(2, int(pool_size))
        core_n = max(2, int(core_n))
        cache_key = f"market_weather:{max_movers}:{pool_size}:{core_n}"
        with self._weather_lock:
            cached = self._cache_get(cache_key)
            if cached is not None:
                self._last_weather_key = cache_key
                return cached

            info = self._request("/fapi/v1/exchangeInfo", None, _CTX_REQUEST_TTL_S)
            if not isinstance(info, dict) or not isinstance(info.get("symbols"), list):
                raise RuntimeError("unexpected exchangeInfo payload")
            valid = {
                s["symbol"]
                for s in info["symbols"]
                if isinstance(s, dict)
                and s.get("contractType") == "PERPETUAL"
                and s.get("quoteAsset") == "USDT"
                and s.get("status") == "TRADING"
                and s.get("symbol") not in EXCLUDED_SYMBOLS
                and not _is_blacklisted_symbol(str(s.get("symbol") or ""))
            }
            tickers = self._request("/fapi/v1/ticker/24hr", None, _CTX_REQUEST_TTL_S)
            if not isinstance(tickers, list):
                raise RuntimeError("unexpected ticker payload")
            ranked = sorted(
                [
                    (t["symbol"], float(t["quoteVolume"]))
                    for t in tickers
                    if isinstance(t, dict) and t.get("symbol") in valid
                ],
                key=lambda x: x[1],
                reverse=True,
            )
            pool = [s for s, _ in ranked[:pool_size]]
            if "BTCUSDT" in valid and "BTCUSDT" not in pool:
                pool = ["BTCUSDT"] + pool[:-1]
            if not pool:
                raise RuntimeError("no_tradable_usdt_perpetuals")

            closes: dict[str, pd.Series] = {}
            qvols: dict[str, pd.Series] = {}
            for sym in pool:
                try:
                    df_s = self._fetch_closed_klines(sym, limit=1400, ttl_sec=_WEATHER_KLINE_TTL_S)
                    if len(df_s) >= TRAIN_WINDOW + 10:
                        closes[sym] = df_s["close"]
                        qvols[sym] = df_s["quote_vol"]
                except Exception:  # noqa: BLE001 - skip coins with bad history
                    pass

            df_close = pd.DataFrame(closes).sort_index()
            if df_close.empty:
                raise RuntimeError("insufficient_market_data")
            df_qvol = pd.DataFrame(qvols).reindex(df_close.index)
            df_ret = np.log(df_close / df_close.shift(1))

            # Stable Core ranked by trailing 30d MEDIAN volume (prevents today's
            # spike coins skewing the regime). Hygiene: blacklist (exact base),
            # missing/gappy bars, >10% zero-return (stale) bars, <$30M median
            # quote volume and flat series are never CORE.
            tail_idx = df_close.index[-(TRAIN_WINDOW + 2):]
            if len(tail_idx) < TRAIN_WINDOW + 1:
                raise RuntimeError("insufficient_market_data")
            complete: list[str] = []
            for s in df_close.columns:
                if _is_blacklisted_symbol(s):
                    continue
                ser = df_close.loc[tail_idx, s]
                if ser.isna().any() or (ser <= 0).any():
                    continue
                chg = ser.pct_change().dropna()
                if len(chg) < TRAIN_WINDOW - 1:
                    continue
                if float((chg == 0).mean()) > MAX_CORE_ZERO_RET_FRAC:
                    continue
                qser = df_qvol.loc[tail_idx, s]
                if qser.isna().any():
                    continue
                qtail = qser.tail(TRAIN_WINDOW)
                if len(qtail) < TRAIN_WINDOW:
                    continue
                if float(qtail.median()) < MIN_CORE_MEDIAN_QVOL_30D:
                    continue
                complete.append(s)
            if not complete:
                raise RuntimeError("insufficient_market_data")
            med_vol = df_qvol[complete].tail(TRAIN_WINDOW).median().sort_values(ascending=False)
            core_syms = list(med_vol.head(core_n).index)
            if "BTCUSDT" in complete and "BTCUSDT" not in core_syms:
                core_syms = ["BTCUSDT"] + core_syms[:-1]
            good = df_ret[core_syms].tail(TRAIN_WINDOW).std() > 1e-10
            core_syms = good[good].index.tolist()
            if len(core_syms) < 2:
                raise RuntimeError("insufficient_core_universe")
            sat_syms = [s for s in complete if s not in core_syms]

            df_rc = df_ret[core_syms].dropna(how="any")
            R_all = df_rc.values
            L, N = R_all.shape
            if L < TRAIN_WINDOW + 2:
                raise RuntimeError("insufficient_market_data")
            eval_ts = df_rc.index[-1]
            btc_idx = core_syms.index("BTCUSDT") if "BTCUSDT" in core_syms else None

            # Rolling 6m daily-step Absorption Ratio.
            start_6m = max(TRAIN_WINDOW, L - 1080)
            ar_hist: list[float] = []
            for end_i in range(start_6m, L, 6):
                w = _winsorize_mad(R_all[end_i - TRAIN_WINDOW:end_i])
                Cw = np.corrcoef(w, rowvar=False)
                ev_w = np.linalg.eigvalsh(Cw)[::-1]
                ar_hist.append(float(ev_w[:3].sum() / N))

            # Current trailing window (strictly excluding latest closed bar).
            R_tr = R_all[-(TRAIN_WINDOW + 1):-1]
            r_ev = R_all[-1]
            R_fit = _winsorize_mad(R_tr)
            mu = R_fit.mean(axis=0)
            sd = np.maximum(R_fit.std(axis=0, ddof=1), 1e-10)
            Z_fit = (R_fit - mu) / sd
            C = _make_psd_corr(np.corrcoef(Z_fit, rowvar=False))
            evals, evecs = np.linalg.eigh(C)
            order = np.argsort(evals)[::-1]
            evals, evecs = np.maximum(evals[order], 1e-12), evecs[:, order]

            q1 = evecs[:, 0].copy()
            if (btc_idx is not None and q1[btc_idx] < 0) or (btc_idx is None and q1.sum() < 0):
                q1 = -q1

            pc1_share = float(evals[0] / N)
            ar3_now = float(evals[:3].sum() / N)
            ar_hist.append(ar3_now)
            ar_pct6m = float(100.0 * (np.array(ar_hist) <= ar3_now).mean())
            avg_rho = float(C[np.triu_indices(N, k=1)].mean())
            n_eff = float((evals.sum() ** 2) / (evals ** 2).sum())

            if ar_pct6m >= 75:
                regime = "HIGH_FRAGILITY"
                regime_note = (
                    "Top-3 absorption >=75th 6m pct. 2023-26 high-fragility weeks "
                    "averaged 3.78% vol & -2.15%/wk (vs 3.17% & +0.12% calm). "
                    "Caution/smaller size, not a short signal."
                )
            elif ar_pct6m <= 25:
                regime = "CALM_DISPERSED"
                regime_note = "Low fragility vs past 6 months (coins trading more independently)."
            else:
                regime = "NORMAL"
                regime_note = "Fragility inside normal 6-month range."

            # Zero-intercept leave-one-out PC1 residuals (context filter, NOT signals).
            Xc_tr = np.clip((R_tr - mu) / sd, -6.0, 6.0)
            Xc_ev = np.clip((r_ev - mu) / sd, -6.0, 6.0)
            F_tr = Xc_tr @ q1
            F_ev = float(Xc_ev @ q1)

            F_loo_tr = F_tr[:, None] - Xc_tr * q1[None, :]
            beta_c = np.sum(F_loo_tr * R_tr, axis=0) / np.maximum(
                np.sum(F_loo_tr ** 2, axis=0), 1e-12
            )
            res_tr_c = R_tr - F_loo_tr * beta_c[None, :]
            res_ev_c = r_ev - beta_c * (F_ev - Xc_ev * q1)
            med_rc, mad_rc = _mad_scale(res_tr_c, axis=0)
            z_core = (res_ev_c - med_rc.ravel()) / mad_rc.ravel()
            blow_frac = float((np.abs(z_core) > 2.0).mean())
            gate_on = blow_frac >= CRASH_GATE_FRAC

            movers_raw: list[tuple[str, str, float, float, float, float]] = []
            idx_tail = df_rc.index[-(TRAIN_WINDOW + 1):]

            def _vol_z(sym: str) -> float:
                v = np.log1p(df_qvol[sym].reindex(idx_tail).fillna(0.0).values)
                mv, sv = _mad_scale(v[:-1, None], axis=0)
                return float((v[-1] - mv.item()) / sv.item())

            if not gate_on:
                for i, sym in enumerate(core_syms):
                    if abs(z_core[i]) >= DECOUPLED_Z_TRIGGER:
                        vz = _vol_z(sym)
                        if vz >= MIN_VOL_Z:
                            movers_raw.append(
                                (
                                    sym, "CORE", 100.0 * float(r_ev[i]),
                                    100.0 * float(res_ev_c[i]), float(z_core[i]), vz,
                                )
                            )

                denom_s = max(float(np.dot(F_tr, F_tr)), 1e-12)
                for sym in sat_syms:
                    rs_all = df_ret[sym].reindex(idx_tail).values
                    if np.isnan(rs_all).any() or np.std(rs_all[:-1]) < 1e-10:
                        continue
                    r_tr_s, r_ev_s = rs_all[:-1], float(rs_all[-1])
                    bs = float(np.dot(F_tr, r_tr_s) / denom_s)
                    res_tr_s = r_tr_s - bs * F_tr
                    res_ev_s = r_ev_s - bs * F_ev
                    ms, ss = _mad_scale(res_tr_s[:, None], axis=0)
                    zs = float((res_ev_s - ms.item()) / ss.item())
                    if abs(zs) >= DECOUPLED_Z_TRIGGER:
                        vz = _vol_z(sym)
                        if vz >= MIN_VOL_Z:
                            movers_raw.append(
                                (sym, "SAT", 100.0 * r_ev_s, 100.0 * res_ev_s, zs, vz)
                            )

            movers_raw.sort(key=lambda x: abs(x[4]), reverse=True)
            top_movers = movers_raw[:max_movers]
            pctx = self._fetch_perp_context([m[0] for m in top_movers]) if top_movers else {}

            movers_out = []
            for sym, tier, ret_p, res_p, zv, vz in top_movers:
                pc = pctx.get(sym, {})
                movers_out.append(
                    {
                        "coin": sym.replace("USDT", ""),
                        "tier": tier,
                        "ret%": round(ret_p, 2),
                        "resid%": round(res_p, 2),
                        "z": round(zv, 1),
                        "volZ": round(vz, 1),
                        "oi1b%": pc.get("oi1b"),
                        "oi3b%": pc.get("oi3b"),
                        "fund_bp": pc.get("fund_bp"),
                        "flow": _classify_flow(ret_p, pc.get("oi1b")),
                    }
                )

            btc_ret = round(100.0 * float(r_ev[btc_idx]), 2) if btc_idx is not None else None
            result = {
                "ts": eval_ts.strftime("%Y-%m-%d %H:%M UTC"),
                "btc_4h%": btc_ret,
                "regime": regime,
                "ar3_pct6m": round(ar_pct6m, 0),
                "pc1_var%": round(100.0 * pc1_share, 1),
                "avg_rho": round(avg_rho, 2),
                "core_true_bets": round(n_eff, 2),
                "core_n": N,
                "spike_gate": gate_on,
                "blowout%": round(100.0 * blow_frac, 1),
                "note": regime_note,
                "fact": (
                    f"In BTC worst-5% 4h drops (2023-26), "
                    f"{BTC_WORST5_FLUSH_PCT}% of majors fell red together."
                ),
                "catalyst_watch": movers_out,
            }
            result = _json_safe(result)
            # Internal aligned panel (never serialized to API/LLM) lets inspect_coin
            # reuse the cached BTC/Core series without another weather scan.
            panel_tail = TRAIN_WINDOW + 10
            panel = {
                "closes": df_close.tail(panel_tail).copy(),
                "qvols": df_qvol.tail(panel_tail).copy(),
                "core_syms": list(core_syms),
                "sat_syms": list(sat_syms),
            }
            self._cache_set("panel:weather", panel, _WEATHER_TTL_S)
            self._cache_set(cache_key, result, _WEATHER_TTL_S)
            self._last_weather_key = cache_key
            return result

    # ========================
    # TOOL 2: NEWS / ANALYZER GATEKEEPER
    # ========================
    def check_news_trigger(
        self,
        min_abs_z: float = 3.0,
        min_vol_z: float = 1.0,
        *,
        consume: bool = True,
    ) -> dict[str, Any]:
        """Gate an expensive news/fundamental analyzer.

        Returns ``wake_llm=False`` on quiet / beta-driven bars. ``consume=False``
        is a read-only preview used by dashboard GET routes so polling never
        steals the 24h per-coin cooldown from the copilot tool.
        """
        w = self.get_market_weather(max_movers=5)
        if w["spike_gate"]:
            return {
                "wake_llm": False,
                "reason": f"market_spike_gate ({w['blowout%']}% core blew out together; pure beta event)",
                "ts": w["ts"],
            }
        now = float(self._now())
        fresh: list[dict[str, Any]] = []
        with self._trigger_lock:
            for m in w["catalyst_watch"]:
                if abs(m["z"]) < min_abs_z or m["volZ"] < min_vol_z:
                    continue
                last_t = self._last_trigger.get(m["coin"], 0.0)
                if now - last_t < COOLDOWN_SECONDS:
                    continue
                fresh.append(m)
                if consume:
                    self._last_trigger[m["coin"]] = now

        if not fresh:
            return {"wake_llm": False, "reason": "no_fresh_high_vol_decoupling", "ts": w["ts"]}
        targets = fresh[:3]
        if consume:
            self._record_wake_journal(w, targets)
        return _json_safe(
            {"wake_llm": True, "ts": w["ts"], "regime": w.get("regime"), "targets": targets}
        )

    # ========================
    # TOOL 2b: WAKE JOURNAL & COMPACT COIN INSPECT
    # ========================
    def _panel_get(self) -> dict[str, Any] | None:
        panel = self._cache_get("panel:weather")
        return panel if isinstance(panel, dict) else None

    @staticmethod
    def _round_price(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(f):
            return None
        if abs(f) >= 1000.0:
            return round(f, 2)
        if abs(f) >= 1.0:
            return round(f, 4)
        return round(f, 6)

    @staticmethod
    def _round_or_none(v: Any, digits: int) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(f):
            return None
        return round(f, digits)

    def _last_close_price(self, sym: str) -> float | None:
        panel = self._panel_get()
        if panel:
            closes = panel.get("closes")
            if isinstance(closes, pd.DataFrame) and sym in closes.columns:
                ser = closes[sym].dropna()
                if len(ser):
                    return self._round_price(ser.iloc[-1])
        for key in (f"kl:{sym}:{INTERVAL}:1400", f"kl:{sym}:{INTERVAL}:220"):
            cached = self._cache_get(key)
            if isinstance(cached, pd.DataFrame) and len(cached):
                return self._round_price(cached["close"].iloc[-1])
        try:
            df = self._fetch_closed_klines(sym, limit=220)
            if len(df):
                return self._round_price(df["close"].iloc[-1])
        except Exception:  # noqa: BLE001 - optional price metadata
            pass
        return None

    def _record_wake_journal(self, weather: Mapping[str, Any], targets: list[dict[str, Any]]) -> None:
        if not targets:
            return
        ts_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows: list[dict[str, Any]] = []
        for m in targets:
            raw_coin = str(m.get("coin") or "").strip().upper()
            if not raw_coin:
                continue
            sym = _norm_sym(raw_coin)
            coin = sym[:-4] if sym.endswith("USDT") else sym
            rows.append(
                {
                    "ts_utc": ts_utc,
                    "coin": coin,
                    "tier": m.get("tier"),
                    "regime": weather.get("regime"),
                    "ar3_pct6m": weather.get("ar3_pct6m"),
                    "ret4h": m.get("ret%"),
                    "resid4h": m.get("resid%"),
                    "z": m.get("z"),
                    "volZ": m.get("volZ"),
                    "oi1b": m.get("oi1b%"),
                    "oi3b": m.get("oi3b%"),
                    "fund_bp": m.get("fund_bp"),
                    "flow": m.get("flow"),
                    "price_t": self._last_close_price(sym),
                }
            )
        if not rows:
            return
        path = self._wake_journal_path or _default_wake_journal_path()
        try:
            with self._journal_lock:
                append_wake_journal_rows(rows, path)
        except Exception:  # noqa: BLE001 - journal failure must not block the gate
            pass

    @staticmethod
    def _safe_corr(a: np.ndarray, b: np.ndarray) -> float | None:
        if len(a) < 10 or len(b) < 10 or len(a) != len(b):
            return None
        if float(np.std(a)) < 1e-12 or float(np.std(b)) < 1e-12:
            return None
        c = float(np.corrcoef(a, b)[0, 1])
        return c if math.isfinite(c) else None

    def inspect_coin(self, symbol: str) -> dict[str, Any]:
        """Compact (~110-140 token) deterministic single-coin risk/positioning card.

        Zero LLM tokens and 15m cached. Reuses the cached Market Weather BTC/Core
        aligned panel when available; never returns raw OHLCV arrays.
        """
        sym = _norm_sym(symbol)
        coin = sym[:-4] if sym.endswith("USDT") else sym
        cache_key = f"inspect:{sym}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        panel = self._panel_get()
        if panel is None:
            try:
                self.get_market_weather()
            except Exception:  # noqa: BLE001 - inspect still works without weather panel
                pass
            panel = self._panel_get()

        c_close = pd.Series(dtype=float)
        c_qvol = pd.Series(dtype=float)
        btc_close = pd.Series(dtype=float)
        in_panel = bool(panel and sym in panel.get("closes", pd.DataFrame()).columns)
        if in_panel:
            assert panel is not None
            c_close = panel["closes"][sym].dropna()
            qdf = panel.get("qvols")
            if isinstance(qdf, pd.DataFrame) and sym in qdf.columns:
                c_qvol = qdf[sym].reindex(c_close.index)
            if "BTCUSDT" in panel["closes"].columns:
                btc_close = panel["closes"]["BTCUSDT"].dropna()
        else:
            try:
                df_coin = self._fetch_closed_klines(sym, limit=220)
                if len(df_coin):
                    c_close = df_coin["close"]
                    c_qvol = df_coin["quote_vol"]
            except Exception:  # noqa: BLE001
                pass
            if panel and "BTCUSDT" in panel.get("closes", pd.DataFrame()).columns:
                btc_close = panel["closes"]["BTCUSDT"].dropna()
            else:
                try:
                    df_btc = self._fetch_closed_klines("BTCUSDT", limit=220)
                    if len(df_btc):
                        btc_close = df_btc["close"]
                except Exception:  # noqa: BLE001
                    pass

        stale_gaps = False
        if len(c_close) < TRAIN_WINDOW + 1:
            stale_gaps = True
        else:
            tail_c = c_close.tail(TRAIN_WINDOW + 1)
            if tail_c.isna().any() or bool((tail_c <= 0).any()):
                stale_gaps = True
            chg = tail_c.pct_change().dropna()
            if len(chg) < TRAIN_WINDOW - 1 or float((chg == 0).mean()) > MAX_CORE_ZERO_RET_FRAC:
                stale_gaps = True
            if len(btc_close) >= TRAIN_WINDOW + 1:
                re_c = c_close.reindex(btc_close.index).tail(TRAIN_WINDOW + 1)
                if len(re_c) < TRAIN_WINDOW + 1 or re_c.isna().any():
                    stale_gaps = True

        r4h_pct: float | None = None
        px: float | None = None
        if len(c_close) >= 2:
            px = float(c_close.iloc[-1])
            p0, p1 = float(c_close.iloc[-2]), float(c_close.iloc[-1])
            if p0 > 0 and p1 > 0:
                r4h_pct = 100.0 * math.log(p1 / p0)

        c10: float | None = None
        c30: float | None = None
        beta: float | None = None
        resid_pct: float | None = None
        z4h: float | None = None
        r7d_rs_pct: float | None = None
        pair = pd.DataFrame({"c": c_close, "b": btc_close}).dropna()
        if len(pair) >= 20:
            lr = np.log(pair["c"] / pair["c"].shift(1))
            br = np.log(pair["b"] / pair["b"].shift(1))
            lr = lr.iloc[1:]
            br = br.iloc[1:]
            c10 = self._safe_corr(
                lr.tail(60).to_numpy(dtype=float), br.tail(60).to_numpy(dtype=float)
            )
            c30 = self._safe_corr(
                lr.tail(TRAIN_WINDOW).to_numpy(dtype=float),
                br.tail(TRAIN_WINDOW).to_numpy(dtype=float),
            )
            if len(lr) >= 40:
                rc = lr.tail(TRAIN_WINDOW + 1).to_numpy(dtype=float)
                rb = br.tail(TRAIN_WINDOW + 1).to_numpy(dtype=float)
                fit_c, fit_b = rc[:-1], rb[:-1]
                var_b = float(np.var(fit_b))
                if var_b > 1e-12:
                    beta = float(np.cov(fit_c, fit_b)[0, 1] / var_b)
                else:
                    beta = 1.0
                res_tr = fit_c - beta * fit_b
                res_ev = float(rc[-1] - beta * rb[-1])
                med_r = float(np.median(res_tr))
                mad_r = max(1.4826 * float(np.median(np.abs(res_tr - med_r))), 1e-10)
                z4h = (res_ev - med_r) / mad_r
                resid_pct = 100.0 * res_ev
            if len(pair) >= 43 and float(pair["b"].iloc[-43]) > 0:
                r7d_rs_pct = 100.0 * (
                    math.log(float(pair["c"].iloc[-1]) / float(pair["c"].iloc[-43]))
                    - math.log(float(pair["b"].iloc[-1]) / float(pair["b"].iloc[-43]))
                )

        vol_z: float | None = None
        if len(c_qvol.dropna()) >= 20:
            qv = c_qvol.dropna().tail(TRAIN_WINDOW + 1)
            lv = np.log1p(np.maximum(qv.to_numpy(dtype=float), 0.0))
            if len(lv) >= 21:
                train = lv[:-1]
                med_v = float(np.median(train))
                mad_v = max(1.4826 * float(np.median(np.abs(train - med_v))), 1e-10)
                vol_z = float((lv[-1] - med_v) / mad_v)

        corr_break = bool(
            c30 is not None and c10 is not None and c30 >= 0.65 and c10 <= 0.25
        )

        tier = "NONCORE"
        if _is_blacklisted_symbol(sym):
            tier = "EXCLUDED"
        elif panel:
            if sym in panel.get("core_syms", []):
                tier = "CORE"
            elif sym in panel.get("sat_syms", []) or in_panel:
                tier = "SAT"

        pc: dict[str, Any] = {}
        if len(c_close):
            try:
                pc = self._fetch_perp_context([sym]).get(sym, {})
            except Exception:  # noqa: BLE001 - optional positioning
                pc = {}
        oi1b = pc.get("oi1b")
        oi3b = pc.get("oi3b")
        fund_bp = pc.get("fund_bp")
        daily_fund_cost = (
            round(float(fund_bp) * 3.0 / 100.0, 2) if fund_bp is not None else None
        )
        flow = _classify_flow(r4h_pct if r4h_pct is not None else 0.0, oi1b)

        flags: list[str] = []
        if flow in ("short_squeeze", "new_longs", "longs_exiting", "fresh_shorts"):
            flags.append(flow)
        if corr_break:
            flags.append("corr_break")
        if c30 is not None and c30 <= -0.25:
            flags.append("inverse_to_btc")
        if c30 is not None and -0.25 < c30 < 0.65:
            flags.append("decoupled_from_btc")
        if beta is not None and beta > 1.3:
            flags.append("high_beta_>1.3x")
        if fund_bp is not None and float(fund_bp) >= 5.0:
            flags.append("elevated_funding")
        if fund_bp is not None and float(fund_bp) <= -1.0:
            flags.append("squeeze_neg_funding")
        if stale_gaps:
            flags.append("stale_bar_gaps")

        payload = {
            "coin": coin,
            "tier": tier,
            "px": self._round_price(px),
            "r4h%": self._round_or_none(r4h_pct, 2),
            "resid4h%": self._round_or_none(resid_pct, 2),
            "z4h": self._round_or_none(z4h, 1),
            "volZ": self._round_or_none(vol_z, 1),
            "r7d_rs%": self._round_or_none(r7d_rs_pct, 2),
            "beta_btc": self._round_or_none(beta, 2),
            "c10": self._round_or_none(c10, 2),
            "c30": self._round_or_none(c30, 2),
            "corr_break": corr_break,
            "oi1b%": oi1b,
            "oi3b%": oi3b,
            "fund_bp": fund_bp,
            "daily_fund_cost%": daily_fund_cost,
            "flow": flow,
            "flags": flags,
        }
        payload = _json_safe(payload)
        self._cache_set(cache_key, payload, _INSPECT_TTL_S)
        return payload

    # ========================
    # TOOL 3: PORTFOLIO RISK X-RAY & EXACT BTC HEDGE
    # ========================
    def _warm_weather_tag(self) -> dict[str, Any] | None:
        key = self._last_weather_key
        if not key:
            return None
        w_cached = self._cache_get(key)
        if not w_cached:
            return None
        return {"regime": w_cached["regime"], "ar3_pct6m": w_cached["ar3_pct6m"]}

    def analyze_portfolio(
        self,
        positions_usd: Mapping[str, Any],
        equity_usd: float | None = None,
        daily_dd_limit_pct: float | None = None,
    ) -> dict[str, Any]:
        """Exact covariance X-Ray and minimum-variance BTC hedge.

        ``positions_usd`` maps ticker -> signed USD notional (+ long, - short).
        Uses the v2 estimation: gentle shrinkage for small matrices (N<=15 and
        N/T<0.15), RMT otherwise; Δρ +0.11 capped 0.95; 1.49x crash vol; exact
        Euler risk decomposition; exact min-variance BTC hedge; margin/DD check.
        """
        pos: dict[str, float] = {}
        for k, val in (positions_usd or {}).items():
            fval = float(val)
            if abs(fval) > 0:
                sym = _norm_sym(k)
                pos[sym] = pos.get(sym, 0.0) + fval
        if not pos:
            return {"error": "No non-zero positions provided."}

        u_syms = list(pos.keys())
        btc_sym = "BTCUSDT"
        if btc_sym not in u_syms:
            u_syms.append(btc_sym)

        series: dict[str, pd.Series] = {}
        errors: list[str] = []
        for sym in u_syms:
            try:
                df_s = self._fetch_closed_klines(sym, limit=220, ttl_sec=_KLINE_CACHE_TTL_S)
                if len(df_s) >= 80:
                    series[sym] = df_s["close"]
                else:
                    errors.append(f"{sym}: insufficient history")
            except Exception as e:  # noqa: BLE001 - report factual per-symbol failure
                errors.append(f"{sym}: {e}")
        if btc_sym not in series:
            return {"error": "Could not fetch BTCUSDT data.", "details": errors}
        valid_syms = [s for s in u_syms if s in series]
        held_valid = [s for s in valid_syms if abs(pos.get(s, 0.0)) > 0]
        if not held_valid:
            return {"error": "No valid held symbols loaded.", "details": errors}

        df_c = pd.DataFrame({s: series[s] for s in valid_syms}).sort_index()
        df_r = np.log(df_c / df_c.shift(1)).dropna(how="any").tail(TRAIN_WINDOW)
        if len(df_r) < 60:
            return {"error": f"Only {len(df_r)} overlapping 4h bars available (need >=60)."}

        R_raw = df_r.values
        T, N = R_raw.shape
        q = N / T

        # Correlation estimation (gentle shrinkage for small N/T; RMT for large).
        if N == 1:
            C_clean = np.array([[1.0]])
            C_crash = np.array([[1.0]])
            method = "single_asset"
        else:
            R_clip = _winsorize_mad(R_raw)
            mu_c = R_clip.mean(axis=0)
            sd_c = np.maximum(R_clip.std(axis=0, ddof=1), 1e-10)
            Z_c = (R_clip - mu_c) / sd_c
            C = _make_psd_corr(np.atleast_2d(np.corrcoef(Z_c, rowvar=False)))
            if N <= 15 and q < 0.15:
                alpha = min(0.05, 0.5 * q)
                C_clean = (1.0 - alpha) * C + alpha * np.eye(N)
                method = f"shrink({alpha:.1%})"
            else:
                ev, eq = np.linalg.eigh(C)
                idx = np.argsort(ev)[::-1]
                ev, eq = np.maximum(ev[idx], 1e-12), eq[:, idx]
                mp_max = (1.0 + np.sqrt(q)) ** 2
                n_sig = int(max(1, (ev > mp_max).sum()))
                ev_cl = ev.copy()
                if n_sig < N:
                    ev_cl[n_sig:] = ev[n_sig:].mean()
                C_clean = (eq * ev_cl) @ eq.T
                inv_d = 1.0 / np.sqrt(np.maximum(np.diag(C_clean), 1e-12))
                C_clean = _make_psd_corr(C_clean * np.outer(inv_d, inv_d))
                method = f"RMT({n_sig}f)"

            # 4-yr calibrated crash correlation shift (+0.11 on positive pairs, capped 0.95).
            C_crash_raw = np.where(
                C_clean > 0, np.minimum(C_clean + CRASH_DELTA_RHO, 0.95), C_clean
            )
            C_crash = _make_psd_corr(C_crash_raw)

        sd_day = np.maximum(R_raw.std(axis=0, ddof=1), 1e-10) * np.sqrt(6.0)
        Sigma_day = np.outer(sd_day, sd_day) * C_clean
        sd_crash = sd_day * CRASH_VOL_MULT
        Sigma_crash = np.outer(sd_crash, sd_crash) * C_crash

        v = np.array([pos.get(s, 0.0) for s in valid_syms], dtype=float)
        gross = float(np.sum(np.abs(v)))
        net = float(np.sum(v))

        Sv = Sigma_day @ v
        var_p = max(float(v @ Sv), 1e-12)
        sig_day = float(np.sqrt(var_p))
        sig_crash = float(np.sqrt(max(float(v @ (Sigma_crash @ v)), 1e-12)))
        var99_norm = 2.33 * sig_day
        var99_crash = 2.33 * sig_crash

        # Exact Euler gradient risk decomposition.
        rc_usd = (v * Sv) / sig_day
        rc_pct = 100.0 * rc_usd / sig_day

        # True Independent Bets (Meucci PCA Factor Entropy on held coins).
        hmask = np.array([abs(x) > 0 for x in v])
        v_h = v[hmask]
        Sig_h = Sigma_day[np.ix_(hmask, hmask)]
        ev_h, eq_h = np.linalg.eigh(Sig_h)
        ev_h = np.maximum(ev_h, 1e-12)
        fvar = ((eq_h.T @ v_h) ** 2) * ev_h
        pk = np.clip(fvar / max(fvar.sum(), 1e-12), 1e-15, 1.0)
        enb = float(np.exp(-np.sum(pk * np.log(pk))))
        n_held = int(hmask.sum())

        # Exact Minimum-Variance BTC Hedge.
        bi = valid_syms.index(btc_sym)
        beta_btc_usd = float(Sv[bi] / Sigma_day[bi, bi])
        h_btc_usd = -beta_btc_usd
        v_hdg = v.copy()
        v_hdg[bi] += h_btc_usd
        sig_hdg = float(np.sqrt(max(float(v_hdg @ (Sigma_day @ v_hdg)), 1e-12)))
        sig_hdg_crash = float(np.sqrt(max(float(v_hdg @ (Sigma_crash @ v_hdg)), 1e-12)))
        var_cut = 100.0 * (1.0 - (sig_hdg ** 2) / var_p)

        # Breakdown rows sorted by risk share desc.
        breakdown = []
        for i, s in enumerate(valid_syms):
            if not hmask[i]:
                continue
            breakdown.append(
                {
                    "coin": s.replace("USDT", ""),
                    "usd": round(float(v[i]), 0),
                    "cap%": round(100.0 * abs(float(v[i])) / gross, 1),
                    "dvol%": round(100.0 * float(sd_day[i]), 2),
                    "rho_btc": round(float(C_clean[i, bi]), 2),
                    "rc_usd": round(float(rc_usd[i]), 1),
                    "rc%": round(float(rc_pct[i]), 1),
                }
            )
        breakdown.sort(key=lambda x: x["rc%"], reverse=True)

        # Margin / prop-trader drawdown survival check.
        margin_block = None
        if equity_usd is not None and equity_usd > 0:
            eff_lev = gross / equity_usd
            n_eq_pct = 100.0 * var99_norm / equity_usd
            c_eq_pct = 100.0 * var99_crash / equity_usd
            margin_block = {
                "equity": round(equity_usd, 0),
                "eff_lev": round(eff_lev, 2),
                "var99_norm_eq%": round(n_eq_pct, 1),
                "var99_crash_eq%": round(c_eq_pct, 1),
            }
            if daily_dd_limit_pct is not None and daily_dd_limit_pct > 0:
                lim_usd = equity_usd * (daily_dd_limit_pct / 100.0)
                scale = min(1.0, lim_usd / max(var99_crash, 1e-9))
                margin_block.update(
                    {
                        "dd_limit%": daily_dd_limit_pct,
                        "breaches_crash_dd": bool(var99_crash > lim_usd),
                        "safe_scale": round(scale, 2),
                    }
                )

        # Pre-computed zero-token "tricks" for the LLM to cite verbatim.
        tricks: list[str] = []
        if n_held >= 3 and enb / n_held < 0.45:
            tricks.append(
                f"Fake diversification: {n_held} coins act like {enb:.2f} real bet(s) "
                f"(${beta_btc_usd:+,.0f} hidden BTC exposure)."
            )
        for a in breakdown:
            for b in breakdown:
                if a["coin"] != b["coin"] and a["cap%"] < b["cap%"] and a["rc%"] > b["rc%"]:
                    tricks.append(
                        f"Hidden risk hog: {a['coin']} is {a['cap%']:.0f}% of capital but drives {a['rc%']:.1f}% of risk "
                        f"(MORE than {b['coin']}'s {b['rc%']:.1f}% at {b['cap%']:.0f}% capital; "
                        f"{a['dvol%']:.1f}% vs {b['dvol%']:.1f}% daily vol)."
                    )
                    break
            if any("Hidden risk hog" in t for t in tricks):
                break
        side = "SHORT" if h_btc_usd < 0 else "LONG"
        tricks.append(
            f"Exact hedge: {side} ${abs(h_btc_usd):,.0f} BTC cuts {var_cut:.0f}% of variance "
            f"(crash swing ±${sig_crash:,.0f} -> ±${sig_hdg_crash:,.0f}; "
            f"BTC -10% hit ${-0.10 * beta_btc_usd:+,.0f} -> $0)."
        )
        if margin_block:
            if margin_block.get("breaches_crash_dd"):
                tricks.append(
                    f"Prop/margin danger: crash 99% day (-${var99_crash:,.0f}) hits "
                    f"{margin_block['var99_crash_eq%']:.0f}% of equity, breaching "
                    f"{margin_block['dd_limit%']}% DD cap. Scale all sizes to "
                    f"{margin_block['safe_scale']:.2f}x."
                )
            else:
                tricks.append(
                    f"Leverage check: {margin_block['eff_lev']:.1f}x gross; crash 99% day "
                    f"(-${var99_crash:,.0f}) = {margin_block['var99_crash_eq%']:.0f}% of equity."
                )

        result = {
            "window_bars": T,
            "method": method,
            "gross": round(gross, 0),
            "net": round(net, 0),
            "n_coins": n_held,
            "true_bets": round(enb, 2),
            "hidden_btc_usd": round(beta_btc_usd, 0),
            "swing_24h": round(sig_day, 0),
            "crash_24h": round(sig_crash, 0),
            "var99_norm": round(var99_norm, 0),
            "var99_crash": round(var99_crash, 0),
            "hedge": {
                "action": side,
                "usd": round(abs(h_btc_usd), 0),
                "var_cut%": round(var_cut, 1),
                "swing_after": round(sig_hdg, 0),
                "crash_after": round(sig_hdg_crash, 0),
            },
            "margin": margin_block,
            "weather": self._warm_weather_tag(),
            "coins": breakdown,
            "tricks": tricks[:4],
        }
        if errors:
            result["skipped"] = errors
        return _json_safe(result)


def render_text(xray_result: dict[str, Any]) -> str:
    """Zero-LLM-token instant formatted reply."""
    if "error" in xray_result:
        return f"Error: {xray_result['error']}"
    r = xray_result
    h = r["hedge"]
    lines = [
        f"Portfolio X-Ray | Gross ${r['gross']:,.0f} | True Bets: {r['true_bets']} / {r['n_coins']} coins",
        f"24h Swing: ±${r['swing_24h']:,.0f} | Crash (Δρ+0.11, 1.49x): ±${r['crash_24h']:,.0f} | 99% VaR: -${r['var99_crash']:,.0f}",
        f"Exact BTC Hedge: {h['action']} ${h['usd']:,.0f} BTC ({h['var_cut%']}% var cut -> crash ±${h['crash_after']:,.0f})",
        "",
    ]
    for c in r["coins"]:
        lines.append(
            f"  {c['coin']:<7} ${c['usd']:>7,.0f} ({c['cap%']:>4.1f}% cap) -> {c['rc%']:>5.1f}% risk "
            f"| vol {c['dvol%']:.1f}% | ρBTC {c['rho_btc']:.2f}"
        )
    lines.append("")
    lines.extend(f"• {t}" for t in r["tricks"])
    return "\n".join(lines)
