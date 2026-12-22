"""Static + Node checks for the Risk Intel terminal engine (replaces SIGNALS)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from tests.ui_source import JS_DIR, ui_source_text


def _html() -> str:
    return ui_source_text()


def _extract_risk_helpers(html: str) -> str:
    # Phase 1B: risk helpers live in src/frontend/js/risk.js as ESM exports.
    text = (JS_DIR / "risk.js").read_text(encoding="utf-8")
    return text.replace("export ", "")


def test_risk_intel_markup_and_old_signals_removed():
    html = _html()
    for marker in (
        'id="riskBar"',
        'id="riskTabs"',
        'role="tablist"',
        'data-rtab="weather"',
        'data-rtab="news"',
        'data-rtab="xray"',
        ">Market Weather<",
        ">News Gate<",
        ">Portfolio X-Ray<",
        'id="riskHeadline"',
        'id="riskMeta"',
        'id="bRiskRefresh"',
        'id="riskBody"',
        'id="tRisk"',
        ">RISK INTEL<",
    ):
        assert marker in html, marker

    for marker in (
        "function riskIntelActivate(",
        "async function riskLoad(",
        "async function runRiskXray(",
        "function riParsePositions(",
        "function riWeatherHtml(",
        "function riNewsHtml(",
        "function riXrayOutHtml(",
        "function riXrayShellHtml(",
        "function riXrayShellSync(",
        "'/risk/weather'",
        "'/risk/news-trigger'",
        "'/risk/xray'",
        "$('#riskTabs').onclick",
        "$('#bRiskRefresh').onclick",
        "$('#riskBody').onclick",
        "S.risk = !S.risk; applyTheme(); if (S.risk) riskIntelActivate(false);",
        "consume=false",
    ):
        assert marker in html, marker

    # The old browser-side SIGNALS confluence engine must be gone, including
    # its chart overlays, cache key, and edgeBar DOM hooks.
    for forbidden in (
        "// ---------------- SIGNALS Engine ----------------",
        "function resolveSignalEmas(",
        "function runConfluenceEdge(",
        "S.edge",
        "I.edge",
        "edgeNow",
        "edgeBar",
        "edgeStats",
        "#tEdge",
        "badge-sig",
        "runConfluenceEdge(",
    ):
        assert forbidden not in html, forbidden

    # Risk Intel data must only go through authenticated /api routes.
    assert "fapi.binance.com" not in html
    assert "api.binance.com" not in html
    assert "/api/fapi/" not in html


def test_risk_intel_tabs_and_feature_reset_hooks_are_consistent():
    html = _html()
    # applyTheme updates the toggle state and visibility for the RISK INTEL tab/bar.
    assert "['#tRisk','risk']" in html
    assert "$('#riskBar').classList.toggle('on', !!S.risk)" in html
    # Risk API calls get the longer 120s timeout bucket.
    assert "const ms = /\\/risk\\b/.test(path) ? 12e4" in html
    # Regression guards: valid weather payloads must not fall into the
    # unavailable headline branch, and the column panel must not wrap its
    # tall X-Ray body into a second horizontal flex column.
    assert "d.available === false || d.error" in html
    assert "flex-direction:column;flex-wrap:nowrap" in html


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_inline_scripts_have_valid_js_syntax(tmp_path):
    # Phase 1B: all app code lives in ES modules under src/frontend/js plus the
    # pre-paint inline script in the HTML shell. Every JS file must parse.
    scripts = list(JS_DIR.glob("*.js"))
    assert scripts
    for path in scripts:
        proc = subprocess.run(
            ["node", "--check", str(path)], capture_output=True, text=True
        )
        assert proc.returncode == 0, f"{path.name}: {proc.stderr}"
    html = (JS_DIR.parents[2] / "src" / "sika_x7_agent" / "api" / "static" / "sika_x7_ui.html").read_text(encoding="utf-8")
    inline = [m.group(1) for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)]
    assert inline  # pre-paint theme script only
    for i, script in enumerate(inline):
        p = tmp_path / f"inline_{i}.js"
        p.write_text(script, encoding="utf-8")
        proc = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_risk_ui_position_parser_and_formatters():
    helpers = _extract_risk_helpers(_html())
    script = (
        "const document = { querySelector: () => null, querySelectorAll: () => [] };\n"
        + helpers
        + "\nconst p = JSON.parse(process.argv[1]);\n"
        "console.log(JSON.stringify({\n"
        "  json: riParsePositions(p.json),\n"
        "  text: riParsePositions(p.text),\n"
        "  bad: riParsePositions(p.bad),\n"
        "  empty: riParsePositions(''),\n"
        "  zero: riParsePositions('BTC: 0'),\n"
        "  tooMany: riParsePositions(Object.fromEntries(Array.from({length:31}, (_,i)=>['C'+i, 1]))),\n"
        "  usd: riUsd(-1234.5, 0),\n"
        "  signed: riSigned(1.234, 2),\n"
        "  num: riNum(75.4, 0, 'th'),\n"
        "  missing: riNum(null),\n"
        "}));\n"
    )
    payload = {
        "json": '{"BTC": 5000, "eth": -3000}',
        "text": "BTC: 5000, ETH: -3000, SOL: +250",
        "bad": "BTC: abc",
    }
    proc = subprocess.run(
        ["node", "-e", script, json.dumps(payload)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["json"] == {
        "ok": True,
        "positions": {"BTC": 5000, "ETH": -3000},
    }
    assert out["text"] == {
        "ok": True,
        "positions": {"BTC": 5000, "ETH": -3000, "SOL": 250},
    }
    assert out["bad"]["ok"] is False
    assert out["empty"]["ok"] is False
    assert out["zero"]["ok"] is False
    assert out["tooMany"]["ok"] is False
    assert out["usd"] == "-$1,235"
    assert out["signed"] == "+1.23%"
    assert out["num"] == "75th"
    assert out["missing"] == "–"
