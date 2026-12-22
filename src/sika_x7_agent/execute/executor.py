"""Execution engine: idempotent entries, immediate stop placement, verification,
entry-time-aware exits, kill-switch flatten and reconciliation.

The LLM never reaches this module; only Python calls it with a validated
TradeIntent.
"""
from __future__ import annotations

import threading
from datetime import UTC, datetime
from typing import Any

from ..autonomy.ladder import AutonomyController
from ..clients.exchange import Exchange
from ..config import Limits, StrategyParams
from ..contracts import Book, PatternDigest, Position, TradeIntent, Verdict
from ..memory.ledger import Ledger
from ..verify.risk_gate import risk_gate

DAY_MS = 24 * 3600 * 1000
FOUR_H_MS = 4 * 3600 * 1000

BUY_FOR_SIDE = {"LONG": "BUY", "SHORT": "SELL"}
CLOSE_SIDE = {"LONG": "SELL", "SHORT": "BUY"}


def check_exit(
    pos: Position,
    *,
    bars: list[dict[str, Any]],
    live_px: float,
    z_closed: float | None,
    z_live: float | None,
    bar_ts_ms: int | None,
    now_ms: int,
    strategy: StrategyParams,
) -> str | None:
    """Return an exit reason or None.

    Matches the Radar v1.2 monitor conditions: stop if the bar low/high (or
    live price) crosses the stop, Z-revert TP on the closed 4H residual Z only,
    and the 72h time stop (``EXIT_72H_TIME_STOP``). ``z_live`` is accepted for
    interface compatibility but is informational and can never close a trade.

    Safety hardening over the reference: every bar whose open time is
    >= entry_ts_ms is checked (so a missed monitor interval still catches a
    stop), and pre-entry bars can never stop out a later entry.
    """
    d = 1 if pos.side == "LONG" else -1

    for b in bars:
        if int(b["ts"]) < pos.entry_ts_ms:
            continue
        if d == 1 and float(b["l"]) <= pos.stop_px:
            return "EXIT_STOP_HIT"
        if d == -1 and float(b["h"]) >= pos.stop_px:
            return "EXIT_STOP_HIT"

    if d == 1 and live_px <= pos.stop_px:
        return "EXIT_STOP_HIT"
    if d == -1 and live_px >= pos.stop_px:
        return "EXIT_STOP_HIT"

    z_closed_after_entry = bar_ts_ms is not None and bar_ts_ms >= pos.entry_ts_ms
    if z_closed_after_entry and z_closed is not None:
        if (d == 1 and z_closed >= strategy.z_exit_thresh) or (
            d == -1 and z_closed <= -strategy.z_exit_thresh
        ):
            return "EXIT_Z_REVERT_TP"

    hrs_held = max(0.0, (now_ms - pos.entry_ts_ms) / 3_600_000.0)
    if hrs_held >= strategy.max_hold_hours:
        return "EXIT_72H_TIME_STOP"
    return None


