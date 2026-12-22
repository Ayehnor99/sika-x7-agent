import time

from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import create_app
from sika_x7_agent.autonomy.ladder import AutonomyController
from sika_x7_agent.clients.exchange import PaperExchange
from sika_x7_agent.config import AppSettings, Limits, StrategyParams
from sika_x7_agent.execute.executor import Executor
from sika_x7_agent.judge.agent import Judge
from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.orchestrator import AgentService
from sika_x7_agent.perception.service import PerceptionService
from tests.helpers import FakeMarketClient, generate_market

API_KEY = "test-api-key"
VERDICT = {
    "action": "ENTER_LONG",
    "confidence": 0.82,
    "evidence": ["residual_z", "beta"],
    "reason": "Negative residual z in BULL.",
}


def build_service(*, rate_limit: int = 120, chat_reply: str = "SIKA chat reply.") -> AgentService:
    now = int(time.time() * 1000)
    settings = AppSettings(
        db_path=":memory:",
        execution_mode="paper",
        judge_model="test",
        limits=Limits(),
        strategy=StrategyParams(),
        rate_limit_per_min=rate_limit,
    )
    ledger = Ledger(":memory:")
    perception = PerceptionService(
        FakeMarketClient(generate_market(now_ms=now)), strategy=settings.strategy
    )
    judge = Judge(
        model_spec="test",
        model_override=TestModel(custom_output_args=VERDICT, call_tools=[]),
        chat_model_override=TestModel(custom_output_text=chat_reply, call_tools=[]),
    )
    autonomy = AutonomyController(ledger)
    executor = Executor(
        ledger=ledger,
        exchange=PaperExchange(),
        limits=settings.limits,
        strategy=settings.strategy,
        starting_equity=10_000.0,
        autonomy=autonomy,
    )
    return AgentService(
        settings=settings,
        ledger=ledger,
        perception=perception,
        judge=judge,
        executor=executor,
        autonomy=autonomy,
    )


def auth_headers(key: str = API_KEY) -> dict[str, str]:
    return {"X-API-Key": key}


def test_auth_and_health():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/api/status").status_code == 401
        assert c.get("/api/status", headers=auth_headers("wrong")).status_code == 401
        r = c.get("/api/status", headers=auth_headers())
        assert r.status_code == 200
        body = r.json()
        assert body["mode"] == "paper"
        assert body["audit_chain_ok"] and body["decision_chain_ok"]
        # Docs and open proxy endpoints are absent.
        assert c.get("/docs").status_code == 404
        assert c.get("/api/fapi/v1/klines").status_code == 404


