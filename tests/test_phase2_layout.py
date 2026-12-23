"""Phase 2: CSS Grid shell, unified right dock, compressed deck and zero empty space."""
from __future__ import annotations

import re

from tests.ui_source import STYLES_DIR, css_text, html_text, js_text


def test_unified_right_dock_markup_preserves_ids_and_tab_order():
    html = html_text()
    tabs = re.findall(r'data-dock-tab="([^"]+)"', html)
    assert tabs == ["copilot", "videos", "music", "markets", "book", "tape"]

    ws = html[html.index('<div class="workspace">') : html.index("<!-- FLOATING PILL DOCK -->")]
    assert 'class="right-dock"' in ws and 'id="drawer"' in ws
    for token in (
        'id="sikaChatPanel"',
        'id="benVidPane"',
        'id="benMusPane"',
        'id="paneMovers"',
        'id="paneDom"',
        'id="paneTape"',
        'id="benVidFrame"',
        'id="benMusFrame"',
    ):
        assert token in ws, token

    deck = html[html.index('<div class="panel-deck" id="panelDeck">') : html.index("<!-- WORKSPACE")]
    # Flag card + PQC pill stay permanently in the deck; iframes never live there.
    for token in ('id="benBar"', 'id="benPqcBtn"', 'id="benPlayingStrip"', 'id="benPlayingTitle"'):
        assert token in deck, token
    assert 'id="benVidFrame"' not in deck
    assert 'id="benMusFrame"' not in deck
    assert 'id="benPqcSheet"' in html
    # Latest pill lives inside the chart stage, not over the price axis.
    chart = html[html.index('<div class="chart-stage" id="chartWrap">') : html.index('<div class="drawer-backdrop"')]
    assert 'id="bLatest"' in chart and ">Latest</button>" in chart
    # Chart type is one segmented switch: Candles | Footprint.
    seg = html[html.index('id="centerSeg"') : html.index("</div>", html.index('id="centerSeg"'))]
    assert ">Candles</button>" in seg and ">Footprint</button>" in seg
    for obsolete in ("ben-expanded", "sika-chat-open", "sx7-sika-dock"):
        assert obsolete not in html


def test_grid_shell_dock_and_container_query_css_contracts():
    layout = (STYLES_DIR / "layout.css").read_text(encoding="utf-8")
    components = (STYLES_DIR / "components.css").read_text(encoding="utf-8")
    css_all = css_text()

    # App shell grid rows header / deck / workspace / toolbar and exact workspace columns.
    assert 'grid-template-areas: "header" "deck" "workspace" "toolbar";' in layout
    assert "grid-template-columns: minmax(0, 1fr) var(--dock-w, 0px);" in layout
    assert "clamp(340px, 28vw, 480px)" in layout
    assert "cursor: col-resize" in layout
    # Mobile bottom sheet snap states.
    for snap in ("peek", "half", "full"):
        assert f'data-snap="{snap}"' in layout
    # Container queries: card internals respond to their own inline width.
    for name in ("pulse", "card", "media"):
        assert f"container-name: {name};" in components
    assert components.count("container-type: inline-size;") >= 3
    # Old chat push / desktop media overlay / deck-fit pulse hiding are gone.
    for obsolete in ("ben-expanded", "sika-chat-open", "sx7-sika-dock", "max-width: 1799px"):
        assert obsolete not in css_all, obsolete
    assert ".panel-deck > .pulse-card { display: none" not in css_all
    # Old drawer overlay styles no longer target .drawer (only .drawer-search remains for the dock search input).
    assert not re.search(r"\.drawer\s*\{", components)
    # Compact deck + 48px floating toolbar.
    assert "height: 125px" in components
    assert re.search(r"\.dock-wrap\s*\{[^}]*height:\s*48px", components, re.S)
    assert "@media (min-width: 1440px)" in components
    assert ".pp-row:nth-child(n + 2)" in components

    # Videos / Music pane space-filling rules.
    assert "aspect-ratio: 16 / 9" in components
    assert "#benVidPane.playing .bv-grid" in components
    assert "#benVidPane.playing .bv-brief > :not(.bv-brief-h)" in components
    assert "#benMusPane .bm-queue" in components
    assert ".bm-q-th" in components and ".bm-q-s" in components


def test_phase2_js_behaviour_contracts():
    js = js_text()
    for obsolete in (
        "Footprint active (tap SMC tab or dock FP to switch).",
        "Candlestick + SMC active.",
        "focusN",
        "ben-expanded",
        "sika-chat-open",
        "sx7-sika-dock",
        "Order Flow Pulse is docked away while btc_lord chat is open",
    ):
        assert obsolete not in js, obsolete

    # Chart mode hides candle-only controls in Footprint mode.
    for ctrl in ("#tVol", "#tMacd", "#tRsi", "#tType"):
        assert ctrl in js
    assert "S.fp ? 'none' : 'inline-flex'" in js

    # Latest pill works in Candles and Footprint.
    assert "function syncLatestPill" in js
    assert "btn.hidden = !show" in js
    assert "V.off = 8" in js

    # Footprint history: quiet candles + one vertical divider, all visible bars fitted.
    assert "Order flow from" in js
    assert "fillText('OHLC'" not in js
    assert "for (const i of vis)" in js
    assert "focusN" not in js

    # Never reparent/replace live YouTube iframes; same nodes stay in the dock.
    assert ".cloneNode(false)" not in js
    assert "old.replaceWith(f)" not in js
    assert "synchronous" not in js
    assert "benVidFrame" in js and "benMusFrame" in js
    assert "syncNowPlaying" in js
    assert "benPlayingStrip" in js

    # Resizable dock persisted in the existing sikax7_v1 store.
    assert "dockW" in js
    assert "320, 560" in js
    assert "sikax7_v1" in js
    assert "SikaDock" in js and "openTab" in js


def test_compact_deck_music_back_and_fresh_ci_hygiene():
    html = html_text()
    js = js_text()
    css = css_text()
    assert 'id="benMusBack"' in html
    assert "benMusBack" in js and "stopMusic" in js
    assert "deck-sheet-open" in js and "function setDeckSheet" in js
    for token in (
        "#benBar { height: 56px;",
        'grid-template-rows: auto minmax(55dvh, 1fr) 56px auto;',
        'html.deck-sheet-open .panel-deck',
        'panel-state[data-kind="stale"]',
        'panel-state[data-kind="empty"]',
    ):
        assert token in css, token
    from tests.ui_source import ROOT

    workflow = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    assert "node scripts/check_frontend_globals.mjs" in workflow
    assert "node --test tests-js/*.test.mjs" in workflow
