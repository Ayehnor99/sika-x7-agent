"""OpenAPI / frontend contract parity and safe error-shape checks (Phase 6)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.error_safety import error_payload
from sika_x7_agent.market_data import MarketData
from tests.test_api import API_KEY, auth_headers, build_service
from tests.test_terminal_ui import FakeRequestClient

JS_DIR = Path(__file__).resolve().parents[1] / "src" / "frontend" / "js"
_API_ROOTS = (
    "api",
    "market",
    "risk",
    "risk-intel",
    "third-eye",
    "sika",
    "video",
    "voice",
    "chat",
    "ta",
    "security",
)
_PATH_LITERAL = re.compile(
    r"""["'`](/(?:{})[^"'`\s]*)["'`]""".format("|".join(re.escape(r) for r in _API_ROOTS))
)
_DYNAMIC = re.compile(r"\$\{[^}]*\}")


def _frontend_paths() -> set[str]:
    """Every API-looking literal in the frontend source, normalised to a route."""
    out: set[str] = set()
    for js in sorted(JS_DIR.glob("*.js")):
        for raw in _PATH_LITERAL.findall(js.read_text(encoding="utf-8")):
            path = _DYNAMIC.sub("{param}", raw).split("?", 1)[0].strip()
            if path == "/api" or not path:
                continue
            if not path.startswith("/api/"):
                path = "/api" + path
            out.add(path.rstrip("/") or path)
    return out


def _matches(frontend: str, route: str) -> bool:
    fs = [s for s in frontend.strip("/").split("/") if s]
    rs = [s for s in route.strip("/").split("/") if s]
    if len(fs) != len(rs):
        return False
    for f, r in zip(fs, rs, strict=True):
        if r.startswith("{") and r.endswith("}"):
            continue
        if f == r:
            continue
        return False
    return True


def test_every_frontend_api_path_exists_in_backend():
    app = create_app(build_service(), api_key=API_KEY)
    routes = set(app.openapi()["paths"])
    frontend = _frontend_paths()
    assert len(frontend) >= 25, sorted(frontend)  # regex rot guard
    missing = sorted(p for p in frontend if not any(_matches(p, r) for r in routes))
    assert not missing, f"frontend calls paths with no backend route: {missing}"


def test_key_response_fields_match_frontend_consumers():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, market_data=MarketData(FakeRequestClient()))
    with TestClient(app) as c:
        h = auth_headers()

        status = c.get("/api/status", headers=h)
        assert status.status_code == 200
        assert {"mode", "audit_chain_ok", "decision_chain_ok"} <= set(status.json())

        snap = c.get("/api/market/snapshot?symbol=BTCUSDT&interval=4h&limit=10", headers=h)
        assert snap.status_code == 200
        body = snap.json()
        assert {"klines", "ticker", "premium", "openInterest"} <= set(body)
        assert len(body["klines"][0]) >= 7  # frontend mapK() falls back to indices 0..6

        oi = c.get("/api/market/open-interest?symbol=BTCUSDT", headers=h)
        assert oi.status_code == 200
        assert {"symbol", "openInterest"} <= set(oi.json())

        movers = c.get("/api/market/movers", headers=h)
        assert movers.status_code == 200
        assert {"symbol", "quoteVolume", "priceChangePercent"} <= set(movers.json()[0])

        video = c.get("/api/video/status", headers=h)
        assert video.status_code == 200
        assert {"stations", "yt_configured", "web_configured"} <= set(video.json())

        chat = c.get("/api/chat/history", headers=h)
        assert chat.status_code == 200
        assert {"messages", "model", "model_slug"} <= set(chat.json())

        voice = c.get("/api/voice/status", headers=h)
        assert voice.status_code == 200
        assert {"stt_configured", "tts_configured", "stt_provider", "tts_provider"} <= set(
            voice.json()
        )


def test_openapi_schema_has_no_local_paths_or_secrets():
    app = create_app(build_service(), api_key=API_KEY)
    schema = json.dumps(app.openapi())
    assert "/api/market/klines" in schema
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in schema
    assert "AIza" not in schema
    assert ".env" not in schema
    assert "/home/" not in schema


_LEAK = re.compile(
    r"(?i)(sk-[a-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{10,}|tvly-[a-z0-9_-]{6,}|"
    r"ghp_[a-z0-9]{10,}|Traceback|\.env\b|/home/|/tmp/|postgres://|supersecret)"
)


@pytest.mark.parametrize(
    "raw",
    [
        "RuntimeError: failed at /home/owner/sika-x7-agent/.env",
        "AIzaSyAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
        "sk-abcdefghijklmnopqrstuvwxyz",
        "postgres://user:supersecret@db.local/portfolio",
        'File "/tmp/app.py", line 4, in boom',
    ],
)
def test_error_payload_never_leaks_exception_or_secret_text(raw):
    body = error_payload(raw)
    dumped = json.dumps(body)
    assert body["code"] and body["message"]
    assert not _LEAK.search(dumped), dumped


def test_http_error_bodies_use_safe_code_message_shape():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, market_data=MarketData(FakeRequestClient()))
    leaky = RuntimeError("upstream failed at /home/owner/.env sk-abcdefghijklmnop")

    def boom(*_a, **_k):
        raise leaky

    app.state.market_data.klines = boom  # type: ignore[method-assign]
    with TestClient(app, raise_server_exceptions=False) as c:
        responses = [
            c.get("/api/status"),
            c.get("/api/nope", headers=auth_headers()),
            c.get("/api/market/klines?symbol=btcusdt&interval=4h&limit=10", headers=auth_headers()),
            c.get("/api/market/klines?symbol=BTCUSDT&interval=4h&limit=10", headers=auth_headers()),
        ]
    for r in responses:
        body = r.json()
        assert {"code", "message"} <= set(body), (r.status_code, body)
        assert not _LEAK.search(json.dumps(body)), (r.status_code, body)
    assert responses[3].status_code in (502, 503)
