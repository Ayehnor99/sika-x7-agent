"""v1.5.1 mobile polish checks: floating FAB, focus-mode strip, footprint rows,
single-sheet rule and the real-device collision fixes.

Opt-in locally: ``SIKA_BROWSER_TESTS=1 uv run pytest tests/test_v151_mobile_polish.py``.
CI runs it next to the Phase 7 browser matrix.
"""
# ruff: noqa: F811 — browser/live_server are pytest fixtures imported from the
# browser-matrix module; reusing their names as test parameters is the intended
# fixture-resolution pattern, not a redefinition.
from __future__ import annotations

import os

import pytest

from tests.test_browser_matrix import _context, browser, live_server  # noqa: F401  (fixtures)

pytestmark = [
    pytest.mark.skipif(
        os.getenv("SIKA_BROWSER_TESTS") != "1",
        reason="set SIKA_BROWSER_TESTS=1 to run browser checks",
    ),
]

PHONES = [(360, 740), (390, 844)]
AXIS_PHONE = 62  # phone-tier price-axis width (app.js layout tiers)


def _open(live_server, browser, w, h, theme="dark"):
    context = _context(browser, w, h, theme, 0)
    page = context.new_page()
    problems: list[str] = []
    page.on("console", lambda m: problems.append(f"console:{m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(f"pageerror:{e}"))
    page.on(
        "response",
        lambda r: problems.append(f"http{r.status}:{r.url}") if r.status >= 400 else None,
    )
    page.goto(live_server + "/?v151=" + theme, wait_until="domcontentloaded")
    page.wait_for_function("() => !!window.SikaDock && !!document.querySelector('#cv')")
    page.wait_for_timeout(900)
    return context, page, problems


def _rect(page, sel: str):
    return page.evaluate(
        """sel => { const el = document.querySelector(sel); if (!el) return null;
           const b = el.getBoundingClientRect(); const cs = getComputedStyle(el);
           return {x: b.x, y: b.y, top: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom,
                   display: cs.display, hidden: el.hidden}; }""",
        sel,
    )


def _intersects(a, b, tol: float = 2.0) -> bool:
    return not (
        a["right"] <= b["x"] + tol
        or b["right"] <= a["x"] + tol
        or a["bottom"] <= b["y"] + tol
        or b["bottom"] <= a["y"] + tol
    )


@pytest.mark.parametrize("w,h", PHONES, ids=[f"{w}x{h}" for w, h in PHONES])
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_focus_mode_single_44px_strip(browser, live_server, w, h, theme):
    """Focus mode collapses the header to ONE 44px strip and frees the chart."""
    context, page, problems = _open(live_server, browser, w, h, theme)
    page.click("#bPanels")
    page.wait_for_timeout(700)
    data = page.evaluate(
        """() => {
          const vis = s => { const el = document.querySelector(s); if (!el) return false;
            const cs = getComputedStyle(el); const b = el.getBoundingClientRect();
            return cs.display !== 'none' && cs.visibility !== 'hidden' && b.width > 0 && b.height > 0; };
          const tb = document.querySelector('.topbar').getBoundingClientRect();
          const cv = document.querySelector('#cv').getBoundingClientRect();
          return { topbarH: tb.height, ratio: cv.height / innerHeight,
            show: {sym: vis('.sym-box'), tf: vis('#tfBadge'), px: vis('#px'),
                   restore: vis('#bPanels')},
            hide: {brand: vis('.brand'), tz: vis('#bTz'), dock: vis('#bDock'),
                   cards: vis('#bDeckToggle'), movers: vis('#bMovers'),
                   apikey: vis('#bApiKey'), setup: vis('#bSetup'),
                   stats: vis('.stats-inline'), risk: vis('#riskBar')},
            well: getComputedStyle(document.documentElement).getPropertyValue('--well').trim(),
            csp: window.__csp || [] };
        }"""
    )
    context.close()
    assert data["csp"] == [], data["csp"]
    assert not problems, problems
    assert data["topbarH"] <= 48, f"focus header height {data['topbarH']}px"
    assert data["ratio"] >= 0.78, f"focus chart ratio {data['ratio']:.3f} of viewport"
    assert all(data["show"].values()), data["show"]
    assert not any(data["hide"].values()), data["hide"]
    assert data["well"] == ("#0b0b0b" if theme == "dark" else "#e6e9f1"), data["well"]


@pytest.mark.parametrize("w,h,theme", [(360, 740, "dark"), (390, 844, "light")])
def test_fab_visible_axis_clear_and_idle_dim(browser, live_server, w, h, theme):
    """46x46 avatar FAB sits clear of the price axis/toolbar/header and dims when idle."""
    context, page, problems = _open(live_server, browser, w, h, theme)
    fab = _rect(page, "#sikaChatFab")
    assert fab and fab["display"] != "none", fab
    assert abs(fab["w"] - 46) <= 1 and abs(fab["h"] - 46) <= 1, fab
    cv, tb, dock = _rect(page, "#cv"), _rect(page, ".topbar"), _rect(page, ".dock-wrap")
    axis_left = cv["right"] - AXIS_PHONE
    assert fab["right"] <= axis_left + 1, f"fab right {fab['right']} over axis at {axis_left}"
    assert fab["bottom"] <= dock["y"] + 2, f"fab bottom {fab['bottom']} over toolbar at {dock['y']}"
    assert fab["top"] >= tb["bottom"], f"fab top {fab['top']} under header at {tb['bottom']}"
    dot = page.evaluate(
        """() => { const d = document.querySelector('.sika-fab-dot'); if (!d) return null;
           const r = d.getBoundingClientRect(); return {w: r.width, bg: getComputedStyle(d).backgroundColor}; }"""
    )
    assert dot and dot["w"] >= 7, dot
    # idle dim after 4s, wake on pointer activity
    page.wait_for_timeout(4300)
    assert page.evaluate("() => document.querySelector('#sikaChatFab').classList.contains('dim')")
    page.mouse.move(fab["x"] + fab["w"] / 2, fab["y"] + fab["h"] / 2)
    page.wait_for_timeout(200)
    assert not page.evaluate("() => document.querySelector('#sikaChatFab').classList.contains('dim')")
    # crisp 30px fl-ctrl circles with >=44px hit expanders under a coarse pointer
    if page.evaluate("() => matchMedia('(pointer: coarse)').matches"):
        fl = page.evaluate(
            """() => { const b = document.querySelector('#bAuto'); const cs = getComputedStyle(b);
               const af = getComputedStyle(b, '::after');
               return {w: b.getBoundingClientRect().width, pos: cs.position, after: af.content,
                       inset: af.top}; }"""
        )
        assert abs(fl["w"] - 30) <= 1, fl
        assert fl["pos"] == "relative" and fl["after"] not in ("none", "normal"), fl
        assert fl["inset"] and fl["inset"] not in ("auto", "0px"), fl
    context.close()
    assert not problems, problems


def test_fab_drag_snap_persist_and_tap(browser, live_server):
    """Drag >=6px repositions and edge-snaps with persistence; a tap opens Copilot full-snap."""
    context, page, problems = _open(live_server, browser, 360, 740, "dark")
    fab = _rect(page, "#sikaChatFab")
    cx, cy = fab["x"] + fab["w"] / 2, fab["y"] + fab["h"] / 2
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx - 120, cy - 150, steps=6)
    page.mouse.up()
    page.wait_for_timeout(300)
    stored = page.evaluate("() => JSON.parse(localStorage.getItem('sikax7_v1') || '{}')")
    assert stored.get("fabEdge") in ("left", "right"), stored
    assert isinstance(stored.get("fabYPct"), (int, float)) and 0 < stored["fabYPct"] < 1, stored
    fab2 = _rect(page, "#sikaChatFab")
    cv = _rect(page, "#cv")
    if stored["fabEdge"] == "left":
        assert abs(fab2["x"] - 8) <= 2, fab2
    else:
        assert fab2["right"] <= cv["right"] - AXIS_PHONE + 1, fab2
    # persists across reload — the browser-matrix fixture re-seeds sikax7_v1 in an
    # init script on every navigation, so re-inject the FAB keys after it (order:
    # fixture script first, this merge second; both run before the app module).
    context.add_init_script(
        "try { const s = JSON.parse(localStorage.getItem('sikax7_v1') || '{}');"
        f" s.fabEdge = {stored['fabEdge']!r}; s.fabYPct = {stored['fabYPct']};"
        " localStorage.setItem('sikax7_v1', JSON.stringify(s)); } catch (e) {}"
    )
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("() => !!window.SikaDock && !!document.querySelector('#cv')")
    page.wait_for_timeout(800)
    fab3 = _rect(page, "#sikaChatFab")
    assert abs(fab3["x"] - fab2["x"]) <= 2 and abs(fab3["y"] - fab2["y"]) <= 2, (fab2, fab3)
    # tap (moved < 6px) opens Unified Dock -> Copilot at full snap
    page.mouse.click(fab3["x"] + fab3["w"] / 2, fab3["y"] + fab3["h"] / 2)
    page.wait_for_timeout(500)
    state = page.evaluate(
        """() => ({tab: document.documentElement.dataset.dockTab,
           open: document.documentElement.classList.contains('dock-open'),
           snap: document.querySelector('#drawer')?.dataset.snap,
           fabHidden: getComputedStyle(document.querySelector('#sikaChatFab')).display === 'none',
           panel: document.querySelector('#sikaChatPanel')?.classList.contains('on'),
           sendVisible: (() => { const f = document.querySelector('#sikaChatForm');
             if (!f) return false; const r = f.getBoundingClientRect();
             return r.bottom <= innerHeight + 1 && r.top >= 0; })()})"""
    )
    assert state["open"] and state["tab"] == "copilot", state
    assert state["snap"] == "full", state
    assert state["fabHidden"] and state["panel"] and state["sendVisible"], state
    context.close()
    assert not problems, problems


def test_footprint_mode_rows_and_layer_grid(browser, live_server):
    """#fpModeRow splits into 2 unclipped rows; FP layer toggles form a 3-column grid."""
    context, page, problems = _open(live_server, browser, 360, 740, "dark")
    page.click("#tFp")  # Footprint on
    page.wait_for_timeout(350)
    # Open the Deck sheet without touching centerTab (#tSmc would force centerTab
    # back to 'smc' on compact portrait and swap the layer chips to SMC).
    page.click("#tPulse")
    page.wait_for_timeout(400)
    page.click('#deckMobileTabs [data-deck-tab="smc"]')
    page.wait_for_timeout(700)
    # Neutralise the invisible coarse-pointer hit expanders (intentional -7px
    # overflow) so scrollWidth measures real text clipping only.
    page.add_style_tag(
        content="#fpModeRow .ind-btn::after, #fpModeRow .mini-btn::after, "
        "#fpModeRow .step-val::after { display: none !important; }"
    )
    data = page.evaluate(
        """() => {
          const row = document.querySelector('#fpModeRow');
          const modes = [...row.querySelectorAll('[data-fpmode]')].map(b => {
            const r = b.getBoundingClientRect();
            return {t: b.textContent.trim(), y: r.y, bottom: r.bottom, x: r.x, w: r.width,
                    sw: b.scrollWidth, cw: b.clientWidth};
          });
          const sc = row.querySelector('.step-cluster');
          const sr = sc.getBoundingClientRect();
          const steps = [...sc.children].map(b => ({t: (b.textContent || '').trim(),
            w: b.getBoundingClientRect().width}));
          const layers = document.querySelector('#cLayers');
          const lr = layers.getBoundingClientRect();
          const items = [...layers.querySelectorAll('[data-fplayer]')].map(b => { const r = b.getBoundingClientRect();
            return {t: Math.round(r.top), x: Math.round(r.left)}; });
          const pill = layers.querySelector('.smc-pill');
          const pr = pill ? pill.getBoundingClientRect() : null;
          return {rowDisp: getComputedStyle(row).display, modes,
            cluster: {y: sr.y, bottom: sr.bottom, x: sr.x, w: sr.width,
                      sw: sc.scrollWidth, cw: sc.clientWidth},
            steps,
            layersDisp: getComputedStyle(layers).display,
            layerCols: getComputedStyle(layers).gridTemplateColumns.split(' ').length,
            layerW: lr.width, items,
            pill: pr ? {x: pr.x, w: pr.width} : null,
            sheet: (() => { const r = document.querySelector('#panelDeck').getBoundingClientRect();
              return {x: r.x, right: r.right}; })()};
        }"""
    )
    context.close()
    assert not problems, problems
    assert data["rowDisp"] == "flex", data["rowDisp"]
    assert len(data["modes"]) == 4, data["modes"]
    ys = [m["y"] for m in data["modes"]]
    assert max(ys) - min(ys) <= 2, f"mode buttons not on one row: {ys}"
    for m in data["modes"]:
        assert m["sw"] <= m["cw"] + 1, f"{m['t']} clipped: scrollWidth {m['sw']} > {m['cw']}"
    cluster = data["cluster"]
    assert cluster["y"] >= max(m["bottom"] for m in data["modes"]) + 3, "step cluster not on row 2"
    assert cluster["sw"] <= cluster["cw"] + 1, f"step cluster clipped: {cluster}"
    assert cluster["x"] >= data["sheet"]["x"] and cluster["x"] + cluster["w"] <= data["sheet"]["right"] + 1, data
    step_names = [s["t"] for s in data["steps"]]
    assert step_names[:3] == ["Auto", "−", "A:0.0002"] or step_names[0] == "Auto", step_names
    assert all(s["w"] > 20 for s in data["steps"]), data["steps"]
    # FP layer toggles: balanced 3-column grid, no orphan row
    assert data["layersDisp"] == "grid", data["layersDisp"]
    assert data["layerCols"] == 3, data["layerCols"]
    rows = sorted({i["t"] for i in data["items"]})
    assert len(rows) == 3, f"expected 3 full rows, got {len(rows)}: {rows}"
    for r in rows:
        assert sum(1 for i in data["items"] if i["t"] == r) == 3, data["items"]
    # the ratio/VA pill spans the full grid width instead of orphaning a cell
    assert data["pill"] and data["pill"]["w"] >= data["layerW"] * 0.9, data


def test_single_sheet_rule(browser, live_server):
    """Deck sheet and Unified Dock never stack — whichever opens first closes the other."""
    context, page, problems = _open(live_server, browser, 360, 740, "dark")
    # a) Deck sheet opens from the toolbar
    page.click("#tPulse")
    page.wait_for_timeout(400)
    s1 = page.evaluate(
        """() => ({sheet: document.documentElement.classList.contains('deck-sheet-open'),
           dock: document.documentElement.classList.contains('dock-open')})"""
    )
    assert s1["sheet"] and not s1["dock"], s1
    # b) opening the dock from inside the sheet (Book button) auto-closes the sheet
    page.click("#bOpenDom")
    page.wait_for_timeout(400)
    s2 = page.evaluate(
        """() => ({sheet: document.documentElement.classList.contains('deck-sheet-open'),
           dock: document.documentElement.classList.contains('dock-open'),
           tab: document.documentElement.dataset.dockTab})"""
    )
    assert s2["dock"] and s2["tab"] == "book" and not s2["sheet"], s2
    # c) close the dock, reopen it, then opening the Deck sheet must close the dock
    page.evaluate("() => window.SikaDock.close()")
    page.wait_for_timeout(300)
    page.evaluate("() => window.SikaDock.openTab('markets')")
    page.wait_for_timeout(300)
    assert page.evaluate("() => document.documentElement.classList.contains('dock-open')")
    page.click("#tPulse")
    page.wait_for_timeout(400)
    s3 = page.evaluate(
        """() => ({sheet: document.documentElement.classList.contains('deck-sheet-open'),
           dock: document.documentElement.classList.contains('dock-open')})"""
    )
    assert s3["sheet"] and not s3["dock"], s3
    context.close()
    assert not problems, problems


def test_flag_card_layout_and_chart_collisions(browser, live_server):
    """Flag card: PQ-APP top-right, brand bottom-left, mascot right — no overlaps;
    deck x clear of the Media tab; Latest pill clear of the VOL legend and price axis."""
    context, page, problems = _open(live_server, browser, 360, 740, "dark")
    page.click("#tPulse")  # Deck sheet (pulse tab)
    page.wait_for_timeout(400)
    page.click('#deckMobileTabs [data-deck-tab="media"]')
    page.wait_for_timeout(700)
    tab = page.evaluate("() => document.querySelector('#panelDeck').dataset.mobileTab")
    assert tab == "media", tab
    data = page.evaluate(
        """() => {
          const R = s => { const el = document.querySelector(s); if (!el) return null;
            const r = el.getBoundingClientRect();
            return {x: r.x, y: r.y, right: r.right, bottom: r.bottom, w: r.width, h: r.height}; };
          const lg = document.querySelector('#bLatest'); lg.hidden = false;
          return {bar: R('#benBar'), pqc: R('#benPqcBtn'), brand: R('.ben-brand-stack'),
                  sika: R('.ben-w-sika'), mascot: R('.ben-bot-anchor'),
                  close: R('#deckSheetClose'),
                  mediaTab: R('#deckMobileTabs [data-deck-tab="media"]'),
                  latest: R('#bLatest'), legend: R('#lg'), cv: R('#cv')};
        }"""
    )
    context.close()
    assert not problems, problems
    bar, pqc, brand, sika, mascot = data["bar"], data["pqc"], data["brand"], data["sika"], data["mascot"]
    assert bar and pqc and brand and sika and mascot, data
    # no pairwise overlap: PQ-APP / sika_x7 wordmark / mascot
    assert not _intersects(pqc, sika), (pqc, sika)
    assert not _intersects(pqc, mascot), (pqc, mascot)
    assert not _intersects(brand, mascot), (brand, mascot)
    # placements: PQ-APP top-right, brand bottom-left <=54%, mascot hard right
    assert pqc["y"] <= bar["y"] + 34 and pqc["x"] >= bar["x"] + bar["w"] * 0.4, (pqc, bar)
    assert brand["x"] <= bar["x"] + 14 and brand["w"] <= bar["w"] * 0.55, (brand, bar)
    assert mascot["right"] >= bar["right"] - 14 and mascot["bottom"] >= bar["bottom"] - 4, (mascot, bar)
    # deck x never overlaps the Media tab
    close, media_tab = data["close"], data["mediaTab"]
    assert close and media_tab, data
    assert not _intersects(close, media_tab), (close, media_tab)
    # Latest pill clear of the VOL legend row and inside the plot (left of the axis)
    latest, legend, cv = data["latest"], data["legend"], data["cv"]
    assert latest and legend, data
    assert not _intersects(latest, legend), (latest, legend)
    assert latest["right"] <= cv["right"] - AXIS_PHONE + 2, (latest, cv)


def test_static_guards_fab_visible_and_expanders_present():
    """Source guards: FAB is never display:none on small screens and coarse-pointer
    hit expanders exist in the shipped bundle."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    css = (root / "src/frontend/styles/components.css").read_text(encoding="utf-8")
    layout = (root / "src/frontend/styles/layout.css").read_text(encoding="utf-8")
    built = (root / "src/sika_x7_agent/api/static/built/app.css").read_text(encoding="utf-8")

    def fab_hidden(text: str):
        # the only allowed display:none is html.dock-open[data-dock-tab="copilot"] .sika-fab
        stripped = re.sub(r"[^{}]*dock-open[^{}]*\{[^}]*\}", "", text)
        return re.search(r"\.sika-fab\s*\{[^}]*display:\s*none", stripped)

    for name, text in (("components", css), ("layout", layout), ("built", built)):
        assert not fab_hidden(text), f"{name}: .sika-fab hidden by a rule other than copilot-open"
    # coarse-pointer expander for .fl-ctrl buttons ships in the bundle
    norm = " ".join(built.split())
    assert ".fl-ctrl button::after" in norm, "fl-ctrl hit expander missing from built CSS"
    assert "inset:-7px" in norm or "inset: -7px" in norm, "expander inset missing"
    # focus-mode strip rule ships
    assert "html.hide-panels .topbar" in norm, "focus-mode header rule missing"
    # FP two-row split ships
    assert "#fpModeRow .step-cluster" in norm, "fpModeRow step-cluster row rule missing"
