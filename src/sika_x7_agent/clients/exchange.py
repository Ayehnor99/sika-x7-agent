"""Exchange abstraction plus an in-memory paper exchange for tests/dry runs."""
from __future__ import annotations

import threading
from typing import Literal, Protocol

from ..contracts import OrderResult


class Exchange(Protocol):
    mode: str

    def place_market(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        qty: float,
        client_order_id: str,
        reduce_only: bool = False,
        ref_price: float | None = None,
    ) -> OrderResult: ...

    def place_stop(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        stop_px: float,
        client_order_id: str,
    ) -> OrderResult: ...

    def cancel_order(self, *, symbol: str, order_id: str) -> bool: ...

    def positions(self) -> dict[str, float]: ...


class PaperExchange:
    """Simulated exchange: fees, slippage, idempotent client order IDs.

    Stop orders are recorded as open orders; the Executor enforces exits on
    price data and closes via a reduce-only market order. This mirrors how the
    agent reconciles a real exchange stop while never trusting it blindly.
    """

    mode = "paper"

    def __init__(
        self,
        *,
        fee_rate: float = 0.0004,
        slippage_bps: float = 2.0,
        prices: dict[str, float] | None = None,
    ):
        self.fee_rate = fee_rate
        self.slippage_bps = slippage_bps
        self.prices: dict[str, float] = dict(prices or {})
        self._positions: dict[str, dict[str, float]] = {}  # symbol -> {qty signed, entry_px}
        self._stops: dict[str, OrderResult] = {}
        self._orders: dict[str, OrderResult] = {}  # client_order_id -> result
        self._seq = 0
        self._lock = threading.RLock()
        self.realized_pnl = 0.0
        self.fees_paid = 0.0

    def set_price(self, symbol: str, px: float) -> None:
        with self._lock:
            self.prices[symbol] = px

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq}"

    def _px(self, symbol: str, ref_price: float | None, side: Literal["BUY", "SELL"]) -> float:
        base = ref_price if ref_price is not None else self.prices.get(symbol)
        if base is None or base <= 0:
            raise ValueError(f"no price for {symbol}")
        slip = self.slippage_bps / 10_000.0
        return base * (1.0 + slip) if side == "BUY" else base * (1.0 - slip)

    def place_market(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        qty: float,
        client_order_id: str,
        reduce_only: bool = False,
        ref_price: float | None = None,
    ) -> OrderResult:
        if qty <= 0:
            raise ValueError("qty must be positive")
        with self._lock:
            if client_order_id in self._orders:
                return self._orders[client_order_id]
            px = self._px(symbol, ref_price, side)
            signed = qty if side == "BUY" else -qty
            pos = self._positions.get(symbol, {"qty": 0.0, "entry_px": 0.0})
            old_qty: float = pos["qty"]
            new_qty = old_qty + signed
            fee = abs(signed) * px * self.fee_rate
            self.fees_paid += fee

            if old_qty != 0 and (old_qty > 0) != (signed > 0):
                # Closing or flipping: realize PnL on the reduced part.
                close_qty = min(abs(old_qty), abs(signed))
                direction = 1.0 if old_qty > 0 else -1.0
                # For a close, entry of old position vs execution price. BUY closes a short.
                self.realized_pnl += (px - pos["entry_px"]) * close_qty * direction
                self.realized_pnl -= fee
            else:
                self.realized_pnl -= fee

            if new_qty == 0:
                self._positions.pop(symbol, None)
            else:
                if old_qty == 0 or (old_qty > 0) != (new_qty > 0):
                    entry = px
                elif abs(new_qty) > abs(old_qty):
                    # Adding to position: weighted average entry.
                    w = (abs(old_qty) * pos["entry_px"] + abs(signed) * px) / abs(new_qty)
                    entry = w
                else:
                    entry = pos["entry_px"]
                self._positions[symbol] = {"qty": new_qty, "entry_px": entry}

            result = OrderResult(
                order_id=self._next_id("PAPER"),
                client_order_id=client_order_id,
                symbol=symbol,
                side=side,
                qty=qty,
                avg_price=round(px, 10),
                status="FILLED",
                reduce_only=reduce_only,
            )
            self._orders[client_order_id] = result
            return result

    def place_stop(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        stop_px: float,
        client_order_id: str,
    ) -> OrderResult:
        if stop_px <= 0:
            raise ValueError("stop_px must be positive")
        with self._lock:
            if client_order_id in self._orders:
                return self._orders[client_order_id]
            result = OrderResult(
                order_id=self._next_id("PAPERSTOP"),
                client_order_id=client_order_id,
                symbol=symbol,
                side=side,
                qty=0.0,
                avg_price=0.0,
                status="NEW",
                reduce_only=True,
            )
            self._orders[client_order_id] = result
            self._stops[result.order_id] = result
            return result

    def cancel_order(self, *, symbol: str, order_id: str) -> bool:
        with self._lock:
            for cid, res in list(self._orders.items()):
                if res.order_id == order_id or cid == order_id:
                    if res.status in ("NEW", "PARTIALLY_FILLED"):
                        self._orders[cid] = res.model_copy(update={"status": "CANCELED"})
                        self._stops.pop(res.order_id, None)
                        return True
            return False

    def has_open_stop(self, order_id: str) -> bool:
        with self._lock:
            res = self._stops.get(order_id)
            return res is not None and res.status in ("NEW", "PARTIALLY_FILLED")

    def positions(self) -> dict[str, float]:
        with self._lock:
            return {sym: p["qty"] for sym, p in self._positions.items() if p["qty"] != 0}

    def order(self, client_order_id: str) -> OrderResult | None:
        with self._lock:
            return self._orders.get(client_order_id)


# Alias used in tests
FakeExchange = PaperExchange
