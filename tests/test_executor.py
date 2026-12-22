import pytest

from sika_x7_agent.clients.exchange import PaperExchange
from sika_x7_agent.config import Limits, StrategyParams
from sika_x7_agent.contracts import digest_hash
from sika_x7_agent.execute.executor import Executor, check_exit
from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.verify.sizing import build_intent
from tests.helpers import NOW_MS, make_digest, make_position, make_verdict


class StopFailExchange(PaperExchange):
    def place_stop(self, **kwargs):  # type: ignore[override]
        raise RuntimeError("stop rejected")


def setup(exchange=None):
    ledger = Ledger(":memory:")
    exchange = exchange or PaperExchange(prices={"SOLUSDT": 100.0})
    executor = Executor(
        ledger=ledger,
        exchange=exchange,
        limits=Limits(),
        strategy=StrategyParams(),
        starting_equity=10_000.0,
    )
    return ledger, exchange, executor


def add_decision(ledger: Ledger, digest, verdict=None) -> int:
    return ledger.add_decision(
        symbol=digest.symbol,
        fingerprint=digest.fingerprint,
        digest_hash=digest_hash(digest),
        digest_json=digest.model_dump_json(),
        status="JUDGED",
        verdict_json=(verdict or make_verdict()).model_dump_json(),
    )


def open_trade(ledger, executor, *, now_ms=NOW_MS, entry_px=100.0):
    digest = make_digest()
    verdict = make_verdict()
    intent = build_intent(digest, verdict, entry_px=entry_px, equity=10_000.0, limits=Limits())
    decision_id = add_decision(ledger, digest, verdict)
    res = executor.execute_entry(
        intent, digest, verdict, decision_id=decision_id, data_age_s=0.0, now_ms=now_ms,
        ref_price=entry_px,
    )
    return digest, verdict, intent, decision_id, res


def test_entry_places_stop_and_records_position():
    ledger, exchange, executor = setup()
    digest, verdict, intent, decision_id, res = open_trade(ledger, executor)
    assert res["status"] == "OPEN"
    pos = res["position"]
    assert pos["symbol"] == "SOLUSDT" and pos["side"] == "LONG"
    assert pos["qty"] == pytest.approx(intent.qty)
    assert pos["stop_order_id"]
    assert exchange.positions()["SOLUSDT"] == pytest.approx(intent.qty)
    assert exchange.has_open_stop(pos["stop_order_id"])
    assert len(ledger.get_open_positions()) == 1
    assert ledger.get_decision(decision_id)["status"] == "EXECUTED"
    assert ledger.verify_audit_chain()

    # Re-submitting the same decision is idempotent at the ledger level.
    again = executor.execute_entry(
        intent, digest, verdict, decision_id=decision_id, data_age_s=0.0, now_ms=NOW_MS,
        ref_price=100.0,
    )
    assert again["status"] == "ALREADY_OPEN"
    assert len(ledger.get_open_positions()) == 1


def test_entry_rejected_when_killed_or_stale():
    ledger, exchange, executor = setup()
    digest = make_digest()
    verdict = make_verdict()
    intent = build_intent(digest, verdict, entry_px=100.0, equity=10_000.0, limits=Limits())
    did = add_decision(ledger, digest, verdict)

    res = executor.execute_entry(
        intent, digest, verdict, decision_id=did, data_age_s=120.0, now_ms=NOW_MS, ref_price=100.0
    )
    assert res["status"] == "REJECTED" and "stale_data" in res["failures"]

    executor.kill("test")
    res2 = executor.execute_entry(
        intent, digest, verdict, decision_id=did, data_age_s=0.0, now_ms=NOW_MS, ref_price=100.0
    )
    assert res2["status"] == "REJECTED" and "kill_switch" in res2["failures"]
    assert exchange.positions() == {}


def test_stop_failure_flattens_immediately():
    ledger, exchange, executor = setup(StopFailExchange(prices={"SOLUSDT": 100.0}))
    _, _, _, _, res = open_trade(ledger, executor)
    assert res["status"] == "REJECTED" and "stop_place_failed" in res["failures"]
    assert exchange.positions() == {}
    assert ledger.get_open_positions() == []
    assert ledger.verify_audit_chain()


def test_excess_slippage_rejects_and_flattens():
    ledger, exchange, executor = setup(PaperExchange(prices={"SOLUSDT": 100.0}, slippage_bps=200.0))
    _, _, _, _, res = open_trade(ledger, executor)
    assert res["status"] == "REJECTED" and "slippage" in res["failures"]
    assert exchange.positions() == {}
    assert ledger.get_open_positions() == []


