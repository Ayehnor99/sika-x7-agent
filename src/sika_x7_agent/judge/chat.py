"""Bounded in-memory conversation state for the read-only trading copilot.

The copilot shares the Judge's model spec and read-only tools, but has no
execution, sizing, risk-limit or secret tools. User messages and replies stay
in process memory only (never written to the ledger/audit DB); the audit log
records metadata only (model, symbol, token counts).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any

from pydantic_ai.messages import ModelMessage

from ..contracts import PatternDigest
from .agent import Judge

MAX_LOG_MESSAGES = 40
MAX_HISTORY_MESSAGES = 24


class ChatSession:
    def __init__(
        self,
        judge: Judge,
        *,
        max_turns: int = 6,
        max_message_chars: int = 1200,
    ):
        self.judge = judge
        self.max_turns = max(1, int(max_turns))
        self.max_message_chars = max(64, int(max_message_chars))
        self._lock = threading.RLock()
        self._turns: list[list[ModelMessage]] = []
        self._log: list[dict[str, Any]] = []

    def _trim_turns(self) -> None:
        # Keep at most the last 2 exchanges (2 user + 2 assistant messages).
        self._turns = self._turns[-min(self.max_turns, 2) :]
        while len(self._turns) > 1 and sum(len(t) for t in self._turns) > MAX_HISTORY_MESSAGES:
            self._turns.pop(0)

    @staticmethod
    def _sanitize_text(raw: Any) -> str:
        text = str(raw or "")
        if "\nUSER:" in text:
            text = text.rsplit("\nUSER:", 1)[1].strip()
        elif "User message:" in text:
            text = text.rsplit("User message:", 1)[1].strip()
        if "AUTO-ATTACHED UI CONTEXT" in text:
            text = re.sub(r"AUTO-ATTACHED UI CONTEXT.*", "", text, flags=re.DOTALL).strip()
        # Strip raw JSON/DATA payloads (keeps concise dialogue only).
        text = re.sub(r"\{[^{}]{60,}\}", "[data omitted]", text)
        text = re.sub(r"\[[^\[\]]{60,}\]", "[data omitted]", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def effective_history(self) -> list[ModelMessage]:
        """Last <=2 turns (2 user + 2 assistant), raw JSON tool payloads stripped."""
        out: list[ModelMessage] = []
        with self._lock:
            turns = list(self._turns[-2:])
        for turn in turns:
            for msg in turn:
                parts = getattr(msg, "parts", None)
                if not parts:
                    continue
                kept = []
                for part in parts:
                    pname = type(part).__name__
                    if pname not in ("UserPromptPart", "TextPart"):
                        continue
                    content = getattr(part, "content", None)
                    if not isinstance(content, str):
                        content = str(content or "")
                    clean = self._sanitize_text(content)
                    if not clean:
                        continue
                    if hasattr(part, "model_copy"):
                        kept.append(part.model_copy(update={"content": clean}))
                    else:
                        kept.append(part)
                if kept and hasattr(msg, "model_copy"):
                    out.append(msg.model_copy(update={"parts": kept}))
        return out[-4:]

    def send(
        self,
        message: str,
        *,
        symbol: str | None = None,
        digest: PatternDigest | None = None,
        extra_digests: dict[str, PatternDigest] | None = None,
        regime: dict[str, Any] | None = None,
        candidates: list[dict[str, Any]] | None = None,
        lessons: list[dict[str, Any]] | None = None,
        exposure: dict[str, Any] | None = None,
        scan: dict[str, Any] | None = None,
        interval: str | None = None,
        chart_brief: dict[str, Any] | None = None,
        watchlist: dict[str, Any] | None = None,
        last_judge: dict[str, Any] | None = None,
        other_judges: dict[str, dict[str, Any]] | None = None,
        indicators: dict[str, Any] | None = None,
        indicator_memory: dict[str, Any] | None = None,
        indicator_loader: Any | None = None,
        memory_loader: Any | None = None,
        positioning_loader: Any | None = None,
        positioning: dict[str, Any] | None = None,
        smc_structure: dict[str, Any] | None = None,
        structure_loader: Any | None = None,
        fundamentals: dict[str, Any] | None = None,
        fundamentals_loader: Any | None = None,
        risk_weather: dict[str, Any] | None = None,
        risk_news_trigger: dict[str, Any] | None = None,
        risk_weather_loader: Any | None = None,
        risk_news_trigger_loader: Any | None = None,
        risk_xray_loader: Any | None = None,
        coin_inspect: dict[str, Any] | None = None,
        catalyst: dict[str, Any] | None = None,
        inspect_loader: Any | None = None,
        catalyst_loader: Any | None = None,
        row_snapshot: dict[str, Any] | None = None,
        force_why: bool = False,
        language: str | None = None,
        level: str | None = None,
        videos: dict[str, Any] | None = None,
        music: dict[str, Any] | None = None,
        video_finder: Any | None = None,
        web_search: dict[str, Any] | None = None,
        web_search_loader: Any | None = None,
    ) -> dict[str, Any]:
        text = str(message or "").strip()
        if not text:
            raise ValueError("empty chat message")
        if len(text) > self.max_message_chars:
            raise ValueError("chat message too long")

        with self._lock:
            history = self.effective_history()
            run = self.judge.chat(
                text,
                history=history,
                digest=digest,
                extra_digests=extra_digests,
                regime=regime,
                candidates=candidates,
                lessons=lessons,
                exposure=exposure,
                chart_symbol=symbol,
                interval=interval,
                chart_brief=chart_brief,
                watchlist=watchlist,
                last_judge=last_judge,
                other_judges=other_judges,
                scan=scan,
                indicators=indicators,
                indicator_memory=indicator_memory,
                indicator_loader=indicator_loader,
                memory_loader=memory_loader,
                positioning_loader=positioning_loader,
                positioning=positioning,
                smc_structure=smc_structure,
                structure_loader=structure_loader,
                fundamentals=fundamentals,
                fundamentals_loader=fundamentals_loader,
                risk_weather=risk_weather,
                risk_news_trigger=risk_news_trigger,
                risk_weather_loader=risk_weather_loader,
                risk_news_trigger_loader=risk_news_trigger_loader,
                risk_xray_loader=risk_xray_loader,
                coin_inspect=coin_inspect,
                catalyst=catalyst,
                inspect_loader=inspect_loader,
                catalyst_loader=catalyst_loader,
                row_snapshot=row_snapshot,
                force_why=force_why,
                language=language,
                level=level,
                videos=videos,
                music=music,
                video_finder=video_finder,
                web_search=web_search,
                web_search_loader=web_search_loader,
            )
            self._turns.append(list(run.new_messages))
            self._trim_turns()

            now = int(time.time() * 1000)
            reply = run.reply
            self._log.append(
                {
                    "role": "user",
                    "text": text,
                    "ts_ms": now,
                    "symbol": digest.symbol if digest is not None else None,
                    "chart_symbol": symbol,
                    "interval": interval,
                }
            )
            self._log.append(
                {
                    "role": "assistant",
                    "text": reply.reply,
                    "ts_ms": int(time.time() * 1000),
                    "symbol": reply.symbol,
                    "chart_symbol": reply.chart_symbol,
                    "interval": reply.interval,
                    "model": reply.model,
                }
            )
            self._log = self._log[-MAX_LOG_MESSAGES:]
            return {
                "reply": reply.reply,
                "model": reply.model,
                "symbol": reply.symbol,
                "chart_symbol": reply.chart_symbol,
                "interval": reply.interval,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "requests": reply.requests,
                "context_bytes": reply.context_bytes,
                "tier": int(getattr(reply, "tier", 1) or 1),
                "cached": bool(getattr(reply, "cached", False)),
                "ts_ms": int(time.time() * 1000),
            }

    def history(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._log]

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            self._log.clear()
