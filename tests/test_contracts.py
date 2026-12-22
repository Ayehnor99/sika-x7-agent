import pytest
from pydantic import BaseModel, ValidationError

from sika_x7_agent.contracts import (
    PatternDigest,
    PatternStat,
    Verdict,
    digest_hash,
    raw_data_guard,
)
from tests.helpers import make_digest


def test_digest_rejects_unknown_fields_and_is_frozen():
    with pytest.raises(ValidationError):
        PatternDigest(**make_digest().model_dump(), extra="nope")  # type: ignore[call-arg]
    d = make_digest()
    with pytest.raises(ValidationError):
        d.beta = 3.0  # type: ignore[misc]


def test_verdict_bounds_and_extra_forbid():
    assert make_verdict_ok().confidence == 0.8
    with pytest.raises(ValidationError):
        Verdict(action="ENTER_LONG", confidence=1.2, evidence=["beta"], reason="x")
    with pytest.raises(ValidationError):
        Verdict(action="ENTER_LONG", confidence=0.8, evidence=[], reason="x")


def make_verdict_ok() -> Verdict:
    return Verdict(action="ENTER_LONG", confidence=0.8, evidence=["beta"], reason="ok")


def test_raw_data_guard_blocks_oversize_and_numeric_series():
    class Blob(BaseModel):
        text: str = "x" * 3000

    class Series(BaseModel):
        values: list[float] = [1.0] * 9

    class ShortSeries(BaseModel):
        values: list[float] = [1.0] * 8

    with pytest.raises(ValueError, match="too large"):
        raw_data_guard(Blob())
    with pytest.raises(ValueError, match="numeric series"):
        raw_data_guard(Series())
    assert raw_data_guard(ShortSeries()) is not None


def test_digest_hash_is_stable_and_sensitive():
    d = make_digest()
    assert digest_hash(d) == digest_hash(make_digest())
    assert digest_hash(d) != digest_hash(make_digest(residual_z=-1.9))
    assert len(digest_hash(d)) == 64


def test_pattern_stat_defaults():
    s = PatternStat()
    assert s.n == 0 and s.wins == 0 and s.sum_r == 0.0
