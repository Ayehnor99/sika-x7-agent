"""Read-only voice I/O: Gemini, Kaggle or Groq STT; Gemini, Kaggle or Modal TTS.

Audio is processed transiently (never written to disk or the ledger). Provider
errors are reduced to stable codes so keys, URLs and raw provider bodies never
reach the browser or logs. TTS is optional: if the provider is unset or fails,
the copilot still returns its normal markdown answer.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from .config import AppSettings

ALLOWED_AUDIO_TYPES: dict[str, str] = {
    "audio/webm": "question.webm",
    "audio/ogg": "question.ogg",
    "audio/wav": "question.wav",
    "audio/x-wav": "question.wav",
    "audio/mp4": "question.m4a",
    "audio/m4a": "question.m4a",
    "audio/x-m4a": "question.m4a",
    "audio/mpeg": "question.mp3",
}
GEMINI_AUDIO_TYPES: dict[str, str] = {
    "audio/webm": "audio/webm",
    "audio/ogg": "audio/ogg",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/mp4": "audio/m4a",
    "audio/m4a": "audio/m4a",
    "audio/x-m4a": "audio/m4a",
    "audio/mpeg": "audio/mpeg",
}
OPENROUTER_AUDIO_FORMATS: dict[str, str] = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/mpeg": "mp3",
}
GEMINI_DEFAULT_VOCABULARY: tuple[str, ...] = (
    "btc_lord",
    "CHoCH",
    "BOS",
    "FVG",
    "order block",
    "liquidity sweep",
    "equal highs",
    "equal lows",
    "premium",
    "discount",
    "VWAP",
    "RVOL",
    "RSI",
    "ATR",
    "EMA",
    "MACD",
    "Bollinger",
    "open interest",
    "funding",
    "take profit",
    "stop loss",
    "Bitcoin",
    "Ethereum",
    "Solana",
    "BNB",
    "XRP",
    "Dogecoin",
    "Cardano",
    "AKE",
    "Pidgin",
)
GEMINI_TTS_STYLES: dict[str, str] = {
    "hype": "energetic, confident, upbeat",
    "warn": "serious, cautious, firm",
    "chill": "calm, friendly, conversational",
}
_MOODS = ("hype", "warn", "chill")
_LANG_CODE = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$")


class VoiceError(Exception):
    """Stable, non-secret voice error code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class SpeechAudio:
    data: bytes
    mime: str


def _control_free(text: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or ""))


def _spoken_ticker(ticker: str) -> str:
    known = {
        "BTC": "Bitcoin",
        "ETH": "Ethereum",
        "SOL": "Solana",
        "BNB": "B N B",
        "XRP": "X R P",
        "DOGE": "Dogecoin",
        "ADA": "Cardano",
        "USDT": "Tether",
    }
    return known.get(ticker, ticker)


_SPEECH_MAP: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bbtc[_ ]?lord\b", re.I), "B-T-C Lord"),
    (re.compile(r"\bCHoCH\b", re.I), "choch"),
    (re.compile(r"\bBOS\b", re.I), "bos"),
    (re.compile(r"\bFVG\b", re.I), "fair value gap"),
    (re.compile(r"\bEQH\b", re.I), "equal highs"),
    (re.compile(r"\bEQL\b", re.I), "equal lows"),
    (re.compile(r"\bOB\b", re.I), "order block"),
    (re.compile(r"\bSMC\b", re.I), "S M C"),
    (re.compile(r"\bVWAP\b", re.I), "V-wap"),
    (re.compile(r"\bbenjamin\s*\$", re.I), "Benjamin S"),
    (re.compile(r"\bRVOL\b", re.I), "relative volume"),
    (re.compile(r"\bOI\b", re.I), "open interest"),
    (re.compile(r"\bRSI\b", re.I), "R S I"),
    (re.compile(r"\bATR\b", re.I), "A T R"),
    (re.compile(r"\bEMA\b", re.I), "E M A"),
    (re.compile(r"\bTP\b", re.I), "take profit"),
    (re.compile(r"\bSL\b", re.I), "stop loss"),
    (re.compile(r"\bP&L\b", re.I), "P and L"),
    (re.compile(r"\b1H\b", re.I), "one hour"),
    (re.compile(r"\b4H\b", re.I), "four hour"),
    (re.compile(r"\b1D\b", re.I), "one day"),
    (re.compile(r"\bBTC(?:USDT)?\b", re.I), "Bitcoin"),
    (re.compile(r"\bETH(?:USDT)?\b", re.I), "Ethereum"),
    (re.compile(r"\bSOL(?:USDT)?\b", re.I), "Solana"),
    (re.compile(r"\bBNB(?:USDT)?\b", re.I), "B N B"),
    (re.compile(r"\bXRP(?:USDT)?\b", re.I), "X R P"),
    (re.compile(r"\bDOGE(?:USDT)?\b", re.I), "Dogecoin"),
    (re.compile(r"\bADA(?:USDT)?\b", re.I), "Cardano"),
    (re.compile(r"\bAKE(?:USDT)?\b", re.I), "A-K-E"),
    (re.compile(r"\bUSDT\b", re.I), "Tether"),
    (re.compile(r"\bA\+(?![A-Za-z0-9])", re.I), "A plus"),
    (re.compile(r"\b([A-Z0-9]{2,20})USDT\b"), None),  # handled below
)
_GENERIC_USDT = re.compile(r"\b([A-Z0-9]{2,20})USDT\b")
_DIGIT_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
_LONG_DECIMAL = re.compile(r"(?:\$\s*)?(?<![\d.])0?\.0{2,}(\d+)(?!\d)(?!\s*%)")
VOICE_SCRIPT_MAX_CHARS = 220
VOICE_SCRIPT_MAX_SENTENCES = 3
# Personal-trader voice: keep the full answer (up to six sentences / 420 chars)
# so replies are never cut off mid-thought, while legacy defaults stay tested.
PERSONAL_VOICE_MAX_CHARS = 420
PERSONAL_VOICE_MAX_SENTENCES = 6
PERSONAL_FULL_MAX_CHARS = 8000
PERSONAL_SEGMENT_MAX_CHARS = 360
PERSONAL_SEGMENT_MAX_SENTENCES = 4


