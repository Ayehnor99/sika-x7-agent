import pytest
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.test import TestModel

from sika_x7_agent.judge.agent import Judge, build_model, resolve_model
from sika_x7_agent.judge.replay import replay
from sika_x7_agent.tools.read_tools import ROLE_TOOLS, market_regime, memory_lessons, pattern_digest
from tests.helpers import make_digest


def make_judge(verdict_overrides=None):
    args = {
        "action": "ENTER_LONG",
        "confidence": 0.82,
        "evidence": ["residual_z", "beta"],
        "reason": "Negative residual z in BULL.",
    }
    args.update(verdict_overrides or {})
    tm = TestModel(custom_output_args=args, call_tools=[])
    return Judge(model_override=tm, model_spec="test")


def test_judge_returns_validated_verdict_and_usage():
    j = make_judge()
    d = make_digest()
    outcome = j.judge_detailed(d, regime={"regime": "BULL", "closed_px": 1.0})
    assert outcome.verdict.action == "ENTER_LONG"
    assert outcome.verdict.confidence == pytest.approx(0.82)
    assert outcome.verdict.evidence == ["residual_z", "beta"]
    assert outcome.model == "test"
    assert outcome.requests >= 1
    assert 0 < outcome.digest_bytes < 512
    assert outcome.prompt_bytes < 1100
    assert j.judge(d, regime={"regime": "BULL"}).confidence == pytest.approx(0.82)


def test_judge_rejects_evidence_not_in_digest():
    j = make_judge({"evidence": ["secret_candle_data"]})
    with pytest.raises(ValueError, match="non-digest"):
        j.judge_detailed(make_digest())


def test_judge_fails_closed_on_invalid_digest():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        make_digest(symbol="not a symbol")
    with pytest.raises(ValidationError):
        make_digest(fingerprint="x" * 200)


def test_chat_returns_text_only_and_rejects_tampered_digest():
    j = Judge(
        model_spec="test",
        chat_model_override=TestModel(custom_output_text="BULL with defined risk.", call_tools=[]),
        max_chat_chars=64,
    )
    d = make_digest()
    run = j.chat(
        "Explain SOLUSDT.",
        digest=d,
        regime={"regime": "BULL"},
        candidates=[],
        chart_symbol="SOLUSDT",
        scan={"available": True, "age_s": 12.0, "candidates_count": 0},
    )
    assert run.reply.reply == "BULL with defined risk."
    assert run.reply.symbol == "SOLUSDT"
    assert run.reply.chart_symbol == "SOLUSDT"
    assert run.reply.model == "test"
    assert run.reply.context_bytes < 2048
    assert run.new_messages
    with pytest.raises(ValueError, match="chart symbol"):
        j.chat("Explain.", digest=d, chart_symbol="not a symbol!")
    with pytest.raises(ValueError, match="fingerprint"):
        bad = d.model_copy(update={"residual_z": 0.0})
        j.chat("Explain.", digest=bad)
    with pytest.raises(ValueError, match="too long"):
        j.chat("x" * 65, digest=d)
    with pytest.raises(ValueError, match="empty"):
        j.chat("   ", digest=d)


def test_chat_agents_honor_token_budget_and_disable_reasoning():
    j = Judge(model_spec="test", chat_max_tokens=560)
    for agent in (j._lean_chat_agent("test"), j._chat_agent("test"), j._why_agent("test")):
        assert agent.model_settings["max_tokens"] == 560
        assert agent.model_settings["thinking"] is False


def test_build_model_returns_model_objects_not_strings():
    assert isinstance(resolve_model("test"), TestModel)
    assert isinstance(build_model("test"), TestModel)
    fb = build_model("test", ("test", "test"))
    assert isinstance(fb, FallbackModel)


def test_replay_runs_cases_offline():
    cases = [
        {"digest": make_digest().model_dump(), "regime": {"regime": "BULL"}},
        {"digest": make_digest(symbol="DOGEUSDT").model_dump()},
    ]
    results = replay(make_judge(), cases)
    assert len(results) == 2
    assert {r["symbol"] for r in results} == {"SOLUSDT", "DOGEUSDT"}
    assert all(r["verdict"]["action"] == "ENTER_LONG" for r in results)


def test_read_tools_are_role_scoped_and_guarded():
    d = make_digest()
    deps = {
        "digests": {"SOLUSDT": d},
        "regime": {"regime": "BULL", "closed_px": 100.0, "ema20": 99.0, "ema60": 90.0, "extra": "drop"},
        "candidates": [{"symbol": "SOLUSDT"}],
        "lessons": [{"id": 1}, {"id": 2}, {"id": 3}, {"id": 4}, {"id": 5}, {"id": 6}],
        "exposure": {"open_positions": 0},
    }
    assert "pattern_digest" in ROLE_TOOLS["judge"]
    assert pattern_digest(deps, "SOLUSDT") == d
    with pytest.raises(KeyError):
        pattern_digest(deps, "NOPE")
    assert "extra" not in market_regime(deps)
    assert len(memory_lessons(deps)) == 5
