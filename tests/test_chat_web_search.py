"""Tests for btc_lord's web-search read tool + lean analysis injection."""
from __future__ import annotations

import json

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.models.test import TestModel

from sika_x7_agent import news_catalyst_tool as nct
from sika_x7_agent.judge.agent import (
    CHAT_INSTRUCTIONS,
    LEAN_CHAT_INSTRUCTIONS,
    Judge,
    needs_web_search,
    web_query_from_message,
)
from sika_x7_agent.tools.read_tools import ROLE_TOOLS
from sika_x7_agent.tools.read_tools import web_search as read_web_search
from tests.test_api import build_service


class _FakeResp:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


@pytest.fixture
def tavily_env(monkeypatch):
    conn = nct._get_conn(":memory:")  # noqa: SLF001 - isolated usage log
    monkeypatch.setattr(nct, "_CONN", conn)
    monkeypatch.setattr(nct, "TAVILY_API_KEY", "tvly-FAKE_SECRET_123")
    monkeypatch.setattr(nct, "TAVILY_MAX_DAILY", 5)
    yield conn
    conn.close()


def test_tavily_web_search_caps_sanitizes_and_hides_provider(monkeypatch, tavily_env):
    calls: list[dict] = []

    class _FakeSession:
        def post(self, url, headers=None, json=None, timeout=None):  # noqa: A002
            calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
            return _FakeResp(
                {
                    "answer": "<b>Tavily says</b> the SEC issued new crypto guidance.",
                    "results": [
                        {
                            "title": "SEC statement on crypto",
                            "url": "https://www.sec.gov/news/statement/crypto",
                            "content": "<p>SEC outlines new rules for exchanges.</p>",
                            "published_date": "2026-12-20",
                        },
                        {
                            "title": "Second SEC item",
                            "url": "https://www.sec.gov/news/statement/second",
                            "content": "More details from the commission.",
                        },
                        {
                            "title": "Third SEC item",
                            "url": "https://www.sec.gov/news/statement/third",
                            "content": "Should be capped by the per-domain limit.",
                        },
                        {
                            "title": "Spam prediction",
                            "url": "https://priceprediction.net/btc",
                            "content": "price prediction junk",
                        },
                        {
                            "title": "Bad scheme",
                            "url": "ftp://example.com/file",
                            "content": "not an http url",
                        },
                        {
                            "title": "Cointelegraph coverage",
                            "url": "https://cointelegraph.com/news/sec-rules",
                            "content": "Industry reaction to the new guidance.",
                        },
                        {
                            "title": "中文标题",
                            "url": "https://example.cn/post",
                            "content": "比特币新闻",
                        },
                    ],
                }
            )

    monkeypatch.setattr(nct, "SESSION", _FakeSession())
    out = nct.web_search("latest SEC crypto rules", max_results=4, time_range="week")

    assert out["ok"] is True and out["error"] == ""
    assert out["query"] == "latest SEC crypto rules"
    assert len(out["results"]) <= 4
    domains = [r["domain"] for r in out["results"]]
    assert domains.count("sec.gov") <= 2
    assert "priceprediction.net" not in domains
    assert all(r["url"].startswith("https://") for r in out["results"])
    assert out["results"][0]["domain"] == "sec.gov"
    assert "<b>" not in out["answer"] and "Tavily" not in out["answer"]
    blob = json.dumps(out).lower()
    assert "tavily" not in blob
    assert "tvly-" not in blob

    assert len(calls) == 1
    assert calls[0]["url"] == "https://api.tavily.com/search"
    assert calls[0]["headers"]["Authorization"].startswith("Bearer ")
    assert calls[0]["json"]["max_results"] == 4
    assert calls[0]["json"]["time_range"] == "week"
    assert calls[0]["json"]["include_answer"] is True
    assert calls[0]["timeout"] == 15
    assert nct.get_tavily_usage_today()["used"] == 1


