import os

from sika_x7_agent.config import AppSettings, Limits, StrategyParams


def test_defaults_are_paper_loopback_and_frozen():
    s = AppSettings()
    assert s.execution_mode == "paper"
    assert s.host == "127.0.0.1"
    assert s.limits.max_positions == 4
    assert s.limits.risk_per_trade == 0.015
    assert s.strategy.z_entry_thresh == 1.5
    assert s.strategy.max_hold_hours == 72
    assert s.strategy.scan_cache_s == 60
    assert s.judge_max_tokens == 320
    assert s.chat_max_tokens == 720
    assert s.chat_history_turns == 6
    assert s.judge_model == "openrouter:deepseek/deepseek-v4.1-flash-1214"
    assert Limits().model_config["frozen"] and StrategyParams().model_config["frozen"]


def test_bare_openrouter_slug_is_normalized():
    s = AppSettings(judge_model="deepseek/deepseek-v4.1-flash-1214")
    assert s.judge_model == "openrouter:deepseek/deepseek-v4.1-flash-1214"
    assert AppSettings(judge_model="test").judge_model == "test"


def test_dotenv_loading_does_not_override_existing_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "SIKA_MODE=paper\n"
        "SIKA_PORT=9999\n"
        "SIKA_JUDGE_MODEL=test:test\n"
        "SIKA_FALLBACKS=test:a,test:b\n"
        'export SIKA_PAPER_EQUITY="12345"\n'
    )
    for key in ("SIKA_PORT", "SIKA_MODE", "SIKA_JUDGE_MODEL", "SIKA_FALLBACKS", "SIKA_PAPER_EQUITY", "SIKA_ENV_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SIKA_PORT", "7777")
    monkeypatch.setenv("SIKA_ENV_FILE", str(env_file))
    s = AppSettings.from_env()
    assert s.port == 7777  # existing env wins
    assert s.judge_model == "test:test"
    assert s.fallbacks == ("test:a", "test:b")
    assert s.paper_equity == 12345.0
    # cleanup env set by loader
    for key in ("SIKA_JUDGE_MODEL", "SIKA_FALLBACKS", "SIKA_PAPER_EQUITY", "SIKA_MODE"):
        os.environ.pop(key, None)
