"""Offline tests for the TA Booking Code store, portable codec and API."""
from __future__ import annotations

import base64
import hashlib
import json
import time
import zlib

import pytest
from fastapi.testclient import TestClient

from sika_x7_agent.api.app import create_app
from sika_x7_agent.ta_booking_plugin import (
    MAX_PORTABLE_RAW_BYTES,
    TABookingStore,
    pack_portable_code,
    unpack_portable_code,
    validate_booking_payload,
)
from tests.test_api import API_KEY, auth_headers, build_service

TFS = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1M"}


def _payload(**overrides):
    p = {
        "symbol": "BTCUSDT",
        "tf": "4h",
        "fp": False,
        "title": "BTC Sweep Long",
        "author": "tester",
        "view": {"t0": 1700000000000, "t1": 1700003600000, "lo": 41000.0, "hi": 44000.0},
        "drawings": [
            {
                "type": "trendline",
                "points": [
                    {"t": 1700000000000, "p": 42000.0},
                    {"t": 1700003600000, "p": 43000.5},
                ],
                "color": "#22c7dd",
                "lineWidth": 1.6,
                "lineStyle": "dashed",
                "extend": "right",
                "label": "Trend",
            },
            {
                "type": "longPos",
                "points": [
                    {"t": 1700001800000, "p": 42500.0},
                    {"t": 1700003600000, "p": 43500.0},
                    {"t": 1700003600000, "p": 42000.0},
                ],
                "color": "#2fbb88",
            },
        ],
    }
    p.update(overrides)
    return p


def test_portable_codec_roundtrip_and_tamper():
    canon = validate_booking_payload(_payload(), TFS)
    code = pack_portable_code(canon)
    assert code.startswith("SX71.")
    out = unpack_portable_code(code, TFS)
    assert out["symbol"] == "BTCUSDT" and out["tf"] == "4h"
    assert out["title"] == "BTC Sweep Long" and out["author"] == "tester"
    assert out["view"] == canon["view"]
    assert [d["type"] for d in out["drawings"]] == ["trendline", "longPos"]
    assert out["drawings"][0]["color"] == "#22c7dd"
    assert out["drawings"][0]["lineStyle"] == "dashed"
    assert out["drawings"][0]["extend"] == "right"

    # Altering either payload or checksum must fail.
    body, tag = code[len("SX71."):].rsplit(".", 1)
    bad_body = ("A" if body[0] != "A" else "B") + body[1:]
    with pytest.raises(ValueError):
        unpack_portable_code(f"SX71.{bad_body}.{tag}", TFS)
    with pytest.raises(ValueError):
        unpack_portable_code(f"SX71.{body}.{'00000000'}", TFS)
    with pytest.raises(ValueError):
        unpack_portable_code("SX7-ABC123", TFS)

    # Zip bomb: valid checksum but decompressed stream exceeds the safe cap.
    raw = b"0" * (MAX_PORTABLE_RAW_BYTES + 5000)
    comp = zlib.compressobj(level=9, wbits=-15)
    blob = base64.urlsafe_b64encode(comp.compress(raw) + comp.flush()).decode().rstrip("=")
    bomb_tag = hashlib.sha256(blob.encode()).hexdigest()[:8].upper()
    with pytest.raises(ValueError, match="max safe uncompressed size"):
        unpack_portable_code(f"SX71.{blob}.{bomb_tag}", TFS)


