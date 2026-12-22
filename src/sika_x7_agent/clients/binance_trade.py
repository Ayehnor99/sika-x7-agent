"""Signed Binance USD-M trade client (testnet or live) using a trade-only key.

Uses stdlib only. Secrets come from SecretStr settings and are never logged.
This client is only reachable through the Executor; the LLM never touches it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Literal

from ..contracts import OrderResult


class BinanceTradeClient:
    mode = "testnet"

    def __init__(
        self,
        *,
        api_key: str,
        api_secret: str,
        base_url: str = "https://testnet.binancefuture.com",
        mode: Literal["testnet", "live"] = "testnet",
        timeout: float = 15.0,
        recv_window: int = 5000,
    ):
        if not api_key or not api_secret:
            raise ValueError("trade API key/secret required")
        if not base_url.startswith("https://"):
            raise ValueError("trade base_url must be https")
        self._api_key = api_key
        self._api_secret = api_secret
        self.base_url = base_url.rstrip("/")
        self.mode = mode
        self.timeout = timeout
        self.recv_window = recv_window

    def _signed_request(self, method: str, path: str, params: dict[str, Any]) -> Any:
        p = {k: v for k, v in params.items() if v is not None}
        p["timestamp"] = int(time.time() * 1000)
        p["recvWindow"] = self.recv_window
        query = urllib.parse.urlencode(p)
        sig = hmac.new(self._api_secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()
        url = f"{self.base_url}{path}?{query}&signature={sig}"
        req = urllib.request.Request(
            url,
            method=method,
            headers={"X-MBX-APIKEY": self._api_key, "User-Agent": "sika-x7-agent/0.1"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec B310 - HTTPS endpoints validated
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else {}
        except urllib.error.HTTPError as e:
            # Never propagate raw exchange bodies (they can contain account context).
            raise RuntimeError(f"binance trade error {e.code}") from e

    @staticmethod
    def _fmt(value: float) -> str:
        return f"{value:.8f}".rstrip("0").rstrip(".")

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
        data = self._signed_request(
            "POST",
            "/fapi/v1/order",
            {
                "symbol": symbol,
                "side": side,
                "type": "MARKET",
                "quantity": self._fmt(qty),
                "newClientOrderId": client_order_id,
                "reduceOnly": "true" if reduce_only else None,
            },
        )
        return OrderResult(
            order_id=str(data.get("orderId", "")),
            client_order_id=str(data.get("clientOrderId", client_order_id)),
            symbol=symbol,
            side=side,
            qty=float(data.get("executedQty") or qty),
            avg_price=float(data.get("avgPrice") or 0.0),
            status=str(data.get("status", "UNKNOWN")),
            reduce_only=reduce_only,
        )

    def place_stop(
        self,
        *,
        symbol: str,
        side: Literal["BUY", "SELL"],
        stop_px: float,
        client_order_id: str,
    ) -> OrderResult:
        data = self._signed_request(
            "POST",
            "/fapi/v1/order",
            {
                "symbol": symbol,
                "side": side,
                "type": "STOP_MARKET",
                "stopPrice": self._fmt(stop_px),
                "closePosition": "true",
                "workingType": "MARK_PRICE",
                "newClientOrderId": client_order_id,
            },
        )
        return OrderResult(
            order_id=str(data.get("orderId", "")),
            client_order_id=str(data.get("clientOrderId", client_order_id)),
            symbol=symbol,
            side=side,
            qty=0.0,
            avg_price=0.0,
            status=str(data.get("status", "UNKNOWN")),
            reduce_only=True,
        )

    def cancel_order(self, *, symbol: str, order_id: str) -> bool:
        try:
            self._signed_request(
                "DELETE", "/fapi/v1/order", {"symbol": symbol, "orderId": order_id}
            )
            return True
        except RuntimeError:
            return False

    def positions(self) -> dict[str, float]:
        rows = self._signed_request("GET", "/fapi/v2/positionRisk", {})
        out: dict[str, float] = {}
        for r in rows if isinstance(rows, list) else []:
            amt = float(r.get("positionAmt") or 0.0)
            if amt != 0.0:
                out[str(r.get("symbol"))] = amt
        return out
