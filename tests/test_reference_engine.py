"""Service-level parity checks for the reference Radar v1.2 computation."""
from __future__ import annotations

from typing import Any

from sika_x7_agent.config import StrategyParams
from sika_x7_agent.perception.kernel import FOUR_H_MS
from sika_x7_agent.perception.service import PerceptionService, normalize_symbol
from tests.helpers import NOW_MS, FakeMarketClient, generate_market


def test_normalize_symbol_accepts_reference_and_ccxt_forms():
    assert normalize_symbol("SOLUSDT") == "SOLUSDT"
    assert normalize_symbol("SOL/USDT:USDT") == "SOLUSDT"
    assert normalize_symbol("sol/usdt") == "SOLUSDT"


def test_scan_uses_40d_300_bar_window_and_includes_position_extras():
    markets = generate_market(now_ms=NOW_MS)
    markets["EXTRAUSDT"] = [dict(b) for b in markets["SOLUSDT"]]

    class RecordingClient(FakeMarketClient):
        def __init__(self, *args: Any, **kwargs: Any):
            super().__init__(*args, **kwargs)
            self.calls: list[tuple[str, str, int, int | None]] = []

        def klines(
            self,
            symbol: str,
            interval: str = "4h",
            limit: int = 220,
            start_time: int | None = None,
        ) -> list[list[Any]]:
            self.calls.append((symbol, interval, limit, start_time))
            return super().klines(
                symbol, interval=interval, limit=limit, start_time=start_time
            )

    client = RecordingClient(markets)
    svc = PerceptionService(client, strategy=StrategyParams(), symbol_limit=2)
    state = svc.scan(
        now_ms=NOW_MS, force=True, extra_symbols=["EXTRA/USDT:USDT"]
    )
    curr_open = (NOW_MS // FOUR_H_MS) * FOUR_H_MS
    since = curr_open - 40 * 24 * 3600 * 1000

    snapshot = svc.radar_snapshot()
    assert state["universe_count"] == 3  # BTC, top-2 volume coin, extra position
    assert set(snapshot["universe"]) == {"BTCUSDT", "SOLUSDT", "EXTRAUSDT"}
    assert set(snapshot["features"]) == {"SOLUSDT", "EXTRAUSDT"}
    assert {call[0] for call in client.calls} == set(snapshot["universe"])
    for symbol, interval, limit, start_time in client.calls:
        assert symbol in snapshot["universe"]
        assert interval == "4h"
        assert limit == 300
        assert start_time == since

    # Extra open-position symbols bypass a scan cached without them.
    svc2 = PerceptionService(
        FakeMarketClient(markets), strategy=StrategyParams(), symbol_limit=2
    )
    svc2.scan(now_ms=NOW_MS)
    assert "EXTRAUSDT" not in svc2.radar_snapshot()["universe"]
    svc2.scan(now_ms=NOW_MS + 1_000, extra_symbols=["EXTRAUSDT"])
    assert "EXTRAUSDT" in svc2.radar_snapshot()["universe"]


def test_scan_survives_funding_endpoint_failure_like_reference():
    class NoFundingClient(FakeMarketClient):
        def premium_index(self) -> list[dict[str, Any]]:
            raise RuntimeError("premium unavailable")

    markets = generate_market(now_ms=NOW_MS)
    svc = PerceptionService(
        NoFundingClient(markets), strategy=StrategyParams(), symbol_limit=10
    )
    state = svc.scan(now_ms=NOW_MS)
    assert state["features_count"] == 2
    assert any(w.startswith("premiumIndex:") for w in state["warnings"])
    # Funding defaults to zero, so funding warnings are not triggered.
    assert svc.funding_rate("SOLUSDT") == 0.0