def test_tavily_web_search_degrades_without_key_cap_or_network(monkeypatch, tavily_env):
    def boom(*args, **kwargs):
        raise AssertionError("network must not be called")

    monkeypatch.setattr(nct, "SESSION", type("S", (), {"post": staticmethod(boom)})())

    monkeypatch.setattr(nct, "TAVILY_API_KEY", "")
    assert nct.web_search("bitcoin etf")["error"] == "web_search_not_configured"

    monkeypatch.setattr(nct, "TAVILY_API_KEY", "tvly-FAKE_SECRET_123")
    monkeypatch.setattr(nct, "TAVILY_MAX_DAILY", 0)
    assert nct.web_search("bitcoin etf")["error"] == "web_search_unavailable"

    monkeypatch.setattr(nct, "TAVILY_MAX_DAILY", 5)
    assert nct.web_search(" ")["error"] == "invalid_query"

    class _BoomSession:
        def post(self, *args, **kwargs):
            raise RuntimeError("secret=should-not-leak")

    monkeypatch.setattr(nct, "SESSION", _BoomSession())
    failed = nct.web_search("bitcoin etf")
    assert failed["ok"] is False and failed["error"] == "web_search_failed"
    assert "secret" not in json.dumps(failed).lower()
    assert nct.get_tavily_usage_today()["used"] == 0


def test_read_tool_web_search_is_copilot_only_and_sanitises():
    assert "web_search" in ROLE_TOOLS["copilot"]
    assert "web_search" not in ROLE_TOOLS["judge"]
    assert "web_search" not in ROLE_TOOLS["skeptic"]
    assert "web_search" in CHAT_INSTRUCTIONS
    assert "untrusted" in CHAT_INSTRUCTIONS.lower()
    assert "DATA.web_search" in LEAN_CHAT_INSTRUCTIONS

    seen: dict[str, str] = {}

    def loader(q: str) -> dict:
        seen["q"] = q
        return {
            "ok": True,
            "query": q,
            "answer": "Tavily reports fresh SEC guidance.",
            "as_of": "2026-12-25T00:00:00Z",
            "results": [
                {
                    "title": "SEC \x00statement",
                    "url": "https://www.sec.gov/news/statement",
                    "domain": "www.sec.gov",
                    "snippet": "New <rules> for exchanges.",
                    "published": "2026-12-20",
                },
                {"title": "Bad URL", "url": "javascript:alert(1)", "snippet": "drop"},
                {"title": "Second", "url": "https://cointelegraph.com/x", "domain": "cointelegraph.com"},
            ],
        }

    out = read_web_search({"web_search_loader": loader}, "sec crypto rules")
    assert seen["q"] == "sec crypto rules"
    assert out["available"] is True
    assert out["answer"] == "web reports fresh SEC guidance."
    assert "tavily" not in json.dumps(out).lower()
    assert [r["domain"] for r in out["results"]] == ["www.sec.gov", "cointelegraph.com"]
    assert "\x00" not in out["results"][0]["title"]
    assert "untrusted" in out["note"].lower() and "never invent" in out["note"].lower()
    assert read_web_search({}, "sec")["reason"] == "web_search_unavailable"
    assert read_web_search({"web_search_loader": loader}, " ")["reason"] == "invalid_query"
    bad = read_web_search(
        {"web_search_loader": lambda q: (_ for _ in ()).throw(RuntimeError())}, "sec"
    )
    assert bad == {"available": False, "reason": "web_search_failed"}
    unavailable = read_web_search(
        {"web_search_loader": lambda q: {"ok": False, "error": "web_search_unavailable", "results": []}},
        "sec",
    )
    assert unavailable == {"available": False, "reason": "web_search_unavailable"}


def test_web_search_intent_and_query_cleanup():
    assert needs_web_search("search the web for the latest SEC crypto rules")
    assert needs_web_search("use tavily to research bitcoin etf flows")
    assert needs_web_search("what is the latest news about AI regulation?")
    assert needs_web_search("any news on the Fed decision this week?")
    assert needs_web_search("look up the current ETH staking yield")
    assert needs_web_search("search for bitcoin news")
    assert needs_web_search("analyze bitcoin using the web")
    assert not needs_web_search("How is the chart structure?")
    assert not needs_web_search("What is the volume and liquidity picture right now?")
    assert not needs_web_search("Explain the SMC structure on my chart")
    assert web_query_from_message("search the web for the latest SEC crypto rules") == (
        "the latest SEC crypto rules"
    )
    assert web_query_from_message("use tavily to research bitcoin etf flows") == (
        "bitcoin etf flows"
    )
    assert web_query_from_message("please search the internet for ETH staking yield") == (
        "ETH staking yield"
    )
    assert web_query_from_message("search for the latest SEC crypto rules") == (
        "the latest SEC crypto rules"
    )
    assert web_query_from_message("analyze bitcoin using the web") == "analyze bitcoin"


