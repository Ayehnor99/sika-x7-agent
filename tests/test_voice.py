"""Offline tests for the read-only voice loop (STT, TTS adapter, API, UI)."""
from __future__ import annotations

import asyncio
import base64
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from pydantic_ai.models.test import TestModel

from sika_x7_agent.api.app import create_app
from sika_x7_agent.config import AppSettings
from sika_x7_agent.contracts import VoiceScript
from sika_x7_agent.judge.agent import VOICE_INSTRUCTIONS, Judge
from sika_x7_agent.voice import (
    GEMINI_DEFAULT_VOCABULARY,
    VOICE_SCRIPT_MAX_CHARS,
    VOICE_SCRIPT_MAX_SENTENCES,
    SpeechAudio,
    VoiceError,
    VoiceService,
    mood_for_text,
    normalize_for_sika_voice,
)
from tests.test_api import API_KEY, VERDICT, auth_headers, build_service
from tests.ui_source import ui_source_text


def _settings(**overrides: object) -> AppSettings:
    base: dict[str, object] = {
        "db_path": ":memory:",
        "judge_model": "test",
        "gemini_api_key": None,
        "groq_api_key": SecretStr("gsk-test"),
        "tts_url": "https://tts.example/speak",
        "tts_key": SecretStr("shared-secret"),
        "voice_script_mode": "heuristic",
    }
    base.update(overrides)
    return AppSettings(**base)


def _gemini_settings(**overrides: object) -> AppSettings:
    base: dict[str, object] = {
        "db_path": ":memory:",
        "judge_model": "test",
        "gemini_api_key": SecretStr("gemini-test-key"),
        "gemini_api_base": "https://gemini.example/v1beta",
        "voice_script_mode": "heuristic",
    }
    base.update(overrides)
    return AppSettings(**base)


def _kaggle_settings(**overrides: object) -> AppSettings:
    base: dict[str, object] = {
        "db_path": ":memory:",
        "judge_model": "test",
        "kaggle_speech_url": "https://kaggle.example",
        "kaggle_speech_key": SecretStr("kaggle-secret"),
        "voice_stt_provider": "kaggle",
        "voice_tts_provider": "kaggle",
        "voice_script_mode": "heuristic",
    }
    base.update(overrides)
    return AppSettings(**base)


class FakeVoice:
    stt_configured = True
    tts_configured = True
    stt_model = "gemini-transcribe-1"
    tts_model = "gemini-3.8-flash-lite-tts"
    tts_voice = "Kore"

    @property
    def stt_provider(self) -> str | None:
        return "gemini" if self.stt_configured else None

    @property
    def tts_provider(self) -> str | None:
        return "gemini" if self.tts_configured else None

    def __init__(self, *, transcript: str = "Chale how BTC dey?", audio: bytes | None = b"RIFFfake"):
        self.transcript = transcript
        self.audio = audio
        self.transcribe_calls: list[tuple[bytes, str]] = []
        self.synth_calls: list[tuple[str, str]] = []
        self.warm_calls = 0
        self.error: VoiceError | None = None

    async def transcribe(self, audio: bytes, content_type: str) -> str:
        self.transcribe_calls.append((audio, content_type))
        if self.error is not None:
            raise self.error
        return self.transcript

    async def synthesize(self, script: str, mood: str) -> SpeechAudio | None:
        self.synth_calls.append((script, mood))
        if self.audio is None:
            return None
        return SpeechAudio(data=self.audio, mime="audio/wav")

    async def warm(self) -> bool:
        self.warm_calls += 1
        return True

    def script_for(self, reply: str) -> tuple[str, str]:
        return "Chale, Bitcoin dey strong for four hour.", "hype"


def test_speech_normalizer_and_mood():
    raw = (
        "## Read\n**CHoCH** dey near $1.2k; RSI 62% and 4H VWAP. "
        "[Source](https://example.com/x) 😀 `BOS` TP/SL P&L."
    )
    out = normalize_for_sika_voice(raw)
    assert "https://" not in out
    assert "**" not in out and "`" not in out
    assert "choch" in out
    assert "bos" in out
    assert "1.2 thousand dollars" in out
    assert "62 percent" in out
    assert "four hour" in out
    assert "V-wap" in out
    assert "take profit" in out and "stop loss" in out
    assert "P and L" in out
    assert "😀" not in out
    assert len(normalize_for_sika_voice("word " * 400)) <= 600
    assert normalize_for_sika_voice("BTCUSDT and SOL dey") == "Bitcoin and Solana dey"
    assert mood_for_text("Avoid this trap, high risk") == "warn"
    assert mood_for_text("Clean A+ breakout momentum") == "hype"
    assert mood_for_text("Price is ranging") == "chill"


def test_speech_normalizer_street_rules_and_shorthand():
    out = normalize_for_sika_voice(
        "AKEUSDT 0.0006260 top; VWAP 0.0005905. Benjamin$ say make we wait. "
        "No rush. O!",
        max_chars=VOICE_SCRIPT_MAX_CHARS,
        max_sentences=3,
    )
    assert "A-K-E six-two-six top" in out
    assert "V-wap five-nine" in out
    assert "Benjamin S" in out
    assert normalize_for_sika_voice("No rush. O!") == "No rush o!"
    assert normalize_for_sika_voice("A+ setup", max_sentences=3) == "A plus setup"
    assert "No rush o!" in out
    assert "No rush. O!" not in out
    assert "zero point" not in out

    # Ellipsis stays inside one sentence; only real sentence endings split.
    ellipsis = (
        "Chale... make we wait for V-wap reclaim. You dey see that choch? "
        "Make we set alert."
    )
    assert normalize_for_sika_voice(ellipsis, max_sentences=1) == (
        "Chale... make we wait for V-wap reclaim."
    )
    assert normalize_for_sika_voice(
        ellipsis,
        max_chars=VOICE_SCRIPT_MAX_CHARS,
        max_sentences=VOICE_SCRIPT_MAX_SENTENCES,
    ) == (
        "Chale... make we wait for V-wap reclaim. You dey see that choch? "
        "Make we set alert."
    )


def test_voice_instructions_are_co_trader_street_rules():
    assert "co-trader" in VOICE_INSTRUCTIONS
    assert "make we" in VOICE_INSTRUCTIONS
    assert "Nigerian Pidgin" in VOICE_INSTRUCTIONS
    assert "wahala" in VOICE_INSTRUCTIONS and "abeg" in VOICE_INSTRUCTIONS
    assert "0.0006260" in VOICE_INSTRUCTIONS and "six-two-six top" in VOICE_INSTRUCTIONS
    assert "0.0005905" in VOICE_INSTRUCTIONS and "five-nine V-wap" in VOICE_INSTRUCTIONS
    assert "trailing 'o'" in VOICE_INSTRUCTIONS.lower()
    assert "'...'" in VOICE_INSTRUCTIONS
    assert "180 characters" in VOICE_INSTRUCTIONS


