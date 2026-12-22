"""Tests for the copilot chart-interval, Core Watchlist and Judge-verdict context."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import create_app
from sika_x7_agent.judge.agent import CHAT_INSTRUCTIONS, Judge
from sika_x7_agent.market_data import (
    INTERVAL_MS,
    build_chart_brief,
    chart_brief_limit,
)
from sika_x7_agent.tools.read_tools import ROLE_TOOLS, core_watchlist, last_judge_verdict
from tests.helpers import make_digest
from tests.test_api import API_KEY, auth_headers, build_service

_H1 = INTERVAL_MS["1h"]
_BASE = 1_700_000_000_000 - (1_700_000_000_000 % _H1)


def _kline_row(i: int, close: float, *, vol: float = 100.0, closed: bool = True) -> list:
    open_ts = _BASE + i * _H1
    return [
        open_ts,
        str(close - 0.5),
        str(close + 1.0),
        str(close - 1.0),
        str(close),
        str(vol),
        open_ts + _H1 - 1 if closed else 0,
    ]


def test_build_chart_brief_from_closed_candles():
    rows = [_kline_row(i, 100.0 + i, vol=200.0 if i == 69 else 100.0) for i in range(70)]
    now = _BASE + 70 * _H1 + 500  # after the 70th bar closed

    brief = build_chart_brief(rows, "1h", now_ms=now)

    assert brief["available"] is True
    assert brief["interval"] == "1h"
    assert brief["source"] == "closed_klines"
    assert brief["bars"] == 70
    assert brief["window_hours"] == 70.0
    assert brief["last_close"] == 169.0
    assert brief["chg_1bar_pct"] == pytest.approx(0.6, abs=0.02)
    assert brief["vol_vs_avg20"] == pytest.approx(2.0, abs=0.01)
    assert brief["atr_pct"] > 0
    assert brief["vs_ema20_pct"] > 0
    assert brief["vs_ema60_pct"] > 0
    assert 0.95 <= brief["range_pos"] <= 1.0
    assert brief["range_high"] == 170.0
    assert brief["range_low"] == 99.0
    assert brief["range_pct"] > 0
    assert brief["chg_24h_pct"] > 0
    assert "chg_7d_pct" not in brief

    # No forming-bar filter: all rows are used.
    unfiltered = build_chart_brief(rows, "1h")
    assert unfiltered["bars"] == 70 and unfiltered["available"] is True


def test_build_chart_brief_drops_forming_bar():
    rows = [_kline_row(i, 100.0 + i) for i in range(50)]
    rows.append([_BASE + 50 * _H1, "149", "999", "148", "500", "999", 0])
    now = _BASE + 50 * _H1 + 1_000  # inside the newest (forming) bar

    brief = build_chart_brief(rows, "1h", now_ms=now)

    assert brief["available"] is True
    assert brief["bars"] == 50
    assert brief["last_close"] == 149.0
    assert brief["as_of_ms"] == _BASE + 49 * _H1


def test_build_chart_brief_unavailable_and_invalid_interval():
    assert build_chart_brief([], "1h")["available"] is False
    one = build_chart_brief([_kline_row(0, 100.0)], "1h")
    assert one["available"] is False
    assert one["reason"] == "not_enough_closed_bars"
    assert one["bars"] == 1

    with pytest.raises(ValueError, match="unsupported interval"):
        build_chart_brief([], "2m")

    assert chart_brief_limit("1m") == 1500
    assert chart_brief_limit("1d") == 30
    assert chart_brief_limit("4h") == 44
    with pytest.raises(ValueError, match="unsupported interval"):
        chart_brief_limit("nope")


def test_chat_api_validates_and_propagates_interval():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.post("/api/terminal/scan", headers=auth_headers()).status_code == 200

        for bad in ("2m", "4H", "hourly", ""):
            r = c.post(
                "/api/chat",
                json={"message": "Read the chart", "symbol": "SOLUSDT", "interval": bad},
                headers=auth_headers(),
            )
            assert r.status_code == 422, (bad, r.text)

        r = c.post(
            "/api/chat",
            json={"message": "i am looking 1H timeframe of this chart", "symbol": "SOLUSDT", "interval": "1h"},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["interval"] == "1h"
        assert body["chart_symbol"] == "SOLUSDT"
        assert body["context_bytes"] < 4096

        hist = c.get("/api/chat/history", headers=auth_headers()).json()["messages"]
        assert hist[0]["interval"] == "1h"
        assert hist[1]["interval"] == "1h"

        # Interval is optional for backwards compatibility.
        r2 = c.post(
            "/api/chat",
            json={"message": "Quick check", "symbol": "SOLUSDT"},
            headers=auth_headers(),
        )
        assert r2.status_code == 200 and r2.json()["interval"] is None


def test_chat_audit_records_interval():
    svc = build_service()
    svc.scan()
    out = svc.chat("Explain the 1h chart", symbol="SOLUSDT", interval="1h")
    assert out["interval"] == "1h"
    audits = [a for a in svc.ledger.list_audit(limit=50) if a["event"] == "chat"]
    assert audits
    payload = json.loads(audits[0]["payload_json"])
    assert payload["interval"] == "1h"
    assert payload["chart_symbol"] == "SOLUSDT"


def test_orchestrator_builds_watchlist_and_judge_context():
    svc = build_service()
    svc.scan()
    res = svc.evaluate_symbol("SOLUSDT", auto_execute=False)
    assert res["verdict"]["action"] == "ENTER_LONG"

    last, others = svc._judge_context(chart_symbol="SOLUSDT")
    assert last is not None and last["found"] is True
    assert last["symbol"] == "SOLUSDT"
    assert last["action"] == "ENTER_LONG"
    assert last["confidence"] == pytest.approx(0.82)
    assert last["evidence"] == ["residual_z", "beta"]
    assert last["decision_id"] == res["decision_id"]
    assert isinstance(last["gate_failures"], list)
    assert "residual_z" in last["digest_facts"]

    # A different chart symbol moves the stored verdict to other_judges.
    last2, others2 = svc._judge_context(chart_symbol="ARKUSDT")
    assert last2 is None
    assert set(others2) == {"SOLUSDT"}

    wl = svc._watchlist_context(now_ms=int(time.time() * 1000))
    assert wl["available"] is True
    assert wl["count"] == len(wl["items"])
    assert list(wl["columns"]) == [
        "coin", "live_px", "z_24h", "z_24h_live", "c10", "c30", "beta", "rs_7d", "fund_8h_pct"
    ]
    assert list(wl["decoupled_columns"]) == ["coin", "corr10", "pct_7d", "vol_m", "type"]
    assert wl["decoupled_count"] == len(wl["decoupled_avoid"])
    for row in wl["items"]:
        assert len(row) == len(wl["columns"])
    for row in wl["decoupled_avoid"]:
        assert len(row) == len(wl["decoupled_columns"])


def test_copilot_tools_watchlist_and_judge_are_chat_only():
    assert "core_watchlist" in ROLE_TOOLS["copilot"]
    assert "last_judge_verdict" in ROLE_TOOLS["copilot"]
    assert "core_watchlist" not in ROLE_TOOLS["judge"]
    assert "last_judge_verdict" not in ROLE_TOOLS["judge"]

    deps = {
        "watchlist": {"items": [{"coin": "SOL", "beta": 1.6}], "decoupled_avoid": [{"coin": "X"}]},
        "last_judge": {"found": True, "symbol": "SOLUSDT", "action": "ENTER_LONG"},
        "other_judges": {"DOGEUSDT": {"found": True, "symbol": "DOGEUSDT", "action": "SKIP"}},
    }
    assert core_watchlist(deps) == {
        "items": [{"coin": "SOL", "beta": 1.6}],
        "decoupled_avoid": [{"coin": "X"}],
    }
    columnar = {
        "columns": ["coin", "beta"],
        "items": [["SOL", 1.6]],
        "decoupled_columns": ["coin", "corr10"],
        "decoupled_avoid": [["X", 0.1]],
    }
    assert core_watchlist({"watchlist": columnar}) == {
        "items": [{"coin": "SOL", "beta": 1.6}],
        "decoupled_avoid": [{"coin": "X", "corr10": 0.1}],
    }
    assert last_judge_verdict(deps)["symbol"] == "SOLUSDT"
    assert last_judge_verdict(deps, "SOLUSDT")["action"] == "ENTER_LONG"
    assert last_judge_verdict(deps, "DOGEUSDT")["action"] == "SKIP"
    missing = last_judge_verdict(deps, "ARKUSDT")
    assert missing["found"] is False
    assert missing["recent_verdict_symbols"] == ["DOGEUSDT", "SOLUSDT"]


def test_judge_chat_accepts_interval_and_copilot_context():
    j = Judge(
        model_spec="test",
        chat_model_override=TestModel(custom_output_text="Concise answer.", call_tools=[]),
        max_chat_chars=200,
    )
    watch = {
        "available": True,
        "count": 1,
        "items": [
            {
                "coin": "SOL",
                "live_px": 150.0,
                "z_24h": -1.2,
                "z_24h_live": -1.1,
                "c10": 0.81,
                "c30": 0.77,
                "beta": 1.55,
                "rs_7d": 2.1,
                "fund_8h_pct": 0.01,
            }
        ],
        "decoupled_count": 0,
        "decoupled_avoid": [],
    }
    verdict = {
        "found": True,
        "decision_id": 1,
        "symbol": "SOLUSDT",
        "ts_ms": 1_800_000_000_000,
        "status": "OBSERVED",
        "model": "test",
        "action": "ENTER_LONG",
        "confidence": 0.82,
        "evidence": ["residual_z", "beta"],
        "reason": "Negative residual z in BULL.",
        "gate_failures": [],
        "digest_facts": {"residual_z": -2.2, "beta": 1.65},
    }
    run = j.chat(
        "Explain the Judge verdict for SOLUSDT.",
        digest=make_digest(),
        chart_symbol="SOLUSDT",
        interval="1h",
        chart_brief={"interval": "1h", "available": True, "bars": 40, "last_close": 150.0},
        watchlist=watch,
        last_judge=verdict,
        other_judges={"DOGEUSDT": {"found": True, "symbol": "DOGEUSDT", "action": "SKIP"}},
    )
    assert run.reply.reply == "Concise answer."
    assert run.reply.interval == "1h"
    assert run.reply.chart_symbol == "SOLUSDT"
    assert run.reply.context_bytes < 4096

    with pytest.raises(ValueError, match="unsupported interval"):
        j.chat("Explain.", digest=make_digest(), interval="2m")

    for needle in ("chart_interval", "chart_brief", "core_watchlist", "last_judge_verdict"):
        assert needle in CHAT_INSTRUCTIONS


def test_chat_context_budget_with_populated_watchlist_and_judge():
    svc = build_service()
    svc.scan()
    svc.evaluate_symbol("SOLUSDT", auto_execute=False)
    # Worst case: full UI watchlist (8) + decoupled avoid (6) rows, columnar.
    watch = {
        "available": True,
        "count": 8,
        "columns": [
            "coin", "live_px", "z_24h", "z_24h_live", "c10", "c30", "beta", "rs_7d", "fund_8h_pct"
        ],
        "items": [
            [f"COIN{i}USDT", 10.1234 + i, -1.15 - i * 0.1, -1.23 - i * 0.1, 0.71, 0.72, 1.44, 1.55, 0.0123]
            for i in range(8)
        ],
        "decoupled_count": 6,
        "decoupled_columns": ["coin", "corr10", "pct_7d", "vol_m", "type"],
        "decoupled_avoid": [
            [f"DEC{i}USDT", 0.12, -3.4, 42.0, "ZERO-CORR"] for i in range(6)
        ],
    }
    judge = svc._judge_context(chart_symbol="SOLUSDT")[0]
    assert judge is not None and judge["found"] is True
    brief = {
        "symbol": "SOLUSDT",
        "interval": "1h",
        "available": True,
        "source": "closed_klines",
        "bars": 120,
        "window_hours": 120.0,
        "last_close": 150.0,
        "chg_1bar_pct": 0.2,
        "chg_24h_pct": 1.1,
        "chg_7d_pct": 4.0,
        "atr_pct": 1.3,
        "vol_vs_avg20": 1.2,
        "vs_ema20_pct": 0.6,
        "vs_ema60_pct": 1.4,
        "range_high": 160.0,
        "range_low": 140.0,
        "range_pos": 0.5,
        "range_pct": 14.3,
        "window_bars": 120,
        "as_of_ms": 1_800_000_000_000,
    }
    out = svc.chat_session.send(
        "Explain the Judge verdict for SOLUSDT on 1h.",
        symbol="SOLUSDT",
        digest=svc._digest_with_memory("SOLUSDT"),
        interval="1h",
        chart_brief=brief,
        watchlist=watch,
        last_judge=judge,
        other_judges={},
        scan={"available": True, "age_s": 1.0, "candidates_count": 2},
    )
    assert out["interval"] == "1h"
    assert out["context_bytes"] < 4096


def test_chat_without_market_data_reports_unavailable_brief():
    svc = build_service()
    svc.scan()
    # FakeMarketClient has no .request, so create_app builds with market_data=None.
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post(
            "/api/chat",
            json={"message": "check our core watchlist", "symbol": "SOLUSDT", "interval": "1h"},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        assert r.json()["interval"] == "1h"
        assert r.json()["context_bytes"] < 4096

    ctx = svc._chart_brief_context("SOLUSDT", "1h", None, 1_800_000_000_000)
    assert ctx is not None
    assert ctx["available"] is False
    assert ctx["reason"] == "market_data_unavailable"

    class Boom:
        def chart_brief(self, symbol, interval, *, now_ms=None):
            raise RuntimeError("boom")

    err = svc._chart_brief_context("SOLUSDT", "1h", Boom(), 1_800_000_000_000)
    assert err is not None and err["available"] is False
    assert err["reason"] == "chart_brief_failed"
    assert err["error"] == "RuntimeError"
