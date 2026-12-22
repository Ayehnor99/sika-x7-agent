import pytest

from sika_x7_agent.config import Limits
from sika_x7_agent.contracts import Book, digest_hash
from sika_x7_agent.verify.risk_gate import risk_gate
from sika_x7_agent.verify.sizing import build_intent, size_from_stop
from tests.helpers import make_digest, make_verdict

ENTRY = 100.0
EQUITY = 10_000.0


def make_intent(digest=None, verdict=None, **kwargs):
    d = digest or make_digest()
    v = verdict or make_verdict()
    return build_intent(
        d,
        v,
        entry_px=kwargs.pop("entry_px", ENTRY),
        equity=kwargs.pop("equity", EQUITY),
        limits=kwargs.pop("limits", Limits()),
        **kwargs,
    )


def make_book(**overrides) -> Book:
    data = {
        "open_positions": 0,
        "equity": EQUITY,
        "beta_notional": 0.0,
        "open_symbols": [],
        "day_pnl_pct": 0.0,
        "data_age_s": 10.0,
        "killed": False,
    }
    data.update(overrides)
    return Book(**data)


def test_sizing_formula_long_and_short():
    d = make_digest(stop_dist_pct=3.0)
    intent = make_intent(d)
    assert intent is not None
    # 1.5% risk / 3% stop = 50% of equity = 5000 notional
    assert intent.notional == pytest.approx(5000.0)
    assert intent.qty == pytest.approx(50.0)
    assert intent.stop_px == pytest.approx(97.0)
    assert intent.digest_hash == digest_hash(d)

    d_short = make_digest(regime="BEAR", symbol="SOLUSDT")
    v_short = make_verdict(action="ENTER_SHORT", reason="short")
    si = make_intent(d_short, v_short)
    assert si is not None and si.side == "SHORT"
    assert si.stop_px == pytest.approx(103.0)


def test_sizing_caps_leverage_and_scales_risk():
    d = make_digest(stop_dist_pct=1.5)
    intent = make_intent(d)
    assert intent is not None
    # risk 150 / 1.5% = 10_000, capped by max_pos_leverage 0.75 -> 7500
    assert intent.notional == pytest.approx(7500.0)

    scaled = make_intent(make_digest(stop_dist_pct=3.0), risk_scale=0.25)
    assert scaled is not None
    assert scaled.notional == pytest.approx(1250.0)


def test_sizing_returns_none_for_skip():
    assert make_intent(verdict=make_verdict(action="SKIP", reason="skip")) is None
    assert make_intent(verdict=make_verdict(action="WAIT", reason="wait")) is None


def test_risk_gate_approves_clean_trade():
    d = make_digest()
    v = make_verdict()
    intent = make_intent(d, v)
    failures = risk_gate(v, intent, d, make_book(), Limits())
    assert failures == []


@pytest.mark.parametrize(
    "case, expected",
    [
        ("low_confidence", "low_confidence"),
        ("bad_evidence", "invalid_evidence"),
        ("open_symbol", "symbol_already_open"),
        ("max_positions", "max_positions"),
        ("beta_exposure", "beta_exposure"),
        ("daily_loss", "daily_loss_halt"),
        ("stale", "stale_data"),
        ("killed", "kill_switch"),
        ("high_funding", "funding_guard"),
        ("chop", "chop_regime"),
        ("regime_side", "regime_direction_mismatch"),
        ("stop_bounds", "stop_distance_bounds"),
    ],
)
def test_risk_gate_rejects_each_condition(case, expected):
    d = make_digest()
    v = make_verdict()
    book = make_book()
    limits = Limits()
    if case == "low_confidence":
        v = make_verdict(confidence=0.4)
    elif case == "bad_evidence":
        v = make_verdict(evidence=["raw_candles"])
    elif case == "open_symbol":
        book = make_book(open_symbols=["SOLUSDT"])
    elif case == "max_positions":
        book = make_book(open_positions=4)
    elif case == "beta_exposure":
        book = make_book(beta_notional=14_000.0, equity=10_000.0)
    elif case == "daily_loss":
        book = make_book(day_pnl_pct=-3.0)
    elif case == "stale":
        book = make_book(data_age_s=91.0)
    elif case == "killed":
        book = make_book(killed=True)
    elif case == "high_funding":
        d = make_digest(funding_8h_pct=0.2)
    elif case == "chop":
        d = make_digest(regime="CHOP")
    elif case == "regime_side":
        d = make_digest(regime="BEAR")
    elif case == "stop_bounds":
        d = make_digest(stop_dist_pct=20.0)
    intent = make_intent(d, v)
    failures = risk_gate(v, intent, d, book, limits)
    assert expected in failures


