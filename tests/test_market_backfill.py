"""Phase 0.1: bounded open-bar aggTrades backfill contract and route safety."""
from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient

import sika_x7_agent.market_data as market_data_mod
from sika_x7_agent.api.app import create_app
from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
from sika_x7_agent.market_data import MarketData
from tests.test_api import API_KEY, auth_headers, build_service


class FakeAggClient:
    """Minimal Binance aggTrades paginator for complete/incomplete paths."""

    def __init__(self, pages: list[list[dict[str, Any]]] | None = None, *, fail: bool = False):
        self.pages = pages or []
        self.fail = fail
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        assert path in PUBLIC_WHITELIST, path
        p = dict(params or {})
        self.calls.append((path, p))
        if self.fail:
            raise RuntimeError("upstream exploded at https://x.test/a?key=AIzaFAKE_KEY_VALUE_123456")
        if p.get("fromId") is not None:
            for page in self.pages:
                if page and page[0].get("a") == p["fromId"]:
                    return page
            return []
        return self.pages[0] if self.pages else []


def _trade(a: int, ts: int) -> dict[str, Any]:
    return {"a": a, "p": "100.5", "q": "1.2", "T": ts, "m": a % 2 == 0}


def test_agg_trades_is_whitelisted_and_backfills_across_pages():
    assert "/fapi/v1/aggTrades" in PUBLIC_WHITELIST
    bar_open = 1_700_000_040_000
    now = bar_open + 30_000
    page1 = [_trade(i + 1, bar_open + i * 5) for i in range(1000)]
    page2 = [_trade(1001, bar_open + 20_000), _trade(1002, bar_open + 21_000)]
    fake = FakeAggClient([page1, page2])
    md = MarketData(fake)

    out = md.agg_trades_backfill("BTCUSDT", "1m", bar_open, now_ms=now)

    assert out["complete"] is True
    assert out["from_ts"] == bar_open
    assert out["bar_open"] == bar_open
    assert out["count"] == len(out["trades"]) == 1002
    assert out["trades"][0] == {"a": 1, "p": "100.5", "q": "1.2", "T": bar_open, "m": False}
    assert out["trades"][-1]["a"] == 1002
    assert [c[1].get("startTime") for c in fake.calls[:1]] == [bar_open]
    assert fake.calls[1][1]["fromId"] == 1001
    assert all(c[0] == "/fapi/v1/aggTrades" for c in fake.calls)


def test_agg_trades_marks_incomplete_when_page_cap_hit():
    bar_open = 1_700_000_040_000
    now = bar_open + 30_000
    full_page = [_trade(i + 1, bar_open + i * 5) for i in range(1000)]
    fake = FakeAggClient([full_page, full_page])
    md = MarketData(fake)

    out = md.agg_trades_backfill("BTCUSDT", "1m", bar_open, now_ms=now, max_pages=1)

    assert out["complete"] is False
    assert out["count"] == 1000
    assert len(fake.calls) == 1


def test_agg_trades_respects_rate_budget(monkeypatch):
    bar_open = 1_700_000_040_000
    now = bar_open + 30_000
    full_page = [_trade(i + 1, bar_open + i * 5) for i in range(1000)]
    fake = FakeAggClient([full_page])
    md = MarketData(fake)
    monkeypatch.setattr(market_data_mod, "_AGG_BUDGET_MAX_PAGES", 1)

    first = md.agg_trades_backfill("ETHUSDT", "1m", bar_open, now_ms=now, max_pages=2)
    assert first["complete"] is False
    assert len(fake.calls) == 1

    # Budget exhausted: no second upstream call is made, response is safe/empty.
    second = md.agg_trades_backfill("BTCUSDT", "1m", bar_open, now_ms=now, max_pages=2)
    assert second["complete"] is False
    assert second["trades"] == []
    assert len(fake.calls) == 1


def test_agg_trades_validation_rejects_bad_open_and_interval():
    md = MarketData(FakeAggClient([]))
    for args in (
        ("BTCUSDT", "1s", None, None),
        ("BTCUSDT", "1m", -1, None),
        ("BTCUSDT", "1m", 10_000, 5000),
        ("BTCUSDT", "1m", 1000, 1_000_000_000),
    ):
        sym, interval, bar_open, now_ms = args
        try:
            md.agg_trades_backfill(sym, interval, bar_open, now_ms=now_ms)
        except ValueError:
            pass
        else:  # pragma: no cover - explicit failure path
            raise AssertionError(f"expected ValueError for {args}")


def test_market_agg_trades_route_auth_validation_and_safe_errors():
    now = int(time.time() * 1000)
    bar_open = (now // 60_000) * 60_000
    page = [_trade(1, bar_open), _trade(2, bar_open)]
    md = MarketData(FakeAggClient([page]))
    app = create_app(build_service(), api_key=API_KEY, market_data=md)
    with TestClient(app) as c:
        assert c.get("/api/market/agg-trades?symbol=BTCUSDT&interval=1m").status_code == 401
        assert (
            c.get(
                "/api/market/agg-trades?symbol=BTCUSDT&interval=1s",
                headers=auth_headers(),
            ).status_code
            == 422
        )
        assert (
            c.get(
                "/api/market/agg-trades?symbol=btcusdt&interval=1m",
                headers=auth_headers(),
            ).status_code
            == 422
        )
        ok = c.get(
            f"/api/market/agg-trades?symbol=BTCUSDT&interval=1m&barOpen={bar_open}",
            headers=auth_headers(),
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["complete"] is True and body["count"] == 2
        assert body["from_ts"] == bar_open

    bad_md = MarketData(FakeAggClient(fail=True))
    bad_app = create_app(build_service(), api_key=API_KEY, market_data=bad_md)
    with TestClient(bad_app) as c:
        now2 = int(time.time() * 1000)
        bar_open2 = (now2 // 60_000) * 60_000
        r = c.get(
            f"/api/market/agg-trades?symbol=BTCUSDT&interval=1m&barOpen={bar_open2}",
            headers=auth_headers(),
        )
        assert r.status_code == 502
        assert r.json()["detail"] == "market_data_failed"
        assert r.json()["message"] == "Market data request failed. Try again shortly."
        assert "AIza" not in r.text and "key=" not in r.text and "exploded" not in r.text
