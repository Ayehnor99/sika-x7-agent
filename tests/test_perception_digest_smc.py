import pytest
from pydantic import ValidationError

from sika_x7_agent.config import StrategyParams
from sika_x7_agent.contracts import raw_data_guard
from sika_x7_agent.perception.digest import make_fingerprint
from sika_x7_agent.perception.service import PerceptionService
from sika_x7_agent.perception.smc import smc_structure_tags
from tests.helpers import NOW_MS, FakeMarketClient, generate_market, make_digest


def make_service() -> tuple[PerceptionService, FakeMarketClient]:
    client = FakeMarketClient(generate_market(now_ms=NOW_MS))
    return PerceptionService(client, strategy=StrategyParams(), symbol_limit=10), client


def test_scan_produces_candidates_and_compact_digests():
    svc, _ = make_service()
    state = svc.scan(now_ms=NOW_MS)
    assert state["btc_state"]["regime"] == "BULL"
    assert state["features_count"] == 2
    assert svc.data_age_s(NOW_MS) == 0
    assert svc.data_age_s(NOW_MS + 91_000) > 90

    cands = svc.candidates()
    assert {c.symbol for c in cands} == {"SOLUSDT", "DOGEUSDT"}
    assert all(c.side == "LONG" and c.trigger in ("CLOSED", "LIVE") for c in cands)

    for sym in ("SOLUSDT", "DOGEUSDT"):
        d = svc.digest_for(sym)
        blob = d.model_dump_json()
        assert len(blob.encode()) < 2048
        assert raw_data_guard(d) is d
        assert d.symbol == sym
        assert d.regime == "BULL"
        assert isinstance(d.structure, list)
        assert d.funding_8h_pct == pytest.approx(0.01)
        assert 1.5 <= d.stop_dist_pct <= 15.0


def test_refresh_quotes_changes_live_z_and_price():
    svc, client = make_service()
    svc.scan(now_ms=NOW_MS)
    before = svc.live_price("SOLUSDT")
    before_z = svc.live_z("SOLUSDT")
    assert before is not None and before_z is not None

    client.markets["SOLUSDT"][-1]["c"] = float(client.markets["SOLUSDT"][-1]["c"]) * 0.95
    svc.refresh_quotes(now_ms=NOW_MS + 1000)
    after = svc.live_price("SOLUSDT")
    after_z = svc.live_z("SOLUSDT")
    assert after is not None and after < before
    assert after_z is not None and after_z < before_z
    assert svc.data_age_s(NOW_MS + 1000) == 0


def test_open_symbols_filtered_from_candidates():
    svc, _ = make_service()
    svc.scan(now_ms=NOW_MS)
    cands = svc.candidates(open_symbols={"SOLUSDT"})
    assert all(c.symbol != "SOLUSDT" for c in cands)


def test_smc_structure_tags_returns_compact_list():
    m = generate_market(now_ms=NOW_MS)
    tags = smc_structure_tags(m["SOLUSDT"])
    assert isinstance(tags, list)
    assert len(tags) <= 6
    assert all(isinstance(t, str) and t for t in tags)
    assert smc_structure_tags([]) == []
    assert smc_structure_tags(m["SOLUSDT"][:10]) == []


def test_fingerprint_buckets_are_stable():
    fp = make_fingerprint(
        regime="BULL", z=-1.9, beta=1.7, funding_rate=0.0002, stop_dist_pct=3.0,
        structure=["BOS_UP", "FVG_BULL"],
    )
    assert fp == "BULL|z<=-1.5|b1.5-2|fundOK|atr2-4%|BOS_UP+FVG_BULL"
    assert make_fingerprint(
        regime="BEAR", z=2.0, beta=2.2, funding_rate=-0.001, stop_dist_pct=5.0, structure=[]
    ) == "BEAR|z>=1.5|b>=2|fundNEG|atr>=4%|NONE"


def test_digest_structure_max_six():
    d = make_digest(structure=["BOS_UP", "BOS_DOWN", "FVG_BULL", "FVG_BEAR", "EQH", "EQL"])
    assert len(d.structure) == 6
    with pytest.raises(ValidationError):
        make_digest(structure=["BOS_UP"] * 7)
