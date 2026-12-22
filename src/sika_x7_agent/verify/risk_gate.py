"""Hard risk gate — pure Python, immutable limits, no LLM and no memory writes."""
from __future__ import annotations

from ..config import Limits
from ..contracts import (
    DIGEST_EVIDENCE_FIELDS,
    Book,
    PatternDigest,
    TradeIntent,
    Verdict,
    digest_hash,
)

SIDE_FOR_ACTION = {"ENTER_LONG": "LONG", "ENTER_SHORT": "SHORT"}


def risk_gate(
    verdict: Verdict,
    intent: TradeIntent,
    digest: PatternDigest,
    book: Book,
    limits: Limits,
) -> list[str]:
    """Return a list of failed gate names; empty list means approved."""
    bad: list[str] = []

    if book.killed:
        bad.append("kill_switch")
    if verdict.confidence < limits.min_confidence:
        bad.append("low_confidence")

    # Evidence must reference real fields of the digest, never arbitrary text.
    if not verdict.evidence or any(e not in DIGEST_EVIDENCE_FIELDS for e in verdict.evidence):
        bad.append("invalid_evidence")

    expected_side = SIDE_FOR_ACTION.get(verdict.action)
    if expected_side is None:
        bad.append("not_an_entry_action")
    elif intent.side != expected_side:
        bad.append("action_side_mismatch")

    if verdict.action in ("ENTER_LONG", "ENTER_SHORT"):
        if digest.regime == "CHOP":
            bad.append("chop_regime")
        elif verdict.action == "ENTER_LONG" and digest.regime != "BULL":
            bad.append("regime_direction_mismatch")
        elif verdict.action == "ENTER_SHORT" and digest.regime != "BEAR":
            bad.append("regime_direction_mismatch")

    if intent.symbol != digest.symbol or intent.fingerprint != digest.fingerprint:
        bad.append("digest_mismatch")
    if intent.digest_hash != digest_hash(digest):
        bad.append("digest_hash_mismatch")

    if intent.symbol in book.open_symbols:
        bad.append("symbol_already_open")
    if book.open_positions >= limits.max_positions:
        bad.append("max_positions")

    beta_exp_pct = (book.beta_notional + intent.notional * intent.beta) / book.equity * 100.0
    if beta_exp_pct > limits.max_beta_notional_pct * 100.0:
        bad.append("beta_exposure")
    if book.day_pnl_pct <= -limits.daily_loss_pct:
        bad.append("daily_loss_halt")
    if book.data_age_s > limits.max_data_age_s:
        bad.append("stale_data")

    # Stop distance bounds (intent's stop must also be on the correct side).
    stop_frac = intent.stop_dist_pct / 100.0
    if stop_frac < limits.min_stop_pct or stop_frac > limits.max_stop_pct:
        bad.append("stop_distance_bounds")
    if intent.side == "LONG" and intent.stop_px >= intent.entry_px:
        bad.append("invalid_stop_side")
    if intent.side == "SHORT" and intent.stop_px <= intent.entry_px:
        bad.append("invalid_stop_side")

    # Funding guard: don't pay extreme funding or fight a short squeeze.
    if intent.side == "LONG" and intent.funding_8h_pct > limits.max_long_funding * 100.0:
        bad.append("funding_guard")
    if intent.side == "SHORT" and intent.funding_8h_pct < limits.min_short_funding * 100.0:
        bad.append("funding_guard")

    if intent.notional < limits.min_notional_usdt:
        bad.append("min_notional")
    if intent.notional > book.equity * limits.max_pos_leverage:
        bad.append("max_position_leverage")
    if intent.qty <= 0:
        bad.append("zero_qty")

    return bad
