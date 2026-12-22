"""Offline tests for Benjamin$ A+ SMC-calibrated, closed-bar entry logic."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from itertools import pairwise

import pytest

from sika_x7_agent.api.app import UI_HTML_PATH

BASE_T = 1_700_000_000_000
IV_MS = 900_000
N = 48

DEMAND = {"dir": 1, "hi": 101.0, "lo": 99.5, "idx": 40, "born": 40}
SUPPLY = {"dir": -1, "hi": 100.0, "lo": 99.0, "idx": 40, "born": 40}


def _bar(
    t: int,
    *,
    o: float = 100.5,
    h: float = 101.0,
    low: float = 100.4,
    c: float = 100.8,
    v: float = 100.0,
    tbv: float | None = 50.0,
) -> dict[str, float | int | None]:
    return {"t": t, "o": o, "h": h, "l": low, "c": c, "v": v, "tbv": tbv}


def _long_bar(t: int, tbv: float | None = 60.0) -> dict[str, float | int | None]:
    return _bar(t, o=100.2, h=101.0, low=100.1, c=100.8, v=100.0, tbv=tbv)


def _short_bar(t: int, tbv: float | None = 40.0) -> dict[str, float | int | None]:
    return _bar(t, o=99.8, h=99.9, low=99.0, c=99.2, v=100.0, tbv=tbv)


def _fixture(n: int = N) -> dict:
    cs = [_bar(BASE_T + i * IV_MS) for i in range(n)]

    def snaps() -> list[dict]:
        return [{"trend": 0, "top": 120.0, "bot": 90.0, "obs": []} for _ in range(n)]

    return {
        "cs": cs,
        "tf": "15m",
        "cl": [c["c"] for c in cs],
        "vwapArr": [100.0] * n,
        "atrArr": [1.0] * n,
        "macdCfg": [12, 26, 9],
        "macdObj": {
            "macd": [0.0] * n,
            "signal": [0.0] * n,
            "hist": [0.0] * n,
        },
        "smcCfg": {"sw": 50, "it": 5, "eq": 3},
        "smcCtx": {
            "atr200": [1.0] * n,
            "sw": {"snaps": snaps()},
            "it": {"snaps": snaps()},
            "fvg": {"snaps": [[] for _ in range(n)]},
            "eq": {"snaps": [{"pools": [], "sweptDir": 0} for _ in range(n)]},
        },
    }


def _set_long_macd(fx: dict, idx: int) -> None:
    m = fx["macdObj"]
    m["macd"][idx - 1] = 1.0
    m["macd"][idx] = 1.2
    m["signal"][idx] = 0.8
    m["hist"][idx - 1] = 0.3
    m["hist"][idx] = 0.4


def _set_short_macd(fx: dict, idx: int) -> None:
    m = fx["macdObj"]
    m["macd"][idx - 1] = -1.0
    m["macd"][idx] = -1.2
    m["signal"][idx] = -0.8
    m["hist"][idx - 1] = -0.3
    m["hist"][idx] = -0.4


def _set_smc(
    fx: dict,
    idx: int,
    *,
    sw_trend: int = 1,
    it_trend: int = 1,
    top: float = 120.0,
    bot: float = 90.0,
    sw_obs: list[dict] | None = None,
    it_obs: list[dict] | None = None,
    swept: int = 0,
) -> None:
    smc = fx["smcCtx"]
    smc["sw"]["snaps"][idx] = {
        "trend": sw_trend,
        "top": top,
        "bot": bot,
        "obs": list(sw_obs or []),
    }
    smc["it"]["snaps"][idx] = {
        "trend": it_trend,
        "top": top,
        "bot": bot,
        "obs": list(it_obs or []),
    }
    smc["eq"]["snaps"][idx]["sweptDir"] = swept


def _long_at(fx: dict, idx: int, *, tbv: float | None = 60.0, **smc: object) -> None:
    fx["cs"][idx] = _long_bar(BASE_T + idx * IV_MS, tbv=tbv)
    fx["cl"][idx] = fx["cs"][idx]["c"]
    _set_long_macd(fx, idx)
    _set_smc(fx, idx, **smc)


def _short_at(fx: dict, idx: int, *, tbv: float | None = 40.0, **smc: object) -> None:
    fx["cs"][idx] = _short_bar(BASE_T + idx * IV_MS, tbv=tbv)
    fx["cl"][idx] = fx["cs"][idx]["c"]
    _set_short_macd(fx, idx)
    _set_smc(fx, idx, **smc)


def _eval(fx: dict, *, with_pre: bool = True) -> dict:
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    match = re.search(r'<script id="chart-math">(.*?)</script>', html, re.S)
    assert match is not None
    script = (
        match.group(1)
        + """
