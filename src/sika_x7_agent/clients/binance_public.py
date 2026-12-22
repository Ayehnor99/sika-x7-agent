"""Whitelisted read-only Binance USD-M Futures public client."""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PUBLIC_WHITELIST: frozenset[str] = frozenset(
    {
        "/fapi/v1/klines",
        "/fapi/v1/aggTrades",
        "/fapi/v1/ticker/24hr",
        "/fapi/v1/premiumIndex",
        "/fapi/v1/openInterest",
        "/fapi/v1/exchangeInfo",
        "/fapi/v1/depth",
        "/futures/data/openInterestHist",
        "/futures/data/topLongShortAccountRatio",
        "/futures/data/topLongShortPositionRatio",
        "/futures/data/globalLongShortAccountRatio",
        "/futures/data/takerlongshortRatio",
    }
)


class BinancePublicClient:
    def __init__(self, base_url: str = "https://fapi.binance.com", timeout: float = 15.0):
        if not base_url.startswith("https://"):
            raise ValueError("public base_url must be https")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if path not in PUBLIC_WHITELIST:
            raise ValueError(f"path not whitelisted: {path}")
        query = urllib.parse.urlencode(params or {})
        url = f"{self.base_url}{path}" + (f"?{query}" if query else "")
        req = urllib.request.Request(url, headers={"User-Agent": "sika-x7-agent/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # nosec B310 - HTTPS endpoints validated
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"binance public error {e.code} for {path}") from e

    def klines(
        self,
        symbol: str,
        interval: str = "4h",
        limit: int = 220,
        start_time: int | None = None,
    ) -> list[list[Any]]:
        params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": int(limit)}
        if start_time is not None:
            params["startTime"] = int(start_time)
        return self.request("/fapi/v1/klines", params)

    def ticker_24hr(self) -> list[dict[str, Any]]:
        return self.request("/fapi/v1/ticker/24hr")

    def premium_index(self) -> list[dict[str, Any]]:
        return self.request("/fapi/v1/premiumIndex")

    def exchange_info(self) -> dict[str, Any]:
        return self.request("/fapi/v1/exchangeInfo")
