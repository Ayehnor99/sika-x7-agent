"""Tests for the terminal UI integration: adapter, market routes, manual close."""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi.testclient import TestClient

from sika_x7_agent.api.app import UI_HTML_PATH, create_app
from sika_x7_agent.clients.binance_public import PUBLIC_WHITELIST
from sika_x7_agent.config import Limits, StrategyParams
from sika_x7_agent.market_data import MarketData
from sika_x7_agent.ui_state import build_radar_state
from tests.helpers import NOW_MS
from tests.test_api import API_KEY, auth_headers, build_service
from tests.ui_source import BUILT_DIR, STYLES_DIR, js_text, ui_source_text


class FakeRequestClient:
    """Whitelisted fake for MarketData; records every upstream call."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def request(self, path: str, params: dict[str, Any] | None = None) -> Any:
        assert path in PUBLIC_WHITELIST, path
        p = dict(params or {})
        self.calls.append((path, p))
        sym = p.get("symbol", "BTCUSDT")
        if path == "/fapi/v1/klines":
            return [[NOW_MS, "1", "2", "0.5", "1.5", "10", 0, "15", 1, "8"]]
        if path == "/fapi/v1/ticker/24hr":
            if "symbol" in p:
                return {
                    "symbol": sym,
                    "lastPrice": "100.5",
                    "priceChangePercent": "1.5",
                    "quoteVolume": "50000000",
                }
            return [
                {
                    "symbol": "BTCUSDT",
                    "lastPrice": "50000",
                    "priceChangePercent": "1.2",
                    "quoteVolume": "90000000",
                },
                {
                    "symbol": "DOGEUSDT",
                    "lastPrice": "0.1",
                    "priceChangePercent": "-8.0",
                    "quoteVolume": "5000000",  # below 10M filter
                },
                {
                    "symbol": "SOLUSDT",
                    "lastPrice": "150",
                    "priceChangePercent": "-4.0",
                    "quoteVolume": "40000000",
                },
                {"symbol": "ETHUSDC", "lastPrice": "3000", "priceChangePercent": "9", "quoteVolume": "90000000"},
            ]
        if path == "/fapi/v1/premiumIndex":
            if "symbol" in p:
                return {"symbol": sym, "markPrice": "100.4", "lastFundingRate": "0.0001", "nextFundingTime": NOW_MS}
            return [{"symbol": "BTCUSDT", "lastFundingRate": "0.0001"}]
        if path == "/fapi/v1/openInterest":
            return {"symbol": sym, "openInterest": "12345"}
        raise AssertionError(f"unexpected path {path}")


def test_static_shell_and_hard_rules():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        assert r.headers.get("cache-control") == "no-store"
        assert '<script type="module" src="/assets/app.js"></script>' in r.text
        assert '<link rel="stylesheet" href="/assets/app.css" />' in r.text
        # Phase 1B: scripts/styles live in source modules + built assets.
        html = ui_source_text()
        assert "sessionStorage" in html
        assert "/terminal/state" in html and "/market/snapshot" in html
        assert "data-judge" in html
        assert "Radar Config (Read-Only)" in html
        assert "sikaChatPanel" in html and "Ask btc_lord" in html
        assert "sikaCtxChart" in html and "sikaCtxRadar" in html
        assert "function mdToHtml" in html and "sika-msg-foot" in html
        assert "Range / break" in html and "data-ask" in html
        assert "analyze the chart symbol" in html.lower()
        assert "judgeModal" in html
        assert "/assets/avatar.png" in html
        assert ">btc_lord</span>" in html
        assert "deepseek" not in html.lower()
        # No hardcoded benchmark / direct exchange REST / legacy unsafe controls.
        for forbidden in (
            "60.07",
            "2.65",
            "5.94",
            "365d",
            "fapi.binance.com",
            "/api/fapi/",
            "/api/radar/config",
            "/api/radar/scan",
            "/api/radar/positions/add",
            "/api/radar/positions/close",
            "Telegram Bot Token",
            "Discord Webhook URL",
            "data-track",
            "posModal",
            "close_px",
        ):
            assert forbidden not in html, forbidden
        # LocalStorage only holds chart settings, never the API key.
        assert "localStorage.setItem('sika_x7_api_key'" not in html

        # Avatar asset is public static art only (no data/config/secrets).
        av = c.get("/assets/avatar.png")
        assert av.status_code == 200
        assert av.headers["content-type"].startswith("image/png")
        assert av.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_market_routes_auth_validation_and_cache():
    svc = build_service()
    fake = FakeRequestClient()
    md = MarketData(fake)
    app = create_app(svc, api_key=API_KEY, market_data=md)
    with TestClient(app) as c:
        for path in (
            "/api/market/klines?symbol=BTCUSDT&interval=4h&limit=10",
            "/api/market/snapshot?symbol=BTCUSDT&interval=4h&limit=10",
            "/api/market/open-interest?symbol=BTCUSDT",
            "/api/market/movers",
        ):
            assert c.get(path).status_code == 401, path

        # Input validation and no generic proxy.
        assert c.get("/api/market/klines?symbol=BTCUSDT&interval=1s&limit=10", headers=auth_headers()).status_code == 422
        assert c.get("/api/market/klines?symbol=btcusdt&interval=4h&limit=10", headers=auth_headers()).status_code == 422
        assert c.get("/api/market/klines?symbol=BTCUSDT&interval=4h&limit=2000", headers=auth_headers()).status_code == 422
        assert c.get("/api/market/klines?symbol=BTCUSDT&interval=4h&limit=10&endTime=0", headers=auth_headers()).status_code == 422
        assert c.get("/api/market/anything?path=/fapi/v1/klines", headers=auth_headers()).status_code == 404
        assert c.get("/api/fapi/v1/klines?symbol=BTCUSDT&interval=4h", headers=auth_headers()).status_code == 404

        k = c.get("/api/market/klines?symbol=BTCUSDT&interval=4h&limit=10", headers=auth_headers())
        assert k.status_code == 200 and isinstance(k.json(), list) and k.json()
        snap = c.get("/api/market/snapshot?symbol=BTCUSDT&interval=4h&limit=10", headers=auth_headers())
        assert snap.status_code == 200
        body = snap.json()
        assert set(body) == {"klines", "ticker", "premium", "openInterest"}
        assert body["ticker"]["symbol"] == "BTCUSDT"
        assert body["premium"]["symbol"] == "BTCUSDT"
        assert body["openInterest"]["openInterest"] == "12345"

        before = len(fake.calls)
        assert c.get("/api/market/snapshot?symbol=BTCUSDT&interval=4h&limit=10", headers=auth_headers()).status_code == 200
        assert len(fake.calls) == before  # short TTL cache serves repeat

        oi = c.get("/api/market/open-interest?symbol=BTCUSDT", headers=auth_headers())
        assert oi.status_code == 200 and oi.json()["openInterest"] == "12345"

        mv = c.get("/api/market/movers", headers=auth_headers())
        assert mv.status_code == 200
        rows = mv.json()
        assert [r["symbol"] for r in rows] == ["SOLUSDT", "BTCUSDT"]
        assert all(r["quoteVolume"] >= 10_000_000 for r in rows)
        assert all(path in PUBLIC_WHITELIST for path, _ in fake.calls)


def test_adapter_state_is_finite_and_secret_free():
    svc = build_service()
    now = int(time.time() * 1000)
    state = svc.terminal_scan(now_ms=now)
    # Must serialize without NaN/Infinity.
    json.dumps(state, allow_nan=False)

    for key in (
        "status", "last_scan_utc", "last_closed_bar_utc", "scan_duration_ms",
        "coins_scanned", "coins_valid", "slots_left", "btc", "config",
        "positions", "signals", "live_signals", "watchlist", "uncorr_avoid",
        "journal", "symbol_map",
    ):
        assert key in state, key
    assert state["btc"]["regime"] == "BULL"
    assert state["signals"], state
    assert state["live_signals"] == []
    for s in state["signals"]:
        assert s["trigger"] == "4H_CLOSED"
        assert s["notional"] > 0 and s["qty"] > 0 and s["stop_px"] < s["limit_px"]
        assert s["direction"] == "LONG"
        # Reference table rounding: Limit/Stop 5dp, notional whole $, qty 3dp.
        assert s["limit_px"] == round(s["limit_px"], 5)
        assert s["stop_px"] == round(s["stop_px"], 5)
        assert s["notional"] == round(s["notional"], 0)
        assert s["qty"] == round(s["qty"], 3)
    # Reference caps: uncorr_avoid.head(6), watchlist.head(8).
    assert len(state["uncorr_avoid"]) <= 6
    assert len(state["watchlist"]) <= 8
    cfg = state["config"]
    assert cfg["mode"] == "paper"
    assert cfg["max_positions"] == Limits().max_positions
    assert cfg["risk_per_trade"] == Limits().risk_per_trade
    blob = json.dumps(cfg).lower()
    for secret_word in ("telegram", "discord", "webhook", "token", "secret", "api_key"):
        assert secret_word not in blob

    # Non-finite features must never reach watchlist / symbol_map output.
    good = {
        "symbol": "GOODUSDT", "closed_px": 10.0, "dvol_24h": 50_000_000.0,
        "corr10": 0.8, "corr30": 0.8, "beta": 1.5, "z_24h": -0.2,
        "std_42": 0.02, "last_5_resid": [0.0] * 5, "rs_7d": 1.0,
        "atr_14": 0.2, "c_7d": 2.0, "last_bar_ts": NOW_MS,
        "last_bar_hi": 10.2, "last_bar_lo": 9.8,
    }
    bad = dict(good, symbol="NANUSDT", z_24h=float("nan"))
    snap = {
        "btc_state": {
            "regime": "BULL", "closed_px": 100.0, "ema20": 99.0, "ema60": 98.0,
            "last_closed_ts_ms": NOW_MS, "curr_4h_open_ms": NOW_MS,
        },
        "features": {"GOODUSDT": good, "NANUSDT": bad},
        "tickers": {
            "BTCUSDT": {"lastPrice": "101.0"},
            "GOODUSDT": {"lastPrice": "10.1"},
            "NANUSDT": {"lastPrice": "5.0"},
        },
        "funding": {"GOODUSDT": 0.0001, "NANUSDT": 0.0001},
        "universe": ["BTCUSDT", "GOODUSDT", "NANUSDT"],
        "last_scan_ms": NOW_MS, "last_refresh_ms": NOW_MS,
        "scan_duration_ms": 5, "warnings": [],
    }
    out = build_radar_state(
        snapshot=snap,
        open_positions=[],
        recent_decisions=[],
        strategy=StrategyParams(),
        limits=Limits(),
        equity=10_000.0,
        risk_scale=1.0,
        mode="paper",
        autonomy={"level": 0, "name": "OBSERVER"},
        killed=False,
        now_ms=NOW_MS + 1000,
    )
    assert [w["coin"] for w in out["watchlist"]] == ["GOODUSDT"]
    assert "NANUSDT" not in out["symbol_map"]
    json.dumps(out, allow_nan=False)


def test_terminal_observe_judge_close_and_legacy_endpoints():
    svc = build_service()
    app = create_app(svc, api_key=API_KEY, trade_control_key=API_KEY)
    with TestClient(app) as c:
        assert c.get("/api/terminal/state").status_code == 401
        assert c.post("/api/terminal/scan").status_code == 401
        assert c.post("/api/terminal/close", json={"coin": "SOLUSDT"}).status_code == 401

        # Obsolete UI endpoints are not implemented.
        for path in (
            "/api/radar/scan",
            "/api/radar/config",
            "/api/radar/positions/add",
            "/api/radar/positions/close",
        ):
            assert c.post(path, json={}, headers=auth_headers()).status_code == 404, path

        st = c.get("/api/terminal/state", headers=auth_headers())
        assert st.status_code == 200 and st.json()["status"] == "initializing"
        scan = c.post("/api/terminal/scan", headers=auth_headers())
        assert scan.status_code == 200, scan.text
        assert scan.json()["coins_valid"] == 2 and scan.json()["signals"]

        # Track/Judge is observe-only: no position can be created by it.
        j = c.post("/api/judge", json={"symbol": "SOLUSDT"}, headers=auth_headers())
        assert j.status_code == 200 and j.json()["status"] == "OBSERVED"
        assert c.get("/api/terminal/state", headers=auth_headers()).json()["positions"] == []

        # Promotion is admin-gated and server-derived. Set paper autonomy
        # directly for this close-position integration test.
        svc.autonomy.level = 2
        svc.ledger.set_autonomy_level(2, {"test": "direct-setup"})
        cyc = c.post("/api/cycle", json={"auto_execute": True}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert cyc.status_code == 200, cyc.text
        opened = [d for d in cyc.json()["decisions"] if d["status"] == "OPEN"]
        assert opened
        term = c.get("/api/terminal/state", headers=auth_headers()).json()
        assert len(term["positions"]) == len(opened)
        coin = term["positions"][0]["coin"]
        assert term["positions"][0]["pnl_basis"] == "gross_mtm_ex_fees"

        # Client-supplied price/size fields are rejected (server prices the close).
        bad = c.post("/api/terminal/close", json={"coin": coin, "close_px": 999.0}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert bad.status_code == 422
        assert len(svc.ledger.get_open_positions()) == len(opened)

        live_px = svc.perception.live_price(coin)
        closed = c.post("/api/terminal/close", json={"coin": coin}, headers={**auth_headers(), "X-Trade-Key": API_KEY})
        assert closed.status_code == 200, closed.text
        detail = closed.json()["closed"]
        assert detail["exit_reason"] == "MANUAL_CLOSE"
        assert live_px is not None and abs(detail["exit_px"] - live_px) / live_px < 0.001
        assert closed.json()["state"]["slots_left"] == Limits().max_positions - len(opened) + 1
        assert all(pos["coin"] != coin for pos in closed.json()["state"]["positions"])

        # Idempotent 404 after close.
        assert c.post("/api/terminal/close", json={"coin": coin}, headers={**auth_headers(), "X-Trade-Key": API_KEY}).status_code == 404
        assert c.get("/api/audit/verify", headers=auth_headers()).json()["audit_chain_ok"] is True


def test_ui_file_exists():
    assert UI_HTML_PATH.is_file()
    assert UI_HTML_PATH.stat().st_size > 20_000
    # Phase 1B built bundle + self-hosted fonts must be present and served.
    app_js = BUILT_DIR / "app.js"
    app_css = BUILT_DIR / "app.css"
    assert app_js.is_file() and app_js.stat().st_size > 100_000
    assert app_css.is_file() and app_css.stat().st_size > 50_000
    fonts = sorted(p.name for p in (BUILT_DIR / "fonts").glob("*.woff2"))
    assert fonts == ["inter-latin-ext.woff2", "inter-latin.woff2", "playfair-latin-ext.woff2", "playfair-latin.woff2"]


def test_desktop_deck_fit_layout_rules():
    """Phase 2 laptop deck: one compact row with the permanent #benBar media card."""
    block = (STYLES_DIR / "components.css").read_text(encoding="utf-8")
    # One-row desktop deck, equal card heights (~125px deck: 5px top padding + 120px cards).
    assert "align-items: stretch" in block
    assert "height: 120px" in block
    assert ".panel-deck > .pulse-card.on," in block
    assert ".panel-deck > .smc-bar.on," in block
    assert ".panel-deck > .ben-bar {" in block
    # Shared media card stays permanently in the deck; video/music iframes live in the right dock.
    assert ".panel-deck > .ben-bar { display: flex;" in block
    assert "container-type: inline-size;" in block
    assert ".ben-bar[data-media-mode=\"videos\"] .ben-pane-videos" not in block
    assert ".ben-bar[data-media-mode=\"music\"] .ben-pane-music" not in block
    # Old sx7-deck-fit chat-hide rule is gone.
    assert "max-width: 1799px" not in block
    # PULSE hint stays harmless (no chat-push auto-hide).
    source = js_text()
    assert "function syncPulseDockHint" in source
    assert "Order Flow Pulse is docked away while btc_lord chat is open" not in source
