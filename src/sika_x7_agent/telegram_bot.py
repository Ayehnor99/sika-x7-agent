"""Interactive read-only SIKA copilot over Telegram (long polling).

The bot uses ``SIKA_TELEGRAM_BOT_TOKEN`` and only answers chat ids listed in
``SIKA_TELEGRAM_CHAT_ID`` (comma-separated numeric ids). Chat traffic goes
through the same ``AgentService.chat`` safety model as the web copilot, with a
dedicated in-memory ChatSession and a per-chat active chart context. It has no
order, risk-limit, model-switch or secret tools.

The bot token stays in memory/env and is never logged, audited or sent to the
LLM. Telegram API errors are sanitized so URLs containing the token never leak.
"""
from __future__ import annotations

import asyncio
import html
import io
import json
import logging
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
import wave
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from .judge.chat import ChatSession
from .market_data import VALID_INTERVALS
from .voice import VoiceError

if TYPE_CHECKING:
    from .config import AppSettings
    from .orchestrator import AgentService

log = logging.getLogger(__name__)

TELEGRAM_MAX_MESSAGE = 4096
_TEXT_CHUNK = 3800
BOT_NAME = "btc_lord"
DEFAULT_SYMBOL = "BTCUSDT"
DEFAULT_INTERVAL = "4h"
_ALLOWED_UPDATES = ["message"]
_SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,20}USDT$")
_COMMAND_RE = re.compile(r"^/([A-Za-z0-9_]+)(?:@\S+)?(?:\s+(.*))?$", re.S)
_INTERVAL_ORDER = ("1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1M")
_INTERVALS_TXT = ", ".join(iv for iv in _INTERVAL_ORDER if iv in VALID_INTERVALS)
_INTERVAL_ALIASES = {iv.lower(): iv for iv in VALID_INTERVALS if iv != "1M"}

PROMPT_SMC = (
    "Read the SMC structure on my chart: order blocks, FVGs, EQH/EQL pools, "
    "last BOS/CHoCH and premium/discount zone."
)
PROMPT_RSI = (
    "What do RSI, MACD, Bollinger Bands, VWAP, EMA, ATR% and volume say on my chart?"
)
PROMPT_FLOW = (
    "What do funding, open interest, taker flow, top-trader positioning and "
    "book depth say about the chart symbol?"
)
PROMPT_NEWS = (
    "What is driving the chart symbol right now? Check fundamental news catalysts, "
    "speculation risk, funding/OI context and source links."
)
_CANNED_PROMPTS = {
    "smc": PROMPT_SMC,
    "rsi": PROMPT_RSI,
    "flow": PROMPT_FLOW,
    "news": PROMPT_NEWS,
}

LANGUAGE_ENGLISH = "english"
LANGUAGE_PIDGIN = "pidgin"
_LANGUAGE_LABELS = {
    LANGUAGE_ENGLISH: "English",
    LANGUAGE_PIDGIN: "Pidgin",
}
_LANGUAGE_ALIASES = {
    "en": LANGUAGE_ENGLISH,
    "eng": LANGUAGE_ENGLISH,
    "english": LANGUAGE_ENGLISH,
    "pcm": LANGUAGE_PIDGIN,
    "pidgin": LANGUAGE_PIDGIN,
    "pidgin english": LANGUAGE_PIDGIN,
    "ghanaian pidgin": LANGUAGE_PIDGIN,
    "ghana pidgin": LANGUAGE_PIDGIN,
}
_LANGUAGE_BUTTON_TEXTS = {
    "pidgin": LANGUAGE_PIDGIN,
    "english": LANGUAGE_ENGLISH,
}


class TelegramAPIError(RuntimeError):
    """Sanitized Telegram Bot API failure (never contains the bot token/URL)."""

    def __init__(
        self,
        method: str,
        *,
        code: int | None = None,
        description: str = "",
        retry_after: float | None = None,
    ):
        self.method = method
        self.code = code
        self.description = description[:200]
        self.retry_after = retry_after
        parts = [f"telegram {method} failed"]
        if code is not None:
            parts.append(f"http={code}")
        if self.description:
            parts.append(self.description)
        super().__init__(" ".join(parts))


def _safe_error(exc: BaseException) -> str:
    if isinstance(exc, TelegramAPIError):
        return str(exc)
    return type(exc).__name__


def _wav_duration_seconds(data: bytes) -> int | None:
    try:
        if not data or data[:4] != b"RIFF":
            return None
        with wave.open(io.BytesIO(data), "rb") as w:
            rate = w.getframerate() or 0
            frames = w.getnframes() or 0
            if rate > 0 and frames > 0:
                return max(1, int(round(frames / rate)))
    except Exception:  # noqa: BLE001 - optional duration metadata
        pass
    return None


def to_ogg_opus(audio: bytes, mime: str = "audio/wav") -> bytes | None:
    """Transcode TTS output to Telegram voice-note OGG/Opus (or pass OGG through)."""
    if not audio:
        return None
    mt = str(mime or "").split(";", 1)[0].strip().lower()
    if mt in ("audio/ogg", "audio/opus") and audio[:4] == b"OggS":
        return audio
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg  # bundled static binary fallback

            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # noqa: BLE001
            exe = None
    if not exe:
        return None
    try:
        proc = subprocess.run(  # noqa: S603 - fixed binary + args, no shell
            [
                exe, "-y", "-loglevel", "error", "-i", "pipe:0",
                "-c:a", "libopus", "-b:a", "32k", "-ar", "24000", "-ac", "1",
                "-f", "ogg", "pipe:1",
            ],
            input=audio,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=35,
            check=False,
        )
    except Exception:  # noqa: BLE001
        return None
    if proc.returncode == 0 and proc.stdout[:4] == b"OggS":
        return proc.stdout
    return None


def parse_allowed_chat_ids(raw: str | None) -> set[str]:
    """Parse comma-separated numeric Telegram chat ids; ignore non-numeric entries."""
    out: set[str] = set()
    for part in str(raw or "").replace(";", ",").split(","):
        value = part.strip()
        if value and value.lstrip("-").isdigit():
            out.add(value)
    return out