class Executor:
    def __init__(
        self,
        *,
        ledger: Ledger,
        exchange: Exchange,
        limits: Limits | None = None,
        strategy: StrategyParams | None = None,
        starting_equity: float = 10_000.0,
        fee_rate: float = 0.0004,
        autonomy: AutonomyController | None = None,
    ):
        self.ledger = ledger
        self.exchange = exchange
        self.limits = limits or Limits()
        self.strategy = strategy or StrategyParams()
        self.starting_equity = starting_equity
        self.fee_rate = fee_rate
        self.autonomy = autonomy
        self.mode = str(getattr(exchange, "mode", "paper"))
        self._lock = threading.RLock()
        self.killed = False
        self.recon_failures = 0

    # -- state -------------------------------------------------------------
    @property
    def equity(self) -> float:
        return self.starting_equity + self.ledger.realized_pnl_since(0)

    def kill(self, reason: str = "manual_kill") -> None:
        with self._lock:
            self.killed = True
            self.ledger.add_audit("kill_switch", {"reason": reason})

    def reset_kill(self, *, confirmed: bool = False) -> bool:
        if not confirmed:
            return False
        with self._lock:
            self.killed = False
            self.ledger.add_audit("kill_switch_reset", {})
            return True

    def book(self, *, data_age_s: float, now_ms: int) -> Book:
        positions = self.ledger.get_open_positions()
        day_start = (now_ms // DAY_MS) * DAY_MS
        eq = max(self.equity, 1e-9)
        day_pnl_pct = self.ledger.realized_pnl_since(day_start) / eq * 100.0
        return Book(
            open_positions=len(positions),
            equity=eq,
            beta_notional=sum(p.notional * p.beta for p in positions),
            open_symbols=[p.symbol for p in positions],
            day_pnl_pct=day_pnl_pct,
            data_age_s=data_age_s,
            killed=self.killed,
        )

    # -- entry -------------------------------------------------------------
    def execute_entry(
        self,
        intent: TradeIntent,
        digest: PatternDigest,
        verdict: Verdict,
        *,
        decision_id: int,
        data_age_s: float,
        now_ms: int,
        ref_price: float | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if self.killed:
                return {"status": "REJECTED", "failures": ["kill_switch"]}
            existing = [
                p for p in self.ledger.list_positions()
                if p["decision_id"] == decision_id and p["status"] == "OPEN"
            ]
            if existing:
                return {"status": "ALREADY_OPEN", "position_id": existing[0]["id"]}

            book = self.book(data_age_s=data_age_s, now_ms=now_ms)
            failures = risk_gate(verdict, intent, digest, book, self.limits)
            if failures:
                return {"status": "REJECTED", "failures": failures}

            order_side = BUY_FOR_SIDE[intent.side]
            fill = self.exchange.place_market(
                symbol=intent.symbol,
                side=order_side,  # type: ignore[arg-type]
                qty=intent.qty,
                client_order_id=f"sika-{decision_id}-entry",
                ref_price=ref_price if ref_price is not None else intent.entry_px,
            )

            if fill.status not in ("FILLED", "PARTIALLY_FILLED") or fill.qty <= 0:
                self.ledger.add_audit(
                    "entry_rejected", {"decision_id": decision_id, "reason": "unfilled", "status": fill.status}
                )
                return {"status": "REJECTED", "failures": ["entry_unfilled"]}

            exec_px = fill.avg_price if fill.avg_price > 0 else intent.entry_px
            slip_pct = abs(exec_px - intent.entry_px) / intent.entry_px * 100.0
            if slip_pct > self.limits.max_slippage_pct:
                self._emergency_flat(intent.symbol, fill.qty, intent.side, exec_px, f"sika-{decision_id}-slip")
                self.ledger.add_audit(
                    "entry_rejected",
                    {"decision_id": decision_id, "reason": "slippage", "slippage_pct": slip_pct},
                )
                return {"status": "REJECTED", "failures": ["slippage"]}

            stop_side = CLOSE_SIDE[intent.side]
            try:
                stop = self.exchange.place_stop(
                    symbol=intent.symbol,
                    side=stop_side,  # type: ignore[arg-type]
                    stop_px=intent.stop_px,
                    client_order_id=f"sika-{decision_id}-stop",
                )
            except Exception as e:  # noqa: BLE001 - fail closed and flatten
                self._emergency_flat(intent.symbol, fill.qty, intent.side, exec_px, f"sika-{decision_id}-nostop")
                self.ledger.add_audit(
                    "stop_place_failed", {"decision_id": decision_id, "error": type(e).__name__}
                )
                return {"status": "REJECTED", "failures": ["stop_place_failed"]}

            stop_ok = stop.status in ("NEW", "WORKING") and stop.order_id
            has_checker = getattr(self.exchange, "has_open_stop", None)
            if stop_ok and callable(has_checker):
                stop_ok = bool(has_checker(stop.order_id))
            if not stop_ok:
                self._emergency_flat(intent.symbol, fill.qty, intent.side, exec_px, f"sika-{decision_id}-stopverify")
                self.ledger.add_audit(
                    "stop_verify_failed", {"decision_id": decision_id, "stop_order_id": stop.order_id}
                )
                return {"status": "REJECTED", "failures": ["stop_verify_failed"]}

            opened_at = datetime.fromtimestamp(now_ms / 1000.0, tz=UTC).isoformat()
            pos = Position(
                symbol=intent.symbol,
                side=intent.side,
                qty=float(fill.qty),
                entry_px=float(exec_px),
                stop_px=intent.stop_px,
                notional=round(float(fill.qty) * float(exec_px), 8),
                beta=intent.beta,
                fingerprint=intent.fingerprint,
                decision_id=decision_id,
                entry_ts_ms=now_ms,
                opened_at=opened_at,
                mode=self.mode,  # type: ignore[arg-type]
                order_id=fill.order_id,
                stop_order_id=stop.order_id,
            )
            pos = self.ledger.open_position(pos)
            self.ledger.update_decision_status(decision_id, "EXECUTED")
            self.ledger.add_audit(
                "position_opened",
                {
                    "position_id": pos.id,
                    "decision_id": decision_id,
                    "symbol": pos.symbol,
                    "side": pos.side,
                    "qty": pos.qty,
                    "entry_px": pos.entry_px,
                    "stop_px": pos.stop_px,
                    "order_id": pos.order_id,
                    "stop_order_id": pos.stop_order_id,
                },
            )
            return {"status": "OPEN", "position": pos.model_dump(), "slippage_pct": slip_pct}

    def _emergency_flat(
        self, symbol: str, qty: float, side: str, ref_price: float, client_order_id: str
    ) -> None:
        try:
            self.exchange.place_market(
                symbol=symbol,
                side=CLOSE_SIDE[side],  # type: ignore[arg-type]
                qty=qty,
                client_order_id=client_order_id,
                reduce_only=True,
                ref_price=ref_price,
            )
        except Exception as e:  # noqa: BLE001
            self.ledger.add_audit("emergency_flat_failed", {"symbol": symbol, "error": type(e).__name__})

    # -- exit --------------------------------------------------------------
    def close_position(
        self,
        pos: Position,
        *,
        exit_reason: str,
        now_ms: int,
        ref_price: float | None = None,
    ) -> dict[str, Any] | None:
        if pos.id is None:
            raise ValueError("position id required")
        with self._lock:
            current = self.ledger.get_position(pos.id)
            if current is None or current.status != "OPEN":
                return None
            if current.stop_order_id:
                try:
                    self.exchange.cancel_order(symbol=current.symbol, order_id=current.stop_order_id)
                except Exception:  # noqa: BLE001
                    pass
            order = self.exchange.place_market(
                symbol=current.symbol,
                side=CLOSE_SIDE[current.side],  # type: ignore[arg-type]
                qty=current.qty,
                client_order_id=f"sika-{current.decision_id}-exit-{current.id}",
                reduce_only=True,
                ref_price=ref_price if ref_price is not None else current.entry_px,
            )
            fill_px = order.avg_price if order.avg_price > 0 else (ref_price or current.entry_px)
            d = 1 if current.side == "LONG" else -1
            gross = (fill_px - current.entry_px) * current.qty * d
            fees = (current.entry_px + fill_px) * current.qty * self.fee_rate
            pnl = gross - fees
            risk_amount = abs(current.entry_px - current.stop_px) * current.qty
            r_mult = pnl / risk_amount if risk_amount > 0 else 0.0
            stat = self.ledger.close_position(
                current.id,
                exit_px=float(fill_px),
                exit_reason=exit_reason,
                pnl_usdt=float(pnl),
                r_multiple=float(r_mult),
                closed_at_ms=now_ms,
            )
            self.ledger.add_audit(
                "position_closed",
                {
                    "position_id": current.id,
                    "symbol": current.symbol,
                    "exit_reason": exit_reason,
                    "exit_px": fill_px,
                    "pnl_usdt": pnl,
                    "r_multiple": r_mult,
                    "fingerprint": current.fingerprint,
                    "n": stat.n if stat else None,
                },
            )
            return {
                "position_id": current.id,
                "symbol": current.symbol,
                "exit_reason": exit_reason,
                "exit_px": fill_px,
                "pnl_usdt": pnl,
                "r_multiple": r_mult,
            }

    def monitor(
        self,
        *,
        now_ms: int,
        live_prices: dict[str, float],
        bars_by_symbol: dict[str, list[dict[str, Any]]] | None = None,
        z_closed_by_symbol: dict[str, float] | None = None,
        z_live_by_symbol: dict[str, float] | None = None,
        bar_ts_by_symbol: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        closed: list[dict[str, Any]] = []
        bars_by_symbol = bars_by_symbol or {}
        for pos in self.ledger.get_open_positions():
            live_px = live_prices.get(pos.symbol)
            if live_px is None:
                continue
            reason = check_exit(
                pos,
                bars=bars_by_symbol.get(pos.symbol, []),
                live_px=float(live_px),
                z_closed=(z_closed_by_symbol or {}).get(pos.symbol),
                z_live=(z_live_by_symbol or {}).get(pos.symbol),
                bar_ts_ms=(bar_ts_by_symbol or {}).get(pos.symbol),
                now_ms=now_ms,
                strategy=self.strategy,
            )
            if reason:
                res = self.close_position(pos, exit_reason=reason, now_ms=now_ms, ref_price=float(live_px))
                if res:
                    closed.append(res)
        return closed

    def flatten_all(
        self, *, reason: str, now_ms: int, prices: dict[str, float] | None = None
    ) -> list[dict[str, Any]]:
        closed: list[dict[str, Any]] = []
        with self._lock:
            for pos in self.ledger.get_open_positions():
                px = (prices or {}).get(pos.symbol)
                res = self.close_position(
                    pos, exit_reason=reason, now_ms=now_ms, ref_price=px
                )
                if res:
                    closed.append(res)
            if closed:
                self.ledger.add_audit("flatten_all", {"reason": reason, "closed": len(closed)})
        return closed

    # -- reconciliation ----------------------------------------------------
    def reconcile(
        self, *, now_ms: int, prices: dict[str, float] | None = None
    ) -> dict[str, Any]:
        """Compare local open positions with the exchange; on mismatch flatten."""
        local = {p.symbol: p for p in self.ledger.get_open_positions()}
        remote = self.exchange.positions()
        mismatches: list[dict[str, Any]] = []
        for sym, pos in local.items():
            signed_local = pos.qty if pos.side == "LONG" else -pos.qty
            signed_remote = float(remote.get(sym, 0.0))
            tol = max(abs(signed_local) * 1e-6, 1e-9)
            if abs(signed_local - signed_remote) > tol:
                mismatches.append({"symbol": sym, "local": signed_local, "remote": signed_remote})
        for sym, qty in remote.items():
            if sym not in local and abs(float(qty)) > 1e-9:
                mismatches.append({"symbol": sym, "local": 0.0, "remote": float(qty)})

        closed: list[dict[str, Any]] = []
        if mismatches:
            self.recon_failures += 1
            for sym, pos in local.items():
                px = (prices or {}).get(sym)
                res = self.close_position(
                    pos, exit_reason="RECONCILIATION_MISMATCH", now_ms=now_ms, ref_price=px
                )
                if res:
                    closed.append(res)
            self.ledger.add_audit("reconciliation_mismatch", {"mismatches": mismatches})
            if self.autonomy is not None and self.autonomy.level > 0:
                self.autonomy.demote("reconciliation_mismatch")
        return {"ok": not mismatches, "mismatches": mismatches, "closed": closed}
