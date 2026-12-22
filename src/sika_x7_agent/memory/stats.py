"""Pattern memory math: shrinkage + lower confidence bound.

Trust must be earned: new patterns are shrunk toward zero and only promoted to
lessons once they have enough samples. ``edge_lcb`` is the expectancy in R
units we are willing to believe.
"""
from __future__ import annotations

import math

from ..contracts import PatternStat


def learn(stat: PatternStat, r_multiple: float) -> PatternStat:
    """Pure update: add one closed-trade R-multiple to a pattern's stats."""
    return PatternStat(
        n=stat.n + 1,
        wins=stat.wins + (1 if r_multiple > 0 else 0),
        sum_r=stat.sum_r + r_multiple,
        sum_r2=stat.sum_r2 + r_multiple * r_multiple,
    )


def edge_lcb(stat: PatternStat, prior_n: int = 10, z: float = 1.0) -> float:
    """Expectancy (R) shrunk toward 0, minus ``z`` standard errors.

    The prior of ``prior_n`` zero-return trades prevents a single lucky win
    from looking like an edge. With n in {0,1} the standard error is not
    estimable, so only the shrunk mean is returned.
    """
    if stat.n == 0:
        return 0.0
    n_eff = stat.n + max(prior_n, 1)
    shrunk_mean = stat.sum_r / n_eff
    if stat.n < 2:
        return shrunk_mean
    raw_mean = stat.sum_r / stat.n
    var = max(stat.sum_r2 / stat.n - raw_mean * raw_mean, 0.0)
    se = math.sqrt(var / stat.n)
    return shrunk_mean - z * se


def is_trusted(stat: PatternStat | None, *, min_samples: int = 30, min_edge: float = 0.0) -> bool:
    if stat is None or stat.n < min_samples:
        return False
    return edge_lcb(stat) > min_edge
