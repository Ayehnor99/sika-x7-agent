"""CI browser core matrix, CWV snapshot and axe smoke (Phase 7).

Opt-in locally: ``SIKA_BROWSER_TESTS=1 uv run pytest tests/test_browser_matrix.py``.
CI installs Chromium via ``playwright install --with-deps chromium`` and points
``AXE_PATH`` at a pinned axe-core build.
"""
from __future__ import annotations

import os
import shutil
import socket
import threading
import time
from pathlib import Path

import pytest

from tests.test_api import API_KEY

pytestmark = [
    pytest.mark.skipif(
        os.getenv("SIKA_BROWSER_TESTS") != "1",
        reason="set SIKA_BROWSER_TESTS=1 to run browser checks",
    ),
]

VIEWPORTS = [(360, 740), (844, 390), (1366, 768), (1920, 1080)]
THEMES = [("dark", 0, "#0b0b0b"), ("light", 0, "#e6e9f1")]
CHART_MIN = {(360, 740): (380, 0.50), (844, 390): (300, 0.75), (1366, 768): (480, 0.60), (1920, 1080): (700, 0.70)}
AXE_IMPACTS = {"critical", "serious"}


@pytest.fixture(scope="session")
def browser(playwright):
    exe = os.getenv("SIKA_CHROMIUM") or shutil.which("chromium") or shutil.which("chromium-browser")
    kwargs = {"headless": True}
    if exe:
        kwargs["executable_path"] = exe
    browser = playwright.chromium.launch(**kwargs)
    yield browser
    browser.close()


@pytest.fixture(scope="session")
def live_server():
    import time as _time

    import uvicorn

    from sika_x7_agent.api.app import create_app
    from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
    from sika_x7_agent.market_data import MarketData
    from tests.test_api import build_service
    from tests.test_terminal_ui import FakeRequestClient

    class BrowserClient(FakeRequestClient):
        """Deterministic current-bar market data so the chart boots offline."""

        def request(self, path, params=None):
            assert path in PUBLIC_WHITELIST, path
            p = dict(params or {})
            sym = p.get("symbol", "BTCUSDT")
            now = int(_time.time() * 1000)
            if path == "/fapi/v1/klines":
                return [
                    [now - 3_600_000, "100", "101", "99", "100.5", "10", 0, "15", 1, "8"],
                    [now - 1_800_000, "100.5", "102", "100", "101.5", "12", 0, "18", 1, "9"],
                ]
            if path == "/fapi/v1/exchangeInfo":
                return {
                    "symbols": [
                        {
                            "symbol": sym,
                            "contractType": "PERPETUAL",
                            "status": "TRADING",
                            "filters": [
                                {"filterType": "PRICE_FILTER", "tickSize": "0.1"},
                                {"filterType": "LOT_SIZE", "stepSize": "0.001"},
                            ],
                        }
                    ]
                }
            if path == "/fapi/v1/aggTrades":
                return []
            return super().request(path, p)

    svc = build_service(rate_limit=10_000)
    svc.market_weather = lambda **_kw: {
        "regime": "NEUTRAL",
        "label": "Neutral",
        "spike_gate": "off",
        "core_n": 3,
        "ar3_pct6m": 0,
        "catalyst_watch": [],
    }
    app = create_app(svc, api_key=API_KEY, market_data=MarketData(BrowserClient()))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", log_config=None)
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "uvicorn smoke server did not start"
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


def _context(browser, width: int, height: int, theme: str, comfort: int):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        is_mobile=width <= 999,
        has_touch=width <= 999,
    )
    context.add_init_script(
        f"""
        try {{
          localStorage.setItem('sikax7_v1', JSON.stringify({{
            theme: {repr(theme)}, comfort: {comfort}, scheme: 'tv'
          }}));
          sessionStorage.setItem('sika_x7_api_key', {repr(API_KEY)});
          window.__csp = [];
          window.addEventListener('securitypolicyviolation',
            e => window.__csp.push(e.violatedDirective));
        }} catch (e) {{}}
        """
    )
    return context


METRICS_JS = """
() => {
  const r = el => { const b = el.getBoundingClientRect();
    return {x: b.x, y: b.y, w: b.width, h: b.height, right: b.right, bottom: b.bottom}; };
  const cv = document.querySelector('#cv');
  const hiddenVisible = [...document.querySelectorAll('[hidden]')].filter(el => {
    const cs = getComputedStyle(el); const b = el.getBoundingClientRect();
    return cs.display !== 'none' && (b.width > 0 || b.height > 0);
  }).map(el => el.id || String(el.className) || el.tagName);
  const smallFonts = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el); const b = el.getBoundingClientRect();
    if (cs.display === 'none' || cs.visibility === 'hidden' || b.width <= 0) continue;
    const fs = parseFloat(cs.fontSize);
    if (fs && fs < 11 && !el.closest('.sr-only')) smallFonts.push({id: el.id, fs});
  }
  return {
    scrollW: document.documentElement.scrollWidth,
    innerW: innerWidth,
    innerH: innerHeight,
    chart: r(cv),
    chartRatio: cv.getBoundingClientRect().height / innerHeight,
    well: getComputedStyle(document.documentElement).getPropertyValue('--well').trim(),
    bg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
    hiddenVisible,
    smallFonts,
    csp: window.__csp || [],
    theme: document.documentElement.dataset.theme,
    comfort: document.documentElement.dataset.comfort,
  };
}
"""


