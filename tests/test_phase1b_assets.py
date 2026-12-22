"""Phase 1B: modular frontend assets, self-hosted fonts and strict CSP over HTTP."""
from __future__ import annotations

import base64
import hashlib
import re

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import UI_HTML_PATH, create_app
from tests.test_api import API_KEY, build_service
from tests.ui_source import BUILT_DIR, JS_DIR


def _c(api_key: str = API_KEY):
    return TestClient(create_app(build_service(), api_key=api_key))


def test_built_bundle_css_js_and_fonts_are_served():
    with _c() as c:
        js = c.get("/assets/app.js")
        assert js.status_code == 200
        assert "javascript" in js.headers["content-type"]
        assert len(js.content) > 100_000
        css = c.get("/assets/app.css")
        assert css.status_code == 200
        assert "text/css" in css.headers["content-type"]
        assert b"@font-face" in css.content and b"/assets/fonts/inter-latin.woff2" in css.content
        for font in ("inter-latin.woff2", "inter-latin-ext.woff2", "playfair-latin.woff2", "playfair-latin-ext.woff2"):
            r = c.get(f"/assets/fonts/{font}")
            assert r.status_code == 200, font
            assert r.headers["content-type"] in ("font/woff2", "application/octet-stream")
            assert len(r.content) > 10_000
        # Existing public art routes still win over the /assets mount.
        assert c.get("/assets/avatar.png").status_code == 200
        assert c.get("/assets/btc_lord.png").status_code == 200


def test_shell_references_only_module_script_and_prepaint_inline_hash():
    html = UI_HTML_PATH.read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/assets/app.css" />' in html
    assert '<script type="module" src="/assets/app.js"></script>' in html
    assert "<style" not in html
    assert "fonts.googleapis.com" not in html
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
    assert len(inline) == 1
    digest = base64.b64encode(hashlib.sha256(inline[0].encode("utf-8")).digest()).decode("ascii")
    with _c() as c:
        r = c.get("/")
        csp = r.headers["content-security-policy"]
        assert "script-src 'self' 'sha256-" + digest + "'" in csp
        assert "unsafe-eval" not in csp
        assert "unsafe-inline" not in csp.split("script-src", 1)[1].split(";", 1)[0]
        assert "script-src-attr 'none'" in csp
        assert "font-src 'self'" in csp
        assert "connect-src 'self' wss://fstream.binance.com" in csp
        assert "frame-src https://www.youtube-nocookie.com https://www.youtube.com" in csp


def test_frontend_modules_exist_and_build_output_is_current():
    expected = {
        "app.js", "tokens.js", "strings.js", "errors.js", "chart.js", "footprint.js",
        "ta.js", "icons.js", "chat.js", "risk.js", "media.js", "ui.js",
    }
    assert expected <= {p.name for p in JS_DIR.glob("*.js")}
    # Built JS must include each module's signature (catches stale un-rebuilt dist).
    built = (BUILT_DIR / "app.js").read_text(encoding="utf-8")
    for marker in ("SikaBenCard", "SikaCore", "SikaDrawings", "fpResolveBarTotals", "riParsePositions"):
        assert marker in built, marker
