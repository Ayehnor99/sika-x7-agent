"""SQLite (WAL) ledger: the single source of truth for decisions, positions,
outcomes, pattern stats, lessons, autonomy state and an append-only
hash-chained audit log.

JSON/CSV files are legacy export formats from sika_x7.py and are never written
by this module.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from ..contracts import LessonOut, PatternStat, Position, canonical_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    digest_hash TEXT NOT NULL,
    digest_json TEXT NOT NULL,
    verdict_json TEXT,
    intent_json TEXT,
    gate_failures TEXT,
    status TEXT NOT NULL,
    model TEXT,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    qty REAL NOT NULL,
    entry_px REAL NOT NULL,
    stop_px REAL NOT NULL,
    notional REAL NOT NULL,
    beta REAL NOT NULL,
    fingerprint TEXT NOT NULL,
    decision_id INTEGER NOT NULL,
    entry_ts_ms INTEGER NOT NULL,
    opened_at TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    order_id TEXT,
    stop_order_id TEXT,
    closed_at_ms INTEGER,
    exit_px REAL,
    exit_reason TEXT,
    pnl_usdt REAL,
    r_multiple REAL
);
CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
CREATE TABLE IF NOT EXISTS pattern_stats (
    fingerprint TEXT PRIMARY KEY,
    n INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    sum_r REAL NOT NULL DEFAULT 0,
    sum_r2 REAL NOT NULL DEFAULT 0,
    updated_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS skips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    regime TEXT,
    z_at_skip REAL,
    side_would_be TEXT,
    evaluated INTEGER NOT NULL DEFAULT 0,
    outcome TEXT,
    r_multiple REAL
);
CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    text TEXT NOT NULL,
    samples INTEGER NOT NULL,
    edge_lcb REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate'
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    event TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS autonomy (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    level INTEGER NOT NULL DEFAULT 0,
    updated_ms INTEGER NOT NULL DEFAULT 0,
    meta_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS indicator_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    interval TEXT NOT NULL,
    bar_ts INTEGER NOT NULL,
    close REAL NOT NULL,
    rsi REAL,
    macd REAL,
    macd_signal REAL,
    macd_hist REAL,
    ema20 REAL,
    ema60 REAL,
    atr_pct REAL,
    recorded_ms INTEGER NOT NULL,
    UNIQUE(symbol, interval, bar_ts)
);
CREATE INDEX IF NOT EXISTS idx_decisions_symbol_ts ON decisions(symbol, ts_ms DESC);
CREATE INDEX IF NOT EXISTS idx_positions_fp_status ON positions(fingerprint, status);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts_ms);
CREATE INDEX IF NOT EXISTS idx_indicator_memory_sym_tf_bar
    ON indicator_memory(symbol, interval, bar_ts DESC);
"""

_ZERO_HASH = "0" * 64


def _now_ms() -> int:
    return int(time.time() * 1000)


def _row_to_position(row: sqlite3.Row) -> Position:
    return Position(
        id=int(row["id"]),
        symbol=row["symbol"],
        side=row["side"],
        qty=float(row["qty"]),
        entry_px=float(row["entry_px"]),
        stop_px=float(row["stop_px"]),
        notional=float(row["notional"]),
        beta=float(row["beta"]),
        fingerprint=row["fingerprint"],
        decision_id=int(row["decision_id"]),
        entry_ts_ms=int(row["entry_ts_ms"]),
        opened_at=row["opened_at"],
        mode=row["mode"],
        status=row["status"],
        order_id=row["order_id"],
        stop_order_id=row["stop_order_id"],
    )


def _row_to_stat(row: sqlite3.Row) -> PatternStat:
    return PatternStat(
        n=int(row["n"]),
        wins=int(row["wins"]),
        sum_r=float(row["sum_r"]),
        sum_r2=float(row["sum_r2"]),
    )