@pytest.mark.parametrize("width,height", VIEWPORTS, ids=[f"{w}x{h}" for w, h in VIEWPORTS])
@pytest.mark.parametrize("theme,comfort,well", THEMES, ids=[t[0] for t in THEMES])
def test_core_matrix(browser, live_server, width, height, theme, comfort, well):
    context = _context(browser, width, height, theme, comfort)
    page = context.new_page()
    errors: list[str] = []
    bad_responses: list[tuple[int, str]] = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "response",
        lambda r: bad_responses.append((r.status, r.url)) if r.status >= 400 else None,
    )
    page.goto(live_server + "/?ci=" + theme, wait_until="domcontentloaded")
    page.wait_for_function("() => !!window.SikaDock && !!document.querySelector('#cv')")
    page.wait_for_timeout(900)
    data = page.evaluate(METRICS_JS)
    context.close()

    tag = f"{width}x{height}-{theme}"
    assert data["scrollW"] <= data["innerW"], f"{tag} horizontal overflow"
    assert data["csp"] == [], f"{tag} CSP violations: {data['csp']}"
    assert data["hiddenVisible"] == [], f"{tag} [hidden] elements visible: {data['hiddenVisible']}"
    assert data["smallFonts"] == [], f"{tag} text under 11px: {data['smallFonts']}"
    assert data["well"].lower() == well, f"{tag} --well {data['well']}"
    min_px, min_ratio = CHART_MIN[(width, height)]
    assert data["chart"]["h"] >= min_px, f"{tag} chart {data['chart']['h']}px < {min_px}px"
    assert data["chartRatio"] >= min_ratio, f"{tag} chart ratio {data['chartRatio']:.2f}"
    # Browser network noise (offline WS, favicon) is not an app console error.
    js_errors = [
        e
        for e in errors
        if not e.startswith(("Failed to load resource", "WebSocket connection"))
    ]
    api_errors = [r for r in bad_responses if "/api/" in r[1]]
    assert js_errors == [], f"{tag} console/page errors: {js_errors}"
    assert api_errors == [], f"{tag} API responses: {api_errors}"


def test_axe_serious_violations(browser, live_server):
    axe_path = os.getenv("AXE_PATH")
    if not axe_path or not Path(axe_path).is_file():
        pytest.skip("AXE_PATH is not set to an axe-core build")
    axe_src = Path(axe_path).read_text(encoding="utf-8")
    for width, height, theme in ((360, 740, "dark"), (1366, 768, "light")):
        context = _context(browser, width, height, theme, 0)
        page = context.new_page()
        page.goto(live_server + "/?axe=" + theme, wait_until="domcontentloaded")
        page.wait_for_function("() => !!window.SikaDock")
        page.wait_for_timeout(700)
        page.evaluate(axe_src)
        result = page.evaluate(
            """async () => await axe.run(document, {
                resultTypes: ['violations'],
                runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21aa']}
            })"""
        )
        context.close()
        serious = [
            {
                "id": v["id"],
                "impact": v.get("impact"),
                "targets": [n.get("target") for n in v["nodes"]],
            }
            for v in result["violations"]
            if v.get("impact") in AXE_IMPACTS
        ]
        assert serious == [], f"{width}x{height}-{theme} axe: {serious}"


def test_cwv_throttled_mobile_snapshot(browser, live_server):
    context = _context(browser, 390, 844, "dark", 0)
    context.add_init_script(
        """
        window.__lcp = 0; window.__cls = 0; window.__events = [];
        new PerformanceObserver(l => { for (const e of l.getEntries()) window.__lcp = e.startTime; })
          .observe({type: 'largest-contentful-paint', buffered: true});
        new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__cls += e.value; })
          .observe({type: 'layout-shift', buffered: true});
        new PerformanceObserver(l => { for (const e of l.getEntries()) window.__events.push(e.duration); })
          .observe({type: 'event', buffered: true, durationThreshold: 16});
        """
    )
    page = context.new_page()
    cdp = context.new_cdp_session(page)
    cdp.send("Network.enable")
    cdp.send(
        "Network.emulateNetworkConditions",
        {
            "offline": False,
            "latency": 150,
            "downloadThroughput": 1.6 * 1024 * 1024 / 8,
            "uploadThroughput": 750 * 1024 / 8,
        },
    )
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    page.goto(live_server + "/?cwv=1", wait_until="domcontentloaded")
    page.wait_for_function("() => !!window.SikaDock")
    page.wait_for_timeout(1500)
    # One safe interaction for an INP proxy (toggle Footprint twice).
    try:
        page.click("#tFp", timeout=2000)
        page.wait_for_timeout(350)
        page.click("#tFp", timeout=2000)
        page.wait_for_timeout(350)
    except Exception:  # noqa: BLE001 - optional control
        pass
    data = page.evaluate(
        """() => ({
            lcp: window.__lcp, cls: window.__cls,
            maxEvent: window.__events.length ? Math.max(...window.__events) : 0,
            nav: performance.getEntriesByType('navigation')[0]?.duration || 0
        })"""
    )
    context.close()
    print("CWV snapshot:", data)
    assert data["lcp"] <= 4000, data
    assert data["cls"] <= 0.1, data
    assert data["maxEvent"] <= 500, data
