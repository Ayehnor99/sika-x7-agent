"""Phase 1B checks: modular frontend sources, built assets and Phase 0 contracts."""
from __future__ import annotations

import re

from tests.ui_source import BUILT_DIR, FONTS_DIR, JS_DIR, css_text, html_text, js_text, ui_source_text


def test_phase0_helpers_moved_into_modules_and_no_hex_alpha_concatenation():
    source = ui_source_text()
    assert "export function withAlpha" in (JS_DIR / "tokens.js").read_text(encoding="utf-8")
    assert "export const ERROR_TEXT" in (JS_DIR / "strings.js").read_text(encoding="utf-8")
    assert "export function mapErrorCode" in (JS_DIR / "errors.js").read_text(encoding="utf-8")
    assert "export function fpResolveBarTotals" in (JS_DIR / "footprint.js").read_text(encoding="utf-8")
    # Canvas helper must be used instead of appending raw hex alpha suffixes.
    assert not re.search(r"\+\s*['\"][0-9a-fA-F]{2}['\"]", js_text())
    assert "withAlpha(" in source


def test_phase0_partial_bar_contract_is_wired():
    source = ui_source_text()
    assert "/market/agg-trades" in source
    assert "barOpen=" in source
    assert "fpResolveBarTotals" in source
    assert "fpMarkPartial" in source
    assert "fpStartBackfill" in source
    assert "Order flow since" in source
    assert "backfillErrors" in source
    assert "if (f.pt)" in source or "if (f.pt " in source


def test_phase1b_shell_references_built_modular_assets_only():
    html = html_text()
    assert '<link rel="stylesheet" href="/assets/app.css" />' in html
    assert '<script type="module" src="/assets/app.js"></script>' in html
    # No inline app JS/CSS remains; the only inline script is the pre-paint theme script.
    assert "<style" not in html
    inline_scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
    assert len(inline_scripts) == 1
    assert "localStorage.getItem('sikax7_v1')" in inline_scripts[0]
    # Built output + self-hosted fonts exist.
    assert (BUILT_DIR / "app.js").is_file() and (BUILT_DIR / "app.css").is_file()
    assert (FONTS_DIR / "inter-latin.woff2").is_file()
    assert (FONTS_DIR / "playfair-latin.woff2").is_file()
    css = css_text()
    assert "font-family: 'Inter'" in css and "font-display: swap" in css
    assert "font-family: 'Playfair Display'" in css
    assert "https://fonts.googleapis.com" not in css and "fonts.gstatic.com" not in css
