"""Phase 0 UI static checks that complement tests-js/phase0.test.mjs."""
from __future__ import annotations

import re

from sika_x7_agent.api.app import UI_HTML_PATH


def test_phase0_math_module_and_no_hex_alpha_concatenation():
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    assert 'id="phase0-math"' in html
    assert "globalThis.SikaPhase0" in html
    # Canvas helper must be used instead of appending raw hex alpha suffixes.
    assert not re.search(r"\+\s*['\"][0-9a-fA-F]{2}['\"]", html)
    assert "withAlpha(" in html


def test_phase0_partial_bar_contract_is_wired():
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    assert "/market/agg-trades" in html
    assert "barOpen=" in html
    assert "fpResolveBarTotals" in html
    assert "fpMarkPartial" in html
    assert "fpStartBackfill" in html
    assert "Order flow since" in html
    assert "backfillErrors" in html
    # Partial bars route Pulse volume/CVD through the kline totals.
    assert "if (f.pt)" in html or "if (f.pt " in html
