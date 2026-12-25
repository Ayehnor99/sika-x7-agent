"""Agent orchestrator: perception scan → Judge → Verifier → Executor → Memory.

One place wires the JEV pipeline and the autonomy ladder. The FastAPI control
plane and the CLI call into this class; the LLM never calls it directly.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from .autonomy.ladder import AutonomyController, PromotionMetrics
from .clients.binance_public import BinancePublicClient
from .clients.binance_trade import BinanceTradeClient
from .clients.exchange import PaperExchange
from .config import AppSettings
from .contracts import (
    PatternDigest,
    PatternStat,
    TradeIntent,
    Verdict,
    digest_hash,
)
from .execute.executor import Executor
from .fundamentals import FundamentalsService
from .fundamentals import normalize_symbol as normalize_fundamentals_symbol
from .indicators import positioning_period_for, summarize_indicator_memory
from .judge.agent import Judge, ModelSwitchBody, model_slug
from .judge.chat import ChatSession
from .market_data import VALID_INTERVALS, MarketData
from .memory.ledger import Ledger
from .memory.reflector import Reflector
from .memory.stats import edge_lcb
from .perception.service import PerceptionService, normalize_symbol
from .risk_intel import RiskIntel, render_text
from .risk_intel import compact_json as risk_compact_json
from .risk_intel import normalize_symbol as normalize_risk_symbol
from .third_eye import ThirdEyeScanner
from .ui_state import build_radar_state
from .verify.sizing import build_intent
from .voice import VoiceService


def _now_ms() -> int:
    return int(time.time() * 1000)


class AgentService:
    def __init__(
        self,
        *,
        settings: AppSettings,
        ledger: Ledger,
        perception: PerceptionService,
        judge: Judge,
        executor: Executor,
        autonomy: AutonomyController,
        reflector: Reflector | None = None,
        fundamentals: FundamentalsService | None = None,
        voice: VoiceService | None = None,
    ):
        if settings.execution_mode == "live" and not settings.allow_live_trading:
            raise ValueError("live trading is disabled; set SIKA_ALLOW_LIVE_TRADING=1 explicitly")
        self.settings = settings
        self.ledger = ledger
        self.perception = perception
        self.judge = judge
        self.executor = executor
        self.autonomy = autonomy
        self.reflector = reflector or Reflector(ledger)
        self.fundamentals = fundamentals
        self.voice = voice or VoiceService(settings, script_writer=self.voice_script)
        self.chat_session = ChatSession(
            judge,
            max_turns=settings.chat_history_turns,
            max_message_chars=settings.chat_max_message_chars,
        )
        self._risk_lock = threading.RLock()
        self._risk_engines: dict[int, tuple[Any, RiskIntel]] = {}
        self._risk_default_md: Any | None = None
        self._third_eye_lock = threading.RLock()
        self._third_eye_engines: dict[int, tuple[Any, ThirdEyeScanner]] = {}
        self._third_eye_default_md: Any | None = None
        try:
            from . import news_catalyst_tool as nct

            kw: dict[str, Any] = {}
            if settings.catalyst_db_path:
                kw["db_path"] = settings.catalyst_db_path
            if settings.tavily_api_key is not None:
                kw["tavily_api_key"] = settings.tavily_api_key.get_secret_value()
            if settings.tavily_max_daily_calls != 25 or settings.tavily_api_key is not None:
                kw["tavily_max_daily"] = settings.tavily_max_daily_calls
            if kw:
                nct.configure_catalyst(**kw)
        except Exception:  # noqa: BLE001 - catalyst cache is optional
            pass
        try:
            from . import video_pulse_tool as vpt

            if settings.video_pulse_db_path:
                video_db = settings.video_pulse_db_path
            elif ":memory:" in str(settings.db_path):
                video_db = ":memory:"
            else:
                video_db = str(
                    Path(settings.db_path).expanduser().resolve().parent / "video_pulse.db"
                )
            planner_model = (
                settings.judge_model.split(":", 1)[1]
                if str(settings.judge_model).startswith("openrouter:")
                else ""
            )
            vpt.configure_video_pulse(
                db_path=video_db,
                youtube_api_key=(
                    settings.youtube_api_key.get_secret_value()
                    if settings.youtube_api_key is not None
                    else ""
                ),
                yt_max_daily_search=settings.yt_max_daily_search,
                tavily_api_key=(
                    settings.tavily_api_key.get_secret_value()
                    if settings.tavily_api_key is not None
                    else ""
                ),
                planner_api_key=(
                    settings.openrouter_api_key.get_secret_value()
                    if settings.openrouter_api_key is not None
                    else ""
                ),
                planner_api_base=settings.openrouter_api_base,
                planner_model=planner_model,
            )
        except Exception:  # noqa: BLE001 - media cache is optional
            pass

    @classmethod
    def from_settings(
        cls, settings: AppSettings | None = None, *, model_override: Any | None = None
    ) -> AgentService:
        settings = settings or AppSettings.from_env()
        if settings.execution_mode == "live" and not settings.allow_live_trading:
            raise ValueError("live trading is disabled; set SIKA_ALLOW_LIVE_TRADING=1 explicitly")
        ledger_key = (
            settings.audit_hmac_key.get_secret_value()
            if settings.audit_hmac_key is not None
            else None
        )
        ledger = Ledger(settings.db_path, audit_key=ledger_key)
        client = BinancePublicClient(settings.public_base_url)
        perception = PerceptionService(client, strategy=settings.strategy)
        judge = Judge(
            model_spec=settings.judge_model,
            fallbacks=settings.fallbacks,
            model_override=model_override,
            max_tokens=settings.judge_max_tokens,
            chat_max_tokens=settings.chat_max_tokens,
            max_chat_chars=settings.chat_max_message_chars,
        )
        if settings.execution_mode == "paper":
            exchange: Any = PaperExchange()
            starting_equity = settings.paper_equity
        else:
            if settings.trade_api_key is None or settings.trade_api_secret is None:
                raise ValueError("trade API key/secret required for testnet/live mode")
            exchange = BinanceTradeClient(
                api_key=settings.trade_api_key.get_secret_value(),
                api_secret=settings.trade_api_secret.get_secret_value(),
                base_url=settings.trade_base_url,
                mode="testnet" if settings.execution_mode == "testnet" else "live",
            )
            starting_equity = settings.paper_equity
        autonomy = AutonomyController(ledger)
        executor = Executor(
            ledger=ledger,
            exchange=exchange,
            limits=settings.limits,
            strategy=settings.strategy,
            starting_equity=starting_equity,
            autonomy=autonomy,
        )
        return cls(
            settings=settings,
            ledger=ledger,
            perception=perception,
            judge=judge,
            executor=executor,
            autonomy=autonomy,
            fundamentals=FundamentalsService.from_settings(settings),
        )

    # -- context helpers ---------------------------------------------------
    def _compact_candidates(self, candidates: list[Any]) -> list[dict[str, Any]]:
        return [
            {
                "symbol": c.symbol,
                "side": c.side,
                "trigger": c.trigger,
                "score": round(c.score, 3),
                "z_closed": round(c.z_closed, 3),
                "z_live": round(c.z_live, 3),
                "beta": round(c.beta, 3),
                "funding_8h_pct": round(c.funding_8h_pct, 5),
                "atr_pct": round(c.atr / c.price * 100.0, 2) if c.price > 0 else 0.0,
                "dvol_24h_musd": round(c.dvol_24h / 1_000_000.0, 2),
            }
            for c in candidates[: self.settings.limits.max_candidates_per_cycle]
        ]

    def _lessons_context(self, limit: int = 5) -> list[dict[str, Any]]:
        lessons = [*self.ledger.list_lessons(status="active"), *self.ledger.list_lessons(status="candidate")]
        seen: set[int] = set()
        out: list[dict[str, Any]] = []
        for ls in lessons:
            if ls.id in seen:
                continue
            seen.add(ls.id)
            out.append(ls.model_dump())
            if len(out) >= limit:
                break
        return out

    def _exposure_context(self, now_ms: int) -> dict[str, Any]:
        b = self.executor.book(data_age_s=self.perception.data_age_s(now_ms), now_ms=now_ms)
        return {
            "open_positions": b.open_positions,
            "open_symbols": b.open_symbols,
            "equity": round(b.equity, 2),
            "beta_notional": round(b.beta_notional, 2),
            "day_pnl_pct": round(b.day_pnl_pct, 3),
            "autonomy": self.autonomy.name,
            "killed": b.killed,
        }

    def _digest_with_memory(self, symbol: str) -> PatternDigest:
        base = self.perception.digest_for(symbol)
        stat = self.ledger.get_pattern_stat(base.fingerprint)
        edge = edge_lcb(stat) if stat is not None else None
        if edge is None:
            return base
        return self.perception.digest_for(symbol, memory_edge=edge)

    @staticmethod
    def _safe_json(raw: Any) -> Any:
        if isinstance(raw, (dict, list)):
            return raw
        if not raw:
            return None
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _round_sig(value: Any, digits: int = 4) -> Any:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return value
        if value != value or value in (float("inf"), float("-inf")):
            return None
        try:
            return float(f"{float(value):.{digits}g}")
        except (TypeError, ValueError):
            return value

    def _judge_decision_brief(self, row: dict[str, Any]) -> dict[str, Any] | None:
        verdict = self._safe_json(row.get("verdict_json"))
        if not isinstance(verdict, dict):
            return None
        digest = self._safe_json(row.get("digest_json"))
        digest = digest if isinstance(digest, dict) else {}
        intent = self._safe_json(row.get("intent_json"))
        gates = row.get("gate_failures")
        if isinstance(gates, str):
            gates = self._safe_json(gates)
        out: dict[str, Any] = {
            "found": True,
            "decision_id": row.get("id"),
            "symbol": row.get("symbol"),
            "ts_ms": row.get("ts_ms"),
            "status": row.get("status"),
            "model": row.get("model"),
            "action": verdict.get("action"),
            "confidence": self._round_sig(verdict.get("confidence"), 3),
            "evidence": list(verdict.get("evidence") or []),
            "reason": verdict.get("reason"),
            "gate_failures": list(gates) if isinstance(gates, list) else [],
        }
        if isinstance(intent, dict):
            trimmed = {
                k: self._round_sig(intent.get(k), 6 if k in ("entry_px", "stop_px") else 4)
                for k in ("symbol", "side", "entry_px", "stop_px", "qty", "notional", "risk_pct")
                if intent.get(k) is not None
            }
            if trimmed:
                out["intent"] = trimmed
        facts: dict[str, Any] = {}
        for k in (
            "regime",
            "residual_z",
            "beta",
            "corr60",
            "funding_8h_pct",
            "atr_pct",
            "stop_dist_pct",
            "dvol_24h_musd",
            "vol_ratio_7d",
            "chg_24h_pct",
            "range_pos_7d",
            "structure",
        ):
            v = digest.get(k)
            if v is None:
                continue
            facts[k] = self._round_sig(v, 4) if isinstance(v, float) else v
        if facts:
            out["digest_facts"] = facts
        return out

    def _judge_context(
        self, *, chart_symbol: str | None
    ) -> tuple[dict[str, Any] | None, dict[str, dict[str, Any]]]:
        newest: dict[str, dict[str, Any]] = {}
        for row in self.ledger.recent_decisions(limit=60):
            sym = str(row.get("symbol") or "").upper()
            if not sym or sym in newest:
                continue
            brief = self._judge_decision_brief(row)
            if brief is not None:
                newest[sym] = brief
            if len(newest) >= 6:
                break
        if chart_symbol:
            last = newest.pop(chart_symbol, None)
        elif newest:
            first = next(iter(newest))
            last = newest.pop(first)
        else:
            last = None
        return last, newest

    _WATCHLIST_COLUMNS = (
        "coin",
        "live_px",
        "z_24h",
        "z_24h_live",
        "c10",
        "c30",
        "beta",
        "rs_7d",
        "fund_8h_pct",
    )
    _DECOUPLED_COLUMNS = ("coin", "corr10", "pct_7d", "vol_m", "type")

    def _watchlist_context(self, *, now_ms: int) -> dict[str, Any]:
        """Core Watchlist + decoupled-avoid rows, encoded columnar to stay tiny."""
        try:
            state = self.terminal_state(now_ms=now_ms)
        except Exception:  # noqa: BLE001 - copilot context degrades gracefully
            return {
                "available": False,
                "count": 0,
                "columns": list(self._WATCHLIST_COLUMNS),
                "items": [],
                "decoupled_count": 0,
                "decoupled_columns": list(self._DECOUPLED_COLUMNS),
                "decoupled_avoid": [],
            }
        items: list[list[Any]] = []
        for row in state.get("watchlist") or []:
            if not isinstance(row, dict):
                continue
            items.append(
                [
                    self._round_sig(row.get(k), 4) if isinstance(row.get(k), float) else row.get(k)
                    for k in self._WATCHLIST_COLUMNS
                ]
            )
        avoid: list[list[Any]] = []
        for row in state.get("uncorr_avoid") or []:
            if not isinstance(row, dict):
                continue
            avoid.append(
                [
                    self._round_sig(row.get(k), 4) if isinstance(row.get(k), float) else row.get(k)
                    for k in self._DECOUPLED_COLUMNS
                ]
            )
        return {
            "available": True,
            "count": len(items),
            "columns": list(self._WATCHLIST_COLUMNS),
            "items": items,
            "decoupled_count": len(avoid),
            "decoupled_columns": list(self._DECOUPLED_COLUMNS),
            "decoupled_avoid": avoid,
        }

    @staticmethod
    def _chart_brief_context(
        symbol: str | None, interval: str | None, market_data: Any, now_ms: int
    ) -> dict[str, Any] | None:
        if not symbol or not interval:
            return None
        if market_data is None or not hasattr(market_data, "chart_brief"):
            return {
                "symbol": symbol,
                "interval": interval,
                "available": False,
                "reason": "market_data_unavailable",
            }
        try:
            brief = market_data.chart_brief(symbol, interval, now_ms=now_ms)
        except Exception as e:  # noqa: BLE001 - tell the model why facts are missing
            return {
                "symbol": symbol,
                "interval": interval,
                "available": False,
                "reason": "chart_brief_failed",
                "error": type(e).__name__,
            }
        if not isinstance(brief, dict):
            return {
                "symbol": symbol,
                "interval": interval,
                "available": False,
                "reason": "chart_brief_unavailable",
            }
        out = dict(brief)
        out.setdefault("symbol", symbol)
        out.setdefault("interval", interval)
        return out

    def _indicator_context(
        self, symbol: str | None, interval: str | None, market_data: Any, now_ms: int
    ) -> dict[str, Any] | None:
        if not symbol or not interval:
            return None
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        if market_data is None or not hasattr(market_data, "indicator_bundle"):
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "market_data_unavailable",
            }
        try:
            bundle = market_data.indicator_bundle(sym, iv, now_ms=now_ms)
            if isinstance(bundle, tuple) and len(bundle) == 2:
                snapshot, memory_rows = bundle
            else:
                snapshot, memory_rows = bundle, []
        except Exception as e:  # noqa: BLE001 - tell the model why facts are missing
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "indicators_failed",
                "error": type(e).__name__,
            }
        if not isinstance(snapshot, dict):
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "indicators_unavailable",
            }
        if isinstance(memory_rows, list) and memory_rows:
            try:
                self.ledger.record_indicator_memory(
                    sym, iv, memory_rows, recorded_ms=now_ms
                )
            except Exception as e:  # noqa: BLE001 - memory write must not break chat
                self.ledger.add_audit(
                    "indicator_memory_failed", {"error": type(e).__name__}
                )
        return dict(snapshot)

    def _indicator_memory_context(
        self, symbol: str, interval: str, *, limit: int = 5
    ) -> dict[str, Any]:
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        lim = max(1, min(10, int(limit)))
        # Fetch one extra older bar so the 5-bar RSI change is exact.
        rows = self.ledger.list_indicator_memory(sym, iv, limit=lim + 1)
        summary = self.ledger.indicator_memory_summary(sym, iv)
        return summarize_indicator_memory(
            rows, summary, symbol=sym, interval=iv, limit=lim
        )

    def _smc_structure_context(
        self,
        symbol: str | None,
        interval: str | None,
        market_data: Any,
        now_ms: int,
    ) -> dict[str, Any] | None:
        if not symbol or not interval:
            return None
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        if market_data is None or not hasattr(market_data, "smc_structure"):
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "market_data_unavailable",
            }
        try:
            res = market_data.smc_structure(sym, iv, now_ms=now_ms)
        except Exception as e:  # noqa: BLE001 - tell the model why facts are missing
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "structure_failed",
                "error": type(e).__name__,
            }
        if not isinstance(res, dict):
            return {
                "symbol": sym,
                "interval": iv,
                "available": False,
                "reason": "structure_unavailable",
            }
        return dict(res)

    def _positioning_context(
        self,
        symbol: str,
        period: str | None,
        market_data: Any,
        chart_interval: str | None,
    ) -> dict[str, Any]:
        sym = str(symbol).strip().upper()
        p = str(period).strip().lower() if period else positioning_period_for(chart_interval)
        if market_data is None or not hasattr(market_data, "positioning"):
            return {
                "symbol": sym,
                "period": p,
                "available": False,
                "reason": "market_data_unavailable",
            }
        try:
            res = market_data.positioning(sym, p)
        except Exception as e:  # noqa: BLE001
            return {
                "symbol": sym,
                "period": p,
                "available": False,
                "reason": "positioning_failed",
                "error": type(e).__name__,
            }
        if not isinstance(res, dict):
            return {
                "symbol": sym,
                "period": p,
                "available": False,
                "reason": "positioning_unavailable",
            }
        return dict(res)

    def market_indicators(
        self,
        symbol: str,
        interval: str,
        *,
        market_data: Any = None,
        now_ms: int | None = None,
    ) -> dict[str, Any]:
        """Read-only indicator snapshot; also advances RSI/indicator memory."""
        now = _now_ms() if now_ms is None else int(now_ms)
        sym = str(symbol).strip().upper()
        snap = self._indicator_context(sym, interval, market_data, now)
        if snap is None:
            return {
                "symbol": sym,
                "interval": interval,
                "available": False,
                "reason": "indicators_unavailable",
            }
        return snap

    def market_structure(
        self,
        symbol: str,
        interval: str,
        *,
        market_data: Any = None,
        now_ms: int | None = None,
    ) -> dict[str, Any]:
        """Read-only closed-bar SMC structure (OB/FVG/EQH/EQL/BOS/CHoCH)."""
        now = _now_ms() if now_ms is None else int(now_ms)
        sym = str(symbol).strip().upper()
        res = self._smc_structure_context(sym, interval, market_data, now)
        if res is None:
            return {
                "symbol": sym,
                "interval": interval,
                "available": False,
                "reason": "structure_unavailable",
            }
        return res

    def _fundamentals_context(
        self,
        symbol: str,
        move_pct: float | None = None,
        *,
        deep: bool = False,
    ) -> dict[str, Any]:
        sym = normalize_fundamentals_symbol(symbol)
        svc = self.fundamentals
        if svc is None:
            return {
                "available": False,
                "symbol": sym,
                "reason": "fundamentals_unavailable",
            }
        try:
            res = svc.check(sym, move_pct=move_pct, deep=bool(deep))
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001 - report factual failure, no secrets
            return {
                "available": False,
                "symbol": sym,
                "reason": "fundamentals_failed",
                "error": type(e).__name__,
            }
        if not isinstance(res, dict):
            return {
                "available": False,
                "symbol": sym,
                "reason": "fundamentals_unavailable",
            }
        out = dict(res)
        out.setdefault("available", True)
        return out

    def market_fundamentals(
        self,
        symbol: str,
        *,
        move_pct: float | None = None,
        deep: bool = False,
    ) -> dict[str, Any]:
        """Read-only why-is-it-moving catalyst/news brief for one USDT perpetual."""
        sym = normalize_fundamentals_symbol(symbol)
        res = self._fundamentals_context(sym, move_pct, deep=deep)
        self.ledger.add_audit(
            "fundamentals_check",
            {
                "symbol": sym,
                "available": bool(res.get("available")),
                "status": res.get("status"),
                "trade_gate": res.get("trade_gate"),
                "reason": res.get("reason"),
            },
        )
        return res

    def market_indicator_memory(
        self, symbol: str, interval: str, *, limit: int = 20
    ) -> dict[str, Any]:
        """Persisted indicator memory rows + aggregate summary for one symbol/TF."""
        sym = str(symbol).strip().upper()
        lim = max(1, min(500, int(limit)))
        return {
            "symbol": sym,
            "interval": interval,
            "summary": self.ledger.indicator_memory_summary(sym, interval),
            "recent": self.ledger.list_indicator_memory(sym, interval, limit=lim),
        }

    # -- risk-intel engine (lazy, shared cache per MarketData) -------------
    def risk_intel(self, market_data: Any = None) -> RiskIntel | None:
        """Return a lazily created RiskIntel sharing its cache per MarketData."""
        md = market_data
        if md is None:
            client = getattr(self.perception, "client", None)
            if client is None or not hasattr(client, "request"):
                return None
            with self._risk_lock:
                if self._risk_default_md is None:
                    self._risk_default_md = MarketData(client)
                md = self._risk_default_md
        if not hasattr(md, "klines"):
            return None
        with self._risk_lock:
            hit = self._risk_engines.get(id(md))
            if hit is not None and hit[0] is md:
                return hit[1]
            engine = RiskIntel(
                md,
                wake_journal_path=self.settings.wake_journal_db_path,
            )
            self._risk_engines[id(md)] = (md, engine)
            if len(self._risk_engines) > 4:
                oldest = next(iter(self._risk_engines))
                if oldest != id(md):
                    self._risk_engines.pop(oldest, None)
            return engine

    def market_weather(self, *, market_data: Any = None) -> dict[str, Any]:
        """4h Market Weather snapshot (cached 30m); context only, never a signal."""
        engine = self.risk_intel(market_data)
        if engine is None:
            raise RuntimeError("market_data_unavailable")
        res = engine.get_market_weather()
        self.ledger.add_audit(
            "risk_weather",
            {
                "regime": res.get("regime"),
                "ar3_pct6m": res.get("ar3_pct6m"),
                "spike_gate": res.get("spike_gate"),
                "core_n": res.get("core_n"),
                "movers": len(res.get("catalyst_watch") or []),
            },
        )
        return res

    def market_news_trigger(
        self,
        *,
        min_abs_z: float = 3.0,
        min_vol_z: float = 1.0,
        consume: bool = False,
        market_data: Any = None,
    ) -> dict[str, Any]:
        """News-analyzer wake gate. GET routes pass consume=False (no cooldown side effect)."""
        engine = self.risk_intel(market_data)
        if engine is None:
            raise RuntimeError("market_data_unavailable")
        res = engine.check_news_trigger(min_abs_z, min_vol_z, consume=bool(consume))
        self.ledger.add_audit(
            "risk_news_trigger",
            {
                "wake_llm": bool(res.get("wake_llm")),
                "reason": str(res.get("reason") or "")[:80],
                "targets": len(res.get("targets") or []),
                "consume": bool(consume),
            },
        )
        return res

    def third_eye_scan(
        self,
        *,
        symbol: str | None = None,
        limit: int = 10,
        market_data: Any = None,
    ) -> dict[str, Any]:
        """Independent 3rd Eye intra-bar surge/dump scan (does not alter Risk Intel)."""
        md = market_data
        if md is None:
            client = getattr(self.perception, "client", None)
            if client is None or not hasattr(client, "request"):
                return {"available": False, "reason": "market_data_unavailable", "spikes": []}
            with self._third_eye_lock:
                if self._third_eye_default_md is None:
                    self._third_eye_default_md = MarketData(client)
                md = self._third_eye_default_md
        if not hasattr(md, "klines"):
            return {"available": False, "reason": "market_data_unavailable", "spikes": []}
        with self._third_eye_lock:
            hit = self._third_eye_engines.get(id(md))
            if hit is not None and hit[0] is md:
                scanner = hit[1]
            else:
                scanner = ThirdEyeScanner(md)
                self._third_eye_engines[id(md)] = (md, scanner)
                if len(self._third_eye_engines) > 4:
                    oldest = next(iter(self._third_eye_engines))
                    if oldest != id(md):
                        self._third_eye_engines.pop(oldest, None)
        res = scanner.scan(focus_symbol=symbol, limit=limit)
        self.ledger.add_audit(
            "third_eye_scan",
            {
                "focus": str(symbol or "").upper()[:24],
                "scanned": int(res.get("scanned", 0) or 0),
                "flagged": int(res.get("flagged", 0) or 0),
                "top": (res.get("spikes") or [{}])[0].get("symbol") if res.get("spikes") else None,
            },
        )
        return res

    def market_xray(
        self,
        positions_usd: dict[str, float],
        *,
        equity_usd: float | None = None,
        daily_dd_limit_pct: float | None = None,
        market_data: Any = None,
    ) -> dict[str, Any]:
        """Portfolio Risk X-Ray + exact BTC hedge; returns {result, text}."""
        engine = self.risk_intel(market_data)
        if engine is None:
            res: dict[str, Any] = {"error": "market_data_unavailable"}
        else:
            res = engine.analyze_portfolio(
                positions_usd,
                equity_usd=equity_usd,
                daily_dd_limit_pct=daily_dd_limit_pct,
            )
        meta: dict[str, Any]
        if "error" in res:
            meta = {"ok": False, "error": str(res.get("error") or "")[:120]}
        else:
            hedge = res.get("hedge") or {}
            meta = {
                "ok": True,
                "n_coins": res.get("n_coins"),
                "method": res.get("method"),
                "true_bets": res.get("true_bets"),
                "gross": res.get("gross"),
                "hedge_action": hedge.get("action"),
                "hedge_usd": hedge.get("usd"),
                "var_cut_pct": hedge.get("var_cut%"),
            }
        self.ledger.add_audit("risk_xray", meta)
        return {"result": res, "text": render_text(res), "audit": meta}

    @staticmethod
    def _norm_risk_symbol(symbol: str) -> str:
        raw = str(symbol or "").strip().upper()
        if not raw or not raw.replace("/", "").replace("-", "").replace("_", "").isalnum():
            raise ValueError("invalid_symbol")
        sym = normalize_risk_symbol(raw)
        if not (3 <= len(sym) <= 24 and sym.endswith("USDT")):
            raise ValueError("invalid_symbol")
        return sym

    def risk_inspect(self, symbol: str, *, market_data: Any = None) -> dict[str, Any]:
        sym = self._norm_risk_symbol(symbol)
        engine = self.risk_intel(market_data)
        if engine is None:
            raise RuntimeError("market_data_unavailable")
        res = engine.inspect_coin(sym)
        self.ledger.add_audit(
            "risk_inspect",
            {
                "symbol": sym,
                "tier": res.get("tier"),
                "flow": res.get("flow"),
                "flags": len(res.get("flags") or []),
            },
        )
        return res

    def risk_catalyst(self, symbol: str) -> dict[str, Any]:
        sym = self._norm_risk_symbol(symbol)
        coin = sym[:-4]
        from . import news_catalyst_tool as nct

        payload = nct.fetch_catalyst_context(coin, include_web=True)
        self.ledger.add_audit(
            "risk_catalyst",
            {
                "coin": coin,
                "web_used": bool(payload.get("web_used")),
                "catalysts": len(payload.get("catalysts") or []),
            },
        )
        return payload

    def inspect_coin(self, symbol: str, *, market_data: Any = None) -> dict[str, Any]:
        """Alias for the deterministic 15m-cached single-coin inspect card."""
        return self.risk_inspect(symbol, market_data=market_data)

    def risk_weather(self, *, market_data: Any = None) -> dict[str, Any]:
        return self.market_weather(market_data=market_data)

    def risk_news_gate(
        self,
        *,
        min_abs_z: float = 3.0,
        min_vol_z: float = 1.0,
        consume: bool = False,
        market_data: Any = None,
    ) -> dict[str, Any]:
        return self.market_news_trigger(
            min_abs_z=min_abs_z,
            min_vol_z=min_vol_z,
            consume=bool(consume),
            market_data=market_data,
        )

    def risk_xray(
        self,
        positions_usd: dict[str, float],
        *,
        equity_usd: float | None = None,
        daily_dd_limit_pct: float | None = None,
        market_data: Any = None,
    ) -> dict[str, Any]:
        return self.market_xray(
            positions_usd,
            equity_usd=equity_usd,
            daily_dd_limit_pct=daily_dd_limit_pct,
            market_data=market_data,
        )

    def wake_journal(self, *, limit: int = 100) -> list[dict[str, Any]]:
        """Most recent wake-gate journal rows (SQLite WAL, deterministic)."""
        from .risk_intel import read_wake_journal_rows

        return read_wake_journal_rows(self.settings.wake_journal_db_path, limit=limit)

    def _deterministic_why(
        self,
        coin: str,
        inspect: dict[str, Any],
        catalyst: dict[str, Any],
        row_snapshot: dict[str, Any] | None = None,
    ) -> str:
        cats = catalyst.get("catalysts") if isinstance(catalyst, dict) else None
        if isinstance(cats, list) and cats:
            c = cats[0] if isinstance(cats[0], dict) else {}
            title = str(c.get("title") or "").strip()
            src = str(c.get("src") or "").strip()
            date = str(c.get("date") or "undated").strip()
            if date == "undated" or not date:
                driver = f"{title} ({src}; undated — not breaking news)"
            else:
                driver = f"{title} ({src}; {date})"
        else:
            driver = "No confirmed public catalyst found — likely perp flow/liquidation."

        def _v(key: str, suffix: str = "") -> str:
            val = inspect.get(key)
            if val is None or val == "":
                return "n/a"
            if isinstance(val, bool):
                return str(val).lower()
            return f"{val}{suffix}"

        flow = str(inspect.get("flow") or "unknown")
        flags = inspect.get("flags")
        flags_txt = ", ".join(str(x) for x in flags) if isinstance(flags, list) and flags else "none"
        z_snap = row_snapshot.get("z") if isinstance(row_snapshot, dict) and row_snapshot.get("z") is not None else None
        z_txt = _v("z4h") if inspect.get("z4h") is not None else (str(z_snap) if z_snap is not None else "n/a")
        lines = [
            f"- Driver: {driver}",
            (
                f"- Flow Type: {flow}; OI 1b {_v('oi1b%', '%')}, OI 3b {_v('oi3b%', '%')}, "
                f"funding {_v('fund_bp', 'bp')}, daily cost {_v('daily_fund_cost%', '%')}."
            ),
            (
                f"- BTC Link: beta {_v('beta_btc')}, C10 {_v('c10')}, C30 {_v('c30')}, "
                f"corr_break {_v('corr_break')}, resid4h {_v('resid4h%', '%')}, z4h {z_txt}."
            ),
            (
                f"- Risk Trap: {flags_txt}; R4h {_v('r4h%', '%')}, volZ {_v('volZ')}. "
                "Research context only — not a trade signal."
            ),
        ]
        return "\n".join(lines)

    def risk_why(
        self,
        symbol: str,
        *,
        row_snapshot: dict[str, Any] | None = None,
        market_data: Any = None,
    ) -> dict[str, Any]:
        """Cached single-turn Why? card: prefetch inspect+catalyst, 1 LLM call max."""
        sym = self._norm_risk_symbol(symbol)
        coin = sym[:-4]
        engine = self.risk_intel(market_data)
        if engine is None:
            raise RuntimeError("market_data_unavailable")
        inspect = engine.inspect_coin(sym)
        catalyst = self.risk_catalyst(sym)
        from . import news_catalyst_tool as nct

        z_for_key = inspect.get("z4h")
        if z_for_key is None and isinstance(row_snapshot, dict):
            z_for_key = row_snapshot.get("z", row_snapshot.get("z4h"))
        cached_summary = nct.get_cached_summary(coin, catalyst, z_for_key)
        if isinstance(cached_summary, dict) and isinstance(cached_summary.get("summary"), str):
            summary = cached_summary["summary"]
            approx = int(
                cached_summary.get("approx_tokens")
                or self._approx_card_tokens(summary, inspect, catalyst)
            )
            self.ledger.add_audit(
                "risk_why",
                {
                    "symbol": sym,
                    "tier": 2,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cached": True,
                    "approx_tokens": approx,
                },
            )
            return {
                "symbol": coin,
                "ticker": sym,
                "summary": summary,
                "inspect": inspect,
                "catalyst": catalyst,
                "cached": True,
                "approx_tokens": approx,
            }

        prompt_tokens = 0
        completion_tokens = 0
        fallback_reason: str | None = None
        summary = ""
        if not nct.tavily_available():
            fallback_reason = "tavily_unavailable"
            summary = self._deterministic_why(coin, inspect, catalyst, row_snapshot)
        else:
            try:
                run = self.judge.why_summary(
                    sym,
                    inspect=inspect,
                    catalyst=catalyst,
                    row_snapshot=row_snapshot,
                )
                summary = str(run.reply.reply).strip()
                prompt_tokens = int(run.reply.input_tokens or 0)
                completion_tokens = int(run.reply.output_tokens or 0)
                if not summary:
                    raise ValueError("empty_summary")
            except Exception as e:  # noqa: BLE001 - deterministic fallback on timeout/provider failure
                fallback_reason = type(e).__name__
                summary = self._deterministic_why(coin, inspect, catalyst, row_snapshot)
                prompt_tokens = 0
                completion_tokens = 0

        approx = self._approx_card_tokens(summary, inspect, catalyst)
        try:
            nct.set_cached_summary(
                coin,
                catalyst,
                z_for_key,
                {"summary": summary, "approx_tokens": approx},
            )
        except Exception:  # noqa: BLE001
            pass
        audit_payload: dict[str, Any] = {
            "symbol": sym,
            "tier": 2,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cached": False,
            "approx_tokens": approx,
        }
        if fallback_reason:
            audit_payload["fallback"] = fallback_reason[:60]
        self.ledger.add_audit("risk_why", audit_payload)
        return {
            "symbol": coin,
            "ticker": sym,
            "summary": summary,
            "inspect": inspect,
            "catalyst": catalyst,
            "cached": False,
            "approx_tokens": approx,
        }

    @staticmethod
    def _approx_card_tokens(summary: str, inspect: dict[str, Any], catalyst: dict[str, Any]) -> int:
        raw = str(summary or "") + risk_compact_json(inspect) + risk_compact_json(catalyst)
        return max(1, len(raw) // 4)

    # -- btc_lord media card: Video Pulse + music ------------------------------
    def video_status(self) -> dict[str, Any]:
        from . import video_pulse_tool as vpt

        out = vpt.get_yt_usage_today()
        out["stations"] = vpt.music_stations()
        return out

    def video_feed(self, *, mode: str = "all", limit: int = 12) -> dict[str, Any]:
        from . import video_pulse_tool as vpt

        return vpt.get_pulse_feed(limit=limit, mode=mode if mode in ("all", "live", "brief") else "all")

    def video_refresh(self) -> dict[str, Any]:
        from . import video_pulse_tool as vpt

        res = vpt.refresh_desk_feed()
        self.ledger.add_audit(
            "video_refresh",
            {
                "ok": bool(res.get("ok")),
                "added": int(res.get("added") or 0),
                "discovered": int(res.get("discovered") or 0),
            },
        )
        return res

    def video_search(
        self,
        query: str,
        *,
        coin: str | None = None,
        fire_tavily: bool = False,
        force_youtube: bool = False,
        max_results: int = 6,
    ) -> dict[str, Any]:
        from . import video_pulse_tool as vpt

        res = vpt.manual_search(
            query=query,
            coin=coin,
            fire_tavily=bool(fire_tavily),
            force_youtube=bool(force_youtube),
            max_results=max_results,
        )
        self.ledger.add_audit(
            "video_search",
            {
                "src": str(res.get("src") or "")[:24],
                "videos": len(res.get("videos") or []),
                "tavily": bool(fire_tavily),
            },
        )
        return res

    def video_music(self, query: str = "", *, max_results: int = 8) -> dict[str, Any]:
        from . import video_pulse_tool as vpt

        res = vpt.music_search(query, max_results=max_results)
        self.ledger.add_audit(
            "video_music",
            {
                "src": str(res.get("src") or "")[:24],
                "videos": len(res.get("videos") or []),
                "ok": bool(res.get("ok")),
            },
        )
        return res

    def start_video_warmup(self) -> threading.Thread | None:
        """Best-effort initial Video Pulse desk refresh + 30 min poller."""
        if not self.settings.video_warmup:
            return None
        try:
            from . import video_pulse_tool as vpt

            if not vpt.YT_API_KEY:
                return None
        except Exception:  # noqa: BLE001
            return None

        def _run() -> None:
            try:
                from . import video_pulse_tool as vpt

                res = vpt.refresh_desk_feed()
                vpt.start_background_poller()
                self.ledger.add_audit(
                    "video_warmup",
                    {"ok": bool(res.get("ok")), "added": int(res.get("added") or 0)},
                )
            except Exception as e:  # noqa: BLE001 - warmup is best-effort
                try:
                    self.ledger.add_audit("video_warmup_failed", {"error": type(e).__name__})
                except Exception:  # noqa: BLE001
                    pass

        th = threading.Thread(target=_run, name="video-pulse-warmup", daemon=True)
        th.start()
        return th

    def start_risk_warmup(self) -> threading.Thread | None:
        """Non-blocking daemon warmup for RSS + optional Binance announcements."""
        if not self.settings.risk_warmup:
            return None

        def _run() -> None:
            rss_added = 0
            try:
                from . import news_catalyst_tool as nct

                rss_added = int(nct.refresh_rss_feeds(force=True) or 0)
                api_key = (
                    self.settings.binance_api_key.get_secret_value()
                    if self.settings.binance_api_key is not None
                    else os.getenv("BINANCE_API_KEY", "")
                )
                api_secret = (
                    self.settings.binance_api_secret.get_secret_value()
                    if self.settings.binance_api_secret is not None
                    else os.getenv("BINANCE_API_SECRET", "")
                )
                if api_key and api_secret:
                    nct.start_binance_announcements_listener(api_key, api_secret)
            except Exception as e:  # noqa: BLE001 - warmup is best-effort
                try:
                    self.ledger.add_audit("risk_warmup_failed", {"error": type(e).__name__})
                except Exception:
                    pass
            else:
                try:
                    self.ledger.add_audit("risk_warmup", {"rss_added": rss_added})
                except Exception:
                    pass

        th = threading.Thread(target=_run, name="risk-intel-warmup", daemon=True)
        th.start()
        return th

    # -- JEV single symbol -------------------------------------------------
    def evaluate_symbol(
        self,
        symbol: str,
        *,
        now_ms: int | None = None,
        auto_execute: bool = False,
        _candidates: list[Any] | None = None,
    ) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        candidates = (
            _candidates
            if _candidates is not None
            else self.perception.candidates(
                open_symbols=set(self.executor.book(data_age_s=0, now_ms=now).open_symbols),
                limit=self.settings.limits.max_candidates_per_cycle,
            )
        )
        compact = self._compact_candidates(candidates)
        digest = self._digest_with_memory(symbol)
        btc_state = self.perception.btc_state()
        regime_ctx = {k: btc_state.get(k) for k in ("regime", "closed_px", "ema20", "ema60", "live_px")}
        outcome = self.judge.judge_detailed(
            digest,
            regime=regime_ctx,
            candidates=compact,
            lessons=self._lessons_context(),
            exposure=self._exposure_context(now),
        )
        verdict = outcome.verdict

        entry_px = self.perception.live_price(symbol)
        intent: TradeIntent | None = None
        if verdict.action in ("ENTER_LONG", "ENTER_SHORT") and entry_px:
            risk_scale = self.autonomy.risk_scale if self.autonomy.risk_scale > 0 else 1.0
            intent = build_intent(
                digest,
                verdict,
                entry_px=float(entry_px),
                equity=self.executor.equity,
                limits=self.settings.limits,
                risk_scale=risk_scale,
            )

        is_entry = verdict.action in ("ENTER_LONG", "ENTER_SHORT")
        initial_status = "SKIPPED" if not is_entry else "JUDGED"
        decision_id = self.ledger.add_decision(
            symbol=symbol,
            fingerprint=digest.fingerprint,
            digest_hash=digest_hash(digest),
            digest_json=digest.model_dump_json(),
            status=initial_status,
            ts_ms=now,
            verdict_json=verdict.model_dump_json(),
            intent_json=intent.model_dump_json() if intent else None,
            model=outcome.model,
        )

        result: dict[str, Any] = {
            "decision_id": decision_id,
            "symbol": symbol,
            "fingerprint": digest.fingerprint,
            "verdict": verdict.model_dump(),
            "model": outcome.model,
            "status": initial_status,
        }

        if not is_entry:
            side_would_be = next((c.side for c in candidates if c.symbol == symbol), None)
            skip_id = self.ledger.add_skip(
                symbol=symbol,
                fingerprint=digest.fingerprint,
                regime=digest.regime,
                z_at_skip=digest.residual_z,
                side_would_be=side_would_be,
                ts_ms=now,
            )
            result["skip_id"] = skip_id
            self.ledger.add_audit(
                "decision_skip",
                {"decision_id": decision_id, "symbol": symbol, "action": verdict.action},
            )
            return result

        if intent is None:
            self.ledger.update_decision_status(decision_id, "REJECTED")
            result.update({"status": "REJECTED", "failures": ["no_live_price"]})
            return result

        result["intent"] = intent.model_dump()

        # Autonomy gate: L0 observes only, L1 needs approval, L2+ auto (paper/live per mode).
        if not auto_execute or self.autonomy.level == 0:
            self.ledger.update_decision_status(decision_id, "OBSERVED")
            result["status"] = "OBSERVED"
            return result
        if self.autonomy.requires_approval:
            self.ledger.update_decision_status(decision_id, "PENDING_APPROVAL")
            result["status"] = "PENDING_APPROVAL"
            self.ledger.add_audit(
                "decision_pending_approval", {"decision_id": decision_id, "symbol": symbol}
            )
            return result

        exec_res = self.executor.execute_entry(
            intent,
            digest,
            verdict,
            decision_id=decision_id,
            data_age_s=self.perception.data_age_s(now),
            now_ms=now,
            ref_price=float(entry_px) if entry_px else None,
        )
        result.update(exec_res)
        if exec_res.get("status") == "REJECTED":
            self.ledger.update_decision_status(decision_id, "REJECTED")
            self.ledger.add_audit(
                "decision_rejected",
                {"decision_id": decision_id, "symbol": symbol, "failures": exec_res.get("failures")},
            )
        return result

    # -- read-only trading copilot ----------------------------------------
    def chat(
        self,
        message: str,
        *,
        symbol: str | None = None,
        interval: str | None = None,
        now_ms: int | None = None,
        market_data: Any = None,
        session: ChatSession | None = None,
        channel: str = "web",
        language: str | None = None,
        row_snapshot: dict[str, Any] | None = None,
        force_why: bool = False,
        level: str | None = None,
        live_price: float | None = None,
    ) -> dict[str, Any]:
        """Conversational JEV copilot: compact facts only, never places orders.

        ``session`` lets another channel (e.g. Telegram) keep its own in-memory
        ChatSession while reusing the same context building, tools and ledger.
        """
        now = _now_ms() if now_ms is None else int(now_ms)
        sym = normalize_symbol(symbol) if symbol else None
        iv: str | None = None
        if interval is not None:
            iv = str(interval).strip()
            if iv not in VALID_INTERVALS:
                raise ValueError("unsupported interval")
        lang: str | None = None
        if language is not None:
            lang = str(language).strip().lower()
            if lang not in ("english", "pidgin"):
                raise ValueError("unsupported language")
        scan_ctx: dict[str, Any] = {}
        st = self.perception.state()
        auto_scanned = False
        if st.get("last_scan_ms") is None:
            # Cold start: load the 4H radar once so the copilot has real facts.
            try:
                self.perception.scan(now_ms=now, extra_symbols=[sym] if sym else None)
                auto_scanned = True
            except Exception as e:  # noqa: BLE001 - degrade gracefully and tell the model
                scan_ctx["error"] = f"scan_failed:{type(e).__name__}"
            st = self.perception.state()
        age = st.get("scan_age_s")
        if age is not None and float(age) >= 1e8:
            age = None
        btc_state = self.perception.btc_state()
        open_symbols = {p.symbol for p in self.ledger.get_open_positions()}
        candidates = self.perception.candidates(
            open_symbols=open_symbols,
            limit=self.settings.limits.max_candidates_per_cycle,
        )
        compact = self._compact_candidates(candidates)
        digest: PatternDigest | None = None
        if sym:
            try:
                digest = self._digest_with_memory(sym)
            except KeyError:
                digest = None
            except ValueError:
                # Extreme-volatility charts (e.g. stop distance > 50%) fail digest
                # validation. The Judge must fail closed, but chat can still answer
                # from chart_brief/indicators/SMC without the digest.
                digest = None
        extra: dict[str, PatternDigest] = {}
        for c in candidates[:4]:
            if digest is not None and c.symbol == digest.symbol:
                continue
            try:
                extra[c.symbol] = self.perception.digest_for(c.symbol)
            except (KeyError, ValueError):
                pass
        if digest is None and extra:
            first = next(iter(extra))
            digest = extra.pop(first)
        regime_ctx = {
            k: btc_state.get(k)
            for k in (
                "regime",
                "closed_px",
                "ema20",
                "ema60",
                "live_px",
                "chg_24h_pct",
                "chg_7d_pct",
                "range_pos_7d",
                "range_7d_pct",
            )
        }
        scan_ctx.update(
            {
                "available": bool(btc_state),
                "age_s": round(float(age), 1) if age is not None else None,
                "universe_count": int(st.get("universe_count") or 0),
                "features_count": int(st.get("features_count") or 0),
                "candidates_count": len(candidates),
                "funnel": dict(st.get("funnel") or {}),
                "warnings": list(st.get("warnings") or [])[:3],
                "auto_scanned": auto_scanned,
            }
        )
        judge_ctx = self._judge_context(chart_symbol=sym)
        indicators = (
            self._indicator_context(sym, iv, market_data, now) if sym and iv else None
        )
        indicator_memory = (
            self._indicator_memory_context(sym, iv, limit=5) if sym and iv else None
        )
        smc_structure = (
            self._smc_structure_context(sym, iv, market_data, now) if sym and iv else None
        )

        def _load_indicators(load_sym: str, load_iv: str) -> dict[str, Any]:
            snap = self._indicator_context(load_sym, load_iv, market_data, now)
            if snap is None:
                return {
                    "symbol": load_sym,
                    "interval": load_iv,
                    "available": False,
                    "reason": "indicators_unavailable",
                }
            return snap

        def _load_memory(
            load_sym: str, load_iv: str, limit: int = 5
        ) -> dict[str, Any]:
            return self._indicator_memory_context(load_sym, load_iv, limit=limit)

        def _load_positioning(
            load_sym: str, load_period: str | None = None
        ) -> dict[str, Any]:
            return self._positioning_context(load_sym, load_period, market_data, iv)

        def _load_structure(load_sym: str, load_iv: str) -> dict[str, Any]:
            snap = self._smc_structure_context(load_sym, load_iv, market_data, now)
            if snap is None:
                return {
                    "symbol": load_sym,
                    "interval": load_iv,
                    "available": False,
                    "reason": "structure_unavailable",
                }
            return snap

        def _load_fundamentals(
            load_sym: str, load_move: float | None = None
        ) -> dict[str, Any]:
            return self._fundamentals_context(load_sym, load_move)

        def _load_weather() -> dict[str, Any]:
            engine = self.risk_intel(market_data)
            if engine is None:
                return {"available": False, "reason": "market_data_unavailable"}
            return engine.get_market_weather()

        def _load_news_trigger(
            load_min_abs_z: float = 3.0, load_min_vol_z: float = 1.0
        ) -> dict[str, Any]:
            engine = self.risk_intel(market_data)
            if engine is None:
                return {"available": False, "reason": "market_data_unavailable"}
            return engine.check_news_trigger(
                load_min_abs_z, load_min_vol_z, consume=True
            )

        def _load_xray(
            load_positions: dict[str, float],
            load_equity: float | None = None,
            load_dd: float | None = None,
        ) -> dict[str, Any]:
            engine = self.risk_intel(market_data)
            if engine is None:
                return {"error": "market_data_unavailable"}
            return engine.analyze_portfolio(
                load_positions,
                equity_usd=load_equity,
                daily_dd_limit_pct=load_dd,
            )

        def _load_inspect(load_sym: str) -> dict[str, Any]:
            engine = self.risk_intel(market_data)
            if engine is None:
                return {"available": False, "reason": "market_data_unavailable"}
            try:
                return engine.inspect_coin(load_sym)
            except Exception as e:  # noqa: BLE001
                return {"available": False, "reason": "inspect_failed", "error": type(e).__name__}

        def _load_catalyst(load_sym: str) -> dict[str, Any]:
            if self.risk_intel(market_data) is None:
                from . import news_catalyst_tool as nct

                return {
                    "coin": nct._norm_ticker(load_sym),
                    "catalysts": [],
                    "available": False,
                    "reason": "market_data_unavailable",
                }
            try:
                return self.risk_catalyst(load_sym)
            except Exception as e:  # noqa: BLE001
                from . import news_catalyst_tool as nct

                return {
                    "coin": nct._norm_ticker(load_sym),
                    "catalysts": [],
                    "error": type(e).__name__,
                }

        def _load_videos(load_query: str, load_coin: str | None = None) -> dict[str, Any]:
            from . import video_pulse_tool as vpt

            try:
                return vpt.find_videos(load_query, load_coin, max_results=3)
            except Exception as e:  # noqa: BLE001
                return {
                    "q": str(load_query or "")[:120],
                    "src": "none",
                    "videos": [],
                    "error": type(e).__name__,
                }

        def _load_web_search(load_query: str) -> dict[str, Any]:
            from . import news_catalyst_tool as nct

            try:
                res = nct.web_search(load_query, max_results=4)
            except Exception:  # noqa: BLE001 - web search must never break chat
                return {
                    "ok": False,
                    "error": "web_search_failed",
                    "query": str(load_query or "")[:160],
                    "answer": "",
                    "results": [],
                }
            try:
                self.ledger.add_audit(
                    "web_search",
                    {
                        "ok": bool(res.get("ok")),
                        "results": len(res.get("results") or []),
                    },
                )
            except Exception:  # noqa: BLE001 - audit must never break chat
                pass
            return res

        # btc_lord media card hooks: music playback + video search on intent only.
        music_ctx: dict[str, Any] | None = None
        video_ctx: dict[str, Any] | None = None
        try:
            from . import video_pulse_tool as vpt

            m_intent = vpt.detect_music_intent(message)
            if m_intent.get("is_music"):
                try:
                    music_ctx = vpt.music_search(str(m_intent.get("query") or ""), max_results=8)
                except Exception as e:  # noqa: BLE001
                    music_ctx = {
                        "ok": False,
                        "query": str(m_intent.get("query") or ""),
                        "src": "none",
                        "error": type(e).__name__,
                        "videos": [],
                        "usage": vpt.get_yt_usage_today(),
                    }
            elif vpt.is_video_request(message):
                try:
                    v_coin = sym[:-4] if sym and sym.endswith("USDT") and len(sym) > 6 else None
                    video_ctx = vpt.find_videos(
                        vpt.video_query_from_message(message), v_coin, max_results=3
                    )
                except Exception:  # noqa: BLE001
                    video_ctx = None
        except Exception:  # noqa: BLE001 - media hooks must never break chat
            music_ctx = None
            video_ctx = None
        video_for_llm = video_ctx if (video_ctx and video_ctx.get("videos")) else None

        coin_inspect: dict[str, Any] | None = _load_inspect(sym) if sym else None

        chat_session = session or self.chat_session
        brief_ctx = self._chart_brief_context(sym, iv, market_data, now)
        if (
            brief_ctx
            and live_price is not None
            and isinstance(live_price, (int, float))
            and live_price == live_price
            and live_price > 0
            and live_price < 1e15
        ):
            lp = float(live_price)
            brief_ctx = dict(brief_ctx)
            brief_ctx["live_price"] = round(lp, 10)
            brief_ctx["live_price_source"] = "client_chart"
            last_close = brief_ctx.get("last_close")
            if isinstance(last_close, (int, float)) and last_close > 0:
                brief_ctx["live_chg_1bar_pct"] = round((lp / float(last_close) - 1.0) * 100.0, 2)
        out = chat_session.send(
            message,
            symbol=sym,
            digest=digest,
            extra_digests=extra,
            regime=regime_ctx,
            candidates=compact,
            lessons=self._lessons_context(),
            exposure=self._exposure_context(now),
            scan=scan_ctx,
            interval=iv,
            chart_brief=brief_ctx,
            watchlist=self._watchlist_context(now_ms=now),
            last_judge=judge_ctx[0],
            other_judges=judge_ctx[1],
            indicators=indicators,
            indicator_memory=indicator_memory,
            indicator_loader=_load_indicators,
            memory_loader=_load_memory,
            positioning_loader=_load_positioning,
            smc_structure=smc_structure,
            structure_loader=_load_structure,
            fundamentals_loader=_load_fundamentals,
            risk_weather_loader=_load_weather,
            risk_news_trigger_loader=_load_news_trigger,
            risk_xray_loader=_load_xray,
            coin_inspect=coin_inspect,
            inspect_loader=_load_inspect,
            catalyst_loader=_load_catalyst,
            row_snapshot=row_snapshot,
            force_why=force_why,
            language=lang,
            level=level,
            videos=video_for_llm,
            music=music_ctx if (music_ctx and music_ctx.get("videos")) else None,
            video_finder=_load_videos,
            web_search_loader=_load_web_search,
        )
        self.ledger.add_audit(
            "chat",
            {
                "chart_symbol": sym,
                "interval": iv,
                "symbol": out.get("symbol"),
                "channel": str(channel or "web")[:24],
                "language": lang,
                "model": out["model"],
                "input_tokens": out["input_tokens"],
                "output_tokens": out["output_tokens"],
                "context_bytes": out["context_bytes"],
                "tier": int(out.get("tier", 1) or 1),
                "prompt_tokens": int(out.get("input_tokens", 0) or 0),
                "completion_tokens": int(out.get("output_tokens", 0) or 0),
                "cached": bool(out.get("cached", False)),
            },
        )
        out["tier"] = int(out.get("tier", 1) or 1)
        out["model_slug"] = model_slug(out["model"])
        if music_ctx is not None:
            try:
                from . import video_pulse_tool as _vpt

                music_ctx = _vpt.sanitize_ui_payload(music_ctx)
            except Exception:  # noqa: BLE001
                pass
            out["music"] = music_ctx
            self.ledger.add_audit(
                "media_music",
                {
                    "src": str(music_ctx.get("src") or "none")[:24],
                    "videos": len(music_ctx.get("videos") or []),
                    "ok": bool(music_ctx.get("ok")),
                    "channel": str(channel or "web")[:24],
                },
            )
        if video_ctx is not None:
            try:
                from . import video_pulse_tool as _vpt

                video_ctx = _vpt.sanitize_ui_payload(video_ctx)
            except Exception:  # noqa: BLE001
                pass
            out["videos"] = video_ctx
            if video_ctx.get("videos"):
                self.ledger.add_audit(
                    "media_videos",
                    {
                        "src": str(video_ctx.get("src") or "none")[:24],
                        "videos": len(video_ctx.get("videos") or []),
                        "channel": str(channel or "web")[:24],
                    },
                )
        return out

    def voice_script(
        self,
        reply: str,
        *,
        language_mode: str = "gh_english",
        level: str = "beginner",
        tone: str | None = None,
    ) -> Any:
        """Short spoken summary for the voice layer; never used for screen output."""
        return self.judge.voice_script(
            reply,
            language_mode=language_mode,
            level=level,
            tone=tone,
        )

    def chat_history(self) -> dict[str, Any]:
        return {
            "messages": self.chat_session.history(),
            "model": self.judge.model_spec,
            "model_slug": model_slug(self.judge.model_spec),
        }

    def clear_chat(self) -> dict[str, Any]:
        self.chat_session.clear()
        self.ledger.add_audit("chat_cleared", {})
        return {
            "cleared": True,
            "messages": [],
            "model": self.judge.model_spec,
            "model_slug": model_slug(self.judge.model_spec),
        }

    def approve_decision(self, decision_id: int, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        d = self.ledger.get_decision(decision_id)
        if d is None:
            return {"status": "NOT_FOUND"}
        if d["status"] != "PENDING_APPROVAL":
            return {"status": "NOT_PENDING", "current_status": d["status"]}
        if not d["intent_json"] or not d["verdict_json"]:
            return {"status": "INVALID_DECISION"}
        digest = PatternDigest.model_validate_json(d["digest_json"])
        verdict = Verdict.model_validate_json(d["verdict_json"])
        intent = TradeIntent.model_validate_json(d["intent_json"])
        live_px = self.perception.live_price(intent.symbol)
        res = self.executor.execute_entry(
            intent,
            digest,
            verdict,
            decision_id=decision_id,
            data_age_s=self.perception.data_age_s(now),
            now_ms=now,
            ref_price=live_px,
        )
        if res.get("status") == "REJECTED":
            self.ledger.update_decision_status(decision_id, "REJECTED")
        self.ledger.add_audit(
            "decision_approved",
            {"decision_id": decision_id, "symbol": intent.symbol, "result": res.get("status")},
        )
        return res

    # -- exits / reconcile / kill -----------------------------------------
    def monitor_positions(self, *, now_ms: int | None = None) -> list[dict[str, Any]]:
        now = _now_ms() if now_ms is None else int(now_ms)
        positions = self.ledger.get_open_positions()
        if not positions:
            return []
        live_prices: dict[str, float] = {}
        bars_by_symbol: dict[str, list[dict[str, Any]]] = {}
        z_closed: dict[str, float] = {}
        z_live: dict[str, float] = {}
        for p in positions:
            px = self.perception.live_price(p.symbol)
            if px is not None:
                live_prices[p.symbol] = float(px)
            bars_by_symbol[p.symbol] = self.perception.bars_for(p.symbol)
            feat = self.perception.feature(p.symbol)
            if feat is not None:
                z_closed[p.symbol] = float(feat["z_24h"])
                lz = self.perception.live_z(p.symbol)
                if lz is not None:
                    z_live[p.symbol] = float(lz)
        latest_ts = self.perception.latest_closed_ts_ms()
        bar_ts = {p.symbol: latest_ts for p in positions} if latest_ts is not None else {}
        closed = self.executor.monitor(
            now_ms=now,
            live_prices=live_prices,
            bars_by_symbol=bars_by_symbol,
            z_closed_by_symbol=z_closed,
            z_live_by_symbol=z_live,
            bar_ts_by_symbol=bar_ts,
        )
        for item in closed:
            pos = self.ledger.get_position(int(item["position_id"]))
            if pos is not None:
                self.ledger.update_decision_status(pos.decision_id, "CLOSED")
        return closed

    def reconcile(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        prices = {
            p.symbol: float(self.perception.live_price(p.symbol) or p.entry_px)
            for p in self.ledger.get_open_positions()
        }
        res = self.executor.reconcile(now_ms=now, prices=prices)
        self.ledger.add_audit("reconcile", {"ok": res["ok"], "mismatches": res["mismatches"]})
        return res

    def kill(self, reason: str = "manual_kill", *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        self.executor.kill(reason)
        prices = {
            p.symbol: float(self.perception.live_price(p.symbol) or p.entry_px)
            for p in self.ledger.get_open_positions()
        }
        closed = self.executor.flatten_all(reason=reason, now_ms=now, prices=prices)
        self.autonomy.demote(reason)
        self.ledger.add_audit("kill", {"reason": reason, "closed": len(closed)})
        return {"killed": True, "closed": closed}

    # -- scans -------------------------------------------------------------
    def scan(self, *, now_ms: int | None = None, force: bool = False) -> dict[str, Any]:
        """Run a 4H radar scan, keeping open-position symbols in the universe."""
        now = _now_ms() if now_ms is None else int(now_ms)
        open_symbols = [p.symbol for p in self.ledger.get_open_positions()]
        return self.perception.scan(
            now_ms=now, force=force, extra_symbols=open_symbols
        )

    # -- full cycle --------------------------------------------------------
    def run_cycle(self, *, now_ms: int | None = None, auto_execute: bool = True) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        scan = self.scan(now_ms=now)
        exits = self.monitor_positions(now_ms=now)
        open_symbols = {p.symbol for p in self.ledger.get_open_positions()}
        candidates = self.perception.candidates(
            open_symbols=open_symbols,
            limit=self.settings.limits.max_candidates_per_cycle,
        )
        decisions = [
            self.evaluate_symbol(
                c.symbol, now_ms=now, auto_execute=auto_execute, _candidates=candidates
            )
            for c in candidates
        ]
        lessons = self.reflector.reflect()
        return {
            "ts_ms": now,
            "scan": {
                "regime": scan.get("btc_state", {}).get("regime"),
                "features": scan.get("features_count"),
                "universe": scan.get("universe_count"),
                "duration_ms": scan.get("scan_duration_ms"),
            },
            "exits": exits,
            "candidates": [c.model_dump() for c in candidates],
            "decisions": decisions,
            "new_lessons": [lesson.model_dump() for lesson in lessons],
        }

    # -- autonomy evidence -------------------------------------------------
    def promotion_metrics(self, *, now_ms: int | None = None) -> PromotionMetrics:
        """Server-derived promotion evidence. Never accepts caller-provided metrics."""
        now = _now_ms() if now_ms is None else int(now_ms)
        closed = self.ledger.closed_trades(limit=100_000)
        paper = [p for p in closed if str(p.get("mode") or "paper") == "paper"]
        live = [p for p in closed if str(p.get("mode") or "") == "live"]

        stats = self.ledger.get_pattern_stats()
        total = PatternStat(
            n=sum(s.n for s in stats.values()),
            wins=sum(s.wins for s in stats.values()),
            sum_r=sum(s.sum_r for s in stats.values()),
            sum_r2=sum(s.sum_r2 for s in stats.values()),
        )
        edge = edge_lcb(total) if total.n else 0.0

        curve = sorted(closed, key=lambda p: int(p.get("closed_at_ms") or 0))
        equity = float(self.executor.starting_equity)
        peak = equity
        max_dd = 0.0
        for p in curve:
            equity += float(p.get("pnl_usdt") or 0.0)
            peak = max(peak, equity)
            if peak > 0:
                max_dd = max(max_dd, (peak - equity) / peak * 100.0)

        live_days = 0.0
        if live:
            times = [
                int(p.get("entry_ts_ms") or p.get("closed_at_ms") or 0)
                for p in live
                if (p.get("entry_ts_ms") or p.get("closed_at_ms"))
            ]
            if times:
                live_days = max(0.0, (max(times) - min(times)) / 86_400_000.0)

        stale_after = max(900.0, float(self.settings.strategy.scan_cache_s) * 3.0)
        trade_key = self.settings.trade_api_key
        separate = bool(
            trade_key is not None
            and self.settings.execution_mode in ("testnet", "live")
            and self.settings.trade_api_secret is not None
        )
        return PromotionMetrics(
            paper_trades=len(paper),
            samples=total.n,
            edge_lcb=float(edge),
            max_drawdown_pct=round(max_dd, 4),
            recon_failures=int(self.executor.recon_failures),
            data_stale=self.perception.data_age_s(now) > stale_after,
            testnet_signed_off=bool(self.settings.testnet_signed_off),
            separate_trade_key=separate,
            model_changed=False,
            live_trades=len(live),
            live_days=round(live_days, 2),
        )

    # -- status / control --------------------------------------------------
    def status(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        return {
            "ts_ms": now,
            "mode": self.settings.execution_mode,
            "model": self.judge.model_spec,
            "model_slug": model_slug(self.judge.model_spec),
            "killed": self.executor.killed,
            "autonomy": self.autonomy.to_dict(),
            "equity": round(self.executor.equity, 2),
            "open_positions": len(self.ledger.get_open_positions()),
            "recon_failures": self.executor.recon_failures,
            "perception": self.perception.state(),
            "audit_chain_ok": self.ledger.verify_audit_chain(),
            "decision_chain_ok": self.ledger.verify_decision_chain(),
        }

    def radar_state(self) -> dict[str, Any]:
        positions = self.ledger.get_open_positions()
        candidates = self.perception.candidates(
            open_symbols={p.symbol for p in positions},
            limit=self.settings.limits.max_candidates_per_cycle,
        )
        return {
            "perception": self.perception.state(),
            "killed": self.executor.killed,
            "autonomy": self.autonomy.to_dict(),
            "candidates": self._compact_candidates(candidates),
            "positions": [
                {
                    "symbol": p.symbol,
                    "side": p.side,
                    "qty": p.qty,
                    "entry_px": p.entry_px,
                    "stop_px": p.stop_px,
                    "notional": p.notional,
                    "opened_at": p.opened_at,
                    "decision_id": p.decision_id,
                }
                for p in positions
            ],
        }

    def terminal_state(self, *, now_ms: int | None = None) -> dict[str, Any]:
        """Read-only terminal-UI view built from perception + ledger state.

        Computes display values only; never calls the LLM, exchange, or mutates
        limits. Rejects non-finite feature data inside the adapter.
        """
        now = _now_ms() if now_ms is None else int(now_ms)
        return build_radar_state(
            snapshot=self.perception.radar_snapshot(),
            open_positions=self.ledger.get_open_positions(),
            recent_decisions=self.ledger.recent_decisions(limit=30),
            strategy=self.settings.strategy,
            limits=self.settings.limits,
            equity=self.executor.equity,
            risk_scale=self.autonomy.risk_scale,
            mode=self.settings.execution_mode,
            autonomy=self.autonomy.to_dict(),
            killed=self.executor.killed,
            now_ms=now,
        )

    def terminal_scan(self, *, now_ms: int | None = None) -> dict[str, Any]:
        now = _now_ms() if now_ms is None else int(now_ms)
        self.scan(now_ms=now, force=True)
        return self.terminal_state(now_ms=now)

    def close_position_manual(
        self, symbol: str, *, now_ms: int | None = None
    ) -> dict[str, Any]:
        """Close an open ledger position at the server's live price.

        The UI supplies only the coin. Price, quantity, PnL and ledger updates
        are all derived server-side through Executor.close_position.
        """
        now = _now_ms() if now_ms is None else int(now_ms)
        sym = symbol.strip().upper()
        pos = next(
            (p for p in self.ledger.get_open_positions() if p.symbol == sym), None
        )
        if pos is None:
            raise KeyError(sym)
        live_px = self.perception.live_price(sym)
        if live_px is None or live_px <= 0:
            raise ValueError("no_live_price")
        res = self.executor.close_position(
            pos,
            exit_reason="MANUAL_CLOSE",
            now_ms=now,
            ref_price=float(live_px),
        )
        if res is None:
            raise KeyError(sym)
        self.ledger.update_decision_status(pos.decision_id, "CLOSED")
        self.ledger.add_audit(
            "manual_close",
            {"symbol": sym, "position_id": pos.id, "exit_px": res["exit_px"]},
        )
        return res

    def switch_model(self, spec: str) -> dict[str, Any]:
        validated = ModelSwitchBody(spec=spec).spec
        if validated == self.judge.model_spec:
            return {"model": validated, "model_slug": model_slug(validated), "changed": False}
        self.judge.set_model(validated)
        self.autonomy.on_model_change(validated)
        self.ledger.add_audit("model_switch", {"to": validated})
        return {
            "model": validated,
            "model_slug": model_slug(validated),
            "changed": True,
            "autonomy": self.autonomy.to_dict(),
        }

    def close(self) -> None:
        if self.fundamentals is not None:
            try:
                self.fundamentals.close()
            except Exception:  # noqa: BLE001 - shutdown must still close the ledger
                pass
        self.ledger.close()
