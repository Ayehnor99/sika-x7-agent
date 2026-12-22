"""Offline tests for closed-bar SMC chart structure parity, tools, routes and chat."""
from __future__ import annotations

import json
import math
import random
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import UI_HTML_PATH, create_app
from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
from sika_x7_agent.indicators import INTERVAL_MS
from sika_x7_agent.judge.agent import CHAT_INSTRUCTIONS, Judge
from sika_x7_agent.market_data import MarketData
from sika_x7_agent.perception.smc import (
    build_chart_structure_snapshot,
    calc_atr_rma,
    causal_eq_stream,
    causal_fvg_stream,
    causal_structure_stream,
)
from sika_x7_agent.tools.read_tools import ROLE_TOOLS, smc_structure
from tests.helpers import make_digest
from tests.test_api import API_KEY, auth_headers, build_service

_H1 = INTERVAL_MS["1h"]
_BASE = 1_700_000_000_000


def _seed21_bars(n: int = 600) -> list[dict[str, float]]:
    """Deterministic wave/gap series exercising OB, FVG, EQH/EQL and CHoCH."""
    rng = random.Random(21)
    bars: list[dict[str, float]] = []
    prev = 100.0
    for i in range(n):
        base = 100 + 12 * math.sin(i / 35.0) + i * 0.03
        o = prev + rng.uniform(-0.25, 0.25)
        if i % 31 == 4:
            o += rng.choice([-1.5, 1.5])
        c = max(base + rng.uniform(-1.2, 1.2), 20)
        h = max(o, c) + abs(rng.gauss(0, 0.55))
        low = min(o, c) - abs(rng.gauss(0, 0.55))
        if i % 29 in (0, 5):
            h = round(base + 10 + 2 * math.sin(i / 90.0), 1)
            if h < max(o, c):
                h = max(o, c) + 0.2
        ts = _BASE + i * _H1
        bars.append(
            {
                "ts": float(ts),
                "o": round(o, 4),
                "h": round(h, 4),
                "l": round(low, 4),
                "c": round(c, 4),
                "v": 100.0,
                "ct": float(ts + _H1 - 1),
            }
        )
        prev = c
    return bars


def _kline_rows(bars: list[dict[str, float]]) -> list[list]:
    return [
        [
            int(b["ts"]),
            str(b["o"]),
            str(b["h"]),
            str(b["l"]),
            str(b["c"]),
            str(b["v"]),
            int(b["ct"]),
        ]
        for b in bars
    ]


class FakeSMCRequest:
    def __init__(self, rows: list[list], *, fail: bool = False) -> None:
        self.rows = rows
        self.fail = fail
        self.calls: list[tuple[str, dict]] = []

    def request(self, path: str, params: dict | None = None):
        assert path in PUBLIC_WHITELIST, path
        p = dict(params or {})
        self.calls.append((path, p))
        if self.fail:
            raise RuntimeError("upstream unavailable")
        if path == "/fapi/v1/klines":
            return self.rows
        raise AssertionError(f"unexpected path {path}")


# -- SMC engine parity with UI SikaCore.buildSmcContext --------------------