def test_script_for_compacts_street_lines_and_keeps_ellipsis():
    svc = VoiceService(_settings(voice_script_mode="llm"))
    svc._script_writer = lambda reply: SimpleNamespace(
        script=(
            "Chale... if we long here dem go sweep us o. You dey see that choch? "
            "Make we wait small. Extra fourth sentence should drop."
        ),
        mood="chill",
    )
    script, mood = svc.script_for("reply")
    assert script == (
        "Chale... if we long here dem go sweep us o. You dey see that choch? "
        "Make we wait small."
    )
    assert len(script) <= VOICE_SCRIPT_MAX_CHARS
    assert mood == "chill"


def test_transcribe_success_and_validation():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "  Chale,   how BTC dey?\n"})

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_settings(), client=client)
        assert await svc.transcribe(b"audio-bytes", "audio/webm;codecs=opus") == (
            "Chale, how BTC dey?"
        )
        await client.aclose()

    asyncio.run(run())
    assert seen["url"] == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert seen["auth"] == "Bearer gsk-test"
    body = seen["body"]
    assert isinstance(body, bytes)
    assert b"whisper-large-v3-turbo" in body
    assert b"question.webm" in body
    assert b"audio-bytes" in body

    async def rejects() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(
            _settings(voice_max_upload_bytes=1024, groq_api_key=None), client=client
        )
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"x", "audio/webm")
        assert e.value.code == "stt_unavailable"
        svc = VoiceService(_settings(voice_max_upload_bytes=1024), client=client)
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"x", "text/plain")
        assert e.value.code == "unsupported_audio_type"
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"x" * 1025, "audio/webm")
        assert e.value.code == "audio_too_large"
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"", "audio/webm")
        assert e.value.code == "empty_audio"
        await client.aclose()

    asyncio.run(rejects())


def test_transcribe_provider_and_empty_errors_are_non_secret():
    def bad_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "upstream secret detail"})

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"text": "   "})

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(bad_status))
        svc = VoiceService(_settings(), client=client)
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "stt_failed"
        assert "secret" not in str(e.value)
        await client.aclose()
        client = httpx.AsyncClient(transport=httpx.MockTransport(empty))
        svc = VoiceService(_settings(), client=client)
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "empty_transcript"
        await client.aclose()

    asyncio.run(run())


def test_gemini_transcribe_request_and_response():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["revision"] = request.headers.get("api-revision")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "  Chale,  how BTC dey?\n"}],
                    }
                ],
            },
        )

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(
            _gemini_settings(
                gemini_stt_vocabulary=("CHoCH", "AKE"),
                gemini_stt_language_codes=("en-GB", "bad code"),
            ),
            client=client,
        )
        assert await svc.transcribe(b"audio-bytes", "audio/webm;codecs=opus") == (
            "Chale, how BTC dey?"
        )
        await client.aclose()

    asyncio.run(run())
    assert seen["url"] == "https://gemini.example/v1beta/interactions"
    assert seen["key"] == "gemini-test-key"
    assert seen["revision"] == "2026-05-20"
    payload = seen["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "gemini-transcribe-1"
    audio = payload["input"][0]
    assert audio["type"] == "audio"
    assert audio["mime_type"] == "audio/webm"
    assert base64.b64decode(audio["data"]) == b"audio-bytes"
    assert payload["generation_config"]["transcription_config"] == {
        "language_codes": ["en-GB"],
        "custom_vocabulary": ["CHoCH", "AKE"],
    }


def test_gemini_transcribe_default_vocab_and_error_mapping():
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        if len(seen) == 1:
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "outputs": [{"type": "text", "text": "hello sika"}],
                },
            )
        if len(seen) == 2:
            return httpx.Response(200, json={"status": "completed", "steps": []})
        if len(seen) == 3:
            return httpx.Response(200, json={"status": "failed"})
        return httpx.Response(500, json={"error": "upstream secret detail"})

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_gemini_settings(), client=client)
        assert await svc.transcribe(b"abc", "audio/mp4") == "hello sika"
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "empty_transcript"
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "stt_failed"
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "stt_failed"
        assert "secret" not in str(e.value)
        await client.aclose()

    asyncio.run(run())
    first = seen[0]
    assert first["input"][0]["mime_type"] == "audio/m4a"
    vocab = first["generation_config"]["transcription_config"]["custom_vocabulary"]
    assert "CHoCH" in vocab and "AKE" in vocab
    assert "CHoCH" in GEMINI_DEFAULT_VOCABULARY


def test_synthesize_and_warm_with_injected_client():
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen.append(
            {
                "url": str(request.url),
                "key": request.headers.get("x-sika-voice-key"),
                "payload": payload,
            }
        )
        if payload.get("warmup"):
            return httpx.Response(204)
        return httpx.Response(
            200, content=b"RIFFwav", headers={"content-type": "audio/wav"}
        )

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_settings(), client=client)
        out = await svc.synthesize("**Chale** BTC dey $2k", "hype")
        assert out == SpeechAudio(data=b"RIFFwav", mime="audio/wav")
        assert await svc.warm() is True
        await client.aclose()

        off = VoiceService(_settings(tts_key=None), client=client)
        assert await off.synthesize("hello", "chill") is None
        assert await off.warm() is False
        await client.aclose()

    asyncio.run(run())
    assert seen[0]["url"] == "https://tts.example/speak"
    assert seen[0]["key"] == "shared-secret"
    payload = seen[0]["payload"]
    assert isinstance(payload, dict)
    assert payload["mood"] == "hype"
    assert "Chale Bitcoin dey 2 thousand dollars" in payload["text"]
    assert seen[1]["payload"] == {"text": "", "mood": "chill", "warmup": True}


def test_gemini_synthesize_request_and_audio():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("x-goog-api-key")
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "audio",
                                "mime_type": "audio/wav",
                                "data": base64.b64encode(b"RIFFgemini").decode(),
                            }
                        ],
                    }
                ],
            },
        )

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_gemini_settings(), client=client)
        out = await svc.synthesize("**Chale** BTC dey $2k", "hype")
        assert out == SpeechAudio(data=b"RIFFgemini", mime="audio/wav")
        assert await svc.warm() is True
        await client.aclose()

    asyncio.run(run())
    assert seen["url"] == "https://gemini.example/v1beta/interactions"
    assert seen["key"] == "gemini-test-key"
    payload = seen["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "gemini-3.8-flash-lite-tts"
    content = payload["input"][0]["content"][0]
    assert content["text"] == "Chale Bitcoin dey 2 thousand dollars"
    assert content["annotations"] == [
        {"type": "speech_metadata", "style": "energetic, confident, upbeat"}
    ]
    assert payload["response_format"] == {"type": "audio", "mime_type": "audio/wav"}
    assert payload["generation_config"]["speech_config"] == [{"voice": "Kore"}]


def test_gemini_synthesize_custom_style_fallback_shape_and_failures():
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "outputs": [
                    {
                        "type": "audio",
                        "mime_type": "audio/wav",
                        "data": base64.b64encode(b"RIFFout").decode(),
                    }
                ]
            },
        )

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(
            _gemini_settings(
                gemini_tts_voice="Puck",
                gemini_tts_style="calm and clear",
            ),
            client=client,
        )
        assert await svc.synthesize("hello", "warn") == SpeechAudio(
            data=b"RIFFout", mime="audio/wav"
        )
        await client.aclose()

    asyncio.run(run())
    payload = seen[0]
    content = payload["input"][0]["content"][0]
    assert content["annotations"] == [
        {"type": "speech_metadata", "style": "calm and clear"}
    ]
    assert payload["generation_config"]["speech_config"] == [{"voice": "Puck"}]

    def bad_type(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops", headers={"content-type": "text/plain"})

    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    def failed_status(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "failed"})

    def too_large(request: httpx.Request) -> httpx.Response:
        raw = base64.b64encode(b"x" * 2000).decode()
        return httpx.Response(
            200,
            json={"steps": [{"type": "model_output", "content": [{"type": "audio", "data": raw}]}]},
        )

    def bad_audio(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"steps": [{"type": "model_output", "content": [{"type": "audio", "data": "%%%"}]}]},
        )

    async def failures() -> None:
        for transport in (
            httpx.MockTransport(bad_type),
            httpx.MockTransport(bad_json),
            httpx.MockTransport(failed_status),
            httpx.MockTransport(too_large),
            httpx.MockTransport(bad_audio),
        ):
            client = httpx.AsyncClient(transport=transport)
            svc = VoiceService(
                _gemini_settings(voice_max_tts_bytes=1024), client=client
            )
            assert await svc.synthesize("hello", "chill") is None
            await client.aclose()

    asyncio.run(failures())


