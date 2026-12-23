"""Phase 6 observability contracts: liveness/readiness, request IDs, safe 500s."""
from __future__ import annotations

import logging
import uuid

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.error_safety import install_redacting_filter
from sika_x7_agent.market_data import MarketData
from tests.test_api import API_KEY, auth_headers, build_service


def _app(**kwargs):
    svc = build_service(**kwargs)
    return svc, create_app(svc, api_key=API_KEY)


def test_healthz_is_fast_and_unauthenticated():
    _, app = _app()
    with TestClient(app) as c:
        r = c.get("/healthz")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}
        assert r.headers["cache-control"] == "no-store"


def test_readyz_reports_booleans_and_503_without_market_data():
    _, app = _app()
    with TestClient(app) as c:
        r = c.get("/readyz")
        assert r.status_code == 503
        body = r.json()
        assert body["status"] == "degraded"
        assert set(body["checks"]) == {"market_data", "ledger", "pqc"}
        assert all(isinstance(v, bool) for v in body["checks"].values())
        assert body["checks"]["market_data"] is False
        assert body["checks"]["ledger"] is True


def test_readyz_ready_with_market_data_wiring():
    svc = build_service()

    class _StubClient:
        def request(self, path, params=None):  # pragma: no cover - readiness only
            return []

    app = create_app(svc, api_key=API_KEY, market_data=MarketData(_StubClient()))
    with TestClient(app) as c:
        r = c.get("/readyz")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ready"
        assert body["checks"]["market_data"] is True
        assert "/" not in str(body) and "key" not in str(body).lower()


def test_request_id_is_echoed_when_valid():
    _, app = _app()
    rid = "req-0123456789abcdef"
    with TestClient(app) as c:
        r = c.get("/healthz", headers={"X-Request-ID": rid})
        assert r.headers["x-request-id"] == rid
        r2 = c.get("/api/status", headers={**auth_headers(), "X-Request-ID": rid})
        assert r2.headers["x-request-id"] == rid


def test_request_id_is_generated_when_missing_or_invalid():
    _, app = _app()
    with TestClient(app) as c:
        for sent in (None, "short", "bad id with spaces", "x" * 100):
            headers = {"X-Request-ID": sent} if sent else {}
            r = c.get("/healthz", headers=headers)
            rid = r.headers["x-request-id"]
            parsed = uuid.UUID(rid)
            assert parsed.version == 4


def test_request_id_survives_rate_limit_and_auth_errors():
    _, app = _app(rate_limit=1)
    with TestClient(app) as c:
        assert c.get("/api/status").status_code == 401
        assert c.get("/api/status").headers["x-request-id"]
        rid = "rate-limit-rid-0001"
        # The first authenticated call consumes the window; the next is a 429.
        first = c.get("/api/status", headers={**auth_headers(), "X-Request-ID": rid})
        assert first.status_code == 200
        second = c.get("/api/status", headers={**auth_headers(), "X-Request-ID": rid})
        assert second.status_code == 429
        assert second.headers["x-request-id"] == rid


def test_unhandled_exception_returns_safe_code_and_request_id(caplog):
    install_redacting_filter()
    svc, app = _app()

    @app.get("/api/_boom")
    def _boom() -> dict[str, str]:
        raise RuntimeError("postgres://user:supersecret@db.local/portfolio")

    rid = "boom-test-rid-0001"
    with caplog.at_level(logging.ERROR):
        with TestClient(app, raise_server_exceptions=False) as c:
            r = c.get("/api/_boom", headers={"X-Request-ID": rid})
    assert r.status_code == 500
    assert r.headers["x-request-id"] == rid
    body = r.json()
    assert body["code"] == "ERROR"
    assert body["message"] == "Request failed."
    assert "supersecret" not in r.text
    assert "RuntimeError" not in r.text
    # The log line is tagged with the request id and the secret is scrubbed.
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert rid in logged
    assert "supersecret" not in logged
