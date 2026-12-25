"""
news_catalyst_tool.py (v1.2) — Token-Frugal Crypto Catalyst & Unlock Lookup for sika_X7.

4-layer waterfall (~$0/mo to start, ~160-260 tokens per lookup):
  1) 6h persistent SQLite cache (0 credits, ~1ms)
  2) Optional Binance Announcements WebSocket buffer (requires BINANCE_API_KEY + websocket-client)
  3) Free crypto RSS feeds polled every 10 min (CoinDesk, Cointelegraph, Decrypt, The Defiant, CryptoSlate)
  4) Tavily basic search (1,000 free credits/mo, no card) gated by daily cap + catalyst ranking

Env vars (all optional — RSS works with zero keys):
  TAVILY_API_KEY          -> enables web search for unlocks / upgrades / small-cap catalysts
  TAVILY_MAX_DAILY_CALLS  -> safety cap (default: 25/day)
  CATALYST_DB_PATH        -> SQLite path (default: catalyst_cache.sqlite)
  BINANCE_API_KEY / BINANCE_API_SECRET -> optional real-time Binance Announcements WS
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import urllib.parse
from defusedxml import ElementTree as ET
from datetime import UTC, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from .http_resilience import retrying_adapter

# ========================
# CONFIG
# ========================
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = os.getenv("CATALYST_DB_PATH", "").strip() or str(
    _PROJECT_ROOT / "data" / "catalyst_cache.sqlite"
)
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
TAVILY_MAX_DAILY = int(os.getenv("TAVILY_MAX_DAILY_CALLS", "25") or "25")
TAVILY_TIME_RANGE = "month"         # "week", "month", or "year"
COIN_CACHE_TTL_SEC = 6 * 3600       # 6h per-coin cache
SUMMARY_CACHE_TTL_SEC = 3600        # 60m deterministic why-summary cache
RSS_POLL_INTERVAL_SEC = 600         # 10 min between RSS refreshes
MAX_ITEMS_FOR_LLM = 3               # hard cap -> keeps payload lean for DeepSeek
MAX_SNIPPET_CHARS = 220

RSS_FEEDS = {
    "coindesk": "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml",
    "cointelegraph": "https://cointelegraph.com/rss",
    "decrypt": "https://decrypt.co/feed",
    "thedefiant": "https://thedefiant.io/feed/",
    "cryptoslate": "https://cryptoslate.com/feed/",
}

# Disambiguate tricky/colliding tickers so search hits the RIGHT crypto project
PROJECT_OVERRIDES: Dict[str, str] = {
    "BTC": "Bitcoin",
    "ETH": "Ethereum",
    "SOL": "Solana",
    "XRP": "Ripple XRP",
    "BNB": "BNB Chain",
    "DOGE": "Dogecoin",
    "UNI": "Uniswap",
    "FIL": "Filecoin",
    "TAO": "Bittensor",
    "WLD": "Worldcoin",
    "LISTA": "Lista DAO",
    "RIVER": "RIVER satUSD token",
    "FF": "Falcon Finance",
    "MMT": "Momentum Sui DeFi",
    "HYPE": "Hyperliquid",
    "INIT": "Initia",
    "EDEN": "OpenEden",
    "GALA": "Gala Games",
    "VIRTUAL": "Virtuals Protocol",
    "FET": "Fetch.ai ASI",
    "1000PEPE": "PEPE meme coin",
    "1000FLOKI": "FLOKI",
}

SPAM_DOMAINS = (
    "priceprediction.net", "digitalcoinprice.com", "walletinvestor.com",
    "gov.capital", "coincodex.com", "cryptopredictions.com", "changelly.com",
    "ambcrypto.com", "bitcoinist.com", "youtube.com", "youtu.be",
)

UNLOCK_SITES = ("tokenomist.ai", "unlockclock.app", "dropstab.com")

CATALYST_KEYWORDS = re.compile(
    r"\b(unlock|unlocks|vesting|cliff|emissions|upgrade|mainnet|hard\s?fork|burn|claim|"
    r"airdrop|listing|listed|delist|delisting|removal|hack|exploit|drain|outage|sec|"
    r"etf|lawsuit|governance|vote|proposal|partnership|launch|buyback|mint|squeeze|liquidat)\w*\b",
    re.IGNORECASE,
)

SPECIFIC_CATALYST_RE = re.compile(
    r"(when is the next.{0,120}|scheduled for|releasing|releases|unlocks on|upcoming unlock|"
    r"phase[- ]?\d|claim.{0,60}open|top five wallets|top 10 wallets)",
    re.IGNORECASE,
)

OVERVIEW_SPAM_RE = re.compile(
    r"\b(price today|live price|marketcap and chart|what is [a-z0-9 ]+crypto|what is [a-z0-9 ]+dex\s+api)\b",
    re.IGNORECASE,
)
HTML_TAG_RE = re.compile(r"</?[a-zA-Z!][^>]*>")

SESSION = requests.Session()
SESSION.mount("https://", retrying_adapter())
SESSION.headers.update({"User-Agent": "sikaX7-Catalyst/1.2"})
_DB_LOCK = threading.Lock()
_LAST_RSS_POLL = 0.0


# ========================
# SQLITE PERSISTENT CACHE
# ========================
def _get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    if path != ":memory:":
        Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=15000;")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS headlines (
            url TEXT PRIMARY KEY,
            source TEXT,
            title TEXT,
            summary TEXT,
            pub_date TEXT,
            ts_epoch REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS coin_cache (
            ticker TEXT PRIMARY KEY,
            payload_json TEXT,
            fetched_at REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS ticker_names (
            ticker TEXT PRIMARY KEY,
            full_name TEXT,
            updated_at REAL
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS usage_log (
            day_utc TEXT PRIMARY KEY,
            tavily_calls INTEGER DEFAULT 0
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS summary_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT,
            fetched_at REAL
        )"""
    )
    conn.commit()
    return conn


