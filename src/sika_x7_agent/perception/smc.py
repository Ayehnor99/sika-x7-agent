"""Pure-Python SMC structure engine ported from smc_bot.py and the chart UI.

Causal LuxAlgo-style swing/internal structure (BOS, CHoCH), order blocks,
fair value gaps, equal highs/lows, and premium/discount context. Two views:
compact 4H radar tags (``smc_structure_tags``) and a closed-bar chart snapshot
(``build_chart_structure_snapshot``) matching the UI's ``SikaCore`` defaults.
Only compact zones/levels leave this module — raw candles never reach the LLM.
"""
from __future__ import annotations

import json
from typing import Any


def calc_atr_rma(bars: list[dict[str, Any]], n: int = 200) -> list[float]:
    out: list[float] = []
    a: float | None = None
    for i, b in enumerate(bars):
        h, low = float(b["h"]), float(b["l"])
        if i == 0:
            tr = h - low
        else:
            pc = float(bars[i - 1]["c"])
            tr = max(h - low, abs(h - pc), abs(low - pc))
        a = tr if a is None else a + (tr - a) / min(i + 1, n)
        out.append(a)
    return out


def analyze(bars: list[dict[str, Any]], atr: list[float], size: int) -> dict[str, Any]:
    n = len(bars)
    if size < 1 or n < 2:
        return {"events": [], "obs": [], "trend": 0, "top": None, "top_i": 0, "bot": None, "bot_i": 0}
    h = [float(b["h"]) for b in bars]
    low = [float(b["l"]) for b in bars]
    close = [float(b["c"]) for b in bars]
    hv = [(h[i] - low[i]) >= 2.0 * atr[i] for i in range(n)]
    ph = [low[i] if hv[i] else h[i] for i in range(n)]
    pl = [h[i] if hv[i] else low[i] for i in range(n)]

    leg = 0
    trend = 0
    hi: list[Any] | None = None
    lo: list[Any] | None = None
    top_i = bot_i = 0
    top = bot = None
    events: list[dict[str, Any]] = []
    obs: list[dict[str, Any]] = []

    for i in range(n):
        for ob in obs:
            if not ob["mit"] and i > ob["born"]:
                if (ob["dir"] == 1 and low[i] < ob["lo"]) or (ob["dir"] == -1 and h[i] > ob["hi"]):
                    ob["mit"] = True
        p = i - size
        if p >= 0:
            window_h = max(h[p + 1 : i + 1]) if p + 1 <= i else -float("inf")
            window_l = min(low[p + 1 : i + 1]) if p + 1 <= i else float("inf")
            if h[p] > window_h:
                nl = -1
            elif low[p] < window_l:
                nl = 1
            else:
                nl = leg
            if nl != leg:
                if nl == -1:
                    hi = [h[p], p, False]
                    top, top_i = h[p], p
                else:
                    lo = [low[p], p, False]
                    bot, bot_i = low[p], p
                leg = nl
        if top is not None and h[i] > top:
            top, top_i = h[i], i
        if bot is not None and low[i] < bot:
            bot, bot_i = low[i], i
        if hi and not hi[2] and close[i] > hi[0]:
            kind = "CHoCH" if trend == -1 else "BOS"
            hi[2] = True
            trend = 1
            k = min(range(hi[1] + 1, i + 1), key=lambda j: pl[j]) if hi[1] + 1 <= i else i
            ob = {"dir": 1, "hi": ph[k], "lo": pl[k], "idx": k, "born": i, "mit": False}
            obs.append(ob)
            events.append({"kind": kind, "dir": 1, "level": hi[0], "x0": hi[1], "x1": i, "ob": ob})
        if lo and not lo[2] and close[i] < lo[0]:
            kind = "CHoCH" if trend == 1 else "BOS"
            lo[2] = True
            trend = -1
            k = max(range(lo[1] + 1, i + 1), key=lambda j: ph[j]) if lo[1] + 1 <= i else i
            ob = {"dir": -1, "hi": ph[k], "lo": pl[k], "idx": k, "born": i, "mit": False}
            obs.append(ob)
            events.append({"kind": kind, "dir": -1, "level": lo[0], "x0": lo[1], "x1": i, "ob": ob})

    return {
        "events": events,
        "obs": [o for o in obs if not o["mit"]],
        "trend": trend,
        "top": top,
        "top_i": top_i,
        "bot": bot,
        "bot_i": bot_i,
    }