def normalize_chart_symbol(raw: str | None) -> str | None:
    """Normalize SOL / SOLUSDT / SOL/USDT to canonical SOLUSDT."""
    s = str(raw or "").strip().upper().replace("-", "").replace(" ", "")
    if not s:
        return None
    if ":" in s:
        s = s.split(":", 1)[0]
    if "/" in s:
        parts = s.split("/")
        if len(parts) != 2 or parts[1] != "USDT":
            return None
        s = parts[0] + parts[1]
    if not s.endswith("USDT"):
        s += "USDT"
    return s if _SYMBOL_RE.fullmatch(s) else None


def normalize_interval(raw: str | None) -> str | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if s in VALID_INTERVALS:
        return s
    return _INTERVAL_ALIASES.get(s.lower())


def normalize_language(raw: str | None) -> str | None:
    """Normalize a language name/alias to ``english`` or ``pidgin``."""
    s = " ".join(str(raw or "").strip().lower().split())
    if not s:
        return None
    return _LANGUAGE_ALIASES.get(s)


def language_keyboard() -> dict[str, Any]:
    """Persistent reply keyboard with the two language buttons."""
    return {
        "keyboard": [[{"text": "Pidgin"}, {"text": "English"}]],
        "resize_keyboard": True,
        "is_persistent": True,
    }


def format_telegram_html(text: str) -> str:
    """Escape text and convert simple markdown bold/code to Telegram HTML."""
    escaped = html.escape(str(text or ""), quote=False)
    escaped = re.sub(
        r"```[A-Za-z0-9_-]*\n?(.*?)```",
        lambda m: f"<pre>{m.group(1)}</pre>",
        escaped,
        flags=re.S,
    )
    escaped = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.S)
    return escaped