def test_booking_store_roundtrip_expiry_and_corruption():
    store = TABookingStore(":memory:", allowed_tfs=TFS)
    try:
        created = store.create(_payload(), expires_in_hours=1)
        assert created["displayCode"].startswith("SX7-")
        assert created["portableCode"].startswith("SX71.")
        assert created["drawingCount"] == 2

        fetched, st = store.get(created["displayCode"])
        assert st == "ok" and fetched is not None
        assert fetched["integrityOk"] is True
        assert fetched["views"] == 1
        assert fetched["drawings"][0]["type"] == "trendline"

        fetched2, _ = store.get(created["displayCode"], inc_view=False)
        assert fetched2 is not None and fetched2["views"] == 1

        recent = store.list_recent("BTCUSDT")
        assert recent and recent[0]["code"] == created["code"]

        # Tampered payload_json is rejected by integrity check.
        store.conn.execute(
            "UPDATE ta_bookings SET payload_json = ? WHERE code = ?",
            (json.dumps({**json.loads(json.dumps(_payload())), "title": "Hacked"}), created["code"]),
        )
        store.conn.commit()
        bad, st_bad = store.get(created["code"])
        assert bad is None and st_bad == "corrupt"

        # Expired booking returns expired.
        expired = store.create(_payload(tf="1h"), expires_in_hours=1)
        store.conn.execute(
            "UPDATE ta_bookings SET expires_at = ? WHERE code = ?",
            (int(time.time()) - 10, expired["code"]),
        )
        store.conn.commit()
        gone, st_gone = store.get(expired["code"])
        assert gone is None and st_gone == "expired"
    finally:
        store.close()


def test_ta_booking_routes_require_auth_and_roundtrip():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        # Every TA route is authenticated.
        assert c.post("/api/ta/bookings", json=_payload()).status_code == 401
        assert c.get("/api/ta/bookings").status_code == 401
        assert c.get("/api/ta/bookings/SX7-ABC123").status_code == 401
        assert c.post("/api/ta/unpack", json={"portableCode": "x"}).status_code == 401

        created = c.post("/api/ta/bookings", json=_payload(), headers=auth_headers())
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["displayCode"].startswith("SX7-")
        assert body["portableCode"].startswith("SX71.")
        assert "/?ta=SX7-" in body["shareUrl"]
        display = body["displayCode"]

        got = c.get(f"/api/ta/bookings/{display}", headers=auth_headers())
        assert got.status_code == 200, got.text
        gb = got.json()
        assert gb["integrityOk"] is True
        assert gb["symbol"] == "BTCUSDT" and gb["tf"] == "4h"
        assert gb["drawingCount"] == 2

        unpacked = c.post(
            "/api/ta/unpack",
            json={"portableCode": body["portableCode"]},
            headers=auth_headers(),
        )
        assert unpacked.status_code == 200, unpacked.text
        ub = unpacked.json()
        assert ub["source"] == "portable" and ub["displayCode"] == "OFFLINE PORTABLE"
        assert ub["drawingCount"] == 2

        recent = c.get("/api/ta/bookings?limit=5", headers=auth_headers())
        assert recent.status_code == 200
        assert any(it["code"] == body["code"] for it in recent.json()["items"])

        # Invalid payloads are rejected with 400 (never 500).
        bad_payload = c.post(
            "/api/ta/bookings",
            json=_payload(symbol="bad symbol!", drawings=[]),
            headers=auth_headers(),
        )
        assert bad_payload.status_code == 400
        bad_unpack = c.post(
            "/api/ta/unpack",
            json={"portableCode": "SX71.bad.00000000"},
            headers=auth_headers(),
        )
        assert bad_unpack.status_code == 400
        assert c.get("/api/ta/bookings/SX7-ZZZZZZ", headers=auth_headers()).status_code == 404


def test_booking_preserves_text_font_size():
    payload = _payload(drawings=[{
        "type": "text",
        "points": [{"t": 1700000000000, "p": 42000.0}],
        "color": "#0f172a",
        "fontSize": 22.5,
        "text": "Light note",
    }])
    canon = validate_booking_payload(payload, TFS)
    assert canon["drawings"][0]["fontSize"] == 22.5
    code = pack_portable_code(canon)
    out = unpack_portable_code(code, TFS)
    assert out["drawings"][0]["fontSize"] == 22.5
    assert out["drawings"][0]["text"] == "Light note"
