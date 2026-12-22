import sqlite3

import pytest

from sika_x7_agent.contracts import PatternStat
from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.memory.stats import edge_lcb, is_trusted, learn
from tests.helpers import make_position


def test_learn_and_edge_lcb_shrinkage():
    s = PatternStat()
    assert edge_lcb(s) == 0.0
    s = learn(s, 1.0)
    assert s.n == 1 and s.wins == 1
    # Shrunk by prior_n=10: 1 / 11.
    assert edge_lcb(s) == pytest.approx(1.0 / 11.0)

    win = PatternStat()
    for _ in range(40):
        win = learn(win, 1.0)
    loss = PatternStat()
    for _ in range(40):
        loss = learn(loss, -1.0)
    assert edge_lcb(win) > 0.5
    assert edge_lcb(loss) < -0.5
    assert is_trusted(win, min_samples=30)
    assert not is_trusted(win, min_samples=41)
    assert not is_trusted(loss, min_samples=30)


def test_learn_variance_and_lcb_below_mean():
    s = PatternStat()
    for r in (1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0):
        s = learn(s, r)
    assert edge_lcb(s) < s.sum_r / (s.n + 10)


def test_wal_and_decision_chain(tmp_path):
    ledger = Ledger(tmp_path / "test.db")
    try:
        assert ledger.journal_mode() == "wal"
        d1 = ledger.add_decision(
            symbol="SOLUSDT", fingerprint="fp", digest_hash="h", digest_json="{}",
            status="JUDGED", ts_ms=1000, verdict_json="{}", model="test",
        )
        d2 = ledger.add_decision(
            symbol="DOGEUSDT", fingerprint="fp2", digest_hash="h2", digest_json="{}",
            status="SKIPPED", ts_ms=2000,
        )
        assert d1 != d2
        assert ledger.verify_decision_chain()
        ledger.update_decision_status(d1, "EXECUTED")
        # Status is a mutable projection, not part of the append-only hash.
        assert ledger.verify_decision_chain()
        assert ledger.get_decision(d1)["status"] == "EXECUTED"
        # Tampering with the stored verdict breaks the chain.
        conn = sqlite3.connect(tmp_path / "test.db")
        conn.execute("UPDATE decisions SET verdict_json = ? WHERE id = ?", ('{"action":"ENTER_LONG"}', d1))
        conn.commit()
        conn.close()
        assert not ledger.verify_decision_chain()
    finally:
        ledger.close()


def test_audit_chain_detects_tamper(tmp_path):
    db = tmp_path / "audit.db"
    ledger = Ledger(db)
    ledger.add_audit("one", {"x": 1}, ts_ms=100)
    ledger.add_audit("two", {"y": 2}, ts_ms=200)
    assert ledger.verify_audit_chain()
    ledger.add_audit("three", {"z": 3})
    assert ledger.verify_audit_chain()

    conn = sqlite3.connect(db)
    conn.execute("UPDATE audit_log SET payload_json = ? WHERE id = 2", ('{"y": 999}',))
    conn.commit()
    conn.close()
    ledger.close()
    reopened = Ledger(db)
    try:
        assert not reopened.verify_audit_chain()
    finally:
        reopened.close()


def test_positions_close_updates_stats_atomically(tmp_path):
    ledger = Ledger(tmp_path / "pos.db")
    try:
        pos = ledger.open_position(make_position())
        assert pos.id is not None and pos.id > 0
        assert len(ledger.get_open_positions()) == 1

        stat = ledger.close_position(
            pos.id, exit_px=104.0, exit_reason="EXIT_Z_REVERT_TP", pnl_usdt=38.0,
            r_multiple=1.2, closed_at_ms=5000,
        )
        assert stat is not None and stat.n == 1 and stat.wins == 1
        assert ledger.get_open_positions() == []
        # Idempotent second close returns None and does not double count.
        assert ledger.close_position(
            pos.id, exit_px=104.0, exit_reason="x", pnl_usdt=1.0, r_multiple=1.0
        ) is None
        assert ledger.get_pattern_stat(pos.fingerprint).n == 1

        pos2 = ledger.open_position(make_position())
        assert pos2.id is not None
        stat2 = ledger.close_position(
            pos2.id, exit_px=96.0, exit_reason="EXIT_STOP_HIT", pnl_usdt=-30.0, r_multiple=-1.0
        )
        assert stat2 is not None and stat2.n == 2 and stat2.wins == 1
        assert ledger.realized_pnl_since(0) == pytest.approx(8.0)
    finally:
        ledger.close()


def test_skip_counterfactual_learning(tmp_path):
    ledger = Ledger(tmp_path / "skip.db")
    try:
        sid = ledger.add_skip(
            symbol="SOLUSDT", fingerprint="fp", regime="CHOP", z_at_skip=1.8,
            side_would_be="LONG", ts_ms=1000,
        )
        assert len(ledger.unevaluated_skips(older_than_ms=2000)) == 1
        stat = ledger.evaluate_skip(sid, outcome="would_have_lost", r_multiple=-1.0)
        assert stat is not None and stat.n == 1 and stat.wins == 0
        assert ledger.unevaluated_skips(older_than_ms=2000) == []
        # Evaluating twice is a no-op.
        assert ledger.evaluate_skip(sid, outcome="again", r_multiple=5.0) is None
        assert ledger.get_pattern_stat("fp").n == 1
    finally:
        ledger.close()


def test_lessons_and_autonomy_persistence(tmp_path):
    db = tmp_path / "state.db"
    ledger = Ledger(db)
    lesson = ledger.add_lesson(
        fingerprint="fp", text="edge", samples=40, edge_lcb=0.3, status="candidate"
    )
    assert lesson.id > 0
    ledger.update_lesson_status(lesson.id, "active")
    ledger.set_autonomy_level(2, {"note": "test"})
    ledger.close()

    reopened = Ledger(db)
    try:
        lessons = reopened.list_lessons(status="active")
        assert len(lessons) == 1 and lessons[0].text == "edge"
        level, meta = reopened.get_autonomy_level()
        assert level == 2 and meta["note"] == "test"
    finally:
        reopened.close()


def test_audit_chain_hmac_binds_the_key(tmp_path):
    path = tmp_path / "hmac.db"
    ledger = Ledger(str(path), audit_key="audit-key-a")
    ledger.add_audit("hmac_probe", {"n": 1})
    assert ledger.verify_audit_chain()
    ledger.close()

    wrong = Ledger(str(path), audit_key="audit-key-b")
    assert not wrong.verify_audit_chain()
    wrong.close()
