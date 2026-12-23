"""Offline tests for btc_lord's Video Pulse / music backend and media-card routes."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from sika_x7_agent import video_pulse_tool as vpt
from sika_x7_agent.api.app import create_app
from sika_x7_agent.judge.agent import CHAT_INSTRUCTIONS, LEAN_CHAT_INSTRUCTIONS
from sika_x7_agent.tools.read_tools import ROLE_TOOLS
from sika_x7_agent.tools.read_tools import find_videos as read_find_videos
from tests.test_api import API_KEY, auth_headers, build_service
from tests.ui_source import ui_source_text

NOW = time.time()


@pytest.fixture(autouse=True)
def _fresh_video_state():
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="",
        tavily_api_key="",
        yt_max_daily_search=40,
        yt_api_base="https://www.googleapis.com/youtube/v3",
        tavily_api_base="https://api.tavily.com",
        planner_api_key="",
        planner_api_base="https://planner.invalid/v1",
        planner_model="",
    )
    vpt._LAST_DISCOVER = 0.0  # noqa: SLF001 - reset module timer between tests
    yield


def _yt_video_item(
    vid: str,
    *,
    title: str = "Bitcoin ETF flows explained",
    embeddable: bool = True,
    privacy: str = "public",
    live: str = "none",
    dur: str = "PT4M10S",
    views: str = "1500",
    published: str | None = None,
) -> dict:
    return {
        "id": vid,
        "snippet": {
            "title": title,
            "channelTitle": "CoinDesk",
            "publishedAt": published
            or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 7200)),
            "liveBroadcastContent": live,
            "thumbnails": {"high": {"url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}},
        },
        "contentDetails": {"duration": dur},
        "statistics": {"viewCount": views},
        "status": {"embeddable": embeddable, "privacyStatus": privacy},
    }


def _search_item(vid: str) -> dict:
    return {"id": {"videoId": vid}, "snippet": {"title": "x"}}


# ---------------------------------------------------------------------------
# Module: anti-slop hydration + quota/cap
# ---------------------------------------------------------------------------
def test_hydrate_filters_non_embeddable_clickbait_shorts_private_upcoming(monkeypatch):
    vpt.configure_video_pulse(db_path=":memory:", youtube_api_key="test-key")
    items = [
        _yt_video_item("GOODVID0001", title="FOMC press conference recap"),
        _yt_video_item("NOEMBED0002", embeddable=False),
        _yt_video_item("CLICKBAI003", title="BITCOIN 100x GUARANTEED — buy now"),
        _yt_video_item("SHORTVID004", dur="PT40S"),
        _yt_video_item("PRIVATE0005", privacy="private"),
        _yt_video_item("UPCOMING006", live="upcoming"),
        _yt_video_item("LIVEVID0007", live="live", dur="P0D", title="LIVE: Fed decision"),
    ]
    calls = []

    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        calls.append((endpoint, params, is_search))
        return {"items": items}

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    out = vpt._hydrate_videos([it["id"] for it in items], skip_shorts=True)  # noqa: SLF001
    ids = [v["id"] for v in out]
    assert set(ids) == {"GOODVID0001", "LIVEVID0007"}
    live = next(v for v in out if v["id"] == "LIVEVID0007")
    assert live["is_live"] is True and live["tag"] == "LIVE" and live["dur"] == "LIVE"
    good = next(v for v in out if v["id"] == "GOODVID0001")
    assert good["embed_url"].startswith("https://www.youtube-nocookie.com/embed/GOODVID0001")
    assert good["thumb"].startswith("https://i.ytimg.com/")
    assert good["tag"] in ("BRIEF", "DEEP")
    assert calls and calls[0][0] == "videos" and calls[0][2] is False
    # No secret key ever appears in UI payloads.
    assert "test-key" not in str(out)


def test_usage_caps_and_search_quota(monkeypatch):
    vpt.configure_video_pulse(db_path=":memory:", youtube_api_key="k", yt_max_daily_search=2)
    assert vpt.get_yt_usage_today()["yt_configured"] is True

    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        if is_search:
            vpt._record_usage(search_calls=1, units=vpt.SEARCH_UNIT_COST)  # noqa: SLF001
        return {"items": []}

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    assert vpt._can_yt_search() is True  # noqa: SLF001
    vpt._record_usage(search_calls=1, units=vpt.SEARCH_UNIT_COST)  # noqa: SLF001
    vpt._record_usage(search_calls=1, units=vpt.SEARCH_UNIT_COST)  # noqa: SLF001
    assert vpt._can_yt_search() is False  # noqa: SLF001
    usage = vpt.get_yt_usage_today()
    assert usage["search_calls"] == 2 and usage["search_cap"] == 2
    assert usage["units_est"] == 200

    # Over the cap: no search.list call, falls back to local desk videos.
    called = []

    def fail_if_called(*a, **k):
        called.append(1)
        raise AssertionError("search must not be called over cap")

    monkeypatch.setattr(vpt, "_yt_get", fail_if_called)
    vpt._save_videos(  # noqa: SLF001
        [
            {
                "id": "LOCALVID001",
                "handle": "@CoinDesk",
                "ch": "CoinDesk",
                "title": "Ethereum quantum upgrade explained",
                "thumb": "https://i.ytimg.com/vi/LOCALVID001/hqdefault.jpg",
                "published_at": "",
                "ts_epoch": NOW - 3600,
                "dur_sec": 240,
                "dur": "4:00",
                "views": 900,
                "is_live": False,
                "tag": "DEEP",
                "score": 1.0,
                "embed_url": "https://www.youtube-nocookie.com/embed/LOCALVID001?rel=0&modestbranding=1",
                "watch_url": "https://www.youtube.com/watch?v=LOCALVID001",
            }
        ]
    )
    res = vpt.find_videos("quantum upgrade", max_results=3)
    assert res["src"] == "local_feed"
    assert [v["id"] for v in res["videos"]] == ["LOCALVID001"]
    assert called == []


# ---------------------------------------------------------------------------
# Module: search + cache + Tavily fallback
# ---------------------------------------------------------------------------
def test_search_query_cache_and_parallel_tavily(monkeypatch):
    vpt.configure_video_pulse(
        db_path=":memory:", youtube_api_key="k", tavily_api_key="tv", yt_max_daily_search=10
    )
    search_calls = []

    def fake_session_get(self, url, params=None, timeout=None):
        search_calls.append(dict(params or {}))

        class R:
            def raise_for_status(self):
                return None

            def json(self):
                if url.endswith("/search"):
                    return {"items": [_search_item("VIDSEARCH01")]}
                ids = str((params or {}).get("id") or "VIDSEARCH01").split(",")
                titles = {
                    "VIDSEARCH01": "Bittensor quantum upgrade",
                    "TAVILYVID02": "Upgrade walkthrough",
                }
                return {"items": [_yt_video_item(v, title=titles.get(v, "Clip")) for v in ids]}

        return R()

    monkeypatch.setattr(vpt.requests.Session, "get", fake_session_get)

    def fake_tavily_post(payload):
        return {
            "answer": "Tavily says the upgrade ships in Q2.",
            "results": [
                {
                    "url": "https://www.coindesk.com/markets/btc",
                    "title": "CoinDesk coverage",
                    "content": "Details about the event.",
                },
                {
                    "url": "https://www.youtube.com/watch?v=TAVILYVID02",
                    "title": "Upgrade walkthrough",
                    "content": "Video",
                },
            ],
        }

    monkeypatch.setattr(vpt, "_tavily_post", fake_tavily_post)

    res = vpt.manual_search("quantum upgrade", coin="TAO", fire_tavily=True, max_results=4)
    assert res["ok"] is True
    assert res["src"].endswith("+web")
    assert res["videos"][0]["id"] == "VIDSEARCH01"
    assert any(v["id"] == "TAVILYVID02" for v in res["videos"])
    assert res["tavily"]["ok"] is True
    assert res["tavily"]["answer"].startswith("Tavily says")
    assert res["tavily"]["results"][0]["domain"] == "coindesk.com"
    brief = res["brief"]
    assert brief and brief["headline"].startswith("Tavily says")
    assert brief["points"] and brief["sources"][0]["domain"] == "coindesk.com"
    assert brief["caveat"] and brief["as_of"].endswith("Z")
    # Bittensor disambiguation from local overrides without network.
    assert "Bittensor" in res["q"]
    # YouTube search params: embeddable filter + type=video
    yt_search = [c for c in search_calls if c.get("q") and c.get("type") == "video"]
    assert yt_search and yt_search[0]["videoEmbeddable"] == "true"

    # Second call hits the 12h cache and spends no YouTube search.
    before = len(search_calls)
    res2 = vpt.manual_search("quantum upgrade", coin="TAO", max_results=4)
    assert res2["cached"] is True
    assert [v["id"] for v in res2["videos"]] == ["VIDSEARCH01"]
    assert len([c for c in search_calls[before:] if c.get("type") == "video"]) == 0


def test_search_without_keys_returns_actionable_errors(monkeypatch):
    monkeypatch.setattr(vpt.requests.Session, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net")))
    monkeypatch.setattr(vpt.requests.Session, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net")))
    res = vpt.manual_search("ethereum ETF", fire_tavily=True)
    assert res["ok"] is False
    assert res["videos"] == []
    assert res["yt_error"] == "youtube_not_configured"
    assert res["tavily"]["ok"] is False and res["tavily"]["error"] == "web_search_not_configured"
    feed = vpt.get_pulse_feed(limit=5)
    assert feed["count"] == 0 and feed["usage"]["yt_configured"] is False
    refresh = vpt.refresh_desk_feed()
    assert refresh["ok"] is False and refresh["reason"] == "youtube_not_configured"


# ---------------------------------------------------------------------------
# Module: music
# ---------------------------------------------------------------------------
def test_music_search_uses_music_category_and_cache(monkeypatch):
    vpt.configure_video_pulse(db_path=":memory:", youtube_api_key="k", yt_max_daily_search=10)
    params_seen = []

    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        params_seen.append((endpoint, dict(params), is_search))
        if endpoint == "search":
            return {"items": [_search_item("MUSICVID001")]}
        return {
            "items": [
                _yt_video_item(
                    "MUSICVID001",
                    title="Ghana Highlife Mix — Best of Highlife",
                    dur="PT45M",
                    views="42000",
                    live="none",
                )
            ]
        }

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    res = vpt.music_search("Ghana highlife", max_results=5)
    assert res["ok"] is True and res["src"] == "youtube_api"
    assert res["videos"][0]["tag"] == "MUSIC"
    assert res["videos"][0]["id"] == "MUSICVID001"
    search = [p for (ep, p, is_s) in params_seen if ep == "search" and is_s]
    assert search and search[0]["videoCategoryId"] == "10"
    assert search[0]["videoEmbeddable"] == "true"

    # Cached second call spends no search.
    n = len(params_seen)
    res2 = vpt.music_search("Ghana highlife", max_results=5)
    assert res2["cached"] is True and len(params_seen) == n

    # Empty query falls back to the calm default station.
    res3 = vpt.music_search("", max_results=5)
    assert res3["query"] == vpt.DEFAULT_MUSIC_QUERY

    stations = vpt.music_stations()
    assert any(s["id"] == "lofi" for s in stations) and any(s["id"] == "highlife" for s in stations)


def test_music_without_key_reports_not_configured(monkeypatch):
    monkeypatch.setattr(
        vpt.requests.Session, "post", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net"))
    )
    res = vpt.music_search("lofi")
    assert res["ok"] is False and res["videos"] == []
    assert res["error"] == "youtube_not_configured"


# ---------------------------------------------------------------------------
# Intent helpers
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("msg", "is_music", "query_has"),
    [
        ("play some music", True, ""),
        ("put on some lofi beats while I trade", True, "lofi"),
        ("play Ghana highlife", True, "highlife"),
        ("can you play jazz for me", True, "jazz"),
        ("play music please", True, ""),
        ("show me a video about the FOMC press conference", False, ""),
        ("what is on my watchlist?", False, ""),
        ("play the breakout retest", False, ""),
        ("watch BTC 4h structure", False, ""),
        ("play BTC video about the halving", False, ""),
    ],
)
def test_detect_music_intent(msg, is_music, query_has):
    out = vpt.detect_music_intent(msg)
    assert out["is_music"] is is_music
    if query_has:
        assert query_has in out["query"].lower()


def test_video_intent_and_query_cleanup():
    assert vpt.is_video_request("show me a video about HOME")
    assert vpt.is_video_request("any youtube clips on the quantum upgrade?")
    assert not vpt.is_video_request("what's on my watchlist?")
    assert not vpt.is_video_request("watch the chart")
    assert not vpt.is_video_request("play some music")
    assert vpt.video_query_from_message("show me a video about the quantum upgrade") == (
        "quantum upgrade"
    )
    assert vpt.video_query_from_message("show me a video about HOME") == "HOME"


# ---------------------------------------------------------------------------
# LLM tool + prompts
# ---------------------------------------------------------------------------
def test_read_tool_find_videos_is_copilot_only_and_sanitises():
    assert "find_videos" in ROLE_TOOLS["copilot"]
    assert "find_videos" not in ROLE_TOOLS["judge"]
    assert "find_videos" not in ROLE_TOOLS["skeptic"]
    for needle in ("find_videos", "untrusted", "never invent", "Music"):
        assert needle in CHAT_INSTRUCTIONS
    for needle in ("media_videos", "music_playing", "untrusted"):
        assert needle in LEAN_CHAT_INSTRUCTIONS

    seen = {}

    def loader(q, c):
        seen["q"], seen["c"] = q, c
        return {
            "q": q,
            "src": "youtube_api",
            "videos": [
                {"id": "GOODVID0001", "title": "Fed \x00recap", "ch": "CoinDesk", "dur": "4:10", "age": "2h", "live": False},
                {"id": "bad id", "title": "should be dropped"},
            ],
        }

    out = read_find_videos({"video_finder": loader}, "fomc recap", coin="btc")
    assert seen == {"q": "fomc recap", "c": "BTC"}
    assert out["available"] is True
    assert [v["id"] for v in out["videos"]] == ["GOODVID0001"]
    assert "\x00" not in out["videos"][0]["title"]
    assert "untrusted" in out["note"]
    assert read_find_videos({}, "fomc") == {"available": False, "reason": "video_finder_unavailable"}
    assert read_find_videos({"video_finder": loader}, " ")["reason"] == "invalid_query"
    bad = read_find_videos({"video_finder": lambda q, c: (_ for _ in ()).throw(RuntimeError())}, "fomc")
    assert bad == {"available": False, "reason": "video_search_failed"}


# ---------------------------------------------------------------------------
# Orchestrator chat hooks
# ---------------------------------------------------------------------------
def test_chat_music_request_attaches_playable_payload(monkeypatch):
    svc = build_service()
    svc.scan()
    monkeypatch.setattr(
        vpt,
        "music_search",
        lambda q="", max_results=8: {
            "ok": True,
            "query": "lofi beats",
            "src": "youtube_api",
            "cached": False,
            "error": "",
            "videos": [{"id": "MUSICVID001", "title": "Lofi Beats", "ch": "Chill", "dur": "1:00:00", "age": "1d", "live": False, "tag": "MUSIC", "thumb": "https://i.ytimg.com/vi/MUSICVID001/hqdefault.jpg"}],
            "usage": vpt.get_yt_usage_today(),
        },
    )
    out = svc.chat("play some lofi beats", symbol="BTCUSDT", interval="1h")
    assert out["music"]["videos"][0]["id"] == "MUSICVID001"
    events = [a["event"] for a in svc.ledger.list_audit(limit=20)]
    assert "media_music" in events
    assert "videos" not in out


def test_chat_video_request_attaches_videos_and_skips_on_plain_chat(monkeypatch):
    svc = build_service()
    svc.scan()
    monkeypatch.setattr(
        vpt,
        "find_videos",
        lambda q, coin=None, max_results=3: {
            "q": q,
            "src": "youtube_api",
            "cached": False,
            "videos": [{"id": "GOODVID0001", "title": "FOMC recap", "ch": "CoinDesk", "dur": "4:10", "age": "2h", "live": False, "tag": "DEEP", "thumb": "https://i.ytimg.com/vi/GOODVID0001/hqdefault.jpg"}],
        },
    )
    out = svc.chat("show me a video about the FOMC press conference", symbol="ETHUSDT", interval="1h")
    assert out["videos"]["videos"][0]["id"] == "GOODVID0001"
    assert "music" not in out
    events = [a["event"] for a in svc.ledger.list_audit(limit=20)]
    assert "media_videos" in events

    plain = svc.chat("How is the chart structure?", symbol="BTCUSDT", interval="1h")
    assert "videos" not in plain and "music" not in plain


def test_service_video_methods_degrade_without_keys():
    svc = build_service()
    st = svc.video_status()
    assert st["yt_configured"] is False and st["tavily_configured"] is False
    assert any(s["id"] == "lofi" for s in st["stations"])
    assert svc.video_feed(mode="all", limit=5)["count"] == 0
    assert svc.video_refresh()["ok"] is False
    music = svc.video_music("lofi")
    assert music["ok"] is False
    search = svc.video_search("ethereum ETF", fire_tavily=False)
    assert search["ok"] is False
    assert svc.start_video_warmup() is None


# ---------------------------------------------------------------------------
# HTTP routes + CSP
# ---------------------------------------------------------------------------
def test_video_routes_auth_validation_and_csp(monkeypatch, tmp_path):
    from sika_x7_agent.api import app as app_mod

    # Exercise the "mascot art absent" branch regardless of shipped static assets.
    monkeypatch.setattr(app_mod, "BTC_LORD_ART_PATH", tmp_path / "missing_btc_lord.png")
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    monkeypatch.setattr(
        vpt,
        "manual_search",
        lambda query, coin=None, fire_tavily=False, force_youtube=False, max_results=6: {
            "ok": True,
            "q": f"{coin or ''} {query}".strip(),
            "coin": coin,
            "src": "youtube_api",
            "cached": False,
            "yt_error": "",
            "videos": [{"id": "GOODVID0001", "title": "T", "ch": "C", "thumb": "https://i.ytimg.com/vi/GOODVID0001/hqdefault.jpg", "age": "1h", "dur": "4:00", "views": 1, "live": False, "tag": "DEEP", "embed_url": "https://www.youtube-nocookie.com/embed/GOODVID0001?rel=0&modestbranding=1", "watch_url": "https://www.youtube.com/watch?v=GOODVID0001"}],
            "tavily": None,
            "usage": vpt.get_yt_usage_today(),
        },
    )
    monkeypatch.setattr(
        vpt,
        "get_pulse_feed",
        lambda limit=12, mode="all": {"mode": mode, "count": 0, "videos": [], "usage": vpt.get_yt_usage_today()},
    )
    with TestClient(app) as c:
        assert c.get("/api/video/status").status_code == 401
        assert c.post("/api/video/search", json={"query": "x"}).status_code == 401
        h = auth_headers()
        st = c.get("/api/video/status", headers=h)
        assert st.status_code == 200
        body = st.json()
        assert body["yt_configured"] is False and isinstance(body["stations"], list)
        assert "tavily" not in st.text.lower()
        # CSP: YouTube embeds + thumbnails allowed; scripts stay hash-pinned.
        csp = st.headers.get("content-security-policy", "")
        assert "frame-src https://www.youtube-nocookie.com https://www.youtube.com" in csp
        assert "img-src 'self' data: https://i.ytimg.com https://img.youtube.com" in csp
        feed = c.get("/api/video/feed?mode=all&limit=5", headers=h)
        assert feed.status_code == 200 and feed.json()["count"] == 0
        assert c.get("/api/video/feed?mode=bogus", headers=h).status_code == 422
        assert c.post("/api/video/search", headers=h, json={}).status_code == 422
        sr = c.post("/api/video/search", headers=h, json={"query": "quantum upgrade", "coin": "tao"})
        assert sr.status_code == 200
        assert sr.json()["videos"][0]["id"] == "GOODVID0001"
        assert sr.json()["coin"] == "TAO"
        mus = c.post("/api/video/music", headers=h, json={"query": "lofi"})
        assert mus.status_code == 200 and mus.json()["ok"] is False
        ref = c.post("/api/video/refresh", headers=h)
        assert ref.status_code == 200 and ref.json()["ok"] is False
        # Owner-supplied mascot art route: 404 when absent, PNG when present.
        assert c.get("/assets/btc_lord.png").status_code == 404


def test_btc_lord_art_route_serves_png_when_present(monkeypatch, tmp_path):
    from sika_x7_agent.api import app as app_mod

    png = b"\x89PNG\r\n\x1a\n" + b"0" * 16
    art = tmp_path / "btc_lord.png"
    art.write_bytes(png)
    monkeypatch.setattr(app_mod, "BTC_LORD_ART_PATH", art)
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.get("/assets/btc_lord.png")
        assert r.status_code == 200 and r.content == png


# ---------------------------------------------------------------------------
# Shared #benBar media card UI (markup + controller + chat bridge)
# ---------------------------------------------------------------------------
def test_ui_media_card_markup_controller_and_chat_bridge():

    html = ui_source_text()
    # One shared card: Flag + Videos + Music tabs inside #benBar.
    assert html.count('id="benBar"') == 1
    for token in (
        'data-media-mode="flag"',
        'id="benFlagCv"',
        'id="benBgImg"',
        'id="benBotAnchor"',
        'id="benBotImg"',
        'id="benBubble"',
        'id="benSparks"',
        'id="benGear"',
        'id="benPop"',
        'data-ben-mode="flag"',
        'data-ben-mode="videos"',
        'data-ben-mode="music"',
        'id="benVidQuery"',
        'id="benVidGrid"',
        'id="benVidFrame"',
        'id="benVidBriefBox"',
        'id="benMusQuery"',
        'id="benMusBack"',
        'id="benMusStations"',
        'id="benMusFrame"',
        'id="benMusQueue"',
        'id="benBotFile"',
        'id="benBgFile"',
        'id="benBrStar"',
    ):
        assert token in html, token
    # Manual image control persists per browser; mascot route + placeholder fallback.
    assert "const CFG_KEY = 'sika_ben_cfg_v1'" in html
    assert "const BOT_KEY = 'sika_ben_bot_v1'" in html
    assert "const BG_KEY = 'sika_ben_bg_v1'" in html
    assert "localStorage.setItem(BOT_KEY" in html
    assert "loadBotFromSrc('/assets/btc_lord.png'" in html
    assert "bar.addEventListener('drop'" in html
    # 4K cloth shader upgrade: signed-distance star + wave heightfield, 2D fallback only when WebGL absent.
    assert "float sdStar5(vec2 p, float r, float rf)" in html
    assert "float waveH(vec2 uv, float t)" in html
    assert "canvas.getContext('webgl'" in html
    assert "function paintFallbackFlag()" in html
    # Chat bridge: music/video payloads from /api/chat auto-open the card.
    assert "function benMediaFromChat(j)" in html
    assert "card.attachChatPayload(j)" in html
    assert "attachChatPayload(j)" in html and "playMusicResult(j.music)" in html
    assert html.count("benMediaFromChat(j);") == 2
    # Videos pane talks only to the /api/video/* routes with the session API key header.
    for route in ("/api/video/feed?mode=", "/api/video/search", "/api/video/music", "/api/video/status", "/api/video/refresh"):
        assert route in html, route
    assert "sessionStorage.getItem(" in html
    assert "youtube-nocookie.com/embed/" in html
    # No secret or env-var names baked into the page.
    assert "YOUTUBE_API_KEY" not in html and "TAVILY_API_KEY" not in html
    assert "errTextFromBody" in html and "mapErrorCode" in html


# ---------------------------------------------------------------------------
# Error sanitisation: upstream failures must never echo URLs, keys or env names
# ---------------------------------------------------------------------------
def test_upstream_failures_do_not_leak_keys_or_env_names(monkeypatch):
    import requests

    secret = "AIzaFAKE_KEY_VALUE_1234567890"
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key=secret,
        tavily_api_key="tvly-FAKE_TAVILY_SECRET_123",
        yt_max_daily_search=10,
    )

    def boom(*args, **kwargs):
        raise requests.HTTPError(
            f"403 Client Error: Forbidden for url: https://www.googleapis.com/youtube/v3/search?key={secret}&q=btc"
        )

    monkeypatch.setattr(vpt, "_yt_get", boom)
    monkeypatch.setattr(vpt, "_tavily_post", boom)

    res = vpt.manual_search("bitcoin", fire_tavily=True, force_youtube=True)
    assert res["yt_error"] == "youtube_search_failed"
    assert res["tavily"]["ok"] is False
    assert res["tavily"]["error"] == "web_search_failed"
    blob = str(res)
    assert "AIza" not in blob and "tvly-" not in blob
    assert "key=" not in blob and "YOUTUBE_API_KEY" not in blob and "TAVILY_API_KEY" not in blob

    music = vpt.music_search("lofi")
    assert music["error"] in ("youtube_search_failed", "web_search_failed")
    blob2 = str(music)
    assert "AIza" not in blob2 and "tvly-" not in blob2
    assert "key=" not in blob2 and "YOUTUBE_API_KEY" not in blob2 and "TAVILY_API_KEY" not in blob2


def test_video_routes_never_return_raw_upstream_errors(monkeypatch):
    import requests

    secret = "AIzaFAKE_KEY_VALUE_1234567890"
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    # AgentService.__init__ reconfigures the media module from settings; set
    # the test keys afterwards so the mocked upstream calls are reached.
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key=secret,
        tavily_api_key="tvly-FAKE_TAVILY_SECRET_123",
        yt_max_daily_search=10,
    )

    def boom(*args, **kwargs):
        raise requests.HTTPError(f"url: https://api.example/search?key={secret}")

    monkeypatch.setattr(vpt, "_yt_get", boom)
    monkeypatch.setattr(vpt, "_tavily_post", boom)
    with TestClient(app) as c:
        r = c.post(
            "/api/video/search",
            json={"query": "bitcoin", "fire_tavily": True, "force_youtube": True},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["yt_error"] == "youtube_search_failed"
        assert body["web"]["error"] == "web_search_failed"
        assert "tavily" not in r.text.lower()
        assert secret not in r.text and "tvly-" not in r.text
        assert "key=" not in r.text and "YOUTUBE_API_KEY" not in r.text
        assert "TAVILY_API_KEY" not in r.text
        m = c.post(
            "/api/video/music",
            json={"query": "lofi"},
            headers=auth_headers(),
        )
        assert m.status_code == 200, m.text
        assert secret not in m.text and "key=" not in m.text
        assert "YOUTUBE_API_KEY" not in m.text and "TAVILY_API_KEY" not in m.text


def test_sanitize_ui_payload_strips_provider_names_in_nested_fields():
    raw = {
        "src": "youtube_api+web",
        "videos": [{"id": "GOODVID0001", "ch": "YouTube (Tavily)", "tag": "TAVILY"}],
        "tavily": {"answer": "Tavily says the upgrade ships in Q2."},
        "brief": {"headline": "Per Tavily, flows improved.", "points": ["tavily result"], "sources": []},
    }
    clean = vpt.sanitize_ui_payload(raw)
    assert "YouTube (Tavily)" not in str(clean)
    assert clean["videos"][0]["ch"] == "YouTube"
    assert clean["videos"][0]["tag"].lower() == "web"
    assert clean["web"]["answer"].startswith("web says")
    assert "tavily" not in str(clean).lower()
    assert "Tavily" not in str(clean)


def test_video_search_api_with_brief_returns_structured_payload_and_no_provider_leak(monkeypatch):
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    captured = {}

    def fake_manual_search(query, coin=None, fire_tavily=False, force_youtube=False, max_results=6):
        captured["fire_tavily"] = fire_tavily
        return {
            "ok": True,
            "q": f"{coin or ''} {query}".strip(),
            "coin": coin,
            "src": "youtube_api+web",
            "cached": False,
            "yt_error": "",
            "videos": [{
                "id": "GOODVID0001", "title": "T", "ch": "YouTube (Tavily)",
                "thumb": "https://i.ytimg.com/vi/GOODVID0001/hqdefault.jpg",
                "age": "1h", "dur": "4:00", "views": 1, "live": False, "tag": "TAVILY",
                "embed_url": "https://www.youtube-nocookie.com/embed/GOODVID0001?rel=0&modestbranding=1",
                "watch_url": "https://www.youtube.com/watch?v=GOODVID0001",
            }],
            "tavily": {"ok": True, "answer": "Tavily says the upgrade ships in Q2.", "results": []},
            "brief": {
                "headline": "Upgrade ships in Q2.",
                "points": ["First point", "Second point"],
                "caveat": "Context only, not a trade signal.",
                "sources": [{"title": "CoinDesk", "url": "https://www.coindesk.com/markets/btc", "domain": "coindesk.com"}],
                "as_of": "2026-12-23T00:00:00Z",
            },
            "usage": vpt.get_yt_usage_today(),
        }

    monkeypatch.setattr(vpt, "manual_search", fake_manual_search)
    with TestClient(app) as c:
        sr = c.post(
            "/api/video/search",
            headers=auth_headers(),
            json={"query": "quantum upgrade", "coin": "tao", "with_brief": True},
        )
        assert sr.status_code == 200
        assert captured["fire_tavily"] is True
        body = sr.json()
        brief = body["brief"]
        assert brief["headline"] == "Upgrade ships in Q2."
        assert brief["points"] == ["First point", "Second point"]
        assert brief["caveat"] and brief["as_of"].endswith("Z")
        assert brief["sources"][0]["domain"] == "coindesk.com"
        assert "YouTube (Tavily)" not in str(body)
        assert "Tavily says" not in str(body)
        assert "tavily" not in str(body).lower()
        assert body["videos"][0]["ch"] == "YouTube"


# ---------------------------------------------------------------------------
# LLM query planner + hardened search/fallback
# ---------------------------------------------------------------------------
def test_query_planner_llm_payload_and_normalization(monkeypatch):
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="",
        tavily_api_key="",
        planner_api_key="planner-test-key",
        planner_api_base="https://planner.example/v1",
        planner_model="deepseek/test-model",
    )
    captured = []
    responses = [
        {
            "choices": [{
                "message": {"content": (
                    '{"yt_query":"Ghana gospel worship songs mix",'
                    '"web_query":"Ghana gospel worship",'
                    '"video_category_id":null,"order":"relevance","recent_days":14,'
                    '"exclude_terms":["conference","sermon","interview"]}'
                )}
            }]
        },
        {
            "choices": [{
                "message": {"content": (
                    '```json\n{"yt_query":"AI breakthrough math news",'
                    '"web_query":"AI breakthrough math latest","video_category_id":null,'
                    '"order":"date","recent_days":7,"exclude_terms":["spam"]}\n```'
                )}
            }]
        },
    ]

    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return responses.pop(0)

    def fake_post(self, url, headers=None, json=None, timeout=None):
        captured.append({"url": url, "headers": headers or {}, "json": json or {}, "timeout": timeout})
        return Resp()

    monkeypatch.setattr(vpt.requests.Session, "post", fake_post)

    music = vpt.plan_search_query("Ghana gospel worship", mode="music")
    assert music["yt_query"] == "Ghana gospel worship songs mix"
    assert music["web_query"] == "Ghana gospel worship"
    assert music["video_category_id"] == "10"
    assert music["order"] == "relevance"
    assert music["exclude_terms"] == ["conference", "sermon", "interview"]

    news = vpt.plan_search_query(
        "gimme the latest trending news about AI break through in Math",
        mode="video",
        active_coin="BTCUSDT",
    )
    assert news["yt_query"] == "AI breakthrough math news"
    assert news["order"] == "date"
    assert news["recent_days"] == 7
    assert news["video_category_id"] is None

    assert captured and all(c["timeout"] <= 5 for c in captured)
    assert all(c["json"]["temperature"] == 0.1 for c in captured)
    assert all(c["json"]["max_tokens"] == 180 for c in captured)
    assert all(c["json"].get("reasoning") == {"enabled": False} for c in captured)
    assert all("key=" not in c["url"] for c in captured)
    assert captured[0]["headers"]["Authorization"].startswith("Bearer ")


def test_query_planner_malformed_and_timeout_fallback(monkeypatch):
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="",
        tavily_api_key="",
        planner_api_key="planner-test-key",
        planner_api_base="https://planner.example/v1",
        planner_model="deepseek/test-model",
    )
    monkeypatch.setattr(
        vpt,
        "_planner_post",
        lambda payload: {"choices": [{"message": {"content": "not-json"}}]},
    )
    fallback = vpt._fallback_query_plan(  # noqa: SLF001
        "gimme the latest trending news about AI break through in Math",
        "video",
        "BTCUSDT",
    )
    plan = vpt.plan_search_query(
        "gimme the latest trending news about AI break through in Math",
        mode="video",
        active_coin="BTCUSDT",
    )
    assert plan == fallback
    assert plan["yt_query"] == "AI breakthrough Math news"
    assert "bitcoin" not in plan["yt_query"].lower()
    assert plan["order"] == "date" and plan["recent_days"] == 7

    monkeypatch.setattr(vpt, "_planner_post", lambda payload: (_ for _ in ()).throw(TimeoutError()))
    music = vpt.plan_search_query("Ghana gospel worship", mode="music")
    assert music == vpt._fallback_query_plan("Ghana gospel worship", "music", None)  # noqa: SLF001
    assert music["yt_query"] == "Ghana gospel worship songs mix"
    assert music["video_category_id"] == "10"

    news = vpt.plan_search_query("latest video news about btc", mode="video", active_coin="BTCUSDT")
    assert "Bitcoin" in news["yt_query"] and "BTC" in news["yt_query"]
    assert news["order"] == "date"


def test_manual_search_uses_planned_news_query_and_date_order(monkeypatch):
    vpt.configure_video_pulse(db_path=":memory:", youtube_api_key="k", yt_max_daily_search=10)
    search_calls = []

    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        if is_search:
            search_calls.append(dict(params))
            return {"items": [_search_item("GOODVID0001")]}
        return {"items": [_yt_video_item("GOODVID0001", title="Bitcoin latest news")]}

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    res = vpt.manual_search(
        "latest video news about btc",
        coin="BTCUSDT",
        fire_tavily=False,
        force_youtube=True,
    )
    assert res["ok"] is True
    assert search_calls and search_calls[0]["q"] == "Bitcoin BTC news"
    assert search_calls[0]["order"] == "date"
    assert search_calls[0]["type"] == "video"
    assert search_calls[0]["videoEmbeddable"] == "true"
    assert search_calls[0].get("publishedAfter")


def test_video_search_web_fallback_strict_ids_real_channels_and_brief(monkeypatch):
    import requests

    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    secret = "AIzaFAKE_YOUTUBE_KEY_12345"
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key=secret,
        tavily_api_key="tvly-FAKE-WEB-KEY",
        yt_max_daily_search=10,
        planner_api_key="",
        planner_model="",
    )

    def yt_boom(*args, **kwargs):
        raise requests.HTTPError(
            f"429 Client Error: Too Many Requests for url: https://www.googleapis.com/youtube/v3/search?key={secret}"
        )

    monkeypatch.setattr(vpt, "_yt_get", yt_boom)

    def fake_tavily_post(payload):
        if "site:youtube.com" in str(payload.get("query") or ""):
            return {
                "results": [
                    {"url": "https://www.youtube.com/watch?v=GOODVID0001", "title": "AI breakthrough explainer", "content": "brief"},
                    {"url": "https://youtu.be/GOODVID0002", "title": "Math breakthrough news", "content": "brief"},
                    {"url": "https://www.youtube.com/watch?v=TOOLONG123456", "title": "Invalid long id", "content": "x"},
                    {"url": "https://example.com/watch?v=EVILVID0001", "title": "Not YouTube", "content": "x"},
                ]
            }
        return {
            "answer": "AI math results improved this week. Details remain limited.",
            "results": [
                {"url": "https://www.coindesk.com/markets/ai-math", "title": "AI math coverage", "content": "Context"},
                {"url": "https://www.youtube.com/watch?v=GOODVID0001", "title": "AI breakthrough explainer", "content": "Video"},
            ],
        }

    monkeypatch.setattr(vpt, "_tavily_post", fake_tavily_post)
    channels = {"GOODVID0001": "Real AI Channel", "GOODVID0002": "Real Math Channel"}
    monkeypatch.setattr(
        vpt,
        "_oembed_video",
        lambda vid: (
            {"title": f"{channels[vid]} video", "ch": channels[vid], "thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"}
            if vid in channels
            else None
        ),
    )
    with TestClient(app) as c:
        r = c.post(
            "/api/video/search",
            headers=auth_headers(),
            json={
                "query": "gimme the latest trending news about AI break through in Math",
                "coin": "BTCUSDT",
                "with_brief": True,
                "force_youtube": True,
                "max_results": 8,
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        ids = [v["id"] for v in body["videos"]]
        assert "GOODVID0001" in ids and "GOODVID0002" in ids
        assert all(len(vid) == 11 for vid in ids)
        assert "TOOLONG123456" not in ids and "EVILVID0001" not in ids
        chans = {v["id"]: v["ch"] for v in body["videos"]}
        assert chans["GOODVID0001"] == "Real AI Channel"
        assert chans["GOODVID0002"] == "Real Math Channel"
        brief = body["brief"]
        assert brief["headline"].startswith("AI math results")
        assert brief["points"] and brief["sources"]
        text = r.text.lower()
        assert "tavily" not in text and "openrouter" not in text and "deepseek" not in text
        assert "key=" not in text and "youtube_api_key" not in text
        assert "web" in body["src"]



def test_video_search_web_fallback_runs_without_brief_toggle(monkeypatch):
    import requests

    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="k",
        tavily_api_key="tv",
        yt_max_daily_search=10,
        planner_api_key="",
        planner_model="",
    )
    monkeypatch.setattr(
        vpt,
        "_yt_get",
        lambda *a, **k: (_ for _ in ()).throw(requests.HTTPError("429 key=secret")),
    )
    monkeypatch.setattr(
        vpt,
        "_tavily_post",
        lambda payload: {
            "results": [
                {"url": "https://www.youtube.com/watch?v=GOODVID0001", "title": "BTC news clip", "content": "x"},
            ]
        },
    )
    monkeypatch.setattr(
        vpt,
        "_oembed_video",
        lambda vid: {"title": "BTC news clip", "ch": "Real News Channel", "thumb": ""} if vid == "GOODVID0001" else None,
    )
    res = vpt.manual_search("latest video news about btc", fire_tavily=False, force_youtube=True)
    assert res["ok"] is True and res["src"] == "web"
    assert res["brief"] is None
    assert res["videos"][0]["id"] == "GOODVID0001"
    assert res["videos"][0]["ch"] == "Real News Channel"
    assert "key=" not in str(res)

def test_video_search_failure_paths_are_independent(monkeypatch):
    import requests

    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="k",
        tavily_api_key="tv",
        yt_max_daily_search=10,
        planner_api_key="",
        planner_model="",
    )
    # Failing brief must not hide valid YouTube results.
    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        if endpoint == "search":
            return {"items": [_search_item("GOODVID0001")]}
        return {"items": [_yt_video_item("GOODVID0001", title="Valid clip")]}

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    monkeypatch.setattr(vpt, "_tavily_post", lambda payload: (_ for _ in ()).throw(RuntimeError("web down")))
    with TestClient(app) as c:
        r = c.post(
            "/api/video/search",
            headers=auth_headers(),
            json={"query": "latest btc news", "with_brief": True, "force_youtube": True},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["videos"][0]["id"] == "GOODVID0001"
        assert body["brief"]["error"] == "web_search_failed"
        assert "tavily" not in r.text.lower()

    # Failing video call must not kill the structured brief.
    def yt_boom(*args, **kwargs):
        raise requests.HTTPError("403 key=secret")

    monkeypatch.setattr(vpt, "_yt_get", yt_boom)
    monkeypatch.setattr(
        vpt,
        "_tavily_post",
        lambda payload: {
            "answer": "Fresh market context is available. Watch the catalyst calendar.",
            "results": [{"url": "https://www.coindesk.com/markets/btc", "title": "BTC update", "content": "x"}],
        },
    )
    with TestClient(app) as c:
        r = c.post(
            "/api/video/search",
            headers=auth_headers(),
            json={"query": "latest btc news", "with_brief": True, "force_youtube": True},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["brief"]["headline"].startswith("Fresh market context")
        assert body["videos"] == []


def test_music_search_filters_conference_junk_and_uses_oembed_channels(monkeypatch):
    svc = build_service()
    app = create_app(svc, api_key=API_KEY)
    vpt.configure_video_pulse(
        db_path=":memory:",
        youtube_api_key="",
        tavily_api_key="tvly-FAKE-WEB-KEY",
        planner_api_key="",
        planner_model="",
    )
    seen_queries = []

    def fake_tavily_post(payload):
        seen_queries.append(str(payload.get("query") or ""))
        return {
            "results": [
                {"url": "https://www.youtube.com/watch?v=MUSICVID001", "title": "Ghana Gospel Worship Songs Mix", "content": "music"},
                {"url": "https://www.youtube.com/watch?v=CONFVID0002", "title": "Gospel Worship Conference 2026", "content": "event"},
                {"url": "https://www.youtube.com/watch?v=SERMONVID03", "title": "Sunday Sermon Worship", "content": "sermon"},
                {"url": "https://www.youtube.com/watch?v=INTERVIEW04", "title": "Interview with a gospel singer", "content": "interview"},
                {"url": "https://www.youtube.com/watch?v=BADSHORT001", "title": "Tiny", "content": "short"},
            ]
        }

    monkeypatch.setattr(vpt, "_tavily_post", fake_tavily_post)
    metas = {
        "MUSICVID001": {"title": "Ghana Gospel Worship Songs Mix", "ch": "Ghana Gospel Channel", "thumb": "https://i.ytimg.com/vi/MUSICVID001/hqdefault.jpg"},
        "CONFVID0002": {"title": "Conference", "ch": "Events", "thumb": ""},
        "SERMONVID03": {"title": "Sermon", "ch": "Church", "thumb": ""},
        "INTERVIEW04": {"title": "Interview", "ch": "Media", "thumb": ""},
    }
    monkeypatch.setattr(vpt, "_oembed_video", lambda vid: metas.get(vid))
    with TestClient(app) as c:
        r = c.post(
            "/api/video/music",
            headers=auth_headers(),
            json={"query": "Ghana gospel worship", "max_results": 8},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True
        assert [v["id"] for v in body["videos"]] == ["MUSICVID001"]
        assert body["videos"][0]["ch"] == "Ghana Gospel Channel"
        assert body["videos"][0]["tag"] == "MUSIC"
        assert seen_queries and seen_queries[0].startswith("Ghana gospel worship songs mix")
        text = r.text.lower()
        assert "tavily" not in text and "openrouter" not in text and "deepseek" not in text
        assert "key=" not in text


def test_music_search_youtube_api_filters_exclude_terms(monkeypatch):
    vpt.configure_video_pulse(db_path=":memory:", youtube_api_key="k", yt_max_daily_search=10)
    seen = []

    def fake_yt_get(endpoint, params, unit_cost=1, is_search=False):
        if endpoint == "search":
            seen.append(dict(params))
            return {"items": [_search_item("MUSICVID001"), _search_item("CONFVID0002")]}
        return {
            "items": [
                _yt_video_item("MUSICVID001", title="Ghana Gospel Worship Songs Mix", dur="PT30M"),
                _yt_video_item("CONFVID0002", title="Ghana Gospel Worship Conference", dur="PT1H"),
            ]
        }

    monkeypatch.setattr(vpt, "_yt_get", fake_yt_get)
    res = vpt.music_search("Ghana gospel worship", max_results=5)
    assert res["ok"] and res["src"] == "youtube_api"
    assert [v["id"] for v in res["videos"]] == ["MUSICVID001"]
    assert seen and seen[0]["videoCategoryId"] == "10"
    assert seen[0]["q"] == "Ghana gospel worship songs mix"


def test_voice_api_returns_media_payload_for_chat_bridge(monkeypatch):
    class FakeVoice:
        stt_configured = True
        tts_configured = False
        stt_model = "fake-stt"
        tts_model = "fake-tts"
        tts_voice = "Kore"
        stt_provider = "fake"
        tts_provider = None

        async def transcribe(self, audio, content_type):
            return "play some lofi music"

        def script_for(self, reply):
            return "Chale, lofi dey play.", "chill"

        async def synthesize(self, script, mood):
            return None

    svc = build_service()
    svc.scan()
    svc.voice = FakeVoice()  # type: ignore[assignment]
    monkeypatch.setattr(
        vpt,
        "music_search",
        lambda q="", max_results=8: {
            "ok": True,
            "query": "lofi songs mix",
            "src": "youtube_api",
            "cached": False,
            "error": "",
            "videos": [{
                "id": "MUSICVID001", "title": "Lofi Beats", "ch": "Chill",
                "dur": "1:00:00", "age": "1d", "live": False, "tag": "MUSIC",
                "thumb": "https://i.ytimg.com/vi/MUSICVID001/hqdefault.jpg",
            }],
            "usage": vpt.get_yt_usage_today(),
        },
    )
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post(
            "/api/voice/chat?symbol=BTCUSDT&interval=4h",
            content=b"voice-bytes",
            headers={**auth_headers(), "Content-Type": "audio/webm;codecs=opus"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["music"]["videos"][0]["id"] == "MUSICVID001"
        assert "videos" not in body
        assert "tavily" not in r.text.lower()


def test_cached_provider_labels_are_purged(tmp_path):
    db = tmp_path / "video_pulse.db"
    vpt.configure_video_pulse(db_path=str(db), youtube_api_key="", tavily_api_key="")
    old = {
        "id": "GOODVID0001",
        "handle": "@x",
        "ch": "YouTube (Tavily)",
        "title": "YouTube (Tavily) clip",
        "thumb": "https://i.ytimg.com/vi/GOODVID0001/hqdefault.jpg",
        "published_at": "",
        "ts_epoch": NOW - 60,
        "dur_sec": 120,
        "dur": "2:00",
        "views": 1,
        "is_live": False,
        "tag": "TAVILY",
        "score": 1.0,
    }
    vpt._save_videos([old])  # noqa: SLF001
    with vpt._DB_LOCK:  # noqa: SLF001
        vpt._CONN.execute(  # noqa: SLF001
            "INSERT OR REPLACE INTO yt_query_cache (q_key, payload_json, fetched_at) VALUES (?, ?, ?)",
            ("old:q", '{"videos":[{"ch":"YouTube (Tavily)","tag":"TAVILY"}],"src":"tavily"}', NOW),
        )
        vpt._CONN.commit()  # noqa: SLF001
    vpt.configure_video_pulse(db_path=str(db))
    with vpt._DB_LOCK:  # noqa: SLF001
        row = vpt._CONN.execute(  # noqa: SLF001
            "SELECT channel_title, title, tag FROM yt_videos WHERE video_id='GOODVID0001'"
        ).fetchone()
        cache_row = vpt._CONN.execute(  # noqa: SLF001
            "SELECT payload_json FROM yt_query_cache WHERE q_key='old:q'"
        ).fetchone()
    assert row == ("YouTube", "YouTube clip", "WEB")
    assert "tavily" not in str(cache_row[0]).lower()
