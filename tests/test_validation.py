import math

import pytest
from pydantic_ai.models.test import TestModel

from sika_x7_agent.config import StrategyParams
from sika_x7_agent.judge.agent import Judge
from sika_x7_agent.perception.digest import (
    DIGEST_BUDGET_BYTES,
    build_digest,
    validate_digest,
)
from sika_x7_agent.perception.kernel import candidate_funnel, compute_live_z, select_candidates
from sika_x7_agent.perception.service import PerceptionService
from tests.helpers import NOW_MS, FakeMarketClient, generate_market, make_digest

VERDICT = {
    "action": "ENTER_LONG",
    "confidence": 0.82,
    "evidence": ["residual_z", "beta"],
    "reason": "Negative residual z in BULL.",
}


def fixture_service():
    client = FakeMarketClient(generate_market(now_ms=NOW_MS))
    svc = PerceptionService(client, strategy=StrategyParams(), symbol_limit=10)
    svc.scan(now_ms=NOW_MS)
    return svc, client


def test_validate_digest_rejects_fingerprint_tamper():
    d = make_digest()
    assert validate_digest(d) is d
    # Same bucket (-2.2 -> -3.0) keeps the fingerprint valid.
    validate_digest(d.model_copy(update={"residual_z": -3.0}))
    # Crossing the z bucket invalidates the fingerprint.
    with pytest.raises(ValueError, match="fingerprint"):
        validate_digest(d.model_copy(update={"residual_z": 0.2}))
    with pytest.raises(ValueError, match="fingerprint"):
        validate_digest(d.model_copy(update={"fingerprint": "BULL|z<=-1.5|b1.5-2|fundOK|atr2-4%|NONE"}))


def test_validate_digest_rejects_duplicates_implausible_z_and_oversize():
    d = make_digest()
    with pytest.raises(ValueError, match="duplicate"):
        validate_digest(d.model_copy(update={"structure": ["BOS_UP", "BOS_UP"]}))
    with pytest.raises(ValueError, match="plausible"):
        validate_digest(make_digest(residual_z=-9.0))
    with pytest.raises(ValueError, match="too large"):
        validate_digest(d, max_bytes=64)


def test_build_digest_dedupes_tags_and_stays_within_budget():
    svc, _ = fixture_service()
    feat = svc.feature("SOLUSDT")
    assert feat is not None
    d = build_digest(
        symbol="SOLUSDT",
        regime="BULL",
        feat=feat,
        structure=["BOS_UP", "BOS_UP", "FVG_BULL", "BOS_UP"],
        funding_8h_pct=0.01,
        stop_dist_pct=3.0,
    )
    assert d.structure == ["BOS_UP", "FVG_BULL"]
    assert len(d.model_dump_json().encode()) < DIGEST_BUDGET_BYTES
    assert validate_digest(d) is d


def test_digest_carries_compact_volume_and_range_analytics():
    svc, _ = fixture_service()
    feat = svc.feature("SOLUSDT")
    assert feat is not None
    d = svc.digest_for("SOLUSDT")
    # Volume/range analytics are derived from the closed 4H bars.
    assert d.dvol_24h_musd == pytest.approx(feat["dvol_24h_musd"], abs=0.01)
    assert d.dvol_24h_musd > 0
    assert d.vol_ratio_7d == pytest.approx(feat["vol_ratio_7d"], abs=0.001)
    assert 0.0 <= d.range_pos_7d <= 1.0
    assert d.range_7d_pct > 0
    assert d.chg_24h_pct == pytest.approx(feat["chg_24h_pct"], abs=0.01)
    assert d.chg_7d_pct == pytest.approx(feat["c_7d"], abs=0.01)
    assert d.atr_pct > 0
    # Analytics are excluded from the fingerprint, so memory keys stay stable.
    same_fp = d.model_copy(update={"vol_ratio_7d": 2.5, "range_pos_7d": 0.1})
    assert validate_digest(same_fp) is same_fp
    assert len(d.model_dump_json().encode()) < DIGEST_BUDGET_BYTES
    # Out-of-range / non-finite analytics are rejected at the contract boundary.
    from pydantic import ValidationError

    bad_payload = d.model_dump()
    bad_payload["range_pos_7d"] = 1.5
    with pytest.raises(ValidationError):
        type(d)(**bad_payload)
    bad_payload = d.model_dump()
    bad_payload["vol_ratio_7d"] = float("nan")
    with pytest.raises(ValidationError):
        type(d)(**bad_payload)


def test_judge_fails_closed_on_tampered_digest():
    j = Judge(model_override=TestModel(custom_output_args=VERDICT, call_tools=[]), model_spec="test")
    tampered = make_digest().model_copy(update={"residual_z": 0.2})
    with pytest.raises(ValueError, match="fingerprint"):
        j.judge_detailed(tampered)


def test_service_digests_are_fingerprint_consistent_and_compact():
    svc, _ = fixture_service()
    for sym in ("SOLUSDT", "DOGEUSDT"):
        d = svc.digest_for(sym)
        assert validate_digest(d) is d
        assert len(d.model_dump_json().encode()) < DIGEST_BUDGET_BYTES
        # Rough token estimate (< 4 bytes/token is conservative).
        assert len(d.model_dump_json().encode()) / 4 < 130


