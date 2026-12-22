"""Tool, copilot, orchestrator and API integration tests for Risk Intel.

Everything is offline: Binance public responses come from the deterministic
fixture in ``tests/test_risk_intel.py``.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import create_app
from sika_x7_agent.judge.agent import CHAT_INSTRUCTIONS, Judge
from sika_x7_agent.judge.chat import ChatSession
from sika_x7_agent.market_data import MarketData
from sika_x7_agent.risk_intel import RiskIntel
from sika_x7_agent.tools import read_tools
from sika_x7_agent.tools.read_tools import ROLE_TOOLS
from tests.helpers import make_digest
from tests.test_api import API_KEY, auth_headers, build_service
from tests.test_risk_intel import (
    NOW_S,
    SYMBOLS,
    FakeRiskClient,
    FakeRiskMD,
)

RISK_TOOLS = ("get_market_weather", "check_news_trigger", "analyze_portfolio")


def _engine_and_md():
    md = FakeRiskMD()
    return RiskIntel(md, now_fn=lambda: NOW_S), md


# ----------------------------------------------------------- role scoping

def test_risk_tools_are_copilot_only_and_do_not_collide():
    copilot = ROLE_TOOLS["copilot"]
    for name in RISK_TOOLS:
        assert name in copilot
        assert copilot.count(name) == 1
        assert name not in ROLE_TOOLS["judge"]
        assert name not in ROLE_TOOLS["skeptic"]
    # Existing exposure tool is untouched and distinct from analyze_portfolio.
    assert "portfolio_exposure" in copilot
    assert "portfolio_exposure" in ROLE_TOOLS["judge"]
    assert "portfolio_exposure" in ROLE_TOOLS["skeptic"]
    assert "analyze_portfolio" != "portfolio_exposure"

    for needle in ("get_market_weather", "check_news_trigger", "analyze_portfolio"):
        assert needle in CHAT_INSTRUCTIONS
    assert "never signals" in CHAT_INSTRUCTIONS


def test_judge_agent_registers_risk_tools_for_chat_only():
    j = Judge(
        model_spec="test",
        model_override=TestModel(custom_output_text="judge", call_tools=[]),
        chat_model_override=TestModel(custom_output_text="chat", call_tools=[]),
    )
    chat_tools = set(j._chat_agent("test")._function_toolset.tools.keys())
    judge_tools = set(j._agent("test")._function_toolset.tools.keys())
    for name in RISK_TOOLS:
        assert name in chat_tools
        assert name not in judge_tools
    assert "portfolio_exposure" in judge_tools


# --------------------------------------------------------------- read tools

def test_get_market_weather_tool_preloaded_loader_and_failures():
    pre = {"regime": "NORMAL", "core_n": 8, "catalyst_watch": []}
    called = []

    def loader():
        called.append(True)
        return {"regime": "CALM_DISPERSED", "core_n": 5, "catalyst_watch": []}

    out = read_tools.get_market_weather(
        {"risk_weather": pre, "risk_weather_loader": loader}
    )
    assert out == pre and out is not pre  # shallow copy, no loader call
    assert called == []

    out = read_tools.get_market_weather({"risk_weather_loader": loader})
    assert out["regime"] == "CALM_DISPERSED" and called == [True]

    def boom():
        raise RuntimeError("upstream down")

    failed = read_tools.get_market_weather({"risk_weather_loader": boom})
    assert failed == {
        "available": False,
        "reason": "weather_failed",
        "error": "RuntimeError",
    }
    assert read_tools.get_market_weather({}) == {
        "available": False,
        "reason": "market_data_unavailable",
    }


def test_check_news_trigger_tool_thresholds_and_failures():
    pre = {"wake_llm": False, "reason": "no_fresh_high_vol_decoupling"}
    seen = []

    def loader(za, vz):
        seen.append((za, vz))
        return {"wake_llm": True, "targets": [{"coin": "SOL"}]}

    out = read_tools.check_news_trigger(
        {"risk_news_trigger": pre, "risk_news_trigger_loader": loader}
    )
    assert out == pre and seen == []
    # Custom thresholds bypass the default preview and hit the consuming loader.
    out2 = read_tools.check_news_trigger(
        {"risk_news_trigger": pre, "risk_news_trigger_loader": loader},
        min_abs_z=4.0,
        min_vol_z=1.5,
    )
    assert out2["wake_llm"] is True
    assert seen == [(4.0, 1.5)]

    for bad in (
        (True, 1.0),
        (float("nan"), 1.0),
        (float("inf"), 1.0),
        (-1.0, 1.0),
        (21.0, 1.0),
        (3.0, 25.0),
        (3.0, -25.0),
    ):
        res = read_tools.check_news_trigger({}, min_abs_z=bad[0], min_vol_z=bad[1])
        assert res == {"available": False, "reason": "invalid_thresholds"}

    def boom(za, vz):
        raise ValueError("bad")

    failed = read_tools.check_news_trigger({"risk_news_trigger_loader": boom})
    assert failed == {
        "available": False,
        "reason": "news_trigger_failed",
        "error": "ValueError",
    }
    assert read_tools.check_news_trigger({}) == {
        "available": False,
        "reason": "market_data_unavailable",
    }


def test_analyze_portfolio_tool_validation_and_loader():
    calls = []

    def loader(pos, eq, dd):
        calls.append((pos, eq, dd))
        return {"gross": 1500.0, "net": 1500.0, "n_coins": 1}

    out = read_tools.analyze_portfolio(
        {"risk_xray_loader": loader},
        {"btc": 1000, "BTCUSDT": 500, "ETH": 0, "SOL": -250},
        equity_usd=10_000,
        daily_dd_limit_pct=5,
    )
    assert out["gross"] == 1500.0
    assert calls == [({"BTCUSDT": 1500.0, "SOLUSDT": -250.0}, 10_000.0, 5.0)]

    bad_positions = [
        None,
        "BTC",
        [],
        {},
        {"BTC": 0},
        {"USDC": 100},
        {"BTCUSDC": 100},
        {"€": 100},
        {"BTC": True},
        {"BTC": "nan"},
        {"BTC": float("inf")},
        {"BTC": 1e16},
        {f"C{i}": 1 for i in range(31)},
    ]
    for bad in bad_positions:
        res = read_tools.analyze_portfolio({"risk_xray_loader": loader}, bad)
        assert "error" in res, bad

    for kwargs in (
        {"equity_usd": 0},
        {"equity_usd": -1},
        {"equity_usd": float("nan")},
        {"equity_usd": 1e16},
        {"daily_dd_limit_pct": 0},
        {"daily_dd_limit_pct": 100.1},
        {"daily_dd_limit_pct": float("inf")},
    ):
        res = read_tools.analyze_portfolio(
            {"risk_xray_loader": loader}, {"BTC": 1000}, **kwargs
        )
        assert "error" in res, kwargs

    def boom(pos, eq, dd):
        raise RuntimeError("down")

    failed = read_tools.analyze_portfolio({"risk_xray_loader": boom}, {"BTC": 100})
    assert failed == {
        "error": "market_data_unavailable",
        "reason": "xray_failed",
        "exception": "RuntimeError",
    }
    missing = read_tools.analyze_portfolio({}, {"BTC": 100})
    assert missing == {"error": "market_data_unavailable", "reason": "xray_unavailable"}


# ------------------------------------------------------------ judge chat

def test_judge_chat_forwards_risk_weather_and_news_loaders():
    weather_calls = []
    news_calls = []

    def weather_loader():
        weather_calls.append("weather")
        return {
            "regime": "NORMAL",
            "ar3_pct6m": 55,
            "core_n": 8,
            "core_true_bets": 3.2,
            "spike_gate": False,
            "catalyst_watch": [],
        }

    def news_loader(za, vz):
        news_calls.append((za, vz))
        return {"wake_llm": False, "reason": "no_fresh_high_vol_decoupling", "ts": "t"}

    j = Judge(
        model_spec="test",
        chat_model_override=TestModel(
            custom_output_text="Weather is NORMAL.", call_tools=["get_market_weather"]
        ),
    )
    run = j.chat(
        "What is the market weather?",
        digest=make_digest(),
        risk_weather_loader=weather_loader,
    )
    assert run.reply.reply == "Weather is NORMAL."
    assert weather_calls == ["weather"]
    assert run.reply.context_bytes < 4096

    j2 = Judge(
        model_spec="test",
        chat_model_override=TestModel(
            custom_output_text="No wake.", call_tools=["check_news_trigger"]
        ),
    )
    run2 = j2.chat(
        "Should the news analyzer wake?",
        digest=make_digest(),
        risk_news_trigger_loader=news_loader,
    )
    assert run2.reply.reply == "No wake."
    assert news_calls == [(3.0, 1.0)]

    # Preloaded weather short-circuits the loader path.
    j3 = Judge(
        model_spec="test",
        chat_model_override=TestModel(
            custom_output_text="Calm.", call_tools=["get_market_weather"]
        ),
    )
    j3.chat(
        "Weather?",
        digest=make_digest(),
        risk_weather={"regime": "CALM_DISPERSED", "core_n": 8, "catalyst_watch": []},
        risk_weather_loader=weather_loader,
    )
    assert weather_calls == ["weather"]


# --------------------------------------------------- orchestrator/service

def test_service_risk_intel_is_lazy_and_shared_per_market_data():
    svc = build_service()
    assert svc.risk_intel() is None  # FakeMarketClient has no request() -> no engine

    md1, md2 = FakeRiskMD(), FakeRiskMD()
    e1a = svc.risk_intel(md1)
    e1b = svc.risk_intel(md1)
    e2 = svc.risk_intel(md2)
    assert isinstance(e1a, RiskIntel) and e1a is e1b
    assert e2 is not None and e2 is not e1a
    assert svc.risk_intel(object()) is None  # no klines()


def test_service_weather_news_xray_methods_and_audit_rows():
    svc = build_service()
    eng, md = _engine_and_md()
    svc._risk_engines[id(md)] = (md, eng)

    weather = svc.market_weather(market_data=md)
    assert weather["core_n"] == len(SYMBOLS)
    rows = svc.ledger.list_audit(50)
    w_audit = next(r for r in rows if r["event"] == "risk_weather")
    payload = json.loads(w_audit["payload_json"])
    assert payload["regime"] == weather["regime"]
    assert payload["movers"] == len(weather["catalyst_watch"])

    preview = svc.market_news_trigger(consume=False, market_data=md)
    assert preview["wake_llm"] is True
    assert eng._last_trigger == {}
    preview_row = json.loads(
        next(r for r in svc.ledger.list_audit(50) if r["event"] == "risk_news_trigger")[
            "payload_json"
        ]
    )
    assert preview_row["consume"] is False and preview_row["wake_llm"] is True

    wake = svc.market_news_trigger(consume=True, market_data=md)
    assert wake["wake_llm"] is True and "SOL" in eng._last_trigger
    wake_rows = [
        json.loads(r["payload_json"])
        for r in svc.ledger.list_audit(50)
        if r["event"] == "risk_news_trigger"
    ]
    assert any(p["consume"] is True and p["wake_llm"] is True for p in wake_rows)

    blocked = svc.market_news_trigger(consume=False, market_data=md)
    assert blocked["wake_llm"] is False

    out = svc.market_xray(
        {"BTC": 5000, "ETH": 3000, "SOL": -2000},
        equity_usd=10_000,
        daily_dd_limit_pct=2,
        market_data=md,
    )
    assert "Portfolio X-Ray" in out["text"]
    assert out["result"]["n_coins"] == 3
    assert out["result"]["hedge"]["action"] in ("LONG", "SHORT")
    assert out["audit"]["ok"] is True
    x_audit = json.loads(
        next(r for r in svc.ledger.list_audit(50) if r["event"] == "risk_xray")[
            "payload_json"
        ]
    )
    assert x_audit["ok"] is True and x_audit["n_coins"] == 3

    # Missing market data paths degrade factually and still audit failures.
    assert svc.risk_intel(object()) is None


def test_service_chat_risk_loaders_forward_and_news_tool_consumes():
    svc = build_service()
    eng, md = _engine_and_md()
    svc._risk_engines[id(md)] = (md, eng)
    judge = Judge(
        model_spec="test",
        chat_model_override=TestModel(
            custom_output_text="Risk reply.", call_tools=["get_market_weather"]
        ),
    )
    svc.chat_session = ChatSession(judge)
    out = svc.chat(
        "Check market weather.",
        symbol="SOLUSDT",
        interval="4h",
        market_data=md,
    )
    assert out["reply"] == "Risk reply."
    assert out["context_bytes"] < 4096
    chat_audit = svc.ledger.list_audit(20)
    assert any(r["event"] == "chat" for r in chat_audit)

    # Copilot check_news_trigger consumes the cooldown (unlike the read-only GET).
    judge2 = Judge(
        model_spec="test",
        chat_model_override=TestModel(
            custom_output_text="Woke.", call_tools=["check_news_trigger"]
        ),
    )
    svc.chat_session = ChatSession(judge2)
    out2 = svc.chat("Any fresh news trigger?", market_data=md)
    assert out2["reply"] == "Woke."
    assert "SOL" in eng._last_trigger


# ------------------------------------------------------------------- API

def _api_setup():
    svc = build_service()
    client = FakeRiskClient()
    md = MarketData(client)
    engine = RiskIntel(md, now_fn=lambda: NOW_S)
    svc._risk_engines[id(md)] = (md, engine)
    app = create_app(svc, api_key=API_KEY, market_data=md)
    return svc, md, engine, client, app


def test_api_risk_routes_require_auth_and_validate():
    svc, md, engine, client, app = _api_setup()
    with TestClient(app) as c:
        for method, path, body in (
            ("get", "/api/risk/weather", None),
            ("get", "/api/risk/news-trigger", None),
            ("post", "/api/risk/xray", {"positions_usd": {"BTC": 1000}}),
        ):
            r = getattr(c, method)(path, **({"json": body} if body is not None else {}))
            assert r.status_code == 401
            r2 = getattr(c, method)(
                path,
                headers=auth_headers("wrong-key"),
                **({"json": body} if body is not None else {}),
            )
            assert r2.status_code == 401

        # X-Ray body validation (422) happens before any market data call.
        bad_bodies = [
            {},
            {"positions_usd": {}},
            {"positions_usd": {"BTC": 0}},
            {"positions_usd": {"BTCUSDC": 100}},
            {"positions_usd": {"USDC": 100}},
            {"positions_usd": {"BTC": "100"}},
            {"positions_usd": {"BTC": True}},
            {"positions_usd": {f"C{i}": 1 for i in range(31)}},
            {"positions_usd": {"BTC": 100}, "equity_usd": 0},
            {"positions_usd": {"BTC": 100}, "daily_dd_limit_pct": 101},
            {"positions_usd": {"BTC": 100}, "unknown": 1},
        ]
        for body in bad_bodies:
            r = c.post("/api/risk/xray", json=body, headers=auth_headers())
            assert r.status_code == 422, (body, r.text)
        # Query validation on the preview route.
        assert c.get(
            "/api/risk/news-trigger?min_abs_z=25", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/risk/news-trigger?min_vol_z=-25", headers=auth_headers()
        ).status_code == 422
        assert svc.ledger.list_audit(10) == []


def test_api_risk_routes_full_flow_cache_audit_and_cooldown():
    svc, md, engine, client, app = _api_setup()
    with TestClient(app) as c:
        # Weather route: cached across calls and audited each time.
        r1 = c.get("/api/risk/weather", headers=auth_headers())
        assert r1.status_code == 200, r1.text
        w = r1.json()
        json.dumps(w, allow_nan=False)
        assert w["core_n"] == len(SYMBOLS)
        assert w["catalyst_watch"][0]["coin"] == "SOL"
        calls_after_first = len(client.calls)
        r2 = c.get("/api/risk/weather", headers=auth_headers())
        assert r2.status_code == 200 and r2.json() == w
        assert len(client.calls) == calls_after_first  # engine cache hit
        weather_audits = [
            r for r in svc.ledger.list_audit(50) if r["event"] == "risk_weather"
        ]
        assert len(weather_audits) == 2

        # Same engine/cache is reused by the orchestrator/copilot helpers.
        assert svc.risk_intel(md) is engine
        assert svc.risk_intel(md).get_market_weather() == w
        assert len(client.calls) == calls_after_first

        # News preview route never consumes the 24h cooldown.
        p1 = c.get("/api/risk/news-trigger", headers=auth_headers())
        assert p1.status_code == 200, p1.text
        assert p1.json()["wake_llm"] is True
        p2 = c.get("/api/risk/news-trigger", headers=auth_headers())
        assert p2.status_code == 200 and p2.json()["wake_llm"] is True
        assert engine._last_trigger == {}
        preview_audits = [
            r
            for r in svc.ledger.list_audit(50)
            if r["event"] == "risk_news_trigger"
        ]
        assert len(preview_audits) == 2
        assert all(
            json.loads(r["payload_json"])["consume"] is False for r in preview_audits
        )

        # The copilot-facing path consumes; subsequent GET previews now sleep.
        consumed = svc.market_news_trigger(consume=True, market_data=md)
        assert consumed["wake_llm"] is True
        p3 = c.get("/api/risk/news-trigger", headers=auth_headers())
        assert p3.status_code == 200 and p3.json()["wake_llm"] is False

        # X-Ray POST routes through the same shared engine and returns {result, text}.
        x = c.post(
            "/api/risk/xray",
            json={
                "positions_usd": {"btc": 5000, "ETH": 3000, "SOL": -2000},
                "equity_usd": 10000,
                "daily_dd_limit_pct": 5,
            },
            headers=auth_headers(),
        )
        assert x.status_code == 200, x.text
        body = x.json()
        json.dumps(body, allow_nan=False)
        assert "Portfolio X-Ray" in body["text"]
        res = body["result"]
        assert res["n_coins"] == 3
        assert res["method"].startswith("shrink(")
        assert res["gross"] == pytest.approx(10000, abs=1)
        assert res["weather"] == {
            "regime": w["regime"],
            "ar3_pct6m": w["ar3_pct6m"],
        }
        assert res["hedge"]["usd"] > 0
        assert res["margin"]["equity"] == 10000
        x_audit = next(
            r for r in svc.ledger.list_audit(50) if r["event"] == "risk_xray"
        )
        x_payload = json.loads(x_audit["payload_json"])
        assert x_payload["ok"] is True and x_payload["n_coins"] == 3

        assert svc.ledger.verify_audit_chain() is True

        # UI shell still served with the Risk Intel markers.
        page = c.get("/")
        assert page.status_code == 200
        html = page.text
        assert 'id="riskBar"' in html and "Market Weather" in html


def test_api_risk_routes_503_without_market_data_and_502_on_failure():
    # FakeMarketClient in build_service has no request() -> create_app builds no MarketData.
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        for path in ("/api/risk/weather", "/api/risk/news-trigger"):
            r = c.get(path, headers=auth_headers())
            assert r.status_code == 503, r.text
            assert r.json()["detail"] == "market_data_unavailable"
        r = c.post(
            "/api/risk/xray",
            json={"positions_usd": {"BTC": 1000}},
            headers=auth_headers(),
        )
        assert r.status_code == 503
        assert r.json()["detail"] == "market_data_unavailable"

    class FailingClient:
        def request(self, path, params=None):
            raise RuntimeError("upstream down")

    class FailingMD:
        client = FailingClient()

        def klines(self, *a, **k):
            raise RuntimeError("upstream down")

    svc2 = build_service()
    engine = RiskIntel(FailingMD(), now_fn=lambda: NOW_S)
    md2 = FailingMD()
    engine.md = md2
    svc2._risk_engines[id(md2)] = (md2, engine)
    app2 = create_app(svc2, api_key=API_KEY, market_data=md2)
    with TestClient(app2) as c:
        r = c.get("/api/risk/weather", headers=auth_headers())
        assert r.status_code == 502
        assert r.json()["detail"] == "risk_intel_failed"
        r2 = c.get("/api/risk/news-trigger", headers=auth_headers())
        assert r2.status_code == 502
        assert r2.json()["detail"] == "risk_intel_failed"
        r3 = c.post(
            "/api/risk/xray",
            json={"positions_usd": {"BTC": 1000}},
            headers=auth_headers(),
        )
        assert r3.status_code == 502
        assert r3.json()["detail"] == "market_data_failed"
        events = {r["event"] for r in svc2.ledger.list_audit(50)}
        assert {"risk_weather_failed", "risk_news_trigger_failed"} <= events
