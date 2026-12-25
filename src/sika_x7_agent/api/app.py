"""FastAPI control plane.

Bound to 127.0.0.1 by the CLI; every /api route requires X-API-Key compared
with secrets.compare_digest. No CORS, no open proxy, docs disabled. The UI
shell at ``/`` is static HTML with no trading data or secrets; all data and
actions go through authenticated /api routes.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
import os
import re
import secrets
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import Field, ValidationError, field_validator
from pydantic_ai import UserError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from ..autonomy.ladder import PromotionMetrics
from ..contracts import Strict
from ..error_safety import (
    current_request_id,
    error_payload,
    install_redacting_filter,
    redact_text,
    reset_request_id,
    safe_exception_code,
    set_request_id,
    user_message_for_code,
)
from ..indicators import POSITIONING_PERIODS
from ..judge.agent import ModelSwitchBody
from ..market_data import VALID_INTERVALS, MarketData
from ..orchestrator import AgentService
from ..risk_intel import normalize_symbol as normalize_risk_symbol
from ..security.pqc_service import PqcService
from ..security.routes import register_security_routes
from ..ta_booking_plugin import TABookingStore, register_ta_routes
from ..voice import VoiceError
from .key_rotation import AccessKey

log = logging.getLogger(__name__)

UI_HTML_PATH = Path(__file__).resolve().parent / "static" / "sika_x7_ui.html"
BUILT_ASSETS_DIR = UI_HTML_PATH.parent / "built"
AVATAR_PATH = UI_HTML_PATH.parent / "avatar.png"
BTC_LORD_ART_PATH = UI_HTML_PATH.parent / "btc_lord.png"
SYMBOL_PATTERN = r"^[A-Z0-9]{2,20}USDT$"


class SymbolBody(Strict):
    symbol: str = Field(min_length=3, max_length=30, pattern=r"^[A-Z0-9]{3,30}$")


class ClosePositionBody(Strict):
    coin: str = Field(min_length=5, max_length=30, pattern=SYMBOL_PATTERN)


class CycleBody(Strict):
    auto_execute: bool = False


class KillBody(Strict):
    reason: str = Field(default="manual_kill", max_length=120)


class PromoteBody(Strict):
    to_level: int = Field(ge=0, le=4)
    confirmed: bool = False
    metrics: PromotionMetrics = Field(default_factory=PromotionMetrics)


class TTSBody(Strict):
    text: str = Field(min_length=1, max_length=4000)
    language_mode: str | None = Field(default=None, max_length=24)
    level: str | None = Field(default=None, max_length=16)
    voice: str | None = Field(default=None, max_length=24)
    tone: str | None = Field(default=None, max_length=16)

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("text must not be blank")
        return v


class ChatBody(Strict):
    message: str = Field(min_length=1, max_length=1200)
    symbol: str | None = Field(default=None, min_length=3, max_length=30, pattern=r"^[A-Z0-9]{3,30}$")
    interval: str | None = None
    timeframe: str | None = None
    language_mode: str | None = Field(default=None, max_length=24)
    level: str | None = Field(default=None, max_length=16)
    live_price: float | None = Field(default=None, gt=0, le=1e15)

    @field_validator("message")
    @classmethod
    def _message(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("message must not be blank")
        return v

    @field_validator("interval", "timeframe")
    @classmethod
    def _interval(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip()
        if v not in VALID_INTERVALS:
            raise ValueError("unsupported interval")
        return v


class VideoSearchBody(Strict):
    query: str = Field(default="", max_length=200)
    coin: str | None = Field(default=None, max_length=20)
    fire_tavily: bool = False
    with_brief: bool = False
    force_youtube: bool = False
    max_results: int = Field(default=6, ge=1, le=10)

    @field_validator("query")
    @classmethod
    def _query(cls, v: str) -> str:
        return v.strip()[:160]

    @field_validator("coin")
    @classmethod
    def _coin(cls, v: str | None) -> str | None:
        if v is None:
            return None
        c = re.sub(r"[^A-Z0-9]", "", v.upper())[:20]
        return c or None


class MusicSearchBody(Strict):
    query: str = Field(default="", max_length=140)
    max_results: int = Field(default=8, ge=1, le=12)

    @field_validator("query")
    @classmethod
    def _query(cls, v: str) -> str:
        return v.strip()[:120]


class SpeechConfigBody(Strict):
    speech_url: str | None = Field(default=None, max_length=500)


class SikaTTSBody(Strict):
    text: str = Field(min_length=1, max_length=4000)
    language_mode: str = Field(default="gh_english", max_length=24)
    level: str = Field(default="beginner", max_length=16)
    voice: str = Field(default="male", max_length=24)
    tone: str = Field(default="steady", max_length=16)


class SikaConverseBody(Strict):
    text_prompt: str | None = Field(default=None, max_length=1200)
    symbol: str | None = Field(default=None, min_length=3, max_length=30, pattern=r"^[A-Z0-9]{3,30}$")
    interval: str | None = None
    language_mode: str = Field(default="gh_english", max_length=24)
    level: str = Field(default="beginner", max_length=16)
    voice: str = Field(default="male", max_length=24)
    tone: str = Field(default="steady", max_length=16)
    voice_enabled: bool = True
    session_id: str | None = Field(default=None, max_length=64)
    chart_context_json: str | None = Field(default=None, max_length=4096)


class RiskXrayBody(Strict):
    positions_usd: dict[str, float] = Field(min_length=1, max_length=30)
    equity_usd: float | None = Field(default=None, gt=0, le=1e15)
    daily_dd_limit_pct: float | None = Field(default=None, gt=0, le=100)

    @field_validator("positions_usd", mode="before")
    @classmethod
    def _positions(cls, v: Any) -> dict[str, float]:
        if not isinstance(v, dict):
            raise ValueError("positions_usd must be an object")
        if not v or len(v) > 30:
            raise ValueError("positions_usd must have 1..30 entries")
        clean: dict[str, float] = {}
        for raw_key, raw_val in v.items():
            key = re.sub(r"[\s/_-]+", "", str(raw_key).strip().upper())
            if not key or (key.endswith(("USDC", "BUSD", "USD")) and not key.endswith("USDT")):
                raise ValueError("invalid symbol")
            sym = normalize_risk_symbol(key)
            if not re.fullmatch(r"[A-Z0-9]{2,20}USDT", sym):
                raise ValueError("invalid symbol")
            if isinstance(raw_val, bool) or not isinstance(raw_val, (int, float)):
                raise ValueError("notional must be a number")
            val = float(raw_val)
            if not math.isfinite(val) or abs(val) > 1e15:
                raise ValueError("notional must be finite")
            if abs(val) > 0:
                clean[sym] = clean.get(sym, 0.0) + val
        if not clean:
            raise ValueError("positions_usd must include a non-zero notional")
        return clean

    @field_validator("equity_usd", "daily_dd_limit_pct")
    @classmethod
    def _finite(cls, v: float | None) -> float | None:
        if v is not None and not math.isfinite(float(v)):
            raise ValueError("must be finite")
        return v


class RiskWhyBody(Strict):
    symbol: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9]{2,30}$")
    row_snapshot: dict[str, Any] | None = None

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("row_snapshot")
    @classmethod
    def _row_snapshot(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        if len(v) > 60:
            raise ValueError("row_snapshot too large")
        encoded = json.dumps(v, separators=(",", ":"), default=str)
        if len(encoded) > 4096:
            raise ValueError("row_snapshot too large")
        return v



class _BodyTooLarge(Exception):
    pass


_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,63}$")


class RequestIDMiddleware:
    """Accept a sane inbound X-Request-ID or generate a UUIDv4, and echo it.

    The id is bound to a contextvar so every log line emitted while handling the
    request carries ``[rid=...]`` (the redaction filter still scrubs secrets).
    """

    def __init__(self, app):  # type: ignore[no-untyped-def]
        self.app = app

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers") or []
        }
        inbound = str(headers.get("x-request-id") or "").strip()
        rid = inbound if _REQUEST_ID_RE.fullmatch(inbound) else str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = rid
        token = set_request_id(rid)

        async def send_with_id(message):  # type: ignore[no-untyped-def]
            if message.get("type") == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = rid
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            reset_request_id(token)


class BodyLimitMiddleware:
    """Reject oversized JSON bodies before Starlette/Pydantic parses them."""

    def __init__(self, app, *, json_limit: int, voice_limit: int):
        self.app = app
        self.json_limit = int(json_limit)
        self.voice_limit = int(voice_limit)

    async def __call__(self, scope, receive, send):  # type: ignore[no-untyped-def]
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        limit = self.voice_limit if path in ("/api/voice/chat", "/api/sika/stt", "/api/sika/converse") else self.json_limit
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        declared = headers.get("content-length")
        if declared:
            try:
                if int(declared) > limit:
                    await JSONResponse(
                        error_payload("request_too_large"), status_code=413
                    )(scope, receive, send)
                    return
            except ValueError:
                await JSONResponse(
                    error_payload("invalid_content_length"), status_code=400
                )(scope, receive, send)
                return
        received = 0

        async def limited_receive():  # type: ignore[no-untyped-def]
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body") or b"")
                if received > limit:
                    raise _BodyTooLarge
            return message

        try:
            await self.app(scope, limited_receive, send)
        except _BodyTooLarge:
            await JSONResponse(error_payload("request_too_large"), status_code=413)(
                scope, receive, send
            )


class DailyBudget:
    """Per-process daily spend ceilings for paid LLM/voice calls."""

    def __init__(self, *, chat_tokens: int, voice_calls: int, tts_chars: int):
        self.lock = threading.Lock()
        self.day = time.strftime("%Y-%m-%d", time.gmtime())
        self.limits = {
            "chat": int(chat_tokens),
            "voice": int(voice_calls),
            "tts": int(tts_chars),
        }
        self.used = {"chat": 0, "voice": 0, "tts": 0}

    def _roll(self) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if today != self.day:
            self.day = today
            self.used = {"chat": 0, "voice": 0, "tts": 0}

    def allow(self, kind: str, amount: int = 1) -> bool:
        with self.lock:
            self._roll()
            limit = self.limits.get(kind, 0)
            if limit <= 0:
                return False
            return self.used[kind] + max(0, int(amount)) <= limit

    def add(self, kind: str, amount: int) -> None:
        with self.lock:
            self._roll()
            self.used[kind] += max(0, int(amount))


def _language_from_mode(mode: str | None) -> str | None:
    if mode is None:
        return None
    m = str(mode).strip().lower()
    if m in ("gh_pidgin", "pidgin"):
        return "pidgin"
    if m in ("gh_english", "english"):
        return "english"
    raise HTTPException(status_code=422, detail="unsupported_language_mode")


def _inline_script_hashes(html: str) -> list[str]:
    out: list[str] = []
    for match in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S):
        body = match.group(1)
        if not body.strip():
            continue
        digest = hashlib.sha256(body.encode("utf-8")).digest()
        out.append("'sha256-" + base64.b64encode(digest).decode("ascii") + "'")
    return list(dict.fromkeys(out))


def create_app(
    service: AgentService,
    *,
    api_key: str | None = None,
    market_data: MarketData | None = None,
    admin_api_key: str | None = None,
    trade_control_key: str | None = None,
    pqc_service: PqcService | None = None,
) -> FastAPI:
    if api_key is None:
        api_key = service.settings.generated_api_key()[0]
    if not api_key:
        raise ValueError("API key must not be empty")

    install_redacting_filter()
    app = FastAPI(
        title="sika-x7-agent",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.detail),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "detail": "VALIDATION_ERROR",
                "code": "VALIDATION_ERROR",
                "message": user_message_for_code("VALIDATION_ERROR"),
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # Never surface str(exc): log it sanitised with the request id instead.
        rid = str(getattr(request.state, "request_id", "") or current_request_id())
        log.exception("unhandled exception request_id=%s", rid or "-")
        headers = {"X-Request-ID": rid} if rid else None
        return JSONResponse(
            status_code=500,
            content=error_payload("ERROR"),
            headers=headers,
        )

    @app.on_event("startup")
    def _install_log_redaction() -> None:
        install_redacting_filter()

    app.state.service = service
    app.state.api_key = api_key
    settings = service.settings
    # TA Booking Codes live in their own SQLite store beside the main DB
    # (or in memory during tests/smoke runs). Routes are added after auth().
    if settings.ta_booking_db:
        ta_db_path = settings.ta_booking_db
    elif ":memory:" in str(settings.db_path):
        ta_db_path = ":memory:"
    else:
        ta_db_path = str(
            Path(settings.db_path).expanduser().resolve().parent / "ta_bookings.db"
        )
    try:
        ta_store = TABookingStore(ta_db_path, allowed_tfs=set(VALID_INTERVALS))
    except Exception:  # noqa: BLE001 - keep the terminal booting even if disk blocks
        log.exception("TA booking store init failed; falling back to memory")
        ta_store = TABookingStore(":memory:", allowed_tfs=set(VALID_INTERVALS))
    app.state.ta_store = ta_store
    if admin_api_key is None and settings.admin_api_key is not None:
        admin_api_key = settings.admin_api_key.get_secret_value()
    if trade_control_key is None and settings.trade_control_key is not None:
        trade_control_key = settings.trade_control_key.get_secret_value()

    try:
        _shell_html = UI_HTML_PATH.read_text(encoding="utf-8")
    except OSError:
        _shell_html = ""
    script_hashes = _inline_script_hashes(_shell_html)
    csp = (
        "default-src 'self'; base-uri 'none'; object-src 'none'; "
        "frame-ancestors 'none'; form-action 'self'; "
        "img-src 'self' data: https://i.ytimg.com https://img.youtube.com; font-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' " + " ".join(script_hashes) + "; script-src-attr 'none'; "
        "connect-src 'self' wss://fstream.binance.com; "
        "frame-src https://www.youtube-nocookie.com https://www.youtube.com; "
        "media-src 'self' blob: data:; worker-src 'none'"
    )

    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=list(settings.allowed_hosts) or ["*"],
    )
    app.add_middleware(
        BodyLimitMiddleware,
        json_limit=settings.max_json_body_bytes,
        voice_limit=settings.voice_max_upload_bytes,
    )

    budget = DailyBudget(
        chat_tokens=settings.llm_daily_token_budget,
        voice_calls=settings.voice_daily_request_budget,
        tts_chars=settings.tts_daily_char_budget,
    )
    rate_lock = threading.Lock()
    rate_buckets: dict[str, deque[float]] = {}
    promotion_lock = threading.Lock()
    promotion_windows: dict[str, deque[float]] = {}

    def _promotion_allowed(principal: str) -> bool:
        now = time.monotonic()
        with promotion_lock:
            window = promotion_windows.setdefault(principal, deque())
            while window and now - window[0] > 3600.0:
                window.popleft()
            if len(window) >= 3:
                return False
            window.append(now)
            return True

    def _rate_limit(scope_name: str, principal: str, per_min: int) -> bool:
        key = f"{scope_name}|{principal}"
        now = time.monotonic()
        with rate_lock:
            if len(rate_buckets) > 4096:
                stale = [k for k, q in rate_buckets.items() if not q or now - q[-1] > 120.0]
                for k in stale[:2048]:
                    rate_buckets.pop(k, None)
            window = rate_buckets.setdefault(key, deque())
            while window and now - window[0] > 60.0:
                window.popleft()
            if len(window) >= per_min:
                return False
            window.append(now)
        return True

    def make_limiter(per_min: int):  # type: ignore[no-untyped-def]
        lock = threading.Lock()
        window: deque[float] = deque()

        def allow() -> bool:
            now = time.monotonic()
            with lock:
                while window and now - window[0] > 60.0:
                    window.popleft()
                if len(window) >= per_min:
                    return False
                window.append(now)
            return True

        return allow

    voice_allow = make_limiter(settings.voice_rate_limit_per_min)
    tts_allow = make_limiter(settings.voice_rate_limit_per_min)

    md: MarketData | None = market_data
    if md is None and hasattr(service.perception.client, "request"):
        md = MarketData(service.perception.client)
    app.state.market_data = md

    access_key = AccessKey(
        api_key,
        configured=settings.api_key.get_secret_value() if settings.api_key else "",
        path=None
        if ":memory:" in str(settings.db_path)
        else Path(settings.db_path).expanduser().resolve().parent / "api_key.rotated.json",
    )

    def auth(x_api_key: str = Header(default="", alias="X-API-Key")) -> None:
        if not access_key.matches(x_api_key):
            raise HTTPException(status_code=401, detail="bad key")

    def admin_auth(x_admin_key: str = Header(default="", alias="X-Admin-Key")) -> None:
        if not admin_api_key:
            raise HTTPException(status_code=403, detail="admin_key_not_configured")
        if not x_admin_key or not secrets.compare_digest(x_admin_key, admin_api_key):
            raise HTTPException(status_code=401, detail="bad admin key")

    def elevated_auth(x_admin_key: str = Header(default="", alias="X-Admin-Key")) -> None:
        """Require the admin key only when one is configured; tests/legacy otherwise."""
        if admin_api_key and (not x_admin_key or not secrets.compare_digest(x_admin_key, admin_api_key)):
            raise HTTPException(status_code=401, detail="bad admin key")

    def trade_auth(x_trade_key: str = Header(default="", alias="X-Trade-Key")) -> None:
        if not trade_control_key:
            raise HTTPException(status_code=403, detail="trade_key_not_configured")
        if not x_trade_key or not secrets.compare_digest(x_trade_key, trade_control_key):
            raise HTTPException(status_code=401, detail="bad trade key")

    @app.post("/api/key/rotate", dependencies=[Depends(auth)])
    def rotate_access_key() -> dict[str, str]:
        # The only response that ever carries a key; /api/ responses are no-store.
        return {"access_key": access_key.rotate()}

    register_ta_routes(app, ta_store, auth)
    register_security_routes(app, auth, pqc_service)

    @app.on_event("shutdown")
    def _ta_store_shutdown() -> None:
        ta_store.close()

    def require_market_data() -> MarketData:
        if md is None:
            raise HTTPException(status_code=503, detail="market_data_unavailable")
        return md

    def check_interval(interval: str) -> str:
        if interval not in VALID_INTERVALS:
            raise HTTPException(status_code=422, detail="unsupported_interval")
        return interval

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        # Do not let static shell/asset/health traffic exhaust control-plane capacity.
        if not path.startswith("/assets/") and path not in (
            "/",
            "/health",
            "/healthz",
            "/readyz",
            "/favicon.ico",
        ):
            scope_name = "default"
            if path.startswith("/api/chat"):
                scope_name = "chat"
            elif path.startswith("/api/voice"):
                scope_name = "voice"
            elif path.startswith("/api/tts") or path.startswith("/api/sika/tts"):
                scope_name = "tts"
            elif path.startswith("/api/sika/stt") or path.startswith("/api/sika/converse"):
                scope_name = "voice"
            elif path.startswith(("/api/cycle", "/api/autonomy", "/api/kill", "/api/llm", "/api/sika/config")):
                scope_name = "control"
            elif path.startswith(("/api/market", "/api/risk", "/api/terminal")):
                scope_name = "market"
            elif path.startswith("/api/video"):
                scope_name = "video"
            per_min = {
                "default": settings.rate_limit_per_min,
                "chat": max(20, settings.rate_limit_per_min // 3),
                "voice": max(12, settings.voice_rate_limit_per_min * 2),
                "tts": max(12, settings.voice_rate_limit_per_min * 2),
                "control": max(5, settings.rate_limit_per_min // 12),
                "market": max(20, settings.rate_limit_per_min),
                "video": max(8, settings.rate_limit_per_min // 6),
            }[scope_name]
            ip = request.client.host if request.client else "unknown"
            key = request.headers.get("x-api-key", "")
            key_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12] if key else "anon"
            if not _rate_limit(scope_name, f"{ip}|{key_id}", per_min):
                return JSONResponse(
                    status_code=429,
                    content=error_payload("rate limit exceeded"),
                    headers={"Retry-After": "60"},
                )
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                host = (urlparse(origin).hostname or "").lower()
                allowed = {h.lower() for h in settings.allowed_hosts}
                if host and host not in allowed and host != (request.url.hostname or "").lower():
                    return JSONResponse(status_code=403, content=error_payload("bad origin"))
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "microphone=(self), camera=(), geolocation=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", csp)
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if request.url.scheme == "https" or forwarded_proto == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains; preload"
            )
        if path == "/" or path.startswith("/api/") or path in ("/health", "/healthz", "/readyz"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Outermost user middleware: every response (including 429/413/400) gets the id.
    app.add_middleware(RequestIDMiddleware)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def ui_shell() -> HTMLResponse:
        # Unauthenticated static shell: no market data, positions, config or keys.
        try:
            html = UI_HTML_PATH.read_text(encoding="utf-8")
        except OSError as e:
            raise HTTPException(status_code=503, detail="ui_not_built") from e
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @app.get("/assets/avatar.png", include_in_schema=False)
    def avatar() -> Response:
        # Static LLM avatar asset only: no data or secrets.
        try:
            data = AVATAR_PATH.read_bytes()
        except OSError as e:
            raise HTTPException(status_code=404, detail="not_found") from e
        return Response(
            content=data,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/assets/btc_lord.png", include_in_schema=False)
    def btc_lord_art() -> Response:
        # Optional owner-supplied btc_lord mascot (falls back to avatar.png in the UI).
        try:
            data = BTC_LORD_ART_PATH.read_bytes()
        except OSError as e:
            raise HTTPException(status_code=404, detail="not_found") from e
        return Response(
            content=data,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # Built frontend bundle (Phase 1B): /assets/app.js, /assets/app.css, /assets/fonts/*
    app.mount(
        "/assets",
        StaticFiles(directory=str(BUILT_ASSETS_DIR), check_dir=False),
        name="built-assets",
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        # Unauthenticated liveness only: no trading state.
        return {"status": "ok"}

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        # Fast liveness probe: no IO, no secrets, no paths.
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> JSONResponse:
        # Readiness wiring only: booleans, never keys/paths/secret values.
        checks = {
            "market_data": md is not None,
            "ledger": getattr(service, "ledger", None) is not None,
            "pqc": bool(pqc_service is not None and pqc_service.available),
        }
        ready = checks["ledger"] and checks["market_data"]
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "status": "ready" if ready else "degraded",
                "checks": checks,
            },
        )

    # -- existing compact control/API surface ------------------------------
    @app.get("/api/status", dependencies=[Depends(auth)])
    def status() -> dict:
        return service.status()

    @app.get("/api/radar/state", dependencies=[Depends(auth)])
    def radar_state() -> dict:
        return service.radar_state()

    @app.post("/api/scan", dependencies=[Depends(auth)])
    def scan() -> dict:
        try:
            return service.scan()
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("scan_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="scan_failed") from e

    @app.post("/api/judge", dependencies=[Depends(auth)])
    def judge_symbol(body: SymbolBody) -> dict:
        try:
            return service.evaluate_symbol(body.symbol, auto_execute=False)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="symbol_not_in_scan") from e
        except ValueError as e:
            raise HTTPException(
                status_code=400, detail=safe_exception_code(e, "invalid_request")
            ) from e

    @app.post("/api/cycle", dependencies=[Depends(auth), Depends(trade_auth)])
    def cycle(body: CycleBody) -> dict:
        try:
            return service.run_cycle(auto_execute=body.auto_execute)
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("cycle_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="cycle_failed") from e

    @app.post("/api/decisions/{decision_id}/approve", dependencies=[Depends(auth), Depends(trade_auth)])
    def approve(decision_id: int) -> dict:
        return service.approve_decision(decision_id)

    @app.get("/api/positions", dependencies=[Depends(auth)])
    def positions() -> dict:
        return {"open": [p.model_dump() for p in service.ledger.get_open_positions()]}

    @app.get("/api/lessons", dependencies=[Depends(auth)])
    def lessons() -> dict:
        return {"lessons": [lesson.model_dump() for lesson in service.ledger.list_lessons()]}

    @app.get("/api/audit/verify", dependencies=[Depends(auth)])
    def audit_verify() -> dict:
        return {
            "audit_chain_ok": service.ledger.verify_audit_chain(),
            "decision_chain_ok": service.ledger.verify_decision_chain(),
        }

    @app.post("/api/kill", dependencies=[Depends(auth), Depends(trade_auth)])
    def kill(body: KillBody) -> dict:
        return service.kill(reason=body.reason)

    @app.post("/api/llm", dependencies=[Depends(auth), Depends(elevated_auth)])
    def switch_llm(body: ModelSwitchBody) -> dict:
        try:
            return service.switch_model(body.spec)
        except ValueError as e:
            raise HTTPException(
                status_code=400, detail=safe_exception_code(e, "invalid_model_spec")
            ) from e

    @app.get(
        "/api/autonomy/evidence",
        dependencies=[Depends(auth), Depends(admin_auth)],
    )
    def autonomy_evidence() -> dict:
        return service.promotion_metrics().model_dump()

    @app.post(
        "/api/autonomy/promote",
        dependencies=[Depends(auth), Depends(admin_auth)],
    )
    def promote(request: Request, body: PromoteBody) -> dict:
        ip = request.client.host if request.client else "unknown"
        principal = hashlib.sha256((request.headers.get("x-admin-key", "") + ip).encode()).hexdigest()[:16]
        if not _promotion_allowed(principal):
            raise HTTPException(
                status_code=429,
                detail="promotion_rate_limited",
                headers={"Retry-After": "3600"},
            )
        if body.to_level > service.autonomy.level + 1:
            raise HTTPException(status_code=409, detail="one_level_at_a_time")
        if body.to_level >= 3:
            if not settings.allow_live_promotion:
                raise HTTPException(status_code=403, detail="live_promotion_disabled")
            if settings.execution_mode != "live":
                raise HTTPException(status_code=409, detail="live_mode_not_enabled")
        # SECURITY: metrics from the request body are ignored. Evidence is
        # recomputed from the ledger, executor and perception pipeline.
        metrics = service.promotion_metrics()
        ok, reasons = service.autonomy.promote(
            body.to_level, metrics, confirmed=body.confirmed
        )
        if not ok:
            service.ledger.add_audit(
                "autonomy_promote_denied",
                {"to": body.to_level, "reasons": reasons},
            )
        return {
            "ok": ok,
            "reasons": reasons,
            "autonomy": service.autonomy.to_dict(),
            "evidence": metrics.model_dump(),
        }

    @app.post("/api/reconcile", dependencies=[Depends(auth), Depends(trade_auth)])
    def reconcile() -> dict:
        return service.reconcile()

    # -- read-only LLM trading copilot -------------------------------------
    @app.post("/api/chat", dependencies=[Depends(auth)])
    def chat(body: ChatBody) -> dict:
        if not budget.allow("chat", 0):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        try:
            kwargs: dict[str, Any] = {
                "symbol": body.symbol,
                "interval": body.interval if body.interval is not None else body.timeframe,
                "market_data": md,
            }
            lang = _language_from_mode(body.language_mode)
            if lang is not None:
                kwargs["language"] = lang
            if body.level is not None:
                if body.level not in ("beginner", "pro"):
                    raise HTTPException(status_code=422, detail="unsupported_level")
                kwargs["level"] = body.level
            if body.live_price is not None:
                kwargs["live_price"] = body.live_price
            out = service.chat(body.message, **kwargs)
        except ValueError as e:
            raise HTTPException(status_code=400, detail="invalid_chat_request") from e
        except UserError as e:
            service.ledger.add_audit("chat_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=503, detail="llm_unavailable") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("chat_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="chat_failed") from e
        tokens = int(out.get("input_tokens") or 0) + int(out.get("output_tokens") or 0)
        if tokens <= 0:
            tokens = max(1, len(body.message) // 4)
        budget.add("chat", tokens)
        return out

    @app.get("/api/chat/history", dependencies=[Depends(auth)])
    def chat_history() -> dict:
        return service.chat_history()

    @app.post("/api/chat/clear", dependencies=[Depends(auth)])
    def chat_clear() -> dict:
        return service.clear_chat()

    # -- read-only voice I/O: Gemini/Groq STT -> same copilot -> optional TTS --
    @app.get("/api/voice/status", dependencies=[Depends(auth)])
    def voice_status() -> dict:
        v = service.voice
        return {
            "stt_configured": v.stt_configured,
            "tts_configured": v.tts_configured,
            "stt_provider": v.stt_provider,
            "tts_provider": v.tts_provider,
            "stt_model": v.stt_model,
            "tts_model": v.tts_model,
            "tts_voice": v.tts_voice,
            "max_upload_bytes": service.settings.voice_max_upload_bytes,
            "max_tts_bytes": service.settings.voice_max_tts_bytes,
        }

    @app.post("/api/voice/warm", dependencies=[Depends(auth)])
    async def voice_warm() -> dict:
        if not voice_allow():
            raise HTTPException(status_code=429, detail="voice_rate_limited")
        return {"warmed": await service.voice.warm()}

    @app.post("/api/tts", dependencies=[Depends(auth)])
    async def tts(body: TTSBody) -> dict:
        """Speak a screen reply on demand; never mutates chat history or tools."""
        if not tts_allow():
            raise HTTPException(status_code=429, detail="tts_rate_limited")
        if not budget.allow("tts", len(body.text)):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        v = service.voice
        if not v.tts_configured:
            service.ledger.add_audit(
                "voice_failed",
                {
                    "stage": "tts",
                    "code": "tts_unavailable",
                    "provider": getattr(v, "tts_provider", None),
                    "input_chars": len(body.text),
                },
            )
            raise HTTPException(status_code=503, detail="tts_unavailable")
        personal = any(
            x is not None for x in (body.language_mode, body.level, body.voice, body.tone)
        )
        try:
            if personal:
                script, mood = await run_in_threadpool(
                    v.script_for,
                    body.text,
                    language_mode=body.language_mode or "gh_english",
                    level=body.level or "beginner",
                    tone=body.tone or "steady",
                    fast=True,
                )
            else:
                script, mood = await run_in_threadpool(v.script_for, body.text)
        except TypeError:
            script, mood = await run_in_threadpool(v.script_for, body.text)
        except Exception:  # noqa: BLE001 - voice styling is best-effort
            script, mood = "", "chill"
        budget.add("tts", len(body.text))
        script = str(script or "").strip()
        if not script:
            service.ledger.add_audit(
                "voice_failed",
                {
                    "stage": "tts",
                    "code": "empty_tts_text",
                    "provider": getattr(v, "tts_provider", None),
                    "input_chars": len(body.text),
                },
            )
            raise HTTPException(status_code=422, detail="empty_tts_text")
        if personal:
            try:
                audio_out = await v.synthesize_personal(
                    body.text,
                    mood,
                    language_mode=body.language_mode or "gh_english",
                    level=body.level or "beginner",
                    voice=body.voice or "male",
                    tone=body.tone or "steady",
                )
            except (AttributeError, TypeError):
                audio_out = await v.synthesize(script, mood)
        else:
            audio_out = await v.synthesize(script, mood)
        if audio_out is None:
            service.ledger.add_audit(
                "voice_failed",
                {
                    "stage": "tts",
                    "code": "tts_failed",
                    "provider": getattr(v, "tts_provider", None),
                    "tts_model": getattr(v, "tts_model", None),
                    "tts_voice": getattr(v, "tts_voice", None),
                    "input_chars": len(body.text),
                    "script_chars": len(script),
                    "mood": mood,
                },
            )
            raise HTTPException(status_code=502, detail="tts_failed")
        audit = {
            "tts_provider": getattr(v, "tts_provider", None),
            "tts_model": getattr(v, "tts_model", None),
            "tts_voice": getattr(v, "tts_voice", None),
            "input_chars": len(body.text),
            "script_chars": len(script),
            "mood": mood,
            "tts_bytes": len(audio_out.data),
        }
        if personal:
            audit.update({
                "language_mode": body.language_mode or "gh_english",
                "level": body.level or "beginner",
                "voice": body.voice or "male",
                "tone": body.tone or "steady",
            })
        service.ledger.add_audit("voice_tts", audit)
        result = {
            "voice": {
                "script": script,
                "mood": mood,
                "mime": audio_out.mime,
                "audio_b64": base64.b64encode(audio_out.data).decode("ascii"),
            },
            "tts_provider": getattr(v, "tts_provider", None),
            "tts_model": getattr(v, "tts_model", None),
            "tts_voice": getattr(v, "tts_voice", None),
        }
        if personal:
            result.update({
                "language_mode": body.language_mode or "gh_english",
                "level": body.level or "beginner",
                "voice_name": body.voice or "male",
                "tone": body.tone or "steady",
            })
        return result

    @app.post("/api/voice/chat", dependencies=[Depends(auth)])
    async def voice_chat(
        request: Request,
        symbol: str | None = Query(
            default=None, min_length=3, max_length=30, pattern=r"^[A-Z0-9]{3,30}$"
        ),
        interval: str | None = Query(default=None),
        language_mode: str | None = Query(default=None, max_length=24),
        level: str | None = Query(default=None, max_length=16),
        voice: str | None = Query(default=None, max_length=24),
        tone: str | None = Query(default=None, max_length=16),
        voice_enabled: bool = Query(default=True),
    ) -> dict:
        personal = any(x is not None for x in (language_mode, level, voice, tone)) or not voice_enabled
        lang = _language_from_mode(language_mode) if language_mode is not None else None
        if level is not None and level not in ("beginner", "pro"):
            raise HTTPException(status_code=422, detail="unsupported_level")
        if not voice_allow():
            raise HTTPException(status_code=429, detail="voice_rate_limited")
        if not budget.allow("voice", 1):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        budget.add("voice", 1)
        if interval is not None:
            check_interval(interval)
        ctype = request.headers.get("content-type", "")
        declared = request.headers.get("content-length", "")
        max_bytes = service.settings.voice_max_upload_bytes
        if declared:
            try:
                if int(declared) > max_bytes:
                    raise HTTPException(status_code=413, detail="audio_too_large")
            except ValueError:
                raise HTTPException(status_code=400, detail="invalid_content_length") from None
        audio = await request.body()
        if not audio:
            raise HTTPException(status_code=422, detail="empty_audio")
        if len(audio) > max_bytes:
            raise HTTPException(status_code=413, detail="audio_too_large")
        try:
            transcript = await service.voice.transcribe(audio, ctype)
        except VoiceError as e:
            status = {
                "stt_unavailable": 503,
                "audio_too_large": 413,
                "unsupported_audio_type": 422,
                "empty_audio": 422,
                "empty_transcript": 422,
            }.get(e.code, 502)
            service.ledger.add_audit(
                "voice_failed",
                {
                    "stage": "stt",
                    "code": e.code,
                    "provider": getattr(service.voice, "stt_provider", None),
                    "audio_bytes": len(audio),
                },
            )
            raise HTTPException(status_code=status, detail=e.code) from e
        try:
            chat_kwargs: dict[str, Any] = {
                "symbol": symbol,
                "interval": interval,
                "market_data": md,
                "channel": "voice",
            }
            if lang is not None:
                chat_kwargs["language"] = lang
            if level is not None:
                chat_kwargs["level"] = level
            out = await run_in_threadpool(service.chat, transcript, **chat_kwargs)
            budget.add(
                "chat",
                int(out.get("input_tokens") or 0) + int(out.get("output_tokens") or 0),
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail="invalid_voice_request") from e
        except UserError as e:
            service.ledger.add_audit(
                "voice_failed", {"stage": "chat", "code": "llm_unavailable"}
            )
            raise HTTPException(status_code=503, detail="llm_unavailable") from e
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "voice_failed", {"stage": "chat", "code": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="chat_failed") from e
        try:
            if personal:
                script, mood = await run_in_threadpool(
                    service.voice.script_for,
                    out["reply"],
                    language_mode=language_mode or "gh_english",
                    level=level or "beginner",
                    tone=tone or "steady",
                    fast=True,
                )
            else:
                script, mood = await run_in_threadpool(
                    service.voice.script_for, out["reply"]
                )
        except TypeError:
            script, mood = await run_in_threadpool(service.voice.script_for, out["reply"])
        except Exception:  # noqa: BLE001 - never lose the text answer to voice styling
            script, mood = "", "chill"
        audio_out = None
        if script and voice_enabled:
            if personal:
                try:
                    audio_out = await service.voice.synthesize_personal(
                        out["reply"],
                        mood,
                        language_mode=language_mode or "gh_english",
                        level=level or "beginner",
                        voice=voice or "male",
                        tone=tone or "steady",
                    )
                except (AttributeError, TypeError):
                    audio_out = await service.voice.synthesize(script, mood)
            else:
                audio_out = await service.voice.synthesize(script, mood)
        payload = {
            "transcript": transcript,
            "reply": out["reply"],
            "model": out["model"],
            "model_slug": out.get("model_slug"),
            "symbol": out.get("symbol"),
            "chart_symbol": out.get("chart_symbol"),
            "interval": out.get("interval"),
            "input_tokens": out.get("input_tokens", 0),
            "output_tokens": out.get("output_tokens", 0),
            "requests": out.get("requests", 0),
            "context_bytes": out.get("context_bytes", 0),
            "ts_ms": out.get("ts_ms") or int(time.time() * 1000),
            "voice": {
                "script": script,
                "mood": mood,
                "mime": audio_out.mime if audio_out else None,
                "audio_b64": (
                    base64.b64encode(audio_out.data).decode("ascii")
                    if audio_out
                    else None
                ),
            },
        }
        for media_key in ("videos", "music"):
            if isinstance(out.get(media_key), dict):
                payload[media_key] = out[media_key]
        if personal:
            payload.update({
                "screen_markdown": out["reply"],
                "voice_script": script,
                "tone": tone or "steady",
                "language_mode": language_mode or "gh_english",
                "level": level or "beginner",
                "voice_name": voice or "male",
                "voice_enabled": bool(voice_enabled),
            })
        service.ledger.add_audit(
            "voice_chat",
            {
                "chart_symbol": symbol,
                "interval": interval,
                "symbol": out.get("symbol"),
                "model": out["model"],
                "stt_provider": getattr(service.voice, "stt_provider", None),
                "tts_provider": getattr(service.voice, "tts_provider", None),
                "stt_model": getattr(service.voice, "stt_model", None),
                "tts_model": getattr(service.voice, "tts_model", None),
                "tts_voice": getattr(service.voice, "tts_voice", None),
                "input_tokens": out.get("input_tokens", 0),
                "output_tokens": out.get("output_tokens", 0),
                "context_bytes": out.get("context_bytes", 0),
                "audio_bytes": len(audio),
                "transcript_chars": len(transcript),
                "script_chars": len(script),
                "mood": mood,
                "tts_bytes": len(audio_out.data) if audio_out else 0,
            },
        )
        return payload

    # -- personal-trader speech layer (blueprint-compatible) -----------------
    @app.get("/api/sika/status", dependencies=[Depends(auth)])
    def sika_status() -> dict:
        v = service.voice
        voices = v.voice_catalog() if hasattr(v, "voice_catalog") else [
            {"id": "male", "label": "Male", "languages": ["gh_english", "gh_pidgin"]}
        ]
        return {
            "stt_configured": v.stt_configured,
            "tts_configured": v.tts_configured,
            "stt_provider": v.stt_provider,
            "tts_provider": v.tts_provider,
            "stt_model": getattr(v, "stt_model", None),
            "tts_model": getattr(v, "tts_model", None),
            "speech_url_configured": bool(getattr(v, "speech_url", None)),
            "voices": voices,
            "languages": [
                {"id": "gh_english", "label": "GH English"},
                {"id": "gh_pidgin", "label": "GH Pidgin"},
            ],
            "levels": [
                {"id": "beginner", "label": "Beginner"},
                {"id": "pro", "label": "Pro"},
            ],
            "tones": ["steady", "focused", "caution"],
            "defaults": {
                "language_mode": service.settings.voice_language_mode,
                "level": service.settings.voice_level,
                "voice": service.settings.voice_name,
            },
            "max_upload_bytes": service.settings.voice_max_upload_bytes,
            "max_tts_bytes": service.settings.voice_max_tts_bytes,
        }

    @app.post(
        "/api/sika/config",
        dependencies=[Depends(auth), Depends(elevated_auth)],
    )
    def sika_config(body: SpeechConfigBody) -> dict:
        v = service.voice
        if not hasattr(v, "set_speech_url"):
            raise HTTPException(status_code=501, detail="speech_config_unavailable")
        try:
            v.set_speech_url(body.speech_url)
        except VoiceError as e:
            raise HTTPException(status_code=422, detail=e.code) from e
        url = getattr(v, "speech_url", None)
        host = ""
        if url:
            try:
                host = urlparse(str(url)).hostname or ""
            except ValueError:
                host = ""
        service.ledger.add_audit(
            "sika_speech_config",
            {"configured": bool(url), "host": host[:120]},
        )
        return {"ok": True, "speech_url_configured": bool(url), "speech_host": host}

    @app.post("/api/sika/warmup", dependencies=[Depends(auth)])
    async def sika_warmup() -> dict:
        if not voice_allow():
            raise HTTPException(status_code=429, detail="voice_rate_limited")
        return {"warmed": await service.voice.warm()}

    @app.post("/api/sika/stt", dependencies=[Depends(auth)])
    async def sika_stt(request: Request) -> dict:
        if not voice_allow():
            raise HTTPException(status_code=429, detail="voice_rate_limited")
        if not budget.allow("voice", 1):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        budget.add("voice", 1)
        ctype = request.headers.get("content-type", "")
        declared = request.headers.get("content-length", "")
        max_bytes = service.settings.voice_max_upload_bytes
        if declared:
            try:
                if int(declared) > max_bytes:
                    raise HTTPException(status_code=413, detail="audio_too_large")
            except ValueError:
                raise HTTPException(status_code=400, detail="invalid_content_length") from None
        audio = await request.body()
        if not audio:
            raise HTTPException(status_code=422, detail="empty_audio")
        if len(audio) > max_bytes:
            raise HTTPException(status_code=413, detail="audio_too_large")
        try:
            transcript = await service.voice.transcribe(audio, ctype)
        except VoiceError as e:
            status = {
                "stt_unavailable": 503,
                "audio_too_large": 413,
                "unsupported_audio_type": 422,
                "empty_audio": 422,
                "empty_transcript": 422,
            }.get(e.code, 502)
            raise HTTPException(status_code=status, detail=e.code) from e
        return {"transcript": transcript}

    @app.post("/api/sika/tts", dependencies=[Depends(auth)])
    async def sika_tts(body: SikaTTSBody) -> dict:
        if not tts_allow():
            raise HTTPException(status_code=429, detail="tts_rate_limited")
        if not budget.allow("tts", len(body.text)):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        v = service.voice
        if not v.tts_configured:
            raise HTTPException(status_code=503, detail="tts_unavailable")
        lang = "gh_pidgin" if "pidgin" in body.language_mode.lower() else "gh_english"
        level = body.level if body.level in ("beginner", "pro") else "beginner"
        tone = body.tone if body.tone in ("steady", "focused", "caution") else "steady"
        try:
            script, mood = await run_in_threadpool(
                v.script_for,
                body.text,
                language_mode=lang,
                level=level,
                tone=tone,
                fast=True,
            )
        except TypeError:
            script, mood = await run_in_threadpool(v.script_for, body.text)
        except Exception:  # noqa: BLE001
            script, mood = "", "chill"
        budget.add("tts", len(body.text))
        if not script:
            raise HTTPException(status_code=422, detail="empty_tts_text")
        try:
            audio_out = await v.synthesize_personal(
                body.text,
                mood,
                language_mode=lang,
                level=level,
                voice=body.voice,
                tone=tone,
            )
        except (AttributeError, TypeError):
            audio_out = await v.synthesize(script, mood)
        if audio_out is None:
            raise HTTPException(status_code=502, detail="tts_failed")
        service.ledger.add_audit(
            "sika_tts",
            {
                "language_mode": lang,
                "level": level,
                "tone": tone,
                "voice": body.voice[:24],
                "input_chars": len(body.text),
                "script_chars": len(script),
                "tts_bytes": len(audio_out.data),
            },
        )
        return {
            "screen_markdown": body.text,
            "voice_script": script,
            "mood": mood,
            "tone": tone,
            "language_mode": lang,
            "level": level,
            "voice": body.voice,
            "audio_b64": base64.b64encode(audio_out.data).decode("ascii"),
            "audio_mime": audio_out.mime,
            "tts_provider": getattr(v, "tts_provider", None),
            "tts_model": getattr(v, "tts_model", None),
        }

    @app.post("/api/sika/converse", dependencies=[Depends(auth)])
    async def sika_converse(request: Request) -> dict:
        ctype = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        fields: dict[str, Any] = {}
        audio: bytes | None = None
        audio_ctype = "audio/webm"
        if ctype == "multipart/form-data":
            form = await request.form()
            audio_file = form.get("audio")
            if audio_file is not None and hasattr(audio_file, "read"):
                audio = await audio_file.read()
                audio_ctype = str(getattr(audio_file, "content_type", "") or "audio/webm")
            for key in (
                "text_prompt", "symbol", "interval", "language_mode", "level",
                "voice", "tone", "voice_enabled", "session_id",
            ):
                val = form.get(key)
                if val is not None:
                    fields[key] = str(val)
        elif ctype == "application/json":
            try:
                raw_json = await request.json()
                if not isinstance(raw_json, dict):
                    raise ValueError
            except Exception:
                raise HTTPException(status_code=422, detail="invalid_json") from None
            try:
                body = SikaConverseBody.model_validate(raw_json)
            except ValidationError:
                raise HTTPException(status_code=422, detail="invalid_converse_request") from None
            fields = body.model_dump()
        else:
            audio = await request.body()
            if not audio:
                raise HTTPException(status_code=422, detail="empty_request")
            audio_ctype = ctype or "audio/webm"
            for key in (
                "text_prompt", "symbol", "interval", "language_mode", "level",
                "voice", "tone", "voice_enabled", "session_id",
            ):
                val = request.query_params.get(key)
                if val is not None:
                    fields[key] = val

        # Fresh chat context is built server-side; client chart_context_json is
        # intentionally ignored to prevent prompt/context tampering.
        lang_mode = str(fields.get("language_mode") or "gh_english").lower()
        if lang_mode not in ("gh_english", "gh_pidgin"):
            raise HTTPException(status_code=422, detail="unsupported_language_mode")
        level = str(fields.get("level") or "beginner").lower()
        if level not in ("beginner", "pro"):
            raise HTTPException(status_code=422, detail="unsupported_level")
        voice = re.sub(r"[^a-z0-9_]", "", str(fields.get("voice") or "male").lower())[:24] or "male"
        tone = str(fields.get("tone") or "steady").lower()
        if tone not in ("steady", "focused", "caution"):
            tone = "steady"
        voice_enabled = str(fields.get("voice_enabled", "true")).lower() not in ("0", "false", "off", "no")
        sym_val = fields.get("symbol")
        if sym_val is not None:
            sym_val = str(sym_val).strip().upper()
            if not re.fullmatch(r"[A-Z0-9]{3,30}", sym_val):
                raise HTTPException(status_code=422, detail="invalid_symbol")
        iv_val = fields.get("interval")
        if iv_val is not None:
            iv_val = str(iv_val).strip()
            check_interval(iv_val)
        text_prompt = str(fields.get("text_prompt") or "").strip()
        if not audio and not text_prompt:
            raise HTTPException(status_code=422, detail="empty_request")
        if text_prompt and len(text_prompt) > 1200:
            raise HTTPException(status_code=422, detail="text_prompt_too_long")

        if not voice_allow():
            raise HTTPException(status_code=429, detail="voice_rate_limited")
        transcript = text_prompt
        if audio:
            if not budget.allow("voice", 1):
                raise HTTPException(status_code=429, detail="daily_budget_exceeded")
            budget.add("voice", 1)
            max_bytes = service.settings.voice_max_upload_bytes
            if len(audio) > max_bytes:
                raise HTTPException(status_code=413, detail="audio_too_large")
            try:
                transcript = await service.voice.transcribe(
                    audio, audio_ctype if audio_ctype.startswith("audio/") else "audio/webm"
                )
            except VoiceError as e:
                status = {
                    "stt_unavailable": 503,
                    "audio_too_large": 413,
                    "unsupported_audio_type": 422,
                    "empty_audio": 422,
                    "empty_transcript": 422,
                }.get(e.code, 502)
                raise HTTPException(status_code=status, detail=e.code) from e

        if not budget.allow("chat", 0):
            raise HTTPException(status_code=429, detail="daily_budget_exceeded")
        lang = _language_from_mode(lang_mode)
        try:
            out = await run_in_threadpool(
                service.chat,
                transcript,
                symbol=sym_val,
                interval=iv_val,
                market_data=md,
                channel="sika",
                language=lang,
                level=level,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail="invalid_voice_request") from e
        except UserError as e:
            raise HTTPException(status_code=503, detail="llm_unavailable") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "sika_voice_failed", {"stage": "chat", "code": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="chat_failed") from e
        budget.add(
            "chat",
            int(out.get("input_tokens") or 0) + int(out.get("output_tokens") or 0),
        )

        try:
            script, mood = await run_in_threadpool(
                service.voice.script_for,
                out["reply"],
                language_mode=lang_mode,
                level=level,
                tone=tone,
                fast=True,
            )
        except TypeError:
            script, mood = await run_in_threadpool(service.voice.script_for, out["reply"])
        except Exception:  # noqa: BLE001
            script, mood = "", "chill"
        audio_out = None
        if voice_enabled and script:
            if budget.allow("tts", len(script)):
                budget.add("tts", len(script))
                try:
                    audio_out = await service.voice.synthesize_personal(
                        out["reply"],
                        mood,
                        language_mode=lang_mode,
                        level=level,
                        voice=voice,
                        tone=tone,
                    )
                except (AttributeError, TypeError):
                    audio_out = await service.voice.synthesize(script, mood)
                except Exception:  # noqa: BLE001 - text still returns
                    audio_out = None

        service.ledger.add_audit(
            "sika_converse",
            {
                "language_mode": lang_mode,
                "level": level,
                "tone": tone,
                "voice": voice,
                "voice_enabled": bool(voice_enabled),
                "audio_in": bool(audio),
                "audio_out": bool(audio_out),
                "symbol": out.get("symbol"),
                "interval": out.get("interval"),
                "stt_chars": len(transcript),
                "tts_chars": len(script),
                "model": out["model"],
                "input_tokens": out.get("input_tokens", 0),
                "output_tokens": out.get("output_tokens", 0),
            },
        )
        return {
            "transcript": transcript,
            "screen_markdown": out["reply"],
            "voice_script": script,
            "tone": tone,
            "mood": mood,
            "language_mode": lang_mode,
            "level": level,
            "voice": voice,
            "voice_enabled": bool(voice_enabled),
            "audio_b64": base64.b64encode(audio_out.data).decode("ascii") if audio_out else None,
            "audio_mime": audio_out.mime if audio_out else None,
            "model": out["model"],
            "model_slug": out.get("model_slug"),
            "symbol": out.get("symbol"),
            "chart_symbol": out.get("chart_symbol"),
            "interval": out.get("interval"),
            "ts_ms": out.get("ts_ms") or int(time.time() * 1000),
            "input_tokens": out.get("input_tokens", 0),
            "output_tokens": out.get("output_tokens", 0),
        }

    # -- terminal UI read-only/observe-only layer --------------------------
    @app.get("/api/terminal/state", dependencies=[Depends(auth)])
    def terminal_state() -> dict:
        return service.terminal_state()

    @app.post("/api/terminal/scan", dependencies=[Depends(auth)])
    def terminal_scan() -> dict:
        try:
            return service.terminal_scan()
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("scan_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="scan_failed") from e

    @app.post("/api/terminal/close", dependencies=[Depends(auth), Depends(trade_auth)])
    def terminal_close(body: ClosePositionBody) -> dict:
        try:
            closed = service.close_position_manual(body.coin)
        except KeyError as e:
            raise HTTPException(status_code=404, detail="position_not_open") from e
        except ValueError as e:
            raise HTTPException(
                status_code=409, detail=safe_exception_code(e, "invalid_request")
            ) from e
        return {"closed": closed, "state": service.terminal_state()}

    # -- whitelisted read-only market data ---------------------------------
    @app.get("/api/market/klines", dependencies=[Depends(auth)])
    def market_klines(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
        limit: int = Query(default=220, ge=1, le=1500),
        endTime: int | None = Query(default=None, ge=1),
    ) -> list:
        check_interval(interval)
        try:
            return require_market_data().klines(symbol, interval, limit, endTime)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_market_request") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.get("/api/market/snapshot", dependencies=[Depends(auth)])
    def market_snapshot(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
        limit: int = Query(default=220, ge=1, le=1500),
        endTime: int | None = Query(default=None, ge=1),
    ) -> dict:
        check_interval(interval)
        try:
            return require_market_data().snapshot(symbol, interval, limit, endTime)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_market_request") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.get("/api/market/open-interest", dependencies=[Depends(auth)])
    def market_open_interest(symbol: str = Query(pattern=SYMBOL_PATTERN)) -> dict:
        try:
            return require_market_data().open_interest(symbol)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.get("/api/market/agg-trades", dependencies=[Depends(auth)])
    def market_agg_trades(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
        barOpen: int | None = Query(default=None, ge=1),
    ) -> dict:
        check_interval(interval)
        try:
            return require_market_data().agg_trades_backfill(symbol, interval, barOpen)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_market_request") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.get("/api/market/spec", dependencies=[Depends(auth)])
    def market_spec(symbol: str = Query(pattern=SYMBOL_PATTERN)) -> dict:
        try:
            return require_market_data().symbol_spec(symbol)
        except ValueError as e:
            raise HTTPException(status_code=404, detail="unknown_symbol") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.get("/api/market/indicators", dependencies=[Depends(auth)])
    def market_indicators(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
    ) -> dict:
        check_interval(interval)
        md_obj = require_market_data()
        snap = service.market_indicators(symbol, interval, market_data=md_obj)
        if not snap.get("available") and snap.get("reason") in (
            "indicators_failed",
            "market_data_unavailable",
            "indicators_unavailable",
        ):
            raise HTTPException(status_code=502, detail="market_data_failed")
        return snap

    @app.get("/api/market/structure", dependencies=[Depends(auth)])
    def market_structure(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
    ) -> dict:
        check_interval(interval)
        md_obj = require_market_data()
        snap = service.market_structure(symbol, interval, market_data=md_obj)
        if not snap.get("available") and snap.get("reason") in (
            "structure_failed",
            "market_data_unavailable",
            "structure_unavailable",
        ):
            raise HTTPException(status_code=502, detail="market_data_failed")
        return snap

    @app.get("/api/market/positioning", dependencies=[Depends(auth)])
    def market_positioning(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        period: str = Query(default="1h"),
    ) -> dict:
        if period not in POSITIONING_PERIODS:
            raise HTTPException(status_code=422, detail="unsupported_period")
        md_obj = require_market_data()
        try:
            res = md_obj.positioning(symbol, period)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="unsupported_period") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e
        if not res.get("available"):
            raise HTTPException(status_code=502, detail="market_data_failed")
        return res

    @app.get("/api/market/fundamentals", dependencies=[Depends(auth)])
    def market_fundamentals(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        move_pct: float | None = Query(default=None, ge=-10000, le=10000),
        deep: bool = Query(default=False),
    ) -> dict:
        try:
            res = service.market_fundamentals(symbol, move_pct=move_pct, deep=deep)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_fundamentals_request") from e
        if not res.get("available"):
            raise HTTPException(status_code=502, detail="fundamentals_unavailable")
        return res

    @app.get("/api/memory/indicators", dependencies=[Depends(auth)])
    def memory_indicators(
        symbol: str = Query(pattern=SYMBOL_PATTERN),
        interval: str = Query(default="4h"),
        limit: int = Query(default=20, ge=1, le=500),
    ) -> dict:
        check_interval(interval)
        return service.market_indicator_memory(symbol, interval, limit=limit)

    # -- risk & structure intelligence (read-only, audited) ----------------
    @app.get("/api/risk/weather", dependencies=[Depends(auth)])
    def risk_weather() -> dict:
        md_obj = require_market_data()
        try:
            return service.market_weather(market_data=md_obj)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("risk_weather_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.get("/api/risk/news-trigger", dependencies=[Depends(auth)])
    def risk_news_trigger(
        min_abs_z: float = Query(default=3.0, ge=0, le=20),
        min_vol_z: float = Query(default=1.0, ge=-20, le=20),
    ) -> dict:
        md_obj = require_market_data()
        try:
            return service.market_news_trigger(
                min_abs_z=min_abs_z,
                min_vol_z=min_vol_z,
                consume=False,
                market_data=md_obj,
            )
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_news_trigger_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.post("/api/risk/xray", dependencies=[Depends(auth)])
    def risk_xray(body: RiskXrayBody) -> dict:
        md_obj = require_market_data()
        try:
            out = service.market_xray(
                body.positions_usd,
                equity_usd=body.equity_usd,
                daily_dd_limit_pct=body.daily_dd_limit_pct,
                market_data=md_obj,
            )
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("risk_xray_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e
        res = out.get("result") or {}
        if "error" in res:
            msg = str(res.get("error") or "xray_failed")
            if msg == "market_data_unavailable" or msg.startswith("Could not fetch BTCUSDT"):
                raise HTTPException(status_code=502, detail="market_data_failed")
            raise HTTPException(status_code=422, detail=redact_text(msg, limit=160))
        return {"result": res, "text": str(out.get("text") or "")}

    # -- Risk Intel v1.2 (read-only; deterministic endpoints use 0 LLM tokens) --
    @app.get("/api/risk-intel/weather", dependencies=[Depends(auth)])
    def risk_intel_weather() -> dict:
        md_obj = require_market_data()
        try:
            return service.market_weather(market_data=md_obj)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_weather_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.get("/api/risk-intel/news-gate", dependencies=[Depends(auth)])
    def risk_intel_news_gate(
        consume: bool = Query(default=False),
        min_abs_z: float = Query(default=3.0, ge=0, le=20),
        min_vol_z: float = Query(default=1.0, ge=-20, le=20),
    ) -> dict:
        md_obj = require_market_data()
        try:
            return service.market_news_trigger(
                min_abs_z=min_abs_z,
                min_vol_z=min_vol_z,
                consume=consume,
                market_data=md_obj,
            )
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_news_gate_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.get("/api/third-eye", dependencies=[Depends(auth)])
    def third_eye(
        symbol: str | None = Query(default=None, min_length=2, max_length=24),
        limit: int = Query(default=10, ge=1, le=30),
    ) -> dict:
        md_obj = require_market_data()
        focus = None
        if symbol:
            focus = re.sub(r"[^A-Z0-9]", "", symbol.upper())[:24] or None
        try:
            return service.third_eye_scan(symbol=focus, limit=limit, market_data=md_obj)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("third_eye_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="third_eye_failed") from e

    # -- btc_lord media card: Video Pulse (YouTube + web) + trading music -----
    from sika_x7_agent.video_pulse_tool import sanitize_ui_payload as _sanitize_video_payload
    @app.get("/api/video/status", dependencies=[Depends(auth)])
    def video_status() -> dict:
        return _sanitize_video_payload(service.video_status())

    @app.get("/api/video/feed", dependencies=[Depends(auth)])
    def video_feed(
        mode: str = Query(default="all"),
        limit: int = Query(default=16, ge=1, le=30),
    ) -> dict:
        if mode not in ("all", "live", "brief"):
            raise HTTPException(status_code=422, detail="unsupported_mode")
        return _sanitize_video_payload(service.video_feed(mode=mode, limit=limit))

    @app.post("/api/video/refresh", dependencies=[Depends(auth)])
    def video_refresh() -> dict:
        try:
            return _sanitize_video_payload(service.video_refresh())
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("video_refresh_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="video_refresh_failed") from e

    @app.post("/api/video/search", dependencies=[Depends(auth)])
    def video_search(body: VideoSearchBody) -> dict:
        if not body.query and not body.coin:
            raise HTTPException(status_code=422, detail="query_required")
        try:
            return _sanitize_video_payload(service.video_search(
                body.query,
                coin=body.coin,
                fire_tavily=(body.fire_tavily or body.with_brief),
                force_youtube=body.force_youtube,
                max_results=body.max_results,
            ))
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("video_search_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="video_search_failed") from e

    @app.post("/api/video/music", dependencies=[Depends(auth)])
    def video_music(body: MusicSearchBody) -> dict:
        try:
            return _sanitize_video_payload(service.video_music(body.query, max_results=body.max_results))
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit("video_music_failed", {"error": type(e).__name__})
            raise HTTPException(status_code=502, detail="video_music_failed") from e

    @app.get("/api/risk-intel/inspect/{symbol}", dependencies=[Depends(auth)])
    def risk_intel_inspect(symbol: str) -> dict:
        md_obj = require_market_data()
        try:
            return service.risk_inspect(symbol, market_data=md_obj)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_symbol") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_inspect_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.get("/api/risk-intel/catalyst/{symbol}", dependencies=[Depends(auth)])
    def risk_intel_catalyst(symbol: str) -> dict:
        try:
            return service.risk_catalyst(symbol)
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_symbol") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_catalyst_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e

    @app.post("/api/risk-intel/xray", dependencies=[Depends(auth)])
    def risk_intel_xray(body: RiskXrayBody) -> dict:
        md_obj = require_market_data()
        try:
            out = service.market_xray(
                body.positions_usd,
                equity_usd=body.equity_usd,
                daily_dd_limit_pct=body.daily_dd_limit_pct,
                market_data=md_obj,
            )
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_xray_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e
        res = out.get("result") or {}
        if "error" in res:
            msg = str(res.get("error") or "xray_failed")
            if msg == "market_data_unavailable" or msg.startswith("Could not fetch BTCUSDT"):
                raise HTTPException(status_code=502, detail="market_data_failed")
            raise HTTPException(status_code=422, detail=redact_text(msg, limit=160))
        return {"result": res, "text": str(out.get("text") or "")}

    @app.post("/api/risk-intel/why", dependencies=[Depends(auth)])
    def risk_intel_why(body: RiskWhyBody) -> dict:
        md_obj = require_market_data()
        try:
            out = service.risk_why(
                body.symbol,
                row_snapshot=body.row_snapshot,
                market_data=md_obj,
            )
        except ValueError as e:
            raise HTTPException(status_code=422, detail="invalid_symbol") from e
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            service.ledger.add_audit(
                "risk_intel_why_failed", {"error": type(e).__name__}
            )
            raise HTTPException(status_code=502, detail="risk_intel_failed") from e
        try:
            from .. import news_catalyst_tool as nct

            out["tavily_usage"] = nct.get_tavily_usage_today()
            out["web_usage"] = out["tavily_usage"]
        except Exception:  # noqa: BLE001
            pass
        return out

    @app.get("/api/market/movers", dependencies=[Depends(auth)])
    def market_movers() -> list:
        try:
            return require_market_data().movers()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(status_code=502, detail="market_data_failed") from e

    @app.on_event("startup")
    def _risk_warmup_startup() -> None:
        # Production startup warms RSS + optional Binance announcements in a daemon
        # thread. Skip implicit network warmup under pytest unless explicitly asked.
        explicit = str(os.environ.get("SIKA_RISK_WARMUP", "") or "").strip().lower()
        if "PYTEST_CURRENT_TEST" in os.environ and explicit not in ("1", "true", "on", "yes"):
            return
        try:
            service.start_risk_warmup()
        except Exception:  # noqa: BLE001 - warmup must never block API startup
            pass
        try:
            service.start_video_warmup()
        except Exception:  # noqa: BLE001 - media warmup is best-effort
            pass

    app.state.authenticate = auth
    return app