def test_judge_prompt_and_outcome_bytes_fit_budget():
    svc, _ = fixture_service()
    d = svc.digest_for("SOLUSDT")
    j = Judge(model_override=TestModel(custom_output_args=VERDICT, call_tools=[]), model_spec="test")
    outcome = j.judge_detailed(
        d,
        regime={"regime": "BULL", "closed_px": 1.0, "ema20": 0.9, "ema60": 0.8, "live_px": 1.0},
        candidates=[
            {"symbol": "SOLUSDT", "side": "LONG", "trigger": "CLOSED", "score": 4.0,
             "z_closed": -4.0, "z_live": -3.9, "beta": 1.6, "funding_8h_pct": 0.01}
        ],
        lessons=[{"id": 1, "fingerprint": d.fingerprint, "text": "favourable", "status": "active"}],
        exposure={"open_positions": 0, "open_symbols": []},
    )
    assert outcome.digest_bytes < DIGEST_BUDGET_BYTES
    assert outcome.prompt_bytes < 900
    assert outcome.verdict.action == "ENTER_LONG"


def test_candidate_gate_rejects_noise_with_funnel_observability():
    svc, _ = fixture_service()
    strat = StrategyParams()
    base = svc.feature("SOLUSDT")
    assert base is not None
    tickers = {"SOLUSDT": {"lastPrice": str(base["closed_px"])}}
    btc = {"regime": "BULL", "closed_px": 100.0, "live_px": 100.0}

    def funnel(feat=None, *, regime="BULL", opens=None):
        f = dict(feat or base)
        state = dict(btc, regime=regime)
        counts = candidate_funnel({"SOLUSDT": f}, tickers, state, strat, open_symbols=opens or set())
        selected = select_candidates({"SOLUSDT": f}, tickers, {}, state, strat, open_symbols=opens or set())
        return counts, selected

    # Fixture base passes all gates.
    counts, selected = funnel()
    assert counts == {"candidate": 1} and len(selected) == 1

    cases = [
        ({"dvol_24h": 1.0}, "low_volume"),
        ({"corr10": 0.1}, "low_corr10"),
        ({"corr30": 0.1}, "low_corr30"),
        ({"beta": 0.5}, "low_beta"),
        ({"z_24h": float("nan")}, "non_finite"),
        ({"z_24h": 0.0, "last_5_resid": [0.0] * 5}, "z_inside_band"),
    ]
    for change, expected in cases:
        counts, selected = funnel({**base, **change})
        assert counts.get(expected) == 1, (change, counts)
        assert selected == []

    counts, _ = funnel(regime="CHOP")
    assert counts == {"chop_regime": 1}
    counts, _ = funnel(opens={"SOLUSDT"})
    assert counts == {"symbol_already_open": 1}

    # Service exposes the funnel for each scan.
    state = svc.state()
    assert state["funnel"].get("candidate", 0) >= 1


def test_live_z_alone_never_creates_a_candidate():
    svc, _ = fixture_service()
    base = svc.feature("SOLUSDT")
    assert base is not None
    # Closed Z is inside the band; a live-price shock would make live Z deeply
    # negative, but the reference v1.2 engine only triggers on closed Z.
    feat = {**base, "z_24h": 0.0, "std_42": 0.001, "last_5_resid": [-0.001] * 5}
    tickers = {"SOLUSDT": {"lastPrice": str(base["closed_px"])}}
    btc = {"regime": "BULL", "closed_px": 100.0, "live_px": 100.0}
    assert compute_live_z(feat, base["closed_px"], 100.0, 100.0) <= -1.5
    assert candidate_funnel(
        {"SOLUSDT": feat}, tickers, btc, StrategyParams()
    ) == {"z_inside_band": 1}
    assert select_candidates({"SOLUSDT": feat}, tickers, {}, btc, StrategyParams()) == []


def test_scan_cache_avoids_refetch_until_ttl_or_force():
    class CountingClient(FakeMarketClient):
        def __init__(self, markets):
            super().__init__(markets)
            self.klines_calls = 0

        def klines(self, symbol, interval="4h", limit=220, start_time=None):
            self.klines_calls += 1
            return super().klines(symbol, interval=interval, limit=limit, start_time=start_time)

    client = CountingClient(generate_market(now_ms=NOW_MS))
    svc = PerceptionService(client, strategy=StrategyParams(), symbol_limit=10)
    first = svc.scan(now_ms=NOW_MS)
    assert first["cached"] is False
    per_scan = client.klines_calls
    assert per_scan == 3  # BTCUSDT, SOLUSDT, DOGEUSDT

    second = svc.scan(now_ms=NOW_MS + 1_000)
    assert second["cached"] is True
    assert client.klines_calls == per_scan

    # After the 60s cache TTL, data is refetched.
    third = svc.scan(now_ms=NOW_MS + 61_000)
    assert third["cached"] is False
    assert client.klines_calls == 2 * per_scan

    # force=True bypasses the cache immediately.
    svc.scan(now_ms=NOW_MS + 62_000, force=True)
    assert client.klines_calls == 3 * per_scan

    # TTL=0 disables caching.
    client2 = CountingClient(generate_market(now_ms=NOW_MS))
    svc2 = PerceptionService(client2, strategy=StrategyParams(scan_cache_s=0), symbol_limit=10)
    svc2.scan(now_ms=NOW_MS)
    svc2.scan(now_ms=NOW_MS + 1)
    assert client2.klines_calls == 6


def test_nan_free_candidate_selection_on_fixture():
    svc, _ = fixture_service()
    for c in svc.candidates():
        for val in (c.score, c.z_closed, c.z_live, c.atr, c.price, c.funding_8h_pct, c.beta):
            assert math.isfinite(val)
