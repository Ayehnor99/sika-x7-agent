"""User-safe API error messages and secret redaction for logs.

No endpoint should ever return ``str(exception)``, a URL query string, an env
var name, or a provider secret. This module centralises both the API error
message table and the logging filter that scrubs secrets before they reach a
handler.
"""
from __future__ import annotations

import contextvars
import logging
import os
import re
import traceback
from typing import Any

# Plain-English messages for the stable error codes raised by the API.
ERROR_MESSAGES: dict[str, str] = {
    "bad key": "Invalid API key.",
    "bad admin key": "Invalid admin key.",
    "bad trade key": "Invalid trade key.",
    "bad origin": "Request origin is not allowed.",
    "admin_key_not_configured": "Admin access is not configured.",
    "trade_key_not_configured": "Trade control is not configured.",
    "market_data_unavailable": "Market data is unavailable. Try again shortly.",
    "market_data_failed": "Market data request failed. Try again shortly.",
    "unsupported_interval": "That timeframe is not supported.",
    "unsupported_level": "That level is not supported.",
    "unsupported_mode": "That feed mode is not supported.",
    "unsupported_language_mode": "That language mode is not supported.",
    "invalid_symbol": "That symbol is not valid.",
    "invalid_market_request": "That market request is not valid.",
    "invalid_fundamentals_request": "That fundamentals request is not valid.",
    "invalid_request": "That request is not valid.",
    "invalid_chat_request": "That chat request is not valid.",
    "invalid_voice_request": "That voice request is not valid.",
    "query_required": "Enter a topic or coin first.",
    "video_refresh_failed": "Video refresh failed. Try again shortly.",
    "video_search_failed": "Video search failed. Try again shortly.",
    "video_music_failed": "Music search failed. Try again shortly.",
    "rate limit exceeded": "Too many requests. Retry shortly.",
    "daily_budget_exceeded": "Daily AI budget reached. Try again tomorrow.",
    "llm_unavailable": "btc_lord is unavailable right now.",
    "chat_failed": "btc_lord couldn't answer. Try again.",
    "stt_unavailable": "Voice input is unavailable right now.",
    "tts_unavailable": "Spoken replies are unavailable right now.",
    "tts_failed": "Spoken reply generation failed. Try again.",
    "voice_rate_limited": "Voice requests are temporarily rate-limited.",
    "tts_rate_limited": "Spoken replies are temporarily rate-limited.",
    "empty_tts_text": "There is no text to speak.",
    "empty_audio": "No audio was received.",
    "empty_transcript": "No speech was detected.",
    "audio_too_large": "That audio clip is too large.",
    "invalid_content_length": "Invalid audio request size.",
    "position_not_open": "That position is not open.",
    "one_level_at_a_time": "Promote one level at a time.",
    "live_promotion_disabled": "Live promotion is disabled.",
    "live_mode_not_enabled": "Live mode is not enabled.",
    "symbol_not_in_scan": "That symbol is not in the current scan.",
    "scan_failed": "Scan failed. Try again shortly.",
    "cycle_failed": "Cycle failed. Try again shortly.",
    "risk_intel_failed": "Risk Intelligence is unavailable right now.",
    "fundamentals_unavailable": "Fundamentals data is unavailable right now.",
    "not_found": "Not found.",
    "ui_not_built": "The interface is not available.",
    "request_too_large": "The request is too large.",
    "invalid_json": "The request body is not valid JSON.",
    "invalid_converse_request": "That voice request is not valid.",
    "empty_request": "The request is empty.",
    "text_prompt_too_long": "That message is too long.",
    "invalid_model_spec": "That model is not available.",
    "judge_failed": "Evaluation failed. Try again shortly.",
    "no_live_price": "A live price is unavailable for that position.",
    "promotion_rate_limited": "Too many promotions. Retry later.",
    "third_eye_failed": "Third Eye analysis failed. Try again shortly.",
    "unknown_symbol": "That symbol is not recognised.",
    "unsupported_period": "That period is not supported.",
    "speech_config_unavailable": "Speech settings are unavailable right now.",
    "speech_url_https_required": "Speech service URL must use HTTPS.",
    "speech_url_invalid": "That speech service URL is not valid.",
    "unsupported_audio_type": "That audio format is not supported.",
    "stt_failed": "Voice transcription failed. Try again.",
    "youtube_not_configured": "Media search is not configured on the server.",
    "web_search_not_configured": "Web search is not configured on the server.",
    "youtube_search_cap_reached": "Daily media search limit reached. Try again tomorrow.",
    "youtube_search_failed": "Media search is temporarily unavailable.",
    "web_search_failed": "Web search is temporarily unavailable.",
    "provider_unavailable": "A data source is temporarily unavailable.",
    "web_search_unavailable": "Web search is unavailable right now.",
    "upstream_unavailable": "A data source is temporarily unavailable.",
    "VALIDATION_ERROR": "Invalid request.",
    "ERROR": "Request failed.",
}