def test_smc_streams_match_frontend_reference_values():
    bars = _seed21_bars()
    atr = calc_atr_rma(bars, 200)

    it = causal_structure_stream(bars, atr, 5)
    assert it["trend"] == -1
    assert it["obs"] == [
        {"dir": 1, "hi": 94.9018, "lo": 91.403, "idx": 175, "born": 179},
        {"dir": 1, "hi": 100.2382, "lo": 99.2998, "idx": 394, "born": 400},
    ]
    sw = causal_structure_stream(bars, atr, 50)
    assert sw["trend"] == -1
    assert sw["top"] == 135.5 and sw["top_i"] == 498
    assert sw["bot"] == 97.4862 and sw["bot_i"] == 380
    assert sw["obs"] == []
    last_ev = sorted(it["events"] + sw["events"], key=lambda e: e["x1"])[-1]
    assert last_ev["kind"] == "CHoCH" and last_ev["dir"] == -1
    assert last_ev["level"] == 124.1458 and last_ev["x1"] == 518

    assert causal_fvg_stream(bars) == [
        {"dir": -1, "top": 107.0987, "bot": 106.2445, "idx": 593, "born": 594}
    ]

    eq = causal_eq_stream(bars, atr, size=3, thr=0.12)
    assert eq["swept_dir"] == 0
    assert eq["sweeps"], "expected historical EQ pool sweeps in fixture"
    assert all(s["outcome"] in ("reclaimed", "rejected", "broken") for s in eq["sweeps"])
    assert [(p["kind"], p["x0"], p["x1"]) for p in eq["pools"]] == [
        ("EQL", 164, 175),
        ("EQL", 380, 383),
        ("EQL", 383, 387),
        ("EQH", 493, 498),
    ]
    assert [round(p["level"], 6) for p in eq["pools"]] == [
        91.51045,
        97.50505,
        97.611,
        135.4,
    ]

    snap = build_chart_structure_snapshot(bars, "solusdt", "1h")
    assert snap["symbol"] == "SOLUSDT"
    assert snap["interval"] == "1h"
    assert snap["available"] is True
    assert snap["source"] == "closed_klines"
    assert snap["closed_bars_only"] is True
    assert snap["bars"] == 600
    assert snap["as_of_ms"] == _BASE + 599 * _H1
    assert snap["closed_at_ms"] == _BASE + 600 * _H1 - 1
    assert snap["last_close"] == pytest.approx(106.4468)
    assert snap["config"] == {
        "swing_len": 50,
        "internal_len": 5,
        "eq_len": 3,
        "eq_thr": 0.12,
    }
    assert snap["swing_trend"] == "bear" and snap["internal_trend"] == "bear"
    assert snap["counts"] == {"ob": 2, "fvg": 1, "eq_pools": 4}
    assert snap["order_blocks"] == [
        {
            "stream": "internal",
            "dir": "bull",
            "lo": 99.2998,
            "hi": 100.2382,
            "born_bars_ago": 199,
        },
        {
            "stream": "internal",
            "dir": "bull",
            "lo": 91.403,
            "hi": 94.9018,
            "born_bars_ago": 420,
        },
    ]
    assert snap["fvgs"] == [
        {"dir": "bear", "top": 107.0987, "bot": 106.2445, "age_bars": 5}
    ]
    assert snap["eq_pools"] == [
        {"kind": "EQH", "level": 135.4, "born_bars_ago": 101},
        {"kind": "EQL", "level": 97.611, "born_bars_ago": 212},
        {"kind": "EQL", "level": 97.505, "born_bars_ago": 216},
        {"kind": "EQL", "level": 91.5105, "born_bars_ago": 424},
    ]
    assert snap["inside_ob"] is None
    assert snap["inside_fvg"] == {"dir": "bear", "top": 107.0987, "bot": 106.2445}
    assert snap["eq_swept"] is None
    assert len(snap["eq_swept_recent"]) == 3
    assert all("outcome" in s and "bars_ago" in s for s in snap["eq_swept_recent"])
    last_sweep = eq["sweeps"][-1]
    assert snap["eq_swept_recent"][0] == {
        "kind": last_sweep["kind"],
        "level": round(last_sweep["level"], 4) if abs(last_sweep["level"]) >= 1 else float(f"{last_sweep['level']:.6g}"),
        "outcome": last_sweep["outcome"],
        "bars_ago": 599 - last_sweep["idx"],
    }
    assert snap["reaction"] == "Filling Bear FVG"
    assert snap["last_break"] == {
        "kind": "CHoCH",
        "dir": "bear",
        "level": 124.1458,
        "stream": "internal",
        "bars_ago": 81,
    }
    assert snap["swing_high"] == 135.5
    assert snap["swing_low"] == 97.4862
    assert snap["equilibrium"] == 116.4931
    assert snap["zone"] == "discount"
    assert snap["zone_pct"] == 23.6
    assert snap["swing_high_label"] == "Strong High"
    assert snap["swing_low_label"] == "Weak Low"
    assert "closed bars" in snap["note"]

    blob = json.dumps(snap, allow_nan=False)
    assert len(blob) < 3000
    for raw_key in ("candles", "klines", "series", "closes", "ohlcv"):
        assert raw_key not in snap


