"""Turn radar features + SMC tags into a compact, guarded PatternDigest.

Two integrity rules live here, before anything reaches the LLM:

1. **Fingerprint integrity** — the fingerprint is recomputed from the digest's
   own rounded fields and must match. A tampered or inconsistent digest is
   rejected, so the memory key can never silently drift from the facts.
2. **Token budget** — a digest must fit in ``DIGEST_BUDGET_BYTES`` (512 bytes,
   roughly 125 tokens). Raw series and oversized payloads are blocked by
   ``raw_data_guard``.

Analytics fields (change, ATR%, dollar volume, relative volume, 7d range) are
compact closed-bar summaries that let the LLM reason about volume and range
without ever seeing candles. They are deliberately excluded from the
fingerprint so historical memory keys stay stable across upgrades.
"""
from __future__ import annotations

import math
from typing import Any

from ..contracts import PatternDigest, raw_data_guard

DIGEST_BUDGET_BYTES = 512
MAX_ABS_Z = 8.0
MAX_STRUCTURE_TAGS = 6


def _z_bucket(z: float) -> str:
    if z <= -1.5:
        return "z<=-1.5"
    if z < -0.5:
        return "z-1.5..-0.5"
    if z <= 0.5:
        return "zMID"
    if z <= 1.5:
        return "z0.5..1.5"
    return "z>=1.5"


def _beta_bucket(beta: float) -> str:
    if beta < 1.5:
        return "b1.15-1.5"
    if beta < 2.0:
        return "b1.5-2"
    return "b>=2"


def _funding_bucket(funding_rate: float) -> str:
    if funding_rate >= 0.0008:
        return "fundHIGH"
    if funding_rate <= -0.0005:
        return "fundNEG"
    return "fundOK"


def _atr_bucket(stop_dist_pct: float) -> str:
    if stop_dist_pct < 2.0:
        return "atr<2%"
    if stop_dist_pct < 4.0:
        return "atr2-4%"
    return "atr>=4%"


def make_fingerprint(
    *,
    regime: str,
    z: float,
    beta: float,
    funding_rate: float,
    stop_dist_pct: float,
    structure: list[str],
) -> str:
    struct_key = "+".join(structure[:2]) if structure else "NONE"
    return "|".join(
        [
            regime,
            _z_bucket(z),
            _beta_bucket(beta),
            _funding_bucket(funding_rate),
            _atr_bucket(stop_dist_pct),
            struct_key,
        ]
    )


def validate_digest(digest: PatternDigest, *, max_bytes: int = DIGEST_BUDGET_BYTES) -> PatternDigest:
    """Fail closed on inconsistent, noisy, or oversized digests.

    Called by ``build_digest`` at the source and by the Judge immediately before
    any model call, so a compromised or buggy producer cannot smuggle facts past
    the boundary.
    """
    raw_data_guard(digest, max_bytes=max_bytes)
    if len(digest.structure) != len(set(digest.structure)):
        raise ValueError("duplicate structure tags")
    if not math.isfinite(digest.residual_z) or abs(digest.residual_z) > MAX_ABS_Z:
        raise ValueError("residual_z outside plausible range")
    expected = make_fingerprint(
        regime=digest.regime,
        z=digest.residual_z,
        beta=digest.beta,
        funding_rate=digest.funding_8h_pct / 100.0,
        stop_dist_pct=digest.stop_dist_pct,
        structure=digest.structure,
    )
    if expected != digest.fingerprint:
        raise ValueError("fingerprint does not match digest fields")
    return digest


def build_digest(
    *,
    symbol: str,
    regime: str,
    feat: dict[str, Any],
    structure: list[str],
    funding_8h_pct: float,
    stop_dist_pct: float,
    memory_edge: float | None = None,
) -> PatternDigest:
    # Deduplicate tags (order-preserving) before they are fingerprinted or sent.
    tags = list(dict.fromkeys(tag for tag in structure if tag))[:MAX_STRUCTURE_TAGS]
    # Round first, then fingerprint, so the memory key is derived from exactly
    # the facts the LLM sees (no boundary drift between raw and rounded values).
    z = round(float(feat["z_24h"]), 4)
    corr60 = round(float(feat["corr10"]), 4)
    corr180 = round(float(feat["corr30"]), 4)
    beta = round(float(feat["beta"]), 4)
    funding = round(float(funding_8h_pct), 5)
    stop = round(float(stop_dist_pct), 4)
    chg_24h = round(min(max(float(feat["chg_24h_pct"]), -100.0), 100000.0), 2)
    chg_7d = round(min(max(float(feat["chg_7d_pct"]), -100.0), 100000.0), 2)
    atr_pct = round(min(max(float(feat["atr_pct"]), 0.0), 1000.0), 3)
    dvol_musd = round(min(max(float(feat["dvol_24h_musd"]), 0.0), 1e7), 2)
    vol_ratio = round(min(max(float(feat["vol_ratio_7d"]), 0.0), 10000.0), 3)
    vol_trend = round(min(max(float(feat["vol_trend_pct"]), -100.0), 1e8), 1)
    range_pos = round(min(max(float(feat["range_pos_7d"]), 0.0), 1.0), 4)
    range_pct = round(min(max(float(feat["range_7d_pct"]), 0.0), 100000.0), 2)
    fp = make_fingerprint(
        regime=regime,
        z=z,
        beta=beta,
        funding_rate=funding / 100.0,
        stop_dist_pct=stop,
        structure=tags,
    )
    digest = PatternDigest(
        symbol=symbol,
        fingerprint=fp,
        regime=regime,  # type: ignore[arg-type]
        residual_z=z,
        corr60=corr60,
        corr180=corr180,
        beta=beta,
        structure=tags,
        funding_8h_pct=funding,
        stop_dist_pct=stop,
        memory_edge=round(float(memory_edge), 4) if memory_edge is not None else None,
        chg_24h_pct=chg_24h,
        chg_7d_pct=chg_7d,
        atr_pct=atr_pct,
        dvol_24h_musd=dvol_musd,
        vol_ratio_7d=vol_ratio,
        vol_trend_pct=vol_trend,
        range_pos_7d=range_pos,
        range_7d_pct=range_pct,
    )
    return validate_digest(digest)