def _trader_shorthand_decimal(match: re.Match[str]) -> str:
    """Read micro-price decimals like a desk trader: 0.0006260 -> six-two-six,
    0.0005905 -> five-nine (short 2-3 digit handles, never long decimals)."""
    digits = match.group(1).rstrip("0") or "0"
    if len(digits) > 3:
        digits = digits[:2]
    return "-".join(_DIGIT_WORDS[int(d)] for d in digits)


def normalize_for_sika_voice(
    text: str, *, max_chars: int = 600, max_sentences: int = 3
) -> str:
    """Make a compact, link-free spoken script from a markdown copilot reply."""
    s = _control_free(text)
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"^\s*[-*+]\s+", " ", s, flags=re.M)
    s = re.sub(r"[*_#>|~]+", " ", s)
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()

    # Micro-price decimals are shortened before currency handling so "$0.0006260"
    # becomes "six-two-six" (never "zero point zero zero zero six two six zero").
    s = _LONG_DECIMAL.sub(_trader_shorthand_decimal, s)
    s = re.sub(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s*[kK]\b",
        lambda m: f"{m.group(1)} thousand dollars",
        s,
    )
    s = re.sub(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s*[mM]\b",
        lambda m: f"{m.group(1)} million dollars",
        s,
    )
    s = re.sub(
        r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
        lambda m: f"{m.group(1).replace(',', '')} dollars",
        s,
    )
    s = re.sub(r"([0-9]+(?:\.[0-9]+)?)\s*%", r"\1 percent", s)

    for pattern, replacement in _SPEECH_MAP:
        if replacement is None:
            s = pattern.sub(lambda m: _spoken_ticker(m.group(1)), s)
        else:
            s = pattern.sub(replacement, s)

    # Keep Ghanaian trailing "o" attached to its clause: "No rush. O!" -> "No rush o!".
    s = re.sub(r"[,!.]+\s*\bo\b", " o", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*[\u2013\u2014]+\s*", ", ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Split on real sentence endings only; keep "..." pauses inside a sentence.
    parts = [
        p.strip() for p in re.split(r"(?<=[.!?])(?<!\.\.)\s+", s) if p.strip()
    ]
    spoken = " ".join(parts[: max(1, max_sentences)]) if parts else s
    if len(spoken) > max_chars:
        spoken = spoken[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:")
    return spoken.strip()


def _split_spoken_chunks(
    text: str,
    *,
    max_chars: int = PERSONAL_SEGMENT_MAX_CHARS,
    max_sentences: int = PERSONAL_SEGMENT_MAX_SENTENCES,
) -> list[str]:
    """Split a normalized spoken script into sentence-safe TTS chunks.

    Nothing is discarded: every sentence and word of ``text`` ends up in one
    of the returned chunks, in order. Long single sentences are split at word
    boundaries so the GPU worker never truncates mid-thought.
    """
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return []
    sentences = [
        part.strip()
        for part in re.split(r"(?<=[.!?])(?<!\.\.)\s+", s)
        if part.strip()
    ] or [s]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0

    def flush() -> None:
        nonlocal cur, cur_len
        if cur:
            chunks.append(" ".join(cur))
        cur = []
        cur_len = 0

    for sent in sentences:
        if len(sent) > max_chars:
            flush()
            buf = ""
            for word in sent.split(" "):
                if buf and len(buf) + 1 + len(word) > max_chars:
                    chunks.append(buf)
                    buf = word
                else:
                    buf = f"{buf} {word}".strip()
            if buf:
                chunks.append(buf)
            continue
        add = len(sent) + (1 if cur else 0)
        if cur and (
            cur_len + add > max_chars or len(cur) >= max_sentences
        ):
            flush()
            add = len(sent)
        cur.append(sent)
        cur_len += add
    flush()
    return chunks


def _concat_wav_audio(parts: list[bytes], *, gap_ms: int = 60) -> bytes | None:
    """Concatenate PCM16 WAV segments with a short breath gap; None on mismatch."""
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    try:
        params = None
        frames: list[bytes] = []
        for raw in parts:
            if not raw or raw[:4] != b"RIFF":
                return None
            with wave.open(io.BytesIO(raw), "rb") as w:
                cur = (w.getnchannels(), w.getsampwidth(), w.getframerate())
                if params is None:
                    params = cur
                elif params != cur:
                    return None
                frames.append(w.readframes(w.getnframes()))
        assert params is not None
        ch, sw, rate = params
        gap = b"\x00" * (int(rate * gap_ms / 1000.0) * ch * sw)
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(sw)
            w.setframerate(rate)
            w.writeframes(gap.join(frames))
        return out.getvalue()
    except Exception:  # noqa: BLE001 - fall back to the first segment
        return None


def _tighten_wav_silence(
    raw: bytes,
    *,
    max_gap_s: float = 0.34,
    keep_gap_s: float = 0.16,
    threshold_db: float = -43.0,
) -> bytes:
    """Shorten long internal silences in a PCM16 WAV so speech keeps flowing.

    The Kaggle voice worker sometimes stitches sentence chunks with 0.4-0.8s
    gaps. Compressing any silent run longer than ``max_gap_s`` down to
    ``keep_gap_s`` makes playback continuous without touching speech samples.
    """
    try:
        if not raw or raw[:4] != b"RIFF":
            return raw
        with wave.open(io.BytesIO(raw), "rb") as w:
            ch = w.getnchannels()
            sw = w.getsampwidth()
            rate = w.getframerate()
            n = w.getnframes()
            raw_frames = w.readframes(n)
        if sw != 2 or ch not in (1, 2) or n == 0 or rate < 4000:
            return raw
        import numpy as np

        pcm = np.frombuffer(raw_frames, dtype="<i2")
        mono = pcm.astype(np.float32)
        if ch == 2:
            mono = mono.reshape(-1, 2).mean(axis=1)
        mono /= 32768.0
        win = max(1, int(rate * 0.01))
        nwin = len(mono) // win
        if nwin < 4:
            return raw
        frames = mono[: nwin * win].reshape(nwin, win)
        rms = np.sqrt(np.mean(frames * frames, axis=1))
        silent = 20.0 * np.log10(np.maximum(rms, 1e-7)) < threshold_db
        keep_win = max(1, int(round(keep_gap_s / 0.01)))
        max_gap_win = max_gap_s / 0.01
        cuts: list[tuple[int, int]] = []
        i = 0
        while i < nwin:
            if not silent[i]:
                i += 1
                continue
            j = i
            while j < nwin and silent[j]:
                j += 1
            if (j - i) > max_gap_win:
                a = (i + keep_win) * win
                b = j * win
                if b > a:
                    cuts.append((a, b))
            i = j
        if not cuts:
            return raw
        total = len(pcm)
        if ch == 2:
            cuts = [(a * 2, b * 2) for a, b in cuts]
        pieces: list[Any] = []
        pos = 0
        for a, b in cuts:
            a = max(pos, min(total, a))
            b = max(a, min(total, b))
            if a > pos:
                pieces.append(pcm[pos:a])
            pos = b
        if pos < total:
            pieces.append(pcm[pos:])
        if not pieces:
            return raw
        out_frames = np.concatenate(pieces).tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(ch)
            w.setsampwidth(sw)
            w.setframerate(rate)
            w.writeframes(out_frames)
        return buf.getvalue()
    except Exception:  # noqa: BLE001 - audio shaping is best-effort
        return raw


def normalize_for_personal_trader(
    text: str,
    *,
    max_chars: int = PERSONAL_VOICE_MAX_CHARS,
    max_sentences: int = PERSONAL_VOICE_MAX_SENTENCES,
) -> str:
    """Blueprint speech normalizer layered on the proven base normalizer.

    Keeps the existing tested normalizer intact while adding the clearer
    "human desk partner" mappings used by the personal-trader speech routes.
    """
    # Let the base pass keep everything first; the personal cut below is
    # sentence-safe so a reply never stops mid-thought.
    # Keep the complete text first; per-chunk caps are applied below.
    s = normalize_for_sika_voice(
        text,
        max_chars=max(2000, max_chars * 3),
        max_sentences=max(max_sentences, 6),
    )
    # Round comma prices for the ear: 45,558 -> 45.6 thousand and
    # 57,758.6 -> 57.8 thousand (never leave a dangling fractional ".6").
    def _round_comma_price(m: re.Match[str]) -> str:
        whole = int(m.group(1)) * 1000 + int(m.group(2))
        frac = float("0" + (m.group(3) or ""))
        return f"{round(whole / 1000 + frac / 1000, 1):g} thousand"

    s = re.sub(r"\b(\d{1,3}),(\d{3})(\.\d+)?\b", _round_comma_price, s)
    # Drop parenthetical statistic clutter such as "(0.46)" or "(bb_pos)".
    s = re.sub(r"\((?:[^()]*[\d%$][^()]*)\)", " ", s)
    s = re.sub(r"A plus\s*▲", "A-plus long", s)
    s = re.sub(r"A plus\s*▼", "A-plus short", s)
    s = re.sub(r"\b15m\b", "fifteen-minute", s, flags=re.IGNORECASE)
    s = re.sub(r"\b30m\b", "thirty-minute", s, flags=re.IGNORECASE)
    s = re.sub(r"\b5m\b", "five-minute", s, flags=re.IGNORECASE)
    s = re.sub(r"\b1m\b", "one-minute", s, flags=re.IGNORECASE)
    s = re.sub(r"\bchoch\b", "change of character", s, flags=re.IGNORECASE)
    s = re.sub(
        r"\bchange of character,\s*a change of character\b",
        "change of character",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"\bbos\b", "break of structure", s, flags=re.IGNORECASE)
    for _phrase in ("change of character", "break of structure", "fair value gap"):
        s = re.sub(
            rf"\b({_phrase}) \(\1,\s*",
            r"\1 (",
            s,
            flags=re.IGNORECASE,
        )
    s = re.sub(r"\bmac[\s-]?d\b", "Mac-D", s, flags=re.IGNORECASE)
    s = re.sub(r"\bE M A\b", "E-M-A", s)
    s = re.sub(r"\bR S I\b", "R-S-I", s)
    s = re.sub(r"\bA T R\b", "A-T-R", s)
    s = re.sub(r"\bB N B\b", "B-N-B", s)
    s = re.sub(r"\bX R P\b", "X-R-P", s)
    s = re.sub(r"\bChale\b", "Charley", s)
    s = re.sub(
        r"\bdon\s+(print|pump|dump|break|flip|enter|hit|touch|reach|sweep|drop)\b",
        r"just \1",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"[,!.]+\s*\bo\b", " o", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+([.,!?;:])", r"\1", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_chars:
        window = s[: max_chars + 1]
        cut = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
        if cut >= int(max_chars * 0.35):
            s = window[: cut + 1].strip()
        else:
            s = s[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:.")
            if s and s[-1] not in ".!?":
                s += "."
    return s


def mood_for_text(text: str) -> str:
    t = str(text or "").lower()
    if any(
        word in t
        for word in (
            "avoid",
            "high risk",
            "hard risk",
            "bearish",
            "trap",
            "warning",
            "caution",
            "liquidation",
        )
    ):
        return "warn"
    if any(
        word in t
        for word in ("proceed", "a+", "breakout", "bullish", "strong", "momentum")
    ):
        return "hype"
    return "chill"


def _safe_http_url(url: str, *, label: str) -> str:
    raw = str(url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise VoiceError(f"{label}_unavailable")
    if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise VoiceError(f"{label}_unavailable")
    return raw


def _gemini_failed(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    return str(payload.get("status") or "").lower() in (
        "failed",
        "cancelled",
        "incomplete",
    )


def _gemini_text(payload: Any) -> str:
    """Extract output_text from Interactions or legacy generateContent shapes."""
    if not isinstance(payload, dict):
        return ""
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct
    texts: list[str] = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step.get("type") not in (None, "model_output"):
            continue
        for content in step.get("content") or []:
            if not isinstance(content, dict) or content.get("type") != "text":
                continue
            text = content.get("text")
            if isinstance(text, str) and text.strip():
                texts.append(text)
    for output in payload.get("outputs") or []:
        if not isinstance(output, dict) or output.get("type") != "text":
            continue
        text = output.get("text")
        if isinstance(text, str) and text.strip():
            texts.append(text)
    if not texts:
        for candidate in payload.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            content = candidate.get("content")
            if not isinstance(content, dict):
                continue
            for part in content.get("parts") or []:
                if isinstance(part, dict):
                    text = part.get("text")
                    if isinstance(text, str) and text.strip():
                        texts.append(text)
    return " ".join(texts).strip()


def _gemini_audio(payload: Any) -> tuple[bytes, str] | None:
    """Extract the first audio block from Interactions or generateContent JSON."""
    if not isinstance(payload, dict):
        return None
    blocks: list[dict[str, Any]] = []
    for step in payload.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if step.get("type") not in (None, "model_output"):
            continue
        for content in step.get("content") or []:
            if isinstance(content, dict) and content.get("type") == "audio":
                blocks.append(content)
    for output in payload.get("outputs") or []:
        if isinstance(output, dict) and output.get("type") == "audio":
            blocks.append(output)
    output_audio = payload.get("output_audio")
    if isinstance(output_audio, dict):
        blocks.append(output_audio)
    if not blocks:
        for candidate in payload.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            content = candidate.get("content")
            if not isinstance(content, dict):
                continue
            for part in content.get("parts") or []:
                if not isinstance(part, dict):
                    continue
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict):
                    blocks.append(
                        {
                            "data": inline.get("data"),
                            "mime_type": inline.get("mimeType")
                            or inline.get("mime_type"),
                        }
                    )
    for block in blocks:
        raw = block.get("data")
        if not isinstance(raw, str) or not raw:
            continue
        try:
            data = base64.b64decode(raw)
        except Exception:  # noqa: BLE001 - malformed provider audio is ignored
            continue
        if not data:
            continue
        mime = str(
            block.get("mime_type") or block.get("mimeType") or "audio/wav"
        ).lower()
        if not mime.startswith("audio/"):
            mime = "audio/wav"
        return data, mime
    return None


def _looks_like_repetition_loop(text: str) -> bool:
    """Detect Whisper-style hallucination loops such as repeated "Hello everyone."."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if len(t) < 60:
        return False
    parts = [
        p.strip().lower()
        for p in re.split(r"(?<=[.!?])\s+", t)
        if p.strip()
    ]
    if len(parts) >= 5:
        uniq = set(parts)
        if len(uniq) <= max(2, len(parts) // 5) and len(parts) >= 4 * max(1, len(uniq)):
            return True
    words = re.findall(r"[a-z0-9']+", t.lower())
    if len(words) >= 12:
        for n in (1, 2, 3, 4, 5, 6):
            if len(words) < n * 4:
                continue
            counts: dict[tuple[str, ...], int] = {}
            for i in range(len(words) - n + 1):
                gram = tuple(words[i : i + n])
                counts[gram] = counts.get(gram, 0) + 1
            if any(
                count >= 6 and count * n >= len(words) * 0.35
                for count in counts.values()
            ):
                return True
    return False


class VoiceService:
    """Async provider adapters with injectable httpx client for offline tests."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        client: httpx.AsyncClient | None = None,
        script_writer: Callable[[str], Any] | None = None,
    ):
        self.settings = settings
        self._client = client
        self._script_writer = script_writer
        self._speech_url: str | None = self._load_runtime_speech_url()
        # httpx logs every request URL at INFO; keep voice provider URLs out of logs.
        logging.getLogger("httpx").setLevel(logging.WARNING)

    def _load_runtime_speech_url(self) -> str | None:
        path = self.settings.speech_runtime_file
        if not path:
            return None
        try:
            data = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
            url = str(data.get("speech_url") or "").strip()
            return _safe_http_url(url, label="speech") if url else None
        except Exception:  # noqa: BLE001 - bad runtime file falls back to env
            return None

    @property
    def speech_url(self) -> str | None:
        return self._speech_url or self.settings.kaggle_speech_url

    def set_speech_url(self, url: str | None) -> str | None:
        """Update the Kaggle/Vast/Modal speech base URL at runtime."""
        clean = str(url or "").strip().rstrip("/")
        if not clean:
            self._speech_url = None
        else:
            parsed = urlparse(clean)
            if parsed.scheme != "https":
                raise VoiceError("speech_url_https_required")
            if parsed.username or parsed.password or not parsed.hostname:
                raise VoiceError("speech_url_invalid")
            self._speech_url = _safe_http_url(clean, label="speech")
        path = self.settings.speech_runtime_file
        if path:
            try:
                target = Path(path).expanduser()
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    json.dumps({"speech_url": self._speech_url or ""}),
                    encoding="utf-8",
                )
                target.chmod(0o600)
            except OSError:
                pass
        return self.speech_url

    # -- personal-trader reference voices (local sika_speech folder) --------
    def _refs_dir(self) -> Path:
        return Path(self.settings.sika_speech_dir).expanduser() / "refs"

    def voice_catalog(self) -> list[dict[str, Any]]:
        refs = self._refs_dir()
        found: dict[str, set[str]] = {}
        if refs.is_dir():
            for lang, prefix in (("gh_english", "english"), ("gh_pidgin", "pidgin")):
                for p in refs.glob(f"{prefix}_*.wav"):
                    stem = p.stem[len(prefix) + 1 :]
                    if stem:
                        found.setdefault(stem, set()).add(lang)
        labels = {"male": "Male", "male_alt": "Male · Alt", "female": "Female", "female_alt": "Female · Alt"}
        out = []
        for voice in sorted(found, key=lambda v: (v != "male", v)):
            langs = sorted(found[voice])
            out.append(
                {
                    "id": voice,
                    "label": labels.get(voice, voice.replace("_", " ").title()),
                    "languages": langs,
                }
            )
        if not out:
            out = [
                {
                    "id": "male",
                    "label": "Male",
                    "languages": ["gh_english", "gh_pidgin"],
                }
            ]
        return out

    def voice_ref_path(self, language_mode: str, voice: str) -> Path | None:
        refs = self._refs_dir()
        if not refs.is_dir():
            return None
        lang = "pidgin" if "pidgin" in str(language_mode or "").lower() else "english"
        wanted = re.sub(r"[^a-z0-9_]", "", str(voice or "male").lower()) or "male"
        for name in (
            f"{lang}_{wanted}.wav",
            f"{lang}_male.wav",
            f"{lang}_male_alt.wav",
            "english_male.wav",
        ):
            candidate = refs / name
            if candidate.is_file():
                return candidate
        return None

    def _ref_payload(self, language_mode: str, voice: str) -> dict[str, Any]:
        ref = self.voice_ref_path(language_mode, voice)
        if ref is None:
            return {}
        try:
            raw = ref.read_bytes()
        except OSError:
            return {}
        if not raw or len(raw) > 2_500_000:
            return {}
        return {
            "audio_prompt_name": ref.name,
            "audio_prompt_b64": base64.b64encode(raw).decode("ascii"),
        }

    @property
    def stt_provider(self) -> str | None:
        """Selected STT provider: OpenRouter Chirp 3, Gemini, Groq or Kaggle."""
        pref = self.settings.voice_stt_provider
        if pref == "off":
            return None
        if pref == "openrouter":
            return "openrouter" if self.settings.openrouter_api_key else None
        if pref == "gemini":
            return "gemini" if self.settings.gemini_api_key else None
        if pref == "groq":
            return "groq" if self.settings.groq_api_key else None
        if pref == "kaggle":
            return "kaggle" if self.speech_url else None
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.openrouter_api_key:
            return "openrouter"
        if self.settings.groq_api_key:
            return "groq"
        if self.speech_url:
            return "kaggle"
        return None

    @property
    def tts_provider(self) -> str | None:
        """Selected TTS provider: Gemini, else Modal, else Kaggle."""
        pref = self.settings.voice_tts_provider
        if pref == "off":
            return None
        if pref == "gemini":
            return "gemini" if self.settings.gemini_api_key else None
        if pref == "modal":
            return (
                "modal"
                if self.settings.tts_url and self.settings.tts_key
                else None
            )
        if pref == "kaggle":
            return "kaggle" if self.speech_url else None
        if self.settings.gemini_api_key:
            return "gemini"
        if self.settings.tts_url and self.settings.tts_key:
            return "modal"
        if self.speech_url:
            return "kaggle"
        return None

    @property
    def stt_configured(self) -> bool:
        return self.stt_provider is not None

    @property
    def tts_configured(self) -> bool:
        return self.tts_provider is not None

    @property
    def stt_model(self) -> str | None:
        provider = self.stt_provider
        if provider == "gemini":
            return self.settings.gemini_stt_model
        if provider == "openrouter":
            return self.settings.openrouter_stt_model
        if provider == "groq":
            return self.settings.groq_stt_model
        if provider == "kaggle":
            return "kaggle-whisper-large-v3-turbo"
        return None

    @property
    def tts_model(self) -> str | None:
        provider = self.tts_provider
        if provider == "gemini":
            return self.settings.gemini_tts_model
        if provider == "modal":
            return "modal-chatterbox"
        if provider == "kaggle":
            return "kaggle-sema-sauti-v1"
        return None

    @property
    def tts_voice(self) -> str | None:
        if self.tts_provider == "gemini":
            return self.settings.gemini_tts_voice
        return None

    async def _post(
        self,
        url: str,
        *,
        timeout: float,
        headers: dict[str, str] | None = None,
        data: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        json: dict[str, Any] | None = None,
    ) -> httpx.Response:
        own = self._client is None
        client = self._client or httpx.AsyncClient(
            timeout=httpx.Timeout(timeout), follow_redirects=False
        )
        try:
            return await client.post(
                url,
                headers=headers,
                data=data,
                files=files,
                json=json,
                timeout=timeout,
            )
        finally:
            if own:
                await client.aclose()

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        provider = self.stt_provider
        if provider is None:
            raise VoiceError("stt_unavailable")
        ctype = str(content_type or "").split(";", 1)[0].strip().lower()
        if ctype not in ALLOWED_AUDIO_TYPES:
            raise VoiceError("unsupported_audio_type")
        if not audio:
            raise VoiceError("empty_audio")
        if len(audio) > self.settings.voice_max_upload_bytes:
            raise VoiceError("audio_too_large")
        if provider == "openrouter":
            text = await self._transcribe_openrouter(audio, ctype)
        elif provider == "gemini":
            text = await self._transcribe_gemini(audio, ctype)
        elif provider == "kaggle":
            text = await self._transcribe_kaggle(audio)
        else:
            text = await self._transcribe_groq(audio, ctype)
        if _looks_like_repetition_loop(text):
            raise VoiceError("empty_transcript")
        return text

    async def _transcribe_openrouter(self, audio: bytes, ctype: str) -> str:
        """Google Chirp 3 speech-to-text through OpenRouter's STT endpoint."""
        key = self.settings.openrouter_api_key
        assert key is not None
        fmt = OPENROUTER_AUDIO_FORMATS.get(ctype)
        if not fmt:
            raise VoiceError("unsupported_audio_type")
        url = _safe_http_url(
            f"{self.settings.openrouter_api_base.rstrip('/')}/audio/transcriptions",
            label="stt",
        )
        payload = {
            "model": self.settings.openrouter_stt_model,
            "input_audio": {
                "data": base64.b64encode(audio).decode("ascii"),
                "format": fmt,
            },
        }
        try:
            response = await self._post(
                url,
                timeout=self.settings.voice_stt_timeout_s,
                headers={
                    "Authorization": f"Bearer {key.get_secret_value()}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
        except VoiceError:
            raise
        except Exception as e:  # noqa: BLE001 - never leak provider details
            raise VoiceError("stt_failed") from e
        if response.status_code != 200:
            raise VoiceError("stt_failed")
        try:
            data = response.json()
            text = str(data.get("text") or "") if isinstance(data, dict) else ""
        except Exception as e:  # noqa: BLE001
            raise VoiceError("stt_failed") from e
        text = re.sub(r"\s+", " ", _control_free(text)).strip()
        if not text:
            raise VoiceError("empty_transcript")
        limit = min(max(64, self.settings.chat_max_message_chars), 2000)
        return text[:limit]

    async def _transcribe_gemini(self, audio: bytes, ctype: str) -> str:
        key = self.settings.gemini_api_key
        assert key is not None
        url = _safe_http_url(
            f"{self.settings.gemini_api_base.rstrip('/')}/interactions",
            label="stt",
        )
        payload: dict[str, Any] = {
            "model": self.settings.gemini_stt_model,
            "input": [
                {
                    "type": "audio",
                    "data": base64.b64encode(audio).decode("ascii"),
                    "mime_type": GEMINI_AUDIO_TYPES.get(ctype, "audio/webm"),
                }
            ],
        }
        config: dict[str, Any] = {}
        codes = [
            code
            for code in self.settings.gemini_stt_language_codes
            if _LANG_CODE.fullmatch(str(code).strip())
        ]
        if codes:
            config["language_codes"] = codes
        vocabulary = [
            str(term).strip()[:100]
            for term in (
                self.settings.gemini_stt_vocabulary or GEMINI_DEFAULT_VOCABULARY
            )
            if str(term).strip()
        ][:1000]
        if vocabulary:
            config["custom_vocabulary"] = vocabulary
        if config:
            payload["generation_config"] = {"transcription_config": config}
        try:
            response = await self._post(
                url,
                timeout=self.settings.voice_stt_timeout_s,
                headers={
                    "x-goog-api-key": key.get_secret_value(),
                    "Api-Revision": "2026-05-20",
                },
                json=payload,
            )
        except VoiceError:
            raise
        except Exception as e:  # noqa: BLE001 - never leak provider details
            raise VoiceError("stt_failed") from e
        if response.status_code != 200:
            raise VoiceError("stt_failed")
        try:
            data = response.json()
        except Exception as e:  # noqa: BLE001
            raise VoiceError("stt_failed") from e
        if _gemini_failed(data):
            raise VoiceError("stt_failed")
        text = _control_free(_gemini_text(data))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            raise VoiceError("empty_transcript")
        limit = min(max(64, self.settings.chat_max_message_chars), 2000)
        return text[:limit]

    async def _transcribe_kaggle(self, audio: bytes) -> str:
        base = self.speech_url
        if not base:
            raise VoiceError("stt_unavailable")
        url = _safe_http_url(f"{base.rstrip('/')}/listen", label="stt")
        headers = {"Content-Type": "application/json"}
        if self.settings.kaggle_speech_key is not None:
            headers["X-Sika-Voice-Key"] = (
                self.settings.kaggle_speech_key.get_secret_value()
            )
        try:
            response = await self._post(
                url,
                timeout=self.settings.voice_stt_timeout_s,
                headers=headers,
                json={"audio_b64": base64.b64encode(audio).decode("ascii")},
            )
        except VoiceError:
            raise
        except Exception as e:  # noqa: BLE001 - never leak provider details
            raise VoiceError("stt_failed") from e
        if response.status_code != 200:
            raise VoiceError("stt_failed")
        try:
            payload = response.json()
            text = str(payload.get("text") or "")
        except Exception as e:  # noqa: BLE001 - malformed provider JSON
            raise VoiceError("stt_failed") from e
        text = re.sub(r"\s+", " ", _control_free(text)).strip()
        if not text:
            raise VoiceError("empty_transcript")
        limit = min(max(64, self.settings.chat_max_message_chars), 2000)
        return text[:limit]

    async def _transcribe_groq(self, audio: bytes, ctype: str) -> str:
        key = self.settings.groq_api_key
        assert key is not None
        filename = ALLOWED_AUDIO_TYPES[ctype]
        url = _safe_http_url(self.settings.groq_stt_url, label="stt")
        try:
            response = await self._post(
                url,
                timeout=self.settings.voice_stt_timeout_s,
                headers={"Authorization": f"Bearer {key.get_secret_value()}"},
                data={
                    "model": self.settings.groq_stt_model,
                    "response_format": "json",
                },
                files={"file": (filename, audio, ctype)},
            )
        except VoiceError:
            raise
        except Exception as e:  # noqa: BLE001 - never leak provider details
            raise VoiceError("stt_failed") from e
        if response.status_code != 200:
            raise VoiceError("stt_failed")
        try:
            payload = response.json()
            text = str(payload.get("text") or "")
        except Exception as e:  # noqa: BLE001
            raise VoiceError("stt_failed") from e
        text = _control_free(text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            raise VoiceError("empty_transcript")
        limit = min(max(64, self.settings.chat_max_message_chars), 2000)
        return text[:limit]

    async def synthesize(self, script: str, mood: str) -> SpeechAudio | None:
        provider = self.tts_provider
        if provider is None:
            return None
        spoken = normalize_for_sika_voice(
            script,
            max_chars=VOICE_SCRIPT_MAX_CHARS,
            max_sentences=VOICE_SCRIPT_MAX_SENTENCES,
        )
        if not spoken:
            return None
        try:
            if provider == "gemini":
                return await self._synthesize_gemini(spoken, mood)
            if provider == "kaggle":
                return await self._synthesize_kaggle(spoken, mood)
            return await self._synthesize_modal(spoken, mood)
        except Exception:  # noqa: BLE001 - TTS is optional; text still succeeds
            return None

    async def _synthesize_gemini(self, spoken: str, mood: str, *, style_override: str | None = None) -> SpeechAudio | None:
        key = self.settings.gemini_api_key
        assert key is not None
        url = _safe_http_url(
            f"{self.settings.gemini_api_base.rstrip('/')}/interactions",
            label="tts",
        )
        safe_mood = mood if mood in _MOODS else "chill"
        style = style_override or self.settings.gemini_tts_style or GEMINI_TTS_STYLES[safe_mood]
        payload = {
            "model": self.settings.gemini_tts_model,
            "input": [
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": spoken,
                            "annotations": [
                                {"type": "speech_metadata", "style": style}
                            ],
                        }
                    ],
                }
            ],
            "response_format": {"type": "audio", "mime_type": "audio/wav"},
            "generation_config": {
                "speech_config": [{"voice": self.settings.gemini_tts_voice}]
            },
        }
        response = await self._post(
            url,
            timeout=self.settings.voice_tts_timeout_s,
            headers={
                "x-goog-api-key": key.get_secret_value(),
                "Accept": "application/json",
            },
            json=payload,
        )
        if response.status_code != 200:
            return None
        try:
            data = response.json()
        except Exception:  # noqa: BLE001 - malformed provider JSON is ignored
            return None
        if _gemini_failed(data):
            return None
        audio = _gemini_audio(data)
        if audio is None:
            return None
        raw, mime = audio
        if len(raw) > self.settings.voice_max_tts_bytes:
            return None
        return SpeechAudio(data=raw, mime=mime)

    async def _synthesize_kaggle(self, spoken: str, mood: str) -> SpeechAudio | None:
        base = self.speech_url
        if not base:
            return None
        url = _safe_http_url(f"{base.rstrip('/')}/speak", label="tts")
        headers = {"Content-Type": "application/json", "Accept": "audio/*"}
        if self.settings.kaggle_speech_key is not None:
            headers["X-Sika-Voice-Key"] = (
                self.settings.kaggle_speech_key.get_secret_value()
            )
        response = await self._post(
            url,
            timeout=self.settings.voice_tts_timeout_s,
            headers=headers,
            json={"text": spoken, "mood": mood if mood in _MOODS else "chill"},
        )
        if response.status_code != 200:
            return None
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        body = response.content
        if not mime.startswith("audio/") or not body:
            return None
        if len(body) > self.settings.voice_max_tts_bytes:
            return None
        return SpeechAudio(data=body, mime=mime)

    async def _synthesize_modal(self, spoken: str, mood: str) -> SpeechAudio | None:
        url = _safe_http_url(str(self.settings.tts_url), label="tts")
        headers = {"Content-Type": "application/json", "Accept": "audio/*"}
        if self.settings.tts_key is not None:
            headers["X-Sika-Voice-Key"] = self.settings.tts_key.get_secret_value()
        response = await self._post(
            url,
            timeout=self.settings.voice_tts_timeout_s,
            headers=headers,
            json={
                "text": spoken,
                "mood": mood if mood in _MOODS else "chill",
            },
        )
        if response.status_code != 200:
            return None
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        body = response.content
        if not mime.startswith("audio/") or not body:
            return None
        if len(body) > self.settings.voice_max_tts_bytes:
            return None
        return SpeechAudio(data=body, mime=mime)

    async def synthesize_personal(
        self,
        script: str,
        mood: str,
        *,
        language_mode: str = "gh_english",
        level: str = "beginner",
        voice: str = "male",
        tone: str = "steady",
    ) -> SpeechAudio | None:
        """Personal-trader TTS: full reply, reference voice, language/depth/tone.

        The full normalized text is split into sentence-safe chunks and
        synthesized sequentially, so long replies are read completely instead
        of being cut at a fixed character limit.
        """
        provider = self.tts_provider
        if provider is None:
            return None
        spoken = normalize_for_personal_trader(
            script,
            max_chars=PERSONAL_FULL_MAX_CHARS,
            max_sentences=400,
        )
        if not spoken:
            return None
        lang = "gh_pidgin" if "pidgin" in str(language_mode).lower() else "gh_english"
        safe_tone = str(tone or "steady").lower()
        if safe_tone not in ("steady", "focused", "caution"):
            safe_tone = "steady"
        safe_voice = str(voice or "male")
        if provider == "gemini":
            style = (
                "warm, clear Ghanaian-accented English co-trader"
                if lang == "gh_english"
                else "relaxed, grounded Ghanaian Pidgin co-trader"
            )
            if safe_tone == "caution":
                style += ", calm and serious"
            elif safe_tone == "focused":
                style += ", attentive and precise"
            try:
                return await self._synthesize_gemini(
                    spoken, mood, style_override=style
                )
            except Exception:  # noqa: BLE001 - TTS is optional
                return None
        segments = _split_spoken_chunks(spoken)
        if not segments:
            return None
        try:
            outs: list[SpeechAudio] = []
            for seg in segments:
                out: SpeechAudio | None
                if provider == "kaggle":
                    out = await self._synthesize_kaggle_personal(
                        seg,
                        mood,
                        language_mode=lang,
                        voice=safe_voice,
                        tone=safe_tone,
                        level=level,
                    )
                    if out is None:
                        out = await self._synthesize_kaggle(seg, mood)
                else:
                    out = await self._synthesize_modal_personal(
                        seg,
                        mood,
                        language_mode=lang,
                        voice=safe_voice,
                        tone=safe_tone,
                        level=level,
                    )
                    if out is None:
                        out = await self._synthesize_modal(seg, mood)
                if out is None:
                    break
                outs.append(out)
            if not outs:
                return None
            if len(outs) == 1:
                return outs[0]
            if all(
                o.mime in ("audio/wav", "audio/x-wav", "audio/wave") for o in outs
            ):
                merged = _concat_wav_audio([o.data for o in outs])
                if merged is not None:
                    return SpeechAudio(data=merged, mime="audio/wav")
            return outs[0]
        except Exception:  # noqa: BLE001 - TTS is optional; text still succeeds
            return None

    async def _synthesize_kaggle_personal(
        self,
        spoken: str,
        mood: str,
        *,
        language_mode: str,
        voice: str,
        tone: str,
        level: str,
    ) -> SpeechAudio | None:
        base = self.speech_url
        if not base:
            return None
        url = _safe_http_url(f"{base.rstrip('/')}/speak", label="tts")
        headers = {"Content-Type": "application/json", "Accept": "audio/*"}
        if self.settings.kaggle_speech_key is not None:
            headers["X-Sika-Voice-Key"] = (
                self.settings.kaggle_speech_key.get_secret_value()
            )
        payload: dict[str, Any] = {
            "text": spoken,
            "mood": mood if mood in _MOODS else "chill",
            "language_mode": language_mode,
            "level": level,
            "voice": str(voice or "male"),
            "tone": tone,
        }
        payload.update(self._ref_payload(language_mode, str(voice or "male")))
        response = await self._post(
            url,
            timeout=self.settings.voice_tts_timeout_s,
            headers=headers,
            json=payload,
        )
        if response.status_code != 200:
            return None
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        body = response.content
        if not mime.startswith("audio/") or not body:
            return None
        if len(body) > self.settings.voice_max_tts_bytes:
            return None
        if mime in ("audio/wav", "audio/x-wav", "audio/wave"):
            body = _tighten_wav_silence(body)
        return SpeechAudio(data=body, mime=mime)

    async def _synthesize_modal_personal(
        self,
        spoken: str,
        mood: str,
        *,
        language_mode: str,
        voice: str,
        tone: str,
        level: str,
    ) -> SpeechAudio | None:
        url = _safe_http_url(str(self.settings.tts_url), label="tts")
        headers = {"Content-Type": "application/json", "Accept": "audio/*"}
        if self.settings.tts_key is not None:
            headers["X-Sika-Voice-Key"] = self.settings.tts_key.get_secret_value()
        payload: dict[str, Any] = {
            "text": spoken,
            "mood": mood if mood in _MOODS else "chill",
            "language_mode": language_mode,
            "level": level,
            "voice": str(voice or "male"),
            "tone": tone,
        }
        payload.update(self._ref_payload(language_mode, str(voice or "male")))
        response = await self._post(
            url,
            timeout=self.settings.voice_tts_timeout_s,
            headers=headers,
            json=payload,
        )
        if response.status_code != 200:
            return None
        mime = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        body = response.content
        if not mime.startswith("audio/") or not body:
            return None
        if len(body) > self.settings.voice_max_tts_bytes:
            return None
        if mime in ("audio/wav", "audio/x-wav", "audio/wave"):
            body = _tighten_wav_silence(body)
        return SpeechAudio(data=body, mime=mime)

    async def warm(self) -> bool:
        """Best-effort cold-start/reachability ping. Gemini needs no warm-up."""
        provider = self.tts_provider
        if provider is None:
            return False
        if provider == "gemini":
            return True
        try:
            if provider == "kaggle":
                base = self.speech_url
                if not base:
                    return False
                url = _safe_http_url(f"{base.rstrip('/')}/speak", label="tts")
                headers = {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                }
                if self.settings.kaggle_speech_key is not None:
                    headers["X-Sika-Voice-Key"] = (
                        self.settings.kaggle_speech_key.get_secret_value()
                    )
            else:
                url = _safe_http_url(str(self.settings.tts_url), label="tts")
                headers = {
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "X-Sika-Voice-Key": self.settings.tts_key.get_secret_value(),  # type: ignore[union-attr]
                }
            response = await self._post(
                url,
                timeout=self.settings.voice_warm_timeout_s,
                headers=headers,
                json={"text": "", "mood": "chill", "warmup": True},
            )
        except Exception:  # noqa: BLE001 - warm-up is optional
            return False
        return response.status_code in (200, 204)

    def script_for(
        self,
        reply: str,
        *,
        language_mode: str | None = None,
        level: str | None = None,
        tone: str | None = None,
        fast: bool = False,
    ) -> tuple[str, str]:
        """Prefer an LLM spoken script; fall back to a deterministic summary.

        Passing language_mode/level/tone opts into the personal-trader normalizer
        and forwards the controls to the LLM script writer when it supports them.
        ``fast=True`` skips the second LLM round-trip and derives the spoken
        script directly from the already-persona-tuned screen reply.
        """
        personal = language_mode is not None or level is not None or tone is not None
        norm = normalize_for_personal_trader if personal else normalize_for_sika_voice
        cap_chars = PERSONAL_VOICE_MAX_CHARS if personal else VOICE_SCRIPT_MAX_CHARS
        cap_sents = PERSONAL_VOICE_MAX_SENTENCES if personal else VOICE_SCRIPT_MAX_SENTENCES
        if not fast and self.settings.voice_script_mode == "llm" and callable(self._script_writer):
            try:
                try:
                    out = self._script_writer(
                        reply,
                        language_mode=language_mode or "gh_english",
                        level=level or "beginner",
                        tone=tone or "steady",
                    )
                except TypeError:
                    out = self._script_writer(reply)
                raw_script = getattr(out, "script", out)
                script = norm(
                    str(raw_script),
                    max_chars=cap_chars,
                    max_sentences=cap_sents,
                )
                mood = str(getattr(out, "mood", "")).lower()
                if tone in ("caution", "warn"):
                    mood = "warn"
                elif tone == "focused" and mood not in _MOODS:
                    mood = "hype"
                if script and mood in _MOODS:
                    return script, mood
            except Exception:  # noqa: BLE001 - voice script is best-effort
                pass
        return (
            norm(
                reply,
                max_chars=cap_chars,
                max_sentences=cap_sents,
            ),
            mood_for_text(reply),
        )
