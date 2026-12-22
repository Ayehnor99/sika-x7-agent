from sika_x7_agent.autonomy.ladder import AutonomyController, PromotionMetrics
from sika_x7_agent.memory.ledger import Ledger


def good_metrics(**overrides) -> PromotionMetrics:
    data = {
        "paper_trades": 60,
        "samples": 35,
        "edge_lcb": 0.12,
        "max_drawdown_pct": 3.0,
        "recon_failures": 0,
        "data_stale": False,
        "testnet_signed_off": True,
        "separate_trade_key": True,
        "model_changed": False,
        "live_trades": 50,
        "live_days": 30,
    }
    data.update(overrides)
    return PromotionMetrics(**data)


def test_promotion_requires_confirmation_and_metrics():
    ledger = Ledger(":memory:")
    ctrl = AutonomyController(ledger)
    assert ctrl.level == 0 and ctrl.risk_scale == 0.0

    ok, reasons = ctrl.promote(2, good_metrics(), confirmed=False)
    assert not ok and "explicit_confirmation_required" in reasons
    assert ctrl.level == 0

    weak = good_metrics(paper_trades=10, samples=5, edge_lcb=-0.1, recon_failures=1, data_stale=True)
    ok, reasons = ctrl.promote(2, weak, confirmed=True)
    assert not ok
    assert {"paper_trades<50", "samples<30", "edge_lcb<=0", "reconciliation_failures", "stale_data"} <= set(reasons)

    ok, reasons = ctrl.promote(2, good_metrics(), confirmed=True)
    assert ok and ctrl.level == 2
    assert ctrl.can_auto_enter and not ctrl.live_enabled and not ctrl.requires_approval
    assert ledger.verify_audit_chain()


def test_l3_and_l4_gates():
    ledger = Ledger(":memory:")
    ctrl = AutonomyController(ledger)
    assert ctrl.promote(2, good_metrics(), confirmed=True)[0]
    assert ctrl.promote(3, good_metrics(testnet_signed_off=False), confirmed=True)[1] == ["testnet_not_signed_off"]
    ok, reasons = ctrl.promote(
        3, good_metrics(separate_trade_key=False), confirmed=True
    )
    assert not ok and "trade_key_not_separate" in reasons

    ok, _ = ctrl.promote(3, good_metrics(), confirmed=True)
    assert ok and ctrl.level == 3 and ctrl.live_enabled and ctrl.risk_scale == 0.25

    ok, reasons = ctrl.promote(4, good_metrics(live_trades=49, live_days=10), confirmed=True)
    assert not ok and {"live_trades<50", "live_days<30"} <= set(reasons)
    ok, _ = ctrl.promote(4, good_metrics(), confirmed=True)
    assert ok and ctrl.level == 4 and ctrl.risk_scale == 1.0


def test_model_change_demotes_live_to_shadow_and_demotion_persists():
    ledger = Ledger(":memory:")
    ctrl = AutonomyController(ledger)
    ctrl.promote(2, good_metrics(), confirmed=True)
    ctrl.promote(3, good_metrics(), confirmed=True)
    assert ctrl.level == 3
    ctrl.on_model_change("openrouter:openai/gpt-5-mini")
    assert ctrl.level == 2
    assert not ctrl.live_enabled

    assert ctrl.demote("drawdown") == 1
    assert ctrl.demote("again") == 0
    assert ctrl.demote("floor") == 0

    reloaded = AutonomyController(Ledger(":memory:"))  # separate DB sanity
    assert reloaded.level == 0

    ledger2 = Ledger(":memory:")
    c1 = AutonomyController(ledger2)
    c1.promote(2, good_metrics(), confirmed=True)
    level, meta = ledger2.get_autonomy_level()
    assert level == 2 and meta["promoted_from"] == 0
    c2 = AutonomyController(ledger2)
    assert c2.level == 2
