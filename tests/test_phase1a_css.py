"""Phase 1A: layered CSS consolidation, dead-code removal and !important reduction."""
from __future__ import annotations

import re

from tests.ui_source import BUILT_DIR, STYLES_DIR, css_text, html_text, js_text

LAYER_HEADER = "@layer tokens, base, layout, components, themes;"
DEAD_SELECTOR_RE = re.compile(
    r"\.radar-bar|\.radar-head|\.radar-tabs-row|\.regime-pill|\.r-meta|\.r-bench|"
    r"\.r-tabs|\.r-tab(?![\w-])|\.r-cnt|\.r-err|\.r-warn|\.r-cards|\.r-card(?![\w-])|"
    r"\.rc-[\w-]+|\.r-table[\w-]*|#snpToast|\.st-(?:hd|bd|ft|row|pill|wrap)(?![\w-])"
)
DEAD_JS = (
    "SIKA_LEGACY_SNIPER_V7",
    "renderSmcLayerChips",
    "renderSmcUI",
    "zoneBox",
    "drawSmcLayer",
    "evalBenjamin",
    "legacySniperV7",
)


def test_source_layout_is_five_layered_files_only():
    files = sorted(p.name for p in STYLES_DIR.glob("*.css"))
    assert files == ["base.css", "components.css", "index.css", "layout.css", "themes.css", "tokens.css"]
    idx = (STYLES_DIR / "index.css").read_text(encoding="utf-8")
    assert idx.splitlines() == [
        '@import "./tokens.css";',
        '@import "./base.css";',
        '@import "./layout.css";',
        '@import "./components.css";',
        '@import "./themes.css";',
    ]
    for name in ("tokens", "base", "layout", "components", "themes"):
        assert f"@layer {name}" in (STYLES_DIR / f"{name}.css").read_text(encoding="utf-8")


def test_built_css_starts_with_layer_header_and_has_no_unlayered_rules():
    built = (BUILT_DIR / "app.css").read_text(encoding="utf-8")
    assert built.startswith(LAYER_HEADER)
    rest = built[len(LAYER_HEADER):]
    # Walk top-level blocks: every rule-bearing block must be an @layer block.
    i, n = 0, len(rest)
    preludes: list[str] = []
    while i < n:
        while i < n and rest[i].isspace():
            i += 1
        if i >= n:
            break
        if rest.startswith("/*", i):
            j = rest.find("*/", i + 2)
            i = j + 2
            continue
        j = rest.find("{", i)
        assert j != -1
        preludes.append(rest[i:j].strip())
        depth, k, instr, esc = 1, j + 1, None, False
        while k < n and depth > 0:
            ch = rest[k]
            if instr:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == instr:
                    instr = None
            else:
                if ch in "\"'":
                    instr = ch
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
            k += 1
        i = k
    assert preludes == [
        "@layer tokens",
        "@layer base",
        "@layer layout",
        "@layer components",
        "@layer themes",
    ]


def test_tokens_are_canonical_and_layers_cover_theme_modes():
    tokens = (STYLES_DIR / "tokens.css").read_text(encoding="utf-8")
    themes = (STYLES_DIR / "themes.css").read_text(encoding="utf-8")
    assert "--well" in tokens and "@font-face" in tokens
    # Base token block + responsive gutter only in tokens layer.
    assert tokens.count(":root {") >= 1
    assert "@media (max-width: 680px)" in tokens
    # Theme overrides live only in the themes layer.
    for needle in (
        ':root[data-theme="light"]',
        ':root[data-theme="dark"][data-scheme="bn"]',
        ':root[data-theme="light"][data-scheme="bo"]',
        ':root[data-theme="dark"][data-comfort="1"]',
        ':root[data-theme="light"][data-comfort="1"]',
    ):
        assert needle in themes
    # Base token defaults live in tokens; theme/scheme/comfort overrides live in themes.
    assert ':root[data-theme="light"]' not in tokens
    assert "data-scheme" not in tokens and "data-comfort" not in tokens
    base_layer = css_text().split("@layer base", 1)[1].split("@layer layout", 1)[0]
    layout_layer = css_text().split("@layer layout", 1)[1].split("@layer components", 1)[0]
    assert base_layer.strip() and layout_layer.strip()


def test_dead_sniper_radar_code_is_gone_from_source_and_built_assets():
    css = css_text()
    assert not DEAD_SELECTOR_RE.search(css), DEAD_SELECTOR_RE.search(css).group(0)
    css_built = (BUILT_DIR / "app.css").read_text(encoding="utf-8")
    assert not DEAD_SELECTOR_RE.search(css_built)
    js = js_text()
    for sym in DEAD_JS:
        assert sym not in js, sym
    html = html_text()
    assert "legacySniperV7" not in html
    built_js = (BUILT_DIR / "app.js").read_text(encoding="utf-8")
    for sym in DEAD_JS:
        assert sym not in built_js, sym


def test_important_count_is_reduced_to_layered_accessibility_and_inline_overrides():
    total = sum(p.read_text(encoding="utf-8").count("!important") for p in STYLES_DIR.glob("*.css"))
    # Down from 60 pre-Phase-1A: only reduced-motion safety + mobile .ta-flyout inline override.
    assert total <= 10, total
    css = css_text()
    # Remaining !important occurrences must be in reduced-motion blocks or .ta-flyout.
    for line in css.splitlines():
        if "!important" in line:
            context_ok = any(x in line for x in (
                "animation-duration", "animation-iteration-count", "transition-duration",
                "scroll-behavior", ".ta-flyout",
            ))
            assert context_ok, line[:200]
