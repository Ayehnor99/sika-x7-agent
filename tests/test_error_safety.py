"""Phase 0.3: API errors must be safe to render and logs must be redacted."""
from __future__ import annotations

import asyncio
import logging
import sys

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.error_safety import (
    ERROR_MESSAGES,
    SecretRedactingFilter,
    error_payload,
    redact_text,
    user_message_for_code,
)
from tests.test_api import API_KEY, auth_headers, build_service
from tests.ui_source import ui_source_text


def test_redact_text_scrubs_query_headers_bearer_and_key_literals(monkeypatch):
    secret = "AIzaFAKE_KEY_VALUE_1234567890"
    monkeypatch.setenv("YOUTUBE_API_KEY", secret)
    raw = (
        f"403 for https://www.googleapis.com/youtube/v3/search?key={secret}&q=btc "
        "X-API-Key: abcdef123456 Authorization: Bearer tvly-FAKE_SECRET_987654 "
        f"literal {secret}"
    )
    clean = redact_text(raw)
    assert secret not in clean
    assert "abcdef123456" not in clean
    assert "tvly-FAKE_SECRET_987654" not in clean
    assert "key=" not in clean
    assert "search" in clean  # useful context remains
    assert redact_text("postgres://user:supersecret@db.local/x") == "postgres://[redacted]@db.local/x"


def test_redacting_filter_scrubs_message_and_traceback(monkeypatch):
    secret = "AIzaFAKE_KEY_VALUE_1234567890"
    monkeypatch.setenv("YOUTUBE_API_KEY", secret)
    flt = SecretRedactingFilter()

    rec = logging.LogRecord(
        "sika_test",
        logging.ERROR,
        __file__,
        1,
        "request failed: %s",
        (f"https://www.googleapis.com/youtube/v3/search?key={secret}",),
        None,
    )
    flt.filter(rec)
    assert secret not in rec.getMessage()
    assert "key=" not in rec.getMessage()

    try:
        raise RuntimeError(f"upstream died at ?key={secret}")
    except RuntimeError:
        info = sys.exc_info()
    rec2 = logging.LogRecord(
        "sika_test", logging.ERROR, __file__, 2, "boom", (), info
    )
    flt.filter(rec2)
    rendered = logging.Formatter("%(message)s").format(rec2) + "\n" + (rec2.exc_text or "")
    assert secret not in rendered
    assert "key=[redacted]" in rendered


def test_error_payload_never_echoes_dangerous_detail(monkeypatch):
    secret = "AIzaFAKE_KEY_VALUE_1234567890"
    monkeypatch.setenv("YOUTUBE_API_KEY", secret)
    for raw in (
        f"upstream exploded https://www.googleapis.com/youtube/v3/search?key={secret}",
        "YOUTUBE_API_KEY is missing",
        "Traceback (most recent call last): File \"/srv/app.py\", line 12",
        f"provider failed with {secret}",
        "see /home/user/project/.env for details",
        "db postgres://user:supersecret@db.local/portfolio is down",
    ):
        body = error_payload(raw)
        blob = str(body)
        assert body["detail"] == "invalid_request", body
        assert body["code"] == "invalid_request"
        assert raw not in blob and secret not in blob
        assert "YOUTUBE_API_KEY" not in blob
        assert "File \"" not in blob and "Traceback" not in blob

    safe = error_payload("No non-zero positions provided.")
    assert safe == {
        "detail": "No non-zero positions provided.",
        "code": "invalid_request",
        "message": "No non-zero positions provided.",
    }


def test_ui_error_table_covers_every_backend_code():
    import re

    html = ui_source_text()
    block = html.split("const ERROR_TEXT = {", 1)[1].split("\n  };", 1)[0]
    keys = {
        a or b
        for a, b in re.findall(r"^\s*(?:'([^']+)'|([A-Za-z0-9_]+))\s*:", block, re.M)
    }
    missing = set(ERROR_MESSAGES) - keys
    assert not missing, f"UI ERROR_TEXT missing backend codes: {sorted(missing)}"


def test_error_payload_keeps_detail_and_adds_plain_message():
    body = error_payload("market_data_failed")
    assert body["detail"] == "market_data_failed"
    assert body["code"] == "market_data_failed"
    assert body["message"] == ERROR_MESSAGES["market_data_failed"]

    validation = error_payload("VALIDATION_ERROR")
    assert validation["message"] == "Invalid request."

    custom = error_payload("No non-zero positions provided.")
    assert custom["detail"] == "No non-zero positions provided."
    assert custom["message"] == "No non-zero positions provided."
    assert user_message_for_code("unknown_new_code") == "Request failed. Try again."


def test_api_http_errors_include_safe_message_without_raw_validation_dump():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        unauth = c.get("/api/status")
        assert unauth.status_code == 401
        body = unauth.json()
        assert body["detail"] == "bad key"
        assert body["code"] == "bad key"
        assert body["message"] == "Invalid API key."

        bad = c.post("/api/llm", json={"spec": "not a valid spec!"}, headers=auth_headers())
        assert bad.status_code == 422
        vbody = bad.json()
        assert vbody["detail"] == "VALIDATION_ERROR"
        assert vbody["code"] == "VALIDATION_ERROR"
        assert vbody["message"] == "Invalid request."
        assert "not a valid spec" not in bad.text
        assert "pydantic" not in bad.text.lower()


def test_fundamentals_providers_return_safe_error_codes():
    from sika_x7_agent.fundamentals import GoogleNewsRssProvider

    class BoomFetcher:
        async def get_text(self, url):
            raise RuntimeError("upstream failed https://x.test/rss?key=AIzaFAKE_KEY_VALUE_1234567890")

    prov = GoogleNewsRssProvider(BoomFetcher())
    res = asyncio.run(prov.search("bitcoin", limit=3))
    assert res == {"success": False, "error": "provider_unavailable"}
    assert "AIza" not in str(res)


def test_ui_shell_has_no_env_var_names_or_raw_error_dumps():
    html = ui_source_text()
    assert "YOUTUBE_API_KEY" not in html
    assert "TAVILY_API_KEY" not in html
    assert "str(exc)" not in html
    assert "errTextFromBody" in html
    assert "mapErrorCode" in html
    assert "youtube_not_configured" in html
    assert "web_search_not_configured" in html
