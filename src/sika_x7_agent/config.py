"""Configuration: frozen verification limits, bounded strategy params, env settings."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator

from .contracts import Strict

# OpenRouter slug requested for the agentic Judge + trading copilot.
DEFAULT_MODEL_SLUG = "deepseek/deepseek-v4.1-flash-1214"
DEFAULT_MODEL_SPEC = f"openrouter:{DEFAULT_MODEL_SLUG}"


def normalize_model_spec(spec: str) -> str:
    """Accept a bare OpenRouter slug (vendor/model) or a provider:model spec."""
    s = str(spec or "").strip()
    if not s:
        return s
    if ":" not in s and "/" in s:
        return f"openrouter:{s}"
    return s


def _load_dotenv() -> None:
    """Load KEY=VALUE pairs from .env (or SIKA_ENV_FILE) without overriding env."""
    path = Path(os.environ.get("SIKA_ENV_FILE", ".env"))
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key, val = key.strip(), val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        if key:
            os.environ.setdefault(key, val)


class Limits(Strict):
    """Risk limits. Read-only to strategy, memory and the LLM alike."""

    max_positions: int = Field(default=4, ge=1, le=20)
    max_beta_notional_pct: float = Field(default=1.5, gt=0, le=5.0)  # sum(notional*beta)/equity
    daily_loss_pct: float = Field(default=3.0, gt=0, le=25.0)
    min_confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    max_data_age_s: float = Field(default=90.0, gt=0, le=3600.0)
    risk_per_trade: float = Field(default=0.015, ge=0.001, le=0.05)
    max_pos_leverage: float = Field(default=0.75, ge=0.05, le=5.0)
    min_stop_pct: float = Field(default=0.015, gt=0, le=0.2)
    max_stop_pct: float = Field(default=0.15, gt=0, le=0.5)
    max_long_funding: float = 0.0008
    min_short_funding: float = -0.0005
    min_notional_usdt: float = Field(default=5.0, gt=0)
    max_candidates_per_cycle: int = Field(default=5, ge=1, le=20)
    max_slippage_pct: float = Field(default=1.0, gt=0, le=10.0)


class StrategyParams(Strict):
    """Tunable perception/prefilter strategy. Never includes risk limits."""

    top_n_coins: int = Field(default=80, ge=5, le=200)
    min_24h_vol_usdt: float = Field(default=30_000_000.0, ge=0)
    min_corr_10d: float = Field(default=0.65, ge=-1, le=1)
    min_corr_30d: float = Field(default=0.65, ge=-1, le=1)
    min_beta_btc: float = Field(default=1.15, ge=0.3, le=2.5)
    z_entry_thresh: float = Field(default=1.5, gt=0, le=5)
    z_exit_thresh: float = Field(default=0.5, ge=0, le=5)
    atr_stop_mult: float = Field(default=3.5, gt=0, le=10)
    max_hold_hours: int = Field(default=72, ge=4, le=720)
    max_workers: int = Field(default=8, ge=1, le=32)
    scan_cache_s: int = Field(default=60, ge=0, le=3600)

    @field_validator("min_beta_btc")
    @classmethod
    def _beta_floor(cls, v: float) -> float:
        return max(v, 0.3)


class AppSettings(Strict):
    """Runtime settings loaded from environment. Secrets are SecretStr."""

    host: str = "127.0.0.1"
    port: int = Field(default=8060, ge=1, le=65535)
    db_path: str = "sika_x7.db"
    ta_booking_db: str | None = None
    data_dir: str = "."
    execution_mode: Literal["paper", "testnet", "live"] = "paper"
    paper_equity: float = Field(default=10_000.0, gt=0)
    judge_model: str = DEFAULT_MODEL_SPEC
    judge_max_tokens: int = Field(default=320, ge=64, le=4096)
    chat_max_tokens: int = Field(default=720, ge=64, le=2000)
    chat_history_turns: int = Field(default=6, ge=1, le=20)
    chat_max_message_chars: int = Field(default=1200, ge=64, le=4000)
    fallbacks: tuple[str, ...] = ()
    strategy: StrategyParams = Field(default_factory=StrategyParams)
    limits: Limits = Field(default_factory=Limits)
    skeptic_model: str | None = None
    api_key: SecretStr | None = None
    rate_limit_per_min: int = Field(default=120, ge=1)
    admin_api_key: SecretStr | None = None
    trade_control_key: SecretStr | None = None
    allow_live_promotion: bool = False
    allow_live_trading: bool = False
    testnet_signed_off: bool = False
    audit_hmac_key: SecretStr | None = None
    max_json_body_bytes: int = Field(default=262_144, ge=1024, le=4_000_000)
    llm_daily_token_budget: int = Field(default=250_000, ge=0)
    voice_daily_request_budget: int = Field(default=100, ge=0)
    tts_daily_char_budget: int = Field(default=20_000, ge=0)
    allowed_hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "::1", "testserver")
    public_base_url: str = "https://fapi.binance.com"
    trade_base_url: str = "https://testnet.binancefuture.com"
    trade_api_key: SecretStr | None = None
    trade_api_secret: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    discord_webhook_url: SecretStr | None = None
    # Fundamental/news analyzer: quarantined enum-reader model (defaults to judge_model;
    # set to off/none/heuristic to force the deterministic heuristic reader), optional
    # operator SearXNG URL, and optional per-asset tier-0 project domains.
    fundamentals_model: str | None = None
    fundamentals_searxng_url: str | None = None
    fundamentals_project_domains: dict[str, list[str]] = Field(default_factory=dict)
    # Voice loop. Google AI Studio / Gemini can provide both STT and TTS with one
    # key; Groq Whisper, Kaggle GPU speech and the optional Modal/chatterbox
    # endpoint remain fallback providers. The browser never sees these keys or
    # provider URLs; audio is processed transiently.
    gemini_api_key: SecretStr | None = None
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_stt_model: str = "gemini-transcribe-1"
    gemini_tts_model: str = "gemini-3.8-flash-lite-tts"
    gemini_tts_voice: str = "Kore"
    gemini_tts_style: str | None = None
    gemini_stt_language_codes: tuple[str, ...] = ()
    gemini_stt_vocabulary: tuple[str, ...] = ()
    kaggle_speech_url: str | None = None
    speech_runtime_file: str | None = None
    sika_speech_dir: str = "sika_speech"
    kaggle_speech_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    groq_stt_url: str = "https://api.groq.com/openai/v1/audio/transcriptions"
    groq_stt_model: str = "whisper-large-v3-turbo"
    openrouter_api_key: SecretStr | None = None
    openrouter_api_base: str = "https://openrouter.ai/api/v1"
    openrouter_stt_model: str = "google/chirp-3"
    tts_url: str | None = None
    tts_key: SecretStr | None = None
    voice_stt_provider: Literal[
        "auto", "openrouter", "gemini", "groq", "kaggle", "off"
    ] = "auto"
    voice_tts_provider: Literal["auto", "gemini", "modal", "kaggle", "off"] = "auto"
    voice_script_mode: Literal["llm", "heuristic"] = "llm"
    voice_language_mode: Literal["gh_english", "gh_pidgin"] = "gh_english"
    voice_level: Literal["beginner", "pro"] = "beginner"
    voice_name: str = "male"
    voice_max_upload_bytes: int = Field(default=10_000_000, ge=1024, le=25_000_000)
    voice_max_tts_bytes: int = Field(default=5_000_000, ge=1024, le=25_000_000)
    voice_stt_timeout_s: float = Field(default=30.0, ge=5, le=120)
    voice_tts_timeout_s: float = Field(default=45.0, ge=5, le=120)
    voice_warm_timeout_s: float = Field(default=180.0, ge=5, le=600)
    voice_rate_limit_per_min: int = Field(default=6, ge=1, le=60)
    uptime_started_at: str | None = None
    # Risk Intel v1.2 catalyst / wake journal / optional announcements helpers.
    # Secrets stay server-side (SecretStr is masked in repr/dumps).
    tavily_api_key: SecretStr | None = None
    tavily_max_daily_calls: int = Field(default=25, ge=0, le=1000)
    catalyst_db_path: str | None = None
    wake_journal_db_path: str | None = None
    # btc_lord media card: YouTube Video Pulse + trading music search.
    youtube_api_key: SecretStr | None = None
    yt_max_daily_search: int = Field(default=40, ge=0, le=100)
    video_pulse_db_path: str | None = None
    video_warmup: bool = True
    binance_api_key: SecretStr | None = None
    binance_api_secret: SecretStr | None = None
    risk_warmup: bool = True

    @field_validator("judge_model", "skeptic_model")
    @classmethod
    def _normalize_model(cls, v: str | None) -> str | None:
        return normalize_model_spec(v) if v else v

    @field_validator("fundamentals_model")
    @classmethod
    def _normalize_fundamentals_model(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        if s.lower() in ("off", "none", "heuristic", "false", "0"):
            return s.lower()
        return normalize_model_spec(s)

    @field_validator("voice_script_mode", mode="before")
    @classmethod
    def _normalize_voice_script_mode(cls, v: Any) -> str:
        s = str(v or "").strip().lower()
        return s if s in ("llm", "heuristic") else "heuristic"

    @field_validator("kaggle_speech_url", mode="before")
    @classmethod
    def _normalize_kaggle_speech_url(cls, v: Any) -> str | None:
        if v is None:
            return None
        s = str(v).strip().rstrip("/")
        return s or None

    @field_validator("voice_stt_provider", mode="before")
    @classmethod
    def _normalize_voice_stt_provider(cls, v: Any) -> str:
        s = str(v or "").strip().lower()
        return (
            s
            if s in ("auto", "openrouter", "gemini", "groq", "kaggle", "off")
            else "auto"
        )

    @field_validator("voice_tts_provider", mode="before")
    @classmethod
    def _normalize_voice_tts_provider(cls, v: Any) -> str:
        s = str(v or "").strip().lower()
        return s if s in ("auto", "gemini", "modal", "kaggle", "off") else "auto"

    @field_validator("fundamentals_project_domains", mode="before")
    @classmethod
    def _normalize_project_domains(cls, v: Any) -> dict[str, list[str]]:
        if not isinstance(v, dict):
            return {}
        out: dict[str, list[str]] = {}
        for key, val in v.items():
            items = val if isinstance(val, (list, tuple)) else [val]
            domains = [str(x).strip().lower().strip(".") for x in items if str(x).strip()]
            if str(key).strip() and domains:
                out[str(key).strip().upper()] = domains
        return out

    @classmethod
    def from_env(cls) -> AppSettings:
        _load_dotenv()

        def env(name: str, default: str | None = None) -> str | None:
            v = os.environ.get(name)
            return v if v not in (None, "") else default

        def csv(name: str) -> tuple[str, ...]:
            return tuple(
                x.strip() for x in (env(name, "") or "").split(",") if x.strip()
            )

        fallbacks = tuple(x.strip() for x in (env("SIKA_FALLBACKS", "") or "").split(",") if x.strip())
        mode = env("SIKA_MODE", "paper")
        if mode not in ("paper", "testnet", "live"):
            raise ValueError("SIKA_MODE must be paper, testnet or live")
        api_key = env("SIKA_API_KEY")
        gemini_key = (
            env("SIKA_GEMINI_API_KEY")
            or env("GEMINI_API_KEY")
            or env("GOOGLE_API_KEY")
            or env("GOOGLE_AI_STUDIO_API_KEY")
        )
        groq_key = env("SIKA_GROQ_API_KEY") or env("GROQ_API_KEY")
        openrouter_key = env("SIKA_OPENROUTER_API_KEY") or env("OPENROUTER_API_KEY")
        kaggle_key = env("SIKA_KAGGLE_SPEECH_KEY") or env("KAGGLE_SPEECH_KEY")
        tts_key = env("SIKA_TTS_KEY") or env("TTS_SHARED_SECRET")
        raw_project_domains = env("SIKA_FA_PROJECT_DOMAINS") or env("FA_PROJECT_DOMAINS")
        try:
            project_domains = json.loads(raw_project_domains) if raw_project_domains else {}
        except (json.JSONDecodeError, TypeError):
            project_domains = {}
        return cls(
            host=env("SIKA_HOST", "127.0.0.1") or "127.0.0.1",
            port=int(env("SIKA_PORT", "8060") or "8060"),
            db_path=env("SIKA_DB", str(Path.cwd() / "sika_x7.db")) or "sika_x7.db",
            ta_booking_db=env("SIKA_TA_BOOKING_DB"),
            data_dir=env("SIKA_DATA_DIR", str(Path.cwd())) or ".",
            execution_mode=mode,  # type: ignore[arg-type]
            paper_equity=float(env("SIKA_PAPER_EQUITY", "10000") or "10000"),
            judge_model=env("SIKA_JUDGE_MODEL", DEFAULT_MODEL_SPEC) or DEFAULT_MODEL_SPEC,
            judge_max_tokens=int(env("SIKA_JUDGE_MAX_TOKENS", "320") or "320"),
            chat_max_tokens=int(env("SIKA_CHAT_MAX_TOKENS", "720") or "720"),
            chat_history_turns=int(env("SIKA_CHAT_HISTORY_TURNS", "6") or "6"),
            chat_max_message_chars=int(env("SIKA_CHAT_MAX_MESSAGE_CHARS", "1200") or "1200"),
            fallbacks=fallbacks,
            skeptic_model=env("SIKA_SKEPTIC_MODEL"),
            api_key=SecretStr(api_key) if api_key else None,
            rate_limit_per_min=int(env("SIKA_RATE_LIMIT_PER_MIN", "120") or "120"),
            admin_api_key=SecretStr(env("SIKA_ADMIN_API_KEY")) if env("SIKA_ADMIN_API_KEY") else None,
            trade_control_key=SecretStr(env("SIKA_TRADE_CONTROL_KEY"))
            if env("SIKA_TRADE_CONTROL_KEY")
            else None,
            allow_live_promotion=(env("SIKA_ALLOW_LIVE_PROMOTION", "0") or "0").strip().lower()
            in ("1", "true", "yes", "on"),
            allow_live_trading=(env("SIKA_ALLOW_LIVE_TRADING", "0") or "0").strip().lower()
            in ("1", "true", "yes", "on"),
            testnet_signed_off=(env("SIKA_TESTNET_SIGNED_OFF", "0") or "0").strip().lower()
            in ("1", "true", "yes", "on"),
            audit_hmac_key=SecretStr(env("SIKA_AUDIT_HMAC_KEY"))
            if env("SIKA_AUDIT_HMAC_KEY")
            else None,
            max_json_body_bytes=int(env("SIKA_MAX_JSON_BODY_BYTES", "262144") or "262144"),
            llm_daily_token_budget=int(env("SIKA_LLM_DAILY_TOKEN_BUDGET", "250000") or "250000"),
            voice_daily_request_budget=int(env("SIKA_VOICE_DAILY_REQUEST_BUDGET", "100") or "100"),
            tts_daily_char_budget=int(env("SIKA_TTS_DAILY_CHAR_BUDGET", "20000") or "20000"),
            allowed_hosts=tuple(
                x.strip()
                for x in (env("SIKA_ALLOWED_HOSTS", "127.0.0.1,localhost,::1,testserver") or "").split(",")
                if x.strip()
            ),
            public_base_url=env("SIKA_PUBLIC_BASE_URL", "https://fapi.binance.com")
            or "https://fapi.binance.com",
            trade_base_url=env("SIKA_TRADE_BASE_URL", "https://testnet.binancefuture.com")
            or "https://testnet.binancefuture.com",
            trade_api_key=SecretStr(env("SIKA_TRADE_API_KEY")) if env("SIKA_TRADE_API_KEY") else None,
            trade_api_secret=SecretStr(env("SIKA_TRADE_API_SECRET"))
            if env("SIKA_TRADE_API_SECRET")
            else None,
            telegram_bot_token=SecretStr(env("SIKA_TELEGRAM_BOT_TOKEN"))
            if env("SIKA_TELEGRAM_BOT_TOKEN")
            else None,
            telegram_chat_id=env("SIKA_TELEGRAM_CHAT_ID"),
            discord_webhook_url=SecretStr(env("SIKA_DISCORD_WEBHOOK_URL"))
            if env("SIKA_DISCORD_WEBHOOK_URL")
            else None,
            fundamentals_model=env("SIKA_FA_MODEL") or env("FA_MODEL"),
            fundamentals_searxng_url=env("SIKA_SEARXNG_URL") or env("SEARXNG_URL"),
            fundamentals_project_domains=project_domains if isinstance(project_domains, dict) else {},
            gemini_api_key=SecretStr(gemini_key) if gemini_key else None,
            gemini_api_base=env(
                "SIKA_GEMINI_API_BASE",
                "https://generativelanguage.googleapis.com/v1beta",
            )
            or "https://generativelanguage.googleapis.com/v1beta",
            gemini_stt_model=env("SIKA_GEMINI_STT_MODEL", "gemini-transcribe-1")
            or "gemini-transcribe-1",
            gemini_tts_model=env(
                "SIKA_GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts"
            )
            or "gemini-3.8-flash-lite-tts",
            gemini_tts_voice=env("SIKA_GEMINI_TTS_VOICE", "Kore") or "Kore",
            gemini_tts_style=env("SIKA_GEMINI_TTS_STYLE"),
            gemini_stt_language_codes=csv("SIKA_GEMINI_STT_LANGUAGE_CODES"),
            gemini_stt_vocabulary=csv("SIKA_GEMINI_STT_VOCABULARY"),
            kaggle_speech_url=(
                env("SIKA_SPEECH_URL")
                or env("SIKA_KAGGLE_SPEECH_URL")
                or env("KAGGLE_SPEECH_URL")
            ),
            speech_runtime_file=env("SIKA_SPEECH_RUNTIME_FILE"),
            sika_speech_dir=env("SIKA_SPEECH_DIR", "sika_speech") or "sika_speech",
            kaggle_speech_key=SecretStr(kaggle_key) if kaggle_key else None,
            groq_api_key=SecretStr(groq_key) if groq_key else None,
            openrouter_api_key=SecretStr(openrouter_key) if openrouter_key else None,
            openrouter_api_base=env(
                "SIKA_OPENROUTER_API_BASE", "https://openrouter.ai/api/v1"
            )
            or "https://openrouter.ai/api/v1",
            openrouter_stt_model=env(
                "SIKA_OPENROUTER_STT_MODEL", "google/chirp-3"
            )
            or "google/chirp-3",
            groq_stt_url=env(
                "SIKA_GROQ_STT_URL",
                "https://api.groq.com/openai/v1/audio/transcriptions",
            )
            or "https://api.groq.com/openai/v1/audio/transcriptions",
            groq_stt_model=env("SIKA_GROQ_STT_MODEL", "whisper-large-v3-turbo")
            or "whisper-large-v3-turbo",
            tts_url=env("SIKA_TTS_URL") or env("MODAL_TTS_URL"),
            tts_key=SecretStr(tts_key) if tts_key else None,
            voice_stt_provider=env("SIKA_VOICE_STT_PROVIDER", "auto") or "auto",
            voice_tts_provider=env("SIKA_VOICE_TTS_PROVIDER", "auto") or "auto",
            voice_script_mode=env("SIKA_VOICE_SCRIPT_MODE", "llm") or "llm",
            voice_language_mode=env("SIKA_VOICE_LANGUAGE_MODE", "gh_english") or "gh_english",
            voice_level=env("SIKA_VOICE_LEVEL", "beginner") or "beginner",
            voice_name=env("SIKA_VOICE_NAME", "male") or "male",
            voice_max_upload_bytes=int(
                env("SIKA_VOICE_MAX_UPLOAD_BYTES", "10000000") or "10000000"
            ),
            voice_max_tts_bytes=int(env("SIKA_VOICE_MAX_TTS_BYTES", "5000000") or "5000000"),
            voice_stt_timeout_s=float(env("SIKA_VOICE_STT_TIMEOUT_S", "30") or "30"),
            voice_tts_timeout_s=float(env("SIKA_VOICE_TTS_TIMEOUT_S", "45") or "45"),
            voice_warm_timeout_s=float(
                env("SIKA_VOICE_WARM_TIMEOUT_S", "180") or "180"
            ),
            voice_rate_limit_per_min=int(
                env("SIKA_VOICE_RATE_LIMIT_PER_MIN", "6") or "6"
            ),
            uptime_started_at=env("SIKA_UPTIME_STARTED_AT"),
            tavily_api_key=SecretStr(env("TAVILY_API_KEY")) if env("TAVILY_API_KEY") else None,
            tavily_max_daily_calls=int(env("TAVILY_MAX_DAILY_CALLS", "25") or "25"),
            catalyst_db_path=env("CATALYST_DB_PATH"),
            wake_journal_db_path=env("WAKE_JOURNAL_DB_PATH"),
            youtube_api_key=(
                SecretStr(env("SIKA_YOUTUBE_API_KEY") or env("YOUTUBE_API_KEY"))
                if (env("SIKA_YOUTUBE_API_KEY") or env("YOUTUBE_API_KEY"))
                else None
            ),
            yt_max_daily_search=int(env("YT_MAX_DAILY_SEARCH", "40") or "40"),
            video_pulse_db_path=env("SIKA_VIDEO_DB"),
            video_warmup=(env("SIKA_VIDEO_WARMUP", "1") or "1").strip().lower()
            not in ("0", "false", "off", "no"),
            binance_api_key=SecretStr(env("BINANCE_API_KEY")) if env("BINANCE_API_KEY") else None,
            binance_api_secret=SecretStr(env("BINANCE_API_SECRET"))
            if env("BINANCE_API_SECRET")
            else None,
            risk_warmup=(env("SIKA_RISK_WARMUP", "1") or "1").strip().lower()
            not in ("0", "false", "off", "no"),
        )

    def generated_api_key(self) -> tuple[str, bool]:
        """Return (api_key, generated). Never persisted."""
        if self.api_key is not None:
            return self.api_key.get_secret_value(), False
        return secrets.token_urlsafe(32), True


DEFAULT_STRATEGY = StrategyParams()
DEFAULT_LIMITS = Limits()