def test_smc_snapshot_handles_short_history_and_flat_input():
    assert build_chart_structure_snapshot([], "BTCUSDT", "1h") == {
        "symbol": "BTCUSDT",
        "interval": "1h",
        "available": False,
        "reason": "not_enough_closed_bars",
        "bars": 0,
    }
    one = build_chart_structure_snapshot(_seed21_bars(1), "BTCUSDT", "1h")
    assert one["available"] is False and one["bars"] == 1
    short = build_chart_structure_snapshot(_seed21_bars(10), "BTCUSDT", "1h")
    assert short["available"] is True
    assert short["bars"] == 10
    assert short["order_blocks"] == [] and short["eq_pools"] == []
    assert short["last_break"] is None
    assert "zone" not in short
    flat = [dict(b, o=100.0, h=101.0, l=99.0, c=100.0) for b in _seed21_bars(30)]
    flat_snap = build_chart_structure_snapshot(flat, "BTCUSDT", "1h")
    assert flat_snap["available"] is True
    json.dumps(flat_snap, allow_nan=False)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_smc_streams_match_frontend_sika_core_js_across_prefixes():
    """Run the UI's own SikaCore JS in Node and require stream parity."""
    bars = _seed21_bars(600)
    lens = [55, 120, 178, 300, 450, 519, 595, 600]
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r'<script id="chart-math">(.*?)</script>', html, re.S)
    assert match is not None
    js_bars = [
        {
            "t": int(b["ts"]),
            "o": b["o"],
            "h": b["h"],
            "l": b["l"],
            "c": b["c"],
            "v": b["v"],
        }
        for b in bars
    ]
    script = (
        match.group(1)
        + """
const bars = JSON.parse(process.argv[1]);
const lens = JSON.parse(process.argv[2]);
const strip = e => ({kind: e.kind, dir: e.dir, level: e.level, x0: e.x0, x1: e.x1,
  ob: {dir: e.ob.dir, hi: e.ob.hi, lo: e.ob.lo, idx: e.ob.idx, born: e.ob.born}});
const pack = (latest, allEvents) => ({trend: latest.trend, top: latest.top, bot: latest.bot,
  topI: latest.topI, botI: latest.botI, obs: latest.obs, events: allEvents.map(strip)});
const out = {};
for (const L of lens) {
  const cs = bars.slice(0, L);
  const ctx = SikaCore.buildSmcContext(cs, {sw: 50, it: 5, eq: 3});
  out[L] = {
    atr: ctx.atr200[ctx.atr200.length - 1],
    sw: pack(ctx.sw.latest, ctx.sw.events),
    it: pack(ctx.it.latest, ctx.it.events),
    fvg: ctx.fvg.latest,
    eq: {pools: ctx.eq.latest.pools, sweptDir: ctx.eq.latest.sweptDir, history: ctx.eq.history},
  };
}
console.log(JSON.stringify(out));
"""
    )
    proc = subprocess.run(
        ["node", "-e", script, json.dumps(js_bars), json.dumps(lens)],
        capture_output=True,
        text=True,
        check=True,
    )
    js = json.loads(proc.stdout)
    for length in lens:
        sub = bars[:length]
        atr = calc_atr_rma(sub, 200)
        sw = causal_structure_stream(sub, atr, 50)
        it = causal_structure_stream(sub, atr, 5)
        eq = causal_eq_stream(sub, atr, size=3, thr=0.12)
        fvg = causal_fvg_stream(sub)
        ref = js[str(length)]
        assert ref["atr"] == pytest.approx(atr[-1], rel=1e-12, abs=1e-12)
        for name, py_stream in (("sw", sw), ("it", it)):
            js_stream = ref[name]
            assert py_stream["trend"] == js_stream["trend"], (length, name)
            assert py_stream["top_i"] == js_stream["topI"], (length, name)
            assert py_stream["bot_i"] == js_stream["botI"], (length, name)
            for key in ("top", "bot"):
                if py_stream[key] is None or js_stream[key] is None:
                    assert py_stream[key] == js_stream[key], (length, name, key)
                else:
                    assert py_stream[key] == pytest.approx(
                        js_stream[key], rel=1e-12, abs=1e-12
                    )
            assert len(py_stream["obs"]) == len(js_stream["obs"]), (length, name)
            for a, b in zip(py_stream["obs"], js_stream["obs"], strict=True):
                for key in ("dir", "hi", "lo", "idx", "born"):
                    assert a[key] == pytest.approx(b[key], rel=1e-12, abs=1e-12)
            assert len(py_stream["events"]) == len(js_stream["events"]), (length, name)
            for a, b in zip(py_stream["events"], js_stream["events"], strict=True):
                assert a["kind"] == b["kind"] and a["dir"] == b["dir"]
                for key in ("level", "x0", "x1"):
                    assert a[key] == pytest.approx(b[key], rel=1e-12, abs=1e-12)
                for key in ("dir", "hi", "lo", "idx", "born"):
                    assert a["ob"][key] == pytest.approx(b["ob"][key], rel=1e-12, abs=1e-12)
        assert len(fvg) == len(ref["fvg"]), length
        for a, b in zip(fvg, ref["fvg"], strict=True):
            for key in ("dir", "top", "bot", "idx", "born"):
                assert a[key] == pytest.approx(b[key], rel=1e-12, abs=1e-12)
        assert eq["swept_dir"] == ref["eq"]["sweptDir"], length
        for list_name in ("pools", "history"):
            a_list, b_list = eq[list_name], ref["eq"][list_name]
            assert len(a_list) == len(b_list), (length, list_name)
            for a, b in zip(a_list, b_list, strict=True):
                for key in ("dir", "level", "x0", "x1"):
                    assert a[key] == pytest.approx(b[key], rel=1e-12, abs=1e-12)
                assert a["kind"] == b["kind"]


