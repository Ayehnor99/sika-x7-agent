"""Read-only adapter from JEV backend state to the sika_x7 terminal UI schema.

Nothing here reaches the LLM or mutates state. Every value is computed from the
perception snapshot, the ledger, and immutable limits. The UI's old editable
config / fabricated-position endpoints are intentionally not represented.
"""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

from .config import Limits, StrategyParams
from .contracts import Position
from .perception.kernel import (
    compute_live_z,
    feature_is_finite,
    feature_passes_gates,
    select_candidates,
)
from .verify.sizing import size_from_stop

UNCORR_MIN_VOL_USDT = 20_000_000.0  # display-only decoupled radar threshold
# Reference live_radar.py prints watchlist.head(8) and uncorr_avoid.head(6).
MAX_WATCHLIST = 8
MAX_UNCORR = 6
MAX_JOURNAL = 30
MAX_SIGNALS = 200


def _iso(ts_ms: int | None) -> str | None:
    if ts_ms is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts_ms) / 1000.0, tz=UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _finite(value: Any, default: float | None = None) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _round(value: Any, digits: int = 2) -> float | None:
    out = _finite(value)
    return None if out is None else round(out, digits)


def _live_price(symbol: str, snapshot: dict[str, Any]) -> float | None:
    ticker = (snapshot.get("tickers") or {}).get(symbol) or {}
    px = _finite(ticker.get("lastPrice"))
    if px is not None and px > 0:
        return px
    feat = (snapshot.get("features") or {}).get(symbol) or {}
    px = _finite(feat.get("closed_px"))
    return px if px is not None and px > 0 else None


def _live_z(
    symbol: str,
    feat: dict[str, Any] | None,
    snapshot: dict[str, Any],
    btc_live: float,
    btc_closed: float,
) -> float:
    if not feat:
        return 0.0
    fallback = _finite(feat.get("z_24h"), 0.0) or 0.0
    live_px = _live_price(symbol, snapshot)
    if live_px is None or btc_live <= 0 or btc_closed <= 0:
        return fallback
    try:
        z = compute_live_z(feat, live_px, btc_live, btc_closed)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return fallback
    return z if math.isfinite(z) else fallback