def test_check_exit_ignores_bars_before_entry_time():
    pos = make_position(entry_ts_ms=1_000_000, stop_px=97.0, side="LONG")
    strat = StrategyParams()
    old_stop_bar = {"ts": 500_000, "o": 100, "h": 101, "l": 90, "c": 92, "v": 1}
    later_safe = {"ts": 1_100_000, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1}
    # Old bar crashed through the stop, but entry happened after that bar closed.
    assert check_exit(
        pos, bars=[old_stop_bar, later_safe], live_px=100.0, z_closed=0.0, z_live=0.0,
        bar_ts_ms=500_000, now_ms=1_000_000 + 3_600_000, strategy=strat,
    ) is None

    # An old high Z-closed value must not trigger TP either.
    assert check_exit(
        pos, bars=[later_safe], live_px=100.0, z_closed=2.0, z_live=0.0,
        bar_ts_ms=500_000, now_ms=1_000_000 + 3_600_000, strategy=strat,
    ) is None

    # A post-entry bar hitting the stop does trigger.
    hit_bar = {"ts": 1_200_000, "o": 99, "h": 100, "l": 96.5, "c": 98, "v": 1}
    assert check_exit(
        pos, bars=[old_stop_bar, hit_bar], live_px=100.0, z_closed=0.0, z_live=0.0,
        bar_ts_ms=1_200_000, now_ms=1_300_000, strategy=strat,
    ) == "EXIT_STOP_HIT"


def test_check_exit_conditions():
    pos = make_position(entry_ts_ms=1_000_000, stop_px=97.0, side="LONG")
    strat = StrategyParams()
    later = [{"ts": 1_100_000, "o": 100, "h": 101, "l": 99, "c": 100, "v": 1}]

    assert check_exit(
        pos, bars=later, live_px=96.0, z_closed=0.0, z_live=0.0,
        bar_ts_ms=1_100_000, now_ms=1_200_000, strategy=strat,
    ) == "EXIT_STOP_HIT"
    assert check_exit(
        pos, bars=later, live_px=100.0, z_closed=1.0, z_live=0.0,
        bar_ts_ms=1_100_000, now_ms=1_200_000, strategy=strat,
    ) == "EXIT_Z_REVERT_TP"
    # Reference v1.2 has no live-Z exit: live Z alone must not close a trade.
    assert check_exit(
        pos, bars=later, live_px=100.0, z_closed=0.0, z_live=0.7,
        bar_ts_ms=1_100_000, now_ms=1_200_000, strategy=strat,
    ) is None
    assert check_exit(
        pos, bars=later, live_px=100.0, z_closed=0.0, z_live=0.0,
        bar_ts_ms=1_100_000, now_ms=1_000_000 + 72 * 3_600_000, strategy=strat,
    ) == "EXIT_72H_TIME_STOP"

    short = make_position(side="SHORT", stop_px=103.0, entry_ts_ms=1_000_000)
    assert check_exit(
        short, bars=[{"ts": 1_100_000, "o": 100, "h": 104, "l": 99, "c": 102, "v": 1}],
        live_px=100.0, z_closed=0.0, z_live=0.0, bar_ts_ms=1_100_000,
        now_ms=1_200_000, strategy=strat,
    ) == "EXIT_STOP_HIT"


def test_monitor_closes_on_live_stop_and_learns_stats():
    ledger, exchange, executor = setup()
    _, _, _, _, res = open_trade(ledger, executor)
    pos_id = res["position"]["id"]

    exits = executor.monitor(
        now_ms=NOW_MS + 60_000,
        live_prices={"SOLUSDT": 100.0},
        bars_by_symbol={"SOLUSDT": [
            {"ts": NOW_MS - 4 * 3_600_000, "o": 100, "h": 101, "l": 90, "c": 100, "v": 1}
        ]},
        z_closed_by_symbol={"SOLUSDT": 0.0},
        z_live_by_symbol={"SOLUSDT": 0.0},
        bar_ts_by_symbol={"SOLUSDT": NOW_MS - 4 * 3_600_000},
    )
    assert exits == []

    exits = executor.monitor(
        now_ms=NOW_MS + 120_000,
        live_prices={"SOLUSDT": 96.0},
        z_closed_by_symbol={"SOLUSDT": 0.0},
        z_live_by_symbol={"SOLUSDT": 0.0},
    )
    assert len(exits) == 1
    assert exits[0]["exit_reason"] == "EXIT_STOP_HIT"
    assert exits[0]["r_multiple"] < -1.0  # stopped below stop due to gap + fees
    assert ledger.get_position(pos_id).status == "CLOSED"
    stat = ledger.get_pattern_stat(make_digest().fingerprint)
    assert stat is not None and stat.n == 1 and stat.wins == 0


def test_kill_flattens_all_and_blocks_new_entries():
    ledger, exchange, executor = setup()
    _, _, _, _, res = open_trade(ledger, executor)
    assert res["status"] == "OPEN"
    executor.kill("manual")
    closed = executor.flatten_all(reason="manual", now_ms=NOW_MS + 1000, prices={"SOLUSDT": 101.0})
    assert len(closed) == 1
    assert ledger.get_open_positions() == []
    assert exchange.positions() == {}
    assert executor.killed
    assert executor.book(data_age_s=0, now_ms=NOW_MS).killed


def test_reconcile_detects_mismatch_and_flattens():
    ledger, exchange, executor = setup()
    _, _, _, _, res = open_trade(ledger, executor)
    assert res["status"] == "OPEN"
    exchange.place_market(
        symbol="SOLUSDT", side="SELL", qty=10.0, client_order_id="manual-reduce", ref_price=100.0
    )
    out = executor.reconcile(now_ms=NOW_MS + 1000, prices={"SOLUSDT": 100.0})
    assert out["ok"] is False
    assert out["mismatches"] and out["mismatches"][0]["symbol"] == "SOLUSDT"
    assert executor.recon_failures == 1
    assert ledger.get_open_positions() == []
    assert ledger.verify_audit_chain()