def test_synthesize_failures_are_silent():
    def bad_type(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops", headers={"content-type": "text/plain"})

    def too_big(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"x")

    async def run() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(bad_type))
        svc = VoiceService(_settings(), client=client)
        assert await svc.synthesize("hello", "chill") is None
        await client.aclose()
        client = httpx.AsyncClient(transport=httpx.MockTransport(too_big))
        svc = VoiceService(_settings(), client=client)
        assert await svc.synthesize("hello", "chill") is None
        await client.aclose()

    asyncio.run(run())


def test_provider_selection_prefers_gemini_and_honours_overrides():
    both = AppSettings(
        db_path=":memory:",
        judge_model="test",
        gemini_api_key=SecretStr("gemini-test-key"),
        groq_api_key=SecretStr("gsk-test"),
        tts_url="https://tts.example/speak",
        tts_key=SecretStr("shared-secret"),
    )
    svc = VoiceService(both)
    assert svc.stt_provider == "gemini"
    assert svc.tts_provider == "gemini"
    assert svc.stt_model == "gemini-transcribe-1"
    assert svc.tts_model == "gemini-3.8-flash-lite-tts"
    assert svc.tts_voice == "Kore"

    overridden = AppSettings(
        db_path=":memory:",
        judge_model="test",
        gemini_api_key=SecretStr("gemini-test-key"),
        groq_api_key=SecretStr("gsk-test"),
        tts_url="https://tts.example/speak",
        tts_key=SecretStr("shared-secret"),
        voice_stt_provider="groq",
        voice_tts_provider="modal",
    )
    svc = VoiceService(overridden)
    assert svc.stt_provider == "groq"
    assert svc.tts_provider == "modal"
    assert svc.stt_model == "whisper-large-v3-turbo"
    assert svc.tts_model == "modal-chatterbox"
    assert svc.tts_voice is None

    off = AppSettings(
        db_path=":memory:",
        judge_model="test",
        gemini_api_key=SecretStr("gemini-test-key"),
        voice_stt_provider="off",
        voice_tts_provider="off",
    )
    svc = VoiceService(off)
    assert not svc.stt_configured and not svc.tts_configured
    assert svc.stt_provider is None and svc.tts_provider is None
    assert svc.stt_model is None and svc.tts_model is None and svc.tts_voice is None

    explicit_missing = AppSettings(
        db_path=":memory:",
        judge_model="test",
        groq_api_key=SecretStr("gsk-test"),
        voice_stt_provider="gemini",
    )
    svc = VoiceService(explicit_missing)
    assert svc.stt_provider is None
    assert not svc.stt_configured


def test_script_for_prefers_llm_then_falls_back():
    svc = VoiceService(_settings(voice_script_mode="llm"))
    svc._script_writer = lambda reply: SimpleNamespace(
        script="**Chale** BTC dey strong for 4H", mood="hype"
    )
    script, mood = svc.script_for("BTC is strong")
    assert script == "Chale Bitcoin dey strong for four hour"
    assert mood == "hype"

    svc._script_writer = lambda reply: (_ for _ in ()).throw(RuntimeError("down"))
    script, mood = svc.script_for("Avoid this high risk trap")
    assert script == "Avoid this high risk trap"
    assert mood == "warn"

    svc._script_writer = lambda reply: SimpleNamespace(script="ok", mood="angry")
    script, mood = svc.script_for("Price is ranging")
    assert script == "Price is ranging" and mood == "chill"

    heuristic = VoiceService(_settings(voice_script_mode="heuristic"))
    heuristic._script_writer = lambda reply: SimpleNamespace(script="unused", mood="hype")
    assert heuristic.script_for("hello")[0] == "hello"


def test_judge_voice_script_is_typed():
    judge = Judge(
        model_spec="test",
        model_override=TestModel(custom_output_args=VERDICT, call_tools=[]),
        chat_model_override=TestModel(custom_output_text="reply", call_tools=[]),
        voice_model_override=TestModel(
            custom_output_args={"script": "Chale, BTC dey chop.", "mood": "chill"},
            call_tools=[],
        ),
    )
    out = judge.voice_script("BTC is chopping.")
    assert isinstance(out, VoiceScript)
    assert out.script == "Chale, BTC dey chop."
    assert out.mood == "chill"


