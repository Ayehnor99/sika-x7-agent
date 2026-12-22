"""ta_booking_plugin.py — Bet-style TA Booking Code store & portable codec.

Standalone module for the sika_x7 v1.5 TA toolkit:
- Validates drawing payloads from the browser.
- Packs/unpacks offline ``SX71.`` portable codes (deflate + base64url + checksum).
- Persists short booking codes in SQLite (``SX7-XXXXXX``).
- Registers authenticated FastAPI routes under ``/api/ta/*``.
"""
from __future__ import annotations

import base64
import collections
import contextlib
import hashlib
import json
import logging
import math
import re
import secrets
import sqlite3
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Set, Tuple
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Query, Request

from .error_safety import redact_text

log = logging.getLogger("sika_ta_booking")

SYMBOL_RE = re.compile(r"^[A-Z0-9]{4,20}$")
HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
BOOKING_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 0/O/1/I ambiguity
BOOKING_PREFIX = "SX7"
PORTABLE_PREFIX = "SX71."

ALLOWED_DRAWING_TYPES: Tuple[str, ...] = (
    "trendline", "ray", "hline", "hray", "vline", "channel",
    "fibRetrace", "fibExt", "rangeEQ",
    "xabcd", "abcd", "hs", "elliott",
    "longPos", "shortPos", "priceRange", "datePriceRange",
    "payoff", "orderBlock", "fvg", "dateRange",
    "brush", "highlighter", "path", "arrow", "rect", "circle",
    "text", "callout", "priceNote", "marker",
)
ALLOWED_TYPE_SET = set(ALLOWED_DRAWING_TYPES)
TYPE_TO_CODE = {t: i for i, t in enumerate(ALLOWED_DRAWING_TYPES)}
CODE_TO_TYPE = {i: t for i, t in enumerate(ALLOWED_DRAWING_TYPES)}
LINE_STYLES = ("solid", "dashed", "dotted")
EXTEND_MODES = ("none", "right", "both")

MAX_BOOKING_DRAWINGS = 200
MAX_BOOKING_JSON_BYTES = 128 * 1024
MAX_PORTABLE_RAW_BYTES = 256 * 1024
MAX_STROKE_POINTS = 450


def normalize_booking_code(raw: str) -> str:
    cleaned = re.sub(r"[^A-Z0-9]", "", str(raw or "").upper())
    if len(cleaned) == 6 and not cleaned.startswith(BOOKING_PREFIX):
        cleaned = BOOKING_PREFIX + cleaned
    return cleaned


def _safe_float(v: Any, lo: float, hi: float, name: str) -> float:
    if isinstance(v, bool):
        raise ValueError(f"{name} must be numeric")
    try:
        fv = float(v)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} is not numeric") from exc
    if not math.isfinite(fv) or fv < lo or fv > hi:
        raise ValueError(f"{name} out of bounds")
    return fv


def _safe_str(v: Any, max_len: int) -> str:
    return "" if v is None else str(v).replace("\x00", "").strip()[:max_len]


def _downsample(pts: List[Dict[str, float]], limit: int) -> List[Dict[str, float]]:
    if len(pts) <= limit:
        return pts
    step = (len(pts) - 1) / (limit - 1)
    return [pts[int(round(i * step))] for i in range(limit - 1)] + [pts[-1]]


