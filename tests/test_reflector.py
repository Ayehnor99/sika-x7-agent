from sika_x7_agent.memory.ledger import Ledger
from sika_x7_agent.memory.reflector import Reflector
from tests.helpers import make_position


def feed(ledger: Ledger, fingerprint: str, *, wins: int, losses: int, n_wins_extra: int = 0):
    idx = 0
    for _ in range(wins + n_wins_extra):
        idx += 1
        pos = ledger.open_position(make_position(fingerprint=fingerprint, decision_id=idx))
        ledger.close_position(pos.id, exit_px=104, exit_reason="TP", pnl_usdt=40, r_multiple=1.0)
    for _ in range(losses):
        idx += 1
        pos = ledger.open_position(make_position(fingerprint=fingerprint, decision_id=idx))
        ledger.close_position(pos.id, exit_px=96, exit_reason="SL", pnl_usdt=-40, r_multiple=-1.0)


def test_reflector_creates_lessons_only_with_enough_samples():
    ledger = Ledger(":memory:")
    feed(ledger, "fp_small", wins=10, losses=0)
    r = Reflector(ledger, min_samples=30)
    assert r.reflect() == []

    feed(ledger, "fp_good", wins=30, losses=5)
    created = r.reflect()
    assert len(created) == 1
    lesson = created[0]
    assert lesson.fingerprint == "fp_good"
    assert lesson.status == "candidate"
    assert lesson.samples == 35
    assert lesson.edge_lcb > 0
    assert "favourable" in lesson.text

    # Reflecting again does not duplicate an existing candidate.
    assert r.reflect() == []


def test_reflector_expires_decayed_active_lessons():
    ledger = Ledger(":memory:")
    feed(ledger, "fp_decay", wins=30, losses=0)
    r = Reflector(ledger, min_samples=30)
    lesson = r.reflect()[0]
    ledger.update_lesson_status(lesson.id, "active")

    # Feed enough losses to flip the lower confidence bound negative.
    feed(ledger, "fp_decay", wins=0, losses=60)
    assert r.expire_untrusted() == 1
    assert ledger.list_lessons(status="active") == []
    assert ledger.list_lessons(status="expired")[0].id == lesson.id


def test_negative_edge_becomes_lesson():
    ledger = Ledger(":memory:")
    feed(ledger, "fp_bad", wins=5, losses=35)
    created = Reflector(ledger, min_samples=30).reflect()
    assert len(created) == 1 and "negative" in created[0].text