def _parse_json(raw: Any, default: Any) -> Any:
    if not raw or not isinstance(raw, str):
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _journal(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows[:MAX_JOURNAL]:
        digest = _parse_json(row.get("digest_json"), {})
        verdict = _parse_json(row.get("verdict_json"), {})
        intent = _parse_json(row.get("intent_json"), {})
        if not isinstance(digest, dict):
            digest = {}
        if not isinstance(verdict, dict):
            verdict = {}
        if not isinstance(intent, dict):
            intent = {}
        action = verdict.get("action")
        direction = (
            "LONG" if action == "ENTER_LONG"
            else "SHORT" if action == "ENTER_SHORT"
            else str(intent.get("side") or "-")
        )
        reason = str(verdict.get("reason") or "")
        out.append(
            {
                "timestamp_utc": _iso(row.get("ts_ms")) or "",
                "event_type": str(row.get("status") or "-"),
                "coin": str(row.get("symbol") or "-"),
                "direction": direction,
                "price": intent.get("entry_px", "-"),
                "stop_px": intent.get("stop_px", "-"),
                "notional_usdt": intent.get("notional", "-"),
                "z_24h": _round(digest.get("residual_z"), 2),
                "note": reason[:120],
            }
        )
    return out


def build_radar_state(
    *,
    snapshot: dict[str, Any],
    open_positions: list[Position],
    recent_decisions: list[dict[str, Any]],
    strategy: StrategyParams,
    limits: Limits,
    equity: float,
    risk_scale: float,
    mode: str,
    autonomy: dict[str, Any],
    killed: bool,
    now_ms: int,
) -> dict[str, Any]:
    features: dict[str, dict[str, Any]] = snapshot.get("features") or {}
    tickers: dict[str, dict[str, Any]] = snapshot.get("tickers") or {}
    funding: dict[str, float] = snapshot.get("funding") or {}
    btc_state: dict[str, Any] = snapshot.get("btc_state") or {}
    universe: list[str] = list(snapshot.get("universe") or [])

    scanned = snapshot.get("last_scan_ms") is not None
    regime = str(btc_state.get("regime") or ("INITIALIZING" if not scanned else "CHOP"))
    last_closed_iso = _iso(btc_state.get("last_closed_ts_ms"))
    last_scan_iso = _iso(snapshot.get("last_scan_ms"))
    last_refresh_iso = _iso(snapshot.get("last_refresh_ms"))

    btc_closed = _finite(btc_state.get("closed_px"), 0.0) or 0.0
    btc_live = _live_price("BTCUSDT", snapshot)
    if btc_live is None:
        btc_live = btc_closed

    open_by_symbol = {p.symbol: p for p in open_positions}
    slots_left = max(limits.max_positions - len(open_positions), 0)
    eff_risk_scale = risk_scale if risk_scale > 0 else 1.0

    symbol_map: dict[str, dict[str, Any]] = {}
    positions: list[dict[str, Any]] = []

    # -- open positions (real ledger rows) -----------------------------------
    for p in open_positions:
        feat = features.get(p.symbol)
        live_px = _live_price(p.symbol, snapshot) or p.entry_px
        z_closed = _finite(feat.get("z_24h"), 0.0) if feat else 0.0
        z_live = _live_z(p.symbol, feat, snapshot, btc_live, btc_closed)
        direction = 1 if p.side == "LONG" else -1
        # Reference PnL: notional * ((live_px / entry_px - 1) * direction).
        unrl = p.notional * ((live_px / p.entry_px - 1.0) * direction) if p.entry_px > 0 else 0.0
        hrs_held = max(0.0, (now_ms - p.entry_ts_ms) / 3_600_000.0)

        # Reference Radar v1.2 monitor semantics: latest closed bar hi/lo and
        # live price for stops, closed 4H Z for revert TP, then the time stop.
        # Guard: a closed bar that opened before entry cannot stop the position.
        status = "HOLD"
        last_bar_ts = _finite(feat.get("last_bar_ts"), None) if feat else None
        post_entry_bar = last_bar_ts is not None and last_bar_ts >= p.entry_ts_ms
        bar_hi = _finite(feat.get("last_bar_hi"), live_px) if (feat and post_entry_bar) else live_px
        bar_lo = _finite(feat.get("last_bar_lo"), live_px) if (feat and post_entry_bar) else live_px
        bar_hi = live_px if bar_hi is None else bar_hi
        bar_lo = live_px if bar_lo is None else bar_lo
        if (direction == 1 and (bar_lo <= p.stop_px or live_px <= p.stop_px)) or (
            direction == -1 and (bar_hi >= p.stop_px or live_px >= p.stop_px)
        ):
            status = "EXIT_STOP_HIT"
        elif feat is not None and (
            (direction == 1 and z_closed >= strategy.z_exit_thresh)
            or (direction == -1 and z_closed <= -strategy.z_exit_thresh)
        ):
            status = "EXIT_Z_REVERT_TP"
        elif hrs_held >= strategy.max_hold_hours:
            status = "EXIT_72H_TIME_STOP"

        item: dict[str, Any] = {
            "position_id": p.id,
            "coin": p.symbol,
            "dir": p.side,
            "entry_px": round(p.entry_px, 8),
            "live_px": round(live_px, 8),
            "stop_px": round(p.stop_px, 8),
            "notional": round(p.notional, 2),
            "z_24h": round(z_closed or 0.0, 2),
            "z_24h_live": round(z_live or 0.0, 2),
            "hrs_held": round(hrs_held, 1),
            "max_hold_hours": strategy.max_hold_hours,
            "unrl_pnl": round(unrl, 2),
            "pnl_basis": "gross_mtm_ex_fees",
            "status": status,
            "corr10": _round(feat.get("corr10"), 2) if feat else None,
            "corr30": _round(feat.get("corr30"), 2) if feat else None,
            "beta": _round(feat.get("beta"), 2) if feat else round(p.beta, 2),
        }
        positions.append(item)
        symbol_map[p.symbol] = {"kind": "POSITION", **item}

    # -- deterministic candidates (same kernel gates as the JEV pipeline) ----
    candidates = []
    if scanned and regime in ("BULL", "BEAR"):
        candidates = select_candidates(
            features,
            tickers,
            funding,
            btc_state,
            strategy,
            open_symbols=set(open_by_symbol),
            limit=MAX_SIGNALS,
        )

    signals: list[dict[str, Any]] = []
    live_signals: list[dict[str, Any]] = []
    signal_symbols: set[str] = set()

    for c in candidates:
        feat = features.get(c.symbol) or {}
        live_px = _live_price(c.symbol, snapshot) or _finite(c.price)
        if live_px is None or live_px <= 0:
            continue
        atr = _finite(c.atr)
        if atr is None or atr <= 0:
            continue
        stop_dist_pct = strategy.atr_stop_mult * atr / live_px * 100.0
        try:
            notional, qty, stop_px = size_from_stop(
                side=c.side,
                entry_px=live_px,
                stop_dist_pct=stop_dist_pct,
                equity=equity,
                limits=limits,
                risk_scale=eff_risk_scale,
            )
        except ValueError:
            continue
        fund_raw = _finite(funding.get(c.symbol), 0.0) or 0.0
        if c.side == "LONG" and fund_raw >= limits.max_long_funding:
            check = "HIGH_POS_FUNDING"
        elif c.side == "SHORT" and fund_raw <= limits.min_short_funding:
            check = "SQUEEZE_NEG_FUNDING"
        elif stop_dist_pct < limits.min_stop_pct * 100.0 or stop_dist_pct > limits.max_stop_pct * 100.0:
            check = "STOP_BOUNDS"
        elif slots_left <= 0:
            check = "NO_SLOTS"
        else:
            check = "OK"
        # Reference Radar v1.2 emits entries only from the closed 4H residual Z.
        trigger = "4H_CLOSED"
        ts = last_closed_iso
        item = {
            "score": round(abs(c.score), 2),
            "coin": c.symbol,
            "direction": c.side,
            "trigger": trigger,
            "action": f"{c.side} (Limit)",
            # Display rounding follows the reference tables:
            # Limit_Px/Stop_Px 5dp, Notional$ whole dollars, Qty 3dp.
            "limit_px": round(live_px, 5),
            "stop_px": round(stop_px, 5),
            "notional": round(notional, 0),
            "qty": round(qty, 3),
            "z_24h": round(_finite(c.z_closed, 0.0) or 0.0, 2),
            "z_24h_live": round(_finite(c.z_live, 0.0) or 0.0, 2),
            "c10": round(_finite(feat.get("corr10"), c.corr10) or c.corr10, 2),
            "c30": round(_finite(feat.get("corr30"), c.corr30) or c.corr30, 2),
            "beta": round(_finite(feat.get("beta"), c.beta) or c.beta, 2),
            "rs_7d": round(_finite(feat.get("rs_7d"), 0.0) or 0.0, 1),
            "atr_14": round(atr, 6),
            "fund_8h_pct": round(c.funding_8h_pct, 4),
            "check": check,
            "timestamp_utc": ts or "",
        }
        signal_symbols.add(c.symbol)
        signals.append(item)
        if c.symbol not in symbol_map:
            symbol_map[c.symbol] = {"kind": "SIGNAL", **item}

    signals.sort(key=lambda s: s["score"], reverse=True)

    # -- watchlist / decoupled risk / symbol map -----------------------------
    watchlist: list[dict[str, Any]] = []
    uncorr_avoid: list[dict[str, Any]] = []
    for sym, feat in features.items():
        if sym in open_by_symbol or not feature_is_finite(feat):
            continue
        live_px = _live_price(sym, snapshot) or _finite(feat.get("closed_px"), 0.0) or 0.0
        z_closed = _finite(feat.get("z_24h"), 0.0) or 0.0
        z_live = _live_z(sym, feat, snapshot, btc_live, btc_closed)
        c10 = _finite(feat.get("corr10"), 0.0) or 0.0
        c30 = _finite(feat.get("corr30"), 0.0) or 0.0
        beta = _finite(feat.get("beta"), 0.0) or 0.0
        dvol = _finite(feat.get("dvol_24h"), 0.0) or 0.0
        rs_7d = _finite(feat.get("rs_7d"), 0.0) or 0.0
        c_7d = _finite(feat.get("c_7d"), 0.0) or 0.0
        fund_pct = (_finite(funding.get(sym), 0.0) or 0.0) * 100.0

        if dvol >= UNCORR_MIN_VOL_USDT and c10 < 0.25:
            uncorr_avoid.append(
                {
                    "coin": sym,
                    "corr10": round(c10, 2),
                    "pct_7d": round(c_7d, 1),
                    "vol_m": round(dvol / 1e6, 0),
                    "type": "INVERSE" if c10 <= -0.10 else "ZERO-CORR",
                }
            )
            if sym not in symbol_map and sym not in signal_symbols:
                symbol_map[sym] = {
                    "kind": "DECOUPLED",
                    "coin": sym,
                    "corr10": round(c10, 2),
                    "corr30": round(c30, 2),
                    "beta": round(beta, 2),
                    "z_24h": round(z_closed, 2),
                    "z_24h_live": round(z_live, 2),
                    "rs_7d": round(rs_7d, 1),
                }

        if sym in signal_symbols:
            continue
        if feature_passes_gates(feat, strategy):
            item = {
                "coin": sym,
                "live_px": round(live_px, 4),
                "c10": round(c10, 2),
                "c30": round(c30, 2),
                "beta": round(beta, 2),
                "z_24h": round(z_closed, 2),
                "z_24h_live": round(z_live, 2),
                "rs_7d": round(rs_7d, 1),
                "fund_8h_pct": round(fund_pct, 4),
            }
            watchlist.append(item)
            if sym not in symbol_map:
                symbol_map[sym] = {"kind": "WATCHLIST", **item}

    watchlist.sort(key=lambda w: abs(w["z_24h"]), reverse=True)
    uncorr_avoid.sort(key=lambda u: u["corr10"])
    watchlist = watchlist[:MAX_WATCHLIST]
    uncorr_avoid = uncorr_avoid[:MAX_UNCORR]

    coins_scanned = max(len(universe) - (1 if "BTCUSDT" in universe else 0), 0)

    config = {
        "account_equity": round(equity, 2),
        "risk_per_trade": limits.risk_per_trade,
        "max_positions": limits.max_positions,
        "max_pos_leverage": limits.max_pos_leverage,
        "max_beta_notional_pct": limits.max_beta_notional_pct,
        "daily_loss_pct": limits.daily_loss_pct,
        "min_confidence": limits.min_confidence,
        "max_data_age_s": limits.max_data_age_s,
        "max_hold_hours": strategy.max_hold_hours,
        "z_entry_thresh": strategy.z_entry_thresh,
        "z_exit_thresh": strategy.z_exit_thresh,
        "min_24h_vol_usdt": strategy.min_24h_vol_usdt,
        "min_corr_10d": strategy.min_corr_10d,
        "min_corr_30d": strategy.min_corr_30d,
        "min_beta_btc": strategy.min_beta_btc,
        "mode": mode,
        "autonomy": dict(autonomy),
        "killed": bool(killed),
    }

    return {
        "status": "ok" if scanned else "initializing",
        "error": None,
        "warnings": list(snapshot.get("warnings") or []),
        "last_scan_utc": last_scan_iso,
        "last_live_update_utc": last_refresh_iso,
        "last_closed_bar_utc": last_closed_iso,
        "scan_duration_ms": int(snapshot.get("scan_duration_ms") or 0),
        "coins_scanned": coins_scanned,
        "coins_valid": len(features),
        "slots_left": slots_left,
        "btc": {
            "closed_px": _round(btc_state.get("closed_px"), 2),
            "live_px": _round(btc_live, 2) if scanned else None,
            "ema20": _round(btc_state.get("ema20"), 2),
            "ema60": _round(btc_state.get("ema60"), 2),
            "regime": regime,
            "chg_24h_pct": _round(btc_state.get("chg_24h_pct"), 2),
            "chg_7d_pct": _round(btc_state.get("chg_7d_pct"), 2),
            "range_pos_7d": _round(btc_state.get("range_pos_7d"), 4),
            "range_7d_pct": _round(btc_state.get("range_7d_pct"), 2),
        },
        "config": config,
        "positions": positions,
        "signals": signals,
        "live_signals": live_signals,
        "watchlist": watchlist,
        "uncorr_avoid": uncorr_avoid,
        "journal": _journal(recent_decisions),
        "symbol_map": symbol_map,
    }
