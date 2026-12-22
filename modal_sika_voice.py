"""Modal GPU TTS endpoint for SIKA's voice layer.

Deploy:
    modal secret create sika-voice SIKA_TTS_KEY=<shared-secret> [HF_TOKEN=<token>]
    modal volume create sika-voice-models     # optional; created on first use
    modal volume create sika-voice-refs       # optional 7-10s reference clips
    modal deploy modal_sika_voice.py

Then set in the local ``sika-x7-agent`` environment:
    SIKA_TTS_URL=https://<workspace>--sika-voice-speak.modal.run
    SIKA_TTS_KEY=<same shared-secret>

Reference clips are optional: upload ``hype.wav``, ``warn.wav``, ``chill.wav``
(or ``default.wav``) to the ``sika-voice-refs`` volume. Without them the model's
built-in voice is used.

Security notes:
- The endpoint is public, so every request must carry ``X-Sika-Voice-Key``
  matching the Modal secret. Missing/empty secret refuses all traffic.
- Only short text is accepted (<= 600 chars); audio is cached in memory per
  container and never written to a volume.
- ``warmup`` requests load the model (via ``@modal.enter``) and return 204
  without running synthesis, so the browser can hide cold-start latency.
- ``travis-moore/sema-sauti-v1`` is listed as ``sema-internal`` on Hugging
  Face. Confirm you have the right to use it in production; switch
  ``SIKA_TTS_MODEL`` to an MIT-licensed Chatterbox checkpoint if not (put it in
  the ``sika-voice`` Modal secret so it reaches the container).
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import secrets
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Literal

import modal
from fastapi import Header, HTTPException, Response
from pydantic import BaseModel, Field

APP_NAME = "sika-voice"
DEFAULT_MODEL_ID = "travis-moore/sema-sauti-v1"
REFS_DIR = Path("/refs")


def _model_id() -> str:
    return os.environ.get("SIKA_TTS_MODEL") or DEFAULT_MODEL_ID


def _model_dir() -> Path:
    return Path("/models") / _model_id().split("/")[-1]

# Final locked personal-trader calibration (both GH English and GH Pidgin).
PERSONAL_PRESET: dict[str, float] = {
    "exaggeration": 0.75,
    "cfg_weight": 0.40,
    "temperature": 0.85,
}
MOOD_PRESETS: dict[str, dict[str, float]] = {
    "hype": dict(PERSONAL_PRESET),
    "warn": dict(PERSONAL_PRESET),
    "chill": dict(PERSONAL_PRESET),
}

model_volume = modal.Volume.from_name("sika-voice-models", create_if_missing=True)
ref_volume = modal.Volume.from_name("sika-voice-refs", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "ffmpeg", "libsndfile1", "build-essential")
    .pip_install(
        "torch==2.6.0",
        "torchaudio==2.6.0",
        index_url="https://download.pytorch.org/whl/cu124",
    )
    .pip_install(
        "chatterbox-tts==0.1.7",
        "huggingface_hub>=0.30",
        "fastapi[standard]",
        "soundfile",
    )
)

app = modal.App(APP_NAME, image=image)
voice_secret = modal.Secret.from_name("sika-voice", required_keys=["SIKA_TTS_KEY"])


class SpeakBody(BaseModel):
    text: str = Field(default="", max_length=600)
    mood: Literal["hype", "warn", "chill"] = "chill"
    warmup: bool = False
    language_mode: str = "gh_english"
    level: str = "beginner"
    voice: str = "male"
    tone: str = "steady"
    audio_prompt_name: str | None = None
    audio_prompt_b64: str | None = None


def _ensure_model() -> Path:
    """Download the self-contained Chatterbox directory into the Modal volume."""
    model_dir = _model_dir()
    markers = ("t3_cfg.safetensors", "s3gen.safetensors", "ve.safetensors", "tokenizer.json")
    if all((model_dir / name).exists() for name in markers):
        return model_dir
    from huggingface_hub import snapshot_download

    model_dir.mkdir(parents=True, exist_ok=True)
    snapshot_download(
        repo_id=_model_id(),
        local_dir=str(model_dir),
        token=os.environ.get("HF_TOKEN") or None,
    )
    model_volume.commit()
    return model_dir


def _clean_text(text: str) -> str:
    cleaned = re.sub(r"[\x00-\x1f\x7f]+", " ", str(text or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:600]


def _ref_for(mood: str, language_mode: str = "gh_english", voice: str = "male") -> Path | None:
    lang = "pidgin" if "pidgin" in str(language_mode or "").lower() else "english"
    vo = re.sub(r"[^a-z0-9_]", "", str(voice or "male").lower()) or "male"
    names = [f"{lang}_{vo}.wav", f"{lang}_male.wav", f"{lang}_male_alt.wav"]
    names += [f"{mood}.wav", f"{mood}.mp3", "default.wav", "default.mp3"]
    for name in names:
        candidate = REFS_DIR / name
        if candidate.exists():
            return candidate
    return None


def _decode_ref(payload: SpeakBody) -> tuple[Path | None, str]:
    """Accept a reference WAV from the local sika_speech folder, cached transiently."""
    raw = str(payload.audio_prompt_b64 or "").strip()
    if not raw:
        return None, ""
    try:
        data = base64.b64decode(raw, validate=True)
    except Exception:
        return None, ""
    if not data or len(data) > 2_500_000 or data[:4] != b"RIFF":
        return None, ""
    digest = hashlib.sha256(data).hexdigest()[:16]
    target = Path("/tmp") / f"sika-ref-{digest}.wav"
    try:
        if not target.exists():
            target.write_bytes(data)
            target.chmod(0o600)
    except OSError:
        return None, ""
    return target, str(payload.audio_prompt_name or target.name)


@app.cls(
    gpu="L4",
    volumes={"/models": model_volume, "/refs": ref_volume},
    secrets=[voice_secret],
    scaledown_window=180,
    timeout=1800,
    min_containers=0,
)
@modal.concurrent(max_inputs=1)
class SikaVoice:
    @modal.enter()
    def load(self) -> None:
        from chatterbox.tts import ChatterboxTTS

        path = _ensure_model()
        self.model = ChatterboxTTS.from_local(str(path), device="cuda")
        self.cache: OrderedDict[str, bytes] = OrderedDict()
        self.lock = threading.Lock()

    def _check_auth(self, supplied: str) -> None:
        expected = os.environ.get("SIKA_TTS_KEY", "")
        if not expected:
            raise HTTPException(status_code=503, detail="tts_not_configured")
        if not supplied or not secrets.compare_digest(supplied, expected):
            raise HTTPException(status_code=401, detail="bad_voice_key")

    @modal.fastapi_endpoint(method="POST", docs=False)
    def speak(
        self,
        body: SpeakBody,
        x_sika_voice_key: str = Header(default="", alias="X-Sika-Voice-Key"),
    ) -> Response:
        self._check_auth(x_sika_voice_key)
        if body.warmup:
            return Response(status_code=204)
        text = _clean_text(body.text)
        if not text:
            raise HTTPException(status_code=422, detail="empty_text")
        ref, ref_name = _decode_ref(body)
        if ref is None:
            ref = _ref_for(body.mood, body.language_mode, body.voice)
            ref_name = ref.name if ref is not None else "builtin"
        key = hashlib.sha256(
            f"{_model_id()}|{body.mood}|{body.language_mode}|{body.voice}|{ref_name}|{text}".encode()
        ).hexdigest()
        with self.lock:
            cached = self.cache.get(key)
            if cached is not None:
                self.cache.move_to_end(key)
                return Response(
                    content=cached,
                    media_type="audio/wav",
                    headers={"Cache-Control": "no-store", "X-Sika-Voice-Cache": "hit"},
                )
        preset = MOOD_PRESETS.get(body.mood, MOOD_PRESETS["chill"])
        kwargs: dict[str, object] = dict(preset)
        if ref is not None:
            kwargs["audio_prompt_path"] = str(ref)
        with self.lock:
            wav = self.model.generate(text, **kwargs)
            import soundfile as sf

            buffer = io.BytesIO()
            samples = wav.detach().cpu().numpy().squeeze()
            sf.write(buffer, samples, self.model.sr, format="WAV", subtype="PCM_16")
            audio = buffer.getvalue()
            self.cache[key] = audio
            while len(self.cache) > 32:
                self.cache.popitem(last=False)
        print(
            f"sika_voice generated chars={len(text)} mood={body.mood} bytes={len(audio)}"
        )
        return Response(
            content=audio,
            media_type="audio/wav",
            headers={"Cache-Control": "no-store", "X-Sika-Voice-Cache": "miss"},
        )
