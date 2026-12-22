"""Strict, frozen Pydantic contracts shared across the SIKA-X7 agent.

Everything that crosses a role boundary (LLM, verifier, executor, API) is
validated here. Unknown fields are a hard error and models are immutable.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SYMBOL_RE = re.compile(r"^[A-Z0-9]{3,30}$")
_STRUCTURE_RE = re.compile(r"^[A-Z0-9_]{1,24}$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PatternDigest(Strict):
    """Everything the LLM may know about a chart. Facts, never candles.

    Validators reject NaN/inf, impossible correlations/betas, injected structure
    tags and malformed symbols before any digest can reach the model.
    """

    symbol: str
    fingerprint: str = Field(min_length=1, max_length=160)
    regime: Literal["BULL", "BEAR", "CHOP"]
    residual_z: float
    corr60: float
    corr180: float
    beta: float
    structure: list[str] = Field(default_factory=list, max_length=6)
    funding_8h_pct: float
    stop_dist_pct: float
    memory_edge: float | None = None
    # Compact closed-4H analytics summaries (not raw series; excluded from fingerprint).
    chg_24h_pct: float = Field(ge=-100.0, le=100000.0)
    chg_7d_pct: float = Field(ge=-100.0, le=100000.0)
    atr_pct: float = Field(ge=0.0, le=1000.0)
    dvol_24h_musd: float = Field(ge=0.0, le=1e7)
    vol_ratio_7d: float = Field(ge=0.0, le=10000.0)
    vol_trend_pct: float = Field(ge=-100.0, le=1e8)
    range_pos_7d: float = Field(ge=0.0, le=1.0)
    range_7d_pct: float = Field(ge=0.0, le=100000.0)

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, v: str) -> str:
        if not _SYMBOL_RE.fullmatch(v):
            raise ValueError("symbol must be uppercase alphanumeric, 3-30 chars")
        return v

    @field_validator(
        "residual_z", "corr60", "corr180", "beta", "funding_8h_pct", "stop_dist_pct", "memory_edge",
        "chg_24h_pct", "chg_7d_pct", "atr_pct", "dvol_24h_musd", "vol_ratio_7d",
        "vol_trend_pct", "range_pos_7d", "range_7d_pct",
    )
    @classmethod
    def _finite(cls, v: float | None) -> float | None:
        if v is not None and not math.isfinite(v):
            raise ValueError("digest numbers must be finite")
        return v

    @field_validator("corr60", "corr180")
    @classmethod
    def _corr_range(cls, v: float) -> float:
        if not -1.0 <= v <= 1.0:
            raise ValueError("correlation must be within [-1, 1]")
        return v

    @field_validator("beta")
    @classmethod
    def _beta_range(cls, v: float) -> float:
        if not 0.3 <= v <= 2.5:
            raise ValueError("beta must be within [0.3, 2.5]")
        return v

    @field_validator("stop_dist_pct")
    @classmethod
    def _stop_range(cls, v: float) -> float:
        if not 0.0 < v <= 50.0:
            raise ValueError("stop_dist_pct must be within (0, 50]")
        return v

    @field_validator("funding_8h_pct")
    @classmethod
    def _funding_range(cls, v: float) -> float:
        if not -2.0 <= v <= 2.0:
            raise ValueError("funding_8h_pct must be within [-2, 2]")
        return v

    @field_validator("structure")
    @classmethod
    def _structure_tags(cls, v: list[str]) -> list[str]:
        if any(not _STRUCTURE_RE.fullmatch(tag) for tag in v):
            raise ValueError("structure tags must be uppercase A-Z/0-9/_ only")
        return v


DIGEST_EVIDENCE_FIELDS: frozenset[str] = frozenset(PatternDigest.model_fields)


class Verdict(Strict):
    """Judge output. The LLM proposes; Python sizes and gates."""

    action: Literal["ENTER_LONG", "ENTER_SHORT", "SKIP", "WAIT"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[str] = Field(min_length=1, max_length=3)
    reason: str = Field(min_length=1, max_length=160)


class TradeIntent(Strict):
    """Deterministic trade proposal built by Python, never by the LLM."""

    symbol: str
    side: Literal["LONG", "SHORT"]
    fingerprint: str
    digest_hash: str
    notional: float = Field(gt=0)
    qty: float = Field(gt=0)
    entry_px: float = Field(gt=0)
    stop_px: float = Field(gt=0)
    beta: float = Field(gt=0)
    stop_dist_pct: float = Field(gt=0)
    funding_8h_pct: float


class PatternStat(Strict):
    n: int = 0
    wins: int = 0
    sum_r: float = 0.0
    sum_r2: float = 0.0


class LessonOut(Strict):
    id: int
    fingerprint: str
    text: str
    samples: int
    edge_lcb: float
    status: str


def model_dump_jsonable(obj: BaseModel) -> dict[str, Any]:
    return json.loads(obj.model_dump_json())


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def digest_hash(digest: PatternDigest) -> str:
    return hashlib.sha256(digest.model_dump_json().encode("utf-8")).hexdigest()


def _guard_value(value: Any) -> None:
    if isinstance(value, list):
        if len(value) > 8 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in value
        ):
            raise ValueError("numeric series blocked: send a pattern, not data")
        for item in value:
            _guard_value(item)
    elif isinstance(value, dict):
        for item in value.values():
            _guard_value(item)


def raw_data_guard(obj: BaseModel, max_bytes: int = 2048) -> BaseModel:
    """Structural 'no raw data' rule.

    Oversized payloads and long numeric series never reach the LLM. Any list of
    more than 8 numbers (even nested) is rejected; short tag lists are fine.
    """
    blob = obj.model_dump_json()
    if len(blob.encode("utf-8")) > max_bytes:
        raise ValueError(f"digest too large ({len(blob)} bytes) — summarise, don't dump")
    _guard_value(obj.model_dump())
    return obj


class Position(Strict):
    """An open leveraged position recorded in the ledger."""

    id: int | None = None
    symbol: str
    side: Literal["LONG", "SHORT"]
    qty: float = Field(gt=0)
    entry_px: float = Field(gt=0)
    stop_px: float = Field(gt=0)
    notional: float = Field(gt=0)
    beta: float = Field(gt=0)
    fingerprint: str
    decision_id: int
    entry_ts_ms: int = Field(ge=0)
    opened_at: str
    mode: Literal["paper", "testnet", "live"] = "paper"
    status: str = "OPEN"
    order_id: str | None = None
    stop_order_id: str | None = None


class Book(Strict):
    """Snapshot of live exposure handed to the risk gate."""

    open_positions: int = 0
    equity: float = Field(gt=0)
    beta_notional: float = 0.0
    open_symbols: list[str] = Field(default_factory=list)
    day_pnl_pct: float = 0.0
    data_age_s: float = 0.0
    killed: bool = False


class OrderResult(Strict):
    order_id: str
    client_order_id: str
    symbol: str
    side: Literal["BUY", "SELL"]
    qty: float
    avg_price: float = Field(ge=0)
    status: str
    reduce_only: bool = False


class JudgeOutcome(Strict):
    verdict: Verdict
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    digest_bytes: int = 0
    prompt_bytes: int = 0


class VoiceScript(Strict):
    """Short spoken summary derived from a copilot reply (no links/markdown)."""

    script: str = Field(min_length=1, max_length=600)
    mood: Literal["hype", "warn", "chill"] = "chill"


class ChatReply(Strict):
    """Text answer from the read-only trading copilot (never an order)."""

    reply: str = Field(min_length=1, max_length=4000)
    model: str
    symbol: str | None = None
    chart_symbol: str | None = None
    interval: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    context_bytes: int = 0
    tier: int = 1
    cached: bool = False