def test_voice_config_from_env(monkeypatch):
    monkeypatch.setenv("SIKA_ENV_FILE", "/nonexistent/sika-env")
    for key in (
        "SIKA_GEMINI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_STUDIO_API_KEY",
        "SIKA_GROQ_API_KEY",
        "SIKA_TTS_URL",
        "SIKA_TTS_KEY",
        "SIKA_VOICE_STT_PROVIDER",
        "SIKA_VOICE_TTS_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "gsk-env")
    monkeypatch.setenv("MODAL_TTS_URL", "https://tts.example/speak")
    monkeypatch.setenv("TTS_SHARED_SECRET", "env-secret")
    monkeypatch.setenv("SIKA_VOICE_SCRIPT_MODE", "HEURISTIC")
    monkeypatch.setenv("SIKA_VOICE_STT_PROVIDER", "groq")
    monkeypatch.setenv("SIKA_VOICE_TTS_PROVIDER", "modal")
    s = AppSettings.from_env()
    assert s.gemini_api_key is None
    assert s.groq_api_key is not None and s.groq_api_key.get_secret_value() == "gsk-env"
    assert s.tts_url == "https://tts.example/speak"
    assert s.tts_key is not None and s.tts_key.get_secret_value() == "env-secret"
    assert s.voice_script_mode == "heuristic"
    assert s.voice_stt_provider == "groq"
    assert s.voice_tts_provider == "modal"
    assert s.gemini_stt_model == "gemini-transcribe-1"
    assert s.gemini_tts_model == "gemini-3.8-flash-lite-tts"


def test_gemini_config_from_env(monkeypatch):
    monkeypatch.setenv("SIKA_ENV_FILE", "/nonexistent/sika-env")
    for key in (
        "SIKA_GEMINI_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_STUDIO_API_KEY",
        "SIKA_GROQ_API_KEY",
        "GROQ_API_KEY",
        "SIKA_TTS_URL",
        "MODAL_TTS_URL",
        "SIKA_TTS_KEY",
        "TTS_SHARED_SECRET",
        "SIKA_VOICE_STT_PROVIDER",
        "SIKA_VOICE_TTS_PROVIDER",
        "SIKA_GEMINI_STT_MODEL",
        "SIKA_GEMINI_TTS_MODEL",
        "SIKA_GEMINI_TTS_VOICE",
        "SIKA_GEMINI_TTS_STYLE",
        "SIKA_GEMINI_STT_LANGUAGE_CODES",
        "SIKA_GEMINI_STT_VOCABULARY",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-env")
    monkeypatch.setenv("SIKA_GEMINI_STT_MODEL", "gemini-transcribe-custom")
    monkeypatch.setenv("SIKA_GEMINI_TTS_MODEL", "gemini-custom-tts")
    monkeypatch.setenv("SIKA_GEMINI_TTS_VOICE", "Puck")
    monkeypatch.setenv("SIKA_GEMINI_TTS_STYLE", "calm and clear")
    monkeypatch.setenv("SIKA_GEMINI_STT_LANGUAGE_CODES", "en-GB, en-IN")
    monkeypatch.setenv("SIKA_GEMINI_STT_VOCABULARY", "CHoCH, AKE , BOS")
    monkeypatch.setenv("SIKA_VOICE_STT_PROVIDER", "gemini")
    monkeypatch.setenv("SIKA_VOICE_TTS_PROVIDER", "gemini")
    s = AppSettings.from_env()
    assert s.gemini_api_key is not None
    assert s.gemini_api_key.get_secret_value() == "gemini-env"
    assert s.gemini_stt_model == "gemini-transcribe-custom"
    assert s.gemini_tts_model == "gemini-custom-tts"
    assert s.gemini_tts_voice == "Puck"
    assert s.gemini_tts_style == "calm and clear"
    assert s.gemini_stt_language_codes == ("en-GB", "en-IN")
    assert s.gemini_stt_vocabulary == ("CHoCH", "AKE", "BOS")
    assert s.voice_stt_provider == "gemini"
    assert s.voice_tts_provider == "gemini"

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "google-env")
    assert AppSettings.from_env().gemini_api_key is not None
    assert AppSettings.from_env().gemini_api_key.get_secret_value() == "google-env"


def test_voice_api_route_success_and_metadata_only_audit():
    svc = build_service()
    fake = FakeVoice()
    svc.voice = fake  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.get("/api/voice/status").status_code == 401
        assert c.post("/api/voice/chat", content=b"x").status_code == 401
        assert c.post("/api/voice/warm").status_code == 401
        status = c.get("/api/voice/status", headers=auth_headers())
        assert status.status_code == 200
        assert status.json() == {
            "stt_configured": True,
            "tts_configured": True,
            "stt_provider": "gemini",
            "tts_provider": "gemini",
            "stt_model": "gemini-transcribe-1",
            "tts_model": "gemini-3.8-flash-lite-tts",
            "tts_voice": "Kore",
            "max_upload_bytes": 10_000_000,
            "max_tts_bytes": 5_000_000,
        }
        assert c.post("/api/voice/warm", headers=auth_headers()).json() == {
            "warmed": True
        }
        assert fake.warm_calls == 1
        r = c.post(
            "/api/voice/chat?symbol=SOLUSDT&interval=4h",
            content=b"voice-bytes",
            headers={**auth_headers(), "Content-Type": "audio/webm;codecs=opus"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["transcript"] == "Chale how BTC dey?"
        assert body["reply"] == "SIKA chat reply."
        assert body["model"] == "test"
        assert body["symbol"] == "SOLUSDT"
        assert body["chart_symbol"] == "SOLUSDT"
        assert body["context_bytes"] < 4096
        assert body["voice"]["script"] == "Chale, Bitcoin dey strong for four hour."
        assert body["voice"]["mood"] == "hype"
        assert body["voice"]["mime"] == "audio/wav"
        assert base64.b64decode(body["voice"]["audio_b64"]) == b"RIFFfake"
        assert fake.transcribe_calls == [
            (b"voice-bytes", "audio/webm;codecs=opus")
        ]
        assert fake.synth_calls == [("Chale, Bitcoin dey strong for four hour.", "hype")]
        audit = svc.ledger.list_audit(10)
        voice_rows = [x for x in audit if x["event"] == "voice_chat"]
        assert len(voice_rows) == 1
        payload = json.loads(voice_rows[0]["payload_json"])
        assert payload["transcript_chars"] == len("Chale how BTC dey?")
        assert payload["stt_provider"] == "gemini"
        assert payload["tts_provider"] == "gemini"
        assert payload["stt_model"] == "gemini-transcribe-1"
        assert payload["tts_model"] == "gemini-3.8-flash-lite-tts"
        assert payload["tts_voice"] == "Kore"
        assert "Chale how BTC dey?" not in voice_rows[0]["payload_json"]
        assert "voice-bytes" not in voice_rows[0]["payload_json"]
        assert c.get("/api/positions", headers=auth_headers()).json()["open"] == []

        # Text history is shared, and voice notes are not written to disk.
        hist = c.get("/api/chat/history", headers=auth_headers()).json()
        assert hist["messages"][0]["text"] == "Chale how BTC dey?"


def test_voice_api_no_tts_and_error_mapping():
    svc = build_service()
    fake = FakeVoice(audio=None)
    fake.tts_configured = False
    svc.voice = fake  # type: ignore[assignment]
    svc.settings = svc.settings.model_copy(update={"voice_max_upload_bytes": 8})
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        r = c.post(
            "/api/voice/chat",
            content=b"voice",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["voice"]["audio_b64"] is None
        assert body["voice"]["mime"] is None
        assert body["reply"] == "SIKA chat reply."

        assert c.post(
            "/api/voice/chat?interval=bogus",
            content=b"voice",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        ).status_code == 422
        assert c.post(
            "/api/voice/chat",
            content=b"x" * 9,
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        ).status_code == 413
        assert c.post(
            "/api/voice/chat",
            content=b"",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        ).status_code == 422
        assert c.post("/api/voice/chat?symbol=bad!",
                      content=b"x",
                      headers={**auth_headers(), "Content-Type": "audio/webm"}).status_code == 422

        fake.error = VoiceError("stt_unavailable")
        r = c.post(
            "/api/voice/chat",
            content=b"voice",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        )
        assert r.status_code == 503 and r.json()["detail"] == "stt_unavailable"
        assert "gsk" not in r.text and "OPENROUTER" not in r.text
        failed = [
            json.loads(x["payload_json"])
            for x in svc.ledger.list_audit(20)
            if x["event"] == "voice_failed"
        ]
        assert failed[-1]["stage"] == "stt"
        assert failed[-1]["provider"] == "gemini"
        fake.error = VoiceError("empty_transcript")
        r = c.post(
            "/api/voice/chat",
            content=b"voice",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        )
        assert r.status_code == 422 and r.json()["detail"] == "empty_transcript"


def test_tts_api_success_metadata_only_audit_and_no_chat_history():
    svc = build_service()
    fake = FakeVoice()
    svc.voice = fake  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        assert c.post("/api/tts", json={"text": "hello"}).status_code == 401
        r = c.post(
            "/api/tts",
            json={"text": "  **BTC** dey strong.\n"},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body == {
            "voice": {
                "script": "Chale, Bitcoin dey strong for four hour.",
                "mood": "hype",
                "mime": "audio/wav",
                "audio_b64": base64.b64encode(b"RIFFfake").decode(),
            },
            "tts_provider": "gemini",
            "tts_model": "gemini-3.8-flash-lite-tts",
            "tts_voice": "Kore",
        }
        assert fake.synth_calls == [
            ("Chale, Bitcoin dey strong for four hour.", "hype")
        ]
        rows = [x for x in svc.ledger.list_audit(10) if x["event"] == "voice_tts"]
        assert len(rows) == 1
        payload = json.loads(rows[0]["payload_json"])
        assert payload == {
            "tts_provider": "gemini",
            "tts_model": "gemini-3.8-flash-lite-tts",
            "tts_voice": "Kore",
            "input_chars": len("**BTC** dey strong."),
            "script_chars": len("Chale, Bitcoin dey strong for four hour."),
            "mood": "hype",
            "tts_bytes": len(b"RIFFfake"),
        }
        assert "BTC" not in rows[0]["payload_json"]
        assert "RIFFfake" not in rows[0]["payload_json"]
        assert c.get("/api/chat/history", headers=auth_headers()).json()["messages"] == []
        assert c.get("/api/positions", headers=auth_headers()).json()["open"] == []


def test_tts_api_validation_and_error_mapping():
    svc = build_service()
    fake = FakeVoice()
    svc.voice = fake  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)

    def latest_failure() -> dict:
        return next(
            json.loads(x["payload_json"])
            for x in svc.ledger.list_audit(50)
            if x["event"] == "voice_failed"
        )

    with TestClient(app) as c:
        for payload in (
            {"text": ""},
            {"text": "   "},
            {"text": "x" * 4001},
            {"text": "ok", "extra": 1},
        ):
            assert (
                c.post("/api/tts", json=payload, headers=auth_headers()).status_code
                == 422
            )

        fake.tts_configured = False
        r = c.post("/api/tts", json={"text": "hello"}, headers=auth_headers())
        assert r.status_code == 503 and r.json()["detail"] == "tts_unavailable"
        failed = latest_failure()
        assert failed["stage"] == "tts"
        assert failed["code"] == "tts_unavailable"
        assert "hello" not in json.dumps(failed)

        fake.tts_configured = True
        fake.audio = None
        r = c.post("/api/tts", json={"text": "hello"}, headers=auth_headers())
        assert r.status_code == 502 and r.json()["detail"] == "tts_failed"
        failed = latest_failure()
        assert failed["stage"] == "tts"
        assert failed["code"] == "tts_failed"
        assert "hello" not in json.dumps(failed)

        fake.audio = b"RIFFfake"
        fake.script_for = lambda reply: ("   ", "chill")  # type: ignore[method-assign]
        r = c.post("/api/tts", json={"text": "***"}, headers=auth_headers())
        assert r.status_code == 422 and r.json()["detail"] == "empty_tts_text"
        failed = latest_failure()
        assert failed["stage"] == "tts"
        assert failed["code"] == "empty_tts_text"


def test_tts_rate_limit_is_separate_from_voice_chat():
    svc = build_service()
    svc.voice = FakeVoice()  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        statuses = [
            c.post(
                "/api/tts", json={"text": "hello"}, headers=auth_headers()
            ).status_code
            for _ in range(7)
        ]
        assert statuses == [200] * 6 + [429]
        r = c.post("/api/tts", json={"text": "hello"}, headers=auth_headers())
        assert r.status_code == 429 and r.json()["detail"] == "tts_rate_limited"
        r = c.post(
            "/api/voice/chat",
            content=b"voice",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        )
        assert r.status_code == 200, r.text


def test_voice_rate_limit():
    svc = build_service()
    svc.voice = FakeVoice()  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        statuses = []
        for _ in range(7):
            r = c.post(
                "/api/voice/chat",
                content=b"voice",
                headers={**auth_headers(), "Content-Type": "audio/webm"},
            )
            statuses.append(r.status_code)
        assert statuses[:6] == [200] * 6
        assert statuses[6] == 429
        assert r.json()["detail"] == "voice_rate_limited"


def test_voice_ui_and_modal_scaffold_static_checks():
    html = ui_source_text()
    assert 'id="sikaChatMic"' in html
    assert "navigator.mediaDevices.getUserMedia" in html
    assert "/api/voice/chat" in html
    assert "apiPost('/tts'" in html
    assert "fetchSpokenReply" in html
    assert "authHeaders" in html  # apiFetch attaches the session header
    assert "audio/webm" in html and "audio/mp4" in html
    assert "VOICE_CANCEL" in html
    assert "API_KEY" not in html and "GEMINI" not in html
    source = (Path(__file__).resolve().parent.parent / "modal_sika_voice.py").read_text(
        encoding="utf-8"
    )
    compile(source, "modal_sika_voice.py", "exec")
    assert "compare_digest" in source
    assert "X-Sika-Voice-Key" in source
    assert "min_containers=0" in source
    assert "warmup" in source and "scaledown_window" in source


def test_voice_ui_escapes_and_does_not_trust_browser_chart_context():
    html = ui_source_text()
    # Voice sends only symbol/interval from the server-validated UI state.
    assert "chart_context" not in html
    assert "/api/sika/voice-chat" not in html
    assert "X-Sika-" not in html
    assert "GROQ_API_KEY" not in html
    assert "GEMINI_API_KEY" not in html
    assert "not configured on the server" in html


def test_kaggle_transcribe_payload_validation_and_errors():
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            {
                "url": str(request.url),
                "key": request.headers.get("x-sika-voice-key"),
                "payload": json.loads(request.content),
            }
        )
        return httpx.Response(200, json={"text": "  Chale,   how BTC dey?\n"})

    async def success() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_kaggle_settings(), client=client)
        out = await svc.transcribe(b"audio-bytes", "audio/webm;codecs=opus")
        assert out == "Chale, how BTC dey?"
        await client.aclose()

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_kaggle_settings(kaggle_speech_key=None), client=client)
        assert await svc.transcribe(b"raw", "audio/wav") == "Chale, how BTC dey?"
        await client.aclose()

    asyncio.run(success())
    assert seen[0]["url"] == "https://kaggle.example/listen"
    assert seen[0]["key"] == "kaggle-secret"
    payload = seen[0]["payload"]
    assert isinstance(payload, dict)
    assert base64.b64decode(payload["audio_b64"]) == b"audio-bytes"
    assert seen[1]["key"] is None
    assert base64.b64decode(seen[1]["payload"]["audio_b64"]) == b"raw"

    responses = iter(
        [
            httpx.Response(200, json={"text": "   "}),
            httpx.Response(500, text="upstream secret detail"),
            httpx.Response(200, content=b"not-json"),
            httpx.Response(200, json=["not", "a", "dict"]),
        ]
    )

    def broken(request: httpx.Request) -> httpx.Response:
        return next(responses)

    async def errors() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(broken))
        svc = VoiceService(_kaggle_settings(), client=client)
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "empty_transcript"
        for _ in range(3):
            with pytest.raises(VoiceError) as e:
                await svc.transcribe(b"abc", "audio/webm")
            assert e.value.code == "stt_failed"
            assert "secret" not in str(e.value)
        await client.aclose()

    asyncio.run(errors())

    async def network_and_unsafe_url() -> None:
        def offline(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=request)

        client = httpx.AsyncClient(transport=httpx.MockTransport(offline))
        svc = VoiceService(_kaggle_settings(), client=client)
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "stt_failed"
        await client.aclose()

        calls = 0

        def unsafe(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={"text": "never"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(unsafe))
        svc = VoiceService(
            _kaggle_settings(kaggle_speech_url="http://kaggle.example"), client=client
        )
        with pytest.raises(VoiceError) as e:
            await svc.transcribe(b"abc", "audio/webm")
        assert e.value.code == "stt_unavailable"
        assert calls == 0
        await client.aclose()

    asyncio.run(network_and_unsafe_url())


def test_kaggle_synthesize_warm_and_safe_failures():
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen.append(
            {
                "url": str(request.url),
                "key": request.headers.get("x-sika-voice-key"),
                "payload": payload,
            }
        )
        if payload.get("warmup"):
            return httpx.Response(204)
        return httpx.Response(
            200, content=b"RIFFkaggle", headers={"content-type": "audio/wav"}
        )

    async def success() -> None:
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_kaggle_settings(), client=client)
        out = await svc.synthesize("**Chale** BTC dey $2k", "hype")
        assert out == SpeechAudio(data=b"RIFFkaggle", mime="audio/wav")
        assert await svc.warm() is True
        await client.aclose()

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(_kaggle_settings(kaggle_speech_key=None), client=client)
        assert await svc.synthesize("hello", "chill") == SpeechAudio(
            data=b"RIFFkaggle", mime="audio/wav"
        )
        await client.aclose()

    asyncio.run(success())
    assert seen[0]["url"] == "https://kaggle.example/speak"
    assert seen[0]["key"] == "kaggle-secret"
    assert seen[0]["payload"] == {
        "text": "Chale Bitcoin dey 2 thousand dollars",
        "mood": "hype",
    }
    assert seen[1]["payload"] == {"text": "", "mood": "chill", "warmup": True}
    assert seen[2]["key"] is None

    def bad_response(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, content=b"upstream secret detail")

    def wrong_type(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"oops", headers={"content-type": "text/plain"})

    def empty(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"", headers={"content-type": "audio/wav"})

    def too_large(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"x" * 2000, headers={"content-type": "audio/wav"}
        )

    async def failures() -> None:
        for transport in (
            httpx.MockTransport(bad_response),
            httpx.MockTransport(wrong_type),
            httpx.MockTransport(empty),
            httpx.MockTransport(too_large),
        ):
            client = httpx.AsyncClient(transport=transport)
            svc = VoiceService(
                _kaggle_settings(voice_max_tts_bytes=1024), client=client
            )
            assert await svc.synthesize("hello", "chill") is None
            await client.aclose()

        client = httpx.AsyncClient(transport=httpx.MockTransport(bad_response))
        svc = VoiceService(_kaggle_settings(), client=client)
        assert await svc.warm() is False
        await client.aclose()

        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(
            _kaggle_settings(kaggle_speech_url="http://kaggle.example"), client=client
        )
        assert await svc.synthesize("hello", "chill") is None
        assert await svc.warm() is False
        await client.aclose()

    asyncio.run(failures())