_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:key|api_key|apikey|token|access_token|secret|password)=)[^&\s'\"<>]+"
)
_HEADER_SECRET_RE = re.compile(
    r"(?i)\b(x-api-key|x-admin-key|x-trade-key)\s*[:=]\s*[^\s,;'\"}]+"
)
_BEARER_RE = re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/=-]{8,}")
_URL_QUERY_RE = re.compile(r"(https?://[^\s?'\"<>]+)\?[^\s'\"<>]*")
_CREDENTIAL_URL_RE = re.compile(
    r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"
)
_KEY_LITERAL_RES = (
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"tvly-[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"\d{8,10}:[A-Za-z0-9_-]{30,}"),
)
_ASSIGN_SECRET_RE = re.compile(
    r"(?i)\b((?:api[_-]?key|access[_-]?token|secret|password)\s*[:=]\s*)[^\s,;'\"}]+"
)


def _env_secret_values() -> list[str]:
    values: list[str] = []
    for name, value in os.environ.items():
        upper = name.upper()
        if not any(tag in upper for tag in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            continue
        val = str(value or "").strip()
        if len(val) >= 8:
            values.append(val)
    # Longest first so a short secret cannot partially mask a longer one.
    values.sort(key=len, reverse=True)
    return values


def redact_text(value: Any, *, limit: int = 240, single_line: bool = True) -> str:
    """Scrub secrets/query strings from untrusted text and bound its length."""
    text = "" if value is None else str(value)
    if not text:
        return ""
    for secret in _env_secret_values():
        if secret in text:
            text = text.replace(secret, "[redacted]")
    text = _QUERY_SECRET_RE.sub(r"\1[redacted]", text)
    text = _HEADER_SECRET_RE.sub(lambda m: f"{m.group(1)}=[redacted]", text)
    text = _BEARER_RE.sub(r"\1[redacted]", text)
    text = _CREDENTIAL_URL_RE.sub(r"\1[redacted]@", text)
    for pat in _KEY_LITERAL_RES:
        text = pat.sub("[redacted]", text)
    text = _ASSIGN_SECRET_RE.sub(r"\1[redacted]", text)
    text = _URL_QUERY_RE.sub(r"\1", text)
    if single_line:
        text = re.sub(r"[\r\n\t]+", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
    else:
        text = "".join(ch for ch in text if ch == "\n" or ch == " " or ch >= " " or ch == "\t")
    if limit and len(text) > limit:
        text = text[: max(0, limit - 1)] + "…"
    return text


_PLAIN_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9 _-]{0,63}$")
_UNSAFE_DETAIL_RE = re.compile(
    r"(?i)(\btraceback\b|\bfile\s+\"|\.env\b|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b|"
    r"\b(?:authorization|bearer)\b|[a-z][a-z0-9+.-]*://|[/\\][\w.-]+[/\\]|"
    r"\bline\s+\d+\b|\bexception\b|\berror\s*:)"
)


def user_message_for_code(code: str) -> str:
    """Translate a stable error code into a plain-English user message."""
    key = str(code or "").strip()
    if key in ERROR_MESSAGES:
        return ERROR_MESSAGES[key]
    if re.fullmatch(r"[a-z0-9_]{1,64}", key):
        return "Request failed. Try again."
    return redact_text(key, limit=200)


def is_plain_code(value: Any) -> bool:
    """True only for short, lowercase code-like strings (no paths/URLs)."""
    return isinstance(value, str) and bool(_PLAIN_CODE_RE.fullmatch(value))


def safe_exception_code(exc: BaseException, default: str = "invalid_request") -> str:
    """Return ``str(exc)`` only when it is a stable code, never raw detail."""
    text = str(exc or "").strip()
    if text in ERROR_MESSAGES or re.fullmatch(r"[a-z][a-z0-9_]{1,63}", text):
        return text
    return default


def error_payload(detail: Any, *, code: str | None = None) -> dict[str, Any]:
    """Build a FastAPI-compatible error body with a safe user message.

    ``detail`` is preserved only when it is a stable code or a sanitised plain
    sentence (for legacy validation messages). Anything that looks like a
    secret, URL, env-var name, path, stack trace, or raw exception is replaced
    with the generic code/message pair so no raw exception text can leak via
    either field.
    """
    if isinstance(detail, str):
        key = code or detail
        if detail in ERROR_MESSAGES or re.fullmatch(r"[a-z][a-z0-9_]{1,63}", detail):
            return {
                "detail": detail,
                "code": key,
                "message": user_message_for_code(detail),
            }
        clean = redact_text(detail, limit=200)
        unsafe = (
            not clean
            or clean != detail.strip()
            or bool(_UNSAFE_DETAIL_RE.search(clean))
        )
        if not unsafe:
            return {
                "detail": clean,
                "code": code or "invalid_request",
                "message": clean,
            }
        safe_code = code or "invalid_request"
        return {
            "detail": safe_code,
            "code": safe_code,
            "message": user_message_for_code(safe_code),
        }
    fallback = code or "invalid_request"
    return {
        "detail": fallback,
        "code": fallback,
        "message": user_message_for_code(fallback),
    }


_REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar(
    "sika_request_id", default=""
)


def set_request_id(value: str) -> contextvars.Token[str]:
    """Bind the request id to the current task/context."""
    return _REQUEST_ID.set(str(value or ""))


def reset_request_id(token: contextvars.Token[str]) -> None:
    """Restore the previous request id binding."""
    try:
        _REQUEST_ID.reset(token)
    except (ValueError, RuntimeError):  # token from another context; ignore
        pass


def current_request_id() -> str:
    """Return the request id bound to the current context, if any."""
    return _REQUEST_ID.get()


class RequestIdLogFilter(logging.Filter):
    """Prefix log lines with the active request id (never a secret)."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        rid = _REQUEST_ID.get()
        if not rid or getattr(record, "request_id", "") == rid:
            return True
        record.request_id = rid
        prefix = f"[rid={rid}] "
        try:
            if isinstance(record.msg, str):
                record.msg = prefix + record.msg
            else:
                record.msg = prefix + record.getMessage()
                record.args = ()
        except Exception:  # noqa: BLE001 - logging must never raise
            pass
        return True


class SecretRedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets from messages and tracebacks."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            msg = record.getMessage()
            clean = redact_text(msg, limit=8000, single_line=False)
            if clean != msg:
                record.msg = clean
                record.args = ()
        except Exception:  # noqa: BLE001 - logging must never raise
            record.msg = "[redacted log message]"
            record.args = ()
        if record.exc_info:
            try:
                tb = "".join(traceback.format_exception(*record.exc_info))
                record.exc_text = redact_text(tb, limit=12000, single_line=False)
                record.exc_info = None
            except Exception:  # noqa: BLE001
                record.exc_text = "[redacted traceback]"
                record.exc_info = None
        if record.exc_text:
            record.exc_text = redact_text(record.exc_text, limit=12000, single_line=False)
        return True


_FILTER = SecretRedactingFilter()
_REQUEST_ID_FILTER = RequestIdLogFilter()


def install_redacting_filter() -> None:
    """Attach redaction/request-id filters to app/server loggers (idempotent)."""
    names = set(logging.root.manager.loggerDict) | {
        "",
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "httpx",
        "httpcore",
        "sika_video_pulse",
        "sika_x7_agent",
    }
    for name in names:
        logger = logging.getLogger(name)
        if not any(isinstance(f, SecretRedactingFilter) for f in logger.filters):
            logger.addFilter(_FILTER)
        if not any(isinstance(f, RequestIdLogFilter) for f in logger.filters):
            logger.addFilter(_REQUEST_ID_FILTER)
        for handler in logger.handlers:
            if not any(isinstance(f, SecretRedactingFilter) for f in handler.filters):
                handler.addFilter(_FILTER)
            if not any(isinstance(f, RequestIdLogFilter) for f in handler.filters):
                handler.addFilter(_REQUEST_ID_FILTER)
