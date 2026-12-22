#!/usr/bin/env python3
"""SIKA personal-trader GPU speech worker.

Runs on Kaggle / Vast.ai / RunPod / any CUDA box. The local sika-x7 FastAPI
backend calls it through ``SIKA_SPEECH_URL`` (or the runtime /api/sika/config).

Reference voices
----------------
Place clips under ``sika_speech/refs`` (or set ``SIKA_SPEECH_DIR``)::

    english_male.wav       english_male_alt.wav
    pidgin_male.wav        pidgin_male_alt.wav
    female.wav             (optional)

The backend can also send a reference WAV per request as
``audio_prompt_b64``; the worker caches it under /tmp (never a volume).

Endpoints
---------
GET  /health       -> {"status","voices","languages","asr_model"}
POST /listen       -> {"text"}
POST /speak        -> audio/wav
POST /speak-chunk  -> audio/wav (alias)

Environment
-----------
SIKA_TTS_KEY       optional shared secret (X-Sika-Voice-Key required when set)
SIKA_SPEECH_DIR    default: /kaggle/working/sika_speech if present else sika_speech
HF_TOKEN           optional fallback for the public reference dataset
SIKA_TTS_MODEL     default: travis-moore/sema-sauti-v1 (verify licence)
SIKA_ASR_MODEL     default: openai/whisper-large-v3-turbo
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

DEFAULT_MODEL_ID = "travis-moore/sema-sauti-v1"
DEFAULT_ASR_ID = "openai/whisper-large-v3-turbo"
LOCKED_PRESET = {"exaggeration": 0.75, "cfg_weight": 0.40, "temperature": 0.85}
APP = FastAPI(title="sika-speech-worker")
GPU_LOCK = threading.Lock()


def _speech_dir() -> Path:
    env = os.environ.get("SIKA_SPEECH_DIR")
    if env:
        return Path(env).expanduser()
    kaggle = Path("/kaggle/working/sika_speech")
    return kaggle if kaggle.is_dir() else Path("sika_speech")


def _refs_dir() -> Path:
    return _speech_dir() / "refs"


def _model_id() -> str:
    return os.environ.get("SIKA_TTS_MODEL") or DEFAULT_MODEL_ID


def _asr_id() -> str:
    return os.environ.get("SIKA_ASR_MODEL") or DEFAULT_ASR_ID


def _voice_files() -> dict[str, Path]:
    out: dict[str, Path] = {}
    refs = _refs_dir()
    if refs.is_dir():
        for p in sorted(refs.glob("*.wav")):
            stem = p.stem.lower()
            m = re.fullmatch(r"(english|pidgin)_([a-z0-9_]+)", stem)
            if m:
                out[f"{m.group(1)}:{m.group(2)}"] = p
    return out


def _resolve_ref(
    language_mode: str, voice: str, prompt_b64: str | None = None
) -> tuple[Path | None, str]:
    raw = str(prompt_b64 or "").strip()
    if raw:
        try:
            data = base64.b64decode(raw, validate=True)
            if data[:4] == b"RIFF" and 0 < len(data) <= 2_500_000:
                digest = hashlib.sha256(data).hexdigest()[:16]
                target = Path(tempfile.gettempdir()) / f"sika-ref-{digest}.wav"
                if not target.exists():
                    target.write_bytes(data)
                    target.chmod(0o600)
                return target, target.name
        except Exception:
            pass
    lang = "pidgin" if "pidgin" in str(language_mode or "").lower() else "english"
    vo = re.sub(r"[^a-z0-9_]", "", str(voice or "male").lower()) or "male"
    files = _voice_files()
    for key in (f"{lang}:{vo}", f"{lang}:male", f"{lang}:male_alt", "english:male"):
        if key in files:
            return files[key], files[key].name
    fallback = _download_fallback_ref()
    return (fallback, fallback.name) if fallback else (None, "builtin")


def _download_fallback_ref() -> Path | None:
    token = os.environ.get("HF_TOKEN")
    repo = os.environ.get("SIKA_VOICE_HF_REPO", "Charpoh/sika-ghape-dataset")
    try:
        from huggingface_hub import hf_hub_download

        p = Path(
            hf_hub_download(
                repo, "voices/male_clip_0.wav", repo_type="dataset", token=token
            )
        )
        return p if p.is_file() else None
    except Exception:
        return None


class SpeakBody(BaseModel):
    text: str = Field(default="", max_length=4000)
    mood: str = "chill"
    language_mode: str = "gh_english"
    level: str = "beginner"
    voice: str = "male"
    tone: str = "steady"
    warmup: bool = False
    audio_prompt_name: str | None = None
    audio_prompt_b64: str | None = None


def _check_auth(supplied: str) -> None:
    expected = os.environ.get("SIKA_TTS_KEY", "")
    if not expected:
        return
    if not supplied or not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="bad_voice_key")


def clean_and_chunk(text: str) -> list[str]:
    s = str(text or "")
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"https?://\S+", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_#>|`~]+", " ", s)
    s = re.sub(r"\((?:[^()]*[\d%$][^()]*)\)", " ", s)
    replacements = {
        r"\bchale\b": "Charley",
        r"\bdon\s+(print|pump|dump|break|flip|enter|hit|touch|reach|sweep|drop)\b": r"just \1",
        r"\b15m\b": "fifteen-minute",
        r"\b30m\b": "thirty-minute",
        r"\b1h\b": "one-hour",
        r"\b4h\b": "four-hour",
        r"\bCHoCH\b": "change of character",
        r"\bBOS\b": "break of structure",
        r"\bFVG\b": "fair value gap",
        r"\bVWAP\b": "V-wap",
        r"\bMACD\b": "Mac-D",
        r"[,!.]+\s*\bo\b": " o",
    }
    for pat, rep in replacements.items():
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    raw_sents = [x.strip() for x in re.split(r"(?<=[.!?])(?<!\.\.)\s+", s) if x.strip()]
    merged: list[str] = []
    for sent in raw_sents:
        if merged and len(sent.split()) < 7:
            merged[-1] = f"{merged[-1]} {sent}"
        else:
            merged.append(sent)
    return merged or ([s] if s else [])


_MODEL: Any = None
_ASR_PIPE: Any = None
_SR = 24000


def _ensure_models() -> None:
    global _MODEL, _ASR_PIPE, _SR
    if _MODEL is not None and _ASR_PIPE is not None:
        return
    import torch
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

    if _MODEL is None:
        try:
            from chatterbox.tts import ChatterboxTTS
        except ImportError as exc:
            raise RuntimeError(
                "Install chatterbox-tts, setuptools<81, resemble-perth and s3tokenizer"
            ) from exc
        from huggingface_hub import snapshot_download

        path = snapshot_download(_model_id(), token=os.environ.get("HF_TOKEN") or None)
        _MODEL = ChatterboxTTS.from_local(path, device="cuda")
        _SR = int(getattr(_MODEL, "sr", 24000))
    if _ASR_PIPE is None:
        model = AutoModelForSpeechSeq2Seq.from_pretrained(
            _asr_id(), torch_dtype=torch.float16
        ).to("cuda")
        proc = AutoProcessor.from_pretrained(_asr_id())
        _ASR_PIPE = pipeline(
            "automatic-speech-recognition",
            model=model,
            tokenizer=proc.tokenizer,
            feature_extractor=proc.feature_extractor,
            torch_dtype=torch.float16,
            device="cuda",
        )


@APP.get("/health")
def health() -> dict[str, Any]:
    files = _voice_files()
    voices = sorted({k.split(":", 1)[1] for k in files}) or ["male"]
    languages = sorted({k.split(":", 1)[0] for k in files}) or ["english", "pidgin"]
    return {
        "status": "ok",
        "voices": voices,
        "languages": languages,
        "asr_model": _asr_id(),
        "tts_model": _model_id(),
    }


@APP.post("/listen")
async def listen(request: Request, x_sika_voice_key: str = Header(default="", alias="X-Sika-Voice-Key")) -> dict[str, Any]:
    _check_auth(x_sika_voice_key)
    try:
        payload = await request.json()
        raw_b64 = str(payload.get("audio_b64") or "")
        raw = base64.b64decode(raw_b64, validate=True)
    except Exception:
        raise HTTPException(status_code=422, detail="invalid_audio") from None
    if not raw or len(raw) > 25_000_000:
        raise HTTPException(status_code=413, detail="audio_too_large")
    _ensure_models()
    import numpy as np
    import soundfile as sf

    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", "pipe:0", "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=60,
        )
        audio_np, sr = sf.read(io.BytesIO(proc.stdout), dtype="float32")
    except Exception:
        raise HTTPException(status_code=422, detail="audio_decode_failed") from None
    with GPU_LOCK:
        out = _ASR_PIPE(
            {"array": np.asarray(audio_np, dtype=np.float32), "sampling_rate": sr},
            generate_kwargs={"language": "english", "task": "transcribe"},
        )
    text = re.sub(r"\s+", " ", str(out.get("text") or "")).strip()
    if not text:
        raise HTTPException(status_code=422, detail="empty_transcript")
    return {"text": text[:2000]}


def _speak_sync(body: SpeakBody) -> bytes:
    _ensure_models()
    import numpy as np
    import soundfile as sf
    import torch

    text = str(body.text or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="empty_text")
    chunks = clean_and_chunk(text)
    ref, _ref_name = _resolve_ref(body.language_mode, body.voice, body.audio_prompt_b64)
    kwargs: dict[str, Any] = dict(LOCKED_PRESET)
    if ref is not None:
        kwargs["audio_prompt_path"] = str(ref)
    pause = np.zeros(int(0.06 * _SR), dtype=np.float32)
    parts: list[Any] = []
    with GPU_LOCK:
        with torch.inference_mode():
            for i, sent in enumerate(chunks):
                wav = _MODEL.generate(sent, **kwargs)
                parts.append(wav.squeeze().detach().cpu().numpy().astype(np.float32))
                if i < len(chunks) - 1:
                    parts.append(pause)
    buf = io.BytesIO()
    sf.write(buf, np.concatenate(parts), _SR, format="WAV", subtype="PCM_16")
    return buf.getvalue()


@APP.post("/speak")
async def speak(request: Request, x_sika_voice_key: str = Header(default="", alias="X-Sika-Voice-Key")) -> Response:
    _check_auth(x_sika_voice_key)
    try:
        body = SpeakBody.model_validate(await request.json())
    except Exception:
        raise HTTPException(status_code=422, detail="invalid_payload") from None
    if body.warmup:
        return Response(status_code=204)
    try:
        audio = _speak_sync(body)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - do not leak internals
        raise HTTPException(status_code=502, detail="tts_failed") from exc
    return Response(
        content=audio,
        media_type="audio/wav",
        headers={"Cache-Control": "no-store"},
    )


@APP.post("/speak-chunk")
async def speak_chunk(request: Request, x_sika_voice_key: str = Header(default="", alias="X-Sika-Voice-Key")) -> Response:
    return await speak(request, x_sika_voice_key)


def main() -> None:
    import uvicorn

    p = argparse.ArgumentParser(description="SIKA personal-trader GPU speech worker")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8899)
    args = p.parse_args()
    print(f"SIKA speech worker: http://{args.host}:{args.port}  refs={_refs_dir()}")
    uvicorn.run(APP, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
