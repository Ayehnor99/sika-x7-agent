"""Replay harness: run the Judge over recorded digests without any network."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..contracts import PatternDigest
from .agent import Judge


def load_cases(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def replay(judge: Judge, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cases are dicts with at least ``digest`` (PatternDigest or dict)."""
    results: list[dict[str, Any]] = []
    for i, case in enumerate(cases):
        digest = case["digest"]
        if isinstance(digest, dict):
            digest = PatternDigest(**digest)
        outcome = judge.judge_detailed(
            digest,
            regime=case.get("regime"),
            candidates=case.get("candidates"),
            lessons=case.get("lessons"),
            exposure=case.get("exposure"),
        )
        results.append(
            {
                "index": i,
                "symbol": digest.symbol,
                "fingerprint": digest.fingerprint,
                "verdict": outcome.verdict.model_dump(),
                "model": outcome.model,
            }
        )
    return results