class Ledger:
    """Thread-safe SQLite ledger. All multi-step writes are transactional."""

    def __init__(self, db_path: str | Path, *, audit_key: str | None = None):
        self.db_path = str(db_path)
        self._audit_key = (audit_key or "").encode("utf-8")
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def journal_mode(self) -> str:
        with self._lock:
            return str(self._conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()

    # -- chain helpers -----------------------------------------------------
    def _link(self, prev_hash: str, payload: Any, ts_ms: int) -> str:
        blob = f"{prev_hash}|{ts_ms}|{canonical_json(payload)}".encode()
        if self._audit_key:
            return hmac.new(self._audit_key, blob, hashlib.sha256).hexdigest()
        return hashlib.sha256(blob).hexdigest()

    def _last_audit_hash(self) -> str:
        row = self._conn.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        return str(row["hash"]) if row else _ZERO_HASH

    def _last_decision_hash(self) -> str:
        row = self._conn.execute("SELECT hash FROM decisions ORDER BY id DESC LIMIT 1").fetchone()
        return str(row["hash"]) if row else _ZERO_HASH

    # -- decisions ---------------------------------------------------------
    def add_decision(
        self,
        *,
        symbol: str,
        fingerprint: str,
        digest_hash: str,
        digest_json: str,
        status: str,
        ts_ms: int | None = None,
        verdict_json: str | None = None,
        intent_json: str | None = None,
        gate_failures: list[str] | None = None,
        model: str | None = None,
    ) -> int:
        ts = _now_ms() if ts_ms is None else int(ts_ms)
        with self._lock:
            prev = self._last_decision_hash()
            payload = {
                "ts_ms": ts,
                "symbol": symbol,
                "fingerprint": fingerprint,
                "digest_hash": digest_hash,
                "digest_json": digest_json,
                "verdict_json": verdict_json,
                "intent_json": intent_json,
                "gate_failures": gate_failures or [],
                "model": model,
            }
            h = self._link(prev, payload, ts)
            with self._conn:
                cur = self._conn.execute(
                    """
                    INSERT INTO decisions (ts_ms, symbol, fingerprint, digest_hash, digest_json,
                        verdict_json, intent_json, gate_failures, status, model, prev_hash, hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ts,
                        symbol,
                        fingerprint,
                        digest_hash,
                        digest_json,
                        verdict_json,
                        intent_json,
                        canonical_json(gate_failures or []),
                        status,
                        model,
                        prev,
                        h,
                    ),
                )
            return int(cur.lastrowid)

    def get_decision(self, decision_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        return dict(row) if row else None

    def update_decision_status(self, decision_id: int, status: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE decisions SET status = ? WHERE id = ?", (status, decision_id))

    def verify_decision_chain(self) -> bool:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM decisions ORDER BY id ASC").fetchall()
        prev = _ZERO_HASH
        for r in rows:
            payload = {
                "ts_ms": int(r["ts_ms"]),
                "symbol": r["symbol"],
                "fingerprint": r["fingerprint"],
                "digest_hash": r["digest_hash"],
                "digest_json": r["digest_json"],
                "verdict_json": r["verdict_json"],
                "intent_json": r["intent_json"],
                "gate_failures": json.loads(r["gate_failures"] or "[]"),
                "model": r["model"],
            }
            if r["prev_hash"] != prev or self._link(prev, payload, int(r["ts_ms"])) != r["hash"]:
                return False
            prev = r["hash"]
        return True

    # -- audit log ---------------------------------------------------------
    def add_audit(self, event: str, payload: dict[str, Any] | None = None, ts_ms: int | None = None) -> int:
        ts = _now_ms() if ts_ms is None else int(ts_ms)
        body = payload or {}
        with self._lock:
            prev = self._last_audit_hash()
            h = self._link(prev, {"event": event, "payload": body}, ts)
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO audit_log (ts_ms, event, payload_json, prev_hash, hash) VALUES (?, ?, ?, ?, ?)",
                    (ts, event, canonical_json(body), prev, h),
                )
            return int(cur.lastrowid)

    def list_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def verify_audit_chain(self) -> bool:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM audit_log ORDER BY id ASC").fetchall()
        prev = _ZERO_HASH
        for r in rows:
            payload = {"event": r["event"], "payload": json.loads(r["payload_json"])}
            if r["prev_hash"] != prev or self._link(prev, payload, int(r["ts_ms"])) != r["hash"]:
                return False
            prev = r["hash"]
        return True

    # -- positions ---------------------------------------------------------
    def open_position(self, pos: Position) -> Position:
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    """
                    INSERT INTO positions (symbol, side, qty, entry_px, stop_px, notional, beta,
                        fingerprint, decision_id, entry_ts_ms, opened_at, mode, status, order_id, stop_order_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pos.symbol,
                        pos.side,
                        pos.qty,
                        pos.entry_px,
                        pos.stop_px,
                        pos.notional,
                        pos.beta,
                        pos.fingerprint,
                        pos.decision_id,
                        pos.entry_ts_ms,
                        pos.opened_at,
                        pos.mode,
                        pos.status,
                        pos.order_id,
                        pos.stop_order_id,
                    ),
                )
                pid = int(cur.lastrowid)
        return pos.model_copy(update={"id": pid})

    def get_open_positions(self) -> list[Position]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM positions WHERE status = 'OPEN' ORDER BY id ASC"
            ).fetchall()
        return [_row_to_position(r) for r in rows]

    def get_position(self, position_id: int) -> Position | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM positions WHERE id = ?", (position_id,)).fetchone()
        return _row_to_position(row) if row else None

    def list_positions(self, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if status is None:
                rows = self._conn.execute("SELECT * FROM positions ORDER BY id DESC").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM positions WHERE status = ? ORDER BY id DESC", (status,)
                ).fetchall()
        return [dict(r) for r in rows]

    def close_position(
        self,
        position_id: int,
        *,
        exit_px: float,
        exit_reason: str,
        pnl_usdt: float,
        r_multiple: float,
        closed_at_ms: int | None = None,
    ) -> PatternStat | None:
        """Close a position and update its fingerprint stats atomically.

        Returns the updated PatternStat, or None if the position was not open
        (closing is idempotent).
        """
        ts = _now_ms() if closed_at_ms is None else int(closed_at_ms)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM positions WHERE id = ? AND status = 'OPEN'", (position_id,)
            ).fetchone()
            if row is None:
                return None
            fp = str(row["fingerprint"])
            win = 1 if r_multiple > 0 else 0
            with self._conn:
                self._conn.execute(
                    """
                    UPDATE positions SET status = 'CLOSED', closed_at_ms = ?, exit_px = ?,
                        exit_reason = ?, pnl_usdt = ?, r_multiple = ? WHERE id = ?
                    """,
                    (ts, exit_px, exit_reason, pnl_usdt, r_multiple, position_id),
                )
                self._conn.execute(
                    """
                    INSERT INTO pattern_stats (fingerprint, n, wins, sum_r, sum_r2, updated_ms)
                    VALUES (?, 1, ?, ?, ?, ?)
                    ON CONFLICT(fingerprint) DO UPDATE SET
                        n = pattern_stats.n + 1,
                        wins = pattern_stats.wins + excluded.wins,
                        sum_r = pattern_stats.sum_r + excluded.sum_r,
                        sum_r2 = pattern_stats.sum_r2 + excluded.sum_r2,
                        updated_ms = excluded.updated_ms
                    """,
                    (fp, win, r_multiple, r_multiple * r_multiple, ts),
                )
            stat = self._conn.execute(
                "SELECT * FROM pattern_stats WHERE fingerprint = ?", (fp,)
            ).fetchone()
        return _row_to_stat(stat) if stat else None

    def realized_pnl_since(self, ts_ms: int) -> float:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(SUM(pnl_usdt), 0.0) AS s FROM positions WHERE status = 'CLOSED' AND closed_at_ms >= ?",
                (ts_ms,),
            ).fetchone()
        return float(row["s"] or 0.0)

    def closed_trades(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM positions WHERE status = 'CLOSED' ORDER BY closed_at_ms DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_decisions(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM decisions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # -- pattern stats -----------------------------------------------------
    def get_pattern_stat(self, fingerprint: str) -> PatternStat | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM pattern_stats WHERE fingerprint = ?", (fingerprint,)
            ).fetchone()
        return _row_to_stat(row) if row else None

    def get_pattern_stats(self) -> dict[str, PatternStat]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM pattern_stats").fetchall()
        return {str(r["fingerprint"]): _row_to_stat(r) for r in rows}

    # -- SKIP counterfactuals ---------------------------------------------
    def add_skip(
        self,
        *,
        symbol: str,
        fingerprint: str,
        regime: str | None,
        z_at_skip: float,
        side_would_be: str | None,
        ts_ms: int | None = None,
    ) -> int:
        ts = _now_ms() if ts_ms is None else int(ts_ms)
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO skips (ts_ms, symbol, fingerprint, regime, z_at_skip, side_would_be) VALUES (?, ?, ?, ?, ?, ?)",
                    (ts, symbol, fingerprint, regime, z_at_skip, side_would_be),
                )
            return int(cur.lastrowid)

    def unevaluated_skips(self, older_than_ms: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM skips WHERE evaluated = 0 AND ts_ms <= ? ORDER BY id ASC",
                (older_than_ms,),
            ).fetchall()
        return [dict(r) for r in rows]

    def evaluate_skip(
        self,
        skip_id: int,
        *,
        outcome: str,
        r_multiple: float,
        fingerprint: str | None = None,
    ) -> PatternStat | None:
        """Record a counterfactual outcome; learn negative-evidence stats too."""
        with self._lock:
            row = self._conn.execute("SELECT * FROM skips WHERE id = ? AND evaluated = 0", (skip_id,)).fetchone()
            if row is None:
                return None
            fp = fingerprint or str(row["fingerprint"])
            win = 1 if r_multiple > 0 else 0
            with self._conn:
                self._conn.execute(
                    "UPDATE skips SET evaluated = 1, outcome = ?, r_multiple = ? WHERE id = ?",
                    (outcome, r_multiple, skip_id),
                )
                self._conn.execute(
                    """
                    INSERT INTO pattern_stats (fingerprint, n, wins, sum_r, sum_r2, updated_ms)
                    VALUES (?, 1, ?, ?, ?, ?)
                    ON CONFLICT(fingerprint) DO UPDATE SET
                        n = pattern_stats.n + 1,
                        wins = pattern_stats.wins + excluded.wins,
                        sum_r = pattern_stats.sum_r + excluded.sum_r,
                        sum_r2 = pattern_stats.sum_r2 + excluded.sum_r2,
                        updated_ms = excluded.updated_ms
                    """,
                    (fp, win, r_multiple, r_multiple * r_multiple, _now_ms()),
                )
            stat = self._conn.execute("SELECT * FROM pattern_stats WHERE fingerprint = ?", (fp,)).fetchone()
        return _row_to_stat(stat) if stat else None

    # -- RSI / indicator memory -------------------------------------------
    def record_indicator_memory(
        self,
        symbol: str,
        interval: str,
        rows: list[dict[str, Any]],
        *,
        recorded_ms: int | None = None,
    ) -> int:
        """Insert closed-bar RSI/MACD snapshots idempotently by (symbol, interval, bar_ts).

        Existing bar rows are never overwritten; new closed bars grow memory.
        Returns the number of newly inserted rows.
        """
        if not rows:
            return 0
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        rec = _now_ms() if recorded_ms is None else int(recorded_ms)

        def _opt(value: Any) -> float | None:
            if value is None:
                return None
            try:
                out = float(value)
            except (TypeError, ValueError):
                return None
            return out if math.isfinite(out) else None

        # Dedupe the incoming batch (first row wins) and validate before writing.
        unique: dict[int, tuple[Any, ...]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                bar_ts = int(row["bar_ts"])
                close = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(close) or close <= 0 or bar_ts <= 0:
                continue
            if bar_ts in unique:
                continue
            unique[bar_ts] = (
                sym,
                iv,
                bar_ts,
                close,
                _opt(row.get("rsi")),
                _opt(row.get("macd")),
                _opt(row.get("macd_signal")),
                _opt(row.get("macd_hist")),
                _opt(row.get("ema20")),
                _opt(row.get("ema60")),
                _opt(row.get("atr_pct")),
                rec,
            )
        if not unique:
            return 0

        with self._lock:
            lo, hi = min(unique), max(unique)
            existing = {
                int(r["bar_ts"])
                for r in self._conn.execute(
                    """
                    SELECT bar_ts FROM indicator_memory
                    WHERE symbol = ? AND interval = ? AND bar_ts >= ? AND bar_ts <= ?
                    """,
                    (sym, iv, lo, hi),
                ).fetchall()
            }
            pending = [values for ts, values in sorted(unique.items()) if ts not in existing]
            if not pending:
                return 0
            with self._conn:
                before = self._conn.total_changes
                self._conn.executemany(
                    """
                    INSERT INTO indicator_memory (
                        symbol, interval, bar_ts, close, rsi, macd, macd_signal,
                        macd_hist, ema20, ema60, atr_pct, recorded_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(symbol, interval, bar_ts) DO NOTHING
                    """,
                    pending,
                )
                inserted = int(self._conn.total_changes - before)
        return inserted

    def list_indicator_memory(
        self, symbol: str, interval: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Most recent stored indicator-memory rows (newest first)."""
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        lim = max(1, min(1000, int(limit)))
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM indicator_memory
                WHERE symbol = ? AND interval = ?
                ORDER BY bar_ts DESC
                LIMIT ?
                """,
                (sym, iv, lim),
            ).fetchall()
        return [dict(r) for r in rows]

    def indicator_memory_summary(self, symbol: str, interval: str) -> dict[str, Any]:
        """Aggregate RSI/momentum memory stats for one symbol/timeframe."""
        sym = str(symbol).strip().upper()
        iv = str(interval).strip()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT COUNT(*) AS count,
                       MIN(bar_ts) AS first_bar_ts,
                       MAX(bar_ts) AS last_bar_ts,
                       MIN(rsi) AS rsi_min,
                       MAX(rsi) AS rsi_max,
                       AVG(rsi) AS rsi_avg,
                       MAX(recorded_ms) AS last_recorded_ms
                FROM indicator_memory
                WHERE symbol = ? AND interval = ?
                """,
                (sym, iv),
            ).fetchone()
        return {
            "count": int(row["count"] or 0),
            "first_bar_ts": row["first_bar_ts"],
            "last_bar_ts": row["last_bar_ts"],
            "rsi_min": row["rsi_min"],
            "rsi_max": row["rsi_max"],
            "rsi_avg": row["rsi_avg"],
            "last_recorded_ms": row["last_recorded_ms"],
        }

    # -- lessons -----------------------------------------------------------
    def add_lesson(
        self, *, fingerprint: str, text: str, samples: int, edge_lcb: float, status: str = "candidate"
    ) -> LessonOut:
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "INSERT INTO lessons (ts_ms, fingerprint, text, samples, edge_lcb, status) VALUES (?, ?, ?, ?, ?, ?)",
                    (_now_ms(), fingerprint, text, samples, edge_lcb, status),
                )
            lid = int(cur.lastrowid)
        return LessonOut(
            id=lid, fingerprint=fingerprint, text=text, samples=samples, edge_lcb=edge_lcb, status=status
        )

    def list_lessons(self, status: str | None = None) -> list[LessonOut]:
        with self._lock:
            if status is None:
                rows = self._conn.execute("SELECT * FROM lessons ORDER BY id DESC").fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM lessons WHERE status = ? ORDER BY id DESC", (status,)
                ).fetchall()
        return [
            LessonOut(
                id=int(r["id"]),
                fingerprint=r["fingerprint"],
                text=r["text"],
                samples=int(r["samples"]),
                edge_lcb=float(r["edge_lcb"]),
                status=r["status"],
            )
            for r in rows
        ]

    def update_lesson_status(self, lesson_id: int, status: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE lessons SET status = ? WHERE id = ?", (status, lesson_id))

    # -- autonomy ----------------------------------------------------------
    def set_autonomy_level(self, level: int, meta: dict[str, Any] | None = None) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO autonomy (id, level, updated_ms, meta_json) VALUES (1, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET level = excluded.level,
                        updated_ms = excluded.updated_ms, meta_json = excluded.meta_json
                    """,
                    (level, _now_ms(), canonical_json(meta or {})),
                )

    def get_autonomy_level(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM autonomy WHERE id = 1").fetchone()
        if row is None:
            return 0, {}
        return int(row["level"]), json.loads(row["meta_json"] or "{}")
