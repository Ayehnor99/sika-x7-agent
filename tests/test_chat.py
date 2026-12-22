"""Tests for the read-only LLM trading copilot endpoints."""
from __future__ import annotations

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from tests.test_api import API_KEY, auth_headers, build_service


def test_chat_auth_validation_history_and_no_orders():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.post("/api/chat", json={"message": "hello"}).status_code == 401
        assert c.get("/api/chat/history").status_code == 401
        assert c.post("/api/chat/clear").status_code == 401

        # Populate perception state with the synthetic BULL market.
        assert c.post("/api/terminal/scan", headers=auth_headers()).status_code == 200
        hist = c.get("/api/chat/history", headers=auth_headers())
        assert hist.status_code == 200
        assert hist.json()["messages"] == []
        assert hist.json()["model"] == "test"

        # Strict schema: no risk/model/order override fields accepted.
        assert c.post(
            "/api/chat",
            json={"message": "hello", "auto_execute": True},
            headers=auth_headers(),
        ).status_code == 422
        assert c.post(
            "/api/chat",
            json={"message": "   "},
            headers=auth_headers(),
        ).status_code == 422
        assert c.post(
            "/api/chat",
            json={"message": "x" * 1201},
            headers=auth_headers(),
        ).status_code == 422

        r = c.post(
            "/api/chat",
            json={"message": "Explain SOLUSDT setup", "symbol": "SOLUSDT"},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["reply"] == "SIKA chat reply."
        assert body["model"] == "test"
        assert body["symbol"] == "SOLUSDT"
        assert body["chart_symbol"] == "SOLUSDT"
        assert body["context_bytes"] < 4096
        assert body["input_tokens"] > 0 and body["output_tokens"] > 0

        hist = c.get("/api/chat/history", headers=auth_headers()).json()
        assert [m["role"] for m in hist["messages"]] == ["user", "assistant"]
        assert hist["messages"][0]["text"] == "Explain SOLUSDT setup"
        assert hist["messages"][1]["model"] == "test"

        # Copilot is read-only: no positions created, kill switch untouched.
        assert c.get("/api/positions", headers=auth_headers()).json()["open"] == []
        assert c.get("/api/status", headers=auth_headers()).json()["killed"] is False
        assert c.get("/api/audit/verify", headers=auth_headers()).json()["audit_chain_ok"] is True

        cleared = c.post("/api/chat/clear", headers=auth_headers())
        assert cleared.status_code == 200 and cleared.json()["cleared"] is True
        assert c.get("/api/chat/history", headers=auth_headers()).json()["messages"] == []


def test_chat_falls_back_to_top_candidate_when_symbol_has_no_digest():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.post("/api/terminal/scan", headers=auth_headers()).status_code == 200
        # BTCUSDT has no alt feature digest; PEPEUSDT is not in the scan universe.
        for sym in ("BTCUSDT", "PEPEUSDT"):
            r = c.post(
                "/api/chat",
                json={"message": "What is the top candidate?", "symbol": sym},
                headers=auth_headers(),
            )
            assert r.status_code == 200, r.text
            assert r.json()["chart_symbol"] == sym
            assert r.json()["symbol"] in ("SOLUSDT", "DOGEUSDT")
            assert r.json()["reply"] == "SIKA chat reply."
        hist = c.get("/api/chat/history", headers=auth_headers()).json()["messages"]
        # History keeps chart symbol (UI selection) separate from digest symbol.
        assert [m["chart_symbol"] for m in hist] == ["BTCUSDT", "BTCUSDT", "PEPEUSDT", "PEPEUSDT"]
        assert hist[0]["symbol"] in ("SOLUSDT", "DOGEUSDT")
        assert hist[2]["symbol"] in ("SOLUSDT", "DOGEUSDT")
        assert hist[3]["symbol"] == hist[2]["symbol"]


def test_chat_missing_llm_key_returns_503_without_leaking(monkeypatch):
    svc = build_service()
    svc.judge.model_override = None
    svc.judge.chat_model_override = None
    svc.judge.set_model("openrouter:deepseek/deepseek-v4.1-flash-1214")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post("/api/chat", json={"message": "hello"}, headers=auth_headers())
        assert r.status_code == 503
        assert r.json()["detail"] == "llm_unavailable"
        assert "OPENROUTER_API_KEY" not in r.text


def test_chat_degrades_when_chart_digest_is_invalid(monkeypatch):
    svc = build_service()

    def invalid_digest(symbol, *, memory_edge=None):
        raise ValueError("stop_dist_pct must be within (0, 50]")

    monkeypatch.setattr(svc.perception, "digest_for", invalid_digest)
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post(
            "/api/chat",
            json={
                "message": "What is on my chart?",
                "symbol": "JELLYJELLYUSDT",
                "interval": "15m",
            },
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        assert r.json()["reply"] == "SIKA chat reply."
        assert r.json()["chart_symbol"] == "JELLYJELLYUSDT"


def test_chat_auto_scans_cold_radar_and_records_chart_symbol():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        # No prior /api/terminal/scan: the first chat loads the 4H radar itself.
        assert svc.perception.state()["last_scan_ms"] is None
        r = c.post(
            "/api/chat",
            json={"message": "What is on my chart?", "symbol": "ARKUSDT"},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["chart_symbol"] == "ARKUSDT"
        assert body["reply"] == "SIKA chat reply."
        state = c.get("/api/terminal/state", headers=auth_headers()).json()
        assert state["btc"]["regime"] == "BULL"
        assert state["btc"]["range_pos_7d"] is not None
        assert state["btc"]["range_7d_pct"] is not None
        hist = c.get("/api/chat/history", headers=auth_headers()).json()
        assert hist["messages"][0]["chart_symbol"] == "ARKUSDT"
        assert hist["messages"][1]["chart_symbol"] == "ARKUSDT"


def test_llm_identity_prompts_use_btc_lord_not_sika():
    from sika_x7_agent.judge.agent import (
        CHAT_INSTRUCTIONS,
        JUDGE_INSTRUCTIONS,
        LEAN_CHAT_INSTRUCTIONS,
        VOICE_INSTRUCTIONS,
        WHY_INSTRUCTIONS,
    )
    from sika_x7_agent.voice import GEMINI_DEFAULT_VOCABULARY

    for prompt in (
        JUDGE_INSTRUCTIONS,
        VOICE_INSTRUCTIONS,
        CHAT_INSTRUCTIONS,
        LEAN_CHAT_INSTRUCTIONS,
        WHY_INSTRUCTIONS,
    ):
        assert "You are btc_lord" in prompt
        assert "the Trading Brodaman for sika_x7 Quantx" in prompt
        assert "You are SIKA" not in prompt
        assert "Your name is btc_lord" in prompt or "btc_lord" in prompt
    assert "btc_lord" in GEMINI_DEFAULT_VOCABULARY
    assert "SIKA" not in GEMINI_DEFAULT_VOCABULARY
