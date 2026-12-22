"""Deterministic trade sizing. Python builds the TradeIntent, never the LLM."""
from __future__ import annotations

from ..config import Limits
from ..contracts import PatternDigest, TradeIntent, Verdict, digest_hash

SIDE_FOR_ACTION = {"ENTER_LONG": "LONG", "ENTER_SHORT": "SHORT"}


def size_from_stop(
    *,
    side: str,
    entry_px: float,
    stop_dist_pct: float,
    equity: float,
    limits: Limits,
    risk_scale: float = 1.0,
) -> tuple[float, float, float]:
    """Deterministic (notional, qty, stop_px) from a stop distance.

    Shared by the executor intent builder and the read-only UI preview so the
    displayed size can never drift from the verification formula.
    """
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    if entry_px <= 0 or equity <= 0:
        raise ValueError("entry_px and equity must be positive")
    stop_dist_pct = float(stop_dist_pct)
    if stop_dist_pct <= 0:
        raise ValueError("stop_dist_pct must be positive")
    stop_frac = stop_dist_pct / 100.0
    # Radar v1.2 formula:
    # min((equity * risk_per_trade) / max(stop_dist, 0.015), equity * max_pos_leverage)
    # ``risk_scale`` is an autonomy-ladder safety multiplier (1.0 at L2/L4, 0.25 at L3).
    risk_amount = equity * limits.risk_per_trade * risk_scale
    notional = min(risk_amount / max(stop_frac, 0.015), equity * limits.max_pos_leverage)
    qty = notional / entry_px
    stop_px = entry_px * (1.0 - stop_frac) if side == "LONG" else entry_px * (1.0 + stop_frac)
    return round(notional, 8), round(qty, 10), round(stop_px, 10)


def build_intent(
    digest: PatternDigest,
    verdict: Verdict,
    *,
    entry_px: float,
    equity: float,
    limits: Limits,
    risk_scale: float = 1.0,
) -> TradeIntent | None:
    """Size a trade from the digest's ATR-derived stop distance.

    Returns None for SKIP/WAIT. Risk per trade is a fraction of equity; the
    notional is capped at ``equity * max_pos_leverage``. The LLM cannot supply
    any of these numbers.
    """
    side = SIDE_FOR_ACTION.get(verdict.action)
    if side is None:
        return None
    notional, qty, stop_px = size_from_stop(
        side=side,
        entry_px=entry_px,
        stop_dist_pct=float(digest.stop_dist_pct),
        equity=equity,
        limits=limits,
        risk_scale=risk_scale,
    )
    return TradeIntent(
        symbol=digest.symbol,
        side=side,  # type: ignore[arg-type]
        fingerprint=digest.fingerprint,
        digest_hash=digest_hash(digest),
        notional=notional,
        qty=qty,
        entry_px=entry_px,
        stop_px=stop_px,
        beta=digest.beta,
        stop_dist_pct=float(digest.stop_dist_pct),
        funding_8h_pct=digest.funding_8h_pct,
    )