# -- MarketData closed-bar fetch and API -----------------------------------


def test_market_data_smc_structure_drops_forming_bar_and_uses_closed_bars():
    bars = _seed21_bars()
    forming_ts = int(_BASE + 600 * _H1)
    rows = _kline_rows(bars)
    rows.append(
        [forming_ts, "1", "9999", "0.1", "9999", "999999", forming_ts + _H1 - 1]
    )
    now_ms = forming_ts + 500
    fake = FakeSMCRequest(rows)
    md = MarketData(fake)

    snap = md.smc_structure("solusdt", "1h", now_ms=now_ms)
    assert snap["available"] is True
    assert snap["symbol"] == "SOLUSDT"
    assert snap["bars"] == 600
    assert snap["as_of_ms"] == _BASE + 599 * _H1
    assert snap["last_close"] == pytest.approx(106.4468)
    assert snap["counts"] == {"ob": 2, "fvg": 1, "eq_pools": 4}
    assert fake.calls == [
        ("/fapi/v1/klines", {"symbol": "SOLUSDT", "interval": "1h", "limit": 1000})
    ]

    # Cached repeat does not call upstream again.
    assert md.smc_structure("SOLUSDT", "1h", now_ms=now_ms)["reaction"] == "Filling Bear FVG"
    assert len(fake.calls) == 1

    with pytest.raises(ValueError, match="unsupported interval"):
        md.smc_structure("SOLUSDT", "2m")
    with pytest.raises(RuntimeError, match="upstream unavailable"):
        MarketData(FakeSMCRequest(rows, fail=True)).smc_structure("SOLUSDT", "1h")