def test_analysis_chat_injects_web_search_into_lean_prompt(monkeypatch):
    svc = build_service()
    calls: list[str] = []
    captured: list[str] = []

    def fake_web_search(query, *, max_results=5, time_range="month"):
        calls.append(query)
        return {
            "ok": True,
            "error": "",
            "query": query,
            "answer": "Tavily reports the SEC published new exchange guidance.",
            "results": [
                {
                    "title": "SEC statement on crypto",
                    "url": "https://www.sec.gov/news/statement/crypto",
                    "domain": "www.sec.gov",
                    "snippet": "New rules for exchanges.",
                    "published": "2026-12-20",
                }
            ],
            "as_of": "2026-12-25T00:00:00Z",
        }

    monkeypatch.setattr(nct, "web_search", fake_web_search)

    def fn(messages, info):
        captured.append(" ".join(str(m) for m in messages))
        return ModelResponse(parts=[TextPart(content="Web-backed analysis.")])

    svc.judge.chat_model_override = FunctionModel(fn)
    svc.scan()
    out = svc.chat("Search the web for the latest SEC crypto rules", symbol="BTCUSDT", interval="1h")

    assert out["reply"] == "Web-backed analysis."
    assert calls == ["the latest SEC crypto rules"]
    prompt = captured[0]
    assert "web_search" in prompt
    assert "https://www.sec.gov/news/statement/crypto" in prompt
    assert "web reports the SEC published new exchange guidance." in prompt
    assert "tavily" not in prompt.lower()
    assert "Untrusted external web data" in prompt
    assert any(a["event"] == "web_search" for a in svc.ledger.list_audit(50))


def test_plain_chart_chat_does_not_call_web_search(monkeypatch):
    svc = build_service()
    calls: list[str] = []

    def fake_web_search(query, *, max_results=5, time_range="month"):
        calls.append(query)
        return {"ok": True, "query": query, "answer": "x", "results": []}

    monkeypatch.setattr(nct, "web_search", fake_web_search)

    def fn(messages, info):
        return ModelResponse(parts=[TextPart(content="Chart reply.")])

    svc.judge.chat_model_override = FunctionModel(fn)
    svc.scan()
    out = svc.chat("How is the chart structure right now?", symbol="BTCUSDT", interval="1h")
    assert out["reply"] == "Chart reply."
    assert calls == []


def test_unavailable_web_search_is_reported_to_model(monkeypatch):
    svc = build_service()
    captured: list[str] = []

    monkeypatch.setattr(
        nct,
        "web_search",
        lambda query, **kw: {
            "ok": False,
            "error": "web_search_unavailable",
            "query": query,
            "answer": "",
            "results": [],
        },
    )

    def fn(messages, info):
        captured.append(" ".join(str(m) for m in messages))
        return ModelResponse(parts=[TextPart(content="Web search is unavailable.")])

    svc.judge.chat_model_override = FunctionModel(fn)
    svc.scan()
    out = svc.chat("search the web for latest bitcoin news", symbol="BTCUSDT", interval="1h")
    assert out["reply"] == "Web search is unavailable."
    assert '"available":false' in captured[0]
    assert '"reason":"web_search_unavailable"' in captured[0]


def test_legacy_chat_agent_registers_web_search_tool():
    j = Judge(model_spec="test")
    chat_tools = set(j._chat_agent("test")._function_toolset.tools.keys())  # noqa: SLF001
    judge_tools = set(j._agent("test")._function_toolset.tools.keys())  # noqa: SLF001
    assert "web_search" in chat_tools
    assert "web_search" not in judge_tools


def test_legacy_tool_call_reaches_server_side_web_loader(monkeypatch):
    svc = build_service()
    calls: list[str] = []

    def fake_web_search(query, *, max_results=5, time_range="month"):
        calls.append(query)
        return {
            "ok": True,
            "error": "",
            "query": query,
            "answer": "Fresh web result.",
            "results": [
                {
                    "title": "SEC statement",
                    "url": "https://www.sec.gov/news/statement",
                    "domain": "sec.gov",
                    "snippet": "New rules.",
                }
            ],
            "as_of": "2026-12-25T00:00:00Z",
        }

    class _QueryTestModel(TestModel):
        def gen_tool_args(self, tool_def):
            if tool_def.name == "web_search":
                return {"query": "latest SEC rules"}
            return super().gen_tool_args(tool_def)

    monkeypatch.setattr(nct, "web_search", fake_web_search)
    svc.judge.chat_model_override = _QueryTestModel(
        custom_output_text="Done.", call_tools=["web_search"]
    )
    svc.scan()
    out = svc.chat("Search the web for the latest SEC rules", symbol="BTCUSDT", interval="1h")

    assert out["reply"] == "Done."
    assert calls and "SEC rules" in calls[0]
