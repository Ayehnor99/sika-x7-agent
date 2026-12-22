// Footprint core math, partial-bar total resolution and rolling TPS.

export const SikaFootprintCore = (() => {
  function parseUnit(str, fallback = "0.1") {
    const clean = String(str || fallback).trim().replace(/(\.\d*?[1-9])0+$/, "$1").replace(/\.0+$/, "");
    const parts = clean.split(".");
    const decimals = parts[1] ? parts[1].length : 0;
    const digits = (parts[0] || "0") + (parts[1] || "");
    const unitInt = BigInt(digits.replace(/^0+/, "") || "1");
    return { str: clean, decimals, unitInt, rawNum: Number(clean) || Number(fallback) };
  }
  function tickIdxToPrice(tickIdx, tickSpec) {
    return Number(BigInt(tickIdx) * tickSpec.unitInt) / Math.pow(10, tickSpec.decimals);
  }
  function lotsToNum(lots, lotDecimals) {
    return Number(lots) / Math.pow(10, lotDecimals);
  }
  function verifyBarInvariant(bar) {
    if (!bar || !bar.fp) return { ok: true };
    let sb = 0n, sa = 0n;
    for (const pair of bar.levels.values()) { sb += pair[0]; sa += pair[1]; }
    if (sb !== bar.bL) return { ok: false, err: `bid ${sb}!=${bar.bL}` };
    if (sa !== bar.aL) return { ok: false, err: `ask ${sa}!=${bar.aL}` };
    if (bar.bL + bar.aL !== bar.tL) return { ok: false, err: "tot!=bid+ask" };
    if (bar.aL - bar.bL !== bar.dL) return { ok: false, err: "delta!=ask-bid" };
    if (bar.dL < bar.mnL || bar.dL > bar.mxL) return { ok: false, err: "delta out of [min,max]" };
    return { ok: true };
  }
  return { parseUnit, tickIdxToPrice, lotsToNum, verifyBarInvariant };
})();

export function fpResolveBarTotals(f, k, ld, lotsToNum) {
    if (f && f.fp) {
      const fld = Number.isFinite(f.ld) ? f.ld : ld;
      let bv = lotsToNum(f.bL, fld), av = lotsToNum(f.aL, fld);
      const tv = lotsToNum(f.tL, fld);
      const dRaw = lotsToNum(f.dL, fld);
      let v = tv, dv = Number.isFinite(dRaw) ? dRaw : null;
      if (f.pt) {
        // Partial bar: Pulse Bar Vol and CVD must come from the complete kline,
        // never from the truncated footprint sample.
        if (k && k.v != null && isFinite(k.v)) {
          v = k.v;
          if (k.tbv != null && isFinite(k.tbv)) {
            const tbv = k.tbv;
            let kd = 2 * tbv - k.v;
            if (!isFinite(kd)) kd = null;
            if (kd != null) kd = Math.max(-k.v, Math.min(k.v, kd));
            dv = kd; bv = k.v - tbv; av = tbv;
          } else { dv = null; bv = null; av = null; }
        }
      }
      return { bv, av, v, d: dv, minD: lotsToNum(f.mnL, fld), maxD: lotsToNum(f.mxL, fld), liqL: lotsToNum(f.llL, fld), liqS: lotsToNum(f.lsL, fld) };
    }
    if (!k) return null;
    const hasTbv = k.tbv != null && isFinite(k.tbv);
    const tbv = hasTbv ? k.tbv : null;
    let dv = hasTbv ? 2 * tbv - k.v : null;
    if (dv != null && !isFinite(dv)) dv = null;
    if (dv != null) dv = Math.max(-k.v, Math.min(k.v, dv));
    return { bv: hasTbv ? k.v - tbv : null, av: hasTbv ? tbv : null, v: k.v, d: dv, minD: dv == null ? null : Math.min(0, dv), maxD: dv == null ? null : Math.max(0, dv), liqL: 0, liqS: 0 };
  }

export function rollTps(queue, nowMs, windowMs = 5000) {
    const win = windowMs > 0 ? windowMs : 5000;
    while (queue.length && nowMs - queue[0] > win) queue.shift();
    return queue.length / (win / 1000);
  }