def test_smc_structure_tool_is_copilot_only_and_validates_loader():
    for role in ("judge", "skeptic"):
        assert "smc_structure" not in ROLE_TOOLS[role]
    assert "smc_structure" in ROLE_TOOLS["copilot"]

    snap = {"symbol": "SOLUSDT", "interval": "1h", "available": True, "counts": {"ob": 0}}
    deps = {"chart_symbol": "SOLUSDT", "interval": "1h", "smc_structure": snap}
    assert smc_structure(deps) == snap
    assert smc_structure(deps, "SOLUSDT", "1h") == snap

    calls: list[tuple[str, str]] = []

    def loader(sym: str, iv: str) -> dict:
        calls.append((sym, iv))
        return {"symbol": sym, "interval": iv, "available": True, "fvgs": []}

    deps["structure_loader"] = loader
    assert smc_structure(deps, "dogeusdt", "4h") == {
        "symbol": "DOGEUSDT",
        "interval": "4h",
        "available": True,
        "fvgs": [],
    }
    assert calls == [("DOGEUSDT", "4h")]

    assert smc_structure({}, None, "1h")["reason"] == "no_symbol"
    assert smc_structure({"chart_symbol": "SOLUSDT"}, None, None)["reason"] == "no_interval"
    assert smc_structure(deps, "bad sym", "1h")["reason"] == "invalid_symbol"
    assert smc_structure(deps, "SOLUSDT", "2m")["reason"] == "unsupported_interval"

    def boom(*_args):
        raise RuntimeError("boom")

    err = smc_structure(
        {"structure_loader": boom, "chart_symbol": "SOLUSDT", "interval": "1h"}
    )
    assert err["available"] is False and err["reason"] == "structure_failed"
    offline = smc_structure({"chart_symbol": "SOLUSDT", "interval": "1h"})
    assert offline["available"] is False and offline["reason"] == "market_data_unavailable"


def test_orchestrator_preloads_and_degrades_smc_structure():
    bars = _seed21_bars()
    forming_ts = int(_BASE + 600 * _H1)
    rows = _kline_rows(bars)
    rows.append(
        [forming_ts, "1", "9999", "0.1", "9999", "999999", forming_ts + _H1 - 1]
    )
    now_ms = forming_ts + 500
    md = MarketData(FakeSMCRequest(rows))
    svc = build_service()
    svc.scan()

    ctx = svc._smc_structure_context("SOLUSDT", "1h", md, now_ms)
    assert ctx is not None and ctx["available"] is True
    assert ctx["reaction"] == "Filling Bear FVG"
    assert ctx["counts"] == {"ob": 2, "fvg": 1, "eq_pools": 4}
    assert svc.market_structure(
        "SOLUSDT", "1h", market_data=md, now_ms=now_ms
    ) == ctx
    assert svc._smc_structure_context("SOLUSDT", "1h", None, now_ms) == {
        "symbol": "SOLUSDT",
        "interval": "1h",
        "available": False,
        "reason": "market_data_unavailable",
    }

    class Boom:
        def smc_structure(self, *_args, **_kwargs):
            raise RuntimeError("boom")

    bad = svc._smc_structure_context("SOLUSDT", "1h", Boom(), now_ms)
    assert bad is not None and bad["available"] is False
    assert bad["reason"] == "structure_failed" and bad["error"] == "RuntimeError"

    class NonDict:
        def smc_structure(self, *_args, **_kwargs):
            return []

    nd = svc._smc_structure_context("SOLUSDT", "1h", NonDict(), now_ms)
    assert nd is not None and nd["available"] is False
    assert nd["reason"] == "structure_unavailable"

    # chat() preloads the current chart SMC snapshot and exposes a loader.
    captured: dict = {}
    orig_send = svc.chat_session.send

    def spy(message, **kwargs):
        captured.update(kwargs)
        return orig_send(message, **kwargs)

    svc.chat_session.send = spy  # type: ignore[method-assign]
    out = svc.chat(
        "Read the SMC structure on my chart.",
        symbol="SOLUSDT",
        interval="1h",
        market_data=md,
        now_ms=now_ms,
    )
    assert out["reply"]
    assert out["context_bytes"] < 4096
    assert captured["smc_structure"]["available"] is True
    assert captured["smc_structure"]["reaction"] == "Filling Bear FVG"
    assert callable(captured["structure_loader"])
    assert captured["structure_loader"]("SOLUSDT", "1h")["available"] is True