def test_kaggle_provider_selection_and_config_from_env(monkeypatch):
    kaggle_only = AppSettings(
        db_path=":memory:",
        judge_model="test",
        kaggle_speech_url="  https://kaggle.example/  ",
    )
    assert kaggle_only.kaggle_speech_url == "https://kaggle.example"
    logging.getLogger("httpx").setLevel(logging.INFO)
    svc = VoiceService(kaggle_only)
    assert svc.stt_provider == "kaggle"
    assert svc.tts_provider == "kaggle"
    assert svc.stt_model == "kaggle-whisper-large-v3-turbo"
    assert svc.tts_model == "kaggle-sema-sauti-v1"
    assert svc.tts_voice is None
    assert logging.getLogger("httpx").level == logging.WARNING

    explicit_missing = AppSettings(
        db_path=":memory:",
        judge_model="test",
        gemini_api_key=SecretStr("gemini-test-key"),
        groq_api_key=SecretStr("gsk-test"),
        tts_url="https://tts.example/speak",
        tts_key=SecretStr("shared-secret"),
        voice_stt_provider="kaggle",
        voice_tts_provider="kaggle",
    )
    svc = VoiceService(explicit_missing)
    assert not svc.stt_configured and not svc.tts_configured

    all_providers = AppSettings(
        db_path=":memory:",
        judge_model="test",
        gemini_api_key=SecretStr("gemini-test-key"),
        groq_api_key=SecretStr("gsk-test"),
        tts_url="https://tts.example/speak",
        tts_key=SecretStr("shared-secret"),
        kaggle_speech_url="https://kaggle.example",
    )
    svc = VoiceService(all_providers)
    assert svc.stt_provider == "gemini" and svc.tts_provider == "gemini"

    non_gemini = AppSettings(
        db_path=":memory:",
        judge_model="test",
        groq_api_key=SecretStr("gsk-test"),
        tts_url="https://tts.example/speak",
        tts_key=SecretStr("shared-secret"),
        kaggle_speech_url="https://kaggle.example",
    )
    svc = VoiceService(non_gemini)
    assert svc.stt_provider == "groq" and svc.tts_provider == "modal"

    explicit_kaggle = non_gemini.model_copy(
        update={"voice_stt_provider": "kaggle", "voice_tts_provider": "kaggle"}
    )
    svc = VoiceService(explicit_kaggle)
    assert svc.stt_provider == "kaggle" and svc.tts_provider == "kaggle"

    monkeypatch.setenv("SIKA_ENV_FILE", "/nonexistent/sika-env")
    for key in (
        "SIKA_KAGGLE_SPEECH_URL",
        "KAGGLE_SPEECH_URL",
        "SIKA_KAGGLE_SPEECH_KEY",
        "KAGGLE_SPEECH_KEY",
        "SIKA_VOICE_STT_PROVIDER",
        "SIKA_VOICE_TTS_PROVIDER",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_AI_STUDIO_API_KEY",
        "SIKA_GEMINI_API_KEY",
        "SIKA_GROQ_API_KEY",
        "GROQ_API_KEY",
        "SIKA_TTS_URL",
        "MODAL_TTS_URL",
        "SIKA_TTS_KEY",
        "TTS_SHARED_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("KAGGLE_SPEECH_URL", "https://kaggle-env.example/")
    monkeypatch.setenv("KAGGLE_SPEECH_KEY", "kaggle-env-key")
    monkeypatch.setenv("SIKA_VOICE_STT_PROVIDER", "kaggle")
    monkeypatch.setenv("SIKA_VOICE_TTS_PROVIDER", "KAGGLE")
    s = AppSettings.from_env()
    assert s.kaggle_speech_url == "https://kaggle-env.example"
    assert s.kaggle_speech_key is not None
    assert s.kaggle_speech_key.get_secret_value() == "kaggle-env-key"
    assert s.voice_stt_provider == "kaggle"
    assert s.voice_tts_provider == "kaggle"


def test_kaggle_voice_api_roundtrip_uses_safe_existing_chat():
    svc = build_service(chat_reply="**BTC** dey strong for 4H.")
    settings = AppSettings(
        db_path=":memory:",
        judge_model="test",
        kaggle_speech_url="https://kaggle.example",
        kaggle_speech_key=SecretStr("kaggle-secret"),
        voice_stt_provider="kaggle",
        voice_tts_provider="kaggle",
        voice_script_mode="heuristic",
    )
    svc.settings = settings
    seen: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        payload = json.loads(request.content)
        seen.append(
            {
                "url": url,
                "key": request.headers.get("x-sika-voice-key"),
                "payload": payload,
            }
        )
        if url.endswith("/listen"):
            assert base64.b64decode(payload["audio_b64"]) == b"voice-bytes"
            return httpx.Response(200, json={"text": "Chale how BTC dey?"})
        if url.endswith("/speak"):
            return httpx.Response(
                200, content=b"RIFFkaggle", headers={"content-type": "audio/wav"}
            )
        raise AssertionError(url)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    svc.voice = VoiceService(settings, client=client)  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY)
    with TestClient(app) as c:
        status = c.get("/api/voice/status", headers=auth_headers())
        assert status.status_code == 200
        assert status.json() == {
            "stt_configured": True,
            "tts_configured": True,
            "stt_provider": "kaggle",
            "tts_provider": "kaggle",
            "stt_model": "kaggle-whisper-large-v3-turbo",
            "tts_model": "kaggle-sema-sauti-v1",
            "tts_voice": None,
            "max_upload_bytes": 10_000_000,
            "max_tts_bytes": 5_000_000,
        }
        assert "kaggle.example" not in status.text
        assert "kaggle-secret" not in status.text

        warm = c.post("/api/voice/warm", headers=auth_headers())
        assert warm.status_code == 200 and warm.json() == {"warmed": True}
        assert seen[-1]["payload"] == {
            "text": "",
            "mood": "chill",
            "warmup": True,
        }

        r = c.post(
            "/api/voice/chat?symbol=SOLUSDT&interval=4h",
            content=b"voice-bytes",
            headers={**auth_headers(), "Content-Type": "audio/webm;codecs=opus"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["transcript"] == "Chale how BTC dey?"
        assert body["reply"] == "**BTC** dey strong for 4H."
        assert body["voice"]["mime"] == "audio/wav"
        assert base64.b64decode(body["voice"]["audio_b64"]) == b"RIFFkaggle"
        assert "kaggle.example" not in r.text and "kaggle-secret" not in r.text

        r = c.post(
            "/api/tts",
            json={"text": "**AKE** dey strong for 15m."},
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["tts_provider"] == "kaggle"
        assert body["tts_model"] == "kaggle-sema-sauti-v1"
        assert base64.b64decode(body["voice"]["audio_b64"]) == b"RIFFkaggle"
        assert "kaggle.example" not in r.text and "kaggle-secret" not in r.text
        assert "chart_context" not in r.text

        # No separate unauthenticated LLM/voice router accepting browser chart context.
        bypass = c.post(
            "/api/sika/voice-chat",
            data={"text_prompt": "hello", "chart_context_json": "{}"},
        )
        assert bypass.status_code == 404

    asyncio.run(client.aclose())
    assert [x["url"] for x in seen] == [
        "https://kaggle.example/speak",
        "https://kaggle.example/listen",
        "https://kaggle.example/speak",
        "https://kaggle.example/speak",
    ]
    assert all(x["key"] == "kaggle-secret" for x in seen)
    speak_payloads = [x["payload"] for x in seen if str(x["url"]).endswith("/speak")]
    assert speak_payloads[0] == {"text": "", "mood": "chill", "warmup": True}
    assert speak_payloads[1] == {
        "text": "Bitcoin dey strong for four hour.",
        "mood": "hype",
    }
    audit_rows = svc.ledger.list_audit(20)
    audit_json = json.dumps(audit_rows)
    assert "kaggle.example" not in audit_json
    assert "kaggle-secret" not in audit_json
    assert "Chale how BTC dey?" not in audit_json
    assert "RIFFkaggle" not in audit_json
    voice_row = next(x for x in audit_rows if x["event"] == "voice_chat")
    payload = json.loads(voice_row["payload_json"])
    assert payload["stt_provider"] == "kaggle"
    assert payload["tts_provider"] == "kaggle"
    assert payload["stt_model"] == "kaggle-whisper-large-v3-turbo"
    assert payload["tts_model"] == "kaggle-sema-sauti-v1"


def test_sika_personal_speech_routes_and_legacy_compatibility():
    svc = build_service(chat_reply="**BTC** is ranging near VWAP. Watch 45k.")
    fake = FakeVoice(transcript="How BTC dey?")
    svc.voice = fake  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY, admin_api_key="admin-test")
    with TestClient(app) as c:
        assert c.get("/api/sika/status").status_code == 401
        assert c.post("/api/sika/converse", json={"text_prompt": "hi"}).status_code == 401
        status = c.get("/api/sika/status", headers=auth_headers())
        assert status.status_code == 200
        body = status.json()
        assert body["stt_configured"] and body["tts_configured"]
        assert body["languages"][0]["id"] == "gh_english"
        assert body["levels"][0]["id"] == "beginner"

        text = c.post(
            "/api/sika/converse",
            json={
                "text_prompt": "How is BTC?",
                "symbol": "BTCUSDT",
                "interval": "4h",
                "language_mode": "gh_english",
                "level": "beginner",
                "voice": "male",
                "tone": "steady",
                "voice_enabled": True,
                "chart_context_json": "{}",
            },
            headers=auth_headers(),
        )
        assert text.status_code == 200, text.text
        payload = text.json()
        assert payload["screen_markdown"].startswith("**BTC**")
        assert payload["voice_script"]
        assert payload["audio_mime"] == "audio/wav"
        assert base64.b64decode(payload["audio_b64"]) == b"RIFFfake"

        voice = c.post(
            "/api/sika/converse",
            data={
                "language_mode": "gh_pidgin",
                "level": "pro",
                "voice": "male",
                "tone": "focused",
                "chart_context_json": "{}",
            },
            files={"audio": ("mic.webm", b"voice-bytes", "audio/webm")},
            headers=auth_headers(),
        )
        assert voice.status_code == 200, voice.text
        vbody = voice.json()
        assert vbody["transcript"] == "How BTC dey?"
        assert vbody["language_mode"] == "gh_pidgin" and vbody["level"] == "pro"
        assert fake.transcribe_calls[-1][0] == b"voice-bytes"

        tts = c.post(
            "/api/sika/tts",
            json={
                "text": "**BTC** is ranging near VWAP.",
                "language_mode": "gh_english",
                "level": "beginner",
                "voice": "male",
                "tone": "steady",
            },
            headers=auth_headers(),
        )
        assert tts.status_code == 200, tts.text
        assert base64.b64decode(tts.json()["audio_b64"]) == b"RIFFfake"

        # Config endpoint requires the separate admin key.
        no_admin = c.post(
            "/api/sika/config",
            json={"speech_url": "https://tunnel.example"},
            headers=auth_headers(),
        )
        assert no_admin.status_code == 401


def test_personal_tts_and_voice_chat_keep_voice_audio_object():
    """Regression: personal metadata must not overwrite the voice audio payload."""
    svc = build_service(chat_reply="BTC is ranging near VWAP.")
    fake = FakeVoice(transcript="How BTC dey?")
    svc.voice = fake  # type: ignore[assignment]
    app = create_app(svc, api_key=API_KEY, admin_api_key="admin-test")
    with TestClient(app) as c:
        tts = c.post(
            "/api/tts",
            json={
                "text": "BTC is ranging near VWAP.",
                "language_mode": "gh_english",
                "level": "beginner",
                "voice": "male",
                "tone": "steady",
            },
            headers=auth_headers(),
        )
        assert tts.status_code == 200, tts.text
        tb = tts.json()
        assert isinstance(tb["voice"], dict)
        assert base64.b64decode(tb["voice"]["audio_b64"]) == b"RIFFfake"
        assert tb["voice"]["mime"]
        assert tb["voice_name"] == "male"

        vc = c.post(
            "/api/voice/chat?symbol=BTCUSDT&interval=4h&language_mode=gh_pidgin&level=pro&voice=male&tone=focused",
            content=b"voice-bytes",
            headers={**auth_headers(), "Content-Type": "audio/webm"},
        )
        assert vc.status_code == 200, vc.text
        vb = vc.json()
        assert vb["transcript"] == "How BTC dey?"
        assert isinstance(vb["voice"], dict)
        assert base64.b64decode(vb["voice"]["audio_b64"]) == b"RIFFfake"
        assert vb["voice"]["mime"]
        assert vb["voice_name"] == "male"
        assert vb["language_mode"] == "gh_pidgin" and vb["level"] == "pro"


def test_personal_normalizer_keeps_full_reply_and_tightens_pauses():
    import io
    import wave

    import numpy as np

    from sika_x7_agent.voice import _tighten_wav_silence, normalize_for_personal_trader

    long = (
        "Bitcoin is holding above the demand zone. Stay calm and watch the reaction. "
        "If price breaks structure to the upside, we wait for the retest before thinking about a long. "
        "If it loses the zone, we stand aside and protect capital."
    )
    out = normalize_for_personal_trader(long)
    assert "If it loses the zone" in out
    assert out.endswith("protect capital.")
    assert len(out) <= 420

    # 0.25s tone + 0.8s silence + 0.25s tone -> pause should shrink to ~0.16s.
    rate = 24000
    t = np.arange(int(rate * 0.25)) / rate
    tone = (0.2 * 32767 * np.sin(2 * np.pi * 440 * t)).astype("<i2")
    silence = np.zeros(int(rate * 0.8), dtype="<i2")
    pcm = np.concatenate([tone, silence, tone])
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    tight = _tighten_wav_silence(buf.getvalue())
    with wave.open(io.BytesIO(tight), "rb") as w:
        dur = w.getnframes() / w.getframerate()
    assert dur < 1.0  # was 1.3s; pause shortened


def test_personal_long_text_split_and_concat_covers_every_word():
    import io
    import wave

    import numpy as np

    from sika_x7_agent.voice import (
        PERSONAL_SEGMENT_MAX_CHARS,
        _concat_wav_audio,
        _split_spoken_chunks,
        normalize_for_personal_trader,
    )

    text = (
        "Structure is still bearish. Price sits at 46,418 and the last break was bearish at 57,758.6. "
        "Trend is down on both swings. Momentum is weak, not panicked. Volume is only 0.48 times average. "
        "Positioning is neutral-to-mildly long. Watch overhead supply at 58,750 and support near 42,488.8. "
        "No confirmed public catalyst found. Research context only, not a signal."
    )
    full = normalize_for_personal_trader(text, max_chars=8000, max_sentences=400)
    chunks = _split_spoken_chunks(full)
    assert len(chunks) >= 2
    assert " ".join(chunks) == full
    assert all(len(c) <= PERSONAL_SEGMENT_MAX_CHARS for c in chunks)
    for phrase in ("Momentum is weak", "Positioning is neutral", "support near", "not a signal"):
        assert phrase.lower() in " ".join(chunks).lower()

    def tone_bytes(secs: float) -> bytes:
        rate = 24000
        t = np.arange(int(rate * secs)) / rate
        pcm = (0.2 * 32767 * np.sin(2 * np.pi * 440 * t)).astype("<i2")
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm.tobytes())
        return b.getvalue()

    merged = _concat_wav_audio([tone_bytes(0.1), tone_bytes(0.1)])
    assert merged is not None
    with wave.open(io.BytesIO(merged), "rb") as w:
        dur = w.getnframes() / w.getframerate()
    assert 0.24 <= dur <= 0.28


def test_openrouter_chirp3_stt_payload_and_repetition_guard():
    async def run() -> None:
        seen: dict[str, object] = {}
        replies = [
            {
                "text": (
                    "Hello everyone. Hello everyone. Hello everyone. "
                    "Hello everyone. Hello everyone. Hello everyone."
                )
            },
            {"text": "How BTC dey?"},
        ]

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("authorization")
            seen["payload"] = json.loads(request.content)
            return httpx.Response(200, json=replies.pop(0))

        settings = _settings(
            openrouter_api_key=SecretStr("or-test-key"),
            openrouter_stt_model="google/chirp-3",
            voice_stt_provider="openrouter",
        )
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        svc = VoiceService(settings, client=client)
        assert svc.stt_provider == "openrouter"
        assert svc.stt_model == "google/chirp-3"

        with pytest.raises(VoiceError) as err:
            await svc.transcribe(b"webm-bytes", "audio/webm;codecs=opus")
        assert err.value.code == "empty_transcript"
        assert seen["url"] == "https://openrouter.ai/api/v1/audio/transcriptions"
        assert seen["auth"] == "Bearer or-test-key"
        payload = seen["payload"]
        assert isinstance(payload, dict)
        assert payload["model"] == "google/chirp-3"
        assert payload["input_audio"]["format"] == "webm"
        assert base64.b64decode(payload["input_audio"]["data"]) == b"webm-bytes"

        assert await svc.transcribe(b"webm-bytes", "audio/webm;codecs=opus") == "How BTC dey?"
        await client.aclose()

    asyncio.run(run())


def test_openrouter_auto_selection_when_only_openrouter_key_present():
    s = AppSettings(
        db_path=":memory:",
        judge_model="test",
        openrouter_api_key=SecretStr("or-test-key"),
    )
    svc = VoiceService(s)
    assert svc.stt_provider == "openrouter"
    assert svc.stt_model == "google/chirp-3"