_CONN = _get_conn()


def configure_catalyst(
    *,
    db_path: Optional[str] = None,
    tavily_api_key: Optional[str] = None,
    tavily_max_daily: Optional[int] = None,
) -> None:
    """Apply runtime settings (server-side only) and reopen the cache DB if needed."""
    global DB_PATH, TAVILY_API_KEY, TAVILY_MAX_DAILY, _CONN
    with _DB_LOCK:
        if tavily_api_key is not None:
            TAVILY_API_KEY = str(tavily_api_key).strip()
        if tavily_max_daily is not None:
            TAVILY_MAX_DAILY = max(0, int(tavily_max_daily))
        if db_path:
            new_path = str(db_path)
            if new_path != DB_PATH:
                DB_PATH = new_path
                try:
                    _CONN.close()
                except Exception:
                    pass
                _CONN = _get_conn()


# ========================
# TEXT / DOMAIN HELPERS
# ========================
def _is_non_english(text: str) -> bool:
    # Zero CJK/Hangul/Kana leaks: reject any CJK character outright.
    if re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        return True
    return len(re.findall(
        r"\b(der|die|das|und|über|für|auf|mit|nicht|enthält|während|kursdaten|avec|dans|pour|sont|para|las|los)\b",
        text.lower(),
    )) >= 3


def _is_junk_content(title: str, summary: str, url: str = "") -> bool:
    """Reject spam domains, CJK/non-English, YouTube and raw HTML leaks."""
    dom = _domain_of(url or "")
    if any(dom == sd or dom.endswith("." + sd) for sd in SPAM_DOMAINS):
        return True
    if url and ("youtube.com" in url.lower() or "youtu.be" in url.lower()):
        return True
    raw_title = str(title or "")
    raw_summary = str(summary or "")
    if HTML_TAG_RE.search(raw_title) or HTML_TAG_RE.search(raw_summary):
        return True
    blob = f"{raw_title} {raw_summary}".strip()
    if not blob:
        return True
    if _is_non_english(blob):
        return True
    return False


