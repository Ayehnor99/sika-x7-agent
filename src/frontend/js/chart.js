// Chart math + SMC structure helpers (pure functions).

export const SikaCore = (() => {
  const IV = {'15s':15e3,'30s':3e4,'1m':6e4,'3m':18e4,'5m':3e5,'15m':9e5,'30m':18e5,'1h':36e5,'2h':72e5,'4h':144e5,'6h':216e5,'12h':432e5,'1d':864e5,'1w':6048e5,'1M':2592e6};
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  function emaTV(arr, p) {
    const out = new Array(arr.length).fill(null);
    if (!arr.length || p < 1) return out;
    const k = 2 / (p + 1);
    if (arr.length < p) { let e = arr[0]; out[0] = e; for (let i = 1; i < arr.length; i++) { e = arr[i]*k + e*(1 - k); out[i] = e; } return out; }
    let sum = 0; for (let i = 0; i < p; i++) sum += arr[i];
    let e = sum / p; out[p - 1] = e;
    for (let i = p; i < arr.length; i++) { e = arr[i]*k + e*(1 - k); out[i] = e; }
    return out;
  }
  function emaSeriesWithNulls(arr, p) {
    const out = new Array(arr.length).fill(null), firstIdx = arr.findIndex(v => v != null);
    if (firstIdx < 0) return out;
    const e = emaTV(arr.slice(firstIdx), p);
    for (let i = 0; i < e.length; i++) out[firstIdx + i] = e[i];
    return out;
  }
  function calcMACD(closes, fast, slow, sig) {
    const ef = emaTV(closes, fast), es = emaTV(closes, slow);
    const macd = closes.map((_, i) => (ef[i] != null && es[i] != null) ? ef[i] - es[i] : null);
    const signal = emaSeriesWithNulls(macd, sig);
    return { macd, signal, hist: macd.map((m, i) => (m != null && signal[i] != null) ? m - signal[i] : null) };
  }
  function boll(a, p = 20, m = 2) {
    const mid = [], up = [], lo = [];
    for (let i = 0; i < a.length; i++) {
      if (i < p - 1) { mid.push(null); up.push(null); lo.push(null); continue; }
      let s = 0; for (let k = i - p + 1; k <= i; k++) s += a[k];
      const mu = s / p; let v = 0; for (let k = i - p + 1; k <= i; k++) v += (a[k] - mu) ** 2;
      const sd = Math.sqrt(v / p); mid.push(mu); up.push(mu + m * sd); lo.push(mu - m * sd);
    }
    return { mid, up, lo };
  }
  function rsi(c, p = 14) {
    const o = new Array(c.length).fill(null); let g = 0, l = 0;
    for (let i = 1; i < c.length; i++) {
      const d = c[i] - c[i - 1], u = d > 0 ? d : 0, n = d < 0 ? -d : 0;
      if (i <= p) { g += u; l += n; if (i === p) { g /= p; l /= p; o[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); } }
      else { g = (g * (p - 1) + u) / p; l = (l * (p - 1) + n) / p; o[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); }
    }
    return o;
  }
  function smaN(a, p) { return a.map((_, i) => { if (i < p - 1) return null; let s = 0; for (let k = i - p + 1; k <= i; k++) { if (a[k] == null) return null; s += a[k]; } return s / p; }); }
  function calcATR(cs, p = 14) { return smaN(cs.map((c, i) => i === 0 ? c.h - c.l : Math.max(c.h - c.l, Math.abs(c.h - cs[i - 1].c), Math.abs(c.l - cs[i - 1].c))), p); }
  function calcATRRMA(cs, p = 200) {
    const out = new Array(cs.length); let a = null;
    for (let i = 0; i < cs.length; i++) {
      const c = cs[i], tr = i === 0 ? (c.h - c.l) : Math.max(c.h - c.l, Math.abs(c.h - cs[i - 1].c), Math.abs(c.l - cs[i - 1].c));
      a = a === null ? tr : a + (tr - a) / Math.min(i + 1, p); out[i] = a;
    }
    return out;
  }
  function calcVWAP(cs, tf) {
    const ivm = IV[tf] || 9e5; let cumPV = 0, cumV = 0, lastBucket = -1;
    return cs.map(c => {
      let bucket = ivm < 864e5 ? Math.floor(c.t / 864e5) : (ivm === 864e5 ? new Date(c.t).getUTCFullYear() * 12 + new Date(c.t).getUTCMonth() : (tf === '1w' ? new Date(c.t).getUTCFullYear() : 0));
      if (bucket !== lastBucket) { cumPV = 0; cumV = 0; lastBucket = bucket; }
      cumPV += ((c.h + c.l + c.c) / 3) * c.v; cumV += c.v;
      return cumV > 0 ? cumPV / cumV : c.c;
    });
  }
  function causalStructureStream(cs, atr200, size) {
    const n = cs.length, ph = new Array(n), pl = new Array(n);
    for (let i = 0; i < n; i++) { const hv = (cs[i].h - cs[i].l) >= 2.0 * atr200[i]; ph[i] = hv ? cs[i].l : cs[i].h; pl[i] = hv ? cs[i].h : cs[i].l; }
    let leg = 0, trend = 0, hi = null, lo = null, top = null, bot = null, topI = 0, botI = 0, obs = [];
    const snaps = new Array(n), events = [];
    for (let i = 0; i < n; i++) {
      const c = cs[i], surviving = [];
      for (const ob of obs) { if (!(i > ob.born && ((ob.dir === 1 && c.l < ob.lo) || (ob.dir === -1 && c.h > ob.hi)))) surviving.push(ob); }
      obs = surviving.length > 16 ? surviving.slice(-16) : surviving;
      const p = i - size;
      if (p >= 0) {
        let nl = leg;
        if (p + 1 <= i) { let mx = -Infinity, mn = Infinity; for (let j = p + 1; j <= i; j++) { if (cs[j].h > mx) mx = cs[j].h; if (cs[j].l < mn) mn = cs[j].l; } if (cs[p].h > mx) nl = -1; else if (cs[p].l < mn) nl = 1; }
        if (nl !== leg) { if (nl === -1) { hi = { v: cs[p].h, i: p, x: false }; top = cs[p].h; topI = p; } else { lo = { v: cs[p].l, i: p, x: false }; bot = cs[p].l; botI = p; } leg = nl; }
      }
      if (top != null && c.h > top) { top = c.h; topI = i; }
      if (bot != null && c.l < bot) { bot = c.l; botI = i; }
      const barEvents = [];
      if (hi && !hi.x && c.c > hi.v) {
        const kind = trend === -1 ? 'CHoCH' : 'BOS'; hi.x = true; trend = 1;
        let k = i; if (hi.i + 1 <= i) { k = hi.i + 1; for (let j = hi.i + 1; j <= i; j++) if (pl[j] < pl[k]) k = j; }
        const ob = { dir: 1, hi: ph[k], lo: pl[k], idx: k, born: i }; obs.push(ob);
        const ev = { kind, dir: 1, level: hi.v, x0: hi.i, x1: i, ob }; events.push(ev); barEvents.push(ev);
      }
      if (lo && !lo.x && c.c < lo.v) {
        const kind = trend === 1 ? 'CHoCH' : 'BOS'; lo.x = true; trend = -1;
        let k = i; if (lo.i + 1 <= i) { k = lo.i + 1; for (let j = lo.i + 1; j <= i; j++) if (ph[j] > ph[k]) k = j; }
        const ob = { dir: -1, hi: ph[k], lo: pl[k], idx: k, born: i }; obs.push(ob);
        const ev = { kind, dir: -1, level: lo.v, x0: lo.i, x1: i, ob }; events.push(ev); barEvents.push(ev);
      }
      snaps[i] = { trend, top, bot, topI, botI, obs: obs.slice(), events: barEvents };
    }
    return { snaps, events, latest: n ? snaps[n - 1] : { trend: 0, top: null, bot: null, topI: 0, botI: 0, obs: [], events: [] } };
  }
  function causalFvgStream(cs) {
    const n = cs.length, snaps = new Array(n); for (let i = 0; i < Math.min(2, n); i++) snaps[i] = [];
    let active = [], cum = 0;
    for (let i = 2; i < n; i++) {
      const c = cs[i]; active = active.filter(f => !((f.dir === 1 && c.l < f.bot) || (f.dir === -1 && c.h > f.top)));
      const m = cs[i - 1];
      if (m.o > 0) {
        const delta = (m.c - m.o) / (m.o * 100.0); cum += Math.abs(delta); const thr = cum / (i - 1) * 2.0;
        if (c.l > cs[i - 2].h && m.c > cs[i - 2].h && delta > thr) active.push({ dir: 1, top: c.l, bot: cs[i - 2].h, idx: i - 1, born: i });
        else if (c.h < cs[i - 2].l && m.c < cs[i - 2].l && -delta > thr) active.push({ dir: -1, top: cs[i - 2].l, bot: c.h, idx: i - 1, born: i });
      }
      if (active.length > 12) active = active.slice(-12); snaps[i] = active.slice();
    }
    return { snaps, latest: n ? snaps[n - 1] : [] };
  }
  function causalEqStream(cs, atr200, size = 3, thr = 0.12) {
    const n = cs.length, snaps = new Array(n), history = []; let leg = 0, ph = null, pl = null, pools = [];
    for (let i = 0; i < n; i++) {
      const c = cs[i]; let sweptDir = 0; const remaining = [];
      for (const eq of pools) {
        if (eq.dir === 1 && c.l < eq.level) { if (c.c >= eq.level) sweptDir = 1; continue; }
        if (eq.dir === -1 && c.h > eq.level) { if (c.c <= eq.level) sweptDir = -1; continue; }
        remaining.push(eq);
      }
      pools = remaining.length > 10 ? remaining.slice(-10) : remaining;
      if (i >= size) {
        const p = i - size; let mx = -Infinity, mn = Infinity;
        for (let j = p + 1; j <= i; j++) { if (cs[j].h > mx) mx = cs[j].h; if (cs[j].l < mn) mn = cs[j].l; }
        const nl = cs[p].h > mx ? -1 : (cs[p].l < mn ? 1 : leg);
        if (nl !== leg) {
          if (nl === -1) {
            if (ph && Math.abs(ph.v - cs[p].h) < thr * atr200[i]) { const item = { kind: 'EQH', dir: -1, level: (ph.v + cs[p].h) / 2.0, x0: ph.i, x1: p }; pools.push(item); history.push(item); }
            ph = { v: cs[p].h, i: p };
          } else {
            if (pl && Math.abs(pl.v - cs[p].l) < thr * atr200[i]) { const item = { kind: 'EQL', dir: 1, level: (pl.v + cs[p].l) / 2.0, x0: pl.i, x1: p }; pools.push(item); history.push(item); }
            pl = { v: cs[p].l, i: p };
          }
          leg = nl;
        }
      }
      snaps[i] = { pools: pools.slice(), sweptDir };
    }
    return { snaps, history, latest: n ? snaps[n - 1] : { pools: [], sweptDir: 0 } };
  }
  function buildSmcContext(cs, smcCfg) {
    const swLen = smcCfg?.sw || 50, itLen = smcCfg?.it || 5, eqLen = smcCfg?.eq || 3, atr200 = calcATRRMA(cs, 200);
    return { atr200, swLen, itLen, eqLen, sw: causalStructureStream(cs, atr200, swLen), it: causalStructureStream(cs, atr200, itLen), fvg: causalFvgStream(cs), eq: causalEqStream(cs, atr200, eqLen, 0.12) };
  }
  return { IV, clamp, emaTV, calcMACD, boll, rsi, smaN, calcATR, calcVWAP, buildSmcContext };
})();
