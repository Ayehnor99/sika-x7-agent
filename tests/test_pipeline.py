from pydantic_ai.models.test import TestModel

from sika_x7_agent.autonomy.ladder import AutonomyController
from sika_x7_agent.clients.exchange import PaperExchange
from sika_x7_agent.config import AppSettings, Limits, StrategyParams
from sika_x7_agent.execute.executor import Executor
from sika_x7_agent.judge.agent import Judge
from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.orchestrator import AgentService
from sika_x7_agent.perception.service import PerceptionService
from tests.helpers import NOW_MS, FakeMarketClient, generate_market

ENTER = {
    "action": "ENTER_LONG",
    "confidence": 0.82,
    "evidence": ["residual_z", "beta"],
    "reason": "Negative residual z in BULL.",
}
SKIP = {
    "action": "SKIP",
    "confidence": 0.5,
    "evidence": ["residual_z"],
    "reason": "Not enough edge.",
}


def build_pipeline(*, level: int = 2, verdict: dict | None = None):
    settings = AppSettings(
        db_path=":memory:",
        execution_mode="paper",
        judge_model="test",
        limits=Limits(),
        strategy=StrategyParams(),
    )
    ledger = Ledger(":memory:")
    if level:
        ledger.set_autonomy_level(level)
    client = FakeMarketClient(generate_market(now_ms=NOW_MS))
    perception = PerceptionService(client, strategy=settings.strategy, symbol_limit=10)
    judge = Judge(
        model_spec="test",
        model_override=TestModel(custom_output_args=verdict or ENTER, call_tools=[]),
        chat_model_override=TestModel(custom_output_text="Pipeline chat reply.", call_tools=[]),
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
    svc = AgentService(
        settings=settings,
        ledger=ledger,
        perception=perception,
        judge=judge,
        executor=executor,
        autonomy=autonomy,
    )
    return svc, client


def test_full_cycle_opens_ands_then_monitors_to_exit():
    svc, client = build_pipeline(level=2)
    out = svc.run_cycle(now_ms=NOW_MS, auto_execute=True)
    assert out["scan"]["regime"] == "BULL"
    opened = [d for d in out["decisions"] if d["status"] == "OPEN"]
    assert len(opened) >= 1
    positions = svc.ledger.get_open_positions()
    assert len(positions) == len(opened)
    assert svc.ledger.verify_audit_chain() and svc.ledger.verify_decision_chain()

    victim = positions[0]
    # Move the live quote below the stop and refresh quotes.
    for b in client.markets[victim.symbol]:
        if b["ts"] == client.markets[victim.symbol][-1]["ts"]:
            b["c"] = victim.stop_px * 0.99
    svc.perception.refresh_quotes(now_ms=NOW_MS + 1000)
    closed = svc.monitor_positions(now_ms=NOW_MS + 1000)
    assert any(c["position_id"] == victim.id for c in closed)
    stat = svc.ledger.get_pattern_stat(victim.fingerprint)
    assert stat is not None and stat.n >= 1
    assert svc.ledger.get_position(victim.id).status == "CLOSED"

    # Kill switch flattens anything still open.
    kill = svc.kill("test", now_ms=NOW_MS + 2000)
    assert kill["killed"] is True
    assert svc.ledger.get_open_positions() == []


def test_level0_observes_and_level1_requires_approval():
    svc0, _ = build_pipeline(level=0)
    out0 = svc0.run_cycle(now_ms=NOW_MS, auto_execute=True)
    assert out0["decisions"] and all(d["status"] == "OBSERVED" for d in out0["decisions"])
    assert svc0.ledger.get_open_positions() == []

    svc1, _ = build_pipeline(level=1)
    out1 = svc1.run_cycle(now_ms=NOW_MS, auto_execute=True)
    pending = [d for d in out1["decisions"] if d["status"] == "PENDING_APPROVAL"]
    assert pending
    res = svc1.approve_decision(pending[0]["decision_id"], now_ms=NOW_MS + 1000)
    assert res["status"] == "OPEN"
    assert svc1.ledger.get_decision(pending[0]["decision_id"])["status"] == "EXECUTED"
    assert len(svc1.ledger.get_open_positions()) == 1
    # Approving a non-pending decision is refused.
    assert svc1.approve_decision(pending[0]["decision_id"], now_ms=NOW_MS + 2000)["status"] == "NOT_PENDING"


def test_skip_records_counterfactual_and_no_position():
    svc, _ = build_pipeline(level=2, verdict=SKIP)
    out = svc.run_cycle(now_ms=NOW_MS, auto_execute=True)
    assert out["decisions"] and all(d["status"] == "SKIPPED" for d in out["decisions"])
    assert all("skip_id" in d for d in out["decisions"])
    assert svc.ledger.unevaluated_skips(older_than_ms=NOW_MS) 
    assert svc.ledger.get_open_positions() == []


def test_promotion_l3_demotes_on_model_switch():
    svc, _ = build_pipeline(level=2)
    from sika_x7_agent.autonomy.ladder import PromotionMetrics

    m = PromotionMetrics(
        paper_trades=60, samples=35, edge_lcb=0.1, testnet_signed_off=True,
        separate_trade_key=True,
    )
    ok, reasons = svc.autonomy.promote(3, m, confirmed=True)
    assert ok, reasons
    assert svc.autonomy.level == 3
    res = svc.switch_model("openrouter:openai/gpt-4o-mini")
    assert res["changed"] is True
    assert svc.autonomy.level == 2
    assert svc.ledger.verify_audit_chain()