def validate_booking_payload(raw: Dict[str, Any], allowed_tfs: Set[str]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Payload must be a JSON object")
    symbol = str(raw.get("symbol", "")).upper().strip()
    if not SYMBOL_RE.fullmatch(symbol):
        raise ValueError(f"Invalid symbol: {symbol[:24]}")
    tf = str(raw.get("tf", "1m")).strip()
    if allowed_tfs and tf not in allowed_tfs:
        raise ValueError(f"Unsupported timeframe: {tf[:16]}")

    view = None
    vr = raw.get("view")
    if isinstance(vr, dict):
        try:
            t0 = _safe_float(vr.get("t0"), 1.0, 4_102_444_800_000.0, "view.t0")
            t1 = _safe_float(vr.get("t1"), 1.0, 4_102_444_800_000.0, "view.t1")
            lo = _safe_float(vr.get("lo"), 1e-10, 1e10, "view.lo")
            hi = _safe_float(vr.get("hi"), 1e-10, 1e10, "view.hi")
            if t1 > t0 and hi > lo:
                view = {"t0": round(t0), "t1": round(t1), "lo": lo, "hi": hi}
        except ValueError:
            view = None

    raw_d = raw.get("drawings")
    if not isinstance(raw_d, list) or not raw_d:
        raise ValueError("Draw at least 1 TA marking before creating a Booking Code")
    if len(raw_d) > MAX_BOOKING_DRAWINGS:
        raise ValueError(f"Max {MAX_BOOKING_DRAWINGS} drawings per booking")

    clean_d: List[Dict[str, Any]] = []
    for i, d in enumerate(raw_d):
        if not isinstance(d, dict):
            raise ValueError(f"Drawing #{i + 1} invalid")
        dtype = str(d.get("type", ""))
        if dtype not in ALLOWED_TYPE_SET:
            raise ValueError(f"Unsupported drawing type: {dtype[:32]}")
        rpts = d.get("points")
        if not isinstance(rpts, list) or not rpts or len(rpts) > 2000:
            raise ValueError(f"Drawing #{i + 1} bad points")
        pts = [
            {
                "t": round(_safe_float(p.get("t"), 1.0, 4_102_444_800_000.0, "pt.t")),
                "p": _safe_float(p.get("p"), 1e-10, 1e10, "pt.p"),
            }
            for p in rpts if isinstance(p, dict)
        ]
        if not pts:
            raise ValueError(f"Drawing #{i + 1} empty points")
        pts = _downsample(pts, MAX_STROKE_POINTS) if dtype in ("brush", "highlighter", "path") else pts[:16]
        col = str(d.get("color", "#2962ff")).strip()
        if not HEX_COLOR_RE.fullmatch(col):
            col = "#2962ff"
        ls = str(d.get("lineStyle", "solid"))
        ex = str(d.get("extend", "none"))
        item = {
            "id": _safe_str(d.get("id"), 28) or f"d_{secrets.token_hex(4)}",
            "type": dtype,
            "points": pts,
            "color": col.lower(),
            "lineWidth": round(_safe_float(d.get("lineWidth", 1.5), 0.5, 24.0, "lw"), 2),
            "lineStyle": ls if ls in LINE_STYLES else "solid",
            "extend": ex if ex in EXTEND_MODES else "none",
            "locked": bool(d.get("locked", False)),
            "auto": bool(d.get("auto", False)),
            "text": _safe_str(d.get("text"), 140),
            "label": _safe_str(d.get("label"), 60),
            "sym": _safe_str(d.get("sym"), 8),
        }
        if d.get("fontSize") is not None:
            item["fontSize"] = round(_safe_float(d.get("fontSize"), 8.0, 96.0, "fontSize"), 1)
        clean_d.append(item)

    canonical: Dict[str, Any] = {
        "v": 1, "symbol": symbol, "tf": tf, "fp": bool(raw.get("fp", False)),
        "title": _safe_str(raw.get("title"), 80), "author": _safe_str(raw.get("author"), 32),
        "view": view, "drawings": clean_d,
    }
    if raw.get("forkedFrom"):
        canonical["forkedFrom"] = normalize_booking_code(raw["forkedFrom"])
    if len(json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")) > MAX_BOOKING_JSON_BYTES:
        raise ValueError(f"Booking exceeds {MAX_BOOKING_JSON_BYTES // 1024} KB")
    return canonical


def _sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def pack_portable_code(canonical: Dict[str, Any]) -> str:
    cdraw = []
    for d in canonical["drawings"]:
        tb = int(d["points"][0]["t"])
        flat = []
        for i, pt in enumerate(d["points"]):
            flat.extend([int(pt["t"]) if i == 0 else int(pt["t"]) - tb, round(float(pt["p"]), 10)])
        flags = (1 if d["locked"] else 0) | (2 if d["auto"] else 0)
        row = [
            TYPE_TO_CODE[d["type"]], flat, d["color"][1:], d["lineWidth"],
            LINE_STYLES.index(d["lineStyle"]), EXTEND_MODES.index(d["extend"]),
            flags, d["text"], d["label"], d["sym"],
        ]
        if d.get("fontSize") is not None:
            row.append(round(float(d["fontSize"]), 1))
        cdraw.append(row)
    vw = canonical.get("view")
    wire = [
        1, canonical["symbol"], canonical["tf"], 1 if canonical.get("fp") else 0,
        canonical.get("title", ""), canonical.get("author", ""),
        [vw["t0"], vw["t1"], vw["lo"], vw["hi"]] if vw else None, cdraw,
    ]
    raw = json.dumps(wire, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    comp = zlib.compressobj(level=9, wbits=-15)
    b64 = base64.urlsafe_b64encode(comp.compress(raw) + comp.flush()).decode("ascii").rstrip("=")
    tag = hashlib.sha256(b64.encode("ascii")).hexdigest()[:8].upper()
    return f"{PORTABLE_PREFIX}{b64}.{tag}"


def unpack_portable_code(code: str, allowed_tfs: Set[str]) -> Dict[str, Any]:
    s = re.sub(r"\s+", "", str(code or ""))
    if not s.startswith(PORTABLE_PREFIX) or "." not in s[len(PORTABLE_PREFIX):]:
        raise ValueError("Invalid SX71. portable code format")
    b64, tag = s[len(PORTABLE_PREFIX):].rsplit(".", 1)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", b64):
        raise ValueError("Invalid SX71. portable code payload")
    expected = hashlib.sha256(b64.encode("ascii")).hexdigest()[:8].upper()
    if not secrets.compare_digest(tag.upper(), expected):
        raise ValueError("Checksum mismatch — code altered or truncated")
    try:
        blob = base64.urlsafe_b64decode(b64 + "=" * ((4 - len(b64) % 4) % 4))
    except Exception as exc:  # noqa: BLE001 - malformed base64
        raise ValueError("Invalid SX71. portable code payload") from exc
    decomp = zlib.decompressobj(wbits=-15)
    try:
        raw = decomp.decompress(blob, MAX_PORTABLE_RAW_BYTES + 1)
    except zlib.error as exc:
        raise ValueError("Portable code compression invalid") from exc
    if len(raw) > MAX_PORTABLE_RAW_BYTES or not decomp.eof:
        raise ValueError("Portable code exceeds max safe uncompressed size")
    try:
        wire = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - malformed JSON
        raise ValueError("Unsupported portable code version") from exc
    if not isinstance(wire, list) or len(wire) != 8 or wire[0] != 1:
        raise ValueError("Unsupported portable code version")
    _, sym, tf, fp_i, title, author, vw, cdraw = wire
    if not isinstance(cdraw, list):
        raise ValueError("Corrupt drawing record")
    drawings = []
    for row in cdraw:
        if not isinstance(row, list) or len(row) not in (10, 11):
            raise ValueError("Corrupt drawing record")
        tc, flat, hx, lw, lsi, exi, fl, txt, lbl, msym = row[:10]
        row_fs = row[10] if len(row) == 11 else None
        dtype = CODE_TO_TYPE.get(tc) if isinstance(tc, int) else None
        if not dtype or not isinstance(flat, list) or len(flat) < 2 or len(flat) % 2:
            raise ValueError("Corrupt drawing record")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in flat):
            raise ValueError("Corrupt drawing record")
        if not isinstance(lsi, int) or not (0 <= lsi < len(LINE_STYLES)):
            lsi = 0
        if not isinstance(exi, int) or not (0 <= exi < len(EXTEND_MODES)):
            exi = 0
        tb = float(flat[0])
        pts = [{"t": tb, "p": flat[1]}] + [
            {"t": tb + float(flat[i]), "p": flat[i + 1]}
            for i in range(2, len(flat), 2)
        ]
        entry = {
            "id": f"bk_{secrets.token_hex(4)}", "type": dtype, "points": pts,
            "color": f"#{hx}", "lineWidth": lw, "lineStyle": LINE_STYLES[lsi],
            "extend": EXTEND_MODES[exi],
            "locked": bool(isinstance(fl, int) and (fl & 1)),
            "auto": bool(isinstance(fl, int) and (fl & 2)),
            "text": txt, "label": lbl, "sym": msym,
        }
        if row_fs is not None:
            entry["fontSize"] = row_fs
        drawings.append(entry)
    return validate_booking_payload({
        "symbol": sym, "tf": tf, "fp": bool(fp_i), "title": title, "author": author,
        "view": ({"t0": vw[0], "t1": vw[1], "lo": vw[2], "hi": vw[3]}
                 if isinstance(vw, list) and len(vw) == 4 else None),
        "drawings": drawings,
    }, allowed_tfs)


class _RateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = {}

    def allow(self, key: str, limit: int, window_sec: float) -> bool:
        now = time.monotonic()
        with self._lock:
            dq = self._hits.setdefault(key, collections.deque())
            while dq and dq[0] < now - window_sec:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(now)
            return True


class TABookingStore:
    def __init__(self, db_path: str, allowed_tfs: Optional[Set[str]] = None) -> None:
        self.db_path = db_path
        self.allowed_tfs: Set[str] = set(allowed_tfs or set())
        if db_path != ":memory:" and not db_path.startswith("file:"):
            try:
                Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
        self._lock = threading.RLock()
        # check_same_thread=False because FastAPI may execute sync/async routes
        # on different worker threads during tests and graceful reloads.
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS ta_bookings (
                code TEXT PRIMARY KEY, display_code TEXT NOT NULL, schema_ver INTEGER DEFAULT 1,
                symbol TEXT NOT NULL, tf TEXT NOT NULL, title TEXT DEFAULT '', author TEXT DEFAULT '',
                drawing_cnt INTEGER NOT NULL, payload_json TEXT NOT NULL, sha256_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL, expires_at INTEGER, views INTEGER DEFAULT 0, forked_from TEXT
            );
        """)
        self.conn.execute("CREATE INDEX IF NOT EXISTS idx_ta_created ON ta_bookings(created_at DESC);")
        self.conn.commit()
        self.limiter = _RateLimiter()

    def close(self) -> None:
        with self._lock, contextlib.suppress(Exception):
            self.conn.close()

    def create(self, raw: Dict[str, Any], expires_in_hours: Optional[float] = None) -> Dict[str, Any]:
        canon = validate_booking_payload(raw, self.allowed_tfs)
        pj = json.dumps(canon, separators=(",", ":"), sort_keys=True)
        digest = _sha256(pj)
        portable = pack_portable_code(canon)
        now_s = int(time.time())
        exp = None
        if expires_in_hours is not None:
            try:
                hours = float(expires_in_hours)
            except (TypeError, ValueError):
                hours = 0.0
            if math.isfinite(hours) and hours > 0:
                exp = now_s + int(min(hours, 8760.0) * 3600)
        with self._lock:
            for _ in range(12):
                suf = "".join(secrets.choice(BOOKING_ALPHABET) for _ in range(6))
                norm, disp = f"{BOOKING_PREFIX}{suf}", f"{BOOKING_PREFIX}-{suf}"
                try:
                    self.conn.execute(
                        """INSERT INTO ta_bookings (code,display_code,schema_ver,symbol,tf,title,author,
                           drawing_cnt,payload_json,sha256_hash,created_at,expires_at,views,forked_from)
                           VALUES (?,?,1,?,?,?,?,?,?,?,?,?,0,?)""",
                        (norm, disp, canon["symbol"], canon["tf"], canon["title"], canon["author"],
                         len(canon["drawings"]), pj, digest, now_s, exp, canon.get("forkedFrom")),
                    )
                    self.conn.commit()
                    return {
                        "code": norm, "displayCode": disp, "portableCode": portable,
                        "hash": digest[:12].upper(), "symbol": canon["symbol"], "tf": canon["tf"],
                        "fp": canon["fp"], "title": canon["title"], "author": canon["author"],
                        "drawingCount": len(canon["drawings"]), "createdAt": now_s,
                        "expiresAt": exp, "views": 0,
                    }
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("Could not allocate unique booking code")

    def get(self, raw_code: str, inc_view: bool = True) -> Tuple[Optional[Dict[str, Any]], str]:
        norm = normalize_booking_code(raw_code)
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM ta_bookings WHERE code = ?", (norm,)
            ).fetchone()
            if row is None:
                return None, "not_found"
            if row["expires_at"] is not None and int(time.time()) > int(row["expires_at"]):
                return None, "expired"
            if not secrets.compare_digest(_sha256(row["payload_json"]), row["sha256_hash"]):
                return None, "corrupt"
            if inc_view:
                self.conn.execute(
                    "UPDATE ta_bookings SET views = views + 1 WHERE code = ?", (norm,)
                )
                self.conn.commit()
            p = json.loads(row["payload_json"])
            return {
                "code": row["code"], "displayCode": row["display_code"],
                "hash": row["sha256_hash"][:12].upper(), "integrityOk": True,
                "symbol": p["symbol"], "tf": p["tf"], "fp": p.get("fp", False),
                "title": p.get("title", ""), "author": p.get("author", ""),
                "view": p.get("view"), "drawings": p["drawings"],
                "drawingCount": len(p["drawings"]), "createdAt": row["created_at"],
                "expiresAt": row["expires_at"],
                "views": row["views"] + (1 if inc_view else 0),
                "forkedFrom": row["forked_from"], "source": "server",
            }, "ok"

    def list_recent(self, symbol: Optional[str] = None, limit: int = 24) -> List[Dict[str, Any]]:
        now_s, lim = int(time.time()), max(1, min(int(limit), 50))
        with self._lock:
            if symbol and SYMBOL_RE.fullmatch(symbol.upper()):
                rows = self.conn.execute(
                    "SELECT code,display_code,symbol,tf,title,author,drawing_cnt,created_at,expires_at,views "
                    "FROM ta_bookings WHERE symbol=? AND (expires_at IS NULL OR expires_at>?) "
                    "ORDER BY created_at DESC LIMIT ?",
                    (symbol.upper(), now_s, lim),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT code,display_code,symbol,tf,title,author,drawing_cnt,created_at,expires_at,views "
                    "FROM ta_bookings WHERE (expires_at IS NULL OR expires_at>?) "
                    "ORDER BY created_at DESC LIMIT ?",
                    (now_s, lim),
                ).fetchall()
            return [
                {"code": r["code"], "displayCode": r["display_code"], "symbol": r["symbol"],
                 "tf": r["tf"], "title": r["title"], "author": r["author"],
                 "drawingCount": r["drawing_cnt"], "createdAt": r["created_at"],
                 "expiresAt": r["expires_at"], "views": r["views"]}
                for r in rows
            ]


def register_ta_routes(app: FastAPI, store: TABookingStore, auth_dep: Any) -> None:
    """Attach authenticated /api/ta/* routes to the FastAPI app."""

    def _ip(request: Request) -> str:
        return request.client.host if request.client else "anon"

    @app.post("/api/ta/bookings", status_code=201, dependencies=[Depends(auth_dep)])
    async def create_booking(request: Request) -> dict:
        if not store.limiter.allow(f"c:{_ip(request)}", 30, 600.0):
            raise HTTPException(status_code=429, detail="rate_limited")
        try:
            body = await request.json()
        except Exception as exc:  # noqa: BLE001 - invalid JSON
            raise HTTPException(status_code=400, detail="invalid_json") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="invalid_booking")
        exp_raw = body.get("expiresInHours")
        exp: Optional[float] = None
        if exp_raw not in (None, "", 0, "0"):
            try:
                exp = float(exp_raw)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="invalid_expiry") from exc
        try:
            out = store.create(body, expires_in_hours=exp)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=redact_text(exc, limit=160)
            ) from exc
        except Exception:  # noqa: BLE001 - never leak internals
            log.exception("TA booking create error")
            raise HTTPException(status_code=500, detail="booking_create_failed") from None
        base = str(request.base_url).rstrip("/")
        out["shareUrl"] = f"{base}/?ta={quote(out['displayCode'])}"
        return out

    @app.get("/api/ta/bookings", dependencies=[Depends(auth_dep)])
    async def list_ta_bookings(
        symbol: str | None = Query(default=None, max_length=20),
        limit: int = Query(default=24, ge=1, le=50),
    ) -> dict:
        return {"items": store.list_recent(symbol, limit)}

    @app.get("/api/ta/bookings/{code}", dependencies=[Depends(auth_dep)])
    async def fetch_booking(code: str, preview: bool = False) -> dict:
        if not store.limiter.allow(f"g:{code[:16]}", 240, 60.0):
            raise HTTPException(status_code=429, detail="rate_limited")
        if len(code) > 64:
            raise HTTPException(status_code=404, detail="Booking code not found")
        bk, st = store.get(code, inc_view=not preview)
        if st == "not_found":
            raise HTTPException(status_code=404, detail="Booking code not found")
        if st == "expired":
            raise HTTPException(status_code=410, detail="Booking code expired")
        if st == "corrupt":
            raise HTTPException(status_code=500, detail="Integrity check failed")
        assert bk is not None
        return bk

    @app.post("/api/ta/unpack", dependencies=[Depends(auth_dep)])
    async def unpack_booking(request: Request) -> dict:
        if not store.limiter.allow(f"u:{_ip(request)}", 60, 60.0):
            raise HTTPException(status_code=429, detail="rate_limited")
        try:
            body = await request.json()
        except Exception as exc:  # noqa: BLE001 - invalid JSON
            raise HTTPException(status_code=400, detail="invalid_json") from exc
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="invalid_booking")
        try:
            canon = unpack_portable_code(str(body.get("portableCode", "")), store.allowed_tfs)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=redact_text(exc, limit=160)
            ) from exc
        pj = json.dumps(canon, separators=(",", ":"), sort_keys=True)
        return {
            "code": "OFFLINE", "displayCode": "OFFLINE PORTABLE",
            "hash": _sha256(pj)[:12].upper(), "integrityOk": True,
            "symbol": canon["symbol"], "tf": canon["tf"], "fp": canon.get("fp", False),
            "title": canon.get("title", ""), "author": canon.get("author", ""),
            "view": canon.get("view"), "drawings": canon["drawings"],
            "drawingCount": len(canon["drawings"]), "source": "portable",
        }
