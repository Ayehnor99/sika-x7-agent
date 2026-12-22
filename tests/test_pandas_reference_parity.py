"""Parity check against the pasted ccxt/pandas Radar v1.2 feature math.

The reference is the pasted ``~/Music/sniper_v7/live_radar.py`` (ccxt/pandas
version). The project venv intentionally has no pandas/numpy, so when a system
Python with pandas+numpy is available this test runs the transcribed pandas
formulas on the same synthetic market and compares every published feature to
our stdlib kernel. Otherwise it skips cleanly.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from sika_x7_agent.perception.kernel import (
    closed_4h_bars,
    compute_coin_feature,
    compute_regime,
)
from tests.helpers import NOW_MS, generate_market, raw_from_bars

PANDAS_REF = r"""
import json, sys
import numpy as np
import pandas as pd

d = json.load(open(sys.argv[1]))
now_ms = d["now_ms"]
markets = d["markets"]
four_h = 4 * 3600 * 1000
curr = (now_ms // four_h) * four_h

data_dict = {}
for sym, rows in markets.items():
    cs = sym.replace("USDT", "/USDT:USDT") if sym.endswith("USDT") else sym
    closed = [r for r in rows if int(r[0]) < curr]
    if len(closed) < 185:
        continue
    df = pd.DataFrame(
        [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])]
         for r in closed],
        columns=["ts", "open", "high", "low", "close", "volume"],
    )
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    df = df.drop_duplicates("ts").set_index("ts").sort_index()
    data_dict[cs] = df

btc_col = "BTC/USDT:USDT"
btc_idx = data_dict[btc_col].index
o, h, l, c, v = {}, {}, {}, {}, {}
for sym, df in data_dict.items():
    al = df.reindex(btc_idx)
    valid_c = al["close"].dropna()
    if len(valid_c) < 185:
        continue
    if sym != btc_col and (valid_c.pct_change() == 0).mean() > 0.10:
        continue
    o[sym], h[sym], l[sym], c[sym], v[sym] = (
        al["open"], al["high"], al["low"], al["close"], al["volume"]
    )
p4 = {k: pd.DataFrame(dd) for k, dd in
      [("open", o), ("high", h), ("low", l), ("close", c), ("volume", v)]}
closes, highs, lows, vols = p4["close"], p4["high"], p4["low"], p4["volume"]
alt_cols = [x for x in closes.columns if x != btc_col]
btc_c = closes[btc_col]
btc_fast = btc_c.ewm(span=20, adjust=False).mean().iloc[-1]
btc_slow = btc_c.ewm(span=60, adjust=False).mean().iloc[-1]
btc_px_closed = btc_c.iloc[-1]
regime = (
    "BULL" if (btc_px_closed > btc_fast and btc_fast > btc_slow)
    else ("BEAR" if (btc_px_closed < btc_fast and btc_fast < btc_slow) else "CHOP")
)
dvol_24h = (closes * vols).rolling(6).sum().iloc[-1]
rets = np.log(closes / closes.shift(1))
btc_r, alt_r = rets[btc_col], rets[alt_cols]
beta_df = alt_r.rolling(60).cov(btc_r).div(btc_r.rolling(60).var(), axis=0).clip(0.3, 2.5)
corr10_s = alt_r.rolling(60).corr(btc_r).iloc[-1]
corr30_s = alt_r.rolling(180).corr(btc_r).iloc[-1]
beta_s = beta_df.iloc[-1]
resid_df = alt_r - beta_df.mul(btc_r, axis=0)
res_24_df = resid_df.rolling(6).sum()
z_24_s = (res_24_df / (res_24_df.rolling(42).std() + 1e-9)).iloc[-1]
rs_7d_s = resid_df.rolling(42).sum().iloc[-1] * 100.0
prev_c = closes[alt_cols].shift(1)
atr_s = np.maximum(
    highs[alt_cols] - lows[alt_cols],
    np.maximum((highs[alt_cols] - prev_c).abs(), (lows[alt_cols] - prev_c).abs()),
).rolling(14).mean().iloc[-1]
out = {
    "n_bars": len(btc_idx),
    "btc": {
        "closed": float(btc_px_closed),
        "ema20": float(btc_fast),
        "ema60": float(btc_slow),
        "regime": regime,
    },
    "features": {},
}
for sym in alt_cols:
    nl = sym.replace("/USDT:USDT", "USDT")
    vals = {
        "dvol_24h": dvol_24h.get(sym),
        "corr10": corr10_s.get(sym),
        "corr30": corr30_s.get(sym),
        "beta": beta_s.get(sym),
        "z_24h": z_24_s.get(sym),
        "rs_7d": rs_7d_s.get(sym),
        "atr_14": atr_s.get(sym),
        "closed_px": closes[sym].iloc[-1],
        "last_bar_hi": highs[sym].iloc[-1],
        "last_bar_lo": lows[sym].iloc[-1],
    }
    out["features"][nl] = {
        k: (None if pd.isna(val) else float(val)) for k, val in vals.items()
    }
print(json.dumps(out))
"""

FEATURE_KEYS = (
    "dvol_24h", "corr10", "corr30", "beta", "z_24h", "rs_7d", "atr_14",
    "closed_px", "last_bar_hi", "last_bar_lo",
)


def _system_python_with_pandas() -> str:
    for candidate in ("/usr/bin/python3", shutil.which("python3")):
        if not candidate or not Path(candidate).exists():
            continue
        probe = subprocess.run(
            [candidate, "-c", "import pandas, numpy"],
            capture_output=True,
            timeout=30,
            check=False,
        )
        if probe.returncode == 0:
            return candidate
    pytest.skip("no system python with pandas+numpy available")


def test_kernel_matches_pasted_pandas_radar_v12_formulas(tmp_path):
    python = _system_python_with_pandas()
    markets = generate_market(now_ms=NOW_MS)
    raw = {sym: raw_from_bars(bars) for sym, bars in markets.items()}
    src = tmp_path / "market.json"
    src.write_text(json.dumps({"now_ms": NOW_MS, "markets": raw}), encoding="utf-8")
    proc = subprocess.run(
        [python, "-c", PANDAS_REF, str(src)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    ref = json.loads(proc.stdout)

    btc_bars = closed_4h_bars(raw["BTCUSDT"], NOW_MS)
    regime = compute_regime(btc_bars)
    assert len(btc_bars) == ref["n_bars"]
    assert regime["regime"] == ref["btc"]["regime"]
    assert regime["closed_px"] == pytest.approx(ref["btc"]["closed"], rel=1e-12, abs=1e-12)
    assert regime["ema20"] == pytest.approx(ref["btc"]["ema20"], rel=1e-12, abs=1e-12)
    assert regime["ema60"] == pytest.approx(ref["btc"]["ema60"], rel=1e-12, abs=1e-12)

    assert set(ref["features"]) == {"SOLUSDT", "DOGEUSDT"}
    for sym, expected in ref["features"].items():
        ours = compute_coin_feature(btc_bars, closed_4h_bars(raw[sym], NOW_MS))
        assert ours is not None
        for key in FEATURE_KEYS:
            assert ours[key] == pytest.approx(expected[key], rel=1e-12, abs=1e-12), (sym, key)