def test_chat_model_can_call_smc_structure_tool_end_to_end():
    snap = {
        "symbol": "SOLUSDT",
        "interval": "1h",
        "available": True,
        "counts": {"ob": 2, "fvg": 1, "eq_pools": 4},
        "reaction": "Filling Bear FVG",
    }
    called: list[tuple[str, str]] = []

    def loader(sym: str, iv: str) -> dict:
        called.append((sym, iv))
        return {"symbol": sym, "interval": iv, "available": True}

    j = Judge(
        model_spec="test",
        chat_model_override=TestModel(custom_output_text="SMC read.", call_tools=["smc_structure"]),
        max_chat_chars=160,
    )
    run = j.chat(
        "Read OB/FVG/EQH on the chart.",
        digest=make_digest(),
        chart_symbol="SOLUSDT",
        interval="1h",
        smc_structure=snap,
        structure_loader=loader,
    )
    assert run.reply.reply == "SMC read."
    assert run.reply.requests >= 2
    returned = [
        part
        for msg in run.new_messages
        for part in getattr(msg, "parts", [])
        if isinstance(part, ToolReturnPart) and part.tool_name == "smc_structure"
    ]
    assert returned and returned[0].content == snap
    assert called == []  # preloaded current-chart snapshot served without refetch
    for needle in ("smc_structure", "order blocks", "EQH/EQL", "forming candle excluded"):
        assert needle in CHAT_INSTRUCTIONS


def test_structure_api_route_auth_validation_and_failures():
    rows = _kline_rows(_seed21_bars())
    svc = build_service()
    md = MarketData(FakeSMCRequest(rows))
    app = create_app(svc, api_key=API_KEY, market_data=md)
    path = "/api/market/structure?symbol=SOLUSDT&interval=1h"
    with TestClient(app) as c:
        assert c.get(path).status_code == 401
        assert c.get(
            "/api/market/structure?symbol=SOLUSDT&interval=2m", headers=auth_headers()
        ).status_code == 422
        assert c.get(
            "/api/market/structure?symbol=solusdt&interval=1h", headers=auth_headers()
        ).status_code == 422
        # Client-supplied click context cannot alter server time or fetch bars.
        r_default = c.get(
            "/api/market/structure?symbol=SOLUSDT", headers=auth_headers()
        )
        assert r_default.status_code == 200
        assert r_default.json()["interval"] == "4h"

        r = c.get(path, headers=auth_headers())
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["available"] is True
        assert body["symbol"] == "SOLUSDT" and body["interval"] == "1h"
        assert body["source"] == "closed_klines"
        assert body["counts"] == {"ob": 2, "fvg": 1, "eq_pools": 4}
        assert body["order_blocks"] and body["fvgs"] and body["eq_pools"]
        assert body["reaction"] == "Filling Bear FVG"

    app_off = create_app(svc, api_key=API_KEY, market_data=None)
    with TestClient(app_off) as c:
        assert c.get(path, headers=auth_headers()).status_code == 503

    app_fail = create_app(
        svc, api_key=API_KEY, market_data=MarketData(FakeSMCRequest(rows, fail=True))
    )
    with TestClient(app_fail) as c:
        rf = c.get(path, headers=auth_headers())
        assert rf.status_code == 502 and rf.json()["detail"] == "market_data_failed"


def test_ui_exposes_smc_prompt():
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    assert "SMC / OB-FVG" in html
    assert "order blocks, FVGs, EQH/EQL pools" in html