def equal_levels(
    bars: list[dict[str, Any]], atr: list[float], size: int = 3, thr: float = 0.12
) -> list[dict[str, Any]]:
    n = len(bars)
    if n < size + 2:
        return []
    h = [float(b["h"]) for b in bars]
    low = [float(b["l"]) for b in bars]
    leg = 0
    ph: tuple[float, int] | None = None
    pl: tuple[float, int] | None = None
    out: list[dict[str, Any]] = []
    for i in range(size, n):
        p = i - size
        if h[p] > max(h[p + 1 : i + 1]):
            nl = -1
        elif low[p] < min(low[p + 1 : i + 1]):
            nl = 1
        else:
            nl = leg
        if nl != leg:
            if nl == -1:
                if ph and abs(ph[0] - h[p]) < thr * atr[i]:
                    out.append({"kind": "EQH", "dir": -1, "level": h[p], "x0": ph[1], "x1": p})
                ph = (h[p], p)
            else:
                if pl and abs(pl[0] - low[p]) < thr * atr[i]:
                    out.append({"kind": "EQL", "dir": 1, "level": low[p], "x0": pl[1], "x1": p})
                pl = (low[p], p)
            leg = nl
    return out


def find_fvgs(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cum = 0.0
    for i in range(2, len(bars)):
        for f in out:
            if not f["mit"] and (
                (f["dir"] == 1 and float(bars[i]["l"]) < f["bot"])
                or (f["dir"] == -1 and float(bars[i]["h"]) > f["top"])
            ):
                f["mit"] = True
        m = bars[i - 1]
        mo = float(m["o"])
        if mo <= 0:
            continue
        delta = (float(m["c"]) - mo) / (mo * 100.0)
        cum += abs(delta)
        thr = cum / (i - 1) * 2.0
        c_i_h, c_i_l = float(bars[i]["h"]), float(bars[i]["l"])
        c_2_h, c_2_l = float(bars[i - 2]["h"]), float(bars[i - 2]["l"])
        mc = float(m["c"])
        if c_i_l > c_2_h and mc > c_2_h and delta > thr:
            out.append({"dir": 1, "top": c_i_l, "bot": c_2_h, "idx": i - 1, "born": i, "mit": False})
        elif c_i_h < c_2_l and mc < c_2_l and -delta > thr:
            out.append({"dir": -1, "top": c_2_l, "bot": c_i_h, "idx": i - 1, "born": i, "mit": False})
    return [f for f in out if not f["mit"]]


# -- Causal chart streams matching the terminal UI's SikaCore.buildSmcContext --
#
# The functions below are a direct port of the UI JavaScript so the copilot can
# read the same order blocks, fair value gaps, equal highs/lows and structure
# breaks the trader sees on the chart. They operate on closed bars only (the
# caller filters via ``parse_closed_bars``); the UI's live forming candle is
# intentionally excluded so outputs never repaint mid-bar.

SMC_SWING_LEN = 50
SMC_INTERNAL_LEN = 5
SMC_EQ_LEN = 3
SMC_EQ_THR = 0.12
SMC_BARS = 1000


def _px(value: float) -> float:
    a = abs(value)
    if a >= 1000:
        return round(value, 2)
    if a >= 1:
        return round(value, 4)
    if a == 0:
        return 0.0
    return float(f"{value:.6g}")


def _dir_label(direction: int) -> str:
    return "bull" if int(direction) == 1 else "bear"


def causal_structure_stream(
    bars: list[dict[str, Any]], atr: list[float], size: int
) -> dict[str, Any]:
    """Causal swing/internal structure stream (BOS, CHoCH, order blocks)."""
    n = len(bars)
    if n == 0:
        return {
            "trend": 0,
            "top": None,
            "top_i": 0,
            "bot": None,
            "bot_i": 0,
            "obs": [],
            "events": [],
        }
    ph = [0.0] * n
    pl = [0.0] * n
    for i, b in enumerate(bars):
        h = float(b["h"])
        low = float(b["l"])
        hv = (h - low) >= 2.0 * atr[i]
        ph[i] = low if hv else h
        pl[i] = h if hv else low
    leg = 0
    trend = 0
    hi: dict[str, Any] | None = None
    lo: dict[str, Any] | None = None
    top: float | None = None
    bot: float | None = None
    top_i = 0
    bot_i = 0
    obs: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    for i in range(n):
        c = bars[i]
        h = float(c["h"])
        low = float(c["l"])
        close = float(c["c"])
        surviving: list[dict[str, Any]] = []
        for ob in obs:
            mitigated = i > ob["born"] and (
                (ob["dir"] == 1 and low < ob["lo"])
                or (ob["dir"] == -1 and h > ob["hi"])
            )
            if not mitigated:
                surviving.append(ob)
        obs = surviving[-16:] if len(surviving) > 16 else surviving
        p = i - size
        if p >= 0:
            nl = leg
            if p + 1 <= i:
                mx = max(float(bars[j]["h"]) for j in range(p + 1, i + 1))
                mn = min(float(bars[j]["l"]) for j in range(p + 1, i + 1))
                if float(bars[p]["h"]) > mx:
                    nl = -1
                elif float(bars[p]["l"]) < mn:
                    nl = 1
            if nl != leg:
                if nl == -1:
                    hi = {"v": float(bars[p]["h"]), "i": p, "x": False}
                    top = float(bars[p]["h"])
                    top_i = p
                else:
                    lo = {"v": float(bars[p]["l"]), "i": p, "x": False}
                    bot = float(bars[p]["l"])
                    bot_i = p
                leg = nl
        if top is not None and h > top:
            top = h
            top_i = i
        if bot is not None and low < bot:
            bot = low
            bot_i = i
        if hi is not None and not hi["x"] and close > hi["v"]:
            kind = "CHoCH" if trend == -1 else "BOS"
            hi["x"] = True
            trend = 1
            k = i
            if hi["i"] + 1 <= i:
                k = hi["i"] + 1
                for j in range(hi["i"] + 1, i + 1):
                    if pl[j] < pl[k]:
                        k = j
            ob = {"dir": 1, "hi": ph[k], "lo": pl[k], "idx": k, "born": i}
            obs.append(ob)
            ev = {
                "kind": kind,
                "dir": 1,
                "level": hi["v"],
                "x0": hi["i"],
                "x1": i,
                "ob": ob,
            }
            events.append(ev)
        if lo is not None and not lo["x"] and close < lo["v"]:
            kind = "CHoCH" if trend == 1 else "BOS"
            lo["x"] = True
            trend = -1
            k = i
            if lo["i"] + 1 <= i:
                k = lo["i"] + 1
                for j in range(lo["i"] + 1, i + 1):
                    if ph[j] > ph[k]:
                        k = j
            ob = {"dir": -1, "hi": ph[k], "lo": pl[k], "idx": k, "born": i}
            obs.append(ob)
            ev = {
                "kind": kind,
                "dir": -1,
                "level": lo["v"],
                "x0": lo["i"],
                "x1": i,
                "ob": ob,
            }
            events.append(ev)
    return {
        "trend": trend,
        "top": top,
        "top_i": top_i,
        "bot": bot,
        "bot_i": bot_i,
        "obs": obs,
        "events": events,
    }


def causal_fvg_stream(bars: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Active fair value gaps after causal mitigation, newest-last (max 12)."""
    n = len(bars)
    if n < 3:
        return []
    active: list[dict[str, Any]] = []
    cum = 0.0
    for i in range(2, n):
        c = bars[i]
        high = float(c["h"])
        low = float(c["l"])
        active = [
            f
            for f in active
            if not (
                (f["dir"] == 1 and low < f["bot"])
                or (f["dir"] == -1 and high > f["top"])
            )
        ]
        m = bars[i - 1]
        mo = float(m["o"])
        if mo > 0:
            delta = (float(m["c"]) - mo) / (mo * 100.0)
            cum += abs(delta)
            thr = cum / (i - 1) * 2.0
            b2 = bars[i - 2]
            c2h = float(b2["h"])
            c2l = float(b2["l"])
            mc = float(m["c"])
            if low > c2h and mc > c2h and delta > thr:
                active.append(
                    {"dir": 1, "top": low, "bot": c2h, "idx": i - 1, "born": i}
                )
            elif high < c2l and mc < c2l and -delta > thr:
                active.append(
                    {"dir": -1, "top": c2l, "bot": high, "idx": i - 1, "born": i}
                )
        if len(active) > 12:
            active = active[-12:]
    return active


def causal_eq_stream(
    bars: list[dict[str, Any]],
    atr: list[float],
    *,
    size: int = SMC_EQ_LEN,
    thr: float = SMC_EQ_THR,
) -> dict[str, Any]:
    """Causal EQH/EQL liquidity pools with sweep tracking (UI parity)."""
    n = len(bars)
    pools: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    sweeps: list[dict[str, Any]] = []
    leg = 0
    ph: dict[str, Any] | None = None
    pl: dict[str, Any] | None = None
    swept_dir = 0
    for i in range(n):
        c = bars[i]
        high = float(c["h"])
        low = float(c["l"])
        close = float(c["c"])
        swept_dir = 0
        remaining: list[dict[str, Any]] = []
        for eq in pools:
            if eq["dir"] == 1 and low < eq["level"]:
                reclaimed = close >= eq["level"]
                if reclaimed:
                    swept_dir = 1
                sweeps.append(
                    {
                        "kind": eq["kind"],
                        "dir": eq["dir"],
                        "level": eq["level"],
                        "x0": eq["x0"],
                        "x1": eq["x1"],
                        "idx": i,
                        "outcome": "reclaimed" if reclaimed else "broken",
                    }
                )
                continue
            if eq["dir"] == -1 and high > eq["level"]:
                rejected = close <= eq["level"]
                if rejected:
                    swept_dir = -1
                sweeps.append(
                    {
                        "kind": eq["kind"],
                        "dir": eq["dir"],
                        "level": eq["level"],
                        "x0": eq["x0"],
                        "x1": eq["x1"],
                        "idx": i,
                        "outcome": "rejected" if rejected else "broken",
                    }
                )
                continue
            remaining.append(eq)
        pools = remaining[-10:] if len(remaining) > 10 else remaining
        if i >= size:
            p = i - size
            mx = max(float(bars[j]["h"]) for j in range(p + 1, i + 1))
            mn = min(float(bars[j]["l"]) for j in range(p + 1, i + 1))
            h_p = float(bars[p]["h"])
            l_p = float(bars[p]["l"])
            nl = -1 if h_p > mx else (1 if l_p < mn else leg)
            if nl != leg:
                if nl == -1:
                    if ph is not None and abs(ph["v"] - h_p) < thr * atr[i]:
                        item = {
                            "kind": "EQH",
                            "dir": -1,
                            "level": (ph["v"] + h_p) / 2.0,
                            "x0": ph["i"],
                            "x1": p,
                        }
                        pools.append(item)
                        history.append(item)
                    ph = {"v": h_p, "i": p}
                else:
                    if pl is not None and abs(pl["v"] - l_p) < thr * atr[i]:
                        item = {
                            "kind": "EQL",
                            "dir": 1,
                            "level": (pl["v"] + l_p) / 2.0,
                            "x0": pl["i"],
                            "x1": p,
                        }
                        pools.append(item)
                        history.append(item)
                    pl = {"v": l_p, "i": p}
                leg = nl
    return {
        "pools": pools,
        "history": history,
        "sweeps": sweeps,
        "swept_dir": swept_dir,
    }


def build_chart_structure_snapshot(
    bars: list[dict[str, Any]],
    symbol: str,
    interval: str,
    *,
    swing_size: int = SMC_SWING_LEN,
    internal_size: int = SMC_INTERNAL_LEN,
    eq_size: int = SMC_EQ_LEN,
    eq_thr: float = SMC_EQ_THR,
) -> dict[str, Any]:
    """Compact closed-bar SMC snapshot (OB, FVG, EQH/EQL, BOS/CHoCH, zone).

    Never includes raw candle/series data — only scalar levels and compact
    lists of the latest visible zones/events. Form output mirrors the UI's
    display limits so SIKA reads what the trader sees.
    """
    sym = str(symbol or "").strip().upper()
    n = len(bars)
    if n < 2:
        return {
            "symbol": sym,
            "interval": interval,
            "available": False,
            "reason": "not_enough_closed_bars",
            "bars": n,
        }
    atr = calc_atr_rma(bars, 200)
    sw = causal_structure_stream(bars, atr, swing_size)
    it = causal_structure_stream(bars, atr, internal_size)
    fvgs = causal_fvg_stream(bars)
    eq = causal_eq_stream(bars, atr, size=eq_size, thr=eq_thr)

    last = bars[-1]
    close = float(last["c"])

    def age(idx: int) -> int:
        return max(0, n - 1 - int(idx))

    # Order blocks: same slices the UI draws/details (internal last 6, swing last 3).
    obs_out: list[dict[str, Any]] = []
    for stream, items in (("internal", it["obs"][-6:]), ("swing", sw["obs"][-3:])):
        for ob in items:
            obs_out.append(
                {
                    "stream": stream,
                    "dir": _dir_label(ob["dir"]),
                    "lo": _px(float(ob["lo"])),
                    "hi": _px(float(ob["hi"])),
                    "born_bars_ago": age(ob["born"]),
                }
            )
    obs_out.sort(key=lambda o: o["born_bars_ago"])

    # FVGs: same last-8 active gaps the UI draws.
    fvgs_out = [
        {
            "dir": _dir_label(f["dir"]),
            "top": _px(float(f["top"])),
            "bot": _px(float(f["bot"])),
            "age_bars": age(f["born"]),
        }
        for f in fvgs[-8:][::-1]
    ]

    eq_active = [
        {
            "kind": p["kind"],
            "level": _px(float(p["level"])),
            "born_bars_ago": age(p["x1"]),
        }
        for p in eq["pools"][-4:][::-1]
    ]
    swept_recent = [
        {
            "kind": s["kind"],
            "level": _px(float(s["level"])),
            "outcome": s["outcome"],
            "bars_ago": age(s["idx"]),
        }
        for s in eq["sweeps"][-3:][::-1]
    ]

    hit_ob = None
    for stream, items in (("internal", it["obs"]), ("swing", sw["obs"])):
        for ob in reversed(items):
            if float(ob["lo"]) <= close <= float(ob["hi"]):
                hit_ob = {
                    "stream": stream,
                    "dir": _dir_label(ob["dir"]),
                    "lo": _px(float(ob["lo"])),
                    "hi": _px(float(ob["hi"])),
                }
                break
        if hit_ob is not None:
            break
    hit_fvg = None
    for f in reversed(fvgs):
        if float(f["bot"]) <= close <= float(f["top"]):
            hit_fvg = {
                "dir": _dir_label(f["dir"]),
                "top": _px(float(f["top"])),
                "bot": _px(float(f["bot"])),
            }
            break

    swept_kind = "EQL" if eq["swept_dir"] == 1 else ("EQH" if eq["swept_dir"] == -1 else None)
    if hit_ob and hit_fvg:
        reaction = f"Confluence: Inside {hit_ob['dir'].title()} OB + FVG"
    elif hit_ob:
        reaction = f"Tapping {hit_ob['dir'].title()} OB"
    elif hit_fvg:
        reaction = f"Filling {hit_fvg['dir'].title()} FVG"
    elif eq["swept_dir"] == 1:
        reaction = "Swept EQL & reclaimed"
    elif eq["swept_dir"] == -1:
        reaction = "Swept EQH & rejected"
    else:
        reaction = "Scanning nearest OB / FVG / Pool."

    events: list[tuple[str, dict[str, Any]]] = [
        ("internal", e) for e in it["events"]
    ] + [("swing", e) for e in sw["events"]]
    events.sort(key=lambda pair: pair[1]["x1"])
    last_break = None
    if events:
        stream, ev = events[-1]
        last_break = {
            "kind": "CHoCH" if ev["kind"] == "CHoCH" else "BOS",
            "dir": _dir_label(ev["dir"]),
            "level": _px(float(ev["level"])),
            "stream": stream,
            "bars_ago": age(ev["x1"]),
        }

    out: dict[str, Any] = {
        "symbol": sym,
        "interval": interval,
        "available": True,
        "source": "closed_klines",
        "closed_bars_only": True,
        "bars": n,
        "as_of_ms": int(last["ts"]),
        "closed_at_ms": int(last["ct"]),
        "last_close": _px(close),
        "config": {
            "swing_len": swing_size,
            "internal_len": internal_size,
            "eq_len": eq_size,
            "eq_thr": eq_thr,
        },
        "swing_trend": (
            "bull" if sw["trend"] == 1 else ("bear" if sw["trend"] == -1 else "flat")
        ),
        "internal_trend": (
            "bull" if it["trend"] == 1 else ("bear" if it["trend"] == -1 else "flat")
        ),
        "counts": {
            "ob": len(it["obs"]) + len(sw["obs"]),
            "fvg": len(fvgs),
            "eq_pools": len(eq["pools"]),
        },
        "order_blocks": obs_out,
        "fvgs": fvgs_out,
        "eq_pools": eq_active,
        "eq_swept_recent": swept_recent,
        "inside_ob": hit_ob,
        "inside_fvg": hit_fvg,
        "eq_swept": swept_kind,
        "reaction": reaction,
        "last_break": last_break,
        "note": (
            "Same SMC rules as chart UI defaults (swing 50/internal 5/eq 3), computed on "
            "closed bars only; the live forming candle and any UI-customized lengths/layers "
            "are not included, so levels may differ until the bar closes."
        ),
    }
    top, bot = sw.get("top"), sw.get("bot")
    if top is not None and bot is not None and top > bot:
        zp = max(0.0, min(100.0, (close - bot) / (top - bot) * 100.0))
        out["swing_high"] = _px(float(top))
        out["swing_low"] = _px(float(bot))
        out["equilibrium"] = _px((float(top) + float(bot)) / 2.0)
        out["zone_pct"] = round(zp, 1)
        out["zone"] = (
            "discount" if zp < 45.0 else ("premium" if zp > 55.0 else "equilibrium")
        )
        out["swing_high_label"] = "Strong High" if sw["trend"] == -1 else "Weak High"
        out["swing_low_label"] = "Strong Low" if sw["trend"] == 1 else "Weak Low"
    json_size = len(json.dumps(out, separators=(",", ":"), allow_nan=False))
    # Defensive: keep tool payload compact (levels only, bounded lists).
    if json_size > 3200:
        out["order_blocks"] = out["order_blocks"][:5]
        out["fvgs"] = out["fvgs"][:5]
        out["eq_swept_recent"] = out["eq_swept_recent"][:2]
    return out


def smc_structure_tags(
    bars: list[dict[str, Any]],
    *,
    swing_size: int = 50,
    internal_size: int = 5,
    eq_size: int = 3,
    eq_thr: float = 0.12,
    max_tags: int = 6,
) -> list[str]:
    """Return up to ``max_tags`` compact structure tags for the latest bar."""
    n = len(bars)
    if n < 20:
        return []
    swing_size = min(swing_size, max(2, n // 2))
    internal_size = min(internal_size, max(1, n // 4))
    eq_size = min(eq_size, max(1, n // 8))
    atr = calc_atr_rma(bars)
    sw = analyze(bars, atr, swing_size)
    it = analyze(bars, atr, internal_size)
    eq = equal_levels(bars, atr, eq_size, eq_thr)
    fvgs = find_fvgs(bars)

    last = bars[-1]
    close = float(last["c"])
    atr_now = atr[-1] if atr and atr[-1] > 0 else max(close * 0.005, 1e-9)
    tags: list[str] = []

    def add(tag: str) -> None:
        if tag not in tags and len(tags) < max_tags:
            tags.append(tag)

    events = sorted(it["events"] + sw["events"], key=lambda e: e["x1"])
    for ev in events[-2:]:
        if ev["x1"] >= n - 10:
            kind = "CHOCH" if ev["kind"] == "CHoCH" else "BOS"
            add(f"{kind}_{'UP' if ev['dir'] == 1 else 'DOWN'}")

    for ob in (sw["obs"] + it["obs"])[-6:]:
        if float(ob["lo"]) <= close <= float(ob["hi"]):
            add("OB_BULL_RETEST" if ob["dir"] == 1 else "OB_BEAR_RETEST")
            break

    for fvg in fvgs[-6:]:
        if float(fvg["bot"]) <= close <= float(fvg["top"]):
            add("FVG_BULL" if fvg["dir"] == 1 else "FVG_BEAR")
            break

    for level in eq[-4:]:
        if level["x1"] >= n - 12 and abs(close - level["level"]) <= 0.5 * atr_now:
            add("EQH" if level["kind"] == "EQH" else "EQL")

    top, bot = sw.get("top"), sw.get("bot")
    if top is not None and bot is not None and top > bot:
        pct = (close - bot) / (top - bot)
        if pct < 0.5:
            add("DISCOUNT")
        elif pct > 0.5:
            add("PREMIUM")
        else:
            add("EQUILIBRIUM")

    return tags