def test_cycle_scan_judge_and_kill():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, trade_control_key=API_KEY)
    with TestClient(app) as c:
        r = c.post("/api/cycle", json={"auto_execute": False}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["scan"]["regime"] == "BULL"
        assert len(body["decisions"]) >= 1
        assert all(d["status"] == "OBSERVED" for d in body["decisions"])
        assert c.get("/api/positions", headers=auth_headers()).json()["open"] == []

        # Promotion is admin-gated and evidence is server-derived. For the
        # cycle test, set the paper-autonomy level directly.
        bad = c.post(
            "/api/autonomy/promote",
            json={"to_level": 2, "confirmed": False, "metrics": {}},
            headers=auth_headers(),
        )
        assert bad.status_code in (401, 403)
        svc.autonomy.level = 2
        svc.ledger.set_autonomy_level(2, {"test": "direct-setup"})

        r2 = c.post("/api/cycle", json={"auto_execute": True}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert r2.status_code == 200, r2.text
        opened = [d for d in r2.json()["decisions"] if d["status"] == "OPEN"]
        assert opened
        positions = c.get("/api/positions", headers=auth_headers()).json()["open"]
        assert len(positions) == len(opened)

        kill = c.post("/api/kill", json={"reason": "test kill"}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert kill.status_code == 200 and kill.json()["killed"] is True
        assert len(kill.json()["closed"]) == len(positions)
        assert c.get("/api/positions", headers=auth_headers()).json()["open"] == []
        assert c.get("/api/status", headers=auth_headers()).json()["killed"] is True
        audit = c.get("/api/audit/verify", headers=auth_headers()).json()
        assert audit["audit_chain_ok"]


def test_judge_unknown_symbol_and_model_switch_validation():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        c.post("/api/scan", headers=auth_headers())
        r = c.post("/api/judge", json={"symbol": "PEPEUSDT"}, headers=auth_headers())
        assert r.status_code == 404
        bad = c.post("/api/llm", json={"spec": "not a valid spec!"}, headers=auth_headers())
        assert bad.status_code == 422
        ok = c.post(
            "/api/llm", json={"spec": "openrouter:openai/gpt-4o-mini"}, headers=auth_headers()
        )
        assert ok.status_code == 200 and ok.json()["changed"] is True
        assert ok.json()["model"] == "openrouter:openai/gpt-4o-mini"
        # Bare OpenRouter slug is normalized to the provider:model spec.
        bare = c.post(
            "/api/llm",
            json={"spec": "deepseek/deepseek-v4.1-flash-1214"},
            headers=auth_headers(),
        )
        assert bare.status_code == 200
        assert bare.json()["model"] == "openrouter:deepseek/deepseek-v4.1-flash-1214"
        assert bare.json()["model_slug"] == "deepseek/deepseek-v4.1-flash-1214"


def test_rate_limit_returns_429():
    svc = build_service(rate_limit=2)
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200  # static health is exempt
        assert c.get("/api/status").status_code == 401
        assert c.get("/api/status").status_code == 401
        r = c.get("/api/status")
        assert r.status_code == 429 and r.headers.get("retry-after") == "60"

        # A control-plane admin key is mandatory for autonomy changes.
        denied = c.post(
            "/api/autonomy/promote",
            json={"to_level": 2, "confirmed": True, "metrics": {"paper_trades": 999}},
            headers=auth_headers(),
        )
        assert denied.status_code in (401, 403)


def test_security_headers_admin_gate_and_server_derived_promotion_evidence():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, admin_api_key="admin-test-key")
    with TestClient(app) as c:
        shell = c.get("/")
        assert shell.status_code == 200
        csp = shell.headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp and "script-src 'self' 'sha256-" in csp
        assert "frame-ancestors 'none'" in csp
        assert shell.headers.get("x-frame-options") == "DENY"
        assert shell.headers.get("x-content-type-options") == "nosniff"
        assert shell.headers.get("referrer-policy") == "no-referrer"
        assert "fonts.googleapis.com" not in shell.text

        # Promotion requires the separate admin credential and ignores caller metrics.
        no_admin = c.post(
            "/api/autonomy/promote",
            json={"to_level": 2, "confirmed": True, "metrics": {"paper_trades": 9999}},
            headers=auth_headers(),
        )
        assert no_admin.status_code == 401

        first = c.post(
            "/api/autonomy/promote",
            json={"to_level": 1, "confirmed": True},
            headers={**auth_headers(), "X-Admin-Key": "admin-test-key"},
        )
        assert first.status_code == 200 and first.json()["ok"] is True

        forged = c.post(
            "/api/autonomy/promote",
            json={
                "to_level": 2,
                "confirmed": True,
                "metrics": {
                    "paper_trades": 9999,
                    "samples": 9999,
                    "edge_lcb": 9.0,
                    "testnet_signed_off": True,
                    "separate_trade_key": True,
                },
            },
            headers={**auth_headers(), "X-Admin-Key": "admin-test-key"},
        )
        assert forged.status_code == 200
        body = forged.json()
        assert body["ok"] is False
        assert body["evidence"]["paper_trades"] == 0
        assert body["evidence"]["samples"] == 0

        live = c.post(
            "/api/autonomy/promote",
            json={"to_level": 3, "confirmed": True},
            headers={**auth_headers(), "X-Admin-Key": "admin-test-key"},
        )
        assert live.status_code == 409  # one level at a time / live mode not enabled


def test_json_body_limit_rejects_oversized_content_length():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post(
            "/api/chat",
            content=b"{}",
            headers={**auth_headers(), "Content-Type": "application/json", "Content-Length": "9999999"},
        )
        assert r.status_code == 413