def test_risk_gate_catches_tampered_intent_and_action_mismatch():
    d = make_digest()
    v = make_verdict()
    intent = make_intent(d, v)
    tampered = intent.model_copy(update={"digest_hash": "0" * 64})
    assert "digest_hash_mismatch" in risk_gate(v, tampered, d, make_book(), Limits())

    # Verdict says long, intent says short.
    short_intent = make_intent(make_digest(regime="BEAR"), make_verdict(action="ENTER_SHORT", reason="s"))
    assert "action_side_mismatch" in risk_gate(v, short_intent, d, make_book(), Limits())

    # A SKIP verdict cannot be executed.
    skip = make_verdict(action="SKIP", reason="no")
    assert "not_an_entry_action" in risk_gate(skip, intent, d, make_book(), Limits())


def test_risk_gate_short_funding_guard():
    d = make_digest(regime="BEAR", funding_8h_pct=-0.2)
    v = make_verdict(action="ENTER_SHORT", reason="short")
    intent = make_intent(d, v)
    assert "funding_guard" in risk_gate(v, intent, d, make_book(), Limits())


def test_min_notional_gate_with_tiny_equity():
    d = make_digest(stop_dist_pct=3.0)
    v = make_verdict()
    intent = build_intent(d, v, entry_px=100.0, equity=100.0, limits=Limits())
    # 1.5% of 100 = 1.5; notional = 50 < min 5? 50 > 5, so use even smaller equity.
    tiny = build_intent(d, v, entry_px=100.0, equity=1.0, limits=Limits())
    failures = risk_gate(v, tiny, d, make_book(equity=1.0), Limits())
    assert "min_notional" in failures
    assert intent is not None


def test_risk_gate_max_position_leverage():
    d = make_digest(stop_dist_pct=3.0)
    v = make_verdict()
    intent = make_intent(d, v, equity=10_000.0)
    tampered = intent.model_copy(update={"notional": 9_000.0, "qty": 90.0})
    assert "max_position_leverage" in risk_gate(v, tampered, d, make_book(), Limits())


def test_size_from_stop_matches_radar_v12_formula():
    limits = Limits()
    equity = 10_000.0
    live_px = 100.0
    risk = limits.risk_per_trade
    lev = limits.max_pos_leverage

    # (equity * risk) / max(sd / live_px, 0.015), capped at equity * max_pos_leverage.
    for stop_dist_pct in (0.5, 1.5, 2.0, 3.0, 5.0):
        sd = live_px * stop_dist_pct / 100.0
        expected_notional = min(
            (equity * risk) / max(sd / live_px, 0.015), equity * lev
        )
        expected_stop = live_px - sd
        notional, qty, stop_px = size_from_stop(
            side="LONG",
            entry_px=live_px,
            stop_dist_pct=stop_dist_pct,
            equity=equity,
            limits=limits,
        )
        assert notional == pytest.approx(expected_notional, rel=1e-12)
        assert qty == pytest.approx(expected_notional / live_px, rel=1e-9)
        assert stop_px == pytest.approx(expected_stop, rel=1e-12)

    # Below the 1.5% stop floor, sizing behaves as if the stop were 1.5%.
    floor_notional, _, _ = size_from_stop(
        side="SHORT", entry_px=live_px, stop_dist_pct=0.5, equity=equity, limits=limits
    )
    at_floor_notional, _, _ = size_from_stop(
        side="SHORT", entry_px=live_px, stop_dist_pct=1.5, equity=equity, limits=limits
    )
    assert floor_notional == pytest.approx(at_floor_notional)

    # L3 live-tiny scales risk by 0.25; L2 paper leaves it at 1.0.
    scaled_expected = min((equity * risk * 0.25) / max(0.03, 0.015), equity * lev)
    scaled, _, _ = size_from_stop(
        side="LONG", entry_px=live_px, stop_dist_pct=3.0,
        equity=equity, limits=limits, risk_scale=0.25,
    )
    assert scaled == pytest.approx(scaled_expected)