def split_telegram_text(text: str, *, limit: int = _TEXT_CHUNK) -> list[str]:
    """Split long text at newline/space boundaries into Telegram-safe chunks."""
    remaining = str(text or "").strip()
    if not remaining:
        return []
    chunks: list[str] = []
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        part = remaining[:cut].rstrip()
        if part:
            chunks.append(part)
        remaining = remaining[cut:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


def build_telegram_messages(text: str) -> list[tuple[str, str | None]]:
    """Return ``(body, parse_mode)`` chunks; HTML when safe, else plain text."""
    out: list[tuple[str, str | None]] = []
    for chunk in split_telegram_text(text):
        formatted = format_telegram_html(chunk)
        if len(formatted) <= TELEGRAM_MAX_MESSAGE:
            out.append((formatted, "HTML"))
        else:
            for plain in split_telegram_text(chunk, limit=4000):
                out.append((plain, None))
    return out


def _plain_from_html(body: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", body))


class TelegramClient:
    """Minimal stdlib Telegram Bot API client (long polling + sendMessage)."""

    def __init__(
        self,
        token: str,
        *,
        base_url: str = "https://api.telegram.org",
        opener: Callable[..., Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not token:
            raise ValueError("telegram token required")
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._opener = opener or urllib.request.urlopen
        self._sleep = sleep

    def _call(
        self, method: str, params: dict[str, Any], *, http_timeout: float
    ) -> Any:
        url = f"{self._base_url}/bot{self._token}/{method}"
        req = urllib.request.Request(
            url,
            data=json.dumps(params).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener(req, timeout=http_timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            code = int(getattr(e, "code", 0) or 0) or None
            desc = ""
            retry_after: float | None = None
            try:
                payload = json.loads(e.read())
                if isinstance(payload, dict):
                    desc = str(payload.get("description") or "")
                    params_obj = payload.get("parameters")
                    if isinstance(params_obj, dict):
                        ra = params_obj.get("retry_after")
                        if isinstance(ra, (int, float)):
                            retry_after = float(ra)
            except Exception:  # noqa: BLE001 - malformed error body
                pass
            raise TelegramAPIError(
                method, code=code, description=desc, retry_after=retry_after
            ) from None
        except Exception as e:  # noqa: BLE001 - never propagate URL/token from urllib
            raise TelegramAPIError(method, description=type(e).__name__) from None
        try:
            payload = json.loads(raw)
        except Exception:  # noqa: BLE001
            raise TelegramAPIError(method, description="invalid_json") from None
        if not isinstance(payload, dict) or not payload.get("ok"):
            code = payload.get("error_code") if isinstance(payload, dict) else None
            desc = str(payload.get("description") or "")[:200] if isinstance(payload, dict) else ""
            retry_after = None
            if isinstance(payload, dict) and isinstance(payload.get("parameters"), dict):
                ra = payload["parameters"].get("retry_after")
                if isinstance(ra, (int, float)):
                    retry_after = float(ra)
            raise TelegramAPIError(
                method,
                code=code if isinstance(code, int) else None,
                description=desc,
                retry_after=retry_after,
            )
        return payload.get("result")

    def get_me(self) -> dict[str, Any]:
        result = self._call("getMe", {}, http_timeout=15.0)
        if not isinstance(result, dict):
            raise TelegramAPIError("getMe", description="unexpected_result")
        return result

    def set_my_name(self, name: str) -> Any:
        """Best-effort bot display-name update (username stays BotFather-managed)."""
        return self._call("setMyName", {"name": str(name or "")[:64]}, http_timeout=15.0)

    def get_file(self, file_id: str) -> str:
        result = self._call("getFile", {"file_id": str(file_id)}, http_timeout=15.0)
        if not isinstance(result, dict) or not result.get("file_path"):
            raise TelegramAPIError("getFile", description="missing_file_path")
        return str(result["file_path"])

    def download_file(self, file_path: str, *, max_bytes: int = 10_000_000) -> bytes:
        """Download a Telegram file by file_path without leaking the bot token."""
        safe_path = str(file_path or "").lstrip("/")
        if not safe_path:
            raise TelegramAPIError("downloadFile", description="missing_file_path")
        url = f"{self._base_url}/file/bot{self._token}/{safe_path}"
        req = urllib.request.Request(url, headers={"User-Agent": "sika-x7-agent/0.1"})
        try:
            with self._opener(req, timeout=30.0) as resp:
                data = resp.read(int(max_bytes) + 1)
        except urllib.error.HTTPError as e:
            raise TelegramAPIError(
                "downloadFile", code=int(getattr(e, "code", 0) or 0) or None
            ) from None
        except Exception as e:  # noqa: BLE001 - never leak URL/token
            raise TelegramAPIError("downloadFile", description=type(e).__name__) from None
        if len(data) > int(max_bytes):
            raise TelegramAPIError("downloadFile", description="file_too_large")
        if not data:
            raise TelegramAPIError("downloadFile", description="empty_file")
        return bytes(data)

    def get_updates(self, *, offset: int | None = None, timeout: int = 25) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "timeout": int(timeout),
            "allowed_updates": list(_ALLOWED_UPDATES),
        }
        if offset:
            params["offset"] = int(offset)
        result = self._call("getUpdates", params, http_timeout=float(timeout) + 10.0)
        if not isinstance(result, list):
            raise TelegramAPIError("getUpdates", description="unexpected_result")
        return [u for u in result if isinstance(u, dict)]

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        *,
        parse_mode: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> Any:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        for attempt in (0, 1):
            try:
                return self._call("sendMessage", payload, http_timeout=15.0)
            except TelegramAPIError as e:
                if e.code == 429 and attempt == 0:
                    wait = e.retry_after if e.retry_after is not None else 1.0
                    self._sleep(min(max(wait, 0.5), 5.0))
                    continue
                raise
        return None

    def _call_multipart(
        self,
        method: str,
        fields: dict[str, str],
        file_field: str,
        filename: str,
        content_type: str,
        file_bytes: bytes,
        *,
        http_timeout: float,
    ) -> Any:
        boundary = "----sika" + secrets.token_hex(12)
        chunks: list[bytes] = []
        for key, val in fields.items():
            chunks.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                    f"{val}\r\n"
                ).encode("utf-8")
            )
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n"
            ).encode("utf-8")
        )
        chunks.append(bytes(file_bytes))
        chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(chunks)
        url = f"{self._base_url}/bot{self._token}/{method}"
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(body)),
            },
            method="POST",
        )
        try:
            with self._opener(req, timeout=http_timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            code = int(getattr(e, "code", 0) or 0) or None
            desc = ""
            retry_after: float | None = None
            try:
                payload = json.loads(e.read())
                if isinstance(payload, dict):
                    desc = str(payload.get("description") or "")
                    params_obj = payload.get("parameters")
                    if isinstance(params_obj, dict):
                        ra = params_obj.get("retry_after")
                        if isinstance(ra, (int, float)):
                            retry_after = float(ra)
            except Exception:  # noqa: BLE001
                pass
            raise TelegramAPIError(
                method, code=code, description=desc, retry_after=retry_after
            ) from None
        except Exception as e:  # noqa: BLE001 - never propagate URL/token
            raise TelegramAPIError(method, description=type(e).__name__) from None
        try:
            payload = json.loads(raw)
        except Exception:  # noqa: BLE001
            raise TelegramAPIError(method, description="invalid_json") from None
        if not isinstance(payload, dict) or not payload.get("ok"):
            code = payload.get("error_code") if isinstance(payload, dict) else None
            desc = str(payload.get("description") or "")[:200] if isinstance(payload, dict) else ""
            raise TelegramAPIError(
                method, code=code if isinstance(code, int) else None, description=desc
            )
        return payload.get("result")

    def send_voice(
        self,
        chat_id: str | int,
        ogg_bytes: bytes,
        *,
        duration: int | None = None,
        caption: str | None = None,
    ) -> Any:
        fields: dict[str, str] = {"chat_id": str(chat_id)}
        if duration and int(duration) > 0:
            fields["duration"] = str(int(duration))
        if caption:
            fields["caption"] = str(caption)[:1024]
        return self._call_multipart(
            "sendVoice", fields, "voice", "sika_voice.ogg", "audio/ogg",
            ogg_bytes, http_timeout=45.0,
        )

    def send_chat_action(self, chat_id: str | int, action: str = "typing") -> Any:
        try:
            return self._call(
                "sendChatAction",
                {"chat_id": chat_id, "action": action},
                http_timeout=10.0,
            )
        except TelegramAPIError as e:
            log.debug("sendChatAction failed: %s", e)
            return None


class TelegramBot:
    """Read-only chart copilot state machine over Telegram updates."""

    def __init__(
        self,
        *,
        service: AgentService,
        client: TelegramClient,
        allowed_chat_ids: Iterable[str | int],
        market_data: Any | None = None,
        session: ChatSession | None = None,
        poll_timeout: int = 25,
    ):
        self.service = service
        self.client = client
        self.allowed_chat_ids = {str(x).strip() for x in allowed_chat_ids if str(x).strip()}
        if not self.allowed_chat_ids:
            raise ValueError("at least one allowed chat id required")
        self.market_data = market_data
        # Each authorized chat gets its own in-memory history; a supplied
        # session is used for the primary (sorted-first) chat.
        self._primary_chat_id = sorted(self.allowed_chat_ids)[0]
        self._primary_session = session or ChatSession(
            service.judge,
            max_turns=service.settings.chat_history_turns,
            max_message_chars=service.settings.chat_max_message_chars,
        )
        self._sessions: dict[str, ChatSession] = {self._primary_chat_id: self._primary_session}
        self.poll_timeout = max(0, int(poll_timeout))
        self._charts: dict[str, dict[str, str]] = {}
        self._langs: dict[str, str] = {}
        self._all_coins_cache: tuple[float, list[str]] | None = None
        self._offset: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- lifecycle ----------------------------------------------------------
    def start_in_background(self) -> threading.Thread:
        if self._thread is not None and self._thread.is_alive():
            return self._thread
        self._stop.clear()
        self._thread = threading.Thread(
            target=self.run_forever, name="sika-telegram", daemon=True
        )
        self._thread.start()
        return self._thread

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        log.info("telegram bot starting (authorized chats=%d)", len(self.allowed_chat_ids))
        try:
            me = self.client.get_me()
            if isinstance(me, dict):
                log.info(
                    "telegram bot connected as @%s (name=%s)",
                    me.get("username") or me.get("id") or "unknown",
                    BOT_NAME,
                )
        except Exception as e:  # noqa: BLE001 - keep polling/retrying
            log.warning("telegram getMe failed: %s", _safe_error(e))
        setter = getattr(self.client, "set_my_name", None)
        if callable(setter):
            try:
                setter(BOT_NAME)
                log.info("telegram bot display name set to %s", BOT_NAME)
            except Exception as e:  # noqa: BLE001 - cosmetic only
                log.warning("telegram setMyName failed: %s", _safe_error(e))
        backoff = 1.0
        while not self._stop.is_set():
            try:
                self.poll_once()
                backoff = 1.0
            except Exception as e:  # noqa: BLE001 - network/API failures must not crash
                log.warning("telegram poll failed: %s; retry in %.0fs", _safe_error(e), backoff)
                self._stop.wait(backoff)
                backoff = min(backoff * 2.0, 30.0)
        log.info("telegram bot stopped")

    def poll_once(self) -> int:
        updates = self.client.get_updates(offset=self._offset, timeout=self.poll_timeout)
        if not isinstance(updates, list) or not updates:
            return 0
        processed = 0
        for update in updates:
            if not isinstance(update, dict):
                continue
            try:
                update_id = int(update.get("update_id"))
            except (TypeError, ValueError):
                continue
            if self._offset is None or update_id >= self._offset:
                self._offset = update_id + 1
            try:
                self.handle_update(update)
            except Exception as e:  # noqa: BLE001 - one bad update must not kill polling
                log.warning("telegram update handling failed: %s", _safe_error(e))
            processed += 1
        return processed

    # -- update/command routing --------------------------------------------
    def handle_update(self, update: dict[str, Any]) -> bool:
        message = update.get("message")
        if not isinstance(message, dict):
            return False
        sender = message.get("from")
        if isinstance(sender, dict) and sender.get("is_bot"):
            return False
        chat = message.get("chat")
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        if chat_id is None:
            return False
        key = str(chat_id)
        if key not in self.allowed_chat_ids:
            log.info("telegram ignored message from unauthorized chat")
            return False
        voice = message.get("voice")
        audio = message.get("audio")
        if isinstance(voice, dict) and voice.get("file_id"):
            self._handle_voice(key, voice, kind="voice")
            return True
        if isinstance(audio, dict) and audio.get("file_id"):
            self._handle_voice(key, audio, kind="audio")
            return True
        text = message.get("text")
        if not isinstance(text, str) or not text.strip():
            self._send(key, "I can only read text messages. Send /help for commands.")
            return True
        self._handle_text(key, text.strip())
        return True

    @property
    def session(self) -> ChatSession:
        """Chat session for the primary authorized chat."""
        return self._primary_session

    def session_for(self, chat_id: str | int) -> ChatSession:
        key = str(chat_id)
        existing = self._sessions.get(key)
        if existing is None:
            existing = ChatSession(
                self.service.judge,
                max_turns=self.service.settings.chat_history_turns,
                max_message_chars=self.service.settings.chat_max_message_chars,
            )
            self._sessions[key] = existing
        return existing

    def chart_for(self, chat_id: str | int) -> dict[str, str]:
        key = str(chat_id)
        current = self._charts.get(key)
        if current is None:
            current = {"symbol": DEFAULT_SYMBOL, "interval": DEFAULT_INTERVAL}
            self._charts[key] = current
        return dict(current)

    def language_for(self, chat_id: str | int) -> str:
        """Reply language for a chat (defaults to English)."""
        return self._langs.get(str(chat_id), LANGUAGE_ENGLISH)

    def _handle_text(self, chat_id: str, text: str) -> None:
        limit = self.session_for(chat_id).max_message_chars
        if len(text) > limit:
            self._send(
                chat_id,
                f"Message too long ({len(text)} chars). Limit is {limit} chars.",
            )
            return
        match = _COMMAND_RE.match(text)
        if match:
            self._handle_command(chat_id, match.group(1).lower(), (match.group(2) or "").strip())
            return
        button_lang = _LANGUAGE_BUTTON_TEXTS.get(text.strip().lower())
        if button_lang is not None:
            self._set_language(chat_id, button_lang)
            return
        self._ask_sika(chat_id, text)

    def _handle_command(self, chat_id: str, cmd: str, rest: str) -> None:
        if cmd in ("start", "help"):
            self._send(chat_id, self._help_text(chat_id))
        elif cmd in ("language", "lang"):
            self._cmd_language(chat_id, rest)
        elif cmd in ("pidgin", "english"):
            self._set_language(chat_id, cmd)
        elif cmd == "chart":
            self._cmd_chart(chat_id, rest)
        elif cmd in ("tf", "timeframe"):
            self._cmd_tf(chat_id, rest)
        elif cmd == "status":
            self._cmd_status(chat_id)
        elif cmd in ("coins", "coin", "search"):
            self._cmd_coins(chat_id, rest)
        elif cmd in ("spike", "spikes", "surge", "dump", "3rdeye", "third"):
            self._cmd_spikes(chat_id, rest)
        elif cmd == "news":
            self._cmd_news(chat_id, rest)
        elif cmd == "clear":
            self.session_for(chat_id).clear()
            self._audit("telegram_clear", {})
            chart = self.chart_for(chat_id)
            self._send(
                chat_id,
                f"🧹 Telegram chat history cleared. Chart stays **{chart['symbol']}** · `{chart['interval']}`.",
            )
        elif cmd == "reset":
            self.session_for(chat_id).clear()
            self._charts[chat_id] = {"symbol": DEFAULT_SYMBOL, "interval": DEFAULT_INTERVAL}
            self._audit("telegram_reset", {})
            self._send(
                chat_id,
                f"♻️ Reset done. Chart set to **{DEFAULT_SYMBOL}** · `{DEFAULT_INTERVAL}` and history cleared.",
            )
        elif cmd in _CANNED_PROMPTS:
            self._ask_sika(chat_id, _CANNED_PROMPTS[cmd])
        else:
            self._send(chat_id, f"Unknown command `/{cmd[:32]}`. Send /help for the command list.")

    def _cmd_language(self, chat_id: str, rest: str) -> None:
        if rest:
            lang = normalize_language(rest)
            if lang is None:
                self._send(
                    chat_id,
                    "Usage: `/language [pidgin|english]` — or tap the **Pidgin** / **English** button below.",
                )
                return
            self._set_language(chat_id, lang)
            return
        current = self.language_for(chat_id)
        self._send(
            chat_id,
            f"🌍 Current language: **{_LANGUAGE_LABELS[current]}**.\n"
            "Tap **Pidgin** or **English** below, or use `/language pidgin` / `/language english`.",
        )

    def _set_language(self, chat_id: str, language: str) -> None:
        lang = normalize_language(language) or LANGUAGE_ENGLISH
        self._langs[chat_id] = lang
        self._audit("telegram_language", {"language": lang})
        chart = self.chart_for(chat_id)
        if lang == LANGUAGE_PIDGIN:
            text = (
                f"✅ Language set to **Pidgin**. I go answer you in Ghanaian trader Pidgin "
                f"from now on on **{chart['symbol']}** · `{chart['interval']}`."
            )
        else:
            text = (
                f"✅ Language set to **English**. Replies will now be in English "
                f"on **{chart['symbol']}** · `{chart['interval']}`."
            )
        self._send(chat_id, text)

    def _help_text(self, chat_id: str) -> str:
        chart = self.chart_for(chat_id)
        lang = self.language_for(chat_id)
        return (
            "**btc_lord — read-only chart copilot**\n"
            f"Active chart: **{chart['symbol']}** · `{chart['interval']}`\n"
            f"Language: **{_LANGUAGE_LABELS[lang]}** — tap **Pidgin** / **English** below or use `/language pidgin|english`\n\n"
            "Ask me naturally about the chart: RSI/MACD, SMC order blocks/FVGs/EQH, "
            "flow/positioning, fundamental news, last Judge verdict. "
            "Send a voice note and I will transcribe it and reply with text + voice.\n\n"
            "**Commands**\n"
            "`/chart SYMBOL [TF]` — switch chart (any Binance USD-M perp, e.g. `/chart HOMEUSDT 4h` or `/chart PEPE 1h`)\n"
            "`/coins [search]` — search all tradable coins\n"
            "`/spike [SYMBOL]` — 3rd Eye live pre-4h surge/dump scan (all coins)\n"
            "`/tf TF` — set timeframe\n"
            "`/language [pidgin|english]` — switch reply language (or use the buttons below)\n"
            "`/smc` — read OB / FVG / EQH-EQL structure\n"
            "`/rsi` — RSI / MACD / Bollinger / VWAP / EMA / ATR\n"
            "`/flow` — funding, OI, taker flow, long-short, depth\n"
            "`/news [SYMBOL]` — fundamental news / why a coin is moving\n"
            "`/status` — active chart and model\n"
            "`/clear` — clear Telegram chat history\n"
            "`/reset` — reset chart to BTCUSDT 4h and clear history\n\n"
            "Read-only copilot: no orders, no risk-limit changes. Not financial advice."
        )

    def all_coins(self) -> list[str]:
        """List all tradable USDT-M perpetual symbols (cached 1h)."""
        cached = self._all_coins_cache
        now = time.time()
        if cached and now - cached[0] < 3600.0:
            return cached[1]
        syms: list[str] = []
        try:
            md = self.market_data
            raw = None
            if md is not None and hasattr(md, "_cached_request"):
                raw = md._cached_request("/fapi/v1/exchangeInfo", None, 3600.0)
            else:
                client = getattr(md, "client", None) if md is not None else None
                if client is None:
                    client = getattr(getattr(self.service, "perception", None), "client", None)
                if client is not None:
                    if hasattr(client, "exchange_info"):
                        raw = client.exchange_info()
                    elif hasattr(client, "request"):
                        raw = client.request("/fapi/v1/exchangeInfo")
            if isinstance(raw, dict):
                for row in raw.get("symbols") or []:
                    if not isinstance(row, dict):
                        continue
                    if (
                        str(row.get("status") or "").upper() == "TRADING"
                        and str(row.get("contractType") or "").upper() == "PERPETUAL"
                        and str(row.get("quoteAsset") or "").upper() == "USDT"
                    ):
                        sym = str(row.get("symbol") or "").upper()
                        if _SYMBOL_RE.fullmatch(sym):
                            syms.append(sym)
        except Exception as e:  # noqa: BLE001 - directory is best-effort
            log.debug("telegram coin directory failed: %s", _safe_error(e))
        syms = sorted(set(syms))
        self._all_coins_cache = (now, syms)
        return syms

    def resolve_chart_symbol(self, raw: str | None) -> tuple[str | None, str]:
        """Resolve a coin across all Binance USDT-M perps (PEPE -> 1000PEPEUSDT)."""
        base = normalize_chart_symbol(raw)
        if base is None:
            return None, "invalid"
        syms = self.all_coins()
        if not syms:
            return base, "ok"
        if base in syms:
            return base, "ok"
        core = base[:-4]
        alt_core = core[4:] if core.startswith("1000") else ("1000" + core)
        alt = alt_core + "USDT"
        if alt in syms:
            return alt, "ok"
        # Keep the existing normalize_chart_symbol contract for symbols that are
        # not in the cached directory (newly listed coins, test fixtures, etc.).
        return base, "unverified"

    def _cmd_coins(self, chat_id: str, rest: str) -> None:
        syms = self.all_coins()
        if not syms:
            self._send(chat_id, "Coin directory is temporarily unavailable.")
            return
        q = rest.strip().upper().replace("/", "").replace(" ", "")
        if q.endswith("USDT"):
            q = q[:-4]
        matches = [s for s in syms if q in s] if q else syms
        if not matches:
            self._send(chat_id, f"No USDT-M perpetual coin matches `{q[:20]}`.")
            return
        limit = 60
        shown = [s[:-4] if s.endswith("USDT") else s for s in matches[:limit]]
        more = f"\n… +{len(matches) - limit} more" if len(matches) > limit else ""
        self._send(
            chat_id,
            f"🪙 **Coins** · {len(matches)} of {len(syms)}\n"
            + ", ".join(shown) + more
            + "\n\nUse `/chart SYMBOL TF` (e.g. `/chart HOMEUSDT 4h`) or `/spike SYMBOL`.",
        )

    def _cmd_spikes(self, chat_id: str, rest: str) -> None:
        focus = None
        if rest.strip():
            parts = rest.split()
            focus, status = self.resolve_chart_symbol(parts[0])
            if focus is None:
                if status == "not_listed":
                    self._send(chat_id, f"`{parts[0][:24]}` is not a listed Binance USD-M coin. Try `/coins {parts[0][:12]}`.")
                else:
                    self._send(chat_id, f"Invalid symbol `{parts[0][:24]}`. Example: `/spike HOMEUSDT`.")
                return
        else:
            focus = self.chart_for(chat_id)["symbol"]
        scanner = getattr(self.service, "third_eye_scan", None)
        if not callable(scanner):
            self._send(chat_id, "3rd Eye scanner is not available.")
            return
        try:
            res = scanner(symbol=focus, limit=6, market_data=self.market_data)
        except Exception as e:  # noqa: BLE001 - sanitized
            log.warning("telegram 3rd Eye failed: %s", _safe_error(e))
            self._send(chat_id, "3rd Eye is temporarily unavailable. Please try again.")
            return
        if not res or res.get("available") is False:
            self._send(chat_id, "3rd Eye is temporarily unavailable. Please try again.")
            return
        spikes = res.get("spikes") if isinstance(res.get("spikes"), list) else []
        header = (
            "👁 **3rd Eye — pre-4h surge/dump scan**\n"
            f"Scanned {res.get('scanned', 0)}/{res.get('candidates', 0)} coins on live 5m bars · {res.get('ts', '')}\n\n"
        )
        if not spikes:
            self._send(chat_id, header + "Calm — no surge or dump above thresholds right now.")
            return
        lines = []
        for s in spikes:
            arrow = "▼" if s.get("direction") == "DUMP" else "▲"
            lines.append(
                f"{arrow} **{s.get('coin')}** `{s.get('price')}` · 5m {s.get('move5m'):+.2f}% · "
                f"15m {s.get('move15m'):+.2f}% · 1h {s.get('move1h'):+.2f}% · "
                f"vol×{s.get('volRatio')}"
            )
        self._send(chat_id, header + "\n".join(lines) + "\n\nResearch context only — not a trade signal.")

    def _cmd_chart(self, chat_id: str, rest: str) -> None:
        chart = self.chart_for(chat_id)
        if not rest:
            self._send(
                chat_id,
                f"Active chart: **{chart['symbol']}** · `{chart['interval']}`\n"
                "Usage: `/chart SYMBOL [TF]` (e.g. `/chart SOLUSDT 1h`)\n"
                f"Timeframes: {_INTERVALS_TXT}",
            )
            return
        parts = rest.split()
        if len(parts) > 2:
            self._send(chat_id, "Usage: `/chart SYMBOL [TF]` (e.g. `/chart SOLUSDT 1h`)")
            return
        if len(parts) == 1 and normalize_interval(parts[0]) is not None:
            self._send(
                chat_id,
                f"`{parts[0]}` looks like a timeframe. Use `/tf {normalize_interval(parts[0])}` "
                "or `/chart SYMBOL TF` (e.g. `/chart SOLUSDT 1h`).",
            )
            return
        symbol, status = self.resolve_chart_symbol(parts[0])
        if symbol is None:
            if status == "not_listed":
                self._send(
                    chat_id,
                    f"`{parts[0][:24]}` is not a listed Binance USD-M coin. "
                    f"Try `/coins {parts[0][:12]}` to search all coins.",
                )
            else:
                self._send(chat_id, f"Invalid symbol `{parts[0][:24]}`. Example: `/chart SOLUSDT 1h`.")
            return
        interval = chart["interval"]
        if len(parts) == 2:
            parsed = normalize_interval(parts[1])
            if parsed is None:
                self._send(
                    chat_id,
                    f"Invalid timeframe `{parts[1][:12]}`. Allowed: {_INTERVALS_TXT}.",
                )
                return
            interval = parsed
        self._charts[chat_id] = {"symbol": symbol, "interval": interval}
        self._audit("telegram_chart", {"symbol": symbol, "interval": interval})
        self._send(
            chat_id,
            f"📊 Chart set to **{symbol}** · `{interval}`.\n"
            "Ask me about it, or use `/smc`, `/rsi`, `/flow`, `/news`.",
        )

    def _cmd_tf(self, chat_id: str, rest: str) -> None:
        chart = self.chart_for(chat_id)
        if not rest:
            self._send(
                chat_id,
                f"Active timeframe: `{chart['interval']}` on **{chart['symbol']}**.\n"
                f"Allowed: {_INTERVALS_TXT}. Usage: `/tf 1h`",
            )
            return
        parts = rest.split()
        parsed = normalize_interval(parts[0]) if len(parts) == 1 else None
        if parsed is None:
            self._send(
                chat_id,
                f"Invalid timeframe. Allowed: {_INTERVALS_TXT}. Usage: `/tf 1h`",
            )
            return
        chart["interval"] = parsed
        self._charts[chat_id] = chart
        self._audit("telegram_chart", {"symbol": chart["symbol"], "interval": parsed})
        self._send(chat_id, f"⏱ Timeframe set to `{parsed}` on **{chart['symbol']}**.")

    def _cmd_status(self, chat_id: str) -> None:
        chart = self.chart_for(chat_id)
        turns = sum(1 for m in self.session_for(chat_id).history() if m.get("role") == "user")
        self._send(
            chat_id,
            "**btc_lord status**\n"
            f"Chart: **{chart['symbol']}** · `{chart['interval']}`\n"
            f"Model: `{self.service.judge.model_spec}`\n"
            f"Mode: `{self.service.settings.execution_mode}` · read-only copilot\n"
            f"Telegram history: {turns} turn(s)",
        )

    def _cmd_news(self, chat_id: str, rest: str) -> None:
        parts = rest.split()
        if len(parts) > 1:
            self._send(chat_id, "Usage: `/news [SYMBOL]` (e.g. `/news SOLUSDT`)")
            return
        if not parts:
            self._ask_sika(chat_id, PROMPT_NEWS)
            return
        symbol, status = self.resolve_chart_symbol(parts[0])
        if symbol is None:
            if status == "not_listed":
                self._send(
                    chat_id,
                    f"`{parts[0][:24]}` is not a listed Binance USD-M coin. Try `/coins {parts[0][:12]}`.",
                )
            else:
                self._send(
                    chat_id,
                    f"Invalid symbol `{parts[0][:24]}`. Example: `/news SOLUSDT`",
                )
            return
        self._ask_sika(
            chat_id,
            PROMPT_NEWS.replace("chart symbol", symbol),
            symbol_override=symbol,
        )

    @staticmethod
    def _await(coro: Any) -> Any:
        if not hasattr(coro, "__await__"):
            return coro
        return asyncio.run(coro)

    def _handle_voice(self, chat_id: str, media: dict[str, Any], *, kind: str = "voice") -> None:
        voice = getattr(self.service, "voice", None)
        if voice is None or not getattr(voice, "stt_configured", False):
            self._send(chat_id, "🎙 Voice input is not configured on this bot.")
            return
        file_id = str(media.get("file_id") or "")
        if not file_id:
            self._send(chat_id, "🎙 Voice note is missing its file id.")
            return
        settings = getattr(self.service, "settings", None)
        max_bytes = int(getattr(settings, "voice_max_upload_bytes", 10_000_000) or 10_000_000)
        size = media.get("file_size")
        if isinstance(size, (int, float)) and size > max_bytes:
            self._send(chat_id, f"🎙 Voice note too large (max {max(1, round(max_bytes / 1_000_000))} MB).")
            return
        mime = str(media.get("mime_type") or ("audio/ogg" if kind == "voice" else "audio/mpeg"))
        mime = mime.split(";", 1)[0].strip().lower()
        if not mime.startswith("audio/"):
            mime = "audio/ogg" if kind == "voice" else "audio/mpeg"
        getter = getattr(self.client, "get_file", None)
        downloader = getattr(self.client, "download_file", None)
        if not callable(getter) or not callable(downloader):
            self._send(chat_id, "🎙 Voice input is not supported by this Telegram client.")
            return
        try:
            self.client.send_chat_action(chat_id, "typing")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
        try:
            file_path = getter(file_id)
            audio_bytes = downloader(file_path, max_bytes=max_bytes)
        except TelegramAPIError as e:
            if "file_too_large" in str(e):
                self._send(chat_id, f"🎙 Voice note too large (max {max(1, round(max_bytes / 1_000_000))} MB).")
            else:
                log.warning("telegram voice download failed: %s", _safe_error(e))
                self._send(chat_id, "🎙 Could not download that voice note. Please try again.")
            return
        except Exception as e:  # noqa: BLE001 - sanitized
            log.warning("telegram voice download failed: %s", _safe_error(e))
            self._send(chat_id, "🎙 Could not download that voice note. Please try again.")
            return
        if not audio_bytes:
            self._send(chat_id, "🎙 Voice note was empty.")
            return
        try:
            transcript = self._await(voice.transcribe(audio_bytes, mime))
        except VoiceError as e:
            code = str(getattr(e, "code", "stt_failed") or "stt_failed")
            hint = {
                "stt_unavailable": "🎙 Voice transcription is not configured on the server.",
                "empty_transcript": "🎙 I didn't catch that — try speaking closer to the mic.",
                "unsupported_audio_type": "🎙 That audio format is not supported.",
                "audio_too_large": f"🎙 Voice note too large (max {max(1, round(max_bytes / 1_000_000))} MB).",
                "stt_failed": "🎙 Could not transcribe that voice note. Please try again.",
            }.get(code, "🎙 Could not transcribe that voice note. Please try again.")
            self._send(chat_id, hint)
            return
        except Exception as e:  # noqa: BLE001 - sanitized
            log.warning("telegram voice transcription failed: %s", _safe_error(e))
            self._send(chat_id, "🎙 Could not transcribe that voice note. Please try again.")
            return
        text = re.sub(r"\s+", " ", str(transcript or "")).strip()
        if not text:
            self._send(chat_id, "🎙 I didn't catch that — try speaking closer to the mic.")
            return
        self._audit("telegram_voice", {"kind": kind, "chars": len(text), "mime": mime})
        if text.startswith("/"):
            self._handle_text(chat_id, text)
            return
        self._ask_sika(chat_id, text, voice_reply=True, heard=text)

    def _send_voice_reply(self, chat_id: str, reply: str) -> None:
        voice = getattr(self.service, "voice", None)
        if voice is None or not getattr(voice, "tts_configured", False):
            return
        sender = getattr(self.client, "send_voice", None)
        if not callable(sender):
            return
        base = str(reply or "").strip()
        if not base:
            return
        lang_mode = "gh_pidgin" if self.language_for(chat_id) == LANGUAGE_PIDGIN else "gh_english"
        settings = getattr(self.service, "settings", None)
        voice_name = str(getattr(settings, "voice_name", "male") or "male")
        try:
            self.client.send_chat_action(chat_id, "record_voice")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
        script, mood = base, "chill"
        try:
            script, mood = voice.script_for(
                reply, language_mode=lang_mode, level="beginner", tone="steady", fast=True
            )
        except TypeError:
            try:
                script, mood = voice.script_for(reply)
            except Exception:  # noqa: BLE001
                script, mood = base, "chill"
        except Exception:  # noqa: BLE001
            script, mood = base, "chill"
        audio = None
        try:
            synth = getattr(voice, "synthesize_personal", None)
            if callable(synth):
                audio = self._await(
                    synth(
                        reply,
                        mood,
                        language_mode=lang_mode,
                        level="beginner",
                        voice=voice_name,
                        tone="steady",
                    )
                )
            else:
                audio = self._await(voice.synthesize(str(script or base), mood))
        except Exception as e:  # noqa: BLE001 - text reply already delivered
            log.warning("telegram voice synth failed: %s", _safe_error(e))
            return
        data = bytes(getattr(audio, "data", b"") or b"")
        mime = str(getattr(audio, "mime", "audio/wav") or "audio/wav")
        if not data:
            return
        ogg = to_ogg_opus(data, mime)
        if not ogg:
            log.warning("telegram voice transcode unavailable (install ffmpeg/imageio-ffmpeg)")
            return
        duration = _wav_duration_seconds(data)
        try:
            sender(chat_id, ogg, duration=duration)
        except TypeError:
            try:
                sender(chat_id, ogg)
            except Exception as e:  # noqa: BLE001 - sanitized
                log.warning("telegram sendVoice failed: %s", _safe_error(e))
        except Exception as e:  # noqa: BLE001 - sanitized
            log.warning("telegram sendVoice failed: %s", _safe_error(e))

    def _ask_sika(
        self,
        chat_id: str,
        prompt: str,
        *,
        symbol_override: str | None = None,
        voice_reply: bool = False,
        heard: str | None = None,
    ) -> None:
        chart = self.chart_for(chat_id)
        target = symbol_override or chart["symbol"]
        try:
            self.client.send_chat_action(chat_id, "typing")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass
        try:
            out = self.service.chat(
                prompt,
                symbol=target,
                interval=chart["interval"],
                market_data=self.market_data,
                session=self.session_for(chat_id),
                channel="telegram",
                language=self.language_for(chat_id),
            )
        except ValueError:
            self._send(chat_id, "Message rejected: empty or too long.")
            return
        except Exception as e:  # noqa: BLE001 - never leak provider/URL details
            log.warning("telegram btc_lord chat failed: %s", _safe_error(e))
            self._send(chat_id, "btc_lord is temporarily unavailable. Please try again.")
            return
        reply = str(out.get("reply") or "").strip() or "No reply from btc_lord."
        header = ""
        if heard:
            header += f"🎙 **Heard:** {heard}\n\n"
        header += f"📊 **{target}** · `{chart['interval']}`\n\n"
        self._send(chat_id, header + reply)
        if voice_reply:
            self._send_voice_reply(chat_id, reply)

    def _audit(self, event: str, payload: dict[str, Any]) -> None:
        try:
            self.service.ledger.add_audit(event, payload)
        except Exception as e:  # noqa: BLE001 - audit failure should not crash chat
            log.warning("telegram audit failed: %s", _safe_error(e))

    def _deliver(
        self,
        chat_id: str,
        body: str,
        parse_mode: str | None,
        reply_markup: dict[str, Any] | None,
    ) -> Any:
        if reply_markup is not None:
            try:
                return self.client.send_message(
                    chat_id,
                    body,
                    parse_mode=parse_mode,
                    reply_markup=reply_markup,
                )
            except TypeError as e:
                # Backward compatibility for minimal test doubles without reply_markup.
                if "reply_markup" not in str(e):
                    raise
        return self.client.send_message(chat_id, body, parse_mode=parse_mode)

    def _send(
        self,
        chat_id: str,
        text: str,
        *,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        markup = reply_markup if reply_markup is not None else language_keyboard()
        for body, parse_mode in build_telegram_messages(text):
            try:
                self._deliver(chat_id, body, parse_mode, markup)
            except TelegramAPIError as e:
                if parse_mode == "HTML" and e.code == 400:
                    # Malformed/nested formatting: retry this chunk as plain text.
                    try:
                        self._deliver(
                            chat_id, _plain_from_html(body), None, markup
                        )
                        continue
                    except Exception as e2:  # noqa: BLE001
                        log.warning("telegram sendMessage failed: %s", _safe_error(e2))
                        return
                log.warning("telegram sendMessage failed: %s", _safe_error(e))
                return
            except Exception as e:  # noqa: BLE001
                log.warning("telegram sendMessage failed: %s", _safe_error(e))
                return


def build_telegram_bot(
    service: AgentService,
    settings: AppSettings | None = None,
    *,
    market_data: Any | None = None,
    client: TelegramClient | None = None,
    session: ChatSession | None = None,
    poll_timeout: int = 25,
) -> TelegramBot | None:
    """Build a bot from settings; return None when token/chat id are absent."""
    settings = settings or service.settings
    token = (
        settings.telegram_bot_token.get_secret_value()
        if settings.telegram_bot_token is not None
        else ""
    )
    allowed = parse_allowed_chat_ids(settings.telegram_chat_id)
    if not token or not allowed:
        if token or settings.telegram_chat_id:
            log.warning(
                "telegram disabled: SIKA_TELEGRAM_BOT_TOKEN and numeric SIKA_TELEGRAM_CHAT_ID are both required"
            )
        return None
    tg_client = client or TelegramClient(token)
    return TelegramBot(
        service=service,
        client=tg_client,
        allowed_chat_ids=allowed,
        market_data=market_data,
        session=session,
        poll_timeout=poll_timeout,
    )