const fx = JSON.parse(process.argv[1]);
const pre = fx.with_pre ? {
  cl: fx.cl, macdObj: fx.macdObj, atrArr: fx.atrArr, vwapArr: fx.vwapArr,
  smcCtx: fx.smcCtx, smcCfg: fx.smcCfg,
} : null;
const r = SikaCore.evalBenjamin(fx.cs, fx.tf, pre, fx.macdCfg);
const ser = v => JSON.parse(JSON.stringify(v));
const markers = [];
for (let i = 0; i < r.markers.length; i++) {
  if (r.markers[i]) markers.push({ i, ...ser(r.markers[i]) });
}
console.log(JSON.stringify({ count: r.count, markers, live: ser(r.live) }));
"""
    )
    payload = dict(fx, with_pre=with_pre)
    proc = subprocess.run(
        ["node", "-e", script, json.dumps(payload)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_forming_bar_preview_is_not_marked_and_closed_bar_fires_once():
    # Only the forming bar satisfies all six checks: preview shows 6/6, no marker.
    fx = _fixture()
    _long_at(fx, N - 1, sw_obs=[DEMAND])
    out = _eval(fx)
    assert out["count"] == 0
    assert out["markers"] == []
    live = out["live"]
    assert live["status"] == "FLAT" and live["side"] is None
    assert live["barT"] == BASE_T + (N - 1) * IV_MS
    assert live["checks"]["scoreL"] == 6 and live["checks"]["isLong"] is True
    assert live["checks"]["locL"] is True and live["checks"]["structL"] is True

    # Closed bar (n-2) fires once; the forming bar only drives the preview checks.
    fx = _fixture()
    _long_at(fx, N - 2, sw_obs=[DEMAND])
    out = _eval(fx)
    assert out["count"] == 1
    marker = out["markers"][0]
    assert marker["i"] == N - 2 and marker["side"] == "LONG"
    assert marker["checks"]["scoreL"] == 6
    assert marker["checks"]["zp"] == pytest.approx(36.0)
    assert marker["checks"]["buyPct"] == pytest.approx(60.0)
    live = out["live"]
    assert live["status"] == "LONG" and live["side"] == "LONG"
    assert live["recent"] is False
    assert live["barT"] == BASE_T + (N - 2) * IV_MS
    assert live["checks"]["buyPct"] == pytest.approx(50.0)  # forming-bar preview


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_aligned_demand_long_and_premium_supply_short_fire():
    fx = _fixture()
    _long_at(fx, N - 2, it_obs=[DEMAND], sw_trend=1, it_trend=1, top=120.0, bot=90.0)
    out = _eval(fx)
    assert out["count"] == 1
    m = out["markers"][0]
    assert m["side"] == "LONG" and m["checks"]["scoreL"] == 6
    c = m["checks"]
    assert c["aboveVwap"] and c["touchHoldL"] and c["buyBull"] and c["macdUp"]
    assert c["inDisc"] and c["atDemand"] and not c["atSupply"]
    assert c["locL"] and c["structL"] and c["zp"] == pytest.approx(36.0)

    fx = _fixture()
    _short_at(fx, N - 2, it_obs=[SUPPLY], sw_trend=-1, it_trend=-1, top=110.0, bot=80.0)
    out = _eval(fx)
    assert out["count"] == 1
    m = out["markers"][0]
    assert m["side"] == "SHORT" and m["checks"]["scoreS"] == 6
    c = m["checks"]
    assert c["belowVwap"] and c["bounceRejS"] and c["buyBear"] and c["macdDn"]
    assert c["inPrem"] and c["atSupply"] and not c["atDemand"]
    assert c["locS"] and c["structS"] and c["zp"] == pytest.approx(64.0)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_internal_reversal_requires_the_correct_half_and_zone():
    fx = _fixture()
    _long_at(fx, N - 1, it_obs=[DEMAND], sw_trend=-1, it_trend=1, top=120.0, bot=90.0)
    c = _eval(fx)["live"]["checks"]
    assert c["scoreL"] == 6 and c["locL"] and c["structL"] and c["isLong"] is True

    fx = _fixture()
    _short_at(fx, N - 1, it_obs=[SUPPLY], sw_trend=1, it_trend=-1, top=110.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["scoreS"] == 6 and c["locS"] and c["structS"] and c["isShort"] is True

    # An internal bullish reversal needs a discount demand zone, not premium.
    fx = _fixture()
    _long_at(fx, N - 1, it_obs=[DEMAND], sw_trend=-1, it_trend=1, top=110.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["atDemand"] and c["inPrem"] and not c["locL"] and not c["structL"]
    assert c["scoreL"] == 4 and c["isLong"] is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_premium_long_and_discount_short_are_blocked():
    # Premium long with bullish structure but no demand zone/zone in premium: blocked.
    fx = _fixture()
    _long_at(fx, N - 1, sw_trend=1, it_trend=1, top=110.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["inPrem"] and c["structL"] and not c["locL"]
    assert c["scoreL"] == 5 and c["isLong"] is False

    # Even a demand zone in premium does not override the premium/discount half.
    fx = _fixture()
    _long_at(fx, N - 1, it_obs=[DEMAND], sw_trend=1, it_trend=1, top=110.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["inPrem"] and c["atDemand"] and not c["locL"]
    assert c["scoreL"] == 5 and c["isLong"] is False

    # Discount long with an opposing supply zone is blocked.
    fx = _fixture()
    _long_at(fx, N - 1, it_obs=[DEMAND, SUPPLY], sw_trend=1, it_trend=1)
    c = _eval(fx)["live"]["checks"]
    assert c["inDisc"] and c["atDemand"] and c["atSupply"] and not c["locL"]
    assert c["scoreL"] == 5 and c["isLong"] is False

    # Discount long against bearish swing/internal structure is blocked.
    fx = _fixture()
    _long_at(fx, N - 1, it_obs=[DEMAND], sw_trend=-1, it_trend=-1)
    c = _eval(fx)["live"]["checks"]
    assert c["locL"] and not c["structL"] and c["scoreL"] == 5
    assert c["isLong"] is False

    # Short in discount without a supply zone is blocked; adding demand also blocks.
    fx = _fixture()
    _short_at(fx, N - 1, sw_trend=-1, it_trend=-1, top=120.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["inDisc"] and not c["inPrem"] and c["structS"] and not c["locS"]
    assert c["scoreS"] == 5 and c["isShort"] is False

    fx = _fixture()
    _short_at(fx, N - 1, it_obs=[DEMAND], sw_trend=-1, it_trend=-1, top=120.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["inDisc"] and c["atDemand"] and not c["locS"] and c["scoreS"] == 5
    assert c["isShort"] is False

    # Counter-swing short in premium (bullish swing/structure) is blocked.
    fx = _fixture()
    _short_at(fx, N - 1, it_obs=[SUPPLY], sw_trend=1, it_trend=1, top=110.0, bot=80.0)
    c = _eval(fx)["live"]["checks"]
    assert c["inPrem"] and c["locS"] and not c["structS"] and c["scoreS"] == 5
    assert c["isShort"] is False


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_strict_macd_and_missing_taker_buy_fail_safely():
    # Equality MACD == signal is not a strict bullish turn.
    fx = _fixture()
    _long_at(fx, N - 1, sw_obs=[DEMAND])
    fx["macdObj"]["signal"][N - 1] = fx["macdObj"]["macd"][N - 1]
    c = _eval(fx)["live"]["checks"]
    assert c["macdUp"] is False and c["scoreL"] == 5 and c["isLong"] is False

    # Equal histogram bars also fail the strict momentum-turn condition.
    fx = _fixture()
    _long_at(fx, N - 1, sw_obs=[DEMAND])
    fx["macdObj"]["hist"][N - 1] = fx["macdObj"]["hist"][N - 2]
    c = _eval(fx)["live"]["checks"]
    assert c["macdUp"] is False and c["scoreL"] == 5 and c["isLong"] is False

    # Missing taker-buy volume is reported as N/A and cannot satisfy Buy > 55%.
    fx = _fixture()
    _long_at(fx, N - 1, tbv=None, sw_obs=[DEMAND])
    c = _eval(fx)["live"]["checks"]
    assert c["buyPct"] is None and c["buyBull"] is False
    assert c["scoreL"] == 5 and c["isLong"] is False

    fx = _fixture()
    _long_at(fx, N - 2, tbv=None, sw_obs=[DEMAND])
    out = _eval(fx)
    assert out["count"] == 0 and out["markers"] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_same_side_signals_respect_eight_bar_cooldown():
    fx = _fixture(n=55)
    for i in range(35, 54):
        fx["cs"][i] = _long_bar(BASE_T + i * IV_MS)
        fx["cl"][i] = fx["cs"][i]["c"]
    m = fx["macdObj"]
    for i in range(55):
        m["macd"][i] = 1.0 + i * 0.01
        m["signal"][i] = 0.5
        m["hist"][i] = 0.2 + i * 0.005
    for i in range(55):
        _set_smc(fx, i, sw_trend=1, it_trend=1, sw_obs=[DEMAND])
    out = _eval(fx)
    indices = [m["i"] for m in out["markers"]]
    assert indices == [35, 43, 51]
    assert all(m["side"] == "LONG" for m in out["markers"])
    assert out["count"] == 3
    assert all(b - a >= 8 for a, b in pairwise(indices))


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_eval_benjamin_builds_smc_context_when_pre_is_absent():
    fx = _fixture(n=80)
    out = _eval(fx, with_pre=False)
    assert out["count"] == 0 and out["markers"] == []
    assert out["live"]["status"] == "FLAT"
    assert out["live"]["checks"] is not None


def test_benjamin_engine_retained_with_empty_reserved_card():
    html = UI_HTML_PATH.read_text(encoding="utf-8")

    # The Benjamin display (label, A+/Long/Short rule chips, checks, MTF radar)
    # is removed; only the blank card shell remains for future YouTube embeds.
    for legacy_ui in (
        "Six checks required on a closed bar (8-bar cooldown per side)",
        "A+ fires on closed candles only; the checks row previews the forming bar",
        "SMC Disc+Demand",
        "SMC Prem+Supply",
        "benjamin$",
        "A+ Long",
        "A+ Short",
        "Scan All TFs",
        "ben-top",
        "ben-rules",
        "ben-chk",
        "ben-mtf",
        "bBenScan",
        "benChk",
        "benMtf",
        "benNow",
        "renderBenjaminUI",
        "scanBenjaminMTF",
        "maybeNotifyBenjamin",
    ):
        assert legacy_ui not in html, legacy_ui
    # Shared btc_lord media card replaces the old reserved empty shell.
    assert '<div class="ben-bar mono" id="benBar" data-media-mode="flag" data-mood="groove" aria-label="btc_lord media card">' in html
    assert 'id="benFlagCv"' in html and 'id="benBotImg"' in html
    assert 'id="benBotAnchor"' in html and 'id="benGear"' in html and 'id="benPop"' in html
    assert 'id="benVidPane"' in html and 'id="benMusPane"' in html
    assert '<script id="ben-media">' in html

    # Pure engine math stays available, including its SMC context inputs.
    assert "locL = inDisc && !atSupply && (atDemand || sweepL)" in html
    assert "locS = inPrem && !atDemand && (atSupply || sweepS)" in html
    assert "const smc = pre?.smcCtx || buildSmcContext(cs, pre?.smcCfg" in html
    assert "${S.smcCfg.sw},${S.smcCfg.it},${S.smcCfg.eq}" in html
    assert "tbv: a[9] != null && isFinite(+a[9]) ? +a[9] : null" in html
    assert "+a[5]*0.6" not in html


def test_timeframes_and_indicator_controls_moved_into_smc_card():
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    smc_markup = html[html.index('<div class="smc-bar mono" id="smcBar">') : html.index('<div class="ben-bar mono" id="benBar"')]
    for control in ('id="tfbar"', 'id="tfs"', 'id="tType"', 'id="tVol"', 'id="tMacd"', 'id="tRsi"', 'id="bEmaSheet"', 'id="tBoll"', 'id="tVwap"'):
        assert control in smc_markup, control

    dock_markup = html[html.index('<div class="dock">') : html.index('</div>', html.index('<div class="dock">'))]
    for control in ('id="tRisk"', 'id="tSmc"', 'id="bCol"', 'id="bTheme"', 'id="bWarm"'):
        assert control in dock_markup, control
    for moved in ('id="tVol"', 'id="tMacd"', 'id="tRsi"', 'id="bEmaSheet"', 'id="tBoll"', 'id="tVwap"'):
        assert moved not in dock_markup, moved

    # SMC card carries the controls, so it opens on load regardless of stored state.
    assert "S.smc = true;" in html
    assert "S.benjamin = true;" in html
    assert "benjamin: true, smc: true" in html
