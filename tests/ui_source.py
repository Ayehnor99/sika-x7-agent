"""Helpers for tests that inspect the modular frontend source (Phase 1B)."""
from __future__ import annotations

from pathlib import Path

from sika_x7_agent.api.app import UI_HTML_PATH

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "src" / "frontend"
JS_DIR = FRONTEND / "js"
STYLES_DIR = FRONTEND / "styles"
FONTS_DIR = FRONTEND / "fonts"
BUILT_DIR = ROOT / "src" / "sika_x7_agent" / "api" / "static" / "built"


def html_text() -> str:
    return UI_HTML_PATH.read_text(encoding="utf-8")


def js_text() -> str:
    parts: list[str] = []
    for p in sorted(JS_DIR.glob("*.js")):
        parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


def css_text() -> str:
    # Follow index.css import order so cascade order is preserved for any tests
    # that need to reason about it.
    idx = (STYLES_DIR / "index.css").read_text(encoding="utf-8")
    files: list[str] = []
    for line in idx.splitlines():
        if line.startswith('@import "./') and line.endswith('";'):
            files.append(line[len('@import "./'):-2])
    parts = []
    seen: set[str] = set()
    for name in files:
        if name in seen:
            continue
        seen.add(name)
        parts.append((STYLES_DIR / name).read_text(encoding="utf-8"))
    return "\n".join(parts)


def ui_source_text() -> str:
    return "\n".join([html_text(), js_text(), css_text()])


def chart_math_js() -> str:
    """The standalone SikaCore IIFE body usable with `node -e`."""
    text = (JS_DIR / "chart.js").read_text(encoding="utf-8")
    return text.replace("export const SikaCore =", "const SikaCore =", 1)