def _clean_text(raw: Optional[str], limit: int = MAX_SNIPPET_CHARS) -> str:
    if not raw:
        return ""
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > limit:
        txt = txt[: limit - 1].rstrip() + "…"
    return txt


def _extract_catalyst_snippet(raw: Optional[str], limit: int = MAX_SNIPPET_CHARS) -> str:
    """Strips HTML/iframe/markdown clutter and centers snippet around the best catalyst phrase."""
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = re.sub(r"<(script|style|iframe)[^>]*>.*?</\1>", " ", txt, flags=re.IGNORECASE | re.DOTALL)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r'[a-z-]*:\s*[a-z0-9#]+">', " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"#{1,6}\s*", " ", txt)
    txt = re.sub(r"(You may also like|Today[’']s Preview|Less than \d+ min read)", " ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) <= limit:
        return txt

    m = SPECIFIC_CATALYST_RE.search(txt) or CATALYST_KEYWORDS.search(txt)
    if m:
        start = max(0, m.start() - 40)
        end = min(len(txt), start + limit)
        chunk = txt[start:end].strip()
        prefix = "…" if start > 0 else ""
        suffix = "…" if end < len(txt) else ""
        return f"{prefix}{chunk}{suffix}"
    return txt[: limit - 1].rstrip() + "…"


def _norm_ticker(ticker: str) -> str:
    t = ticker.strip().upper().replace("/", "").replace("-", "")
    if t.endswith("USDT") and len(t) > 4:
        t = t[:-4]
    return t


def _domain_of(url: str) -> str:
    try:
        d = urllib.parse.urlparse(url).netloc.lower()
        d = d.split("@")[-1]          # fixes 'career@tokenomist.ai' -> 'tokenomist.ai'
        return d[4:] if d.startswith("www.") else d
    except Exception:
        return ""


def _today_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _can_spend_tavily() -> bool:
    if not TAVILY_API_KEY:
        return False
    with _DB_LOCK:
        row = _CONN.execute("SELECT tavily_calls FROM usage_log WHERE day_utc = ?", (_today_utc(),)).fetchone()
        used = row[0] if row else 0
        return used < TAVILY_MAX_DAILY


def tavily_available() -> bool:
    """True only when a server-side Tavily key exists and today's cap is not reached."""
    return bool(str(TAVILY_API_KEY or "").strip()) and _can_spend_tavily()


def _record_tavily_call() -> None:
    day = _today_utc()
    with _DB_LOCK:
        _CONN.execute(
            """INSERT INTO usage_log (day_utc, tavily_calls) VALUES (?, 1)
               ON CONFLICT(day_utc) DO UPDATE SET tavily_calls = tavily_calls + 1""",
            (day,),
        )
        _CONN.commit()


def get_tavily_usage_today() -> Dict[str, Any]:
    with _DB_LOCK:
        row = _CONN.execute("SELECT tavily_calls FROM usage_log WHERE day_utc = ?", (_today_utc(),)).fetchone()
        used = row[0] if row else 0
    return {"day_utc": _today_utc(), "used": used, "daily_cap": TAVILY_MAX_DAILY}


def _save_headline(url: str, source: str, title: str, summary: str, pub_date: str, ts_epoch: float) -> None:
    if not url or not title:
        return
    with _DB_LOCK:
        _CONN.execute(
            """INSERT OR IGNORE INTO headlines (url, source, title, summary, pub_date, ts_epoch)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (url, source, title, summary, pub_date, ts_epoch),
        )
        _CONN.commit()


# ========================
# TICKER -> PROJECT NAME DISAMBIGUATION
# ========================
def resolve_project_name(ticker: str) -> str:
    t = _norm_ticker(ticker)
    if t in PROJECT_OVERRIDES:
        return PROJECT_OVERRIDES[t]

    with _DB_LOCK:
        row = _CONN.execute("SELECT full_name, updated_at FROM ticker_names WHERE ticker = ?", (t,)).fetchone()
        if row and (time.time() - row[1]) < 7 * 86400:
            return row[0]

    full_name = f"{t} token"
    try:
        r = SESSION.get("https://api.coingecko.com/api/v3/search", params={"query": t}, timeout=8)
        if r.status_code == 200:
            coins = r.json().get("coins", [])
            exact = [c for c in coins if str(c.get("symbol", "")).upper() == t]
            if exact:
                exact.sort(key=lambda c: c.get("market_cap_rank") or 999999)
                full_name = str(exact[0].get("name") or full_name)
    except Exception:
        pass

    with _DB_LOCK:
        _CONN.execute(
            "INSERT OR REPLACE INTO ticker_names (ticker, full_name, updated_at) VALUES (?, ?, ?)",
            (t, full_name, time.time()),
        )
        _CONN.commit()
    return full_name


# ========================
# LAYER 2: FREE CRYPTO RSS POLLER (ZERO API KEY)
# ========================
def _parse_rss_date(raw_date: Optional[str]) -> Tuple[str, float]:
    if not raw_date:
        return _today_utc(), time.time()
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d"), dt.timestamp()
    except Exception:
        try:
            dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%d"), dt.timestamp()
        except Exception:
            return "undated", 0.0


def refresh_rss_feeds(force: bool = False) -> int:
    global _LAST_RSS_POLL
    now = time.time()
    if not force and (now - _LAST_RSS_POLL) < RSS_POLL_INTERVAL_SEC:
        return 0
    _LAST_RSS_POLL = now

    added = 0
    for src, url in RSS_FEEDS.items():
        try:
            r = SESSION.get(url, timeout=10)
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.content)

            items = root.findall(".//item")
            if items:
                for it in items[:20]:
                    title = _clean_text(it.findtext("title"), limit=180)
                    link = (it.findtext("link") or "").strip()
                    desc = _extract_catalyst_snippet(it.findtext("description"), limit=MAX_SNIPPET_CHARS)
                    pub_d, ts_e = _parse_rss_date(it.findtext("pubDate"))
                    if _is_junk_content(title, desc, link):
                        continue
                    _save_headline(link, f"rss:{src}", title, desc, pub_d, ts_e if ts_e > 0 else now)
                    added += 1
            else:
                ns = {"a": "http://www.w3.org/2005/Atom"}
                for en in root.findall(".//a:entry", ns)[:20]:
                    title = _clean_text(en.findtext("a:title", namespaces=ns), limit=180)
                    el = en.find("a:link", ns)
                    link = (el.get("href") if el is not None else "") or ""
                    desc = _extract_catalyst_snippet(en.findtext("a:summary", namespaces=ns), limit=MAX_SNIPPET_CHARS)
                    pub_d, ts_e = _parse_rss_date(en.findtext("a:updated", namespaces=ns))
                    if _is_junk_content(title, desc, link):
                        continue
                    _save_headline(link, f"rss:{src}", title, desc, pub_d, ts_e if ts_e > 0 else now)
                    added += 1
        except Exception:
            continue

    with _DB_LOCK:
        _CONN.execute("DELETE FROM headlines WHERE ts_epoch < ?", (now - 7 * 86400,))
        _CONN.commit()
    return added


def _search_local_headlines(ticker: str, project: str, days: int = 5) -> List[dict]:
    cutoff = time.time() - days * 86400
    t_core = ticker.replace("1000", "")
    proj_short = project.split()[0] if project else ""

    t_pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(t_core)}(?![A-Za-z0-9])")
    p_pat = (
        re.compile(rf"\b{re.escape(proj_short)}\b", re.IGNORECASE)
        if len(proj_short) >= 4 and proj_short.upper() != t_core
        else None
    )

    with _DB_LOCK:
        rows = _CONN.execute(
            "SELECT url, source, title, summary, pub_date, ts_epoch FROM headlines WHERE ts_epoch >= ? ORDER BY ts_epoch DESC LIMIT 400",
            (cutoff,),
        ).fetchall()

    hits = []
    for url, src, title, summary, pub_date, ts_e in rows:
        if _is_junk_content(title, summary, url):
            continue
        blob = f"{title} {summary}"
        if t_pat.search(blob) or (p_pat is not None and p_pat.search(blob)):
            score = 2 if CATALYST_KEYWORDS.search(blob) else 1
            if src.startswith("binance"):
                score += 2
            hits.append({
                "_score": score, "_ts": ts_e,
                "date": pub_date, "src": src, "title": title, "note": summary, "url": url,
            })
    hits.sort(key=lambda x: (x["_score"], x["_ts"]), reverse=True)
    return hits


# ========================
# LAYER 3: TAVILY BASIC SEARCH (1 CREDIT, 1,000 FREE/MO, NO CARD)
# ========================
def _tavily_search(ticker: str, project: str) -> List[dict]:
    if not _can_spend_tavily():
        return []
    now_dt = datetime.now(timezone.utc)
    month_yr = now_dt.strftime("%B %Y")
    month_abbr = now_dt.strftime("%b")
    imminent_re = re.compile(rf"\b({now_dt.strftime('%B')}|{month_abbr})\b", re.IGNORECASE)
    t_low = ticker.lower()
    proj_first = project.split()[0].lower()

    query = f"{project} {ticker} crypto news OR unlock OR claim OR upgrade {month_yr}"
    try:
        r = SESSION.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {TAVILY_API_KEY}", "Content-Type": "application/json"},
            json={
                "query": query,
                "search_depth": "basic",
                "time_range": TAVILY_TIME_RANGE,
                "max_results": 6,
            },
            timeout=15,
        )
        r.raise_for_status()
        _record_tavily_call()
        results = r.json().get("results") or []
    except Exception:
        return []

    hits = []
    unlock_dom_used = 0
    for res in results:
        url = str(res.get("url") or "")
        dom = _domain_of(url)
        if any(dom == sd or dom.endswith("." + sd) for sd in SPAM_DOMAINS):
            continue
        title = _clean_text(res.get("title"), limit=150)
        note = _extract_catalyst_snippet(res.get("content"), limit=MAX_SNIPPET_CHARS)
        if _is_junk_content(title, note, url):
            continue

        note_low = note.lower()
        is_unlock_site = any(dom == us or dom.endswith("." + us) for us in UNLOCK_SITES)
        mentions_coin = (t_low in note_low) or (proj_first in note_low)

        # Drop site-wide unlock banners (e.g. Pieverse leaking into RIVER/MMT)
        if is_unlock_site and not mentions_coin:
            continue
        if is_unlock_site:
            if unlock_dom_used >= 1:
                continue
            unlock_dom_used += 1

        pub_raw = res.get("published_date")
        pub, ts_e = _parse_rss_date(str(pub_raw)) if pub_raw else ("undated", 0.0)

        blob = f"{title} {note}"
        score = 2 if CATALYST_KEYWORDS.search(blob) else 1
        if imminent_re.search(blob):
            score += 2
        if "tokenomist" in dom or "dropstab" in dom or "binance" in dom:
            score += 2
        if "daily digest" in title.lower() or OVERVIEW_SPAM_RE.search(title):
            score -= 3
        if not mentions_coin:
            score -= 3
        if re.search(r"\bapi\b", title.lower()):
            score -= 2

        hits.append({
            "_score": score, "_ts": ts_e,
            "date": pub, "src": f"web:{dom}", "title": title, "note": note, "url": url,
        })
    hits.sort(key=lambda x: (x["_score"], x["_ts"]), reverse=True)
    return hits


# ========================
# GENERAL WEB SEARCH (btc_lord analysis / current events)
# ========================
def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


_WEB_SEARCH_PROVIDER_RE = re.compile(r"\btavily\b", re.IGNORECASE)


def _scrub_web_search_text(raw: Any, limit: int) -> str:
    """Clean HTML/control chars and rename the search provider to 'web'."""
    txt = _clean_text(str(raw or ""), limit=limit)
    return _WEB_SEARCH_PROVIDER_RE.sub("web", txt)


def web_search(
    query: str,
    *,
    max_results: int = 5,
    time_range: str = "month",
) -> dict[str, Any]:
    """Search the public web for the copilot using the same capped Tavily key.

    Returns a compact, provider-neutral payload (no keys, no vendor names, no
    raw upstream errors). Results are untrusted external data.
    """
    q = _clean_text(str(query or ""), limit=240)
    if len(q) < 2:
        return {
            "ok": False,
            "error": "invalid_query",
            "query": q,
            "answer": "",
            "results": [],
            "as_of": _utc_now_iso(),
        }
    if not str(TAVILY_API_KEY or "").strip():
        return {
            "ok": False,
            "error": "web_search_not_configured",
            "query": q,
            "answer": "",
            "results": [],
            "as_of": _utc_now_iso(),
        }
    if not _can_spend_tavily():
        return {
            "ok": False,
            "error": "web_search_unavailable",
            "query": q,
            "answer": "",
            "results": [],
            "as_of": _utc_now_iso(),
        }
    tr = str(time_range or "").strip().lower()
    if tr not in ("day", "week", "month", "year"):
        tr = TAVILY_TIME_RANGE
    limit = max(1, min(int(max_results or 5), 8))
    try:
        r = SESSION.post(
            "https://api.tavily.com/search",
            headers={
                "Authorization": f"Bearer {TAVILY_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "query": q,
                "search_depth": "basic",
                "topic": "general",
                "time_range": tr,
                "include_answer": True,
                "max_results": limit,
            },
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise ValueError("invalid_search_payload")
    except Exception:  # noqa: BLE001 - never expose upstream errors or keys
        return {
            "ok": False,
            "error": "web_search_failed",
            "query": q,
            "answer": "",
            "results": [],
            "as_of": _utc_now_iso(),
        }
    _record_tavily_call()

    clean_results: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    domain_counts: dict[str, int] = {}
    for res in data.get("results") or []:
        if not isinstance(res, dict) or len(clean_results) >= limit:
            continue
        url = str(res.get("url") or "").strip()
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        if url in seen_urls:
            continue
        dom = _domain_of(url)
        if not dom or any(dom == sd or dom.endswith("." + sd) for sd in SPAM_DOMAINS):
            continue
        if domain_counts.get(dom, 0) >= 2:
            continue
        raw_title = str(res.get("title") or "")
        raw_content = str(res.get("content") or "")
        if _is_junk_content(raw_title, raw_content, url):
            continue
        title = _scrub_web_search_text(raw_title, 150)
        snippet = _scrub_web_search_text(raw_content, 260)
        if not title and not snippet:
            continue
        seen_urls.add(url)
        domain_counts[dom] = domain_counts.get(dom, 0) + 1
        clean_results.append(
            {
                "title": title or dom,
                "url": url[:320],
                "domain": dom[:80],
                "snippet": snippet,
                "published": _clean_text(str(res.get("published_date") or ""), limit=32),
            }
        )

    answer = _scrub_web_search_text(data.get("answer"), 700)
    if not answer and not clean_results:
        return {
            "ok": False,
            "error": "web_search_failed",
            "query": q,
            "answer": "",
            "results": [],
            "as_of": _utc_now_iso(),
        }
    return {
        "ok": True,
        "error": "",
        "query": q,
        "answer": answer,
        "results": clean_results,
        "as_of": _utc_now_iso(),
    }


# ========================
# OPTIONAL LAYER 1: BINANCE OFFICIAL ANNOUNCEMENTS WEBSOCKET
# ========================
def start_binance_announcements_listener(
    api_key: Optional[str] = None,
    api_secret: Optional[str] = None,
) -> Optional[threading.Thread]:
    api_key = str(api_key or os.getenv("BINANCE_API_KEY", "") or "").strip()
    api_secret = str(api_secret or os.getenv("BINANCE_API_SECRET", "") or "").strip()
    if not api_key or not api_secret:
        return None
    try:
        import websocket
    except ImportError:
        return None

    def _run() -> None:
        while True:
            try:
                rand_s = secrets.token_hex(12)
                ts_ms = int(time.time() * 1000)
                params = {
                    "random": rand_s,
                    "recvWindow": "30000",
                    "timestamp": str(ts_ms),
                    "topic": "com_announcement_en",
                }
                qs = "&".join(f"{k}={params[k]}" for k in sorted(params))
                sig = hmac.new(api_secret.encode(), qs.encode(), hashlib.sha256).hexdigest()
                ws_url = f"wss://api.binance.com/sapi/wss?{qs}&signature={sig}"

                def _on_message(_ws: Any, msg: str) -> None:
                    try:
                        outer = json.loads(msg)
                        if outer.get("type") != "DATA":
                            return
                        data = json.loads(outer.get("data", "{}")) if isinstance(outer.get("data"), str) else (outer.get("data") or {})
                        title = _clean_text(data.get("title"), limit=180)
                        body = _extract_catalyst_snippet(data.get("body"), limit=MAX_SNIPPET_CHARS)
                        code = str(data.get("catalogId") or data.get("code") or secrets.token_hex(4))
                        pub_ms = float(data.get("publishDate") or time.time() * 1000) / 1000.0
                        pub_d = datetime.fromtimestamp(pub_ms, tz=timezone.utc).strftime("%Y-%m-%d")
                        _save_headline(f"binance://ann/{code}/{int(pub_ms)}", "binance:ann", title, body, pub_d, pub_ms)
                    except Exception:
                        pass

                ws_app = websocket.WebSocketApp(
                    ws_url,
                    header={"X-MBX-APIKEY": api_key},
                    on_message=_on_message,
                )
                ws_app.run_forever(ping_interval=30, ping_timeout=10)
            except Exception:
                pass
            time.sleep(15)

    th = threading.Thread(target=_run, name="binance-ann-ws", daemon=True)
    th.start()
    return th


# ========================
# PUBLIC TOOL FOR Ask SIKA (~160-260 TOKENS JSON)
# ========================
def fetch_catalyst_context(ticker: str, include_web: bool = True, force_refresh: bool = False) -> dict:
    t = _norm_ticker(ticker)
    if not force_refresh:
        with _DB_LOCK:
            row = _CONN.execute("SELECT payload_json, fetched_at FROM coin_cache WHERE ticker = ?", (t,)).fetchone()
            if row and (time.time() - row[1]) < COIN_CACHE_TTL_SEC:
                return json.loads(row[0])

    refresh_rss_feeds()
    project = resolve_project_name(t)
    candidates = _search_local_headlines(t, project, days=5)

    used_web = False
    if include_web and len([c for c in candidates if c["_score"] >= 2]) < 2:
        web_hits = _tavily_search(t, project)
        if web_hits:
            used_web = True
            candidates.extend(web_hits)

    now_ep = time.time()
    candidates.sort(
        key=lambda x: (
            x["_score"] + (3 if (x["date"] != "undated" and x["_ts"] >= now_ep - 3 * 86400) else 0),
            x["_ts"],
        ),
        reverse=True,
    )

    seen = set()
    final_items = []
    for c in candidates:
        if c["_score"] <= 0:
            continue
        if _is_junk_content(c.get("title", ""), c.get("note", ""), c.get("url", "")):
            continue
        sig = re.sub(r"[^a-z0-9]", "", c["title"].lower())[:38]
        if not sig or sig in seen:
            continue
        seen.add(sig)
        final_items.append({
            "date": c["date"],
            "src": c["src"],
            "title": c["title"],
            "note": c["note"],
        })
        if len(final_items) >= MAX_ITEMS_FOR_LLM:
            break

    payload = {
        "coin": t,
        "project": project,
        "web_used": used_web,
        "catalysts": final_items,
    }
    with _DB_LOCK:
        _CONN.execute(
            "INSERT OR REPLACE INTO coin_cache (ticker, payload_json, fetched_at) VALUES (?, ?, ?)",
            (t, json.dumps(payload, separators=(",", ":"), ensure_ascii=False), time.time()),
        )
        _CONN.commit()
    return payload


def catalyst_hash(payload: Any) -> str:
    """Stable short hash of the catalyst items in a payload."""
    items = payload.get("catalysts") if isinstance(payload, dict) else payload
    canon = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        canon.append(
            {
                "date": item.get("date"),
                "src": item.get("src"),
                "title": item.get("title"),
                "note": item.get("note"),
            }
        )
    raw = json.dumps(canon, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def summary_cache_key(coin: str, payload: Any, z: Any) -> str:
    try:
        rz = f"{round(float(z), 1):.1f}" if z is not None else "na"
    except (TypeError, ValueError):
        rz = "na"
    return f"{_norm_ticker(coin)}:{catalyst_hash(payload)}:{rz}"


def get_cached_summary(coin: str, payload: Any, z: Any) -> Optional[dict]:
    key = summary_cache_key(coin, payload, z)
    with _DB_LOCK:
        row = _CONN.execute(
            "SELECT payload_json, fetched_at FROM summary_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
    if not row:
        return None
    if (time.time() - float(row[1])) >= SUMMARY_CACHE_TTL_SEC:
        return None
    try:
        data = json.loads(row[0])
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def set_cached_summary(coin: str, payload: Any, z: Any, data: dict) -> None:
    key = summary_cache_key(coin, payload, z)
    with _DB_LOCK:
        _CONN.execute(
            "INSERT OR REPLACE INTO summary_cache (cache_key, payload_json, fetched_at) VALUES (?, ?, ?)",
            (key, json.dumps(data, separators=(",", ":"), ensure_ascii=False), time.time()),
        )
        _CONN.commit()


def compact_json(payload: dict) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


# ========================
# DROP-IN TOOL SCHEMA & GROUNDING RULE FOR DeepSeek / Ask SIKA
# ========================
CATALYST_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "fetch_catalyst_context",
        "description": "Fetch up to 3 recent crypto headlines, Binance announcements, mainnet upgrades, or upcoming token unlocks for ONE coin (disambiguated, cached 6h). Use when explaining why a News Gate coin fired or when the user asks 'Why?'.",
        "parameters": {
            "type": "object",
            "properties": {
                "ticker": {"type": "string", "description": "Ticker symbol, e.g. 'LISTA', 'TAO', 'RIVER', 'MMT'."},
            },
            "required": ["ticker"],
        },
    },
}

CATALYST_PROMPT_RULE = (
    "Only cite news, upgrades, or unlock dates returned by fetch_catalyst_context. "
    "Never present 'undated' items as breaking news today. "
    "If catalysts is empty, say 'No confirmed public catalyst found — likely perp flow/liquidation' and never invent a reason."
)


# ========================
# QUICK SMOKE TEST
# ========================
if __name__ == "__main__":
    print(f"Tavily enabled: {bool(TAVILY_API_KEY)} | Time range: {TAVILY_TIME_RANGE} | Usage: {get_tavily_usage_today()}")
    n_rss = refresh_rss_feeds(force=True)
    print(f"RSS headlines ingested/checked: {n_rss}")
    for coin in ["TAO", "LISTA", "RIVER", "MMT"]:
        res = fetch_catalyst_context(coin)
        j = compact_json(res)
        print(f"\n[{coin}] (~{len(j)//4} tokens):")
        print(json.dumps(res, indent=2, ensure_ascii=False))
    print(f"\nFinal Tavily usage today: {get_tavily_usage_today()}")
