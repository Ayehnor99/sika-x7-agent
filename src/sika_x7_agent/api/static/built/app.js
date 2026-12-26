// src/frontend/js/chart.js
var SikaCore = /* @__PURE__ */ (() => {
  const IV = { "15s": 15e3, "30s": 3e4, "1m": 6e4, "3m": 18e4, "5m": 3e5, "15m": 9e5, "30m": 18e5, "1h": 36e5, "2h": 72e5, "4h": 144e5, "6h": 216e5, "12h": 432e5, "1d": 864e5, "1w": 6048e5, "1M": 2592e6 };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  function emaTV(arr, p) {
    const out = new Array(arr.length).fill(null);
    if (!arr.length || p < 1) return out;
    const k = 2 / (p + 1);
    if (arr.length < p) {
      let e2 = arr[0];
      out[0] = e2;
      for (let i = 1; i < arr.length; i++) {
        e2 = arr[i] * k + e2 * (1 - k);
        out[i] = e2;
      }
      return out;
    }
    let sum = 0;
    for (let i = 0; i < p; i++) sum += arr[i];
    let e = sum / p;
    out[p - 1] = e;
    for (let i = p; i < arr.length; i++) {
      e = arr[i] * k + e * (1 - k);
      out[i] = e;
    }
    return out;
  }
  function emaSeriesWithNulls(arr, p) {
    const out = new Array(arr.length).fill(null), firstIdx = arr.findIndex((v) => v != null);
    if (firstIdx < 0) return out;
    const e = emaTV(arr.slice(firstIdx), p);
    for (let i = 0; i < e.length; i++) out[firstIdx + i] = e[i];
    return out;
  }
  function calcMACD(closes, fast, slow, sig) {
    const ef = emaTV(closes, fast), es = emaTV(closes, slow);
    const macd = closes.map((_, i) => ef[i] != null && es[i] != null ? ef[i] - es[i] : null);
    const signal = emaSeriesWithNulls(macd, sig);
    return { macd, signal, hist: macd.map((m, i) => m != null && signal[i] != null ? m - signal[i] : null) };
  }
  function boll(a, p = 20, m = 2) {
    const mid = [], up = [], lo = [];
    for (let i = 0; i < a.length; i++) {
      if (i < p - 1) {
        mid.push(null);
        up.push(null);
        lo.push(null);
        continue;
      }
      let s = 0;
      for (let k = i - p + 1; k <= i; k++) s += a[k];
      const mu = s / p;
      let v = 0;
      for (let k = i - p + 1; k <= i; k++) v += (a[k] - mu) ** 2;
      const sd = Math.sqrt(v / p);
      mid.push(mu);
      up.push(mu + m * sd);
      lo.push(mu - m * sd);
    }
    return { mid, up, lo };
  }
  function rsi(c, p = 14) {
    const o = new Array(c.length).fill(null);
    let g = 0, l = 0;
    for (let i = 1; i < c.length; i++) {
      const d = c[i] - c[i - 1], u = d > 0 ? d : 0, n = d < 0 ? -d : 0;
      if (i <= p) {
        g += u;
        l += n;
        if (i === p) {
          g /= p;
          l /= p;
          o[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
        }
      } else {
        g = (g * (p - 1) + u) / p;
        l = (l * (p - 1) + n) / p;
        o[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
      }
    }
    return o;
  }
  function smaN(a, p) {
    return a.map((_, i) => {
      if (i < p - 1) return null;
      let s = 0;
      for (let k = i - p + 1; k <= i; k++) {
        if (a[k] == null) return null;
        s += a[k];
      }
      return s / p;
    });
  }
  function calcATR(cs, p = 14) {
    return smaN(cs.map((c, i) => i === 0 ? c.h - c.l : Math.max(c.h - c.l, Math.abs(c.h - cs[i - 1].c), Math.abs(c.l - cs[i - 1].c))), p);
  }
  function calcATRRMA(cs, p = 200) {
    const out = new Array(cs.length);
    let a = null;
    for (let i = 0; i < cs.length; i++) {
      const c = cs[i], tr = i === 0 ? c.h - c.l : Math.max(c.h - c.l, Math.abs(c.h - cs[i - 1].c), Math.abs(c.l - cs[i - 1].c));
      a = a === null ? tr : a + (tr - a) / Math.min(i + 1, p);
      out[i] = a;
    }
    return out;
  }
  function calcVWAP(cs, tf) {
    const ivm = IV[tf] || 9e5;
    let cumPV = 0, cumV = 0, lastBucket = -1;
    return cs.map((c) => {
      let bucket = ivm < 864e5 ? Math.floor(c.t / 864e5) : ivm === 864e5 ? new Date(c.t).getUTCFullYear() * 12 + new Date(c.t).getUTCMonth() : tf === "1w" ? new Date(c.t).getUTCFullYear() : 0;
      if (bucket !== lastBucket) {
        cumPV = 0;
        cumV = 0;
        lastBucket = bucket;
      }
      cumPV += (c.h + c.l + c.c) / 3 * c.v;
      cumV += c.v;
      return cumV > 0 ? cumPV / cumV : c.c;
    });
  }
  function causalStructureStream(cs, atr200, size) {
    const n = cs.length, ph = new Array(n), pl = new Array(n);
    for (let i = 0; i < n; i++) {
      const hv = cs[i].h - cs[i].l >= 2 * atr200[i];
      ph[i] = hv ? cs[i].l : cs[i].h;
      pl[i] = hv ? cs[i].h : cs[i].l;
    }
    let leg = 0, trend = 0, hi = null, lo = null, top = null, bot = null, topI = 0, botI = 0, obs = [];
    const snaps = new Array(n), events = [];
    for (let i = 0; i < n; i++) {
      const c = cs[i], surviving = [];
      for (const ob of obs) {
        if (!(i > ob.born && (ob.dir === 1 && c.l < ob.lo || ob.dir === -1 && c.h > ob.hi))) surviving.push(ob);
      }
      obs = surviving.length > 16 ? surviving.slice(-16) : surviving;
      const p = i - size;
      if (p >= 0) {
        let nl = leg;
        if (p + 1 <= i) {
          let mx = -Infinity, mn = Infinity;
          for (let j = p + 1; j <= i; j++) {
            if (cs[j].h > mx) mx = cs[j].h;
            if (cs[j].l < mn) mn = cs[j].l;
          }
          if (cs[p].h > mx) nl = -1;
          else if (cs[p].l < mn) nl = 1;
        }
        if (nl !== leg) {
          if (nl === -1) {
            hi = { v: cs[p].h, i: p, x: false };
            top = cs[p].h;
            topI = p;
          } else {
            lo = { v: cs[p].l, i: p, x: false };
            bot = cs[p].l;
            botI = p;
          }
          leg = nl;
        }
      }
      if (top != null && c.h > top) {
        top = c.h;
        topI = i;
      }
      if (bot != null && c.l < bot) {
        bot = c.l;
        botI = i;
      }
      const barEvents = [];
      if (hi && !hi.x && c.c > hi.v) {
        const kind = trend === -1 ? "CHoCH" : "BOS";
        hi.x = true;
        trend = 1;
        let k = i;
        if (hi.i + 1 <= i) {
          k = hi.i + 1;
          for (let j = hi.i + 1; j <= i; j++) if (pl[j] < pl[k]) k = j;
        }
        const ob = { dir: 1, hi: ph[k], lo: pl[k], idx: k, born: i };
        obs.push(ob);
        const ev = { kind, dir: 1, level: hi.v, x0: hi.i, x1: i, ob };
        events.push(ev);
        barEvents.push(ev);
      }
      if (lo && !lo.x && c.c < lo.v) {
        const kind = trend === 1 ? "CHoCH" : "BOS";
        lo.x = true;
        trend = -1;
        let k = i;
        if (lo.i + 1 <= i) {
          k = lo.i + 1;
          for (let j = lo.i + 1; j <= i; j++) if (ph[j] > ph[k]) k = j;
        }
        const ob = { dir: -1, hi: ph[k], lo: pl[k], idx: k, born: i };
        obs.push(ob);
        const ev = { kind, dir: -1, level: lo.v, x0: lo.i, x1: i, ob };
        events.push(ev);
        barEvents.push(ev);
      }
      snaps[i] = { trend, top, bot, topI, botI, obs: obs.slice(), events: barEvents };
    }
    return { snaps, events, latest: n ? snaps[n - 1] : { trend: 0, top: null, bot: null, topI: 0, botI: 0, obs: [], events: [] } };
  }
  function causalFvgStream(cs) {
    const n = cs.length, snaps = new Array(n);
    for (let i = 0; i < Math.min(2, n); i++) snaps[i] = [];
    let active = [], cum = 0;
    for (let i = 2; i < n; i++) {
      const c = cs[i];
      active = active.filter((f) => !(f.dir === 1 && c.l < f.bot || f.dir === -1 && c.h > f.top));
      const m = cs[i - 1];
      if (m.o > 0) {
        const delta = (m.c - m.o) / (m.o * 100);
        cum += Math.abs(delta);
        const thr = cum / (i - 1) * 2;
        if (c.l > cs[i - 2].h && m.c > cs[i - 2].h && delta > thr) active.push({ dir: 1, top: c.l, bot: cs[i - 2].h, idx: i - 1, born: i });
        else if (c.h < cs[i - 2].l && m.c < cs[i - 2].l && -delta > thr) active.push({ dir: -1, top: cs[i - 2].l, bot: c.h, idx: i - 1, born: i });
      }
      if (active.length > 12) active = active.slice(-12);
      snaps[i] = active.slice();
    }
    return { snaps, latest: n ? snaps[n - 1] : [] };
  }
  function causalEqStream(cs, atr200, size = 3, thr = 0.12) {
    const n = cs.length, snaps = new Array(n), history = [];
    let leg = 0, ph = null, pl = null, pools = [];
    for (let i = 0; i < n; i++) {
      const c = cs[i];
      let sweptDir = 0;
      const remaining = [];
      for (const eq of pools) {
        if (eq.dir === 1 && c.l < eq.level) {
          if (c.c >= eq.level) sweptDir = 1;
          continue;
        }
        if (eq.dir === -1 && c.h > eq.level) {
          if (c.c <= eq.level) sweptDir = -1;
          continue;
        }
        remaining.push(eq);
      }
      pools = remaining.length > 10 ? remaining.slice(-10) : remaining;
      if (i >= size) {
        const p = i - size;
        let mx = -Infinity, mn = Infinity;
        for (let j = p + 1; j <= i; j++) {
          if (cs[j].h > mx) mx = cs[j].h;
          if (cs[j].l < mn) mn = cs[j].l;
        }
        const nl = cs[p].h > mx ? -1 : cs[p].l < mn ? 1 : leg;
        if (nl !== leg) {
          if (nl === -1) {
            if (ph && Math.abs(ph.v - cs[p].h) < thr * atr200[i]) {
              const item = { kind: "EQH", dir: -1, level: (ph.v + cs[p].h) / 2, x0: ph.i, x1: p };
              pools.push(item);
              history.push(item);
            }
            ph = { v: cs[p].h, i: p };
          } else {
            if (pl && Math.abs(pl.v - cs[p].l) < thr * atr200[i]) {
              const item = { kind: "EQL", dir: 1, level: (pl.v + cs[p].l) / 2, x0: pl.i, x1: p };
              pools.push(item);
              history.push(item);
            }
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

// src/frontend/js/footprint.js
var SikaFootprintCore = /* @__PURE__ */ (() => {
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
    for (const pair of bar.levels.values()) {
      sb += pair[0];
      sa += pair[1];
    }
    if (sb !== bar.bL) return { ok: false, err: `bid ${sb}!=${bar.bL}` };
    if (sa !== bar.aL) return { ok: false, err: `ask ${sa}!=${bar.aL}` };
    if (bar.bL + bar.aL !== bar.tL) return { ok: false, err: "tot!=bid+ask" };
    if (bar.aL - bar.bL !== bar.dL) return { ok: false, err: "delta!=ask-bid" };
    if (bar.dL < bar.mnL || bar.dL > bar.mxL) return { ok: false, err: "delta out of [min,max]" };
    return { ok: true };
  }
  return { parseUnit, tickIdxToPrice, lotsToNum, verifyBarInvariant };
})();
function fpResolveBarTotals(f, k, ld, lotsToNum) {
  if (f && f.fp) {
    const fld = Number.isFinite(f.ld) ? f.ld : ld;
    let bv = lotsToNum(f.bL, fld), av = lotsToNum(f.aL, fld);
    const tv = lotsToNum(f.tL, fld);
    const dRaw = lotsToNum(f.dL, fld);
    let v = tv, dv2 = Number.isFinite(dRaw) ? dRaw : null;
    if (f.pt) {
      if (k && k.v != null && isFinite(k.v)) {
        v = k.v;
        if (k.tbv != null && isFinite(k.tbv)) {
          const tbv2 = k.tbv;
          let kd = 2 * tbv2 - k.v;
          if (!isFinite(kd)) kd = null;
          if (kd != null) kd = Math.max(-k.v, Math.min(k.v, kd));
          dv2 = kd;
          bv = k.v - tbv2;
          av = tbv2;
        } else {
          dv2 = null;
          bv = null;
          av = null;
        }
      }
    }
    return { bv, av, v, d: dv2, minD: lotsToNum(f.mnL, fld), maxD: lotsToNum(f.mxL, fld), liqL: lotsToNum(f.llL, fld), liqS: lotsToNum(f.lsL, fld) };
  }
  if (!k) return null;
  const hasTbv = k.tbv != null && isFinite(k.tbv);
  const tbv = hasTbv ? k.tbv : null;
  let dv = hasTbv ? 2 * tbv - k.v : null;
  if (dv != null && !isFinite(dv)) dv = null;
  if (dv != null) dv = Math.max(-k.v, Math.min(k.v, dv));
  return { bv: hasTbv ? k.v - tbv : null, av: hasTbv ? tbv : null, v: k.v, d: dv, minD: dv == null ? null : Math.min(0, dv), maxD: dv == null ? null : Math.max(0, dv), liqL: 0, liqS: 0 };
}
function rollTps(queue, nowMs, windowMs = 5e3) {
  const win = windowMs > 0 ? windowMs : 5e3;
  while (queue.length && nowMs - queue[0] > win) queue.shift();
  return queue.length / (win / 1e3);
}

// src/frontend/js/icons.js
var ICONS = {
  crosshair: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="12" y1="3" x2="12" y2="8"/><line x1="12" y1="16" x2="12" y2="21"/><line x1="3" y1="12" x2="8" y2="12"/><line x1="16" y1="12" x2="21" y2="12"/></svg>`,
  trendline: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><line x1="6.4" y1="17.6" x2="17.6" y2="6.4"/><circle cx="5" cy="19" r="2"/><circle cx="19" cy="5" r="2"/></svg>`,
  fib: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="10" x2="16.2" y2="10"/><circle cx="18.5" cy="10" r="2"/><line x1="3" y1="14" x2="21" y2="14"/><line x1="7.8" y1="18" x2="21" y2="18"/><circle cx="5.5" cy="18" r="2"/></svg>`,
  pattern: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4"><path d="M5.4 16.5L7.6 7.8M9.4 7.7L11.2 10.6M13.3 10.6L16.1 7.6M17.8 8.2L18.7 14.8M6.6 16.9L10.8 12.8M13.5 12.5L17.4 15.2"/><circle cx="5" cy="18" r="1.7"/><circle cx="8" cy="6.2" r="1.7"/><circle cx="12.1" cy="11.7" r="1.7"/><circle cx="17.2" cy="6.5" r="1.7"/><circle cx="19" cy="16.5" r="1.7"/></svg>`,
  position: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="5.5" cy="6.5" r="1.8"/><line x1="7.5" y1="6.5" x2="20" y2="6.5"/><circle cx="5.5" cy="17.5" r="1.8"/><line x1="7.5" y1="17.5" x2="20" y2="17.5"/><line x1="4" y1="14" x2="20" y2="14" stroke-opacity="0.4"/><path d="M11 8.8v3.6h2.8" stroke-width="1.6"/></svg>`,
  forecast: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><line x1="3" y1="12" x2="21" y2="12" stroke-dasharray="2.4 2.4"/><polyline points="4,16.5 10.5,16.5 19.5,6.5"/></svg>`,
  brush: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M19.5 4.5l-5.2 5.2a2.2 2.2 0 0 1-3.1-3.1"/><path d="M11.6 10.6c-2.6-.2-4.6 1.2-5 3.6-.3 1.8-.9 3.4-2.6 4.3 2.4.5 5.4.5 7.4-.9 2-1.4 2.4-4 .2-7z"/></svg>`,
  text: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M6 7.5V5.5h12v2M12 5.5v13M9.5 18.5h5"/></svg>`,
  icons: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="12" cy="12" r="8.5"/><circle cx="9.2" cy="10" r="0.8" fill="currentColor" stroke="none"/><circle cx="14.8" cy="10" r="0.8" fill="currentColor" stroke="none"/><path d="M8.5 14.3a4.2 4.2 0 0 0 7 0"/></svg>`,
  smart: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="5" x2="4" y2="19"/><line x1="20" y1="5" x2="20" y2="19"/><path d="M12 6.8c.5 3.1 2.1 4.7 5.2 5.2-3.1.5-4.7 2.1-5.2 5.2-.5-3.1-2.1-4.7-5.2-5.2 3.1-.5 4.7-2.1 5.2-5.2z"/></svg>`,
  measure: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M16.2 4.2l3.6 3.6L7.8 19.8 4.2 16.2 16.2 4.2z"/><line x1="13.5" y1="6.9" x2="15.3" y2="8.7"/><line x1="11.1" y1="9.3" x2="12.5" y2="10.7"/><line x1="8.7" y1="11.7" x2="10.5" y2="13.5"/></svg>`,
  zoom: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="10.8" cy="10.8" r="6.3"/><line x1="15.5" y1="15.5" x2="20" y2="20"/><line x1="10.8" y1="8.2" x2="10.8" y2="13.4"/><line x1="8.2" y1="10.8" x2="13.4" y2="10.8"/></svg>`,
  magnet: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M6 19V10a6 6 0 0 1 12 0v9h-3.6v-9a2.4 2.4 0 0 0-4.8 0v9H6z"/><line x1="6" y1="15.2" x2="9.6" y2="15.2"/><line x1="14.4" y1="15.2" x2="18" y2="15.2"/></svg>`,
  stay: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M13.8 4.4l2.8 2.8-8.2 8.2-3.4.6.6-3.4 8.2-8.2z"/><rect x="13" y="15" width="6.5" height="5" rx="1"/><path d="M14.5 15v-1.4a1.75 1.75 0 0 1 3.5 0V15"/></svg>`,
  unlocked: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="11" width="13" height="9" rx="1.8"/><path d="M8.5 11V8a3.5 3.5 0 0 1 6.7-1.4"/><line x1="12" y1="14.6" x2="12" y2="16.5"/></svg>`,
  locked: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="11" width="13" height="9" rx="1.8"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/><line x1="12" y1="14.6" x2="12" y2="16.5"/></svg>`,
  eyeOpen: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11.5s3.5-5.5 9-5.5 9 5.5 9 5.5-2.6 4.1-6.5 5.1M7.3 15.6C4.6 14.3 3 11.5 3 11.5"/><circle cx="11.5" cy="11.5" r="2.2"/></svg>`,
  eyeHidden: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12s3.5-5.5 9-5.5 9 5.5 9 5.5-3.5 5.5-9 5.5S3 12 3 12z"/><line x1="4" y1="4" x2="20" y2="20"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><line x1="4.5" y1="7" x2="19.5" y2="7"/><path d="M9.5 7V5a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1v2"/><path d="M6.8 7l1 12.2a1.5 1.5 0 0 0 1.5 1.3h5.4a1.5 1.5 0 0 0 1.5-1.3L17.2 7"/></svg>`,
  palette: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.3 0 2.2-.8 2.2-1.9 0-1.2-.8-1.9-.8-2.9 0-.9.7-1.6 1.7-1.6h1.5c2 0 3.4-1.5 3.4-3.6A8.4 8.4 0 0 0 12 3.5z"/><circle cx="7.8" cy="10" r="1" fill="currentColor" stroke="none"/><circle cx="10.6" cy="6.9" r="1" fill="currentColor" stroke="none"/><circle cx="15.1" cy="7.1" r="1" fill="currentColor" stroke="none"/><circle cx="17.2" cy="10.3" r="1" fill="currentColor" stroke="none"/></svg>`
};
var S = (body) => `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
var UI_ICONS = {
  sliders: S('<line x1="4" y1="7" x2="20" y2="7"/><line x1="4" y1="12" x2="14" y2="12"/><line x1="4" y1="17" x2="9" y2="17"/><circle cx="17" cy="12" r="2"/><circle cx="12" cy="17" r="2"/>'),
  expand: S('<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>'),
  refresh: S('<path d="M20 11a8 8 0 1 0-2.3 6.3"/><polyline points="20 4 20 11 13 11"/>'),
  close: S('<line x1="6" y1="6" x2="18" y2="18"/><line x1="18" y1="6" x2="6" y2="18"/>'),
  prev: S('<polygon points="6,5 6,19 16,12"/><line x1="19" y1="5" x2="19" y2="19"/>'),
  next: S('<polygon points="18,5 18,19 8,12"/><line x1="5" y1="5" x2="5" y2="19"/>'),
  pause: S('<line x1="8" y1="5" x2="8" y2="19"/><line x1="16" y1="5" x2="16" y2="19"/>'),
  play: S('<polygon points="7,4 20,12 7,20"/>'),
  stop: S('<rect x="6" y="6" width="12" height="12" rx="2"/>'),
  undo: S('<path d="M9 7L4 12l5 5"/><path d="M4 12h9a6 6 0 0 1 6 6"/>'),
  trash: S('<line x1="4" y1="7" x2="20" y2="7"/><path d="M9 7V5h6v2"/><path d="M7 7l1 12h8l1-12"/>'),
  lock: S('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>'),
  unlock: S('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 7-2"/>'),
  gear: S('<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M4.3 7.5l2 1.2M17.7 15.3l2 1.2M4.3 16.5l2-1.2M17.7 8.7l2-1.2"/>'),
  shield: S('<path d="M12 3l8 3v6c0 5-3.4 8.2-8 9-4.6-.8-8-4-8-9V6l8-3z"/><path d="M9.5 12l1.8 1.8L15 10"/>'),
  search: S('<circle cx="10.8" cy="10.8" r="6.3"/><line x1="15.5" y1="15.5" x2="20" y2="20"/>'),
  cards: S('<rect x="4" y="5" width="7" height="6" rx="1.5"/><rect x="13" y="5" width="7" height="6" rx="1.5"/><rect x="4" y="13" width="16" height="6" rx="1.5"/>'),
  chevron: S('<polyline points="6 9 12 15 18 9"/>'),
  copy: S('<rect x="8" y="8" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>'),
  fit: S('<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/><path d="M4 4l5 5M20 4l-5 5M4 20l5-5M20 20l-5-5"/>')
};
function setIcon(el, name, label) {
  if (!el || !UI_ICONS[name]) return;
  el.innerHTML = UI_ICONS[name];
  if (label) {
    el.setAttribute("aria-label", label);
    if (!el.getAttribute("title")) el.setAttribute("title", label);
  }
}

// src/frontend/js/strings.js
var pad2 = (n) => String(n).padStart(2, "0");
var UI = {
  highFragility: "High fragility",
  vol: "Vol",
  longLiq: "Long liq",
  shortLiq: "Short liq",
  colorsBlueOrange: "Colors: Blue/Orange",
  apiKey: "API key",
  search: "Search",
  sikaBrief: "Sika brief"
};
function panOffset(off, dx, barW) {
  const bw = Number(barW) > 0 ? Number(barW) : 1;
  return off - Number(dx || 0) / bw;
}
var MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function formatFullTime(ts, useUtc) {
  if (ts == null || !isFinite(ts)) return "—";
  const d = new Date(ts), M = MONTHS_SHORT[useUtc ? d.getUTCMonth() : d.getMonth()];
  const Y = useUtc ? d.getUTCFullYear() : d.getFullYear(), D = useUtc ? d.getUTCDate() : d.getDate();
  const h = useUtc ? d.getUTCHours() : d.getHours(), mi = useUtc ? d.getUTCMinutes() : d.getMinutes();
  return `${pad2(D)} ${M} ${Y} ${pad2(h)}:${pad2(mi)}`;
}
function formatAxisTick(ts, prevTs, tfMs, useUtc) {
  if (ts == null || !isFinite(ts)) return "";
  const d = new Date(ts), p = prevTs != null && isFinite(prevTs) ? new Date(prevTs) : null;
  const gY = (dt) => useUtc ? dt.getUTCFullYear() : dt.getFullYear();
  const gM = (dt) => useUtc ? dt.getUTCMonth() : dt.getMonth();
  const gD = (dt) => useUtc ? dt.getUTCDate() : dt.getDate();
  const gH = (dt) => useUtc ? dt.getUTCHours() : dt.getHours();
  const gMi = (dt) => useUtc ? dt.getUTCMinutes() : dt.getMinutes();
  const Y = gY(d), M = gM(d), D = gD(d), h = gH(d), mi = gMi(d);
  if (p) {
    if (Y !== gY(p)) return String(Y);
    if (M !== gM(p)) return MONTHS_SHORT[M];
    if (D !== gD(p)) return `${D} ${MONTHS_SHORT[M]}`;
  } else if (tfMs >= 864e5 || h === 0 && mi === 0) {
    return `${D} ${MONTHS_SHORT[M]}`;
  }
  return `${pad2(h)}:${pad2(mi)}`;
}
var _NF = /* @__PURE__ */ new Map();
function intlNum(v, digits = 2) {
  if (v == null || isNaN(v)) return "—";
  const d = Math.max(0, Math.min(8, Number(digits) || 0));
  let nf = _NF.get(d);
  if (!nf) {
    nf = new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: true });
    _NF.set(d, nf);
  }
  return nf.format(Number(v));
}
var fv = (v) => v == null || isNaN(v) ? "—" : Math.abs(v) >= 1e9 ? intlNum(v / 1e9, 2) + "B" : Math.abs(v) >= 1e6 ? intlNum(v / 1e6, 2) + "M" : Math.abs(v) >= 1e3 ? intlNum(v / 1e3, 2) + "K" : intlNum(v, 2);
function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[m]);
}
var ERROR_TEXT = {
  "bad key": "Invalid API key.",
  "bad admin key": "Invalid admin key.",
  "bad trade key": "Invalid trade key.",
  "bad origin": "Request origin is not allowed.",
  admin_key_not_configured: "Admin access is not configured.",
  trade_key_not_configured: "Trade control is not configured.",
  market_data_unavailable: "Market data is unavailable. Try again shortly.",
  market_data_failed: "Market data request failed. Try again shortly.",
  risk_intel_failed: "Risk Intelligence is unavailable right now.",
  fundamentals_unavailable: "Fundamentals data is unavailable right now.",
  fundamentals_failed: "Fundamentals data is unavailable right now.",
  unsupported_interval: "That timeframe is not supported.",
  unsupported_level: "That level is not supported.",
  unsupported_mode: "That feed mode is not supported.",
  unsupported_language_mode: "That language mode is not supported.",
  unsupported_period: "That period is not supported.",
  invalid_symbol: "That symbol is not valid.",
  invalid_request: "That request is not valid.",
  invalid_market_request: "That market request is not valid.",
  invalid_fundamentals_request: "That fundamentals request is not valid.",
  invalid_chat_request: "That chat request is not valid.",
  invalid_voice_request: "That voice request is not valid.",
  invalid_model_spec: "That model is not available.",
  query_required: "Enter a topic or coin first.",
  "rate limit exceeded": "Too many requests. Retry shortly.",
  daily_budget_exceeded: "Daily AI budget reached. Try again tomorrow.",
  llm_unavailable: "btc_lord is unavailable right now.",
  chat_failed: "btc_lord couldn't answer. Try again.",
  video_refresh_failed: "Video refresh failed. Try again shortly.",
  video_search_failed: "Video search failed. Try again shortly.",
  video_music_failed: "Music search failed. Try again shortly.",
  youtube_not_configured: "Media search is not configured on the server.",
  web_search_not_configured: "Web search is not configured on the server.",
  youtube_search_cap_reached: "Daily media search limit reached. Try again tomorrow.",
  youtube_search_failed: "Media search is temporarily unavailable.",
  web_search_failed: "Web search is temporarily unavailable.",
  provider_unavailable: "A data source is temporarily unavailable.",
  web_search_unavailable: "Web search is unavailable right now.",
  upstream_unavailable: "A data source is temporarily unavailable.",
  stt_unavailable: "Voice input is unavailable right now.",
  tts_unavailable: "Spoken replies are unavailable right now.",
  stt_failed: "Voice transcription failed. Try again.",
  tts_failed: "Spoken reply generation failed. Try again.",
  voice_rate_limited: "Voice requests are temporarily rate-limited.",
  tts_rate_limited: "Spoken replies are temporarily rate-limited.",
  empty_tts_text: "There is no text to speak.",
  empty_audio: "No audio was received.",
  empty_transcript: "No speech was detected.",
  audio_too_large: "That audio clip is too large.",
  position_not_open: "That position is not open.",
  one_level_at_a_time: "Promote one level at a time.",
  live_promotion_disabled: "Live promotion is disabled.",
  live_mode_not_enabled: "Live mode is not enabled.",
  symbol_not_in_scan: "That symbol is not in the current scan.",
  scan_failed: "Scan failed. Try again shortly.",
  cycle_failed: "Cycle failed. Try again shortly.",
  request_too_large: "The request is too large.",
  invalid_content_length: "Invalid request size.",
  invalid_json: "The request body is not valid JSON.",
  invalid_converse_request: "That voice request is not valid.",
  empty_request: "The request is empty.",
  text_prompt_too_long: "That message is too long.",
  judge_failed: "Evaluation failed. Try again shortly.",
  no_live_price: "A live price is unavailable for that position.",
  promotion_rate_limited: "Too many promotions. Retry later.",
  third_eye_failed: "Third Eye analysis failed. Try again shortly.",
  unknown_symbol: "That symbol is not recognised.",
  speech_config_unavailable: "Speech settings are unavailable right now.",
  speech_url_https_required: "Speech service URL must use HTTPS.",
  speech_url_invalid: "That speech service URL is not valid.",
  unsupported_audio_type: "That audio format is not supported.",
  not_found: "Not found.",
  ui_not_built: "The interface is not available.",
  VALIDATION_ERROR: "Invalid request.",
  ERROR: "Request failed."
};

// src/frontend/js/errors.js
function mapErrorCode(code, fallback) {
  const s = (code == null ? "" : String(code)).trim();
  if (s && Object.prototype.hasOwnProperty.call(ERROR_TEXT, s)) return ERROR_TEXT[s];
  return fallback || "Request failed. Try again.";
}
function errTextFromBody(j, status) {
  if (j && typeof j.message === "string" && j.message.trim()) return j.message.trim();
  const candidate = j && (j.code || j.detail || j.error || j.msg);
  return mapErrorCode(candidate, "Request failed" + (status ? " (HTTP " + status + ")" : "."));
}

// src/frontend/js/ta.js
var SikaDrawings = (() => {
  "use strict";
  const GROUPS = [
    { id: "cursor", icon: "crosshair", title: "Cursors", type: "tool", defaultTool: "crosshair", items: [
      { id: "crosshair", label: "Crosshair", sym: "┼", key: "Esc" },
      { id: "dot", label: "Dot", sym: "•" },
      { id: "arrowCursor", label: "Arrow", sym: "↖" },
      { id: "eraser", label: "Eraser", sym: "⌫" }
    ] },
    { id: "trend", icon: "trendline", title: "Trend & S/R", type: "tool", defaultTool: "trendline", items: [
      { id: "trendline", label: "Trend Line", sym: "╱", key: "Alt+T" },
      { id: "ray", label: "Ray", sym: "↗" },
      { id: "hline", label: "Horizontal Line", sym: "─", key: "Alt+H" },
      { id: "hray", label: "Horizontal Ray", sym: "→" },
      { id: "vline", label: "Vertical Line", sym: "│", key: "Alt+V" },
      { id: "channel", label: "Parallel Channel", sym: "⫽" }
    ] },
    { id: "fib", icon: "fib", title: "Fibonacci", type: "tool", defaultTool: "fibRetrace", items: [
      { id: "fibRetrace", label: "Fib Retrace (GP)", sym: "≡", key: "Alt+F" },
      { id: "fibExt", label: "Trend Fib Ext", sym: "⇶" },
      { id: "rangeEQ", label: "Range EQ 0.5", sym: "⊟" }
    ] },
    { id: "pattern", icon: "pattern", title: "Patterns", type: "tool", defaultTool: "xabcd", items: [
      { id: "xabcd", label: "XABCD Harmonic", sym: "⋈" },
      { id: "abcd", label: "ABCD Pattern", sym: "⚡" },
      { id: "hs", label: "Head & Shoulders", sym: "⏶" },
      { id: "elliott", label: "Elliott (1-5)", sym: "⑤" }
    ] },
    { id: "position", icon: "position", title: "Positions", type: "tool", defaultTool: "longPos", items: [
      { id: "longPos", label: "Long (R:R)", sym: "L", key: "Alt+L" },
      { id: "shortPos", label: "Short (R:R)", sym: "S", key: "Alt+S" },
      { id: "priceRange", label: "Price Range", sym: "↕" },
      { id: "datePriceRange", label: "Date+Price Range", sym: "⤢" }
    ] },
    { id: "forecast", icon: "forecast", title: "Zones & Payoff", type: "tool", defaultTool: "orderBlock", items: [
      { id: "orderBlock", label: "Order Block / S&D", sym: "▭" },
      { id: "fvg", label: "FVG (50% CE)", sym: "▤" },
      { id: "payoff", label: "Breakout / Payoff", sym: "⟋" },
      { id: "dateRange", label: "Date Range", sym: "↔" }
    ] },
    { id: "brush", icon: "brush", title: "Brush & Shapes", type: "tool", defaultTool: "brush", items: [
      { id: "brush", label: "Brush", sym: "✎" },
      { id: "highlighter", label: "Highlighter", sym: "🖍" },
      { id: "path", label: "Wave Path", sym: "〰" },
      { id: "arrow", label: "Arrow", sym: "➜" },
      { id: "rect", label: "Rectangle", sym: "□", key: "Alt+R" },
      { id: "circle", label: "Circle", sym: "○" }
    ] },
    { id: "text", icon: "text", title: "Annotations", type: "tool", defaultTool: "text", items: [
      { id: "text", label: "Text Label", sym: "T" },
      { id: "callout", label: "Callout", sym: "💬" },
      { id: "priceNote", label: "Price Note", sym: "🏷" }
    ] },
    { id: "palette", icon: "palette", title: "Color Palette", type: "palette" },
    { id: "markers", icon: "icons", title: "Crypto Markers", type: "emoji", defaultTool: "marker", emojis: [
      { sym: "▲", label: "BOS" },
      { sym: "▼", label: "CHoCH" },
      { sym: "💧", label: "Sweep" },
      { sym: "🐋", label: "Whale" },
      { sym: "🎯", label: "TP" },
      { sym: "🛑", label: "SL" },
      { sym: "🚀", label: "Break" },
      { sym: "⚠️", label: "Risk" },
      { sym: "🔥", label: "Vol" }
    ] },
    { divider: true },
    { id: "smart", icon: "smart", title: "Auto TA (BSL/SSL, GP, FVGs)", type: "action", items: [
      { id: "smartToggle", label: "Toggle Auto-Mark View", sym: "✦" },
      { id: "smartRescan", label: "Re-Scan View", sym: "↻" },
      { id: "smartClear", label: "Clear Auto Only", sym: "×" }
    ] },
    { id: "measure", icon: "measure", title: "Measure (Alt+M)", type: "tool", defaultTool: "measure" },
    { id: "zoom", icon: "zoom", title: "Zoom Box", type: "tool", defaultTool: "zoom", items: [
      { id: "zoom", label: "Box Zoom", sym: "⊕" },
      { id: "zoomReset", label: "Reset View", sym: "↺", key: "Alt+0" }
    ] },
    { divider: true },
    { id: "magnet", icon: "magnet", title: "Magnet", type: "toggle" },
    { id: "stay", icon: "stay", title: "Stay in Mode", type: "toggle" },
    { id: "lockAll", icon: "unlocked", title: "Lock All", type: "toggle" },
    { id: "hideAll", icon: "eyeOpen", title: "Hide All", type: "toggle" },
    { divider: true },
    { id: "trash", icon: "trash", title: "Manage / Clear", type: "action", items: [
      { id: "bookOpen", label: "Booking Codes (Share/Load)", sym: "🔗", key: "Alt+B" },
      { id: "delSelected", label: "Delete Selected", sym: "⌫", key: "Del", danger: true },
      { id: "delAuto", label: "Clear Auto Marks", sym: "✦", danger: true },
      { id: "delAll", label: "Clear All", sym: "🗑", danger: true }
    ] }
  ];
  const TOOL_PTS = {
    trendline: 2,
    ray: 2,
    hline: 1,
    hray: 1,
    vline: 1,
    channel: 3,
    fibRetrace: 2,
    fibExt: 3,
    rangeEQ: 2,
    xabcd: 5,
    abcd: 4,
    hs: 7,
    elliott: 5,
    longPos: 1,
    shortPos: 1,
    priceRange: 2,
    datePriceRange: 2,
    payoff: 2,
    orderBlock: 2,
    fvg: 2,
    dateRange: 2,
    arrow: 2,
    rect: 2,
    circle: 2,
    text: 1,
    callout: 1,
    priceNote: 1,
    marker: 1
  };
  const BOX4 = /* @__PURE__ */ new Set(["rect", "orderBlock", "fvg", "rangeEQ", "priceRange", "datePriceRange"]);
  const EXTENDABLE = /* @__PURE__ */ new Set(["trendline", "channel", "fibRetrace", "fibExt", "orderBlock", "fvg", "rect"]);
  const PALETTE_DARK = ["#5b9bff", "#22c7dd", "#2fbb88", "#e8585f", "#f0b54a", "#b0a4f5", "#e2e8f0"];
  const PALETTE_LIGHT = ["#2563eb", "#0891b2", "#059669", "#dc2626", "#d97706", "#7c3aed", "#0f172a"];
  const TEXT_TYPES = /* @__PURE__ */ new Set(["text", "callout", "priceNote"]);
  const TYPE_COLORS = { orderBlock: "#b0a4f5", fvg: "#22c7dd", payoff: "#2fbb88", highlighter: "#f0b54a", rangeEQ: "#d3d6dd", hline: "#f0b54a", hray: "#22c7dd", vline: "#868c9b", fibRetrace: "#5b9bff", fibExt: "#b0a4f5", xabcd: "#22c7dd", abcd: "#22c7dd", hs: "#f0b54a", elliott: "#22c7dd" };
  const LBLS = { trendline: "Trend", ray: "Ray", hline: "HLine", hray: "HRay", vline: "VLine", channel: "Channel", fibRetrace: "Fib", fibExt: "FibExt", rangeEQ: "EQ", xabcd: "XABCD", abcd: "ABCD", hs: "H&S", elliott: "Elliott", longPos: "Long", shortPos: "Short", priceRange: "PxRng", datePriceRange: "DtPx", payoff: "Payoff", orderBlock: "OB", fvg: "FVG", dateRange: "DtRng", brush: "Brush", highlighter: "HiLite", path: "Path", arrow: "Arrow", rect: "Rect", circle: "Circle", text: "Text", callout: "Callout", priceNote: "Pin", marker: "Marker" };
  let host, railEl, flyoutEl, styleBar, swatchRow, inlineInput, hintEl, countBadge, bkModal;
  let openGid = null, drag = null, lastG = null, lastGenerated = null, pendingBk = null, urlChecked = false;
  const st = {
    tool: "crosshair",
    activeMarker: { sym: "▲", label: "BOS" },
    groupChoice: {},
    magnet: 0,
    stayInMode: false,
    lockAll: false,
    hideAll: false,
    drawings: [],
    selectedId: null,
    hoveredId: null,
    draft: null,
    measure: null,
    zoomBox: null,
    undoStack: [],
    redoStack: [],
    userColor: null,
    defaultColor: "#22c7dd",
    defaultWidth: 1.6,
    fontSize: 14,
    lastForkCode: "",
    activeSym: "BTCUSDT",
    activeTf: "1m"
  };
  GROUPS.forEach((g) => {
    if (g.defaultTool) st.groupChoice[g.id] = g.defaultTool;
  });
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const isCursor = (t) => t === "crosshair" || t === "dot" || t === "arrowCursor";
  const say = (m) => host?.toast?.(m);
  const sKey = () => `sika_ta_v2_${st.activeSym}`;
  const fmtP = (p) => host ? host.formatPrice(p) : Number(p).toFixed(2);
  const fmtDelta = (a, b) => `${b - a >= 0 ? "+" : ""}${fmtP(b - a)} (${a ? ((b - a) / a * 100 >= 0 ? "+" : "") + ((b - a) / a * 100).toFixed(2) : "0"}%)`;
  const fmtDate = (t) => {
    const d = new Date(t), p = (n) => String(n).padStart(2, "0");
    return `${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  const fmtDur = (a, b) => {
    const m = Math.max(0, Math.round(Math.abs(b - a) / 6e4)), d = m / 1440 | 0, h = m % 1440 / 60 | 0;
    return d > 0 ? `${d}d ${h}h` : h > 0 ? `${h}h ${m % 60}m` : `${m}m`;
  };
  const hexA = (hx, a) => hx?.[0] === "#" && hx.length >= 7 ? `rgba(${parseInt(hx.slice(1, 3), 16)},${parseInt(hx.slice(3, 5), 16)},${parseInt(hx.slice(5, 7), 16)},${a})` : `rgba(34,199,221,${a})`;
  const isLightTheme = () => (document.documentElement.getAttribute("data-theme") || document.documentElement.dataset.theme) === "light";
  const themePalette = () => isLightTheme() ? PALETTE_LIGHT : PALETTE_DARK;
  const inkDefault = () => isLightTheme() ? "#0f172a" : "#e2e8f0";
  function isNearWhite(hex) {
    const m = /^#([0-9a-f]{6})$/i.exec(String(hex || "").trim());
    if (!m) return false;
    const n = parseInt(m[1], 16);
    const r = n >> 16 & 255, g = n >> 8 & 255, b = n & 255;
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 190;
  }
  function colorFor(type) {
    if (st.userColor) return st.userColor;
    if (TEXT_TYPES.has(type)) return inkDefault();
    return TYPE_COLORS[type] || (isLightTheme() ? "#2563eb" : "#22c7dd");
  }
  const getApiKey = () => {
    try {
      return sessionStorage.getItem(["sika_x7", "api", "key"].join("_")) || "";
    } catch {
      return "";
    }
  };
  async function taFetch(path, opts = {}) {
    const headers = new Headers(opts.headers || {});
    const k = getApiKey();
    if (k) headers.set("X-API-Key", k);
    const res = await fetch(path, { ...opts, headers, cache: "no-store" });
    if (res.status === 401) say("API key required — set it in Key");
    return res;
  }
  function syncTabControls() {
    if (countBadge) countBadge.textContent = String(st.drawings.length);
    const mag = document.getElementById("taBtnMag");
    if (mag) {
      mag.textContent = `Mag: ${["Off", "Weak", "OHLC"][st.magnet]}`;
      mag.classList.toggle("on", st.magnet > 0);
    }
    document.getElementById("taBtnSmart")?.classList.toggle("on", st.drawings.some((d) => d.auto));
    document.getElementById("taBtnStay")?.classList.toggle("on", st.stayInMode);
    document.getElementById("taBtnLock")?.classList.toggle("on", st.lockAll);
    document.getElementById("taBtnHide")?.classList.toggle("on", st.hideAll);
  }
  function saveLocal() {
    try {
      localStorage.setItem(sKey(), JSON.stringify(st.drawings));
    } catch {
    }
    syncTabControls();
  }
  function loadLocal() {
    try {
      const a = JSON.parse(localStorage.getItem(sKey()) || "[]");
      st.drawings = Array.isArray(a) ? a.filter((d) => d?.type && d.points?.length) : [];
    } catch {
      st.drawings = [];
    }
    st.selectedId = null;
    st.draft = null;
    st.undoStack = [];
    st.redoStack = [];
    syncTabControls();
  }
  function pushHist() {
    st.undoStack.push(JSON.stringify(st.drawings));
    if (st.undoStack.length > 60) st.undoStack.shift();
    st.redoStack = [];
  }
  function undo() {
    if (!st.undoStack.length) return say("Nothing to undo");
    st.redoStack.push(JSON.stringify(st.drawings));
    st.drawings = JSON.parse(st.undoStack.pop());
    st.selectedId = null;
    saveLocal();
    updateStyleBar();
    host.requestPaint(true);
    say("Undo");
  }
  function redo() {
    if (!st.redoStack.length) return say("Nothing to redo");
    st.undoStack.push(JSON.stringify(st.drawings));
    st.drawings = JSON.parse(st.redoStack.pop());
    st.selectedId = null;
    saveLocal();
    updateStyleBar();
    host.requestPaint(true);
    say("Redo");
  }
  function getCtx() {
    const bars = host?.getBars();
    return bars?.length ? { bars, tfMs: Math.max(1e3, host.getTfSec() * 1e3), bounds: host.getBounds(), g: host.getLayout() } : null;
  }
  function tToIdx(t, bars, tfMs) {
    const n = bars.length;
    if (t <= bars[0].t) return (t - bars[0].t) / tfMs;
    if (t >= bars[n - 1].t) return n - 1 + (t - bars[n - 1].t) / tfMs;
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) {
      const m = lo + hi >> 1;
      if (bars[m].t <= t) lo = m;
      else hi = m;
    }
    return lo + (t - bars[lo].t) / Math.max(1, bars[hi].t - bars[lo].t);
  }
  function idxToT(fi, bars, tfMs) {
    const n = bars.length;
    if (fi <= 0) return bars[0].t + fi * tfMs;
    if (fi >= n - 1) return bars[n - 1].t + (fi - (n - 1)) * tfMs;
    const lo = Math.floor(fi);
    return bars[lo].t + (bars[lo + 1].t - bars[lo].t) * (fi - lo);
  }
  const ptToXY = (pt, cd) => ({ x: host.idxToX(tToIdx(pt.t, cd.bars, cd.tfMs), cd.g), y: host.priceToY(pt.p, cd.g, cd.bounds), t: pt.t, p: pt.p });
  function xyToPt(x, y, cd, noMag = false) {
    const fi = host.xToIdx(x, cd.g), rt = idxToT(fi, cd.bars, cd.tfMs), rp = Math.max(1e-10, host.yToPrice(y, cd.g, cd.bounds));
    if (noMag || st.magnet === 0) return { t: Math.round(rt), p: rp };
    const c = cd.bars[clamp(Math.round(fi), 0, cd.bars.length - 1)];
    let bp = rp, bd = Infinity;
    for (const v of [c.o, c.h, c.l, c.c]) {
      const d = Math.abs(host.priceToY(v, cd.g, cd.bounds) - y);
      if (d < bd) {
        bd = d;
        bp = v;
      }
    }
    return st.magnet === 2 || bd <= 22 ? { t: c.t, p: bp } : { t: Math.round(rt), p: rp };
  }
  function clipLine(x0, y0, dx, dy, t0, t1, L, T, R, B) {
    for (const [p, q] of [[-dx, x0 - L], [dx, R - x0], [-dy, y0 - T], [dy, B - y0]]) {
      if (Math.abs(p) < 1e-9) {
        if (q < 0) return null;
      } else {
        const r = q / p;
        if (p < 0) {
          if (r > t1) return null;
          if (r > t0) t0 = r;
        } else {
          if (r < t0) return null;
          if (r < t1) t1 = r;
        }
      }
    }
    return [x0 + t0 * dx, y0 + t0 * dy, x0 + t1 * dx, y0 + t1 * dy];
  }
  function chanOffP(pts) {
    if (pts.length < 3 || Math.abs(pts[1].t - pts[0].t) < 1) return 0;
    const f = clamp((pts[2].t - pts[0].t) / (pts[1].t - pts[0].t), -2, 3);
    return pts[2].p - (pts[0].p + (pts[1].p - pts[0].p) * f);
  }
  const distSeg = (px, py, x1, y1, x2, y2) => {
    const dx = x2 - x1, dy = y2 - y1, l = dx * dx + dy * dy, t = l ? clamp(((px - x1) * dx + (py - y1) * dy) / l, 0, 1) : 0;
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  };
  const rrPath = (ctx, x, y, w, h, r) => {
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, h, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
    else ctx.rect(x, y, w, h);
  };
  function pill(ctx, txt, x, y, bg, fg, bd, font = "600 11px Inter,sans-serif", al = "left") {
    ctx.save();
    ctx.font = font;
    const tw = ctx.measureText(txt).width;
    const fm = /^(?:\d{3}\s+)?(\d+(?:\.\d+)?)px/.exec(font);
    const h = Math.max(17, Math.round((fm ? parseFloat(fm[1]) : 10) + 7));
    const bx = Math.round(al === "center" ? x - (tw + 12) / 2 : al === "right" ? x - tw - 12 : x), by = Math.round(y - h / 2);
    ctx.fillStyle = bg;
    rrPath(ctx, bx, by, tw + 12, h, 4);
    ctx.fill();
    if (bd) {
      ctx.strokeStyle = bd;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.fillStyle = fg;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(txt, bx + 6, by + h / 2 + 0.5);
    ctx.restore();
  }
  function arrowHd(ctx, x1, y1, x2, y2, col, sz = 9) {
    const a = Math.atan2(y2 - y1, x2 - x1);
    ctx.save();
    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - sz * Math.cos(a - 0.42), y2 - sz * Math.sin(a - 0.42));
    ctx.lineTo(x2 - sz * Math.cos(a + 0.42), y2 - sz * Math.sin(a + 0.42));
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }
  const fontSizeOf = (d) => {
    const fs = Number(d && d.fontSize);
    return Number.isFinite(fs) && fs >= 8 ? clamp(fs, 8, 96) : 14;
  };
  function mkDrawing(type, pts, ex = {}) {
    const d = { id: "d_" + Math.random().toString(36).slice(2, 10), type, points: pts.map((p) => ({ t: Math.round(p.t), p: Number(p.p) })), color: ex.color || colorFor(type), lineWidth: ex.lineWidth || (type === "highlighter" ? 14 : st.defaultWidth), lineStyle: ex.lineStyle || "solid", extend: ex.extend || "none", locked: false, auto: !!ex.auto, text: ex.text || "", label: ex.label || "", sym: ex.sym || "" };
    if (TEXT_TYPES.has(type)) d.fontSize = clamp(Number(ex.fontSize ?? st.fontSize) || 14, 8, 96);
    return d;
  }
  function getHandles(d, cd) {
    const p = d.points;
    if (!p.length || d.type === "brush" || d.type === "highlighter" || d.type === "hline") return [];
    if (BOX4.has(d.type) && p.length >= 2) {
      const t0 = Math.min(p[0].t, p[1].t), t1 = Math.max(p[0].t, p[1].t), lo = Math.min(p[0].p, p[1].p), hi = Math.max(p[0].p, p[1].p);
      return [{ idx: 0, ...ptToXY({ t: t0, p: hi }, cd) }, { idx: 1, ...ptToXY({ t: t1, p: hi }, cd) }, { idx: 2, ...ptToXY({ t: t1, p: lo }, cd) }, { idx: 3, ...ptToXY({ t: t0, p: lo }, cd) }];
    }
    if (d.type === "channel" && p.length >= 3) {
      const off = chanOffP(p);
      return [{ idx: 0, ...ptToXY(p[0], cd) }, { idx: 1, ...ptToXY(p[1], cd) }, { idx: 2, ...ptToXY({ t: (p[0].t + p[1].t) / 2, p: (p[0].p + p[1].p) / 2 + off }, cd) }];
    }
    if ((d.type === "longPos" || d.type === "shortPos") && p.length >= 3) return [{ idx: 0, ...ptToXY(p[0], cd) }, { idx: 1, ...ptToXY(p[1], cd) }, { idx: 2, ...ptToXY(p[2], cd) }, { idx: 3, ...ptToXY({ t: p[1].t, p: p[0].p }, cd) }];
    if (TEXT_TYPES.has(d.type) && p.length) {
      const anchor = ptToXY(p[0], cd), fs = fontSizeOf(d);
      const txt = d.type === "priceNote" ? `${fmtP(p[0].p)}${d.text ? " · " + d.text : ""}` : d.text || (d.type === "callout" ? "Callout" : "Note");
      const tw = Math.max(18, txt.length * fs * 0.56);
      return [{ idx: 0, ...anchor }, { idx: 4, x: anchor.x + tw + 12, y: anchor.y - fs / 2, fontHandle: true }];
    }
    return p.map((pt, idx) => ({ idx, ...ptToXY(pt, cd) }));
  }
  function renderOne(ctx, d, cd, isSel, isHov, axisTags) {
    if (isLightTheme() && TEXT_TYPES.has(d.type) && isNearWhite(d.color)) d = { ...d, color: inkDefault() };
    const g = cd.g, pts = d.points.map((p) => ptToXY(p, cd));
    if (!pts.length) return;
    const extR = d.extend === "right" || d.extend === "both", extL = d.extend === "both";
    ctx.save();
    ctx.strokeStyle = d.color;
    ctx.fillStyle = d.color;
    ctx.lineWidth = d.lineWidth || 1.6;
    ctx.setLineDash(d.lineStyle === "dashed" ? [6, 4] : d.lineStyle === "dotted" ? [2, 3] : []);
    switch (d.type) {
      case "trendline":
      case "ray": {
        if (pts.length < 2) break;
        const s = clipLine(pts[0].x, pts[0].y, pts[1].x - pts[0].x, pts[1].y - pts[0].y, extL ? -1e5 : 0, d.type === "ray" || extR ? 1e5 : 1, g.L, g.T, g.pr, g.pB);
        if (s) {
          ctx.beginPath();
          ctx.moveTo(s[0], s[1]);
          ctx.lineTo(s[2], s[3]);
          ctx.stroke();
        }
        break;
      }
      case "hline":
        if (pts[0].y < g.T - 2 || pts[0].y > g.pB + 2) break;
        ctx.beginPath();
        ctx.moveTo(g.L, pts[0].y);
        ctx.lineTo(g.pr, pts[0].y);
        ctx.stroke();
        ctx.setLineDash([]);
        if (d.label) pill(ctx, d.label, g.L + 8, pts[0].y - 10, hexA(d.color, 0.22), "#f4f5f8", hexA(d.color, 0.55));
        axisTags.push({ y: pts[0].y, text: fmtP(pts[0].p), color: d.color });
        break;
      case "hray":
        if (pts[0].y < g.T - 2 || pts[0].y > g.pB + 2) break;
        ctx.beginPath();
        ctx.moveTo(clamp(pts[0].x, g.L, g.pr), pts[0].y);
        ctx.lineTo(g.pr, pts[0].y);
        ctx.stroke();
        ctx.setLineDash([]);
        if (d.label) pill(ctx, `${d.label} · ${fmtP(pts[0].p)}`, clamp(pts[0].x + 6, g.L + 8, g.pr - 145), pts[0].y - 10, "rgba(14,16,19,.88)", "#f4f5f8", hexA(d.color, 0.6), "600 11px Inter,sans-serif");
        else axisTags.push({ y: pts[0].y, text: fmtP(pts[0].p), color: d.color });
        break;
      case "vline":
        ctx.beginPath();
        ctx.moveTo(pts[0].x, g.T);
        ctx.lineTo(pts[0].x, g.pB);
        ctx.stroke();
        pill(ctx, fmtDate(pts[0].t), clamp(pts[0].x + 4, g.L + 4, g.pr - 92), g.T + 14, hexA(d.color, 0.28), "#f4f5f8", d.color);
        break;
      case "channel": {
        if (pts.length < 2) break;
        const p0 = pts[0], p1 = pts[1], dx = p1.x - p0.x, dy = p1.y - p0.y, t0 = extL ? -1e5 : 0, t1 = extR ? 1e5 : 1;
        if (pts.length < 3) {
          const s = clipLine(p0.x, p0.y, dx, dy, t0, t1, g.L, g.T, g.pr, g.pB);
          if (s) {
            ctx.beginPath();
            ctx.moveTo(s[0], s[1]);
            ctx.lineTo(s[2], s[3]);
            ctx.stroke();
          }
          break;
        }
        let q0, q1;
        if (Math.abs(d.points[1].t - d.points[0].t) < 1 || Math.abs(dx) < 6) {
          const ox = pts[2].x - p0.x;
          q0 = { x: p0.x + ox, y: p0.y };
          q1 = { x: p1.x + ox, y: p1.y };
        } else {
          const off = chanOffP(d.points);
          q0 = ptToXY({ t: d.points[0].t, p: d.points[0].p + off }, cd);
          q1 = ptToXY({ t: d.points[1].t, p: d.points[1].p + off }, cd);
        }
        const sA = clipLine(p0.x, p0.y, dx, dy, t0, t1, g.L, g.T, g.pr, g.pB), sB = clipLine(q0.x, q0.y, q1.x - q0.x, q1.y - q0.y, t0, t1, g.L, g.T, g.pr, g.pB);
        const sM = clipLine((p0.x + q0.x) / 2, (p0.y + q0.y) / 2, dx, dy, t0, t1, g.L, g.T, g.pr, g.pB);
        if (sA && sB) {
          ctx.fillStyle = hexA(d.color, 0.11);
          ctx.beginPath();
          ctx.moveTo(sA[0], sA[1]);
          ctx.lineTo(sA[2], sA[3]);
          ctx.lineTo(sB[2], sB[3]);
          ctx.lineTo(sB[0], sB[1]);
          ctx.closePath();
          ctx.fill();
        }
        if (sA) {
          ctx.beginPath();
          ctx.moveTo(sA[0], sA[1]);
          ctx.lineTo(sA[2], sA[3]);
          ctx.stroke();
        }
        if (sB) {
          ctx.beginPath();
          ctx.moveTo(sB[0], sB[1]);
          ctx.lineTo(sB[2], sB[3]);
          ctx.stroke();
        }
        if (sM) {
          ctx.save();
          ctx.setLineDash([4, 4]);
          ctx.strokeStyle = hexA(d.color, 0.65);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(sM[0], sM[1]);
          ctx.lineTo(sM[2], sM[3]);
          ctx.stroke();
          ctx.restore();
        }
        break;
      }
      case "fibRetrace": {
        if (pts.length < 2) break;
        const x1 = Math.min(pts[0].x, pts[1].x), x2 = extR ? g.pr : Math.max(x1 + 72, Math.max(pts[0].x, pts[1].x)), pA = pts[0].p, pB = pts[1].p;
        const y618 = host.priceToY(pB + (pA - pB) * 0.618, g, cd.bounds), y65 = host.priceToY(pB + (pA - pB) * 0.65, g, cd.bounds);
        ctx.fillStyle = "rgba(240,181,74,0.16)";
        ctx.fillRect(x1, Math.min(y618, y65), x2 - x1, Math.abs(y65 - y618));
        ctx.save();
        ctx.strokeStyle = "rgba(148,163,184,0.45)";
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        ctx.lineTo(pts[1].x, pts[1].y);
        ctx.stroke();
        ctx.restore();
        ctx.setLineDash([]);
        ctx.font = "600 11px ui-monospace,monospace";
        ctx.textAlign = "left";
        ctx.textBaseline = "bottom";
        for (const [r, c] of [[0, "#868c9b"], [0.236, "#e8585f"], [0.382, "#f0b54a"], [0.5, "#2fbb88"], [0.618, "#f0b54a"], [0.65, "#f0b54a"], [0.786, "#22c7dd"], [1, "#868c9b"], [1.618, "#b0a4f5"]]) {
          const lp = pB + (pA - pB) * r, ly = host.priceToY(lp, g, cd.bounds);
          if (ly < g.T - 8 || ly > g.pB + 8) continue;
          ctx.strokeStyle = c;
          ctx.lineWidth = r === 0.5 || r === 0.618 ? 1.5 : 1;
          ctx.beginPath();
          ctx.moveTo(x1, ly);
          ctx.lineTo(x2, ly);
          ctx.stroke();
          ctx.fillStyle = c;
          ctx.fillText(r === 0.618 ? `0.618 GP (${fmtP(lp)})` : `${r} (${fmtP(lp)})`, Math.max(g.L + 4, x1 + 4), ly - 2);
        }
        break;
      }
      case "fibExt": {
        if (pts.length < 2) break;
        ctx.save();
        ctx.strokeStyle = hexA(d.color, 0.55);
        ctx.setLineDash([4, 4]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        pts.slice(1).forEach((p) => ctx.lineTo(p.x, p.y));
        ctx.stroke();
        ctx.restore();
        if (pts.length >= 3) {
          const ab = pts[1].p - pts[0].p, x1 = pts[2].x, x2 = extR ? g.pr : Math.min(g.pr, x1 + Math.max(115, Math.abs(pts[1].x - pts[0].x)));
          ctx.setLineDash([]);
          ctx.font = "600 11px ui-monospace,monospace";
          ctx.textAlign = "left";
          ctx.textBaseline = "bottom";
          for (const r of [0, 0.618, 1, 1.272, 1.618, 2.618]) {
            const lp = pts[2].p + ab * r, ly = host.priceToY(lp, g, cd.bounds);
            if (ly < g.T - 8 || ly > g.pB + 8) continue;
            ctx.strokeStyle = r === 1.618 ? "#b0a4f5" : d.color;
            ctx.lineWidth = r === 1 || r === 1.618 ? 1.5 : 1;
            ctx.beginPath();
            ctx.moveTo(x1, ly);
            ctx.lineTo(x2, ly);
            ctx.stroke();
            ctx.fillStyle = "#e2e8f0";
            ctx.fillText(`${r} (${fmtP(lp)})`, x1 + 4, ly - 2);
          }
        }
        break;
      }
      case "rangeEQ":
      case "orderBlock":
      case "fvg":
      case "rect": {
        if (pts.length < 2) break;
        const x1 = Math.min(pts[0].x, pts[1].x), x2 = extR ? g.pr : Math.max(pts[0].x, pts[1].x), y = Math.min(pts[0].y, pts[1].y), w = Math.max(2, x2 - x1), h = Math.max(2, Math.abs(pts[1].y - pts[0].y));
        ctx.fillStyle = hexA(d.color, d.type === "orderBlock" ? 0.18 : d.type === "fvg" ? 0.16 : 0.11);
        ctx.fillRect(x1, y, w, h);
        ctx.strokeRect(x1, y, w, h);
        if (d.type !== "rect") {
          ctx.save();
          ctx.setLineDash([4, 4]);
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(x1, y + h / 2);
          ctx.lineTo(x1 + w, y + h / 2);
          ctx.stroke();
          ctx.restore();
          const lb = d.label || (d.type === "fvg" ? "FVG · 50% CE" : d.type === "orderBlock" ? "OB / S&D" : "EQ 0.5");
          pill(ctx, lb, w >= 65 ? x1 + 5 : x1, w >= 65 && h >= 18 ? d.type === "rangeEQ" ? y + h / 2 - 10 : y + 10 : y - 10, "rgba(14,16,19,.78)", d.color, null, "700 11px Inter,sans-serif");
        }
        break;
      }
      case "circle":
        if (pts.length < 2) break;
        ctx.fillStyle = hexA(d.color, 0.12);
        ctx.beginPath();
        ctx.arc(pts[0].x, pts[0].y, Math.max(4, Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y)), 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        break;
      case "xabcd":
      case "abcd":
      case "hs":
      case "elliott": {
        const lbs = d.type === "xabcd" ? ["X", "A", "B", "C", "D"] : d.type === "abcd" ? ["A", "B", "C", "D"] : d.type === "hs" ? ["LS", "N1", "H", "N2", "RS", "BRK", "TGT"] : ["1", "2", "3", "4", "5"];
        if (d.type === "xabcd" && pts.length >= 3) {
          ctx.fillStyle = hexA(d.color, 0.1);
          ctx.beginPath();
          ctx.moveTo(pts[0].x, pts[0].y);
          ctx.lineTo(pts[1].x, pts[1].y);
          ctx.lineTo(pts[2].x, pts[2].y);
          ctx.closePath();
          ctx.fill();
          if (pts.length >= 5) {
            ctx.beginPath();
            ctx.moveTo(pts[2].x, pts[2].y);
            ctx.lineTo(pts[3].x, pts[3].y);
            ctx.lineTo(pts[4].x, pts[4].y);
            ctx.closePath();
            ctx.fill();
          }
        }
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        pts.slice(1).forEach((p) => ctx.lineTo(p.x, p.y));
        ctx.stroke();
        if (d.type === "xabcd" || d.type === "abcd") {
          const rat = (a, b, r) => {
            const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
            pill(ctx, r.toFixed(3), (a.x + b.x) / 2 - (b.y - a.y) / len * 16, (a.y + b.y) / 2 + (b.x - a.x) / len * 16, "rgba(14,16,19,.86)", "#f1f3f7", hexA(d.color, 0.45), "600 11px ui-monospace,monospace", "center");
          };
          const o = d.type === "xabcd" ? 0 : -1;
          if (o === 0 && pts.length >= 3) rat(pts[0], pts[2], Math.abs(pts[2].p - pts[1].p) / (Math.abs(pts[1].p - pts[0].p) || 1e-9));
          if (pts.length >= 4 + o) rat(pts[1 + o], pts[3 + o], Math.abs(pts[3 + o].p - pts[2 + o].p) / (Math.abs(pts[2 + o].p - pts[1 + o].p) || 1e-9));
          if (pts.length >= 5 + o) rat(pts[2 + o], pts[4 + o], Math.abs(pts[4 + o].p - pts[3 + o].p) / (Math.abs(pts[3 + o].p - pts[2 + o].p) || 1e-9));
        }
        pts.forEach((p, i) => {
          ctx.setLineDash([]);
          ctx.beginPath();
          ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2);
          ctx.fillStyle = d.color;
          ctx.fill();
          pill(ctx, lbs[i] || String(i + 1), p.x, p.y - 16, "#14171c", "#f1f3f7", d.color, "700 11px Inter,sans-serif", "center");
        });
        break;
      }
      case "longPos":
      case "shortPos": {
        if (pts.length < 3) break;
        const isL = d.type === "longPos", x1 = pts[0].x, x2 = Math.max(x1 + 24, pts[1].x), w = x2 - x1, yE = pts[0].y, yTP = pts[1].y, ySL = pts[2].y;
        ctx.fillStyle = "rgba(47,187,136,.21)";
        ctx.fillRect(x1, Math.min(yE, yTP), w, Math.abs(yTP - yE));
        ctx.strokeStyle = "rgba(47,187,136,.72)";
        ctx.lineWidth = 1;
        ctx.strokeRect(x1, Math.min(yE, yTP), w, Math.abs(yTP - yE));
        ctx.fillStyle = "rgba(232,88,95,.21)";
        ctx.fillRect(x1, Math.min(yE, ySL), w, Math.abs(ySL - yE));
        ctx.strokeStyle = "rgba(232,88,95,.72)";
        ctx.strokeRect(x1, Math.min(yE, ySL), w, Math.abs(ySL - yE));
        ctx.strokeStyle = "#f1f3f7";
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.moveTo(x1, yE);
        ctx.lineTo(x2, yE);
        ctx.stroke();
        const rw = Math.abs(pts[1].p - pts[0].p), rk = Math.abs(pts[0].p - pts[2].p) || 1e-9;
        pill(ctx, `${isL ? "LONG" : "SHORT"} · R:R ${(rw / rk).toFixed(2)}`, x1 + 6, yE, "rgba(14,16,19,.9)", "#f4f5f8", "#64748b", "700 11px Inter,sans-serif");
        if (Math.abs(yTP - yE) >= 22) pill(ctx, `TP ${fmtP(pts[1].p)} (+${(rw / pts[0].p * 100).toFixed(2)}%)`, x1 + 6, (yE + yTP) / 2, "rgba(47,187,136,.28)", "#a7f3d0", null, "600 11px ui-monospace,monospace");
        if (Math.abs(ySL - yE) >= 22) pill(ctx, `SL ${fmtP(pts[2].p)} (-${(rk / pts[0].p * 100).toFixed(2)}%)`, x1 + 6, (yE + ySL) / 2, "rgba(232,88,95,.28)", "#fecdd3", null, "600 11px ui-monospace,monospace");
        break;
      }
      case "priceRange":
      case "datePriceRange":
      case "dateRange": {
        if (pts.length < 2) break;
        const x1 = Math.min(pts[0].x, pts[1].x), x2 = Math.max(pts[0].x, pts[1].x), y1 = d.type === "dateRange" ? g.T + 14 : Math.min(pts[0].y, pts[1].y), y2 = d.type === "dateRange" ? g.pB - 14 : Math.max(pts[0].y, pts[1].y);
        const up = pts[1].p >= pts[0].p, col = d.type === "dateRange" ? "#5b9bff" : up ? "#2fbb88" : "#e8585f";
        ctx.fillStyle = hexA(col, 0.13);
        ctx.fillRect(x1, y1, Math.max(24, x2 - x1), y2 - y1);
        ctx.strokeStyle = col;
        ctx.strokeRect(x1, y1, Math.max(24, x2 - x1), y2 - y1);
        const bs = Math.round(Math.abs(tToIdx(pts[1].t, cd.bars, cd.tfMs) - tToIdx(pts[0].t, cd.bars, cd.tfMs)));
        pill(ctx, d.type === "priceRange" ? fmtDelta(pts[0].p, pts[1].p) : d.type === "dateRange" ? `${bs} bars · ${fmtDur(pts[0].t, pts[1].t)}` : `${fmtDelta(pts[0].p, pts[1].p)} | ${bs}b (${fmtDur(pts[0].t, pts[1].t)})`, x1 + 4, up ? y1 - 12 : y2 + 12, "rgba(14,16,19,.9)", "#f4f5f8", col, "600 11px ui-monospace,monospace");
        break;
      }
      case "payoff": {
        if (pts.length < 2) break;
        const beY = pts[0].y, up = pts[1].p >= pts[0].p, col = up ? "#2fbb88" : "#e8585f";
        ctx.save();
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = "#868c9b";
        ctx.beginPath();
        ctx.moveTo(pts[0].x - 28, beY);
        ctx.lineTo(pts[1].x, beY);
        ctx.stroke();
        ctx.restore();
        ctx.strokeStyle = col;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(pts[0].x - 28, beY + (up ? 16 : -16));
        ctx.lineTo(pts[0].x, beY + (up ? 16 : -16));
        ctx.lineTo(pts[1].x, pts[1].y);
        ctx.stroke();
        pill(ctx, `BE ${fmtP(pts[0].p)} → ${fmtDelta(pts[0].p, pts[1].p)}`, pts[0].x + 4, pts[1].y - 12, "rgba(14,16,19,.9)", "#f4f5f8", col, "600 11px ui-monospace,monospace");
        break;
      }
      case "brush":
      case "highlighter":
        if (pts.length < 2) break;
        ctx.lineCap = ctx.lineJoin = "round";
        ctx.strokeStyle = d.type === "highlighter" ? hexA(d.color, 0.34) : d.color;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
        ctx.stroke();
        break;
      case "path":
        if (pts.length < 2) break;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
        ctx.stroke();
        arrowHd(ctx, pts[pts.length - 2].x, pts[pts.length - 2].y, pts[pts.length - 1].x, pts[pts.length - 1].y, d.color, 8);
        break;
      case "arrow":
        if (pts.length < 2) break;
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        ctx.lineTo(pts[1].x, pts[1].y);
        ctx.stroke();
        arrowHd(ctx, pts[0].x, pts[0].y, pts[1].x, pts[1].y, d.color, 10);
        break;
      case "text":
        ctx.setLineDash([]);
        ctx.font = `600 ${fontSizeOf(d)}px Inter,sans-serif`;
        ctx.fillStyle = d.color;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(d.text || "Note", pts[0].x, pts[0].y);
        break;
      case "callout": {
        const fs = fontSizeOf(d);
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        ctx.lineTo(pts[0].x + 14, pts[0].y - 11);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(pts[0].x, pts[0].y, 3, 0, Math.PI * 2);
        ctx.fill();
        pill(ctx, d.text || "Callout", pts[0].x + 10, pts[0].y - 18, "rgba(20,23,28,.95)", "#f1f3f7", d.color, `600 ${fs}px Inter,sans-serif`);
        break;
      }
      case "priceNote": {
        const fs = fontSizeOf(d);
        ctx.setLineDash([]);
        ctx.beginPath();
        ctx.arc(pts[0].x, pts[0].y, 3.5, 0, Math.PI * 2);
        ctx.fill();
        pill(ctx, `${fmtP(pts[0].p)}${d.text ? " · " + d.text : ""}`, pts[0].x + 8, pts[0].y, "rgba(14,16,19,.9)", "#f4f5f8", d.color, `600 ${Math.max(10, fs * 0.85)}px ui-monospace,monospace`);
        break;
      }
      case "marker":
        ctx.setLineDash([]);
        ctx.font = "18px system-ui";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(d.sym || "▲", pts[0].x, pts[0].y);
        if (d.label) pill(ctx, d.label, pts[0].x, pts[0].y + 18, "rgba(14,16,19,.9)", "#f4f5f8", "#475569", "700 11px Inter,sans-serif", "center");
        break;
    }
    if (isSel || isHov) {
      ctx.setLineDash([]);
      for (const h of getHandles(d, cd)) {
        ctx.beginPath();
        ctx.arc(h.x, h.y, isSel ? 5.2 : 4, 0, Math.PI * 2);
        ctx.fillStyle = "#0e1013";
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = d.locked ? "#e8585f" : h.fontHandle ? "#5b9bff" : h.idx === 3 && (d.type === "longPos" || d.type === "shortPos") ? "#f0b54a" : "#ffffff";
        ctx.stroke();
        if (h.fontHandle && isSel) {
          ctx.font = "700 11px Inter,sans-serif";
          ctx.fillStyle = "#5b9bff";
          ctx.textAlign = "center";
          ctx.fillText("↕", h.x, h.y - 8);
        }
      }
    }
    ctx.restore();
  }
  function hitTest(d, x, y, cd, tol = 9) {
    const g = cd.g, pts = d.points.map((p) => ptToXY(p, cd));
    if (!pts.length) return { hit: false, handle: -1 };
    for (const h of getHandles(d, cd)) if (Math.hypot(x - h.x, y - h.y) <= tol + 1) return { hit: true, handle: h.idx };
    const extR = d.extend === "right" || d.extend === "both", extL = d.extend === "both";
    switch (d.type) {
      case "hline":
        return { hit: Math.abs(y - pts[0].y) <= tol, handle: -1 };
      case "hray":
        return { hit: x >= pts[0].x - 6 && Math.abs(y - pts[0].y) <= tol, handle: -1 };
      case "vline":
        return { hit: Math.abs(x - pts[0].x) <= tol, handle: -1 };
      case "trendline":
      case "ray": {
        const s = pts.length >= 2 && clipLine(pts[0].x, pts[0].y, pts[1].x - pts[0].x, pts[1].y - pts[0].y, extL ? -1e5 : 0, d.type === "ray" || extR ? 1e5 : 1, g.L, g.T, g.pr, g.pB);
        return { hit: !!s && distSeg(x, y, s[0], s[1], s[2], s[3]) <= tol, handle: -1 };
      }
      case "arrow":
      case "payoff":
        return { hit: pts.length >= 2 && distSeg(x, y, pts[0].x, pts[0].y, pts[1].x, pts[1].y) <= tol, handle: -1 };
      case "channel": {
        if (pts.length < 2) return { hit: false, handle: -1 };
        const sA = clipLine(pts[0].x, pts[0].y, pts[1].x - pts[0].x, pts[1].y - pts[0].y, extL ? -1e5 : 0, extR ? 1e5 : 1, g.L, g.T, g.pr, g.pB);
        if (sA && distSeg(x, y, sA[0], sA[1], sA[2], sA[3]) <= tol) return { hit: true, handle: -1 };
        if (pts.length >= 3) {
          const off = chanOffP(d.points), q0 = ptToXY({ t: d.points[0].t, p: d.points[0].p + off }, cd), q1 = ptToXY({ t: d.points[1].t, p: d.points[1].p + off }, cd);
          const sB = clipLine(q0.x, q0.y, q1.x - q0.x, q1.y - q0.y, extL ? -1e5 : 0, extR ? 1e5 : 1, g.L, g.T, g.pr, g.pB);
          if (sB && distSeg(x, y, sB[0], sB[1], sB[2], sB[3]) <= tol) return { hit: true, handle: -1 };
          if (sA && sB) {
            const f = clamp((x - pts[0].x) / (pts[1].x - pts[0].x || 1), 0, 1), bY = pts[0].y + (pts[1].y - pts[0].y) * f, rY = q0.y + (q1.y - q0.y) * f;
            if (x >= Math.min(sA[0], sA[2], sB[0], sB[2]) && x <= Math.max(sA[0], sA[2], sB[0], sB[2]) && y >= Math.min(bY, rY) - tol && y <= Math.max(bY, rY) + tol) return { hit: true, handle: -1 };
          }
        }
        return { hit: false, handle: -1 };
      }
      case "fibRetrace":
      case "rect":
      case "rangeEQ":
      case "orderBlock":
      case "fvg":
      case "priceRange":
      case "datePriceRange":
        return { hit: pts.length >= 2 && x >= Math.min(pts[0].x, pts[1].x) - 6 && x <= (extR ? g.pr : Math.max(pts[0].x, pts[1].x)) + 6 && y >= Math.min(pts[0].y, pts[1].y) - 6 && y <= Math.max(pts[0].y, pts[1].y) + 6, handle: -1 };
      case "dateRange":
        return { hit: pts.length >= 2 && x >= Math.min(pts[0].x, pts[1].x) - 5 && x <= Math.max(pts[0].x, pts[1].x) + 5 && y >= g.T && y <= g.pB, handle: -1 };
      case "longPos":
      case "shortPos":
        return { hit: pts.length >= 3 && x >= pts[0].x - 5 && x <= Math.max(pts[0].x + 24, pts[1].x) + 5 && y >= Math.min(pts[0].y, pts[1].y, pts[2].y) - 5 && y <= Math.max(pts[0].y, pts[1].y, pts[2].y) + 5, handle: -1 };
      case "circle":
        return { hit: pts.length >= 2 && Math.hypot(x - pts[0].x, y - pts[0].y) <= Math.max(6, Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y)) + tol, handle: -1 };
      case "brush":
      case "highlighter":
      case "path":
      case "xabcd":
      case "abcd":
      case "hs":
      case "elliott":
      case "fibExt":
        for (let i = 1; i < pts.length; i++) if (distSeg(x, y, pts[i - 1].x, pts[i - 1].y, pts[i].x, pts[i].y) <= tol + 2) return { hit: true, handle: -1 };
        return { hit: false, handle: -1 };
      default:
        return { hit: Math.hypot(x - pts[0].x, y - pts[0].y) <= 28, handle: -1 };
    }
  }
  function runSmartAutoTA() {
    const cd = getCtx();
    if (!cd) return;
    const { bars, tfMs, g } = cd;
    const i0 = Math.max(2, Math.floor(host.xToIdx(g.L, g))), i1 = Math.min(bars.length - 1, Math.ceil(host.xToIdx(g.pr, g)));
    if (i1 - i0 < 8) return say("Zoom out to scan view");
    let hiI = i0, hiP = -Infinity, loI = i0, loP = Infinity;
    for (let i = i0; i <= i1; i++) {
      if (bars[i].h > hiP) {
        hiP = bars[i].h;
        hiI = i;
      }
      if (bars[i].l < loP) {
        loP = bars[i].l;
        loI = i;
      }
    }
    pushHist();
    st.drawings = st.drawings.filter((d) => !d.auto);
    const add = [
      mkDrawing("hray", [{ t: bars[hiI].t, p: hiP }], { color: "#e8585f", lineStyle: "dashed", label: "BSL High", auto: true }),
      mkDrawing("hray", [{ t: bars[loI].t, p: loP }], { color: "#2fbb88", lineStyle: "dashed", label: "SSL Low", auto: true }),
      mkDrawing("hray", [{ t: bars[Math.min(hiI, loI)].t, p: (hiP + loP) / 2 }], { color: "#94a3b8", lineStyle: "dotted", label: "EQ 0.50", auto: true }),
      mkDrawing("orderBlock", [{ t: bars[Math.min(hiI, loI)].t, p: hiI > loI ? hiP - (hiP - loP) * 0.618 : loP + (hiP - loP) * 0.618 }, { t: bars[i1].t + tfMs * 6, p: hiI > loI ? hiP - (hiP - loP) * 0.65 : loP + (hiP - loP) * 0.65 }], { color: "#f0b54a", label: "GOLDEN POCKET", auto: true })
    ];
    let fc = 0;
    for (let i = i1; i >= i0 + 2 && fc < 3; i--) {
      if (bars[i].l > bars[i - 2].h && (bars[i].l - bars[i - 2].h) / bars[i].c > 18e-4) {
        let eT = bars[Math.min(i1, i + 12)].t + tfMs * 2;
        for (let j = i + 1; j <= i1; j++) if (bars[j].l <= bars[i - 2].h) {
          eT = bars[j].t;
          break;
        }
        add.push(mkDrawing("fvg", [{ t: bars[i - 2].t, p: bars[i].l }, { t: eT, p: bars[i - 2].h }], { color: "#2fbb88", label: "Bull FVG", auto: true }));
        fc++;
      } else if (bars[i].h < bars[i - 2].l && (bars[i - 2].l - bars[i].h) / bars[i].c > 18e-4) {
        let eT = bars[Math.min(i1, i + 12)].t + tfMs * 2;
        for (let j = i + 1; j <= i1; j++) if (bars[j].h >= bars[i - 2].l) {
          eT = bars[j].t;
          break;
        }
        add.push(mkDrawing("fvg", [{ t: bars[i - 2].t, p: bars[i - 2].l }, { t: eT, p: bars[i].h }], { color: "#e8585f", label: "Bear FVG", auto: true }));
        fc++;
      }
    }
    st.drawings.push(...add);
    saveLocal();
    renderRail();
    host.requestPaint(true);
    say(`Auto TA: ${add.length} levels (${fc} FVGs)`);
  }
  function renderOverlay(ctx, g) {
    lastG = g;
    const cd = getCtx();
    if (!cd) return;
    const axisTags = [];
    ctx.save();
    ctx.beginPath();
    ctx.rect(g.L, g.T, g.pr - g.L, g.pB - g.T);
    ctx.clip();
    if (!st.hideAll) {
      for (const d of st.drawings) renderOne(ctx, d, cd, d.id === st.selectedId, d.id === st.hoveredId, axisTags);
      if (st.draft) renderOne(ctx, st.draft, cd, true, false, axisTags);
    }
    if (st.measure?.p1 && st.measure?.p2) {
      const a = ptToXY(st.measure.p1, cd), b = ptToXY(st.measure.p2, cd), up = st.measure.p2.p >= st.measure.p1.p, col = up ? "#5b9bff" : "#e8585f";
      ctx.fillStyle = hexA(col, 0.16);
      ctx.fillRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y));
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.2;
      ctx.strokeRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x), Math.abs(b.y - a.y));
      const bn = Math.round(Math.abs(tToIdx(st.measure.p2.t, cd.bars, cd.tfMs) - tToIdx(st.measure.p1.t, cd.bars, cd.tfMs)));
      pill(ctx, `${fmtDelta(st.measure.p1.p, st.measure.p2.p)} · ${bn}b (${fmtDur(st.measure.p1.t, st.measure.p2.t)})`, clamp((a.x + b.x) / 2, g.L + 105, g.pr - 105), up ? Math.min(a.y, b.y) - 14 : Math.max(a.y, b.y) + 14, col, "#fff", null, "700 11px ui-monospace,monospace", "center");
    }
    if (st.zoomBox) {
      const z = st.zoomBox;
      ctx.fillStyle = "rgba(91,155,255,.18)";
      ctx.strokeStyle = "#5b9bff";
      ctx.lineWidth = 1;
      ctx.fillRect(Math.min(z.x1, z.x2), Math.min(z.y1, z.y2), Math.abs(z.x2 - z.x1), Math.abs(z.y2 - z.y1));
      ctx.strokeRect(Math.min(z.x1, z.x2), Math.min(z.y1, z.y2), Math.abs(z.x2 - z.x1), Math.abs(z.y2 - z.y1));
    }
    ctx.restore();
    for (const tg of axisTags) {
      const ty = clamp(tg.y, g.T + 9, g.pB - 9);
      ctx.fillStyle = tg.color;
      rrPath(ctx, g.pr + 2, ty - 8.5, g.R - 5, 17, 5);
      ctx.fill();
      ctx.fillStyle = "#080a0d";
      ctx.font = "700 11px ui-monospace,monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(tg.text, g.pr + g.R * 0.5, ty + 0.5);
    }
  }
  function finalizeDraft() {
    if (!st.draft) return;
    pushHist();
    st.drawings.push(st.draft);
    st.selectedId = st.draft.id;
    st.draft = null;
    saveLocal();
    updateStyleBar();
    if (!st.stayInMode) setTool("crosshair");
    host.requestPaint(true);
  }
  function openInlineText(type, pt, sx, sy) {
    const g = lastG || host.getLayout();
    inlineInput.style.display = "block";
    inlineInput.style.left = clamp(sx, 10, Math.max(10, g.pr - 185)) + "px";
    inlineInput.style.top = clamp(sy - 14, g.T + 4, Math.max(g.T + 4, g.pB - 40)) + "px";
    inlineInput.value = "";
    inlineInput.placeholder = type === "priceNote" ? "Optional note…" : "Type note, Enter…";
    setTimeout(() => inlineInput.focus(), 0);
    const done = (ok) => {
      inlineInput.onkeydown = inlineInput.onblur = null;
      inlineInput.style.display = "none";
      if (!ok) return;
      const v = inlineInput.value.trim();
      if (!v && type !== "priceNote") return;
      pushHist();
      const d = mkDrawing(type, [pt], { text: v || "Key Level" });
      st.drawings.push(d);
      st.selectedId = d.id;
      saveLocal();
      updateStyleBar();
      if (!st.stayInMode) setTool("crosshair");
      host.requestPaint(true);
    };
    inlineInput.onkeydown = (ev) => {
      if (ev.key === "Enter") {
        ev.preventDefault();
        done(true);
      }
      if (ev.key === "Escape") {
        ev.preventDefault();
        done(false);
      }
    };
    inlineInput.onblur = () => done(true);
  }
  function handlePointerDown(e, x, y, g) {
    closeFlyout();
    const cd = getCtx();
    if (!cd || x >= g.pr || y < g.T || y >= g.pB) return false;
    const tol = e.pointerType && e.pointerType !== "mouse" ? 15 : 9;
    if (st.tool === "zoom") {
      st.zoomBox = { x1: x, y1: y, x2: x, y2: y };
      drag = { mode: "zoom" };
      return true;
    }
    if (st.tool === "measure") {
      const p2 = xyToPt(x, y, cd);
      if (!st.measure || st.measure.done) {
        st.measure = { p1: p2, p2, done: false };
        drag = { mode: "measure", sx: x, sy: y };
      } else {
        st.measure.p2 = p2;
        st.measure.done = true;
      }
      host.requestPaint(true);
      return true;
    }
    if (st.tool === "eraser") {
      if (st.lockAll) {
        say("Drawings locked");
        return true;
      }
      for (let i = st.drawings.length - 1; i >= 0; i--) if (!st.drawings[i].locked && hitTest(st.drawings[i], x, y, cd, tol).hit) {
        pushHist();
        if (st.selectedId === st.drawings[i].id) st.selectedId = null;
        st.drawings.splice(i, 1);
        saveLocal();
        updateStyleBar();
        host.requestPaint(true);
        return true;
      }
      return true;
    }
    if (isCursor(st.tool)) {
      if (!st.hideAll) for (let i = st.drawings.length - 1; i >= 0; i--) {
        const d = st.drawings[i], h = hitTest(d, x, y, cd, tol);
        if (h.hit) {
          st.selectedId = d.id;
          updateStyleBar();
          if (!st.lockAll && !d.locked) {
            pushHist();
            if (TEXT_TYPES.has(d.type) && h.handle === 4) drag = { mode: "font", d, startY: y, startSize: fontSizeOf(d) };
            else drag = { mode: h.handle >= 0 ? "handle" : "move", d, handle: h.handle, startPt: xyToPt(x, y, cd, true), origPts: d.points.map((p2) => ({ ...p2 })), origOffP: d.type === "channel" ? chanOffP(d.points) : 0 };
          } else say("Item is locked");
          host.requestPaint(true);
          return true;
        }
      }
      if (st.selectedId) {
        st.selectedId = null;
        updateStyleBar();
        host.requestPaint(true);
      }
      return false;
    }
    if (st.tool === "brush" || st.tool === "highlighter") {
      st.draft = mkDrawing(st.tool, [xyToPt(x, y, cd, true)]);
      drag = { mode: "brush", lx: x, ly: y };
      host.requestPaint(true);
      return true;
    }
    if (st.tool === "path") {
      const p2 = xyToPt(x, y, cd);
      if (!st.draft) st.draft = mkDrawing("path", [p2, { ...p2 }]);
      else {
        st.draft.points[st.draft.points.length - 1] = p2;
        st.draft.points.push({ ...p2 });
      }
      host.requestPaint(true);
      return true;
    }
    if (st.tool === "text" || st.tool === "callout" || st.tool === "priceNote") {
      openInlineText(st.tool, xyToPt(x, y, cd), x, y);
      return true;
    }
    if (st.tool === "marker") {
      pushHist();
      const d = mkDrawing("marker", [xyToPt(x, y, cd)], { sym: st.activeMarker.sym, label: st.activeMarker.label });
      st.drawings.push(d);
      st.selectedId = d.id;
      saveLocal();
      updateStyleBar();
      if (!st.stayInMode) setTool("crosshair");
      host.requestPaint(true);
      return true;
    }
    if (st.tool === "longPos" || st.tool === "shortPos") {
      const p2 = xyToPt(x, y, cd), isL = st.tool === "longPos", rk = Math.max((cd.bounds.hi - cd.bounds.lo) * 0.09, host.getTickSize() * 10);
      const tp = isL ? p2.p + rk * 2.2 : Math.max(host.getTickSize(), p2.p - rk * 2.2), sl = isL ? Math.max(host.getTickSize(), p2.p - rk) : p2.p + rk;
      pushHist();
      const d = mkDrawing(st.tool, [{ t: p2.t, p: p2.p }, { t: p2.t + cd.tfMs * 14, p: tp }, { t: p2.t + cd.tfMs * 14, p: sl }]);
      st.drawings.push(d);
      st.selectedId = d.id;
      saveLocal();
      updateStyleBar();
      if (!st.stayInMode) setTool("crosshair");
      host.requestPaint(true);
      return true;
    }
    const need = TOOL_PTS[st.tool] || 2, p = xyToPt(x, y, cd);
    if (!st.draft) {
      if (need === 1) {
        st.draft = mkDrawing(st.tool, [p]);
        finalizeDraft();
      } else {
        st.draft = mkDrawing(st.tool, [p, { ...p }]);
        if (need === 2) drag = { mode: "placeDrag", sx: x, sy: y };
        host.requestPaint(true);
      }
    } else {
      st.draft.points[st.draft.points.length - 1] = p;
      if (st.draft.points.length >= need) finalizeDraft();
      else {
        st.draft.points.push({ ...p });
        host.requestPaint(true);
      }
    }
    return true;
  }
  function handlePointerMove(e, x, y, g) {
    const cd = getCtx();
    if (!cd) return false;
    if (drag) {
      if (drag.mode === "brush" && st.draft) {
        if (Math.hypot(x - drag.lx, y - drag.ly) >= 3 && st.draft.points.length < 450) {
          st.draft.points.push(xyToPt(x, y, cd, true));
          drag.lx = x;
          drag.ly = y;
        }
      } else if (drag.mode === "zoom" && st.zoomBox) {
        st.zoomBox.x2 = clamp(x, g.L, g.pr);
        st.zoomBox.y2 = clamp(y, g.T, g.pB);
      } else if (drag.mode === "measure" && st.measure) st.measure.p2 = xyToPt(x, y, cd);
      else if (drag.mode === "placeDrag" && st.draft) st.draft.points[st.draft.points.length - 1] = xyToPt(x, y, cd);
      else if (drag.mode === "font") {
        const fs = clamp(Math.round((drag.startSize + (drag.startY - y) * 0.35) * 2) / 2, 8, 96);
        drag.d.fontSize = fs;
        const fi = document.getElementById("taFontSize");
        if (fi) fi.value = String(fs);
      } else if (drag.mode === "handle") {
        const d = drag.d, p = xyToPt(x, y, cd), mt = host.getTickSize() * 2;
        if (BOX4.has(d.type)) {
          let t0 = Math.min(drag.origPts[0].t, drag.origPts[1].t), t1 = Math.max(drag.origPts[0].t, drag.origPts[1].t), hi = Math.max(drag.origPts[0].p, drag.origPts[1].p), lo = Math.min(drag.origPts[0].p, drag.origPts[1].p);
          if (drag.handle === 0) {
            t0 = p.t;
            hi = p.p;
          } else if (drag.handle === 1) {
            t1 = p.t;
            hi = p.p;
          } else if (drag.handle === 2) {
            t1 = p.t;
            lo = p.p;
          } else {
            t0 = p.t;
            lo = p.p;
          }
          d.points[0] = { t: t0, p: hi };
          d.points[1] = { t: t1, p: lo };
        } else if (d.type === "channel") {
          if (drag.handle < 2) {
            d.points[drag.handle] = { t: p.t, p: p.p };
            d.points[2] = { t: (d.points[0].t + d.points[1].t) / 2, p: Math.max(1e-10, (d.points[0].p + d.points[1].p) / 2 + drag.origOffP) };
          } else {
            const mT = (d.points[0].t + d.points[1].t) / 2, mP = (d.points[0].p + d.points[1].p) / 2;
            d.points[2] = { t: mT, p: Math.max(1e-10, mP + (p.p - mP)) };
          }
        } else if (d.type === "circle" && drag.handle === 0) {
          const dt = p.t - drag.origPts[0].t, dp = p.p - drag.origPts[0].p;
          d.points[0] = { t: p.t, p: p.p };
          d.points[1] = { t: drag.origPts[1].t + dt, p: Math.max(1e-10, drag.origPts[1].p + dp) };
        } else if (d.type === "longPos" || d.type === "shortPos") {
          const isL = d.type === "longPos";
          if (drag.handle === 0) {
            d.points[0].t = Math.min(d.points[1].t - cd.tfMs, p.t);
            d.points[0].p = isL ? clamp(p.p, d.points[2].p + mt, d.points[1].p - mt) : clamp(p.p, d.points[1].p + mt, d.points[2].p - mt);
          } else if (drag.handle === 1) {
            const rt = Math.max(d.points[0].t + cd.tfMs * 2, p.t);
            d.points[1].t = d.points[2].t = rt;
            d.points[1].p = isL ? Math.max(d.points[0].p + mt, p.p) : Math.min(d.points[0].p - mt, p.p);
          } else if (drag.handle === 2) {
            const rt = Math.max(d.points[0].t + cd.tfMs * 2, p.t);
            d.points[1].t = d.points[2].t = rt;
            d.points[2].p = isL ? Math.min(d.points[0].p - mt, p.p) : Math.max(d.points[0].p + mt, p.p);
          } else {
            d.points[1].t = d.points[2].t = Math.max(d.points[0].t + cd.tfMs * 2, p.t);
          }
        } else d.points[drag.handle] = { t: p.t, p: p.p };
      } else if (drag.mode === "move") {
        const cur = xyToPt(x, y, cd, true), dt = cur.t - drag.startPt.t, dp = cur.p - drag.startPt.p;
        drag.d.points = drag.origPts.map((op) => ({ t: Math.round(op.t + dt), p: Math.max(1e-10, op.p + dp) }));
      }
      host.requestPaint(true);
      return true;
    }
    if (st.draft) {
      st.draft.points[st.draft.points.length - 1] = xyToPt(x, y, cd);
      host.requestPaint(true);
      return true;
    }
    if (st.measure && !st.measure.done) {
      st.measure.p2 = xyToPt(x, y, cd);
      host.requestPaint(true);
      return true;
    }
    if (!st.hideAll && isCursor(st.tool) && x < g.pr && y >= g.T && y < g.pB) {
      let hov = null;
      for (let i = st.drawings.length - 1; i >= 0; i--) if (hitTest(st.drawings[i], x, y, cd, 9).hit) {
        hov = st.drawings[i].id;
        break;
      }
      if (hov !== st.hoveredId) {
        st.hoveredId = hov;
        host.requestPaint(true);
      }
    }
    return false;
  }
  function handlePointerUp(e, x, y, g) {
    if (!drag) return false;
    const { mode, sx, sy, d } = drag;
    drag = null;
    if (mode === "brush") {
      st.draft?.points.length >= 2 ? finalizeDraft() : st.draft = null;
    } else if (mode === "placeDrag") {
      if (Math.hypot(x - sx, y - sy) >= 8) finalizeDraft();
    } else if (mode === "measure") {
      if (Math.hypot(x - sx, y - sy) >= 8 && st.measure) st.measure.done = true;
    } else if (mode === "zoom" && st.zoomBox) {
      const cd = getCtx(), x1 = Math.min(st.zoomBox.x1, st.zoomBox.x2), x2 = Math.max(st.zoomBox.x1, st.zoomBox.x2);
      if (cd && x2 - x1 > 16) host.focusTimeRange(idxToT(host.xToIdx(x1, g), cd.bars, cd.tfMs), idxToT(host.xToIdx(x2, g), cd.bars, cd.tfMs), null, null);
      st.zoomBox = null;
      if (!st.stayInMode) setTool("crosshair");
    } else if (mode === "font") {
      if (d) {
        saveLocal();
        updateStyleBar();
        say(`Font size: ${fontSizeOf(d)}px`);
      }
    } else if (mode === "handle" || mode === "move") {
      if (d && BOX4.has(d.type) && d.type !== "priceRange" && d.type !== "datePriceRange") d.points = [{ t: Math.min(d.points[0].t, d.points[1].t), p: Math.max(d.points[0].p, d.points[1].p) }, { t: Math.max(d.points[0].t, d.points[1].t), p: Math.min(d.points[0].p, d.points[1].p) }];
      saveLocal();
    }
    host.requestPaint(true);
    return true;
  }
  function setTool(t) {
    st.tool = t;
    st.draft = null;
    if (t !== "measure") st.measure = null;
    if (isCursor(t)) hintEl.classList.remove("show");
    else {
      hintEl.textContent = t === "marker" ? `Marker ${st.activeMarker.sym} ${st.activeMarker.label} · Tap chart` : `${LBLS[t] || t} · Drag or tap points (Esc exits)`;
      hintEl.classList.add("show");
    }
    renderRail();
    host?.requestPaint?.(true);
  }
  function renderRail() {
    if (!railEl) return;
    railEl.replaceChildren();
    for (const g of GROUPS) {
      if (g.divider) {
        const d = document.createElement("div");
        d.className = "ta-div";
        railEl.appendChild(d);
        continue;
      }
      const b = document.createElement("button");
      b.className = "ta-btn";
      b.dataset.gid = g.id;
      b.title = g.title;
      b.innerHTML = ICONS[g.id === "lockAll" ? st.lockAll ? "locked" : "unlocked" : g.id === "hideAll" ? st.hideAll ? "eyeHidden" : "eyeOpen" : g.icon];
      if ((g.type === "tool" || g.type === "emoji") && (st.tool === st.groupChoice[g.id] || g.items?.some((i) => i.id === st.tool))) b.classList.add("active");
      else if (g.id === "magnet" && st.magnet === 1) b.classList.add("toggle-on");
      else if (g.id === "magnet" && st.magnet === 2) b.classList.add("toggle-strong");
      else if (g.id === "stay" && st.stayInMode) b.classList.add("toggle-on");
      else if (g.id === "lockAll" && st.lockAll) b.classList.add("toggle-warn");
      else if (g.id === "hideAll" && st.hideAll) b.classList.add("toggle-warn");
      else if (g.id === "smart" && st.drawings.some((d) => d.auto)) b.classList.add("toggle-on");
      const hasM = !!(g.items?.length || g.emojis?.length);
      if (hasM) {
        const c = document.createElement("span");
        c.className = "ta-caret";
        c.onclick = (ev) => {
          ev.stopPropagation();
          toggleFlyout(g, b);
        };
        b.appendChild(c);
      }
      b.onclick = (ev) => {
        ev.stopPropagation();
        if (g.id === "magnet") {
          st.magnet = (st.magnet + 1) % 3;
          syncTabControls();
          renderRail();
          return say(`Magnet: ${["Off", "Weak", "OHLC"][st.magnet]}`);
        }
        if (g.id === "stay") {
          st.stayInMode = !st.stayInMode;
          syncTabControls();
          renderRail();
          return say(`Stay: ${st.stayInMode ? "ON" : "OFF"}`);
        }
        if (g.id === "lockAll") {
          st.lockAll = !st.lockAll;
          syncTabControls();
          renderRail();
          return say(st.lockAll ? "Locked" : "Unlocked");
        }
        if (g.id === "hideAll") {
          st.hideAll = !st.hideAll;
          syncTabControls();
          renderRail();
          host.requestPaint(true);
          return say(st.hideAll ? "Hidden" : "Visible");
        }
        if (g.id === "smart") {
          if (st.drawings.some((d) => d.auto)) {
            pushHist();
            st.drawings = st.drawings.filter((d) => !d.auto);
            saveLocal();
            renderRail();
            host.requestPaint(true);
          } else runSmartAutoTA();
          return;
        }
        if (g.id === "palette" || g.id === "trash") {
          toggleFlyout(g, b);
          return;
        }
        const act = g.items ? g.items.some((i) => i.id === st.tool) : st.tool === g.defaultTool;
        if (act && hasM) toggleFlyout(g, b);
        else {
          closeFlyout();
          setTool(st.groupChoice[g.id] || g.defaultTool);
        }
      };
      b.oncontextmenu = (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (hasM) toggleFlyout(g, b);
      };
      railEl.appendChild(b);
    }
    syncTabControls();
  }
  function applyColorChoice(c, auto = false, keepOpen = false) {
    const sel = st.drawings.find((x) => x.id === st.selectedId);
    if (sel && (st.lockAll || sel.locked)) {
      say("Item is locked");
      return;
    }
    st.userColor = auto ? null : c || null;
    st.defaultColor = st.userColor || "#22c7dd";
    if (sel) {
      pushHist();
      sel.color = auto ? colorFor(sel.type) : c;
      saveLocal();
      host.requestPaint(true);
    }
    updateStyleBar();
    if (openGid === "palette") renderPaletteFlyout();
    if (!keepOpen) say(auto ? "Color: automatic (theme)" : `Color selected: ${c}`);
  }
  function renderPaletteFlyout() {
    if (!flyoutEl) return;
    flyoutEl.replaceChildren();
    const h = document.createElement("div");
    h.className = "ta-fly-hdr";
    h.textContent = "Color Palette";
    flyoutEl.appendChild(h);
    const sel = st.drawings.find((x) => x.id === st.selectedId);
    const note = document.createElement("div");
    note.className = "ta-pal-note";
    note.textContent = sel ? "Tap a color to apply to selected drawing + future drawings" : "Pick a default color for new drawings";
    flyoutEl.appendChild(note);
    const grid = document.createElement("div");
    grid.className = "ta-pal-grid";
    themePalette().forEach((c) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ta-pal-item";
      b.style.background = c;
      b.title = c;
      const active = sel ? String(sel.color).toLowerCase() === c.toLowerCase() : st.userColor && st.userColor.toLowerCase() === c.toLowerCase();
      if (active) b.classList.add("active");
      b.onclick = (ev) => {
        ev.stopPropagation();
        applyColorChoice(c, false);
      };
      grid.appendChild(b);
    });
    flyoutEl.appendChild(grid);
    const auto = document.createElement("button");
    auto.type = "button";
    auto.className = "ta-pal-auto";
    auto.textContent = "✓ Auto — use theme-aware defaults";
    auto.onclick = (ev) => {
      ev.stopPropagation();
      applyColorChoice(null, true);
    };
    flyoutEl.appendChild(auto);
    const row = document.createElement("label");
    row.className = "ta-pal-custom";
    row.textContent = "Custom color ";
    const inp = document.createElement("input");
    inp.type = "color";
    inp.value = sel ? sel.color : st.userColor || inkDefault();
    inp.onclick = (ev) => ev.stopPropagation();
    inp.onchange = (ev) => {
      ev.stopPropagation();
      applyColorChoice(ev.target.value, false);
    };
    row.appendChild(inp);
    flyoutEl.appendChild(row);
  }
  function toggleFlyout(g, btn) {
    if (openGid === g.id) return closeFlyout();
    openGid = g.id;
    flyoutEl.replaceChildren();
    const h = document.createElement("div");
    h.className = "ta-fly-hdr";
    h.textContent = g.title;
    flyoutEl.appendChild(h);
    if (g.type === "palette") renderPaletteFlyout();
    else if (g.type === "emoji") {
      const grid = document.createElement("div");
      grid.className = "ta-emoji-grid";
      g.emojis.forEach((em) => {
        const c = document.createElement("div");
        c.className = "ta-emoji-cell" + (st.tool === "marker" && st.activeMarker.label === em.label ? " selected" : "");
        const a = document.createElement("span"), b = document.createElement("span");
        a.textContent = em.sym;
        b.textContent = em.label;
        c.append(a, b);
        c.onclick = () => {
          st.activeMarker = em;
          setTool("marker");
          closeFlyout();
        };
        grid.appendChild(c);
      });
      flyoutEl.appendChild(grid);
    } else g.items.forEach((it) => {
      const r = document.createElement("div");
      r.className = "ta-fly-item" + (st.tool === it.id ? " selected" : "") + (it.danger ? " danger" : "");
      const s = document.createElement("span");
      s.className = "ta-fly-sym";
      s.textContent = it.sym;
      const l = document.createElement("span");
      l.textContent = it.label;
      r.append(s, l);
      if (it.key) {
        const k = document.createElement("span");
        k.className = "ta-fly-key";
        k.textContent = it.key;
        r.appendChild(k);
      }
      r.onclick = () => {
        if (it.id === "bookOpen") openBookingModal("share");
        else if (it.id === "smartToggle") {
          st.drawings.some((d) => d.auto) ? (pushHist(), st.drawings = st.drawings.filter((d) => !d.auto), saveLocal(), renderRail(), host.requestPaint(true)) : runSmartAutoTA();
        } else if (it.id === "smartRescan") runSmartAutoTA();
        else if (it.id === "smartClear" || it.id === "delAuto") {
          pushHist();
          st.drawings = st.drawings.filter((d) => !d.auto);
          saveLocal();
          renderRail();
          host.requestPaint(true);
        } else if (it.id === "delSelected") delSel();
        else if (it.id === "delAll") {
          if (st.drawings.length) {
            pushHist();
            st.drawings = [];
            st.selectedId = null;
            saveLocal();
            updateStyleBar();
            renderRail();
            host.requestPaint(true);
            say("Cleared");
          }
        } else if (it.id === "zoomReset") host.resetView();
        else {
          st.groupChoice[g.id] = it.id;
          setTool(it.id);
        }
        closeFlyout();
      };
      flyoutEl.appendChild(r);
    });
    flyoutEl.classList.add("open");
    if (window.innerWidth > 680) {
      const rc = btn.getBoundingClientRect();
      flyoutEl.style.left = `${rc.right + 8}px`;
      flyoutEl.style.top = `${clamp(rc.top, 8, window.innerHeight - flyoutEl.offsetHeight - 10)}px`;
    } else {
      flyoutEl.style.left = "";
      flyoutEl.style.top = "";
    }
    railEl.querySelectorAll(".ta-btn").forEach((x) => x.classList.toggle("menu-open", x.dataset.gid === g.id));
  }
  function closeFlyout() {
    openGid = null;
    flyoutEl?.classList.remove("open");
    railEl?.querySelectorAll(".ta-btn").forEach((x) => x.classList.remove("menu-open"));
  }
  function delSel() {
    const i = st.drawings.findIndex((d) => d.id === st.selectedId);
    if (i < 0) return say("Select a drawing first");
    if (st.lockAll || st.drawings[i].locked) return say("Locked");
    pushHist();
    st.drawings.splice(i, 1);
    st.selectedId = null;
    saveLocal();
    updateStyleBar();
    renderRail();
    host.requestPaint(true);
  }
  function renderStyleSwatches() {
    if (!swatchRow) return;
    swatchRow.replaceChildren();
    const sel = st.drawings.find((x) => x.id === st.selectedId);
    themePalette().forEach((c) => {
      const s = document.createElement("div");
      s.className = "ta-swatch";
      s.style.background = c;
      s.dataset.color = c;
      if (sel && String(sel.color).toLowerCase() === c.toLowerCase()) s.classList.add("active");
      else if (!sel && st.userColor && st.userColor.toLowerCase() === c.toLowerCase()) s.classList.add("active");
      s.onclick = () => applyColorChoice(c, false);
      swatchRow.appendChild(s);
    });
  }
  function updateStyleBar() {
    const d = st.drawings.find((x) => x.id === st.selectedId);
    if (!d) return styleBar.classList.remove("show");
    styleBar.classList.add("show");
    renderStyleSwatches();
    swatchRow.querySelectorAll(".ta-swatch").forEach((s) => s.classList.toggle("active", s.dataset.color === d.color));
    styleBar.querySelectorAll("[data-lw]").forEach((b) => b.classList.toggle("active", Number(b.dataset.lw) === Math.round(d.lineWidth || 1.5)));
    styleBar.querySelectorAll("[data-ls]").forEach((b) => b.classList.toggle("active", b.dataset.ls === (d.lineStyle || "solid")));
    const ex = EXTENDABLE.has(d.type), eb = document.getElementById("taExtBtn");
    document.getElementById("taExtSep").style.display = eb.style.display = ex ? "" : "none";
    eb.textContent = d.extend === "right" ? "→" : d.extend === "both" ? "↔" : "─";
    eb.classList.toggle("active", d.extend && d.extend !== "none");
    const isText = TEXT_TYPES.has(d.type);
    const fw = document.getElementById("taFontWrap"), fsep = document.getElementById("taFontSep"), fi = document.getElementById("taFontSize");
    if (fw) fw.style.display = isText ? "inline-flex" : "none";
    if (fsep) fsep.style.display = isText ? "" : "none";
    if (fi && isText) fi.value = String(Math.round(fontSizeOf(d) * 2) / 2);
    const lockBtn = document.getElementById("taLockBtn");
    if (lockBtn) {
      const lbl = d.locked ? "Unlock item" : "Lock item";
      lockBtn.title = lbl;
      setIcon(lockBtn, d.locked ? "lock" : "unlock", lbl);
    }
  }
  function setBkTab(tab) {
    document.querySelectorAll("#bkTabs button").forEach((b) => {
      const on = b.dataset.btab === tab;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
    });
    document.getElementById("bkPaneShare").style.display = tab === "share" ? "flex" : "none";
    document.getElementById("bkPaneLoad").style.display = tab === "load" ? "flex" : "none";
    document.getElementById("bkPaneRecent").style.display = tab === "recent" ? "flex" : "none";
    if (tab === "share") {
      const s = document.getElementById("bkShareSummary");
      s.replaceChildren();
      [`${st.activeSym} · ${st.activeTf}`, `${st.drawings.length} drawings`, host.isFootprint() ? "Footprint" : "Candles+SMC"].forEach((t) => {
        const p = document.createElement("span");
        p.className = "smc-pill";
        p.textContent = t;
        s.appendChild(p);
      });
    } else if (tab === "recent") loadRecent();
  }
  function openBookingModal(tab = "share") {
    try {
      const a = localStorage.getItem("sika_ta_author");
      if (a && !document.getElementById("bkAuthorIn").value) document.getElementById("bkAuthorIn").value = a;
    } catch {
    }
    setBkTab(tab);
    bkModal.classList.add("on");
  }
  async function copyTxt(s, m) {
    try {
      await navigator.clipboard.writeText(s);
      say(m);
    } catch {
      const t = document.createElement("textarea");
      t.value = s;
      document.body.appendChild(t);
      t.select();
      document.execCommand("copy");
      t.remove();
      say(m);
    }
  }
  async function genBooking() {
    if (!st.drawings.length) return say("Draw at least 1 TA marking first");
    const cd = getCtx(), view = cd ? { t0: Math.round(idxToT(host.xToIdx(cd.g.L, cd.g), cd.bars, cd.tfMs)), t1: Math.round(idxToT(host.xToIdx(cd.g.pr, cd.g), cd.bars, cd.tfMs)), lo: cd.bounds.lo, hi: cd.bounds.hi } : null;
    const author = document.getElementById("bkAuthorIn").value.trim();
    try {
      if (author) localStorage.setItem("sika_ta_author", author);
    } catch {
    }
    try {
      const r = await taFetch("/api/ta/bookings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ symbol: st.activeSym, tf: st.activeTf, fp: host.isFootprint(), title: document.getElementById("bkTitleIn").value.trim(), author, expiresInHours: Number(document.getElementById("bkExpirySel").value) || 0, view, drawings: st.drawings, forkedFrom: st.lastForkCode }) });
      const d = await r.json();
      if (!r.ok) throw new Error(errTextFromBody(d, r.status));
      lastGenerated = d;
      document.getElementById("bkResultCode").textContent = d.displayCode;
      const m = document.getElementById("bkResultMeta");
      m.replaceChildren();
      [`${d.symbol} · ${d.tf}`, `${d.drawingCount} drw`, `SHA ${d.hash}`].forEach((t) => {
        const p = document.createElement("span");
        p.className = "smc-pill";
        p.textContent = t;
        m.appendChild(p);
      });
      document.getElementById("bkResultCard").style.display = "flex";
      say(`Booked: ${d.displayCode}`);
    } catch (e) {
      say(e.message);
    }
  }
  async function lookupBk(raw, openTab = true) {
    let s = String(raw || "").trim();
    try {
      if (s.includes("?ta=")) s = new URL(s.startsWith("http") ? s : `http://x/${s}`).searchParams.get("ta") || s;
    } catch {
    }
    if (!s) return say("Paste a booking code");
    if (openTab) {
      document.getElementById("bkLoadInput").value = s;
      openBookingModal("load");
    }
    try {
      const r = s.startsWith("SX71.") ? await taFetch("/api/ta/unpack", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ portableCode: s }) }) : await taFetch(`/api/ta/bookings/${encodeURIComponent(s)}`);
      const d = await r.json();
      if (!r.ok) throw new Error(errTextFromBody(d, r.status));
      const card = document.getElementById("bkPreviewCard");
      card.replaceChildren();
      const top = document.createElement("div");
      top.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap";
      const cb = document.createElement("strong");
      cb.style.cssText = "font:800 15px ui-monospace,monospace;color:var(--gold)";
      cb.textContent = d.displayCode;
      const ok = document.createElement("span");
      ok.className = "smc-pill bull";
      ok.textContent = `✓ Verified · ${d.hash}`;
      top.append(cb, ok);
      card.appendChild(top);
      if (d.title) {
        const t = document.createElement("div");
        t.style.cssText = "font:700 13px var(--sans);color:var(--fg-hi)";
        t.textContent = d.title;
        card.appendChild(t);
      }
      const mr = document.createElement("div");
      mr.className = "bk-meta";
      [`${d.symbol} · ${d.tf}`, `${d.drawingCount} drw`, d.author ? `By ${d.author}` : ""].filter(Boolean).forEach((x) => {
        const p = document.createElement("span");
        p.className = "smc-pill";
        p.textContent = x;
        mr.appendChild(p);
      });
      card.appendChild(mr);
      const mkChk = (id, lbl, chk) => {
        const lb = document.createElement("label");
        lb.style.cssText = "display:flex;align-items:center;gap:5px;font:600 11px var(--sans);color:var(--fg)";
        const c = document.createElement("input");
        c.type = "checkbox";
        c.id = id;
        c.checked = chk;
        lb.append(c, document.createTextNode(lbl));
        return lb;
      };
      const opts = document.createElement("div");
      opts.style.cssText = "display:flex;gap:12px;flex-wrap:wrap";
      opts.append(mkChk("bkSw", `Switch ${d.symbol}·${d.tf}`, d.symbol !== st.activeSym || d.tf !== st.activeTf), mkChk("bkFc", "Focus view", true));
      card.appendChild(opts);
      const br = document.createElement("div");
      br.className = "bk-btn-row";
      const b1 = document.createElement("button");
      b1.className = "pri-btn";
      b1.style.flex = "1";
      b1.textContent = "Replace";
      b1.onclick = () => applyBk(d, "replace", document.getElementById("bkSw").checked, document.getElementById("bkFc").checked);
      const b2 = document.createElement("button");
      b2.className = "btn cyan-on";
      b2.style.flex = "1";
      b2.textContent = "Merge";
      b2.onclick = () => applyBk(d, "merge", document.getElementById("bkSw").checked, document.getElementById("bkFc").checked);
      br.append(b1, b2);
      card.appendChild(br);
      card.style.display = "flex";
    } catch (e) {
      say(e.message);
    }
  }
  function commitBk(bk, mode, focus) {
    pushHist();
    const fresh = (bk.drawings || []).map((d) => ({ ...d, id: "bk_" + Math.random().toString(36).slice(2, 10) }));
    st.drawings = mode === "merge" ? [...st.drawings, ...fresh] : fresh;
    st.lastForkCode = bk.code !== "OFFLINE" ? bk.code : "";
    st.selectedId = null;
    saveLocal();
    updateStyleBar();
    renderRail();
    if (focus && bk.view) host.focusTimeRange(bk.view.t0, bk.view.t1, bk.view.lo, bk.view.hi);
    host.requestPaint(true);
    say(`Loaded ${fresh.length} drawings (${bk.displayCode})`);
  }
  function applyBk(bk, mode, sw, fc) {
    bkModal.classList.remove("on");
    if (sw && (bk.symbol !== st.activeSym || bk.tf !== st.activeTf)) {
      pendingBk = { bk, mode, fc };
      host.switchFeed(bk.symbol, bk.tf);
    } else commitBk(bk, mode, fc);
  }
  async function loadRecent() {
    const el = document.getElementById("bkRecentList");
    el.replaceChildren();
    try {
      const d = await (await taFetch("/api/ta/bookings?limit=25")).json();
      for (const it of d.items || []) {
        const r = document.createElement("div");
        r.className = "bk-recent-item";
        const c = document.createElement("span");
        c.className = "bk-code-tag";
        c.textContent = it.displayCode;
        const m = document.createElement("div");
        m.style.cssText = "min-width:0;font:600 11.5px var(--sans);color:var(--fg-hi);overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
        m.textContent = `${it.title || it.symbol + " " + it.tf} (${it.drawingCount} drw)`;
        const v = document.createElement("span");
        v.style.cssText = "font:600 11px var(--sans);color:var(--mut)";
        v.textContent = `${it.views}v`;
        r.append(c, m, v);
        r.onclick = () => lookupBk(it.displayCode, true);
        el.appendChild(r);
      }
      if (!el.children.length) el.textContent = "No saved bookings yet.";
    } catch {
      el.textContent = "Could not load recent bookings.";
    }
  }
  function onChartSnapshot(symbol, tf) {
    st.activeSym = symbol;
    st.activeTf = tf;
    if (pendingBk && pendingBk.bk.symbol === symbol && pendingBk.bk.tf === tf) {
      const p = pendingBk;
      pendingBk = null;
      loadLocal();
      commitBk(p.bk, p.mode, p.fc);
    } else {
      loadLocal();
      updateStyleBar();
      renderRail();
    }
    if (!urlChecked) {
      urlChecked = true;
      const q = new URLSearchParams(location.search).get("ta");
      if (q) setTimeout(() => lookupBk(q, true), 250);
    }
  }
  function handleKeyDown(e) {
    if (e.target.closest?.("input,textarea,select")) return false;
    if (e.key === "Escape") {
      if (bkModal.classList.contains("on")) {
        bkModal.classList.remove("on");
        return true;
      }
      if (openGid) {
        closeFlyout();
        return true;
      }
      if (st.draft || st.measure || !isCursor(st.tool)) {
        st.draft = st.measure = null;
        setTool("crosshair");
        return true;
      }
      return false;
    }
    if (e.key === "Enter" && st.draft?.type === "path" && st.draft.points.length >= 2) {
      st.draft.points.pop();
      finalizeDraft();
      return true;
    }
    if ((e.key === "Delete" || e.key === "Backspace") && st.selectedId) {
      e.preventDefault();
      delSel();
      return true;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
      e.preventDefault();
      e.shiftKey ? redo() : undo();
      return true;
    }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
      e.preventDefault();
      redo();
      return true;
    }
    if (e.altKey) {
      const m = { t: "trendline", h: "hline", v: "vline", f: "fibRetrace", l: "longPos", s: "shortPos", r: "rect", m: "measure" };
      const k = e.key.toLowerCase();
      if (k === "b") {
        e.preventDefault();
        openBookingModal("share");
        return true;
      }
      if (k === "k") {
        e.preventDefault();
        openBookingModal("load");
        return true;
      }
      if (k === "0") {
        e.preventDefault();
        host.resetView();
        return true;
      }
      if (m[k]) {
        e.preventDefault();
        setTool(m[k]);
        return true;
      }
    }
    return false;
  }
  function init(adapter) {
    host = adapter;
    railEl = document.getElementById("taRail");
    flyoutEl = document.getElementById("taFlyout");
    styleBar = document.getElementById("taStyleBar");
    swatchRow = document.getElementById("taSwatchRow");
    inlineInput = document.getElementById("taInlineInput");
    hintEl = document.getElementById("taHint");
    countBadge = document.getElementById("taCountBadge");
    bkModal = document.getElementById("bkModal");
    renderStyleSwatches();
    styleBar.querySelectorAll("[data-lw]").forEach((b) => b.onclick = () => {
      const d = st.drawings.find((x) => x.id === st.selectedId);
      if (!d || st.lockAll || d.locked) return;
      pushHist();
      d.lineWidth = Number(b.dataset.lw);
      saveLocal();
      updateStyleBar();
      host.requestPaint(true);
    });
    styleBar.querySelectorAll("[data-ls]").forEach((b) => b.onclick = () => {
      const d = st.drawings.find((x) => x.id === st.selectedId);
      if (!d || st.lockAll || d.locked) return;
      pushHist();
      d.lineStyle = b.dataset.ls;
      saveLocal();
      updateStyleBar();
      host.requestPaint(true);
    });
    document.getElementById("taExtBtn").onclick = () => {
      const d = st.drawings.find((x) => x.id === st.selectedId);
      if (!d || st.lockAll || d.locked) return;
      const m = d.type === "trendline" || d.type === "channel" ? ["none", "right", "both"] : ["none", "right"];
      pushHist();
      d.extend = m[(m.indexOf(d.extend || "none") + 1) % m.length];
      saveLocal();
      updateStyleBar();
      host.requestPaint(true);
    };
    document.getElementById("taCloneBtn").onclick = () => {
      const d = st.drawings.find((x) => x.id === st.selectedId);
      if (!d) return;
      const cd = getCtx(), dt = cd ? cd.tfMs * 2 : 6e4;
      pushHist();
      const cp = JSON.parse(JSON.stringify(d));
      cp.id = "d_" + Math.random().toString(36).slice(2, 10);
      cp.locked = cp.auto = false;
      cp.points = cp.points.map((p) => ({ t: p.t + dt, p: p.p }));
      st.drawings.push(cp);
      st.selectedId = cp.id;
      saveLocal();
      updateStyleBar();
      host.requestPaint(true);
    };
    document.getElementById("taLockBtn").onclick = () => {
      const d = st.drawings.find((x) => x.id === st.selectedId);
      if (!d) return;
      d.locked = !d.locked;
      saveLocal();
      updateStyleBar();
      host.requestPaint(true);
    };
    document.getElementById("taDelBtn").onclick = delSel;
    document.getElementById("taBtnSmart").onclick = () => {
      st.drawings.some((d) => d.auto) ? (pushHist(), st.drawings = st.drawings.filter((d) => !d.auto), saveLocal(), renderRail(), host.requestPaint(true)) : runSmartAutoTA();
    };
    document.getElementById("taBtnMag").onclick = () => {
      st.magnet = (st.magnet + 1) % 3;
      renderRail();
      say(`Magnet: ${["Off", "Weak", "OHLC"][st.magnet]}`);
    };
    document.getElementById("taBtnStay").onclick = () => {
      st.stayInMode = !st.stayInMode;
      renderRail();
    };
    document.getElementById("taBtnLock").onclick = () => {
      st.lockAll = !st.lockAll;
      renderRail();
    };
    document.getElementById("taBtnHide").onclick = () => {
      st.hideAll = !st.hideAll;
      renderRail();
      host.requestPaint(true);
    };
    document.getElementById("taBtnUndo").onclick = undo;
    document.getElementById("taBtnCode").onclick = () => openBookingModal("share");
    const defFont = document.getElementById("taDefFont");
    try {
      const savedFs = parseFloat(localStorage.getItem("sika_ta_fontsize") || "");
      if (savedFs >= 8 && savedFs <= 96) st.fontSize = savedFs;
    } catch {
    }
    if (defFont) defFont.value = String(st.fontSize);
    function setFontSize(fs) {
      const val = clamp(Math.round(Number(fs) * 2) / 2, 8, 96);
      if (!Number.isFinite(val)) return;
      st.fontSize = val;
      try {
        localStorage.setItem("sika_ta_fontsize", String(val));
      } catch {
      }
      if (defFont) defFont.value = String(val);
      const sel = st.drawings.find((x) => x.id === st.selectedId);
      if (sel && TEXT_TYPES.has(sel.type) && !st.lockAll && !sel.locked) {
        pushHist();
        sel.fontSize = val;
        saveLocal();
        host.requestPaint(true);
      }
      updateStyleBar();
    }
    if (defFont) {
      defFont.onclick = (ev) => ev.stopPropagation();
      defFont.onchange = () => setFontSize(defFont.value);
    }
    const selFont = document.getElementById("taFontSize");
    if (selFont) {
      selFont.onclick = (ev) => ev.stopPropagation();
      selFont.onchange = () => setFontSize(selFont.value);
    }
    document.getElementById("bCloseBk").onclick = () => bkModal.classList.remove("on");
    bkModal.onclick = (e) => {
      if (e.target === bkModal) bkModal.classList.remove("on");
    };
    document.getElementById("bkTabs").addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (b) setBkTab(b.dataset.btab);
    });
    document.getElementById("bkGenerateBtn").onclick = genBooking;
    document.getElementById("bkCopyCodeBtn").onclick = () => lastGenerated && copyTxt(lastGenerated.displayCode, `Copied ${lastGenerated.displayCode}`);
    document.getElementById("bkCopyLinkBtn").onclick = () => lastGenerated && copyTxt(lastGenerated.shareUrl, "Copied Share Link!");
    document.getElementById("bkCopyOfflineBtn").onclick = () => lastGenerated && copyTxt(lastGenerated.portableCode, "Copied Offline SX71.…!");
    document.getElementById("bkLookupBtn").onclick = () => lookupBk(document.getElementById("bkLoadInput").value, false);
    document.getElementById("bkRefreshRecent").onclick = loadRecent;
    document.addEventListener("click", () => closeFlyout());
    renderRail();
  }
  return {
    init,
    renderOverlay,
    handlePointerDown,
    handlePointerMove,
    handlePointerUp,
    cancelTransient: () => {
      drag = null;
    },
    handleDblClick: () => {
      if (st.draft?.type === "path" && st.draft.points.length >= 3) {
        st.draft.points.pop();
        finalizeDraft();
        return true;
      }
      return false;
    },
    handleContextMenu: () => {
      if (st.draft?.type === "path" && st.draft.points.length >= 2) {
        finalizeDraft();
        return true;
      }
      if (st.draft || st.measure) {
        st.draft = st.measure = null;
        host.requestPaint(true);
        return true;
      }
      return false;
    },
    handleKeyDown,
    onChartSnapshot,
    setTool,
    openBookingModal,
    getCount: () => st.drawings.length,
    getStateSummary: () => ({ count: st.drawings.length, auto: st.drawings.filter((d) => d.auto).length, locked: st.lockAll, hidden: st.hideAll, mag: st.magnet, tool: st.tool })
  };
})();

// src/frontend/js/tokens.js
var SCHEMES = { tv: "TV", bn: "Binance", bo: "Colors: Blue/Orange" };
var TYPES = { candle: "Candles", hollow: "Hollow", line: "Line", area: "Area" };
var EMA_PALETTE = ["#38bdf8", "#f0b54a", "#e48ad0", "#cfd3da", "#38c6e0", "#e48ad0", "#a3e635", "#fb923c"];
var LEGACY_EMA_COLORS = { "#fbbf24": "#f0b54a", "#fb7185": "#e48ad0", "#a78bfa": "#cfd3da" };
var LIGHT_COLOR_MAP = { "#f0b54a": "#b45f0a", "#e48ad0": "#a8327f", "#cfd3da": "#475569", "#38c6e0": "#0891b2", "#38bdf8": "#0284c7", "#a3e635": "#4d7c0f", "#fb923c": "#c2410c" };
function withAlpha(color, alpha) {
  const a = Number(alpha);
  const txt = String(color == null ? "" : color).trim();
  if (!Number.isFinite(a)) return txt;
  const al = Math.round(Math.max(0, Math.min(1, a)) * 1e3) / 1e3;
  const h3 = /^#([0-9a-f]{3})$/i.exec(txt);
  if (h3) {
    const r = parseInt(h3[1][0] + h3[1][0], 16), g = parseInt(h3[1][1] + h3[1][1], 16), b = parseInt(h3[1][2] + h3[1][2], 16);
    return `rgba(${r},${g},${b},${al})`;
  }
  const h6 = /^#([0-9a-f]{6})$/i.exec(txt);
  if (h6) {
    const n = parseInt(h6[1], 16);
    return `rgba(${n >> 16 & 255},${n >> 8 & 255},${n & 255},${al})`;
  }
  const rgb = /^rgba?\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*[0-9.]+)?\s*\)$/i.exec(txt);
  if (rgb) return `rgba(${rgb[1]},${rgb[2]},${rgb[3]},${al})`;
  return txt || `rgba(125,133,151,${al})`;
}

// src/frontend/js/chat.js
function mdInline(raw) {
  let x = esc(raw);
  x = x.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  x = x.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  x = x.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
  x = x.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  x = x.replace(/(^|[\s(])_([^_\n]+)_(?=$|[\s).,;:!?])/g, "$1<em>$2</em>");
  return x;
}
function mdToHtml(raw) {
  const lines = String(raw ?? "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let para = [], list = null, inCode = false, code = [];
  const flushPara = () => {
    if (para.length) {
      out.push("<p>" + para.map(mdInline).join("<br>") + "</p>");
      para = [];
    }
  };
  const closeList = () => {
    if (list) {
      out.push("</" + list + ">");
      list = null;
    }
  };
  for (const line of lines) {
    const t = line.trim();
    if (/^```/.test(t)) {
      flushPara();
      closeList();
      if (inCode) {
        out.push("<pre><code>" + esc(code.join("\n")) + "</code></pre>");
        code = [];
        inCode = false;
      } else inCode = true;
      continue;
    }
    if (inCode) {
      code.push(line);
      continue;
    }
    if (!t) {
      flushPara();
      closeList();
      continue;
    }
    const h = t.match(/^#{1,4}\s+(.+)/);
    if (h) {
      flushPara();
      closeList();
      out.push('<div class="md-h">' + mdInline(h[1]) + "</div>");
      continue;
    }
    const ul = t.match(/^[-*\u2022]\s+(.+)/);
    if (ul) {
      flushPara();
      if (list !== "ul") {
        closeList();
        out.push("<ul>");
        list = "ul";
      }
      out.push("<li>" + mdInline(ul[1]) + "</li>");
      continue;
    }
    const ol = t.match(/^\d+[.)]\s+(.+)/);
    if (ol) {
      flushPara();
      if (list !== "ol") {
        closeList();
        out.push("<ol>");
        list = "ol";
      }
      out.push("<li>" + mdInline(ol[1]) + "</li>");
      continue;
    }
    if (/^([-*_]){3,}$/.test(t)) {
      flushPara();
      closeList();
      out.push("<hr>");
      continue;
    }
    closeList();
    para.push(t);
  }
  if (inCode) out.push("<pre><code>" + esc(code.join("\n")) + "</code></pre>");
  flushPara();
  closeList();
  return out.join("");
}
function chatTime(ms) {
  return ms ? new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
}

// src/frontend/js/risk.js
var _RI_NF = /* @__PURE__ */ new Map();
function riFmt(v, digits = 1) {
  const d = Math.max(0, Math.min(8, Number(digits) || 0));
  let nf = _RI_NF.get(d);
  if (!nf) {
    nf = new Intl.NumberFormat("en-US", { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: true });
    _RI_NF.set(d, nf);
  }
  return nf.format(Number(v));
}
var riskHideUsd = false;
function setRiskHideUsd(v) {
  riskHideUsd = !!v;
}
function riNum(v, digits = 1, suffix = "") {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "–";
  return riFmt(Number(v), digits) + suffix;
}
function riSigned(v, digits = 1, suffix = "%") {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "–";
  const n = Number(v);
  return (n > 0 ? "+" : "") + riFmt(n, digits) + suffix;
}
function riUsd(v, digits = 0) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "–";
  const n = Number(v), sign = n < 0 ? "-" : "";
  return sign + "$" + Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 0, maximumFractionDigits: digits });
}
function riBp(v) {
  if (v == null || v === "" || !Number.isFinite(Number(v))) return "–";
  const n = Number(v);
  return (n > 0 ? "+" : "") + riFmt(n, 1) + " bp";
}
function riFlow(v) {
  return String(v || "unknown").replace(/_/g, " ");
}
function riRowSnapshot(m) {
  if (!m || typeof m !== "object") return null;
  return {
    coin: m.coin,
    tier: m.tier,
    ret4h: m["ret%"],
    resid4h: m["resid%"],
    z: m.z,
    volZ: m.volZ,
    oi1b: m["oi1b%"],
    oi3b: m["oi3b%"],
    fund_bp: m.fund_bp,
    flow: m.flow
  };
}
function riWhyCardMd(raw) {
  return String(raw ?? "").replace(/^(\s*[-*\u2022]\s*)(Driver|Flow Type|BTC Link|Risk Trap)(\s*:)/gm, "$1**$2**$3");
}
function riDispUsd(v, digits = 0) {
  return riskHideUsd ? "•••" : riUsd(v, digits);
}
function riMaskUsdText(s) {
  return String(s ?? "").replace(/-?\$\s?[\d,]+(?:\.\d+)?/g, "•••");
}
function riParsePositions(text) {
  const raw = String(text || "").trim();
  if (!raw) return { ok: false, error: "Enter at least one position, e.g. BTC: 5000, ETH: -3000." };
  let obj = null;
  if (raw.startsWith("{")) {
    try {
      obj = JSON.parse(raw);
    } catch {
      return { ok: false, error: "Invalid JSON positions object." };
    }
  }
  if (!obj) {
    obj = {};
    const parts = raw.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);
    for (const part of parts) {
      const m = part.match(/^([A-Za-z0-9/_-]+)\s*[:=\s]\s*([+-]?\$?[\d,]+(?:\.\d+)?)$/);
      if (!m) return { ok: false, error: `Could not parse "${part}". Use COIN: signed USD (e.g. BTC: 5000).` };
      const val = Number(m[2].replace(/[$,]/g, ""));
      if (!Number.isFinite(val)) return { ok: false, error: `Invalid notional for ${m[1]}.` };
      obj[m[1]] = val;
    }
  }
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return { ok: false, error: "Positions must be COIN → signed USD." };
  const keys = Object.keys(obj);
  if (keys.length > 30) return { ok: false, error: "Too many positions (max 30)." };
  const out = {};
  let count = 0;
  for (const k of keys) {
    const v = obj[k];
    if (typeof v === "boolean" || v == null || v === "" || !Number.isFinite(Number(v))) return { ok: false, error: `Invalid notional for ${k}.` };
    const n = Number(v);
    const sym = String(k).trim().toUpperCase();
    if (!sym) return { ok: false, error: "Empty ticker key." };
    if (Math.abs(n) > 1e15) return { ok: false, error: `Notional too large for ${sym}.` };
    if (n !== 0) {
      out[sym] = (out[sym] || 0) + n;
      count++;
    }
  }
  if (!count) return { ok: false, error: "Include at least one non-zero position." };
  return { ok: true, positions: out };
}
function riTrickClass(t) {
  const s = String(t || "");
  if (s.includes("danger") || s.includes("breaching")) return "danger";
  if (s.includes("Fake diversification") || s.includes("Hidden risk hog") || s.includes("Prop/margin")) return "warn";
  return "";
}

// src/frontend/js/media.js
(() => {
  "use strict";
  const bar = document.getElementById("benBar");
  if (!bar) return;
  const $ = (id) => document.getElementById(id);
  const CFG_KEY = "sika_ben_cfg_v1";
  const BOT_KEY = "sika_ben_bot_v1";
  const BG_KEY = "sika_ben_bg_v1";
  const DEF = { botS: 0.92, botX: 78, starX: 50, speed: 0.8, vibe: "groove", showBrand: true, cutTol: 224 };
  const QUOTES = ["sika_x7 × btc_lord", "WEB 3.0 READY ⚡", "AI BLOCKCHAIN 🧠", "Akwaaba! 🇬🇭", "Risk First, Chale!"];
  const PLACEHOLDER_SVG = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 240"><defs><linearGradient id="gK" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fcd116"/><stop offset=".5" stop-color="#ce1126"/><stop offset="1" stop-color="#006b3f"/></linearGradient></defs><rect x="28" y="66" width="24" height="50" rx="12" fill="#1e293b" stroke="#38bdf8" stroke-width="4"/><rect x="168" y="66" width="24" height="50" rx="12" fill="#1e293b" stroke="#38bdf8" stroke-width="4"/><ellipse cx="110" cy="88" rx="64" ry="52" fill="#f8fafc" stroke="#0f172a" stroke-width="5"/><path d="M52 60 Q110 20 168 60 L162 42 Q110 8 58 42 Z" fill="url(#gK)" stroke="#0f172a" stroke-width="4"/><rect x="64" y="64" width="92" height="50" rx="22" fill="#0b0f19" stroke="#38bdf8" stroke-width="2.5"/><path d="M80 88 Q92 72 104 88" fill="none" stroke="#38bdf8" stroke-width="6" stroke-linecap="round"/><path d="M116 88 Q128 72 140 88" fill="none" stroke="#38bdf8" stroke-width="6" stroke-linecap="round"/><path d="M62 142 L158 142 L172 204 L48 204 Z" fill="url(#gK)" stroke="#0f172a" stroke-width="5"/><rect x="60" y="202" width="44" height="24" rx="10" fill="#f8fafc" stroke="#0f172a" stroke-width="4"/><rect x="116" y="202" width="44" height="24" rx="10" fill="#f8fafc" stroke="#0f172a" stroke-width="4"/></svg>'
  );
  let cfg = { ...DEF };
  try {
    Object.assign(cfg, JSON.parse(localStorage.getItem(CFG_KEY) || "{}"));
  } catch (e) {
  }
  const saveCfg = () => {
    try {
      localStorage.setItem(CFG_KEY, JSON.stringify(cfg));
    } catch (e) {
    }
  };
  const cv = $("benFlagCv");
  const imgEl = $("benBotImg");
  const bubble = $("benBubble");
  const anchor = $("benBotAnchor");
  const pop = $("benPop");
  const gear = $("benGear");
  const state = {
    mode: "flag",
    feedMode: "all",
    feedLoaded: false,
    videos: [],
    brief: null,
    coinDismissed: false,
    coinSymbol: "",
    currentVideo: null,
    usage: null,
    busy: false,
    music: { queue: [], index: -1, playing: false, query: "", loading: false },
    stationsLoaded: false,
    stations: [
      { id: "lofi", label: "Lofi", query: "lofi hip hop beats to relax and study" },
      { id: "highlife", label: "Highlife", query: "Ghana highlife music mix" },
      { id: "afrobeats", label: "Afrobeats", query: "afrobeats hits playlist" },
      { id: "amapiano", label: "Amapiano", query: "amapiano mix" },
      { id: "gospel", label: "Gospel", query: "Ghana gospel worship songs" },
      { id: "jazz", label: "Jazz", query: "smooth jazz cafe music" }
    ]
  };
  function ytPause(frameId) {
    const f = $(frameId);
    if (!f || !f.contentWindow) return;
    try {
      f.contentWindow.postMessage(JSON.stringify({ event: "command", func: "pauseVideo", args: [] }), "*");
    } catch (e) {
    }
  }
  const AudioBus = {
    current: "",
    pauseAll(reason) {
      if (reason !== "video") ytPause("benVidFrame");
      if (reason !== "music") ytPause("benMusFrame");
    },
    claim(kind) {
      this.pauseAll(kind);
      this.current = kind || "";
    }
  };
  globalThis.SikaAudioBus = {
    pauseAll(reason) {
      AudioBus.pauseAll(reason);
    },
    claim(kind) {
      AudioBus.claim(kind);
    },
    current() {
      return AudioBus.current;
    }
  };
  const esc2 = (v) => String(v == null ? "" : v).replace(/[&<>"']/g, (m) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[m]);
  const toastLocal = (msg) => {
    const t2 = document.getElementById("toast");
    if (!t2) return;
    t2.textContent = String(msg || "");
    t2.classList.add("on");
    clearTimeout(toastLocal._t);
    toastLocal._t = setTimeout(() => t2.classList.remove("on"), 3200);
  };
  const reduceMotion = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const flagExposure = () => document.documentElement.dataset.comfort === "1" ? 0.8 : document.documentElement.dataset.theme === "light" ? 1 : 0.84;
  function createFlagShader(canvas) {
    let gl = null;
    try {
      gl = canvas.getContext("webgl", { alpha: false, antialias: true, powerPreference: "low-power" }) || canvas.getContext("experimental-webgl");
    } catch (e) {
      gl = null;
    }
    if (!gl) return null;
    const vertSrc = `
      attribute vec2 aPos;
      varying vec2 vUv;
      void main() {
        vUv = vec2(aPos.x * 0.5 + 0.5, 0.5 - aPos.y * 0.5);
        gl_Position = vec4(aPos, 0.0, 1.0);
      }
    `;
    const fragSrc = `
      #ifdef GL_FRAGMENT_PRECISION_HIGH
        precision highp float;
      #else
        precision mediump float;
      #endif
      varying vec2 vUv;
      uniform float uTime;
      uniform float uStarX;
      uniform float uExposure;
      uniform float uAspect;
      uniform vec2  uRes;

      // Exact 5-pointed star signed distance field (infinitely sharp at any resolution)
      float sdStar5(vec2 p, float r, float rf) {
        const vec2 k1 = vec2(0.809016994375, -0.587785252292);
        const vec2 k2 = vec2(-k1.x, k1.y);
        p.x = abs(p.x);
        p -= 2.0 * max(dot(k1, p), 0.0) * k1;
        p -= 2.0 * max(dot(k2, p), 0.0) * k2;
        p.x = abs(p.x);
        p.y -= r;
        vec2 ba = rf * vec2(-k1.y, k1.x) - vec2(0.0, 1.0);
        float h = clamp(dot(p, ba) / dot(ba, ba), 0.0, r);
        return length(p - ba * h) * sign(p.y * ba.x - p.x * ba.y);
      }

      // Two broad wave layers (~6s cycle), pinned at the pole.
      float waveH(vec2 uv, float t) {
        float a = uv.x * 5.2  + uv.y * 1.9 - t * 1.0;
        float b = uv.x * 9.2  - uv.y * 2.6 - t * 1.45 + 1.1;
        float wind = mix(0.2, 1.0, smoothstep(0.05, 0.8, uv.x));
        return (sin(a) * 0.62 + sin(b) * 0.38) * wind;
      }

      void main() {
        float eps = 0.0035;
        float h0 = waveH(vUv, uTime);
        float hx = waveH(vUv + vec2(eps, 0.0), uTime);
        float hy = waveH(vUv + vec2(0.0, eps), uTime);
        float dzdx = (hx - h0) / eps;
        float dzdy = (hy - h0) / eps;
        vec3 N = normalize(vec3(-dzdx * 0.13, -dzdy * 0.11, 1.0));

        vec2 uv = vec2(
          vUv.x + dzdx * 0.0020,
          clamp(0.09 + vUv.y * 0.82 + h0 * 0.035, 0.0, 1.0)
        );

        vec3 cRed   = vec3(0.84, 0.055, 0.14);
        vec3 cGold  = vec3(0.99, 0.82,  0.075);
        vec3 cGreen = vec3(0.00, 0.45,  0.25);
        vec3 cBlack = vec3(0.025, 0.028, 0.036);

        float aaY = max(0.0015, 1.25 / max(1.0, uRes.y));
        float m1 = smoothstep(0.3333 - aaY, 0.3333 + aaY, uv.y);
        float m2 = smoothstep(0.6667 - aaY, 0.6667 + aaY, uv.y);
        vec3 base = mix(cRed, cGold, m1);
        base = mix(base, cGreen, m2);

        vec2 sp = vec2((uv.x - uStarX) * uAspect, -(uv.y - 0.5));
        float sd = sdStar5(sp, 0.155, 0.381966);
        float aaS = max(0.0015, 1.5 / max(1.0, uRes.y));
        float starMask = 1.0 - smoothstep(-aaS, aaS, sd);
        base = mix(base, cBlack, starMask);

        vec3 L = normalize(vec3(-0.46, -0.34, 0.82));
        float diff = clamp(dot(N, L), 0.0, 1.0);
        float shade = 0.80 + 0.24 * diff + 0.05 * h0;
        vec3 col = base * shade * uExposure;
        gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
      }
    `;
    function compile(type, src) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        try {
          console.warn("[btc_lord flag WebGL]", gl.getShaderInfoLog(sh));
        } catch (e) {
        }
        return null;
      }
      return sh;
    }
    const vs = compile(gl.VERTEX_SHADER, vertSrc);
    const fs = compile(gl.FRAGMENT_SHADER, fragSrc);
    if (!vs || !fs) return null;
    const prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) return null;
    gl.useProgram(prog);
    const buf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const aPos = gl.getAttribLocation(prog, "aPos");
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);
    const uTime = gl.getUniformLocation(prog, "uTime");
    const uStarX = gl.getUniformLocation(prog, "uStarX");
    const uExposure = gl.getUniformLocation(prog, "uExposure");
    const uAspect = gl.getUniformLocation(prog, "uAspect");
    const uRes = gl.getUniformLocation(prog, "uRes");
    return {
      resize(w, h) {
        const dpr = Math.min(window.devicePixelRatio || 1, 2.25);
        const cw = Math.max(1, Math.round(w * dpr));
        const ch = Math.max(1, Math.round(h * dpr));
        if (canvas.width !== cw || canvas.height !== ch) {
          canvas.width = cw;
          canvas.height = ch;
        }
        gl.viewport(0, 0, canvas.width, canvas.height);
      },
      render(timeSec, starXPct, exposure) {
        gl.useProgram(prog);
        gl.uniform1f(uTime, timeSec);
        gl.uniform1f(uStarX, starXPct / 100);
        gl.uniform1f(uExposure, exposure == null ? 0.84 : exposure);
        gl.uniform1f(uAspect, canvas.width / Math.max(1, canvas.height));
        gl.uniform2f(uRes, canvas.width, canvas.height);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
    };
  }
  let flagGL = null;
  try {
    flagGL = createFlagShader(cv);
  } catch (e) {
    flagGL = null;
  }
  let ctx2d = flagGL ? null : cv.getContext("2d");
  let flagVisible = true;
  cv.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    flagGL = null;
  }, false);
  cv.addEventListener("webglcontextrestored", () => {
    try {
      flagGL = createFlagShader(cv);
    } catch (e) {
      flagGL = null;
    }
    ctx2d = flagGL ? null : cv.getContext("2d");
    requestAnimationFrame(resizeFlag);
  }, false);
  if (typeof IntersectionObserver === "function") {
    try {
      new IntersectionObserver((entries) => {
        flagVisible = !!(entries[0] && entries[0].isIntersecting);
      }, { threshold: 0.01 }).observe(bar);
    } catch (e) {
    }
  }
  function paintFallbackFlag() {
    if (!ctx2d) return;
    const r = bar.getBoundingClientRect();
    if (r.width < 10 || r.height < 10) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cw = Math.round(r.width * dpr), ch = Math.round(r.height * dpr);
    if (cv.width !== cw || cv.height !== ch) {
      cv.width = cw;
      cv.height = ch;
    }
    const W = r.width, H = r.height;
    ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx2d.fillStyle = "#CE1126";
    ctx2d.fillRect(0, 0, W, H / 3 + 1);
    ctx2d.fillStyle = "#FCD116";
    ctx2d.fillRect(0, H / 3, W, H / 3 + 1);
    ctx2d.fillStyle = "#006B3F";
    ctx2d.fillRect(0, H * 2 / 3, W, H / 3 + 1);
    const cx = W * (cfg.starX / 100), cy = H / 2, R = Math.min(H / 2.35, H * 0.21), ri = R * 0.381966;
    ctx2d.fillStyle = "#08090B";
    ctx2d.beginPath();
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + i * (Math.PI / 5);
      const rad = i % 2 === 0 ? R : ri;
      const x = cx + Math.cos(a) * rad, y = cy + Math.sin(a) * rad;
      if (i === 0) ctx2d.moveTo(x, y);
      else ctx2d.lineTo(x, y);
    }
    ctx2d.closePath();
    ctx2d.fill();
    const g = ctx2d.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, "rgba(255,255,255,.10)");
    g.addColorStop(0.5, "rgba(0,0,0,0)");
    g.addColorStop(1, "rgba(0,0,0,.18)");
    ctx2d.fillStyle = g;
    ctx2d.fillRect(0, 0, W, H);
  }
  let t = 0, lastFrame = 0, lastRender = 0;
  function resizeFlag() {
    const r = bar.getBoundingClientRect();
    if (r.width < 10 || r.height < 10) return;
    if (flagGL) {
      flagGL.resize(r.width, r.height);
      flagGL.render(reduceMotion ? 0 : t, cfg.starX, flagExposure());
    } else {
      paintFallbackFlag();
    }
  }
  function frame(now) {
    requestAnimationFrame(frame);
    if (document.hidden || !flagVisible) return;
    if (bar.classList.contains("has-bg")) return;
    if (!bar.getClientRects().length) return;
    if (now - lastRender < 33) return;
    lastRender = now;
    const dt = Math.min(0.08, (now - lastFrame) / 1e3 || 0.016);
    lastFrame = now;
    const moodSpd = bar.dataset.mood === "hype" || bar.dataset.mood === "liq" ? 1.5 : bar.dataset.mood === "calm" ? 0.6 : 1;
    t += dt * cfg.speed * moodSpd;
    if (flagGL && !reduceMotion) flagGL.render(t, cfg.starX, flagExposure());
  }
  if (typeof ResizeObserver === "function") {
    try {
      new ResizeObserver(resizeFlag).observe(bar);
    } catch (e) {
    }
  }
  window.addEventListener("resize", () => requestAnimationFrame(resizeFlag), { passive: true });
  const sparkWrap = $("benSparks");
  if (sparkWrap) {
    const spCols = ["#38bdf8", "#fcd116", "#2fbb88", "#ffffff"];
    for (let i = 0; i < 9; i++) {
      const sp = document.createElement("i");
      const sz = 3 + i % 3 * 1.6;
      sp.style.cssText = `width:${sz}px;height:${sz}px;left:${10 + i * 10}%;bottom:${8 + i % 4 * 16}%;background:${spCols[i % spCols.length]};box-shadow:0 0 8px ${spCols[i % spCols.length]};--d:${3.2 + i % 4 * 0.7}s;--dl:${i * 0.42}s;--dx:${(i % 2 ? 1 : -1) * (10 + i * 2)}px;`;
      sparkWrap.appendChild(sp);
    }
  }
  let lastRawImg = null;
  function applyCutout(raw) {
    try {
      const maxH = 520;
      const sc = raw.naturalHeight > maxH ? maxH / raw.naturalHeight : 1;
      const w = Math.max(1, Math.round(raw.naturalWidth * sc));
      const h = Math.max(1, Math.round(raw.naturalHeight * sc));
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      const x = c.getContext("2d", { willReadFrequently: true });
      x.drawImage(raw, 0, 0, w, h);
      const id = x.getImageData(0, 0, w, h), d = id.data;
      if (d[3] < 200 || d[(w - 1) * 4 + 3] < 200 || d[(h - 1) * w * 4 + 3] < 200) {
        return c.toDataURL("image/png");
      }
      const tol = Number(cfg.cutTol) || 224;
      const isBg = (i) => {
        const r = d[i], g = d[i + 1], b = d[i + 2];
        return r >= tol && g >= tol && b >= tol && Math.max(r, g, b) - Math.min(r, g, b) <= 28;
      };
      const vis = new Uint8Array(w * h);
      const q = new Int32Array(w * h);
      let head = 0, tail = 0;
      const push = (px, py) => {
        const p = py * w + px;
        if (!vis[p] && isBg(p * 4)) {
          vis[p] = 1;
          q[tail++] = p;
        }
      };
      for (let i = 0; i < w; i++) {
        push(i, 0);
        push(i, h - 1);
      }
      for (let j = 0; j < h; j++) {
        push(0, j);
        push(w - 1, j);
      }
      while (head < tail) {
        const p = q[head++], px = p % w, py = p / w | 0;
        d[p * 4 + 3] = 0;
        if (px > 0) push(px - 1, py);
        if (px + 1 < w) push(px + 1, py);
        if (py > 0) push(px, py - 1);
        if (py + 1 < h) push(px, py + 1);
      }
      for (let py = 1; py < h - 1; py++) {
        for (let px = 1; px < w - 1; px++) {
          const p = py * w + px, i = p * 4;
          if (d[i + 3] === 0) continue;
          if (vis[p - 1] || vis[p + 1] || vis[p - w] || vis[p + w]) {
            const r = d[i], g = d[i + 1], b = d[i + 2];
            if (r > tol - 32 && g > tol - 32 && b > tol - 32 && Math.max(r, g, b) - Math.min(r, g, b) <= 30) {
              d[i + 3] = 72;
            }
          }
        }
      }
      x.putImageData(id, 0, 0);
      return c.toDataURL("image/png");
    } catch (e) {
      return null;
    }
  }
  function loadBotFromSrc(src, opts) {
    opts = opts || {};
    const raw = new Image();
    raw.onload = () => {
      lastRawImg = raw;
      const dataUrl = applyCutout(raw);
      if (dataUrl) {
        imgEl.src = dataUrl;
        if (opts.persist) {
          if (dataUrl.length <= 15e5) {
            try {
              localStorage.setItem(BOT_KEY, dataUrl);
            } catch (e) {
              toastLocal("Image saved for this session only (storage full)");
            }
          } else {
            toastLocal("Image is large — applied for this session only");
          }
        }
      } else {
        imgEl.src = raw.src;
      }
      if (opts.onDone) opts.onDone(true);
    };
    raw.onerror = () => {
      if (opts.onErr) opts.onErr();
      else imgEl.src = PLACEHOLDER_SVG;
    };
    raw.src = src;
  }
  function loadBotFile(file) {
    if (!file || !/^image\//.test(file.type || "")) {
      toastLocal("Drop an image file (png/jpg/webp)");
      return;
    }
    if (file.size > 6 * 1024 * 1024) {
      toastLocal("Image too large (max 6MB)");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => loadBotFromSrc(String(reader.result || ""), {
      persist: true,
      onErr: () => toastLocal("Could not read that image"),
      onDone: () => toastLocal("btc_lord image updated")
    });
    reader.readAsDataURL(file);
  }
  function initBotImage() {
    let saved = "";
    try {
      saved = localStorage.getItem(BOT_KEY) || "";
    } catch (e) {
      saved = "";
    }
    if (saved && /^data:image\//.test(saved)) {
      imgEl.src = saved;
      const raw = new Image();
      raw.onload = () => {
        lastRawImg = raw;
      };
      raw.src = saved;
      return;
    }
    loadBotFromSrc("/assets/btc_lord.png", {
      onErr: () => loadBotFromSrc("/assets/avatar.png", {
        onErr: () => {
          imgEl.src = PLACEHOLDER_SVG;
        }
      })
    });
  }
  function setBg(url) {
    const bg = $("benBgImg");
    if (!bg) return;
    if (url) {
      bg.src = url;
      bar.classList.add("has-bg");
    } else {
      bg.removeAttribute("src");
      bar.classList.remove("has-bg");
      requestAnimationFrame(resizeFlag);
    }
  }
  function loadBgFile(file) {
    if (!file || !/^image\//.test(file.type || "")) {
      toastLocal("Pick an image file (png/jpg/webp)");
      return;
    }
    if (file.size > 12 * 1024 * 1024) {
      toastLocal("Card image too large (max 12MB)");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const raw = new Image();
      raw.onload = () => {
        try {
          const maxW = 1400;
          const sc = Math.min(1, maxW / raw.naturalWidth);
          const c = document.createElement("canvas");
          c.width = Math.max(1, Math.round(raw.naturalWidth * sc));
          c.height = Math.max(1, Math.round(raw.naturalHeight * sc));
          c.getContext("2d").drawImage(raw, 0, 0, c.width, c.height);
          const url = c.toDataURL("image/jpeg", 0.86);
          if (url.length > 22e5) {
            toastLocal("Card image is too large — pick a smaller one");
            return;
          }
          try {
            localStorage.setItem(BG_KEY, url);
          } catch (e) {
            toastLocal("Card image applied (not saved: storage full)");
          }
          setBg(url);
          toastLocal("Card image updated");
        } catch (e) {
          toastLocal("Could not process that image");
        }
      };
      raw.onerror = () => toastLocal("Could not read that image");
      raw.src = String(reader.result || "");
    };
    reader.readAsDataURL(file);
  }
  function resetImages() {
    try {
      localStorage.removeItem(BOT_KEY);
      localStorage.removeItem(BG_KEY);
    } catch (e) {
    }
    setBg("");
    lastRawImg = null;
    imgEl.src = PLACEHOLDER_SVG;
    loadBotFromSrc("/assets/btc_lord.png", {
      onErr: () => loadBotFromSrc("/assets/avatar.png", { onErr: () => {
        imgEl.src = PLACEHOLDER_SVG;
      } })
    });
    toastLocal("Images reset to default flag + btc_lord");
  }
  bar.addEventListener("dragover", (e) => {
    e.preventDefault();
    bar.classList.add("drag-over");
  });
  bar.addEventListener("dragleave", () => bar.classList.remove("drag-over"));
  bar.addEventListener("drop", (e) => {
    e.preventDefault();
    bar.classList.remove("drag-over");
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadBotFile(f);
  });
  function liveMood() {
    const pc = document.getElementById("pc");
    const txt = pc ? String(pc.textContent || "").replace(/[^\d.+-]/g, "") : "";
    const n = parseFloat(txt);
    if (Number.isFinite(n)) return n > 0.05 ? "bull" : n < -0.05 ? "bear" : "groove";
    return "groove";
  }
  function applyCfg() {
    bar.style.setProperty("--bot-s", String(cfg.botS));
    bar.style.setProperty("--bot-x", cfg.botX + "%");
    bar.dataset.mood = cfg.vibe === "auto" ? liveMood() : cfg.vibe;
    bar.classList.toggle("no-brand", !cfg.showBrand);
    const setV = (id, txt) => {
      const el = $(id);
      if (el) el.textContent = txt;
    };
    const setI = (id, val) => {
      const el = $(id);
      if (el) el.value = String(val);
    };
    setI("benBrSize", cfg.botS);
    setV("benBvSize", Math.round(cfg.botS * 100) + "%");
    setI("benBrX", cfg.botX);
    setV("benBvX", cfg.botX + "%");
    setI("benBrStar", cfg.starX);
    setV("benBvStar", cfg.starX + "%");
    setI("benBrSpd", cfg.speed);
    setV("benBvSpd", Number(cfg.speed).toFixed(1) + "×");
    setI("benBrTol", cfg.cutTol);
    setV("benBvTol", String(cfg.cutTol));
    const bb = $("benBrBrand");
    if (bb) bb.checked = !!cfg.showBrand;
    document.querySelectorAll("#benMoods button").forEach((b) => b.classList.toggle("on", b.dataset.m === cfg.vibe));
    saveCfg();
  }
  const bindRange = (id, key, isNum) => {
    const el = $(id);
    if (el) el.addEventListener("input", () => {
      cfg[key] = isNum ? Number(el.value) : el.value;
      applyCfg();
    });
  };
  bindRange("benBrSize", "botS", true);
  bindRange("benBrX", "botX", true);
  bindRange("benBrStar", "starX", true);
  bindRange("benBrSpd", "speed", true);
  bindRange("benBrTol", "cutTol", true);
  const tolEl = $("benBrTol");
  if (tolEl) tolEl.addEventListener("change", () => {
    if (lastRawImg) loadBotFromSrc(lastRawImg.src, {});
  });
  const brandEl = $("benBrBrand");
  if (brandEl) brandEl.addEventListener("change", () => {
    cfg.showBrand = !!brandEl.checked;
    applyCfg();
  });
  document.querySelectorAll("#benMoods button").forEach((b) => {
    b.addEventListener("click", () => {
      cfg.vibe = b.dataset.m;
      applyCfg();
    });
  });
  if ($("benResetCfg")) $("benResetCfg").addEventListener("click", () => {
    cfg = { ...DEF };
    applyCfg();
    if (lastRawImg) loadBotFromSrc(lastRawImg.src, {});
    toastLocal("Flag settings reset");
  });
  if ($("benPickBot")) $("benPickBot").addEventListener("click", () => $("benBotFile").click());
  if ($("benPickBg")) $("benPickBg").addEventListener("click", () => $("benBgFile").click());
  if ($("benResetImg")) $("benResetImg").addEventListener("click", resetImages);
  if ($("benBotFile")) $("benBotFile").addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (f) loadBotFile(f);
    e.target.value = "";
  });
  if ($("benBgFile")) $("benBgFile").addEventListener("change", (e) => {
    const f = e.target.files && e.target.files[0];
    if (f) loadBgFile(f);
    e.target.value = "";
  });
  let quoteIdx = 0, bubTimer = null;
  if (anchor) {
    anchor.addEventListener("click", () => {
      anchor.classList.remove("hop");
      void anchor.offsetWidth;
      anchor.classList.add("hop");
      bubble.textContent = QUOTES[quoteIdx++ % QUOTES.length];
      bubble.classList.add("show");
      clearTimeout(bubTimer);
      bubTimer = setTimeout(() => bubble.classList.remove("show"), 2200);
    });
  }
  function positionPop() {
    if (!pop || !gear) return;
    if (window.innerWidth <= 680 || window.innerHeight <= 500 && window.innerWidth > window.innerHeight) {
      pop.style.top = "";
      pop.style.right = "";
      return;
    }
    const gr = gear.getBoundingClientRect();
    pop.style.top = Math.max(8, Math.min(window.innerHeight - 430, gr.bottom + 8)) + "px";
    pop.style.right = Math.max(8, window.innerWidth - gr.right) + "px";
  }
  if (gear && pop) {
    gear.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = pop.classList.toggle("open");
      gear.classList.toggle("open", open);
      if (open) positionPop();
    });
    document.addEventListener("click", (e) => {
      if (!pop.classList.contains("open")) return;
      if (!pop.contains(e.target) && e.target !== gear) {
        pop.classList.remove("open");
        gear.classList.remove("open");
      }
    });
    window.addEventListener("resize", () => {
      if (pop.classList.contains("open")) positionPop();
    }, { passive: true });
  }
  setInterval(() => {
    if (cfg.vibe === "auto") bar.dataset.mood = liveMood();
  }, 2500);
  async function benApi(path, opts) {
    opts = opts || {};
    const headers = new Headers(opts.headers || {});
    let key = "";
    try {
      key = sessionStorage.getItem(["sika_x7", "api", "key"].join("_")) || "";
    } catch (e) {
      key = "";
    }
    if (key) headers.set("X-API-Key", key);
    const res = await fetch(path, Object.assign({}, opts, { headers, cache: "no-store" }));
    let j = null;
    try {
      j = await res.json();
    } catch (e) {
      j = null;
    }
    if (res.status === 401) {
      try {
        const km = document.getElementById("keyModal");
        if (km) km.classList.add("on");
      } catch (e) {
      }
      throw new Error("API key required");
    }
    if (res.status === 429) throw new Error("Rate limited (429)");
    if (!res.ok) throw new Error(errTextFromBody(j, res.status));
    return j;
  }
  function updateExpandBtn() {
    const eb = $("benExpandBtn");
    if (!eb) return;
    const tab = globalThis.SikaDock && globalThis.SikaDock.getTab ? globalThis.SikaDock.getTab() : "";
    eb.classList.toggle("on", tab === "videos" || tab === "music");
    eb.title = "Open media dock";
    eb.setAttribute("aria-label", "Open media dock");
  }
  function openDockMedia(tab) {
    try {
      if (globalThis.SikaDock && globalThis.SikaDock.openTab && globalThis.SikaDock.getTab() !== tab) globalThis.SikaDock.openTab(tab);
    } catch (e) {
    }
  }
  let modeSyncing = false;
  function setMode(mode) {
    if (mode !== "flag" && mode !== "videos" && mode !== "music") mode = "flag";
    if (modeSyncing) return;
    modeSyncing = true;
    try {
      state.mode = mode;
      bar.dataset.mediaMode = mode;
      updateExpandBtn();
      if (mode === "videos") {
        syncCoinChip();
        openDockMedia("videos");
        if (!state.feedLoaded) loadFeed(state.feedMode);
      }
      if (mode === "music") {
        openDockMedia("music");
        if (!state.stationsLoaded) loadStations();
        renderStations();
        updateMusicStatus();
      }
      syncMusicTab();
      syncNowPlaying();
      requestAnimationFrame(resizeFlag);
    } finally {
      modeSyncing = false;
    }
  }
  function toggleExpand() {
    const tab = state.mode === "music" ? "music" : "videos";
    if (globalThis.SikaDock && globalThis.SikaDock.openTab) globalThis.SikaDock.openTab(tab);
    else setMode(tab);
  }
  function syncNowPlaying() {
    const strip = $("benPlayingStrip");
    if (!strip) return;
    let show = false, title = "", tab = "";
    const mq = state.music.queue;
    if (state.music.playing && state.music.index >= 0 && mq[state.music.index]) {
      show = true;
      title = mq[state.music.index].title || "—";
      tab = "music";
    } else if (state.currentVideo) {
      show = true;
      title = state.currentVideo.title || "—";
      tab = "videos";
    }
    strip.hidden = !show;
    strip.classList.toggle("on", show);
    strip.dataset.tab = tab;
    const tt = $("benPlayingTitle");
    if (tt) tt.textContent = title || "—";
  }
  const setVidStatus = (txt) => {
    const el = $("benVidStatus");
    if (el) el.textContent = String(txt || "");
  };
  const setVidBusy = (busy) => {
    ["benVidSearch", "benVidRefresh", "benVidFeedRefresh"].forEach((id) => {
      const el = $(id);
      if (el) el.disabled = !!busy;
    });
  };
  const updateUsage = (u) => {
    if (u) state.usage = u;
  };
  const chartCoin = () => String(globalThis.SikaChartContext && globalThis.SikaChartContext.symbol || "").toUpperCase();
  function syncCoinChip() {
    const chip = $("benVidCoinChip"), label = $("benVidCoinLabel");
    if (!chip || !label) return;
    const sym = chartCoin();
    if (sym !== state.coinSymbol) {
      state.coinSymbol = sym;
      state.coinDismissed = false;
    }
    label.textContent = sym || "All pairs";
    chip.hidden = !sym || state.coinDismissed;
  }
  syncCoinChip();
  if ($("benVidCoinClear")) $("benVidCoinClear").addEventListener("click", () => {
    state.coinDismissed = true;
    syncCoinChip();
  });
  function vidBadgeClass(v) {
    if (v.live) return "is-live";
    if (v.tag === "MUSIC") return "is-music";
    if (v.tag === "WEB") return "is-web";
    if (v.tag === "BRIEF") return "is-brief";
    return "";
  }
  const VALID_VID = /^[A-Za-z0-9_-]{11}$/;
  function setVidState(state2, message) {
    const pane = $("benVidPane"), grid = $("benVidGrid");
    if (pane) {
      if (state2 === "ready") delete pane.dataset.state;
      else pane.dataset.state = state2;
      if (state2 === "loading") pane.setAttribute("aria-busy", "true");
      else pane.removeAttribute("aria-busy");
    }
    if (!grid || state2 === "ready") return;
    const kind = state2 === "empty" ? "empty" : state2;
    const label = message || (state2 === "loading" ? "Loading videos…" : state2 === "offline" ? "Offline — reconnecting…" : state2 === "error" ? "Videos unavailable right now." : "No embeddable videos found yet.");
    if (state2 === "loading") {
      grid.innerHTML = '<div class="bv-empty" role="status" data-kind="loading"><span class="panel-spinner" aria-hidden="true"></span>' + esc2(label) + "</div>";
    } else {
      grid.innerHTML = '<div class="bv-empty" role="' + (state2 === "error" ? "alert" : "status") + '" data-kind="' + kind + '">' + esc2(label) + "</div>";
    }
  }
  function renderVideos(videos, emptyMsg) {
    const grid = $("benVidGrid");
    if (!grid) return;
    const list = (videos || []).filter((v) => v && VALID_VID.test(v.id || ""));
    if (!list.length) {
      setVidState("empty", emptyMsg || "No embeddable videos found yet.");
      return;
    }
    const pane = $("benVidPane");
    if (pane) delete pane.dataset.state;
    grid.innerHTML = list.map((v, i) => {
      const badge = v.live ? "LIVE" : v.tag === "WEB" ? "WEB" : v.dur || v.tag || "CLIP";
      const sub = [v.ch || "YouTube", v.age || ""].filter(Boolean).join(" · ");
      return '<div class="ben-vid" role="button" tabindex="0" data-vidx="' + i + '"><div class="ben-vid-th"><img loading="lazy" src="' + esc2(v.thumb || "") + '" alt="" referrerpolicy="no-referrer" /><span class="ben-vid-badge ' + vidBadgeClass(v) + '">' + esc2(badge) + '</span></div><div class="ben-vid-t"><div class="ben-vid-title">' + esc2(v.title || "Untitled") + '</div><div class="ben-vid-sub">' + esc2(sub) + "</div></div></div>";
    }).join("");
  }
  function briefSourceChips(links, sources) {
    links.replaceChildren();
    (sources || []).slice(0, 5).forEach((r) => {
      if (!r || !/^https?:\/\//i.test(String(r.url || ""))) return;
      const a = document.createElement("a");
      a.href = r.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.textContent = (r.title || r.domain || r.url) + (r.domain ? " · " + r.domain : "");
      links.appendChild(a);
    });
    if (!links.children.length) {
      const p = document.createElement("div");
      p.className = "ben-note";
      p.textContent = "No web sources returned.";
      links.appendChild(p);
    }
  }
  function renderBriefLoading() {
    const box = $("benVidBriefBox");
    if (!box) return;
    box.hidden = false;
    box.classList.remove("expanded");
    const meta = $("benVidBriefMeta"), ans = $("benVidBriefAnswer"), links = $("benVidBriefLinks");
    if (meta) meta.textContent = "Building…";
    if (ans) {
      ans.innerHTML = '<div class="bv-brief-skeleton" aria-hidden="true"><i></i><i></i><i></i><i></i></div>';
    }
    if (links) links.replaceChildren();
  }
  function renderBriefError() {
    const box = $("benVidBriefBox");
    if (!box) return;
    box.hidden = false;
    box.classList.remove("expanded");
    const meta = $("benVidBriefMeta"), ans = $("benVidBriefAnswer"), links = $("benVidBriefLinks");
    if (meta) meta.textContent = "Unavailable";
    if (ans) {
      ans.textContent = "Sika couldn't build a brief. Videos are still below.";
    }
    if (links) {
      links.replaceChildren();
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "ben-btn";
      retry.id = "benVidBriefRetry";
      retry.textContent = "Retry";
      retry.addEventListener("click", () => runVideoSearch({ fresh: false }));
      links.appendChild(retry);
    }
  }
  function renderBrief(brief) {
    const box = $("benVidBriefBox");
    if (!box) return;
    if (!brief || !brief.headline && !(brief.points || []).length) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.classList.remove("expanded");
    const meta = $("benVidBriefMeta"), ans = $("benVidBriefAnswer"), links = $("benVidBriefLinks");
    if (meta) meta.textContent = brief.as_of ? "as of " + String(brief.as_of).replace("T", " ").slice(0, 16) + " UTC" : "";
    if (ans) {
      ans.replaceChildren();
      const h = document.createElement("div");
      h.className = "bv-brief-headline";
      h.textContent = brief.headline || "Sika brief";
      ans.appendChild(h);
      if ((brief.points || []).length) {
        const ul = document.createElement("ul");
        ul.className = "bv-brief-points";
        (brief.points || []).slice(0, 5).forEach((pt) => {
          const li = document.createElement("li");
          li.textContent = String(pt || "");
          ul.appendChild(li);
        });
        ans.appendChild(ul);
      }
      if (brief.caveat) {
        const c = document.createElement("div");
        c.className = "bv-brief-caveat";
        c.textContent = brief.caveat;
        ans.appendChild(c);
      }
      const more = document.createElement("button");
      more.type = "button";
      more.className = "bv-brief-more";
      more.textContent = "Read more";
      more.addEventListener("click", () => {
        const open = box.classList.toggle("expanded");
        more.textContent = open ? "Show less" : "Read more";
      });
      ans.appendChild(more);
    }
    if (links) briefSourceChips(links, brief.sources || []);
  }
  function playVideo(v) {
    if (!v || !VALID_VID.test(v.id || "")) return;
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim("video");
    state.currentVideo = v;
    const f = $("benVidFrame");
    if (f) f.src = "https://www.youtube-nocookie.com/embed/" + v.id + "?autoplay=1&rel=0&modestbranding=1&playsinline=1&enablejsapi=1&origin=" + encodeURIComponent(location.origin);
    const ttl = $("benVidTitle");
    if (ttl) ttl.textContent = v.title || "";
    const ch = $("benVidChannel");
    if (ch) ch.textContent = v.ch || "YouTube";
    const pane = $("benVidPane");
    if (pane) pane.classList.add("playing");
    syncNowPlaying();
    openDockMedia("videos");
  }
  function stopVideo() {
    const f = $("benVidFrame");
    if (f) {
      try {
        f.removeAttribute("src");
      } catch (e) {
      }
    }
    const pane = $("benVidPane");
    if (pane) pane.classList.remove("playing");
    state.currentVideo = null;
    syncNowPlaying();
  }
  async function loadFeed(mode) {
    state.feedMode = mode;
    document.querySelectorAll(".bv-tabs [data-feed]").forEach((b) => {
      const on = b.dataset.feed === mode;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
    });
    setVidStatus("Loading desk feed…");
    setVidState("loading", "Loading desk feed…");
    try {
      const j = await benApi("/api/video/feed?mode=" + encodeURIComponent(mode) + "&limit=16");
      state.feedLoaded = true;
      state.videos = Array.isArray(j.videos) ? j.videos : [];
      updateUsage(j.usage);
      stopVideo();
      const hint = j.usage && !j.usage.yt_configured ? "Media search is not configured on the server yet." : "No " + (mode === "all" ? "desk" : mode) + " videos yet — press ↻ Refresh or search above.";
      renderVideos(state.videos, hint);
      setVidStatus(state.videos.length ? state.videos.length + " clip" + (state.videos.length === 1 ? "" : "s") + " · " + mode : "Empty desk feed");
    } catch (e) {
      state.feedLoaded = true;
      setVidState(navigator.onLine === false ? "offline" : "error", navigator.onLine === false ? "Offline — reconnecting…" : "Feed unavailable: " + e.message);
      setVidStatus(navigator.onLine === false ? "Offline" : "Feed failed");
    }
  }
  async function refreshFeed() {
    if (state.busy) return;
    state.busy = true;
    setVidBusy(true);
    setVidStatus("Refreshing desk feed…");
    try {
      const j = await benApi("/api/video/refresh", { method: "POST" });
      if (j && j.ok) toastLocal("Desk feed refreshed: " + (j.added || 0) + " videos");
      else if (j && j.reason) toastLocal("Desk refresh: " + mapErrorCode(j.reason, "failed. Try again shortly."));
    } catch (e) {
      toastLocal("Desk refresh failed: " + e.message);
    } finally {
      state.busy = false;
      setVidBusy(false);
    }
    state.feedLoaded = false;
    loadFeed(state.feedMode);
  }
  function srcLabel(src) {
    const s = String(src || "");
    if (!s || s === "none") return "none";
    return s.replace(/\+/g, " + ");
  }
  async function runVideoSearch(opts = {}) {
    if (state.busy) return;
    const qEl = $("benVidQuery");
    const q = (qEl && qEl.value || "").trim();
    syncCoinChip();
    const coin = state.coinDismissed ? "" : chartCoin();
    if (!q && !coin) {
      setVidStatus("Type a topic first");
      if (qEl) qEl.focus();
      return;
    }
    const wantBrief = !!($("benVidBrief") && $("benVidBrief").checked);
    state.busy = true;
    setVidBusy(true);
    setVidStatus(opts.fresh ? "Refreshing search…" : "Searching…");
    if (wantBrief) renderBriefLoading();
    try {
      const j = await benApi("/api/video/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: q, coin: coin || null, with_brief: wantBrief, force_youtube: !!opts.fresh, max_results: 8 })
      });
      stopVideo();
      state.videos = Array.isArray(j.videos) ? j.videos : [];
      renderVideos(state.videos, "No embeddable videos found for this query.");
      if (wantBrief) {
        if (j.brief && !j.brief.error) renderBrief(j.brief);
        else renderBriefError();
      } else {
        const box = $("benVidBriefBox");
        if (box) box.hidden = true;
      }
      updateUsage(j.usage);
      if (!state.videos.length && j.yt_error === "youtube_not_configured") {
        setVidStatus("Media search is not configured on the server.");
      } else {
        const note = j.yt_error ? " · search: " + mapErrorCode(j.yt_error, "temporarily unavailable") : "";
        setVidStatus(state.videos.length + " clip" + (state.videos.length === 1 ? "" : "s") + " · " + srcLabel(j.src) + (j.cached ? " (cached)" : "") + note);
      }
    } catch (e) {
      setVidStatus("Search failed: " + e.message);
      setVidState(navigator.onLine === false ? "offline" : "error", navigator.onLine === false ? "Offline — reconnecting…" : "Search failed: " + e.message);
      if (wantBrief) renderBriefError();
    } finally {
      state.busy = false;
      setVidBusy(false);
    }
  }
  function renderStations() {
    const wrap = $("benMusStations");
    if (!wrap) return;
    wrap.replaceChildren();
    state.stations.forEach((st) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "ben-btn";
      b.textContent = st.label || st.id || "Station";
      b.title = st.query || "";
      b.addEventListener("click", () => {
        const qi = $("benMusQuery");
        if (qi) qi.value = st.query || "";
        musicSearch(st.query || "");
      });
      wrap.appendChild(b);
    });
  }
  function updateMusicStatus(j) {
    const st = $("benMusStatus");
    if (!st || state.music.queue.length) return;
    st.classList.remove("err");
    if (j && j.yt_configured === false && j.web_configured === false) {
      st.textContent = "Music search is not configured on the server.";
    } else if (!st.textContent || /^Finding music/.test(st.textContent)) {
      st.textContent = "Pick a station or search a song.";
    }
  }
  async function loadStations() {
    state.stationsLoaded = true;
    try {
      const j = await benApi("/api/video/status");
      if (Array.isArray(j.stations) && j.stations.length) {
        state.stations = j.stations;
        renderStations();
      }
      updateUsage(j);
      updateMusicStatus(j);
    } catch (e) {
      renderStations();
    }
  }
  function syncMusicTab() {
    const tab = document.querySelector('[data-dock-tab="music"], [data-ben-mode="music"]');
    if (tab) tab.classList.toggle("playing", !!state.music.playing && state.mode !== "music");
  }
  function markQueue() {
    document.querySelectorAll("#benMusQueue .bm-q").forEach((el) => el.classList.toggle("on", Number(el.dataset.mi) === state.music.index));
  }
  function renderQueue() {
    const wrap = $("benMusQueue");
    if (!wrap) return;
    wrap.replaceChildren();
    state.music.queue.forEach((v, i) => {
      const row = document.createElement("div");
      row.className = "bm-q";
      row.dataset.mi = String(i);
      row.setAttribute("role", "button");
      row.tabIndex = 0;
      const th = document.createElement("img");
      th.className = "bm-q-th";
      th.loading = "lazy";
      th.referrerPolicy = "no-referrer";
      th.alt = "";
      if (v.thumb) th.src = v.thumb;
      const meta = document.createElement("div");
      meta.className = "bm-q-meta";
      const tt = document.createElement("span");
      tt.className = "bm-q-t";
      tt.textContent = v.title || "—";
      const ch = document.createElement("span");
      ch.className = "bm-q-ch";
      ch.textContent = v.ch || "";
      meta.append(tt, ch);
      const dur = document.createElement("span");
      dur.className = "bm-q-s";
      dur.textContent = v.dur || "";
      row.append(th, meta, dur);
      row.addEventListener("click", () => playMusicIndex(i));
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          playMusicIndex(i);
        }
      });
      wrap.appendChild(row);
    });
    markQueue();
  }
  function playMusicIndex(i) {
    const q = state.music.queue;
    if (!q.length) return;
    const n = (i % q.length + q.length) % q.length;
    const v = q[n];
    if (!v || !VALID_VID.test(v.id || "")) return;
    state.music.index = n;
    state.music.playing = true;
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim("music");
    const f = $("benMusFrame");
    if (f) {
      f.src = "https://www.youtube-nocookie.com/embed/" + v.id + "?autoplay=1&rel=0&modestbranding=1&playsinline=1&enablejsapi=1&origin=" + encodeURIComponent(location.origin);
    }
    const ttl = $("benMusTitle");
    if (ttl) ttl.textContent = v.title || "—";
    const ch = $("benMusChannel");
    if (ch) ch.textContent = v.ch || "";
    const mst = $("benMusStatus");
    if (mst) mst.textContent = "Now playing · " + (v.title || "—");
    const pl = $("benMusPlayer");
    if (pl) pl.hidden = false;
    const pane = $("benMusPane");
    if (pane) pane.classList.add("playing");
    const tg = $("benMusToggle");
    setIcon(tg, "pause", "Play / Pause");
    markQueue();
    syncMusicTab();
    syncNowPlaying();
  }
  function ytMusicCmd(func) {
    const f = $("benMusFrame");
    if (!f || !f.contentWindow || !f.getAttribute("src")) return;
    try {
      f.contentWindow.postMessage(JSON.stringify({ event: "command", func, args: [] }), "*");
    } catch (e) {
    }
  }
  function toggleMusic() {
    if (!state.music.queue.length) return;
    if (state.music.index < 0) {
      playMusicIndex(0);
      return;
    }
    state.music.playing = !state.music.playing;
    if (state.music.playing && globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim("music");
    ytMusicCmd(state.music.playing ? "playVideo" : "pauseVideo");
    const tg = $("benMusToggle");
    setIcon(tg, state.music.playing ? "pause" : "play", "Play / Pause");
    syncMusicTab();
    syncNowPlaying();
  }
  function stopMusic() {
    const f = $("benMusFrame");
    if (f) {
      try {
        f.removeAttribute("src");
      } catch (e) {
      }
    }
    state.music.playing = false;
    state.music.index = -1;
    const pl = $("benMusPlayer");
    if (pl) pl.hidden = true;
    const pane = $("benMusPane");
    if (pane) pane.classList.remove("playing");
    const ttl = $("benMusTitle");
    if (ttl) ttl.textContent = "—";
    const ch = $("benMusChannel");
    if (ch) ch.textContent = "";
    markQueue();
    syncMusicTab();
    syncNowPlaying();
    const st = $("benMusStatus");
    if (st) {
      st.classList.remove("err");
      st.textContent = "Stopped. Pick a station or search a song.";
    }
    if (state.mode === "music") setMode("flag");
  }
  async function musicSearch(query) {
    if (state.music.loading) return;
    const qi = $("benMusQuery");
    const q = String(query == null ? qi && qi.value || "" : query).trim();
    state.music.loading = true;
    const st = $("benMusStatus");
    if (st) {
      st.classList.remove("err");
      st.textContent = "Finding music…";
    }
    try {
      const j = await benApi("/api/video/music", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: q, max_results: 8 })
      });
      if (j && Array.isArray(j.videos) && j.videos.length) {
        playMusicResult(j, q);
      } else if (st) {
        st.classList.add("err");
        st.textContent = "Music: " + (j && j.error ? mapErrorCode(j.error, "search temporarily unavailable") : "no tracks found");
      }
    } catch (e) {
      if (st) {
        st.classList.add("err");
        st.textContent = navigator.onLine === false ? "Offline — reconnecting…" : "Music failed: " + e.message;
      }
      const pane = $("benMusPane");
      if (pane) pane.dataset.state = navigator.onLine === false ? "offline" : "error";
    } finally {
      state.music.loading = false;
    }
  }
  function playMusicResult(result, q) {
    const st = $("benMusStatus");
    if (!result || !Array.isArray(result.videos) || !result.videos.length) {
      setMode("music");
      if (st) {
        st.classList.add("err");
        st.textContent = "Music: " + (result && result.error ? mapErrorCode(result.error, "search temporarily unavailable") : "no tracks found");
      }
      return false;
    }
    const vids = result.videos.filter((v) => v && VALID_VID.test(v.id || ""));
    if (!vids.length) {
      setMode("music");
      if (st) {
        st.classList.add("err");
        st.textContent = "Music: no playable tracks found";
      }
      return false;
    }
    state.music.queue = vids;
    state.music.query = result.query || q || "";
    if (st) {
      st.classList.remove("err");
      st.textContent = vids.length + " track" + (vids.length === 1 ? "" : "s") + " · " + (result.src || "youtube");
    }
    renderQueue();
    setMode("music");
    playMusicIndex(0);
    openDockMedia("music");
    return true;
  }
  if ($("benPlayingStrip")) $("benPlayingStrip").addEventListener("click", () => {
    const strip = $("benPlayingStrip");
    openDockMedia(strip && strip.dataset.tab === "music" ? "music" : "videos");
  });
  if ($("benExpandBtn")) $("benExpandBtn").addEventListener("click", toggleExpand);
  if ($("benVidSearch")) $("benVidSearch").addEventListener("click", () => runVideoSearch({ fresh: false }));
  if ($("benVidRefresh")) $("benVidRefresh").addEventListener("click", () => runVideoSearch({ fresh: true }));
  if ($("benVidFeedRefresh")) $("benVidFeedRefresh").addEventListener("click", refreshFeed);
  if ($("benVidBack")) $("benVidBack").addEventListener("click", stopVideo);
  if ($("benMusBack")) $("benMusBack").addEventListener("click", stopMusic);
  document.querySelectorAll(".bv-tabs [data-feed]").forEach((b) => b.addEventListener("click", () => {
    state.feedLoaded = false;
    loadFeed(b.dataset.feed);
  }));
  if ($("benVidGrid")) {
    $("benVidGrid").addEventListener("click", (e) => {
      const card = e.target.closest(".ben-vid");
      if (!card) return;
      const v = state.videos[Number(card.dataset.vidx)];
      if (v) playVideo(v);
    });
    $("benVidGrid").addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const card = e.target.closest(".ben-vid");
      if (!card) return;
      e.preventDefault();
      const v = state.videos[Number(card.dataset.vidx)];
      if (v) playVideo(v);
    });
  }
  if ($("benVidQuery")) $("benVidQuery").addEventListener("keydown", (e) => {
    if (e.key === "Enter") runVideoSearch(false);
  });
  if ($("benMusGo")) $("benMusGo").addEventListener("click", () => musicSearch());
  if ($("benMusQuery")) $("benMusQuery").addEventListener("keydown", (e) => {
    if (e.key === "Enter") musicSearch();
  });
  if ($("benMusPrev")) $("benMusPrev").addEventListener("click", () => playMusicIndex(state.music.index - 1));
  if ($("benMusNext")) $("benMusNext").addEventListener("click", () => playMusicIndex(state.music.index + 1));
  if ($("benMusToggle")) $("benMusToggle").addEventListener("click", toggleMusic);
  if ($("benMusStop")) $("benMusStop").addEventListener("click", stopMusic);
  let savedBg = "";
  try {
    savedBg = localStorage.getItem(BG_KEY) || "";
  } catch (e) {
    savedBg = "";
  }
  if (savedBg && /^data:image\//.test(savedBg)) setBg(savedBg);
  initBotImage();
  applyCfg();
  renderStations();
  renderVideos([], "Open the desk feed with the tabs above, or search a topic.");
  setMode("flag");
  requestAnimationFrame(frame);
  requestAnimationFrame(resizeFlag);
  globalThis.SikaBenCard = {
    setMode,
    toggleExpand,
    openVideos() {
      setMode("videos");
    },
    openMusic() {
      setMode("music");
    },
    loadBotFile,
    flagEngine() {
      return flagGL ? "webgl" : "2d";
    },
    playMusicResult(result) {
      return playMusicResult(result);
    },
    attachChatPayload(j) {
      if (!j) return false;
      if (j.music && Array.isArray(j.music.videos) && j.music.videos.length) {
        playMusicResult(j.music);
        return true;
      }
      if (j.videos && Array.isArray(j.videos.videos) && j.videos.videos.length) {
        globalThis.SikaBenCard.showVideosResult(j.videos);
        return true;
      }
      return false;
    },
    showVideosResult(result) {
      if (!result || !Array.isArray(result.videos) || !result.videos.length) return;
      stopVideo();
      state.videos = result.videos;
      state.feedLoaded = true;
      renderVideos(state.videos, "No embeddable videos found.");
      renderBrief(null);
      const q = String(result.q || "").trim();
      const qi = $("benVidQuery");
      if (qi && q) qi.value = q.replace(/\bUSDT\b/i, "").trim();
      setMode("videos");
      openDockMedia("videos");
      setVidStatus("Found " + state.videos.length + " clip" + (state.videos.length === 1 ? "" : "s") + " · " + (result.src || "chat"));
    }
  };
})();

// src/frontend/js/ui.js
(function() {
  var q = function(s) {
    return document.querySelector(s);
  }, root = document.documentElement;
  document.addEventListener("error", function(e) {
    var i = e.target;
    if (i && i.tagName === "IMG" && !i.dataset.fb) {
      i.dataset.fb = "1";
      i.src = "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect width="48" height="48" rx="12" fill="#1f2228"/><path fill="#ee4b14" d="M24 8l8 8-8 8-8-8zM24 26l8 8-8 8-8-8z"/></svg>');
    }
  }, true);
  var ctr = function() {
    var on = q("#tfs button.on"), bar2 = q("#tfbar");
    if (on && bar2) bar2.scrollLeft = on.offsetLeft - (bar2.clientWidth - on.offsetWidth) / 2;
  };
  setTimeout(ctr, 400);
  setTimeout(ctr, 1500);
  var bar = q("#tfbar");
  if (bar) bar.addEventListener("click", function() {
    setTimeout(ctr, 80);
  });
})();

// src/frontend/js/security.js
(() => {
  "use strict";
  const btn = document.getElementById("benPqcBtn");
  const lbl = document.getElementById("benPqcLbl");
  const sheet = document.getElementById("benPqcSheet");
  const rowsEl = document.getElementById("benPqcRows");
  const noteEl = document.getElementById("benPqcNote");
  if (!btn || !sheet || !rowsEl || !noteEl || !lbl) return;
  const XRAY_PLAIN_KEY = "sikax7_risk_xray_form";
  const XRAY_SEALED_KEY = "sikax7_xray_pqc_v1";
  const getKey = () => {
    try {
      return sessionStorage.getItem(["sika_x7", "api", "key"].join("_")) || "";
    } catch {
      return "";
    }
  };
  async function secFetch(path, opts = {}) {
    const headers = new Headers(opts.headers || {});
    const k = getKey();
    if (k) headers.set("X-API-Key", k);
    const res = await fetch(path, { ...opts, headers, cache: "no-store" });
    let j = null;
    try {
      j = await res.json();
    } catch {
      j = null;
    }
    if (res.status === 401) throw new Error("API key required.");
    if (!res.ok) throw new Error(j && j.message || `Request failed (HTTP ${res.status}).`);
    return j;
  }
  function addRow(k, v) {
    const r = document.createElement("div");
    r.className = "bpq-row";
    const s = document.createElement("span");
    s.textContent = k;
    const b = document.createElement("b");
    b.textContent = v;
    r.append(s, b);
    rowsEl.appendChild(r);
  }
  function setPqcState(kind, msg) {
    sheet.dataset.state = kind;
    noteEl.dataset.kind = kind;
    if (msg) noteEl.textContent = msg;
    if (kind === "loading") {
      rowsEl.replaceChildren();
      addRow("Status", "Checking secure transport…");
    } else if (kind === "empty") {
      rowsEl.replaceChildren();
      addRow("Status", "No security data returned.");
    } else if (kind === "error" || kind === "offline") {
      rowsEl.replaceChildren();
      addRow("Status", kind === "offline" ? "Offline" : "Unavailable");
    }
  }
  function renderStatus(st) {
    setPqcState("ready", "");
    rowsEl.replaceChildren();
    const mode = String(st && st.transport_mode || "http");
    const available = !!(st && st.pqc_available);
    let state = "off";
    let label = "OFF";
    if (available) {
      if (mode === "pq_hybrid") {
        state = "pq";
        label = "PQ";
      } else if (mode === "local_http" || mode === "https") {
        state = "app";
        label = "PQ-APP";
      }
    }
    btn.dataset.state = state;
    lbl.textContent = label;
    const tLabel = mode === "pq_hybrid" ? `Hybrid PQ (${st && st.tls_group || "X25519MLKEM768"})` : mode === "https" ? "HTTPS (classical or proxy hidden)" : mode === "local_http" ? "Localhost HTTP (dev only)" : "Unencrypted HTTP";
    addRow("Transport", tLabel);
    addRow("Vault KEM", available ? "ML-KEM-768 + X25519 · AES-256-GCM" : "Unavailable");
    addRow("Signatures", available ? "ML-DSA-65 (FIPS 204)" : "Unavailable");
    addRow("Key ID", st && st.kid || "—");
    addRow("Keystore", st && st.keystore_encrypted ? "Encrypted at rest" : "Unencrypted dev file (0600)");
    addRow("Runtime", `${st && st.cryptography_version || "?"} · ${st && st.openssl_version || "?"}`);
    let hasSealed = false;
    try {
      hasSealed = !!localStorage.getItem(XRAY_SEALED_KEY);
    } catch {
      hasSealed = false;
    }
    noteEl.textContent = hasSealed ? "X-Ray positions are stored as an opaque HPKE ciphertext envelope." : 'Click "Seal X-Ray Vault" to replace plaintext localStorage positions with ML-KEM-768 ciphertext.';
  }
  async function refreshStatus() {
    if (!getKey()) {
      btn.dataset.state = "off";
      lbl.textContent = "LOCK";
      setPqcState("empty", "Set API key to inspect security status.");
      return;
    }
    setPqcState("loading", "Checking backend status…");
    try {
      renderStatus(await secFetch("/api/security/status"));
    } catch (e) {
      btn.dataset.state = "off";
      lbl.textContent = "OFF";
      setPqcState(navigator.onLine === false ? "offline" : "error", navigator.onLine === false ? "Offline — security status needs a connection." : e && e.message ? e.message : "Security status unavailable.");
    }
  }
  function placeSheet() {
    if (window.innerWidth <= 680 || window.innerHeight <= 500 && window.innerWidth > window.innerHeight) {
      sheet.style.top = "";
      sheet.style.right = "";
      return;
    }
    const r = btn.getBoundingClientRect();
    sheet.style.top = Math.max(8, Math.min(window.innerHeight - 360, r.bottom + 8)) + "px";
    sheet.style.right = Math.max(8, window.innerWidth - r.right) + "px";
  }
  function closeSheet() {
    sheet.hidden = true;
    btn.setAttribute("aria-expanded", "false");
  }
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const opening = sheet.hidden;
    sheet.hidden = !opening;
    btn.setAttribute("aria-expanded", String(opening));
    if (opening) {
      placeSheet();
      refreshStatus();
    }
  });
  const closeBtn = document.getElementById("benPqcClose");
  if (closeBtn) closeBtn.addEventListener("click", () => {
    closeSheet();
    btn.focus();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !sheet.hidden) closeSheet();
  });
  document.addEventListener("click", (e) => {
    if (!sheet.hidden && !sheet.contains(e.target) && !btn.contains(e.target)) closeSheet();
  });
  window.addEventListener("resize", () => {
    if (!sheet.hidden) placeSheet();
  }, { passive: true });
  window.addEventListener("offline", () => {
    if (!sheet.hidden) refreshStatus();
  });
  window.addEventListener("online", () => {
    if (!sheet.hidden) refreshStatus();
  });
  const lockBtn = document.getElementById("bpqLockXray");
  if (lockBtn) lockBtn.addEventListener("click", async () => {
    try {
      const plain = localStorage.getItem(XRAY_PLAIN_KEY);
      if (!plain || plain === "{}") {
        noteEl.textContent = "No plaintext X-Ray form found to seal.";
        return;
      }
      const env = await secFetch("/api/security/vault/seal", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ plaintext: plain, scope: "xray" })
      });
      localStorage.setItem(XRAY_SEALED_KEY, JSON.stringify(env));
      localStorage.removeItem(XRAY_PLAIN_KEY);
      noteEl.textContent = "X-Ray sealed with ML-KEM-768 + X25519; plaintext removed from localStorage.";
    } catch (e) {
      noteEl.textContent = e && e.message ? e.message : "Sealing failed.";
    }
  });
  const unlockBtn = document.getElementById("bpqUnlockXray");
  if (unlockBtn) unlockBtn.addEventListener("click", async () => {
    try {
      const raw = localStorage.getItem(XRAY_SEALED_KEY);
      if (!raw) {
        noteEl.textContent = "No sealed X-Ray vault found.";
        return;
      }
      const out = await secFetch("/api/security/vault/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ envelope: JSON.parse(raw), expected_scope: "xray" })
      });
      localStorage.setItem(XRAY_PLAIN_KEY, out.plaintext);
      window.dispatchEvent(new CustomEvent("sikax7-xray-vault-unlocked", { detail: { plaintext: out.plaintext } }));
      noteEl.textContent = "X-Ray decrypted into the form. Re-seal when finished.";
    } catch (e) {
      noteEl.textContent = e && e.message ? e.message : "Unlock failed.";
    }
  });
  const copyBtn = document.getElementById("bpqCopyPub");
  if (copyBtn) copyBtn.addEventListener("click", async () => {
    try {
      const pubs = await secFetch("/api/security/public-keys");
      await navigator.clipboard.writeText(JSON.stringify(pubs, null, 2));
      noteEl.textContent = "Public keys copied to clipboard.";
    } catch (e) {
      noteEl.textContent = e && e.message ? e.message : "Copy failed.";
    }
  });
  setTimeout(refreshStatus, 800);
})();

// src/frontend/js/app.js
(() => {
  const { IV, clamp, emaTV, calcMACD, boll, rsi, smaN, calcATR, calcVWAP, buildSmcContext } = SikaCore;
  const FP = SikaFootprintCore;
  const TA = SikaDrawings;
  const WSURL = "wss://fstream.binance.com/market/stream?streams=";
  const KEY_STORE = ["sika_x7", "api", "key"].join("_");
  function getApiKey() {
    try {
      return sessionStorage.getItem(KEY_STORE) || "";
    } catch {
      return "";
    }
  }
  function setApiKey(v) {
    try {
      if (v) sessionStorage.setItem(KEY_STORE, v);
      else sessionStorage.removeItem(KEY_STORE);
    } catch {
    }
  }
  function hideNewKey() {
    $("#newKeyOut").value = "";
    $("#newKeyBox").hidden = true;
  }
  function showKeyModal(msg) {
    const m = $("#keyModal");
    if (!m) return;
    hideNewKey();
    m.classList.add("on");
    $("#apiKeyInput").value = "";
    if (msg) toast(msg);
    setTimeout(() => {
      try {
        $("#apiKeyInput").focus();
      } catch {
      }
    }, 60);
  }
  function authHeaders(extra) {
    const h = new Headers(extra || {});
    const k = getApiKey();
    if (k) h.set("X-API-Key", k);
    return h;
  }
  async function apiFetch(path, opts = {}) {
    const isGet = !opts.method || opts.method === "GET";
    const ms = /\/risk\b/.test(path) ? 12e4 : /\/(chat|voice|judge|tts|terminal\/scan)/.test(path) ? 9e4 : path.includes("/terminal") ? 25e3 : 9e3;
    let res;
    for (let a = 0; ; a++) {
      const ac = new AbortController(), to = setTimeout(() => ac.abort(), ms);
      let sig = ac.signal;
      try {
        if (opts.signal) sig = AbortSignal.any([opts.signal, ac.signal]);
      } catch {
        sig = opts.signal || ac.signal;
      }
      try {
        res = await fetch(path, { ...opts, headers: authHeaders(opts.headers), cache: "no-store", signal: sig });
        clearTimeout(to);
        break;
      } catch (err) {
        clearTimeout(to);
        if (!isGet || a >= 1) throw new Error(err.name === "AbortError" ? "Request timed out" : err.message);
        await new Promise((r) => setTimeout(r, 350));
      }
    }
    if (res.status === 401) {
      setApiKey("");
      showKeyModal("Access key required (session only)");
      throw new Error("Access key required");
    }
    if (res.status === 429) throw new Error("Rate limited (429) - retry shortly");
    return res;
  }
  async function apiJson(path, opts = {}) {
    const r = await apiFetch(path, opts);
    let j = null;
    try {
      j = await r.json();
    } catch {
    }
    if (!r.ok) throw new Error(errTextFromBody(j, r.status));
    return j;
  }
  async function apiPost(path, body, opts = {}) {
    return apiJson("/api" + path, { ...opts, method: "POST", headers: { "Content-Type": "application/json", ...opts.headers || {} }, body: JSON.stringify(body || {}) });
  }
  const TFS = [["1m", "1m"], ["3m", "3m"], ["5m", "5m"], ["15m", "15m"], ["30m", "30m"], ["1h", "1H"], ["2h", "2H"], ["4h", "4H"], ["6h", "6H"], ["12h", "12H"], ["1d", "1D"], ["1w", "1W"], ["1M", "1M"]];
  const NICE_MULTS = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1e3, 2e3, 2500, 5e3, 1e4, 25e3, 5e4];
  const FP_LAYER_META = [["vaShade", "VA Shade"], ["poc", "POC Box"], ["imb", "Imbalance"], ["zones", "Stacked"], ["ua", "Unfinished"], ["badges", "DIV / ABS"], ["vp", "Session VP"], ["liqs", "Liqs"], ["smcUnderlay", "SMC Underlay"]];
  const store = {
    get() {
      try {
        return JSON.parse(localStorage.getItem("sikax7_v1") || localStorage.getItem("sikax_v7") || "{}");
      } catch {
        return {};
      }
    },
    set(v) {
      try {
        localStorage.setItem("sikax7_v1", JSON.stringify(v));
      } catch (e) {
        console.warn("Storage write failed:", e);
      }
    }
  };
  const DEFAULT_SMC_LAYERS = { sw: true, it: true, ob: true, fvg: true, eq: true, hl: true, pd: true };
  const DEFAULT_FP_LAYERS = { vaShade: true, poc: true, imb: true, zones: true, ua: true, badges: true, vp: true, liqs: true, smcUnderlay: false };
  const DEFAULT_SMC_CFG = { sw: 50, it: 5, eq: 3 };
  const DEFAULT_STATE = {
    sym: "BTCUSDT",
    tf: "4h",
    theme: "dark",
    scheme: "tv",
    type: "candle",
    vol: true,
    macd: true,
    rsi: false,
    boll: false,
    vwap: false,
    risk: false,
    benjamin: true,
    smc: true,
    sniper: false,
    comfort: false,
    tzMode: "local",
    hidePanels: false,
    showPulse: true,
    showCenter: true,
    fp: false,
    centerTab: "smc",
    taOn: false,
    fpMode: "ba",
    fpRatio: 3,
    fpMinVol: 0,
    fpStack: 3,
    fpVaPct: 68,
    fpBarW: 104,
    fpLayers: Object.assign({}, DEFAULT_FP_LAYERS),
    smcLayers: Object.assign({}, DEFAULT_SMC_LAYERS),
    smcCfg: Object.assign({}, DEFAULT_SMC_CFG),
    emas: [{ p: 20, c: "#f0b54a", on: true }, { p: 60, c: "#e48ad0", on: true }, { p: 200, c: "#cfd3da", on: false }],
    volEma: 20,
    macdCfg: [12, 26, 9],
    bw: 8.5,
    dockW: null
  };
  const S2 = Object.assign({}, DEFAULT_STATE, store.get());
  S2.sniper = false;
  S2.benjamin = true;
  S2.smc = true;
  if (!Array.isArray(S2.emas) || !S2.emas.length) S2.emas = DEFAULT_STATE.emas.map((e) => ({ ...e }));
  else {
    const clean = S2.emas.filter((e) => e && Number.isFinite(+e.p) && +e.p >= 1 && +e.p <= 1e3).map((e, i) => ({
      p: clamp(Math.round(+e.p), 1, 1e3),
      c: typeof e.c === "string" && /^#[0-9a-f]{3,8}$/i.test(e.c) ? e.c : EMA_PALETTE[i % EMA_PALETTE.length],
      on: e.on !== false
    }));
    S2.emas = clean.length ? clean : DEFAULT_STATE.emas.map((e) => ({ ...e }));
  }
  S2.emas = S2.emas.map((e) => ({ ...e, c: LEGACY_EMA_COLORS[String(e.c || "").toLowerCase()] || e.c }));
  if (!Array.isArray(S2.macdCfg) || S2.macdCfg.length !== 3) S2.macdCfg = [12, 26, 9];
  {
    const f = clamp(parseInt(S2.macdCfg[0], 10) || 12, 2, 200), s = clamp(parseInt(S2.macdCfg[1], 10) || 26, f + 1, 400), g = clamp(parseInt(S2.macdCfg[2], 10) || 9, 2, 100);
    S2.macdCfg = [f, s, g];
  }
  S2.smcLayers = Object.assign({}, DEFAULT_SMC_LAYERS, S2.smcLayers || {});
  S2.smcCfg = { sw: clamp(parseInt(S2.smcCfg?.sw, 10) || 50, 15, 150), it: clamp(parseInt(S2.smcCfg?.it, 10) || 5, 2, 25), eq: clamp(parseInt(S2.smcCfg?.eq, 10) || 3, 2, 15) };
  if (!S2.volEma || S2.volEma < 2 || S2.volEma > 500) S2.volEma = 20;
  S2.tzMode = S2.tzMode === "utc" ? "utc" : "local";
  if (!IV[S2.tf]) S2.tf = "4h";
  if (!TYPES[S2.type]) S2.type = "candle";
  if (!SCHEMES[S2.scheme]) S2.scheme = "tv";
  S2.bw = clamp(Number(S2.bw) || 8.5, 1.5, 60);
  S2.hidePanels = !!S2.hidePanels;
  S2.showPulse = S2.showPulse !== false;
  S2.showCenter = S2.showCenter !== false;
  S2.fabEdge = S2.fabEdge === "left" ? "left" : S2.fabEdge === "right" ? "right" : null;
  S2.fabYPct = Number.isFinite(+S2.fabYPct) && +S2.fabYPct > 0 ? +S2.fabYPct : null;
  S2.fp = false;
  S2.centerTab = "smc";
  S2.type = "candle";
  S2.taOn = !!S2.taOn;
  if (S2.taOn) S2.centerTab = "ta";
  S2.fpMode = ["ba", "bah", "delta", "vol"].includes(S2.fpMode) ? S2.fpMode : "ba";
  S2.fpRatio = clamp(Number(S2.fpRatio) || 3, 1.2, 10);
  S2.fpMinVol = Math.max(0, Number(S2.fpMinVol) || 0);
  S2.fpStack = clamp(Math.round(Number(S2.fpStack) || 3), 2, 8);
  S2.fpVaPct = clamp(Number(S2.fpVaPct) || 68, 50, 90);
  S2.fpLayers = Object.assign({}, DEFAULT_FP_LAYERS, S2.fpLayers || {});
  S2.fpBarW = clamp(Number(S2.fpBarW) || 104, 18, 220);
  S2.dockW = Number.isFinite(+S2.dockW) && +S2.dockW >= 320 && +S2.dockW <= 560 ? Math.round(+S2.dockW) : null;
  {
    const appEl = document.querySelector(".app");
    if (appEl && S2.dockW != null) appEl.style.setProperty("--dock-saved-w", S2.dockW + "px");
  }
  const save = () => store.set(S2);
  const $ = (s) => document.querySelector(s);
  const cv = $("#cv"), ctx = cv.getContext("2d");
  let candles = [], tick = {}, ws = null, dws = null, gen = 0, raf = 0, prevLast = null, C = {};
  let hx = null, hy = null, lastMsgTs = 0, lastPaintTs = 0, lastLg = "", pollBusy = false, loadingMore = false, noMore = false;
  let klinesMap = /* @__PURE__ */ new Map(), fpBarsMap = /* @__PURE__ */ new Map(), fpBars = [], fpCache = /* @__PURE__ */ new Map();
  let cvdTotal = 0, tpsQ = [];
  let fpPartialSince = /* @__PURE__ */ new Map();
  let FP_BF = { token: 0, barT: 0, loading: false, buffer: [] };
  let movers = [], depth = { b: [], a: [] }, tape = [], dTab = "movers";
  let fpStepAuto = true, fpStepMult = 50, fpAutoStepCand = 0, fpAutoStepSince = 0, lastFpRebuild = 0, clientInvFails = 0, lowNet = false;
  const meta = {
    symbol: "BTCUSDT",
    tf: "4h",
    tfSec: 14400,
    tickSpec: FP.parseUnit("0.1"),
    lotDecimals: 3,
    pricePrec: 1,
    last: 0,
    mark: 0,
    funding: 0,
    nextFunding: 0,
    hi24: 0,
    lo24: 0,
    qv24: 0,
    pct24h: 0,
    oi: null,
    oiDelta: 0,
    tps: 0,
    whaleUsd: 1e5,
    health: { dedupCount: 0, gapEvents: 0, invariantFailures: 0, parseErrors: 0, backfillErrors: 0, wsMarketReconnects: 0, wsPublicReconnects: 0, rateLimited: false, lastError: "", lastAggId: 0, lastMsgMs: 0 }
  };
  let loadOk = false, moreCooldownUntil = 0;
  const V = { off: 8, yman: false, yLo: 0, yHi: 1, fpFollow: true, fpLo: null, fpHi: null, fpRangeAt: 0, fpLastBarT: 0, fpUserAt: 0 };
  let lastDomPaint = 0, wheelBoostUntil = 0, lastScrollTs = 0, pxFlashAt = 0, pxFlashTimer = 0, lastDrawAt = 0, frameMs = 16;
  window.addEventListener("scroll", () => {
    lastScrollTs = performance.now();
  }, { passive: true, capture: true });
  function isInteracting() {
    const now = performance.now();
    return !!(drag || pinch || panAnim || now < wheelBoostUntil || now - lastScrollTs < 220);
  }
  let RNG = { lo: 0, hi: 1 }, moversData = [], moverTab = "abs";
  let CHAT_HISTORY = [], CHAT_BUSY = false, CHAT_LOADED = false, CHAT_ABORT = null, CHAT_LAST_ASK = "";
  let VOICE_STATUS = null, VOICE_WARMED = false, VOICE_BUSY = false, VOICE_REC = null, VOICE_STREAM = null;
  let VOICE_PREFS = (() => {
    try {
      return Object.assign(
        { language_mode: "gh_english", level: "beginner", voice: "male", autoSpeak: false },
        JSON.parse(localStorage.getItem("sikax7_voice_prefs") || "{}")
      );
    } catch {
      return { language_mode: "gh_english", level: "beginner", voice: "male", autoSpeak: false };
    }
  })();
  function saveVoicePrefs() {
    try {
      localStorage.setItem("sikax7_voice_prefs", JSON.stringify(VOICE_PREFS));
    } catch {
    }
  }
  function syncVoiceControls() {
    const lang = $("#sikaLang"), lvl = $("#sikaLevel"), vox = $("#sikaVoice"), auto = $("#sikaAutoSpeak");
    if (lang) lang.value = VOICE_PREFS.language_mode;
    if (lvl) lvl.value = VOICE_PREFS.level;
    if (vox) {
      const want = VOICE_PREFS.voice || "male";
      if (![...vox.options].some((o) => o.value === want)) {
        const opt = document.createElement("option");
        opt.value = want;
        opt.textContent = want === "male" ? "Male" : want.replace(/_/g, " ");
        vox.appendChild(opt);
      }
      vox.value = want;
    }
    if (auto) {
      auto.textContent = `Auto-Speak ${VOICE_PREFS.autoSpeak ? "ON" : "OFF"}`;
      auto.setAttribute("aria-pressed", VOICE_PREFS.autoSpeak ? "true" : "false");
      auto.classList.toggle("on", !!VOICE_PREFS.autoSpeak);
    }
  }
  function applyVoiceControlChange() {
    const lang = $("#sikaLang"), lvl = $("#sikaLevel"), vox = $("#sikaVoice");
    if (lang) VOICE_PREFS.language_mode = lang.value || "gh_english";
    if (lvl) VOICE_PREFS.level = lvl.value || "beginner";
    if (vox) VOICE_PREFS.voice = vox.value || "male";
    saveVoicePrefs();
    syncVoiceControls();
  }
  const VOICE_PLAY = { audio: null, queue: [], playing: false, token: 0, unlocked: false };
  function voiceAudioEl() {
    if (!VOICE_PLAY.audio) {
      const a = new Audio();
      a.preload = "auto";
      a.playsInline = true;
      a.setAttribute("playsinline", "");
      VOICE_PLAY.audio = a;
    }
    return VOICE_PLAY.audio;
  }
  function unlockVoiceAudio() {
    if (VOICE_PLAY.unlocked) return;
    const a = voiceAudioEl();
    try {
      a.muted = true;
      a.src = "data:audio/wav;base64,UklGRsQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YaAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
      const finish = () => {
        try {
          a.pause();
          a.currentTime = 0;
          a.removeAttribute("src");
        } catch {
        }
        try {
          a.muted = false;
        } catch {
        }
        VOICE_PLAY.unlocked = true;
      };
      const p = a.play();
      if (p && p.then) p.then(finish).catch(() => {
        try {
          a.muted = false;
        } catch {
        }
      });
      else finish();
    } catch {
      try {
        a.muted = false;
      } catch {
      }
    }
  }
  function stopVoicePlayback() {
    VOICE_PLAY.token++;
    VOICE_PLAY.queue = [];
    VOICE_PLAY.playing = false;
    const a = VOICE_PLAY.audio;
    if (!a) return;
    try {
      a.onended = null;
      a.pause();
      a.currentTime = 0;
    } catch {
    }
  }
  function playNextVoice() {
    if (VOICE_PLAY.playing || !VOICE_PLAY.queue.length) return;
    const a = voiceAudioEl();
    const url = VOICE_PLAY.queue.shift();
    const token = VOICE_PLAY.token;
    VOICE_PLAY.playing = true;
    try {
      a.onended = () => {
        if (token !== VOICE_PLAY.token) return;
        VOICE_PLAY.playing = false;
        playNextVoice();
      };
      a.src = url;
    } catch {
      VOICE_PLAY.playing = false;
      return;
    }
    a.play().catch(() => {
      if (token !== VOICE_PLAY.token) return;
      VOICE_PLAY.playing = false;
      VOICE_PLAY.queue.unshift(url);
      toast("Tap Replay to hear btc_lord");
    });
  }
  function setSpeechStatusText(txt, cls) {
    const el = $("#speechUrlStatus");
    if (!el) return;
    el.textContent = txt;
    el.style.color = cls === "ok" ? "var(--up)" : cls === "bad" ? "var(--dn)" : "var(--mut)";
  }
  async function saveSpeechSettings() {
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return;
    }
    const url = ($("#speechUrlIn") && $("#speechUrlIn").value || "").trim();
    const admin = ($("#speechAdminKey") && $("#speechAdminKey").value || "").trim();
    const headers = { "Content-Type": "application/json" };
    if (admin) headers["X-Admin-Key"] = admin;
    setSpeechStatusText("Saving…", "");
    try {
      const j = await apiJson("/api/sika/config", {
        method: "POST",
        headers,
        body: JSON.stringify({ speech_url: url || null })
      });
      if (!j.ok) throw new Error("save_failed");
      if ($("#speechAdminKey")) $("#speechAdminKey").value = "";
      if ($("#speechUrlIn")) $("#speechUrlIn").value = "";
      VOICE_STATUS = null;
      loadVoiceStatus().catch(() => {
      });
      setSpeechStatusText(j.speech_url_configured ? `Connected target: ${j.speech_host || "configured"}` : "Using server-configured speech service", "ok");
      toast("Speech server URL updated");
    } catch (err) {
      if (err.message === "Access key required") return;
      setSpeechStatusText("Save failed", "bad");
      toast(`Speech URL save failed: ${err.message === "bad admin key" ? "admin key required/invalid" : err.message}`);
    }
  }
  let VOICE_CHUNKS = [], VOICE_TIMER = 0, VOICE_STARTED = 0, VOICE_CANCEL = false;
  const VOICE_URLS = /* @__PURE__ */ new Set();
  let WS_BO = 0, STALE = false, RT = 0, RT_D = 0, PQ = 0;
  const CK = (s, f) => `sx7c|${s}|${f}`;
  function cacheGet() {
    try {
      const j = JSON.parse(localStorage.getItem(CK(S2.sym, S2.tf)) || "null");
      return j && Date.now() - j.t < 6 * 36e5 ? j.k : null;
    } catch {
      return null;
    }
  }
  function cachePut() {
    try {
      if (!candles.length) return;
      localStorage.setItem(CK(S2.sym, S2.tf), JSON.stringify({ t: Date.now(), k: candles.slice(-400).map((c) => [c.t, c.o, c.h, c.l, c.c, c.v, c.qv, c.tbv]) }));
      const ks = Object.keys(localStorage).filter((k) => k.startsWith("sx7c|"));
      if (ks.length > 12) ks.map((k) => [k, JSON.parse(localStorage.getItem(k) || "{}").t || 0]).sort((a, b) => a[1] - b[1]).slice(0, ks.length - 12).forEach(([k]) => localStorage.removeItem(k));
    } catch {
    }
  }
  function setEmpty(state, msg) {
    const el = document.getElementById("chartEmpty");
    if (!el) return;
    if (!el.firstChild) el.innerHTML = '<div class="sk">' + Array.from({ length: 30 }, (_, i) => `<i style="--h:${28 + Math.abs(Math.sin(i * 1.7)) * 56 | 0}%;--d:${i * 45}ms"></i>`).join("") + '</div><div class="ce-t"></div><div class="ce-s"></div><button class="btn" id="bRetry" type="button">Retry</button>';
    el.classList.toggle("on", !!state && !(state === "loading" && candles.length) && !(state === "error" && STALE));
    el.dataset.state = state || "";
    const offline = state === "offline" || navigator.onLine === false && !!state;
    const stale = state === "stale";
    el.querySelector(".ce-t").textContent = state === "error" ? "Can't reach the btc_lord server" : offline ? "Offline — showing last cached data" : stale ? "Showing cached data — refreshing…" : "Loading " + S2.sym + "…";
    el.querySelector(".ce-s").textContent = state === "error" ? msg || "Check that the backend is running, then retry." : offline ? "Reconnecting when the connection returns." : "Fetching candles…";
    el.querySelector("#bRetry").onclick = () => load();
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && loadOk) paint();
  });
  const dispCol = (c) => S2.theme === "light" && LIGHT_COLOR_MAP[c] ? LIGHT_COLOR_MAP[c] : c;
  const dec = (p) => {
    const a = Math.abs(p || 0);
    return !a || a >= 1e3 ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.1 ? 5 : a >= 1e-3 ? 6 : a >= 1e-4 ? 7 : 8;
  };
  const fp = (p, d) => p == null || isNaN(p) ? "-" : intlNum(p, d != null ? d : dec(p));
  const ft = (t, long) => {
    if (t == null || !isFinite(t)) return "—";
    const useUtc = S2.tzMode === "utc";
    if (long) return formatFullTime(t, useUtc);
    const d = new Date(t), gM = useUtc ? d.getUTCMonth() : d.getMonth(), gD = useUtc ? d.getUTCDate() : d.getDate();
    const gH = useUtc ? d.getUTCHours() : d.getHours(), gMi = useUtc ? d.getUTCMinutes() : d.getMinutes();
    const dm = `${pad2(gD)} ${MONTHS_SHORT[gM]}`, hm = `${pad2(gH)}:${pad2(gMi)}`;
    return IV[S2.tf] >= 864e5 ? dm : hm;
  };
  const nice = (r, n) => {
    if (!r || !isFinite(r) || r <= 0) return 1;
    const raw = r / Math.max(1, n), m = Math.pow(10, Math.floor(Math.log10(raw))), x = raw / m;
    return (x < 1.5 ? 1 : x < 3 ? 2 : x < 7 ? 5 : 10) * m;
  };
  function toast(m) {
    const t = $("#toast");
    t.textContent = m;
    t.classList.add("on");
    clearTimeout(toast.t);
    toast.t = setTimeout(() => t.classList.remove("on"), 3200);
  }
  const prettyText = (v) => String(v || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
  $("#bApiKey").onclick = () => showKeyModal();
  $("#bCloseKey").onclick = () => {
    hideNewKey();
    $("#keyModal").classList.remove("on");
  };
  $("#keyModal").onclick = (e) => {
    if (e.target === $("#keyModal")) $("#bCloseKey").onclick();
  };
  $("#bRotateKey").onclick = async () => {
    if (!getApiKey()) {
      toast("Enter the current key and press Use Key first");
      return;
    }
    if (!window.confirm("Generate a new key? The current key stops working everywhere.")) return;
    const btn = $("#bRotateKey");
    btn.disabled = true;
    try {
      const j = await apiPost("/key/rotate");
      setApiKey(j.access_key);
      $("#apiKeyInput").value = "";
      $("#newKeyOut").value = j.access_key;
      $("#newKeyBox").hidden = false;
    } catch (e) {
      toast(e.message || "Could not generate a key");
    } finally {
      btn.disabled = false;
    }
  };
  $("#bCopyKey").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("#newKeyOut").value);
      toast("Key copied");
    } catch {
      $("#newKeyOut").select();
      toast("Select and copy the key");
    }
  };
  $("#bSaveKey").onclick = () => {
    const k = $("#apiKeyInput").value.trim();
    if (!k) {
      toast("Enter access key");
      return;
    }
    setApiKey(k);
    $("#keyModal").classList.remove("on");
    toast("Access key set for this tab");
    refreshAll();
  };
  $("#bClearKey").onclick = () => {
    setApiKey("");
    $("#apiKeyInput").value = "";
    toast("Access key cleared for this tab");
  };
  function applyTheme() {
    document.documentElement.dataset.theme = S2.theme;
    document.documentElement.dataset.scheme = S2.scheme;
    document.documentElement.dataset.comfort = S2.comfort ? "1" : "0";
    document.documentElement.classList.toggle("hide-panels", !!S2.hidePanels);
    document.documentElement.classList.toggle("risk-open", !!S2.risk);
    document.documentElement.classList.toggle("ta-open", S2.centerTab === "ta" && S2.showCenter !== false);
    document.documentElement.classList.toggle("chart-fp", !!S2.fp);
    const gs = getComputedStyle(document.documentElement), g = (k) => gs.getPropertyValue(k).trim();
    const isLight = S2.theme === "light", up = g("--up"), dn = g("--dn");
    const rgb = (hex) => {
      const m = /^#([0-9a-f]{6})$/i.exec(String(hex || "").trim());
      if (!m) return [120, 130, 150];
      const n = parseInt(m[1], 16);
      return [n >> 16 & 255, n >> 8 & 255, n & 255];
    };
    C = {
      up,
      dn,
      buyRGB: rgb(up),
      sellRGB: rgb(dn),
      fg: g("--fg"),
      fgHi: g("--fg-hi"),
      mut: g("--mut"),
      grid: g("--grid"),
      bg: g("--bg"),
      line: g("--line"),
      hud: g("--hud"),
      tag: g("--tag"),
      tagFg: g("--tag-fg"),
      acc: g("--acc"),
      accText: g("--acc-text"),
      smc: g("--smc"),
      gold: g("--gold"),
      ema: g("--ema"),
      bol: g("--bol"),
      pur: g("--pur"),
      vwap: g("--vwap"),
      macd: g("--macd"),
      msig: g("--msig"),
      vema: g("--vema"),
      vemaFg: g("--vema-fg"),
      pink: g("--orchid"),
      cyan: g("--cyan"),
      blue: g("--blue"),
      orchid: g("--orchid"),
      fpText: isLight ? g("--fg-hi") : g("--fp-text"),
      white: g("--white"),
      upText: g("--up-text"),
      dnText: g("--dn-text"),
      lineControl: g("--line-control"),
      buyText: g("--fp-text") || (isLight ? "#1e2a5a" : "#eef0f3"),
      sellText: g("--fp-text") || (isLight ? "#1e2a5a" : "#eef0f3"),
      buyImb: g("--white"),
      sellImb: g("--white"),
      pocFill: withAlpha(g("--gold"), 0.14),
      vpFill: withAlpha(g("--mut"), 0.2),
      vpVa: withAlpha(g("--cyan"), 0.22),
      zoneBuy: withAlpha(up, 0.14),
      zoneSell: withAlpha(dn, 0.14),
      isLight
    };
    const mt = document.querySelector('meta[name="theme-color"]');
    if (mt) mt.content = g("--bg");
    const setLbl = (id, full, short) => {
      const el = $(id);
      if (!el) return;
      const f = el.querySelector(".lbl-full"), sh = el.querySelector(".lbl-short");
      if (f) f.textContent = full;
      if (sh) sh.textContent = short;
    };
    setLbl("#bCol", SCHEMES[S2.scheme], S2.scheme.toUpperCase());
    setLbl("#bTheme", S2.theme === "dark" ? "Dark" : "Light", S2.theme === "dark" ? "Dark" : "Light");
    const tzBtn = $("#bTz");
    if (tzBtn) {
      tzBtn.textContent = S2.tzMode === "utc" ? "UTC" : "LOCAL";
      tzBtn.classList.toggle("on", S2.tzMode === "utc");
    }
    const bw = $("#bWarm");
    if (bw) bw.classList.toggle("on", !!S2.comfort);
    const bp = $("#bPanels");
    if (bp) bp.classList.toggle("acc-on", !!S2.hidePanels);
    const bfc = $("#bFocusChart");
    if (bfc) bfc.classList.toggle("on", !!S2.hidePanels);
    const pc = $("#pulseCard");
    if (pc) pc.classList.toggle("on", S2.showPulse !== false);
    const pd = $("#panelDeck");
    if (pd) pd.classList.toggle("no-pulse", S2.showPulse === false);
    const sc = $("#smcBar");
    if (sc) {
      sc.classList.add("center-card");
      sc.classList.toggle("on", S2.showCenter !== false);
      sc.classList.toggle("fp-mode", S2.centerTab === "fp");
      sc.classList.toggle("ta-mode", S2.centerTab === "ta");
    }
    const bb = $("#benBar");
    if (bb) bb.classList.toggle("on", !!S2.benjamin);
    const tp = $("#tPulse");
    if (tp) tp.classList.toggle("on", S2.showPulse !== false && !S2.hidePanels);
    const ts = $("#tSmc");
    if (ts) ts.classList.toggle("on", S2.showCenter !== false && !S2.hidePanels && S2.centerTab === "smc");
    const tf = $("#tFp");
    if (tf) tf.classList.toggle("on", !!S2.fp);
    const tta = $("#tTa");
    if (tta) {
      tta.style.display = S2.fp ? "none" : "";
      tta.classList.toggle("on", S2.centerTab === "ta" && !S2.fp);
    }
    const tt = $("#tType");
    if (tt) tt.textContent = TYPES[S2.type];
    for (const [id, k] of [["#tVol", "vol"], ["#tMacd", "macd"], ["#tRsi", "rsi"], ["#tBoll", "boll"], ["#tVwap", "vwap"], ["#tRisk", "risk"]]) {
      const el = $(id);
      if (el) el.classList.toggle("on", !!S2[k]);
    }
    $("#riskBar").classList.toggle("on", !!S2.risk);
    document.querySelectorAll("#centerSeg button").forEach((b) => {
      const active = S2.fp ? b.dataset.ctab === "fp" : b.dataset.ctab === "candle";
      b.classList.toggle("on", active);
      b.setAttribute("aria-selected", String(active));
      b.tabIndex = active ? 0 : -1;
    });
    const ir = $("#smcIndRow");
    if (ir) ir.style.display = !S2.fp && S2.centerTab === "smc" ? "flex" : "none";
    const fr = $("#fpModeRow");
    if (fr) fr.style.display = S2.fp ? "flex" : "none";
    const tr = $("#taModeRow");
    if (tr) tr.style.display = !S2.fp && S2.centerTab === "ta" ? "flex" : "none";
    for (const id of ["#tVol", "#tMacd", "#tRsi"]) {
      const el = $(id);
      if (el) el.style.display = S2.fp ? "none" : "";
    }
    if (tt) tt.style.display = S2.fp ? "none" : "inline-flex";
    document.querySelectorAll("#fpModeRow [data-fpmode]").forEach((b) => b.classList.toggle("on", b.dataset.fpmode === S2.fpMode));
    for (const [id, on] of [["#tPulse", S2.showPulse !== false && !S2.hidePanels], ["#tSmc", S2.showCenter !== false && !S2.hidePanels], ["#tFp", !!S2.fp], ["#tTa", S2.centerTab === "ta" && !S2.fp], ["#tVol", !!S2.vol], ["#tMacd", !!S2.macd], ["#tRsi", !!S2.rsi], ["#tBoll", !!S2.boll], ["#tVwap", !!S2.vwap], ["#tRisk", !!S2.risk], ["#bPanels", !!S2.hidePanels], ["#bWarm", !!S2.comfort], ["#bTz", S2.tzMode === "utc"]]) {
      const el = $(id);
      if (el) el.setAttribute("aria-pressed", String(!!on));
    }
    renderLayerChips();
    renderEmaChips();
    updateStepLabel();
    save();
    if (typeof sendDemand === "function") sendDemand();
    lastLg = "";
    if (typeof requestPaint === "function") requestPaint(true);
    if (typeof syncAppScrollable === "function") syncAppScrollable();
  }
  $("#tfs").innerHTML = TFS.map(([v, l]) => `<button data-tf="${v}">${l}</button>`).join("");
  function markTf() {
    document.querySelectorAll("#tfs button").forEach((b) => b.classList.toggle("on", b.dataset.tf === S2.tf));
    const badge = $("#tfBadge");
    if (badge) badge.textContent = String(S2.tf || "").toUpperCase();
    const on = $("#tfs button.on"), bar = $("#tfbar");
    if (on && bar && bar.scrollWidth > bar.clientWidth) {
      const left = on.offsetLeft - (bar.clientWidth - on.offsetWidth) / 2;
      try {
        bar.scrollTo({ left: Math.max(0, left), behavior: "smooth" });
      } catch {
        bar.scrollLeft = Math.max(0, left);
      }
    }
  }
  const tfMenuEl = document.createElement("div");
  tfMenuEl.id = "tfMenu";
  tfMenuEl.className = "tf-menu";
  tfMenuEl.setAttribute("role", "listbox");
  tfMenuEl.setAttribute("aria-label", "Select timeframe");
  document.body.appendChild(tfMenuEl);
  function renderTfMenu() {
    tfMenuEl.innerHTML = TFS.map(([v, l]) => `<button type="button" role="option" data-tf="${v}" class="${v === S2.tf ? "on" : ""}" aria-selected="${v === S2.tf}">${l}</button>`).join("");
  }
  function closeTfMenu() {
    if (!tfMenuEl.classList.contains("on")) return;
    tfMenuEl.classList.remove("on");
    const b = $("#tfBadge");
    if (b) b.setAttribute("aria-expanded", "false");
  }
  function openTfMenu() {
    const b = $("#tfBadge");
    if (!b) return;
    renderTfMenu();
    tfMenuEl.classList.add("on");
    b.setAttribute("aria-expanded", "true");
    if (window.innerWidth <= 680 || window.innerHeight <= 500 && window.innerWidth > window.innerHeight) {
      tfMenuEl.style.left = "";
      tfMenuEl.style.top = "";
      return;
    }
    const r = b.getBoundingClientRect(), mw = tfMenuEl.offsetWidth || 270, mh = tfMenuEl.offsetHeight || 200;
    const left = Math.min(Math.max(8, r.left), Math.max(8, innerWidth - mw - 8));
    const top = Math.min(r.bottom + 8, Math.max(8, innerHeight - mh - 8));
    tfMenuEl.style.left = left + "px";
    tfMenuEl.style.top = top + "px";
  }
  function toggleTfMenu() {
    if (tfMenuEl.classList.contains("on")) closeTfMenu();
    else openTfMenu();
  }
  function selectTfFromPicker(tf) {
    if (!tf || !IV[tf]) return;
    S2.tf = tf;
    markTf();
    save();
    load();
    updateChatCtx();
    closeTfMenu();
  }
  $("#tfs").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    S2.tf = b.dataset.tf;
    markTf();
    save();
    load();
    updateChatCtx();
    closeTfMenu();
  };
  $("#tfBadge").onclick = (e) => {
    e.stopPropagation();
    toggleTfMenu();
  };
  tfMenuEl.onclick = (e) => {
    const b = e.target.closest("button[data-tf]");
    if (!b) return;
    e.stopPropagation();
    selectTfFromPicker(b.dataset.tf);
  };
  document.addEventListener("pointerdown", (e) => {
    if (!tfMenuEl.classList.contains("on")) return;
    if (e.target.closest("#tfMenu") || e.target.closest("#tfBadge")) return;
    closeTfMenu();
  });
  window.addEventListener("resize", closeTfMenu, { passive: true });
  window.addEventListener("scroll", () => closeTfMenu(), true);
  $("#tType").onclick = () => {
    const k = Object.keys(TYPES);
    S2.type = k[(k.indexOf(S2.type) + 1) % k.length];
    applyTheme();
  };
  $("#bCol").onclick = () => {
    const k = Object.keys(SCHEMES);
    S2.scheme = k[(k.indexOf(S2.scheme) + 1) % k.length];
    applyTheme();
  };
  $("#bTheme").onclick = () => {
    S2.theme = S2.theme === "dark" ? "light" : "dark";
    applyTheme();
  };
  $("#bTz").onclick = () => {
    S2.tzMode = S2.tzMode === "utc" ? "local" : "utc";
    save();
    applyTheme();
    updateMetaUI();
    requestPaint(true);
    toast(S2.tzMode === "utc" ? "Time axis: UTC" : "Time axis: Local");
  };
  $("#bWarm").onclick = () => {
    S2.comfort = !S2.comfort;
    applyTheme();
    toast(S2.comfort ? "Warm mode on" : "Warm mode off");
  };
  document.addEventListener("keydown", (e) => {
    if (TA && TA.handleKeyDown(e)) return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest && e.target.closest("input,textarea,select,[contenteditable]")) return;
    if (e.key === "Escape") {
      const sm = $("#setupModal");
      if (sm) sm.classList.remove("on");
      closeTfMenu();
      setDrawer(false);
      const hud = $("#fpTapHud");
      if (hud) hud.classList.remove("on");
      return;
    }
    const k = e.key.toLowerCase();
    if (k === "w") $("#bWarm").click();
    else if (k === "d") {
      const b = $("#bDock");
      if (b) b.click();
    } else if (k === "f") {
      const p = $("#bPanels");
      if (p) p.click();
    } else if (k === "p") {
      if (typeof setMasterFootprint === "function") setMasterFootprint(!S2.fp);
    } else if (k === "[" || k === "]") {
      const b = [...document.querySelectorAll("#tfs button")], i = b.findIndex((x) => x.classList.contains("on")), n = b[i + (k === "]" ? 1 : -1)];
      if (n) n.click();
    }
  });
  for (const [id, k] of [["#tVol", "vol"], ["#tMacd", "macd"], ["#tRsi", "rsi"], ["#tBoll", "boll"], ["#tVwap", "vwap"]]) $(id).onclick = () => {
    S2[k] = !S2[k];
    applyTheme();
  };
  $("#tRisk").onclick = () => {
    S2.risk = !S2.risk;
    applyTheme();
    if (S2.risk) riskIntelActivate(false);
    if (S2.risk && S2.hidePanels) {
      S2.hidePanels = false;
      applyTheme();
    }
  };
  $("#bRiskClose") && ($("#bRiskClose").onclick = () => {
    S2.risk = false;
    applyTheme();
  });
  $("#tSmc").onclick = () => {
    S2.smc = !S2.smc;
    applyTheme();
  };
  $("#bAuto").onclick = () => {
    stopPanInertia();
    V.yman = false;
    V.fpLo = null;
    V.fpHi = null;
    V.fpRangeAt = 0;
    if (S2.fp) {
      V.fpFollow = true;
      V.fpUserAt = 0;
      syncFpLiveUI();
    }
    render();
  };
  $("#bFit").onclick = resetView;
  $("#fpLiveBtn") && ($("#fpLiveBtn").onclick = () => resumeFpFollow());
  function resetView() {
    stopPanInertia();
    V.yman = false;
    V.off = 8;
    S2.bw = 8.5;
    V.fpLo = null;
    V.fpHi = null;
    V.fpRangeAt = 0;
    if (S2.fp) applyResponsiveFpDefaults();
    save();
    render();
  }
  $("#sym").onchange = (e) => {
    let s = e.target.value.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!s) return;
    if (!/(USDT|USDC|BUSD)$/.test(s)) s += "USDT";
    switchSymbol(s);
    e.target.blur();
  };
  function switchSymbol(s) {
    S2.sym = s;
    $("#sym").value = s;
    SMC_CACHE.k = "";
    save();
    load();
    renderMovers();
    updateChatCtx();
    if (innerWidth <= 1099) setDrawer(false);
  }
  function jumpToChart(sym, tf) {
    const targetTf = tf && IV[tf] ? tf : S2.tf, changed = sym && sym !== S2.sym || targetTf !== S2.tf;
    if (sym) S2.sym = sym;
    S2.tf = targetTf;
    $("#sym").value = S2.sym;
    markTf();
    SMC_CACHE.k = "";
    save();
    renderMovers();
    if (innerWidth <= 1099) setDrawer(false);
    updateChatCtx();
    if (changed || !loadOk) load();
    else render();
  }
  function setPanelState(el, state, message) {
    if (!el) return;
    const kind = state === "ready" ? "" : state;
    const cur = el.querySelector(":scope > .panel-state");
    if (state === "ready") {
      if (el.dataset.state) delete el.dataset.state;
      el.removeAttribute("aria-busy");
      if (cur) cur.remove();
      return;
    }
    const text = message || (state === "loading" ? "Loading…" : state === "error" ? "Unavailable right now." : state === "offline" ? "Offline — reconnecting…" : state === "stale" ? "Showing stale data — refreshing…" : "Nothing here yet.");
    if (el.dataset.state === kind && cur && cur.dataset.kind === kind && cur.textContent !== text) {
      cur.textContent = text;
    } else if (!cur || el.dataset.state !== kind) {
      el.dataset.state = kind;
      if (kind === "loading") el.setAttribute("aria-busy", "true");
      else el.removeAttribute("aria-busy");
      const box = cur || document.createElement("div");
      box.className = "panel-state";
      box.dataset.kind = kind;
      box.setAttribute("role", kind === "error" ? "alert" : "status");
      box.textContent = text;
      if (!cur) el.prepend(box);
    }
  }
  function syncOnlineState() {
    const off = navigator.onLine === false;
    document.documentElement.classList.toggle("is-offline", off);
    const b = $("#offlineBanner");
    if (b) {
      b.hidden = !off;
      const t = $("#stext");
      if (off && t) t.textContent = "OFFLINE";
    }
    for (const sel of ["#paneMovers", "#paneDom", "#paneTape", "#sikaChatPanel", "#benMusPane", "#benVidPane", "#riskBody", "#benPqcRows", "#pulseCard", "#smcBar"]) {
      const el = $(sel);
      if (!el) continue;
      if (off) {
        el.dataset.panelState = "offline";
        if (sel === "#riskBody" && !el.querySelector(".risk-body-in") && !el.querySelector("#rxPos")) setPanelState(el, "offline", "Offline — reconnecting…");
      } else if (el.dataset.panelState === "offline") {
        el.dataset.panelState = "";
      }
      if (sel === "#paneMovers" || sel === "#paneDom" || sel === "#paneTape") {
        if (off) setPanelState(el, "offline", "Offline — reconnecting…");
        else if (el.dataset.state === "offline") setPanelState(el, "loading", "Reconnecting…");
      }
    }
  }
  window.addEventListener("online", syncOnlineState);
  window.addEventListener("offline", syncOnlineState);
  syncOnlineState();
  function initChromeIcons() {
    const map = {
      bSetup: ["sliders", "Chart indicators"],
      bPanels: ["cards", "Focus mode"],
      bDeckToggle: ["cards", "Show info cards"],
      benExpandBtn: ["expand", "Open media dock"],
      benGear: ["gear", "Adjust flag and bot"],
      bFit: ["fit", "Reset view"],
      bFocusChart: ["expand", "Expand chart"],
      benVidRefresh: ["refresh", "Refresh search"],
      benVidFeedRefresh: ["refresh", "Refresh desk feed"],
      benVidCoinClear: ["close", "Remove coin filter"],
      benMusPrev: ["prev", "Previous track"],
      benMusNext: ["next", "Next track"],
      benMusStop: ["stop", "Stop music"],
      benMusToggle: ["play", "Play or pause"],
      taCloneBtn: ["copy", "Duplicate drawing"],
      bCloseDrawer: ["close", "Close dock"],
      benPqcClose: ["close", "Close security panel"],
      sikaChatClose: ["close", "Close Copilot"],
      bRiskClose: ["close", "Close Risk Intel"],
      taBtnUndo: ["undo", "Undo drawing"],
      taDelBtn: ["trash", "Delete drawing"],
      taLockBtn: ["lock", "Lock drawing"],
      deckSheetClose: ["close", "Close info cards"]
    };
    for (const [id, [icon, label]] of Object.entries(map)) setIcon(document.getElementById(id), icon, label);
    document.querySelectorAll("button").forEach((b) => {
      if (!b.getAttribute("aria-label") && !String(b.textContent || "").trim() && b.title) b.setAttribute("aria-label", b.title);
    });
  }
  function syncTabIndex(group) {
    const tabs = [...group.querySelectorAll('[role="tab"]')];
    let active = tabs.findIndex((t) => t.getAttribute("aria-selected") === "true");
    if (active < 0) active = 0;
    tabs.forEach((t, i) => {
      t.tabIndex = i === active ? 0 : -1;
    });
  }
  function initTabs() {
    document.querySelectorAll('[role="tablist"]').forEach(syncTabIndex);
    document.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      const list = e.target.closest('[role="tablist"]');
      if (!list) return;
      const tabs = [...list.querySelectorAll('[role="tab"]')].filter((t) => t.getBoundingClientRect().width > 0);
      if (!tabs.length) return;
      e.preventDefault();
      const i = Math.max(0, tabs.indexOf(e.target));
      const n = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[n].focus();
      tabs[n].click();
      syncTabIndex(list);
    });
  }
  function syncAriaTabs(ev) {
    const list = ev.target.closest && ev.target.closest('[role="tablist"]');
    if (!list) return;
    list.querySelectorAll('[role="tab"]').forEach((t) => {
      const on = t.classList.contains("on");
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
    });
  }
  document.addEventListener("click", syncAriaTabs);
  document.addEventListener("click", () => {
    if (activeDialog() || !dialogOpener) return;
    const o = dialogOpener;
    dialogOpener = null;
    if (o && document.contains(o) && typeof o.focus === "function") {
      try {
        o.focus();
      } catch {
      }
    }
  });
  const mobileMq = window.matchMedia("(max-width: 680px)");
  const compactDeckMq = window.matchMedia("(max-width: 999px)");
  const landscapePhoneMq = window.matchMedia("(max-height: 500px) and (orientation: landscape)");
  function compactDeckPortrait() {
    return compactDeckMq.matches && !landscapePhoneMq.matches;
  }
  function syncDeckSheetAria() {
    const deck = $("#panelDeck");
    if (!deck) return;
    const open = document.documentElement.classList.contains("deck-sheet-open");
    const tab = deck.dataset.mobileTab || "pulse";
    const tp = $("#tPulse"), ts = $("#tSmc");
    if (tp) tp.setAttribute("aria-expanded", String(open && tab === "pulse"));
    if (ts) ts.setAttribute("aria-expanded", String(open && tab === "smc"));
  }
  function setMobileDeckTab(tab) {
    const deck = $("#panelDeck");
    if (!deck) return;
    const t = ["pulse", "smc", "media"].includes(tab) ? tab : "pulse";
    deck.dataset.mobileTab = t;
    document.querySelectorAll("#deckMobileTabs [data-deck-tab]").forEach((b) => {
      const on = b.dataset.deckTab === t;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
      b.tabIndex = on ? 0 : -1;
    });
    syncDeckSheetAria();
  }
  function setDeckSheet(open, tab) {
    const next = !!open && compactDeckPortrait();
    if (tab) setMobileDeckTab(tab);
    if (next && DOCK_OPEN) closeDock();
    document.documentElement.classList.toggle("deck-sheet-open", next);
    const btn = $("#deckSheetBg");
    if (btn) btn.setAttribute("aria-hidden", String(!next));
    if (next && S2.hidePanels) {
      S2.hidePanels = false;
      applyTheme();
    }
    syncDeckSheetAria();
  }
  setMobileDeckTab("pulse");
  $("#deckMobileTabs") && $("#deckMobileTabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-deck-tab]");
    if (b) setMobileDeckTab(b.dataset.deckTab);
  });
  $("#deckSheetClose") && ($("#deckSheetClose").onclick = () => setDeckSheet(false));
  $("#deckSheetBg") && $("#deckSheetBg").addEventListener("click", () => setDeckSheet(false));
  $("#bDeckToggle") && ($("#bDeckToggle").onclick = () => {
    const open = document.documentElement.classList.toggle("deck-mobile-open");
    $("#bDeckToggle").setAttribute("aria-expanded", String(open));
  });
  window.addEventListener("resize", () => {
    if (!compactDeckPortrait() && document.documentElement.classList.contains("deck-sheet-open")) setDeckSheet(false);
  }, { passive: true });
  $("#benBar") && $("#benBar").addEventListener("click", (e) => {
    if (!compactDeckMq.matches || landscapePhoneMq.matches || document.documentElement.classList.contains("deck-sheet-open") || e.target.closest("button")) return;
    setDeckSheet(true, "media");
  });
  let dialogOpener = null;
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("button");
    if (b && !activeDialog()) dialogOpener = b;
  }, true);
  function activeDialog() {
    const open = [...document.querySelectorAll(".modal-bg.on, #benPqcSheet:not([hidden])")];
    return open[open.length - 1] || null;
  }
  function openShortcuts() {
    dialogOpener = document.activeElement;
    const m = $("#shortcutsModal");
    const grid = $("#shortcutGrid");
    if (grid && !grid.children.length) {
      const rows = [["Focus mode", "F"], ["Warm mode", "W"], ["Dock", "D"], ["Footprint", "P"], ["Timeframe", "[ / ]"], ["Shortcuts", "?"], ["Escape dialogs", "Esc"]];
      grid.innerHTML = rows.map(([k, v]) => `<span>${esc(k)}</span><kbd>${esc(v)}</kbd>`).join("");
    }
    if (m) {
      m.classList.add("on");
      setTimeout(() => {
        const f = m.querySelector("button, [tabindex]");
        if (f) f.focus();
      }, 30);
    }
    const b = $("#bCloseShortcuts");
    if (b) b.setAttribute("aria-label", "Close shortcuts");
  }
  function closeShortcuts() {
    const m = $("#shortcutsModal");
    if (!m) return;
    m.classList.remove("on");
    if (dialogOpener && typeof dialogOpener.focus === "function") {
      try {
        dialogOpener.focus();
      } catch {
      }
    }
    dialogOpener = null;
  }
  $("#bCloseShortcuts") && ($("#bCloseShortcuts").onclick = closeShortcuts);
  $("#sikaInfoBtn") && ($("#sikaInfoBtn").onclick = () => {
    const n = $("#sikaPanelNote"), b = $("#sikaInfoBtn");
    if (!n) return;
    const open = n.classList.toggle("open");
    if (b) {
      b.setAttribute("aria-expanded", String(open));
      b.classList.toggle("on", open);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (document.documentElement.classList.contains("deck-sheet-open")) {
        setDeckSheet(false);
        return;
      }
      const m = $("#shortcutsModal");
      if (m && m.classList.contains("on")) {
        closeShortcuts();
        return;
      }
      const d = activeDialog();
      if (d) {
        if (d.id === "benPqcSheet") {
          const c = $("#benPqcClose");
          if (c) c.click();
        } else d.classList.remove("on");
        if (dialogOpener && typeof dialogOpener.focus === "function") {
          try {
            dialogOpener.focus();
          } catch {
          }
        }
        dialogOpener = null;
      }
      return;
    }
    if (e.key === "Tab") {
      const d = activeDialog();
      if (!d) return;
      const f = [...d.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter((el) => !el.disabled && el.getBoundingClientRect().width > 0);
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
    if (e.key === "?") {
      if (e.target.closest && e.target.closest("input,textarea,select,[contenteditable]")) return;
      e.preventDefault();
      openShortcuts();
    }
  });
  document.addEventListener("focusin", (e) => {
    if (e.target.closest && e.target.closest(".modal-bg.on, #benPqcSheet:not([hidden])")) {
      dialogOpener = dialogOpener || document.activeElement;
    }
  }, true);
  function updateSrSummary() {
    const el = $("#srChart");
    if (!el) return;
    const smc = S2.showCenter ? smcData() : null;
    const trend = smc ? smc.sw.latest.trend === 1 ? "up" : smc.sw.latest.trend === -1 ? "down" : "sideways" : "hidden";
    const mode = S2.fp ? "Footprint" : S2.centerTab === "ta" ? "Candles + TA" : "Candles + SMC";
    const pct = Number(meta.pct24h || 0);
    el.textContent = `${S2.sym} ${S2.tf}, last ${fp(meta.last)}, 24 hour ${pct >= 0 ? "up" : "down"} ${intlNum(Math.abs(pct), 2)} percent, ${mode}, SMC trend ${trend}.`;
  }
  setInterval(updateSrSummary, 1200);
  initChromeIcons();
  initTabs();
  function refreshAll() {
    if (!getApiKey()) return;
    load();
    fetchMovers();
    updateChatCtx();
    loadRiskStatus();
    if ($("#sikaChatPanel") && $("#sikaChatPanel").classList.contains("on")) loadChatHistory(true);
  }
  function modelLabel() {
    return "btc_lord";
  }
  function updateChatCtx() {
    globalThis.SikaChartContext = { symbol: S2.sym || "", tf: S2.tf || "" };
    const symEl = $("#sikaCtxChart");
    if (symEl) symEl.innerHTML = `Chart <b>${esc(S2.sym || "--")} · ${esc(S2.tf || "--")}</b>`;
    riApplyWeatherStatus(RI.cache.weather);
  }
  function scrollChatBottom(force) {
    const box = $("#sikaChatMsgs");
    if (!box) return;
    const near = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
    if (force || near) box.scrollTop = box.scrollHeight;
    const jump = $("#sikaChatJump");
    if (jump) jump.hidden = near;
  }
  function syncChatJump() {
    const box = $("#sikaChatMsgs"), jump = $("#sikaChatJump");
    if (!box || !jump) return;
    jump.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
  }
  function renderChatHistory() {
    const box = $("#sikaChatMsgs");
    box.innerHTML = "";
    if (!CHAT_HISTORY.length) {
      const empty = document.createElement("div");
      empty.style.cssText = "color:var(--mut);font-size:12px;line-height:1.5;padding:10px 4px;text-align:center";
      empty.textContent = "Ask btc_lord about the current chart, its selected timeframe, the Core Watchlist, stored Judge verdicts, BTC regime or exposure. It reads compact facts only and cannot trade.";
      box.appendChild(empty);
      return;
    }
    for (const m of CHAT_HISTORY) appendChatMessage(m.role, m.text, m, true);
    scrollChatBottom(true);
  }
  function appendChatMessage(role, text, meta2, isHistory) {
    const box = $("#sikaChatMsgs");
    const isUser = role === "user";
    const wrap = document.createElement("div");
    wrap.className = `sika-msg ${isUser ? "user" : "assistant"}`;
    if (!isUser) {
      const img = document.createElement("img");
      img.className = "sika-bubble-avatar";
      img.src = "/assets/avatar.png";
      img.alt = "btc_lord";
      wrap.appendChild(img);
    }
    const bubble = document.createElement("div");
    bubble.className = "sika-bubble" + (meta2 && meta2.isError ? " err" : "") + (meta2 && meta2.whyCard ? " sika-why-card" : "");
    if (meta2 && meta2.whyCard) {
      const head = document.createElement("div");
      head.className = "sika-why-head";
      const lbl = document.createElement("span");
      lbl.textContent = `Why? ${meta2.chart_symbol || meta2.symbol || ""}`.trim();
      const wm = document.createElement("span");
      wm.className = "sika-why-wm";
      wm.textContent = "sika_X7";
      head.appendChild(lbl);
      head.appendChild(wm);
      bubble.appendChild(head);
    }
    const body = document.createElement("div");
    if (isUser || meta2 && meta2.isError) {
      body.textContent = String(text ?? "");
      body.style.whiteSpace = "pre-wrap";
    } else {
      body.className = "sika-md";
      body.innerHTML = mdToHtml(meta2 && meta2.whyCard ? riWhyCardMd(text) : text);
    }
    bubble.appendChild(body);
    if (!isUser && meta2 && !meta2.isError) {
      const foot = document.createElement("div");
      foot.className = "sika-msg-foot";
      const metaEl = document.createElement("div");
      metaEl.className = "sika-msg-meta";
      const sym = meta2.chart_symbol || meta2.symbol;
      if (sym) {
        const chip = document.createElement("span");
        chip.className = "sika-chip";
        chip.textContent = meta2.interval ? `${sym} · ${meta2.interval}` : String(sym);
        metaEl.appendChild(chip);
      }
      if (meta2.whyCard && meta2.web_usage) {
        const u = meta2.web_usage;
        const used = Number.isFinite(Number(u.used)) ? Number(u.used) : 0;
        const cap = Number.isFinite(Number(u.daily_cap)) ? Number(u.daily_cap) : 25;
        const tv = document.createElement("span");
        tv.className = "sika-why-web";
        tv.textContent = `${used} of ${cap} web lookups used today`;
        tv.title = `${used} of ${cap} web lookups used today (${u.day_utc || "UTC"}) · cached single-turn Why? card`;
        metaEl.appendChild(tv);
      }
      if (meta2.whyCard && meta2.cached) {
        const c = document.createElement("span");
        c.className = "sika-chip";
        c.textContent = "cached";
        c.title = "60-min summary cache hit · 0 LLM tokens";
        metaEl.appendChild(c);
      }
      if (Array.isArray(meta2.sources) && meta2.sources.length) {
        meta2.sources.slice(0, 4).forEach((s) => {
          if (!s || !/^https?:\/\//i.test(String(s.url || ""))) return;
          const a = document.createElement("a");
          a.className = "sika-chip sika-src-chip";
          a.href = s.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.textContent = s.domain || s.title || "source";
          metaEl.appendChild(a);
        });
      }
      const parts = [];
      parts.push("btc_lord");
      if (meta2.ts_ms) parts.push(chatTime(meta2.ts_ms));
      if (parts.length) {
        const t = document.createElement("span");
        t.textContent = parts.join(" · ");
        metaEl.appendChild(t);
      }
      if (meta2.input_tokens || meta2.output_tokens) metaEl.title = `Context ${meta2.context_bytes ?? 0} B · ${meta2.input_tokens || 0} in / ${meta2.output_tokens || 0} out tokens · ${meta2.requests || 1} request(s)`;
      const actions = document.createElement("div");
      actions.style.cssText = "display:flex;gap:6px;align-items:center";
      if (meta2.audio_url) {
        const play = document.createElement("button");
        play.type = "button";
        play.className = "sika-copy";
        play.textContent = "Play";
        play.title = "Play voice reply";
        play.onclick = () => playVoiceUrl(meta2.audio_url);
        actions.appendChild(play);
      } else if (!meta2.whyCard) {
        const speak = document.createElement("button");
        speak.type = "button";
        speak.className = "sika-copy";
        speak.textContent = "Speak";
        speak.title = "Speak reply";
        speak.onclick = async () => {
          if (meta2.tts_urls && meta2.tts_urls.length) {
            playVoiceSequence(meta2.tts_urls);
            return;
          }
          if (meta2.tts_url) {
            playVoiceUrl(meta2.tts_url);
            return;
          }
          const urls = await fetchSpokenReply(meta2 && meta2.voice_script || text, speak);
          if (urls && urls.length) {
            meta2.tts_urls = urls;
            meta2.tts_url = urls[0];
            speak.textContent = "Replay";
            speak.title = "Replay spoken reply";
          }
        };
        actions.appendChild(speak);
      }
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "sika-copy";
      copy.textContent = "Copy";
      copy.title = "Copy reply";
      copy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(String(text ?? ""));
          copy.textContent = "Copied";
          setTimeout(() => {
            copy.textContent = "Copy";
          }, 1200);
        } catch {
          copy.textContent = "Failed";
        }
      };
      actions.appendChild(copy);
      if (meta2.whyCard) {
        const share = document.createElement("button");
        share.type = "button";
        share.className = "sika-copy";
        share.textContent = "Share";
        share.title = "Share Why? card";
        share.onclick = async () => {
          const payload = `Why ${sym || ""}? — sika_X7
${String(text ?? "")}
Research context only — not a trade signal.`;
          try {
            if (navigator.share) await navigator.share({ title: `sika_X7 · ${sym || "Why?"}`, text: payload });
            else {
              await navigator.clipboard.writeText(payload);
              toast("Why? card copied to clipboard");
            }
          } catch (err) {
            if (!err || err.name !== "AbortError") {
              try {
                await navigator.clipboard.writeText(payload);
                toast("Why? card copied");
              } catch {
              }
            }
          }
        };
        actions.appendChild(share);
      }
      foot.appendChild(metaEl);
      foot.appendChild(actions);
      bubble.appendChild(foot);
    }
    if (!isUser && meta2 && meta2.isError) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "sika-copy sika-retry";
      retry.textContent = "Retry";
      retry.onclick = () => {
        if (CHAT_LAST_ASK) sendChat(CHAT_LAST_ASK);
      };
      bubble.appendChild(retry);
    }
    wrap.appendChild(bubble);
    box.appendChild(wrap);
    if (!isHistory) scrollChatBottom(true);
    return body;
  }
  function chatModelLabel() {
    const el = $("#sikaChatModel");
    if (el) el.textContent = "btc_lord";
  }
  async function loadChatHistory(force = false) {
    if (!getApiKey() || CHAT_LOADED && !force) return;
    try {
      const h = await apiGet("/chat/history");
      CHAT_HISTORY = Array.isArray(h.messages) ? h.messages : [];
      chatModelLabel(h.model_slug || h.model);
      renderChatHistory();
      CHAT_LOADED = true;
    } catch (err) {
      if (err.message !== "API key required") toast(`Chat history failed: ${err.message}`);
    }
  }
  function autoGrowChat() {
    const inp = $("#sikaChatInput");
    if (!inp) return;
    inp.style.height = "auto";
    inp.style.height = Math.min(inp.scrollHeight, 120) + "px";
  }
  function syncKeyboardInset() {
    const vv = window.visualViewport;
    const inset = vv ? Math.max(0, window.innerHeight - vv.height - vv.offsetTop) : 0;
    document.documentElement.style.setProperty("--kb-offset", Math.round(inset) + "px");
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", syncKeyboardInset, { passive: true });
    window.visualViewport.addEventListener("scroll", syncKeyboardInset, { passive: true });
  }
  window.addEventListener("orientationchange", () => setTimeout(syncKeyboardInset, 250), { passive: true });
  function syncPulseDockHint() {
    const tp = $("#tPulse");
    if (tp) tp.title = "Toggle Order Flow Pulse card";
  }
  window.addEventListener("resize", syncPulseDockHint, { passive: true });
  let DOCK_OPEN = false, DOCK_TAB = "copilot", DOCK_SNAP = "half";
  const DOCK_TABS = ["copilot", "videos", "music", "markets", "book", "tape"];
  const normDockTab = (t) => DOCK_TABS.includes(t) ? t : "copilot";
  function dockSheetHeights() {
    if (window.innerWidth <= 680) {
      const vh = Math.max(160, window.innerHeight || 640);
      const avail2 = Math.max(100, vh - 60);
      const peek2 = Math.min(54, avail2);
      const half2 = Math.max(peek2, Math.min(Math.round(avail2 * 0.5), avail2));
      const full2 = Math.max(peek2, Math.min(Math.round(vh * 0.82), avail2));
      return { peek: peek2, half: half2, full: full2 };
    }
    const ws2 = document.querySelector(".workspace");
    const wsH = Math.max(120, ws2 ? ws2.clientHeight : window.innerHeight);
    const avail = Math.max(80, wsH - 8);
    const peek = Math.min(54, avail);
    const half = Math.max(peek, Math.min(Math.round(avail * 0.5), Math.max(peek, avail - 90)));
    const full = Math.max(half, avail - 70);
    return { peek, half, full: Math.max(peek, Math.min(full, avail)) };
  }
  function applyDockSheetSize() {
    const d = $("#drawer");
    if (!d) return;
    if (DOCK_OPEN && window.matchMedia("(max-width: 1099px)").matches) {
      const hs = dockSheetHeights();
      d.style.setProperty("--sheet-h", (hs[DOCK_SNAP] || hs.half) + "px");
    } else if (!window.matchMedia("(max-width: 1099px)").matches) {
      d.style.removeProperty("--sheet-h");
    }
  }
  function setDockSnap(snap) {
    DOCK_SNAP = ["peek", "half", "full"].includes(snap) ? snap : "half";
    const d = $("#drawer");
    if (d) d.dataset.snap = DOCK_SNAP;
    document.documentElement.dataset.dockSnap = DOCK_SNAP;
    const rz = $("#dockResize");
    if (rz) rz.setAttribute("aria-valuetext", `Sheet ${DOCK_SNAP}`);
    applyDockSheetSize();
  }
  function initCopilotTab(opts) {
    updateChatCtx();
    if (!opts || !opts.skipHistory) loadChatHistory();
    loadRiskStatus();
    loadVoiceStatus().catch(() => {
    });
    syncVoiceControls();
    if (VOICE_PREFS.autoSpeak) apiFetch("/api/voice/warm", { method: "POST" }).catch(() => {
    });
  }
  function setDockTab(tab, opts = {}) {
    tab = normDockTab(tab);
    const prevOpen = DOCK_OPEN, prevTab = DOCK_TAB;
    DOCK_TAB = tab;
    DOCK_OPEN = true;
    const root = document.documentElement;
    root.classList.add("dock-open");
    root.dataset.dockTab = tab;
    if (root.classList.contains("deck-sheet-open")) setDeckSheet(false);
    const dock = $("#drawer");
    if (dock) {
      dock.classList.add("on");
      dock.dataset.tab = tab;
      if (!dock.dataset.snap) dock.dataset.snap = DOCK_SNAP;
    }
    if (!prevOpen) setDockSnap(DOCK_SNAP || "half");
    else applyDockSheetSize();
    if (tab === "copilot" && window.matchMedia("(max-width: 680px)").matches) setDockSnap("full");
    document.querySelectorAll("#drawerTabs [data-dock-tab]").forEach((b) => {
      const on = b.dataset.dockTab === tab;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", String(on));
    });
    document.querySelectorAll("[data-dock-pane]").forEach((p) => {
      const on = p.dataset.dockPane === tab;
      p.classList.toggle("on", on);
      p.setAttribute("aria-hidden", String(!on));
    });
    const chatPane = $("#sikaChatPanel");
    if (chatPane) chatPane.classList.toggle("on", tab === "copilot");
    const fab = $("#sikaChatFab");
    if (fab) fab.setAttribute("aria-expanded", String(tab === "copilot"));
    const bd = $("#bDock");
    if (bd) bd.classList.add("acc-on");
    const bm = $("#bMovers");
    if (bm) bm.classList.toggle("gold-on", tab === "markets");
    if (typeof syncAppScrollable === "function") syncAppScrollable();
    const changed = !prevOpen || prevTab !== tab;
    if (tab === "copilot") {
      initCopilotTab(opts);
    } else if (tab === "videos" || tab === "music") {
      try {
        globalThis.SikaBenCard && globalThis.SikaBenCard.setMode && globalThis.SikaBenCard.setMode(tab);
      } catch (e) {
      }
    } else if (changed) {
      if (tab === "markets") {
        if (!movers.length) fetchMovers();
        renderMoversUI();
      } else if (tab === "book") {
        renderDepthUI();
        sendDemand();
      } else if (tab === "tape") renderTapeUI();
    }
    requestAnimationFrame(() => {
      if (typeof requestPaint === "function") requestPaint(true);
    });
  }
  function closeDock() {
    DOCK_OPEN = false;
    const root = document.documentElement;
    root.classList.remove("dock-open");
    const dock = $("#drawer");
    if (dock) {
      dock.classList.remove("on");
      dock.style.removeProperty("--sheet-h");
    }
    document.querySelectorAll("[data-dock-pane]").forEach((p) => {
      p.classList.remove("on");
      p.setAttribute("aria-hidden", "true");
    });
    const chatPane = $("#sikaChatPanel");
    if (chatPane) chatPane.classList.remove("on");
    const fab = $("#sikaChatFab");
    if (fab) fab.setAttribute("aria-expanded", "false");
    const bd = $("#bDock");
    if (bd) bd.classList.remove("acc-on");
    const bm = $("#bMovers");
    if (bm) bm.classList.remove("gold-on");
    requestAnimationFrame(() => {
      if (typeof requestPaint === "function") requestPaint(true);
    });
  }
  function openChat(prefill, opts) {
    setDockTab("copilot", opts || {});
    if (prefill) {
      const inp = $("#sikaChatInput");
      inp.value = String(prefill);
      autoGrowChat();
      setTimeout(() => {
        try {
          inp.focus();
          inp.setSelectionRange(inp.value.length, inp.value.length);
        } catch {
        }
      }, 40);
    }
    const box = $("#sikaChatMsgs");
    if (box) box.scrollTop = box.scrollHeight;
  }
  function closeChat() {
    cancelVoice();
    closeDock();
  }
  $("#drawerTabs") && $("#drawerTabs").addEventListener("click", (e) => {
    const b = e.target.closest("[data-dock-tab]");
    if (!b) return;
    const tab = normDockTab(b.dataset.dockTab);
    if (tab === "copilot") openChat();
    else setDockTab(tab);
  });
  (function initDockResize() {
    const handle = $("#dockResize"), dock = $("#drawer");
    if (!handle || !dock) return;
    const isMobile = () => window.matchMedia("(max-width: 1099px)").matches;
    let drag2 = null;
    const cycleSnap = () => {
      const order = ["peek", "half", "full"];
      setDockSnap(order[(order.indexOf(DOCK_SNAP) + 1) % order.length]);
    };
    handle.addEventListener("pointerdown", (e) => {
      if (!DOCK_OPEN) return;
      if (e.pointerType === "mouse" && e.button !== 0) return;
      e.preventDefault();
      try {
        handle.setPointerCapture(e.pointerId);
      } catch (err) {
      }
      const hs = dockSheetHeights();
      drag2 = isMobile() ? { mode: "sheet", y: e.clientY, moved: false, curH: null, startH: dock.getBoundingClientRect().height || hs[DOCK_SNAP] || hs.half, minH: hs.peek, maxH: hs.full } : { mode: "desk", x: e.clientX, w: dock.getBoundingClientRect().width || S2.dockW || 420, moved: false, wCur: null };
      handle.classList.add("dragging");
    });
    handle.addEventListener("pointermove", (e) => {
      if (!drag2) return;
      if (drag2.mode === "desk") {
        if (Math.abs(e.clientX - drag2.x) > 1) drag2.moved = true;
        const w = Math.round(clamp(drag2.w - (e.clientX - drag2.x), 320, 560));
        drag2.wCur = w;
        const appEl = document.querySelector(".app");
        if (appEl) appEl.style.setProperty("--dock-saved-w", w + "px");
      } else {
        const dy = drag2.y - e.clientY;
        if (Math.abs(dy) > 3) drag2.moved = true;
        const h2 = Math.round(clamp(drag2.startH + dy, drag2.minH, drag2.maxH));
        drag2.curH = h2;
        dock.style.setProperty("--sheet-h", h2 + "px");
      }
    });
    const finish = (e) => {
      if (!drag2) return;
      const d = drag2;
      drag2 = null;
      handle.classList.remove("dragging");
      try {
        handle.releasePointerCapture(e.pointerId);
      } catch (err) {
      }
      if (d.mode === "desk") {
        if (d.moved && d.wCur != null) {
          S2.dockW = d.wCur;
          save();
          const appEl = document.querySelector(".app");
          if (appEl) appEl.style.setProperty("--dock-saved-w", S2.dockW + "px");
        }
      } else {
        if (!d.moved) {
          dock.style.removeProperty("--sheet-h");
          return;
        }
        const hs = dockSheetHeights();
        const height = d.curH != null ? d.curH : dock.getBoundingClientRect().height;
        const near = [["peek", Math.abs(height - hs.peek)], ["half", Math.abs(height - hs.half)], ["full", Math.abs(height - hs.full)]].sort((a, b) => a[1] - b[1])[0][0];
        setDockSnap(near);
      }
    };
    handle.addEventListener("pointerup", finish);
    handle.addEventListener("pointercancel", finish);
    handle.addEventListener("click", () => {
      if (!DOCK_OPEN || !isMobile()) return;
      cycleSnap();
    });
    handle.addEventListener("keydown", (e) => {
      if (!DOCK_OPEN) return;
      if (isMobile()) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          cycleSnap();
        }
      } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        const cur = S2.dockW || Math.round(dock.getBoundingClientRect().width) || 420;
        S2.dockW = Math.round(clamp(cur + (e.key === "ArrowLeft" ? 24 : -24), 320, 560));
        save();
        const appEl = document.querySelector(".app");
        if (appEl) appEl.style.setProperty("--dock-saved-w", S2.dockW + "px");
      }
    });
  })();
  window.addEventListener("resize", () => {
    applyDockSheetSize();
    measureCvRect();
  }, { passive: true });
  window.addEventListener("scroll", measureCvRect, { passive: true, capture: true });
  globalThis.SikaDock = {
    openTab(tab) {
      const t = normDockTab(tab);
      if (t === "copilot") openChat();
      else setDockTab(t);
    },
    close() {
      closeDock();
    },
    getTab() {
      return DOCK_OPEN ? DOCK_TAB : "";
    },
    isOpen() {
      return DOCK_OPEN;
    },
    setSnap(snap) {
      setDockSnap(snap);
    }
  };
  async function clearChat() {
    if (CHAT_BUSY) return;
    cancelVoice();
    try {
      await apiPost("/chat/clear");
      CHAT_HISTORY = [];
      CHAT_LOADED = true;
      stopVoicePlayback();
      revokeVoiceUrls();
      renderChatHistory();
      toast("btc_lord chat cleared");
    } catch (err) {
      if (err.message !== "API key required") toast(`Clear failed: ${err.message}`);
    }
  }
  function playVoiceUrl(url) {
    try {
      if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll("tts");
      stopVoicePlayback();
      VOICE_PLAY.queue = url ? [url] : [];
      playNextVoice();
    } catch {
      toast("Voice playback failed");
    }
  }
  function playVoiceSequence(urls) {
    stopVoicePlayback();
    VOICE_PLAY.queue = Array.isArray(urls) ? urls.slice() : urls ? [urls] : [];
    playNextVoice();
  }
  function speechChunks(raw) {
    const s = String(raw || "").replace(/\s+/g, " ").trim();
    if (!s) return [];
    const CHUNK_TARGET = 300, CHUNK_MAX = 360;
    const sentences = [];
    const re = /.*?[.!?]+(?=\s|$)/g;
    let m, last = 0;
    while (m = re.exec(s)) {
      const t = m[0].trim();
      if (t) sentences.push(t);
      last = re.lastIndex;
    }
    const tail = s.slice(last).trim();
    if (tail) sentences.push(tail);
    if (!sentences.length) sentences.push(s);
    const chunks = [];
    let cur = "", curSents = 0;
    const flush = () => {
      if (cur.trim()) chunks.push(cur.trim());
      cur = "";
      curSents = 0;
    };
    for (const sent of sentences) {
      const piece = sent.trim();
      if (!piece) continue;
      if (piece.length > CHUNK_MAX) {
        flush();
        let buf = "";
        for (const word of piece.split(/\s+/)) {
          if (buf && buf.length + 1 + word.length > CHUNK_TARGET) {
            chunks.push(buf);
            buf = word;
          } else buf = buf ? buf + " " + word : word;
        }
        if (buf) chunks.push(buf);
        continue;
      }
      if (cur && (cur.length + 1 + piece.length > CHUNK_MAX || curSents >= 4)) flush();
      cur = cur ? cur + " " + piece : piece;
      curSents++;
    }
    flush();
    return chunks;
  }
  async function fetchSpokenReply(text, btn) {
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return null;
    }
    const raw = String(text || "").trim();
    if (!raw) return null;
    if (raw.length > 2e4) {
      toast("Reply too long to speak (max 20000 chars)");
      return null;
    }
    const status = await loadVoiceStatus().catch(() => null);
    if (status && !status.tts_configured) {
      toast("Spoken replies are not configured on the server yet.");
      return null;
    }
    const chunks = speechChunks(raw);
    if (!chunks.length) {
      toast("Nothing to speak in that reply.");
      return null;
    }
    const prev = btn ? btn.textContent : "";
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Speaking…";
    }
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll("tts");
    stopVoicePlayback();
    const token = VOICE_PLAY.token;
    const urls = [];
    try {
      for (let i = 0; i < chunks.length; i++) {
        if (token !== VOICE_PLAY.token) break;
        const j = await apiPost("/tts", { text: chunks[i], language_mode: VOICE_PREFS.language_mode, level: VOICE_PREFS.level, voice: VOICE_PREFS.voice, tone: "steady" });
        if (token !== VOICE_PLAY.token) break;
        const v = j && j.voice || {};
        if (!v.audio_b64 || !v.mime) throw new Error("tts_failed");
        const url = b64AudioUrl(v.audio_b64, v.mime);
        urls.push(url);
        VOICE_PLAY.queue.push(url);
        playNextVoice();
      }
      return urls.length ? urls : null;
    } catch (err) {
      if (err.message === "Access key required") return null;
      const hint = err.message === "tts_unavailable" ? "Spoken replies are not configured on the server yet." : err.message === "tts_failed" ? "Voice synthesis failed. Check server logs or provider status." : err.message === "empty_tts_text" ? "Nothing to speak in that reply." : /Rate limited|tts_rate_limited/.test(String(err.message || "")) ? "Voice rate limit hit — wait a minute and try again." : err.message;
      toast(`btc_lord voice failed: ${hint}`);
      return null;
    } finally {
      if (btn) {
        btn.disabled = false;
        if (btn.textContent === "Speaking…") btn.textContent = prev || "Speak";
      }
    }
  }
  function revokeVoiceUrls() {
    for (const u of VOICE_URLS) {
      try {
        URL.revokeObjectURL(u);
      } catch {
      }
    }
    VOICE_URLS.clear();
  }
  function b64AudioUrl(b64, mime) {
    const bin = atob(String(b64));
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const url = URL.createObjectURL(new Blob([bytes], { type: mime || "audio/wav" }));
    VOICE_URLS.add(url);
    return url;
  }
  async function loadVoiceStatus() {
    if (!getApiKey()) return null;
    if (VOICE_STATUS) return VOICE_STATUS;
    try {
      try {
        VOICE_STATUS = await apiGet("/sika/status");
      } catch {
        VOICE_STATUS = await apiGet("/voice/status");
      }
      const mic = $("#sikaChatMic");
      if (mic) {
        const prov = VOICE_STATUS.stt_provider ? ` (${VOICE_STATUS.stt_provider})` : "";
        mic.title = VOICE_STATUS.stt_configured ? VOICE_STATUS.tts_configured ? `Voice input${prov} + spoken replies (click to start, click to stop)` : `Voice input${prov} (spoken replies not configured)` : "Voice input is unavailable on the server right now.";
      }
      const vs = $("#sikaVoice");
      if (vs && Array.isArray(VOICE_STATUS.voices) && VOICE_STATUS.voices.length) {
        const current = VOICE_PREFS.voice || "male";
        vs.replaceChildren(...VOICE_STATUS.voices.map((v) => {
          const opt = document.createElement("option");
          opt.value = v.id || "male";
          opt.textContent = v.label || (v.id === "male" ? "Male" : String(v.id || "").replace(/_/g, " "));
          return opt;
        }));
        if ([...vs.options].some((o) => o.value === current)) vs.value = current;
        else VOICE_PREFS.voice = vs.value;
      }
      syncVoiceControls();
      if (VOICE_STATUS.speech_url_configured === false) {
        setSpeechStatusText("Speech URL not configured", "bad");
      } else if (VOICE_STATUS.tts_configured) {
        setSpeechStatusText(`Speech ready${VOICE_STATUS.tts_provider ? " · " + VOICE_STATUS.tts_provider : ""}`, "ok");
      } else {
        setSpeechStatusText("Speech offline", "bad");
      }
    } catch {
      VOICE_STATUS = null;
    }
    return VOICE_STATUS;
  }
  function pickAudioMime() {
    if (typeof MediaRecorder === "undefined") return "";
    const opts = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    for (const m of opts) {
      try {
        if (!MediaRecorder.isTypeSupported || MediaRecorder.isTypeSupported(m)) return m;
      } catch {
      }
    }
    return "";
  }
  function resetMicUi() {
    const mic = $("#sikaChatMic");
    if (mic) {
      mic.classList.remove("rec");
      mic.setAttribute("aria-pressed", "false");
      mic.disabled = false;
    }
    if (VOICE_TIMER) {
      clearTimeout(VOICE_TIMER);
      VOICE_TIMER = 0;
    }
  }
  function releaseMic() {
    if (VOICE_STREAM) {
      try {
        VOICE_STREAM.getTracks().forEach((t) => t.stop());
      } catch {
      }
      VOICE_STREAM = null;
    }
    VOICE_REC = null;
  }
  function stopVoice() {
    if (!VOICE_REC) return;
    const rec = VOICE_REC;
    resetMicUi();
    if (rec.state !== "inactive") {
      try {
        rec.stop();
      } catch {
      }
    }
  }
  function cancelVoice() {
    if (!VOICE_REC) return;
    VOICE_CANCEL = true;
    stopVoice();
  }
  async function startVoice() {
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll("mic");
    stopVoicePlayback();
    if (CHAT_BUSY) {
      toast("Wait for btc_lord to finish answering");
      return;
    }
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      toast("Voice recording is not supported in this browser");
      return;
    }
    if (VOICE_STATUS && !VOICE_STATUS.stt_configured) {
      toast("Voice input is not configured on the server yet.");
      return;
    }
    loadVoiceStatus().catch(() => {
    });
    if (!VOICE_WARMED) {
      VOICE_WARMED = true;
      if (!VOICE_STATUS || VOICE_STATUS.tts_configured) {
        apiFetch("/api/voice/warm", { method: "POST" }).catch(() => {
        });
      }
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
    } catch {
      toast("Microphone permission denied or unavailable");
      return;
    }
    const mime = pickAudioMime();
    let rec;
    try {
      rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch {
      try {
        stream.getTracks().forEach((t) => t.stop());
      } catch {
      }
      toast("Could not start voice recorder");
      return;
    }
    VOICE_STREAM = stream;
    VOICE_REC = rec;
    VOICE_CHUNKS = [];
    VOICE_CANCEL = false;
    VOICE_STARTED = Date.now();
    rec.ondataavailable = (ev) => {
      if (ev.data && ev.data.size) VOICE_CHUNKS.push(ev.data);
    };
    rec.onerror = () => {
      VOICE_CANCEL = true;
      toast("Voice recording failed");
      releaseMic();
      resetMicUi();
    };
    rec.onstop = () => {
      const chunks = VOICE_CHUNKS.slice();
      VOICE_CHUNKS = [];
      const type = rec.mimeType || mime || "audio/webm";
      const secs = Math.max(1, Math.round((Date.now() - VOICE_STARTED) / 1e3));
      releaseMic();
      resetMicUi();
      if (VOICE_CANCEL) {
        VOICE_CANCEL = false;
        return;
      }
      if (!chunks.length) {
        toast("No audio recorded");
        return;
      }
      sendVoice(new Blob(chunks, { type }), secs).catch((err) => toast(`Voice failed: ${err.message || err}`));
    };
    const mic = $("#sikaChatMic");
    if (mic) {
      mic.classList.add("rec");
      mic.setAttribute("aria-pressed", "true");
    }
    rec.start(250);
    VOICE_TIMER = setTimeout(() => {
      if (VOICE_REC) {
        toast("60s limit reached — sending voice note");
        stopVoice();
      }
    }, 6e4);
    toast("Listening… tap the mic again to stop");
  }
  async function sendVoice(blob, secs) {
    if (VOICE_BUSY || CHAT_BUSY) return;
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return;
    }
    const maxBytes = VOICE_STATUS && VOICE_STATUS.max_upload_bytes || 1e7;
    if (blob.size > maxBytes) {
      toast(`Voice note too large (max ${Math.round(maxBytes / 1e6)} MB)`);
      return;
    }
    VOICE_BUSY = true;
    CHAT_BUSY = true;
    const sendBtn = $("#sikaChatSend"), micBtn = $("#sikaChatMic"), box = $("#sikaChatMsgs");
    sendBtn.disabled = true;
    if (micBtn) micBtn.disabled = true;
    if (!CHAT_HISTORY.length) box.innerHTML = "";
    const userMsg = { role: "user", text: `Voice note (${secs}s)`, ts_ms: Date.now(), symbol: S2.sym, interval: S2.tf, voice: true };
    CHAT_HISTORY.push(userMsg);
    const userBody = appendChatMessage("user", userMsg.text, userMsg);
    const typing = document.createElement("div");
    typing.className = "sika-msg assistant";
    typing.id = "sikaChatTyping";
    typing.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>btc_lord is transcribing &amp; reading your voice note…</span></div></div>`;
    box.appendChild(typing);
    scrollChatBottom(true);
    try {
      const params = new URLSearchParams();
      const voiceSym = /^[A-Z0-9]{3,30}$/.test(String(S2.sym || "")) ? S2.sym : "BTCUSDT";
      params.set("symbol", voiceSym);
      if (S2.tf) {
        params.set("interval", S2.tf);
        params.set("timeframe", S2.tf);
      }
      params.set("language_mode", VOICE_PREFS.language_mode || "gh_english");
      params.set("level", VOICE_PREFS.level || "beginner");
      params.set("voice", VOICE_PREFS.voice || "male");
      params.set("tone", "steady");
      params.set("voice_enabled", "true");
      const qs = params.toString();
      const res = await apiFetch("/api/voice/chat" + (qs ? `?${qs}` : ""), {
        method: "POST",
        headers: { "Content-Type": blob.type || "audio/webm" },
        body: blob
      });
      let j = null;
      try {
        j = await res.json();
      } catch {
      }
      if (!res.ok) throw new Error(errTextFromBody(j, res.status));
      const t = $("#sikaChatTyping");
      if (t) t.remove();
      const transcript = String(j.transcript || "").trim() || "(no transcript)";
      userMsg.text = transcript;
      if (userBody) {
        userBody.textContent = transcript;
        userBody.style.whiteSpace = "pre-wrap";
      }
      const v = j.voice || {};
      let audioUrl = null;
      if (v.audio_b64 && v.mime) {
        try {
          audioUrl = b64AudioUrl(v.audio_b64, v.mime);
        } catch {
        }
      }
      if (audioUrl) playVoiceUrl(audioUrl);
      const replyText = j.reply || "(no reply)";
      const aMsg = { role: "assistant", text: replyText, ts_ms: j.ts_ms || Date.now(), symbol: j.symbol, chart_symbol: j.chart_symbol || S2.sym, interval: j.interval || S2.tf, model: j.model, input_tokens: j.input_tokens, output_tokens: j.output_tokens, requests: j.requests, context_bytes: j.context_bytes, audio_url: audioUrl, mood: v.mood, voice_script: v.script };
      CHAT_HISTORY.push(aMsg);
      appendChatMessage("assistant", replyText, aMsg);
      benMediaFromChat(j);
      chatModelLabel(j.model_slug || j.model);
      CHAT_LOADED = true;
      updateChatCtx();
    } catch (err) {
      const t = $("#sikaChatTyping");
      if (t) t.remove();
      if (err.message === "Access key required") return;
      const hint = err.message === "stt_unavailable" ? "Voice input is not configured on the server yet." : err.message === "empty_transcript" ? "I didn't catch that — try speaking closer to the mic." : err.message === "unsupported_audio_type" ? "This browser audio format is not supported." : err.message === "audio_too_large" ? "Voice note too large (max 10 MB)." : err.message === "llm_unavailable" ? "btc_lord chat is not configured on the server yet." : err.message === "voice_rate_limited" ? "Voice rate limit hit — wait a minute and try again." : err.message === "chat_failed" ? "LLM request failed. Check server logs or provider status." : err.message;
      const eMsg = { role: "assistant", text: `I couldn't answer: ${hint}`, ts_ms: Date.now(), isError: true };
      CHAT_HISTORY.push(eMsg);
      appendChatMessage("assistant", eMsg.text, eMsg);
      toast(`btc_lord voice failed: ${hint}`);
    } finally {
      VOICE_BUSY = false;
      CHAT_BUSY = false;
      sendBtn.disabled = false;
      if (micBtn) micBtn.disabled = false;
      if ($("#sikaChatPanel").classList.contains("on")) {
        try {
          $("#sikaChatInput").focus();
        } catch {
        }
      }
    }
  }
  function benMediaFromChat(j) {
    try {
      const card = globalThis.SikaBenCard;
      if (card && j) card.attachChatPayload(j);
    } catch (e) {
    }
  }
  async function sendChat(text) {
    cancelVoice();
    stopVoicePlayback();
    const msg = String(text || "").trim();
    if (!msg) {
      toast("Type a question for btc_lord");
      return;
    }
    if (msg.length > 1200) {
      toast("Message too long (max 1200 chars)");
      return;
    }
    if (CHAT_BUSY) return;
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return;
    }
    if (CHAT_ABORT) {
      try {
        CHAT_ABORT.abort();
      } catch {
      }
    }
    CHAT_ABORT = new AbortController();
    CHAT_LAST_ASK = msg;
    CHAT_BUSY = true;
    const stopBtn = $("#sikaChatStop");
    if (stopBtn) stopBtn.hidden = false;
    const sendBtn = $("#sikaChatSend"), inp = $("#sikaChatInput"), box = $("#sikaChatMsgs");
    sendBtn.disabled = true;
    if (!CHAT_HISTORY.length) box.innerHTML = "";
    const userMsg = { role: "user", text: msg, ts_ms: Date.now(), symbol: S2.sym, interval: S2.tf };
    CHAT_HISTORY.push(userMsg);
    appendChatMessage("user", msg, userMsg);
    inp.value = "";
    autoGrowChat();
    const typing = document.createElement("div");
    typing.className = "sika-msg assistant";
    typing.id = "sikaChatTyping";
    typing.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>btc_lord is reading the chart + context…</span></div></div>`;
    box.appendChild(typing);
    scrollChatBottom(true);
    try {
      const chatSym = /^[A-Z0-9]{3,30}$/.test(String(S2.sym || "")) ? S2.sym : "BTCUSDT";
      const body = { message: msg, symbol: chatSym, timeframe: S2.tf, interval: S2.tf, language_mode: VOICE_PREFS.language_mode || "gh_english", level: VOICE_PREFS.level || "beginner", live_price: +meta.last > 0 ? +meta.last : void 0 };
      const j = await apiPost("/chat", body, { signal: CHAT_ABORT.signal });
      const t = $("#sikaChatTyping");
      if (t) t.remove();
      const replyText = j.reply || "(no reply)";
      const aMsg = { role: "assistant", text: replyText, ts_ms: j.ts_ms || Date.now(), symbol: j.symbol, chart_symbol: j.chart_symbol || S2.sym, interval: j.interval || S2.tf, model: j.model, input_tokens: j.input_tokens, output_tokens: j.output_tokens, requests: j.requests, context_bytes: j.context_bytes };
      CHAT_HISTORY.push(aMsg);
      appendChatMessage("assistant", replyText, aMsg);
      benMediaFromChat(j);
      chatModelLabel(j.model_slug || j.model);
      CHAT_LOADED = true;
      updateChatCtx();
      if (VOICE_PREFS.autoSpeak && replyText) {
        const speakBtn = [...box.querySelectorAll(".sika-msg.assistant:last-child button.sika-copy")].find((b) => b.textContent === "Speak");
        setTimeout(async () => {
          const urls = await fetchSpokenReply(replyText, null).catch(() => null);
          if (urls && urls.length) {
            aMsg.tts_urls = urls;
            aMsg.tts_url = urls[0];
            if (speakBtn) {
              speakBtn.textContent = "Replay";
              speakBtn.title = "Replay spoken reply";
              speakBtn.onclick = () => playVoiceSequence(urls);
            }
          }
        }, 60);
      }
    } catch (err) {
      const t = $("#sikaChatTyping");
      if (t) t.remove();
      if (err.message === "Access key required") {
        CHAT_BUSY = false;
        sendBtn.disabled = false;
        return;
      }
      if (err && (err.name === "AbortError" || /aborted/i.test(String(err.message || "")))) {
        toast("Stopped");
        return;
      }
      const hint = err.message === "llm_unavailable" ? "btc_lord chat is not configured on the server yet." : err.message === "chat_failed" ? "LLM request failed. Check server logs or provider status." : err.message;
      const eMsg = { role: "assistant", text: `I couldn't answer: ${hint}`, ts_ms: Date.now(), isError: true };
      CHAT_HISTORY.push(eMsg);
      appendChatMessage("assistant", eMsg.text, eMsg);
      toast(`btc_lord chat failed: ${hint}`);
    } finally {
      CHAT_BUSY = false;
      CHAT_ABORT = null;
      const stopBtn2 = $("#sikaChatStop");
      if (stopBtn2) stopBtn2.hidden = true;
      sendBtn.disabled = false;
      if ($("#sikaChatPanel").classList.contains("on")) {
        try {
          inp.focus();
        } catch {
        }
      }
    }
  }
  (function initFab() {
    const fab = $("#sikaChatFab");
    if (!fab) return;
    const GAP = 8;
    const size = () => fab.offsetWidth || 46;
    const axisReserve = () => {
      const tier = window.innerWidth <= 680 ? 62 : window.innerWidth <= 1099 ? 70 : 78;
      const cv2 = document.querySelector("#cv");
      const right = cv2 ? cv2.getBoundingClientRect().right : window.innerWidth;
      return Math.max(8, window.innerWidth - (right - tier) + 4);
    };
    const topBound = () => {
      const tb = document.querySelector(".topbar");
      return (tb ? tb.getBoundingClientRect().bottom : 0) + 8;
    };
    const bottomBound = () => {
      const tw = document.querySelector(".dock-wrap");
      return window.innerHeight - (tw ? tw.offsetHeight : 0) - size() - 8;
    };
    const clampY = (y) => Math.min(Math.max(y, topBound()), Math.max(topBound(), bottomBound()));
    const place = (edge, yPct) => {
      const s = size();
      const y = clampY(Math.round(yPct * window.innerHeight));
      fab.style.left = (edge === "left" ? GAP : Math.max(GAP, window.innerWidth - s - Math.max(GAP, axisReserve()))) + "px";
      fab.style.right = "auto";
      fab.style.top = y + "px";
      fab.style.bottom = "auto";
    };
    let curEdge = S2.fabEdge || "right";
    let curY = Number.isFinite(S2.fabYPct) ? S2.fabYPct : null;
    const bootPlace = () => {
      if (!fab.offsetWidth) return;
      if (curY == null) {
        const r = fab.getBoundingClientRect();
        if (!S2.fabEdge) curEdge = r.left < window.innerWidth / 2 ? "left" : "right";
        curY = Math.min(Math.max(r.top / window.innerHeight, 0.05), 0.92);
      }
      place(curEdge, curY);
    };
    bootPlace();
    let drag2 = null;
    let suppressClick = false;
    fab.addEventListener("pointerdown", (e) => {
      if (e.button != null && e.button !== 0) return;
      const r = fab.getBoundingClientRect();
      drag2 = { id: e.pointerId, x0: e.clientX, y0: e.clientY, ox: r.left, oy: r.top, moved: 0, started: false };
      try {
        fab.setPointerCapture(e.pointerId);
      } catch {
      }
    });
    fab.addEventListener("pointermove", (e) => {
      if (!drag2 || e.pointerId !== drag2.id) return;
      const dx = e.clientX - drag2.x0;
      const dy = e.clientY - drag2.y0;
      drag2.moved = Math.max(drag2.moved, Math.hypot(dx, dy));
      if (!drag2.started && drag2.moved >= 6) {
        drag2.started = true;
        fab.classList.add("dragging");
      }
      if (!drag2.started) return;
      const s = size();
      fab.style.left = Math.min(Math.max(drag2.ox + dx, GAP), window.innerWidth - s - GAP) + "px";
      fab.style.right = "auto";
      fab.style.top = clampY(drag2.oy + dy) + "px";
      fab.style.bottom = "auto";
    });
    const endDrag = (e) => {
      if (!drag2 || e && e.pointerId !== drag2.id) return;
      const started = drag2.started;
      try {
        fab.releasePointerCapture(drag2.id);
      } catch {
      }
      drag2 = null;
      fab.classList.remove("dragging");
      if (!started) return;
      suppressClick = true;
      setTimeout(() => {
        suppressClick = false;
      }, 0);
      const r = fab.getBoundingClientRect();
      const rightX = Math.max(GAP, window.innerWidth - r.width - Math.max(GAP, axisReserve()));
      curEdge = r.left - GAP <= rightX - r.left ? "left" : "right";
      curY = Math.round(r.top / window.innerHeight * 1e3) / 1e3;
      S2.fabEdge = curEdge;
      S2.fabYPct = curY;
      save();
      place(curEdge, curY);
    };
    fab.addEventListener("pointerup", endDrag);
    fab.addEventListener("pointercancel", endDrag);
    fab.addEventListener("click", () => {
      if (suppressClick) return;
      if (DOCK_OPEN && DOCK_TAB === "copilot") closeChat();
      else openChat();
    });
    window.addEventListener("resize", () => {
      if (curY != null) place(curEdge, curY);
    }, { passive: true });
    let idle = null;
    const wake = () => {
      if (fab.classList.contains("dim")) fab.classList.remove("dim");
      clearTimeout(idle);
      idle = setTimeout(() => fab.classList.add("dim"), 4e3);
    };
    ["pointermove", "pointerdown", "keydown", "touchstart"].forEach((t) => window.addEventListener(t, wake, { passive: true }));
    fab.addEventListener("pointerenter", wake);
    wake();
  })();
  $("#sikaChatClose").onclick = closeChat;
  $("#sikaChatClear").onclick = clearChat;
  $("#sikaChatForm").onsubmit = (e) => {
    e.preventDefault();
    sendChat($("#sikaChatInput").value);
  };
  $("#sikaChatMic").onclick = () => {
    if (VOICE_REC) stopVoice();
    else startVoice();
  };
  $("#sikaChatStop") && ($("#sikaChatStop").onclick = () => {
    if (CHAT_ABORT) {
      try {
        CHAT_ABORT.abort();
      } catch {
      }
    }
    toast("Stopping…");
  });
  $("#sikaVoiceBtn") && ($("#sikaVoiceBtn").onclick = (e) => {
    e.stopPropagation();
    const pop = $("#sikaVoicePop");
    if (!pop) return;
    const open = pop.hidden;
    pop.hidden = !open;
    $("#sikaVoiceBtn").setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("click", (e) => {
    const pop = $("#sikaVoicePop"), btn = $("#sikaVoiceBtn");
    if (!pop || pop.hidden) return;
    if (!pop.contains(e.target) && !btn.contains(e.target)) {
      pop.hidden = true;
      btn.setAttribute("aria-expanded", "false");
    }
  });
  $("#sikaSuggestMore") && ($("#sikaSuggestMore").onclick = () => {
    const box = $("#sikaChatSuggest");
    if (!box) return;
    const open = box.classList.toggle("expanded");
    $("#sikaSuggestMore").setAttribute("aria-expanded", String(open));
    $("#sikaSuggestMore").textContent = open ? "Less" : "More";
  });
  $("#sikaChatJump") && ($("#sikaChatJump").onclick = () => scrollChatBottom(true));
  ["sikaLang", "sikaLevel", "sikaVoice"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.onchange = applyVoiceControlChange;
  });
  $("#sikaAutoSpeak") && ($("#sikaAutoSpeak").onclick = () => {
    VOICE_PREFS.autoSpeak = !VOICE_PREFS.autoSpeak;
    saveVoicePrefs();
    syncVoiceControls();
    if (VOICE_PREFS.autoSpeak) {
      unlockVoiceAudio();
      apiFetch("/api/voice/warm", { method: "POST" }).catch(() => {
      });
    }
    toast(VOICE_PREFS.autoSpeak ? "Auto-Speak ON" : "Auto-Speak OFF");
  });
  ["pointerdown", "touchstart", "keydown"].forEach((ev) => window.addEventListener(ev, unlockVoiceAudio, { capture: true, passive: true }));
  $("#bSaveSpeechUrl") && ($("#bSaveSpeechUrl").onclick = saveSpeechSettings);
  syncVoiceControls();
  $("#sikaChatInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendChat($("#sikaChatInput").value);
    }
  });
  $("#sikaChatInput").addEventListener("input", autoGrowChat);
  $("#sikaChatMsgs") && $("#sikaChatMsgs").addEventListener("scroll", () => {
    syncChatJump();
  }, { passive: true });
  $("#sikaChatInput") && $("#sikaChatInput").addEventListener("focus", () => {
    setTimeout(syncKeyboardInset, 60);
  });
  $("#sikaChatInput") && $("#sikaChatInput").addEventListener("blur", () => setTimeout(() => document.documentElement.style.setProperty("--kb-offset", "0px"), 80));
  $("#sikaChatSuggest").onclick = (e) => {
    const b = e.target.closest("[data-ask]");
    if (!b) return;
    if (!$("#sikaChatPanel").classList.contains("on")) openChat();
    sendChat(b.dataset.ask);
  };
  function openSetup(focusEma = false) {
    $("#setupModal").classList.add("on");
    renderEmaChips();
    syncFpSetupInputs();
    loadVoiceStatus().catch(() => {
    });
    syncVoiceControls();
    if (focusEma) setTimeout(() => $("#emaIn").focus(), 80);
  }
  function closeSetup() {
    commitVolEma(true);
    updateMacdCfg();
    updateSmcCfg();
    commitFpCfg();
    $("#setupModal").classList.remove("on");
  }
  $("#bSetup").onclick = () => openSetup(false);
  $("#bEmaSheet").onclick = () => openSetup(true);
  $("#bCloseSetup").onclick = closeSetup;
  $("#setupModal").onclick = (e) => {
    if (e.target === $("#setupModal")) closeSetup();
  };
  function renderEmaChips() {
    $("#emaChips").innerHTML = S2.emas.map((em, idx) => {
      const dc = dispCol(em.c);
      return `<span class="chip ${em.on ? "" : "off"}" data-idx="${idx}" style="${em.on ? `border-color:${esc(dc)}` : ""}"><span class="sw" style="background:${esc(dc)}"></span><span>EMA ${em.p}</span><span class="x" data-del="${idx}">&times;</span></span>`;
    }).join("");
  }
  function addCustomEma() {
    const raw = parseInt($("#emaIn").value, 10);
    if (!Number.isFinite(raw) || raw < 2 || raw > 1e3) {
      toast("Enter EMA 2–1000");
      return;
    }
    const ex = S2.emas.find((e) => e.p === raw);
    if (ex) ex.on = true;
    else {
      const used = new Set(S2.emas.map((e) => e.c));
      S2.emas.push({ p: raw, c: EMA_PALETTE.find((c) => !used.has(c)) || EMA_PALETTE[S2.emas.length % EMA_PALETTE.length], on: true });
      S2.emas.sort((a, b) => a.p - b.p);
    }
    emaVersion++;
    $("#emaIn").value = "";
    IC.k = "";
    lastLg = "";
    renderEmaChips();
    save();
    render();
  }
  $("#emaAdd").onclick = addCustomEma;
  $("#emaIn").addEventListener("keydown", (e) => {
    if (e.key === "Enter") addCustomEma();
  });
  $("#emaChips").onclick = (e) => {
    const del = e.target.getAttribute("data-del");
    if (del != null) {
      S2.emas.splice(Number(del), 1);
      emaVersion++;
      IC.k = "";
      lastLg = "";
      renderEmaChips();
      save();
      render();
      return;
    }
    const chip = e.target.closest(".chip");
    if (chip && S2.emas[Number(chip.dataset.idx)]) {
      S2.emas[Number(chip.dataset.idx)].on = !S2.emas[Number(chip.dataset.idx)].on;
      emaVersion++;
      IC.k = "";
      lastLg = "";
      renderEmaChips();
      save();
      render();
    }
  };
  $("#volEmaIn").value = S2.volEma;
  function commitVolEma(silent = false) {
    const v = parseInt($("#volEmaIn").value, 10);
    if (!Number.isFinite(v) || v < 2 || v > 500) {
      $("#volEmaIn").value = S2.volEma;
      if (!silent) toast("Volume EMA must be 2–500");
      return false;
    }
    if (v !== S2.volEma) {
      S2.volEma = v;
      IC.k = "";
      save();
      render();
    }
    return true;
  }
  $("#volEmaIn").onchange = () => commitVolEma(false);
  $("#macdFast").value = S2.macdCfg[0];
  $("#macdSlow").value = S2.macdCfg[1];
  $("#macdSig").value = S2.macdCfg[2];
  function updateMacdCfg() {
    const f = clamp(parseInt($("#macdFast").value, 10) || 12, 2, 200), s = clamp(parseInt($("#macdSlow").value, 10) || 26, f + 1, 400), g = clamp(parseInt($("#macdSig").value, 10) || 9, 2, 100);
    $("#macdFast").value = f;
    $("#macdSlow").value = s;
    $("#macdSig").value = g;
    if (S2.macdCfg[0] !== f || S2.macdCfg[1] !== s || S2.macdCfg[2] !== g) {
      S2.macdCfg = [f, s, g];
      IC.k = "";
      save();
      render();
    }
  }
  $("#macdFast").onchange = updateMacdCfg;
  $("#macdSlow").onchange = updateMacdCfg;
  $("#macdSig").onchange = updateMacdCfg;
  $("#smcSwLen").value = S2.smcCfg.sw;
  $("#smcItLen").value = S2.smcCfg.it;
  $("#smcEqLen").value = S2.smcCfg.eq;
  function updateSmcCfg() {
    const sw = clamp(parseInt($("#smcSwLen").value, 10) || 50, 15, 150), it = clamp(parseInt($("#smcItLen").value, 10) || 5, 2, 25), eq = clamp(parseInt($("#smcEqLen").value, 10) || 3, 2, 15);
    $("#smcSwLen").value = sw;
    $("#smcItLen").value = it;
    $("#smcEqLen").value = eq;
    if (S2.smcCfg.sw !== sw || S2.smcCfg.it !== it || S2.smcCfg.eq !== eq) {
      S2.smcCfg = { sw, it, eq };
      SMC_CACHE.k = "";
      save();
      render();
    }
  }
  $("#smcSwLen").onchange = updateSmcCfg;
  $("#smcItLen").onchange = updateSmcCfg;
  $("#smcEqLen").onchange = updateSmcCfg;
  async function fetchMovers() {
    if (!getApiKey()) return;
    const mvPane = $("#paneMovers");
    if (mvPane && !movers.length && navigator.onLine !== false) setPanelState(mvPane, "loading", "Loading markets…");
    try {
      const all = await apiGet("/market/movers");
      if (!Array.isArray(all)) throw new Error("Unexpected movers payload");
      movers = all.filter((x) => x.symbol && x.symbol.endsWith("USDT") && +x.quoteVolume >= 1e7).map((x) => ({ sym: x.symbol, px: +x.lastPrice, pct: +x.priceChangePercent, qv: +x.quoteVolume }));
      moversData = movers;
      const topHot = [...movers].sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 24).map((x) => x.sym);
      $("#syms").innerHTML = [.../* @__PURE__ */ new Set(["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", ...topHot])].map((s) => `<option value="${esc(s)}"></option>`).join("");
      if (mvPane) setPanelState(mvPane, movers.length ? "ready" : "empty", "No markets matched.");
      renderMoversUI();
    } catch (err) {
      if (err.message === "Access key required") return;
      const list = $("#mvList");
      if (mvPane) setPanelState(mvPane, navigator.onLine === false ? "offline" : "error", navigator.onLine === false ? "Offline — reconnecting…" : "Markets unavailable: " + err.message);
      if (list) list.replaceChildren();
    }
  }
  const setDot = (c) => $("#dot").className = "dot " + c;
  async function readErrMsg(resp) {
    try {
      const j = JSON.parse(await resp.text());
      return errTextFromBody(j, resp.status);
    } catch {
      return `Request failed (HTTP ${resp.status})`;
    }
  }
  async function apiGet(path) {
    const r = await apiFetch("/api" + path);
    if (!r.ok) throw new Error(await readErrMsg(r));
    return await r.json();
  }
  const mapK = (a) => {
    if (a.length >= 12) return { t: a[0], o: +a[1], h: +a[2], l: +a[3], c: +a[4], v: +a[5], qv: +a[7], tbv: a[9] != null && isFinite(+a[9]) ? +a[9] : null };
    return { t: a[0], o: +a[1], h: +a[2], l: +a[3], c: +a[4], v: +a[5], qv: a[6] != null ? +a[6] : 0, tbv: null };
  };
  async function syncIndicatorMemory(g = gen) {
    if (!getApiKey()) return;
    try {
      await apiGet(`/market/indicators?symbol=${encodeURIComponent(S2.sym)}&interval=${encodeURIComponent(S2.tf)}`);
    } catch {
    }
  }
  async function load() {
    if (!getApiKey()) {
      showKeyModal("Enter the session access key to load data");
      return;
    }
    const g = ++gen;
    if (ws) {
      ws.onclose = null;
      ws.onerror = null;
      ws.close();
      ws = null;
    }
    if (dws) {
      dws.onclose = null;
      dws.close();
      dws = null;
    }
    klinesMap.clear();
    fpBarsMap.clear();
    fpCache.clear();
    fpBars = [];
    tape = [];
    depth = { b: [], a: [] };
    fpPartialSince.clear();
    FP_BF = { token: FP_BF.token + 1, barT: 0, loading: false, buffer: [] };
    meta.health = { dedupCount: 0, gapEvents: 0, invariantFailures: 0, parseErrors: 0, backfillErrors: 0, wsMarketReconnects: 0, wsPublicReconnects: 0, rateLimited: false, lastError: "", lastAggId: 0, lastMsgMs: 0 };
    clientInvFails = 0;
    setDot("");
    noMore = false;
    lastMsgTs = 0;
    loadOk = false;
    clearTimeout(RT);
    STALE = false;
    document.documentElement.classList.remove("is-stale");
    {
      const cc = cacheGet();
      if (cc && cc.length > 30) {
        candles = cc.map((a) => ({ t: a[0], o: a[1], h: a[2], l: a[3], c: a[4], v: a[5], qv: a[6], tbv: a[7] }));
        klinesMap = new Map(candles.map((c) => [c.t, c]));
        rebuildCandles();
        rebuildFpBars();
        tick = { last: candles[candles.length - 1].c, pct: 0 };
        V.off = 8;
        V.yman = false;
        prevLast = null;
        IC.k = "";
        SMC_CACHE.k = "";
        if (S2.fp) applyResponsiveFpDefaults();
        else {
          V.fpFollow = true;
          V.fpLo = null;
          V.fpHi = null;
          V.fpRangeAt = 0;
          V.fpLastBarT = 0;
          V.fpUserAt = 0;
        }
        STALE = true;
        loadOk = true;
        document.documentElement.classList.add("is-stale");
        paint();
      }
    }
    setEmpty("loading");
    try {
      const snap = await apiGet(`/market/snapshot?symbol=${encodeURIComponent(S2.sym)}&interval=${S2.tf}&limit=1000`);
      if (g !== gen) return;
      const k = snap.klines, t = snap.ticker || {}, p = snap.premium || {}, o = snap.openInterest || {};
      if (!Array.isArray(k) || !k.length) throw new Error(`No klines returned for ${S2.sym}`);
      candles = k.map(mapK);
      klinesMap = new Map(candles.map((c) => [c.t, c]));
      rebuildCandles();
      rebuildFpBars();
      tick = { last: +t.lastPrice, pct: +t.priceChangePercent, hi: +t.highPrice, lo: +t.lowPrice, qv: +t.quoteVolume, mark: +p.markPrice, fr: +p.lastFundingRate, nft: +p.nextFundingTime, oi: o.openInterest != null ? +o.openInterest : null };
      V.off = 8;
      V.yman = false;
      prevLast = null;
      IC.k = "";
      SMC_CACHE.k = "";
      loadOk = true;
      STALE = false;
      RT_D = 0;
      document.documentElement.classList.remove("is-stale");
      setEmpty("");
      setTimeout(cachePut, 0);
      if (S2.fp) applyResponsiveFpDefaults();
      else {
        V.fpFollow = true;
        V.fpLo = null;
        V.fpHi = null;
        V.fpRangeAt = 0;
        V.fpLastBarT = 0;
        V.fpUserAt = 0;
      }
      paint();
      connect(g);
      connectDepth(g);
      loadSpec(g);
      syncIndicatorMemory(g);
      sendDemand();
      if (TA) TA.onChartSnapshot(S2.sym, S2.tf);
    } catch (err) {
      if (g !== gen || err.message === "Access key required") return;
      setDot("err");
      setEmpty("error", err.message);
      clearTimeout(RT);
      RT = setTimeout(() => load(), RT_D = Math.min((RT_D || 2500) * 1.8, 3e4));
      if (STALE) {
        toast("Offline: showing the last cached chart");
        return;
      }
      loadOk = false;
      $("#px").textContent = "Error";
      $("#pc").textContent = "--";
      $("#pc").className = "";
      toast(`Load failed (${S2.sym}): ${err.message || err}`);
    }
  }
  async function more() {
    if (loadingMore || noMore || !candles.length || !loadOk || Date.now() < moreCooldownUntil) return;
    loadingMore = true;
    const g = gen;
    try {
      const k = await apiGet(`/market/klines?symbol=${encodeURIComponent(S2.sym)}&interval=${S2.tf}&limit=1000&endTime=${candles[0].t - 1}`);
      if (g !== gen) return;
      if (!Array.isArray(k)) throw new Error("Invalid history payload");
      if (!k.length) noMore = true;
      else {
        const older = k.map(mapK);
        for (const c of older) klinesMap.set(c.t, c);
        candles = older.concat(candles);
        IC.k = "";
        SMC_CACHE.k = "";
        rebuildFpBars();
      }
    } catch (err) {
      moreCooldownUntil = Date.now() + 8e3;
      toast(`History error: ${err.message || err}`);
    } finally {
      loadingMore = false;
    }
    render();
  }
  function connect(g) {
    const s = S2.sym.toLowerCase();
    fpStartBackfill(g);
    try {
      ws = new WebSocket(`${WSURL}${s}@aggTrade/${s}@kline_${S2.tf}/${s}@ticker/${s}@markPrice@1s/${s}@forceOrder`);
    } catch {
      setDot("err");
      return;
    }
    ws.onopen = () => {
      if (g === gen) {
        lastMsgTs = Date.now();
        WS_BO = 0;
        setDot("live");
        syncHealthLeds("live", "LIVE");
      }
    };
    ws.onerror = () => {
      if (g === gen) {
        setDot("err");
        meta.health.lastError = "market ws error";
      }
    };
    ws.onclose = () => {
      if (g !== gen) return;
      const curT = fpCurrentBarT();
      if (curT != null) fpMarkPartial(curT, Date.now());
      FP_BF.token++;
      FP_BF.loading = false;
      FP_BF.buffer = [];
      setDot("err");
      meta.health.wsMarketReconnects++;
      syncHealthLeds("reconnecting", "RETRYING");
      setTimeout(() => g === gen && loadOk && connect(g), WS_BO = Math.min((WS_BO || 1200) * 1.8, 2e4));
    };
    ws.onmessage = (ev) => {
      if (g !== gen) return;
      let m;
      try {
        m = JSON.parse(ev.data);
      } catch {
        meta.health.parseErrors++;
        return;
      }
      const d = m.data, st = m.stream || "";
      if (!d) return;
      lastMsgTs = Date.now();
      setDot("live");
      if (st.includes("@aggTrade")) {
        const p = +d.p, q = +d.q, tm = +d.T, isBuy = !d.m;
        if (p > 0) {
          tick.last = p;
          if (FP_BF.loading) {
            FP_BF.buffer.push({ p: d.p, q: d.q, T: tm, m: !!d.m, a: d.a });
          } else {
            fpAddTrade(d.p, d.q, tm, isBuy, d.a);
            const ivm = IV[S2.tf], last = candles[candles.length - 1];
            if (last) {
              if (S2.tf !== "1M" && S2.tf !== "1w" && tm >= last.t + ivm) {
                const nc = { t: Math.floor(tm / ivm) * ivm, o: p, h: p, l: p, c: p, v: q, qv: p * q, tbv: isBuy ? q : 0 };
                candles.push(nc);
                klinesMap.set(nc.t, nc);
                if (candles.length > 6e3) candles.shift();
              } else if (tm >= last.t) {
                last.c = p;
                if (p > last.h) last.h = p;
                if (p < last.l) last.l = p;
                last.v += q;
                if (isBuy) last.tbv = (last.tbv || 0) + q;
                klinesMap.set(last.t, last);
              }
            }
          }
        }
      } else if (st.includes("@kline")) {
        const k = d.k, tbv = k.V != null && isFinite(+k.V) ? +k.V : null, c = { t: k.t, o: +k.o, h: +k.h, l: +k.l, c: +k.c, v: +k.v, qv: +k.q, tbv };
        klinesMap.set(c.t, c);
        fpApplyKline(c);
        rebuildCandles();
        if (c.c > 0) tick.last = c.c;
      } else if (st.includes("@forceOrder")) {
        fpApplyLiq(d);
      } else if (st.includes("@ticker")) Object.assign(tick, { last: +d.c, pct: +d.P, hi: +d.h, lo: +d.l, qv: +d.q });
      else if (st.includes("@markPrice")) Object.assign(tick, { mark: +d.p, fr: +d.r, nft: +d.T });
      if (!PQ) PQ = requestAnimationFrame(() => {
        PQ = 0;
        paint();
      });
    };
  }
  setInterval(async () => {
    if (!candles.length || !loadOk || pollBusy || document.hidden) return;
    const g = gen, now = Date.now();
    if (ws && ws.readyState === WebSocket.OPEN && now - lastMsgTs < 3e3) return;
    if (ws && ws.readyState === WebSocket.OPEN && now - lastMsgTs > 1e4) {
      try {
        ws.close();
      } catch {
      }
    }
    pollBusy = true;
    try {
      const snap = await apiGet(`/market/snapshot?symbol=${encodeURIComponent(S2.sym)}&interval=${S2.tf}&limit=5`);
      if (g !== gen) return;
      const k = snap.klines || [], t = snap.ticker || {}, p = snap.premium || {};
      for (const c of k.map(mapK)) {
        klinesMap.set(c.t, c);
        const last = candles[candles.length - 1];
        if (last && last.t === c.t) candles[candles.length - 1] = c;
        else if (!last || c.t > last.t) {
          candles.push(c);
          if (candles.length > 6e3) candles.shift();
        }
      }
      rebuildCandles();
      Object.assign(tick, { last: +t.lastPrice, pct: +t.priceChangePercent, hi: +t.highPrice, lo: +t.lowPrice, qv: +t.quoteVolume, mark: +p.markPrice, fr: +p.lastFundingRate, nft: +p.nextFundingTime });
      setDot("live");
      paint();
    } catch {
      setDot("err");
    } finally {
      pollBusy = false;
    }
  }, 2500);
  setInterval(() => {
    if (loadOk) apiGet(`/market/open-interest?symbol=${encodeURIComponent(S2.sym)}`).then((o) => {
      tick.oi = +o.openInterest;
      paint();
    }).catch(() => {
    });
  }, 3e4);
  setInterval(() => {
    if (loadOk) syncIndicatorMemory();
  }, 3e4);
  setInterval(() => {
    if (!document.hidden) fetchMovers();
  }, 3e4);
  setInterval(() => {
    if (S2.risk && RI.tab === "third" && !RI.loading.third && !document.hidden) riskLoad("third", true);
  }, 15e3);
  setInterval(() => {
    if (loadOk && !document.hidden) paint();
  }, 1e3);
  function paint() {
    if (!candles.length || !loadOk) return;
    meta.symbol = S2.sym;
    meta.tf = S2.tf;
    meta.tfSec = (IV[S2.tf] || 6e4) / 1e3;
    const last = +tick.last || 0;
    if (last > 0) meta.last = last;
    meta.mark = +tick.mark || meta.mark;
    meta.funding = +tick.fr || 0;
    meta.nextFunding = +tick.nft || 0;
    meta.hi24 = +tick.hi || 0;
    meta.lo24 = +tick.lo || 0;
    meta.qv24 = +tick.qv || 0;
    meta.pct24h = +tick.pct || 0;
    meta.oi = tick.oi != null ? +tick.oi : meta.oi;
    {
      const nowMs = Date.now();
      meta.tps = rollTps(tpsQ, nowMs);
      tick.tps = meta.tps;
    }
    const hot = isInteracting();
    if (!hot) {
      syncFpFromTick();
      const tNow = performance.now();
      if (tNow - lastDomPaint >= 250) {
        lastDomPaint = tNow;
        updateMetaUI();
        updateCardsUI();
      }
    }
    render();
  }
  const SMC_LAYER_META = [["sw", "Swing BOS"], ["it", "Internal"], ["ob", "Order Blocks"], ["fvg", "FVGs"], ["eq", "EQH/EQL"], ["hl", "Strong/Weak"], ["pd", "Prem/Disc"]];
  let SMC_CACHE = { k: "", ctx: null }, smcDetailOpen = false;
  function smcData() {
    if (!candles.length || !loadOk) return null;
    const f = candles[0], l = candles[candles.length - 1], smcKey = `${S2.smcCfg.sw},${S2.smcCfg.it},${S2.smcCfg.eq}`, k = `${S2.sym}|${S2.tf}|${candles.length}|${f.t}|${l.t}|${l.h}|${l.l}|${l.c}|${smcKey}`;
    if (SMC_CACHE.k !== k) SMC_CACHE = { k, ctx: buildSmcContext(candles, S2.smcCfg) };
    return SMC_CACHE.ctx;
  }
  function inkOn(col) {
    const m = /^#([0-9a-f]{6})$/i.exec(String(col).trim());
    if (!m) return "#fff";
    const n = parseInt(m[1], 16), lin = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    const L = 0.2126 * lin(n >> 16) + 0.7152 * lin(n >> 8 & 255) + 0.0722 * lin(n & 255);
    return (L + 0.05) / 0.053 > 1.05 / (L + 0.05) ? "#0b0d10" : "#fff";
  }
  const RI = {
    tab: "weather",
    cache: { weather: null, news: null, xray: null, third: null },
    loading: { weather: false, news: false, xray: false, third: false },
    error: { weather: null, news: null, xray: null, third: null },
    newsRowMap: {},
    statusPromise: null,
    hideUsd: (() => {
      try {
        return localStorage.getItem("sikax7_risk_hide_usd") === "1";
      } catch {
        return false;
      }
    })(),
    form: (() => {
      try {
        return JSON.parse(localStorage.getItem("sikax7_risk_xray_form") || "{}") || {};
      } catch {
        return {};
      }
    })()
  };
  const RI_LEGACY_PATHS = { weather: "/risk/weather", news: "/risk/news-trigger", xray: "/risk/xray" };
  setRiskHideUsd(RI.hideUsd);
  function riWeatherStatus(d) {
    const ok = !!(d && d.available !== false && !d.error);
    const raw = ok ? String(d.regime || "NORMAL").toUpperCase() : "";
    const ar3 = ok && d.ar3_pct6m != null ? ` · AR3 ${riNum(d.ar3_pct6m, 0, "th")}` : "";
    if (raw === "HIGH_FRAGILITY") return { key: "high", label: UI.highFragility, short: "High", cls: "high", raw, title: `Risk Intel · High fragility${ar3} · 4H closed bars · context only` };
    if (raw === "CALM_DISPERSED") return { key: "calm", label: "Calm", short: "Calm", cls: "calm", raw, title: `Risk Intel · calm market weather${ar3} · 4H closed bars · context only` };
    if (raw === "NORMAL") return { key: "normal", label: "Normal", short: "Normal", cls: "normal", raw, title: `Risk Intel · normal market weather${ar3} · 4H closed bars · context only` };
    return { key: "unknown", label: "--", short: "--", cls: "", raw, title: "Risk Intel · waiting for 4H market weather · context only" };
  }
  function riApplyWeatherStatus(d) {
    if (d === void 0) d = RI.cache.weather;
    const st = riWeatherStatus(d);
    const pill = $("#riStatusPill"), txt = $("#riStatusText"), dot = $("#riStatusDot");
    if (pill) {
      pill.classList.remove("calm", "normal", "high");
      if (st.cls) pill.classList.add(st.cls);
      pill.dataset.regime = st.raw || "";
      pill.title = st.title;
    }
    if (dot) {
      dot.classList.remove("calm", "normal", "high");
      if (st.cls) dot.classList.add(st.cls);
    }
    if (txt) txt.textContent = st.label;
    const rad = $("#sikaCtxRadar");
    if (rad) {
      rad.innerHTML = `<i class="ri-dot ${esc(st.cls)}" aria-hidden="true"></i>Risk Intel · <b>${esc(st.label)}</b>`;
      rad.title = st.title;
    }
  }
  async function loadRiskStatus(force) {
    if (!getApiKey()) {
      riApplyWeatherStatus(null);
      return;
    }
    if (!force && RI.cache.weather) {
      riApplyWeatherStatus(RI.cache.weather);
      return;
    }
    if (RI.statusPromise) return RI.statusPromise;
    RI.statusPromise = (async () => {
      try {
        const d = await apiGet("/risk-intel/weather");
        RI.cache.weather = d;
        riApplyWeatherStatus(d);
        if (S2.risk && RI.tab === "weather" && !RI.loading.weather) riskPaint();
      } catch (e) {
        if (e.message !== "API key required") riApplyWeatherStatus(RI.cache.weather);
      } finally {
        RI.statusPromise = null;
      }
    })();
    return RI.statusPromise;
  }
  function riMoverRows(rows, withWhy) {
    return rows.map((m) => {
      const ret = Number(m["ret%"]), resid = Number(m["resid%"]), z = Number(m.z), vz = Number(m.volZ);
      const cls = ret >= 0 ? "up" : "dn";
      return `<tr>
      <td><b>${esc(m.coin || "")}</b></td>
      <td><span class="risk-pill ${m.tier === "CORE" ? "acc" : ""}">${esc(m.tier || "–")}</span></td>
      <td class="num ${cls}">${riSigned(ret, 2)}</td>
      <td class="num ${resid >= 0 ? "up" : "dn"}">${riSigned(resid, 2)}</td>
      <td class="num ${Math.abs(z) >= 3 ? "gold" : ""}">${riSigned(z, 1, "")}</td>
      <td class="num">${riNum(vz, 1)}</td>
      <td class="num">${riSigned(m["oi1b%"], 1)}</td>
      <td class="num">${riSigned(m["oi3b%"], 1)}</td>
      <td class="num">${esc(riBp(m.fund_bp))}</td>
      <td>${esc(riFlow(m.flow))}</td>
      ${withWhy ? `<td><button class="btn ri-why-btn" type="button" data-why-coin="${esc(String(m.coin || "").toUpperCase())}" title="Why? cached inspect + catalyst card">Why?</button></td>` : ""}
    </tr>`;
    }).join("");
  }
  function riMoversTable(rows, emptyMsg, withWhy) {
    if (!Array.isArray(rows) || !rows.length) return `<div class="risk-empty"><b>No movers flagged</b><span>${esc(emptyMsg)}</span></div>`;
    return `<div class="risk-table-wrap"><table class="risk-table">
    <thead><tr><th>Coin</th><th>Tier</th><th class="num">4h %</th><th class="num">Resid %</th><th class="num">Z</th><th class="num">VolZ</th><th class="num">OI 1b</th><th class="num">OI 3b</th><th class="num">Funding</th><th>Flow</th>${withWhy ? "<th>Why</th>" : ""}</tr></thead>
    <tbody>${riMoverRows(rows, withWhy)}</tbody>
  </table></div>`;
  }
  function riWeatherHtml(d) {
    if (!d || d.available === false || d.error) {
      return `<div class="risk-empty"><b>Market Weather unavailable</b><span>${esc(d && (d.reason || d.error) || "No market data returned.")}</span></div>`;
    }
    const reg = String(d.regime || "NORMAL");
    const regCls = reg === "HIGH_FRAGILITY" ? "warn" : reg === "CALM_DISPERSED" ? "ok" : "";
    const regPill = reg === "HIGH_FRAGILITY" ? "high" : reg === "CALM_DISPERSED" ? "calm" : "acc";
    const gate = !!d.spike_gate;
    const btc = Number(d["btc_4h%"]);
    const movers2 = Array.isArray(d.catalyst_watch) ? d.catalyst_watch : [];
    const emptyMsg = gate ? "Spike gate is ON (pure market-wide beta event) — decoupled movers are suppressed until it clears." : "No volume-confirmed decoupled movers on the latest closed 4h bar.";
    return `<div class="risk-body-in">
    <div class="risk-banner ${regCls}">
      <span class="risk-pill ${regPill}">${esc(reg.replace(/_/g, " "))}</span>
      <span><b>${esc(d.note || "")}</b></span>
      <span class="risk-banner-note">closed 4h · ${esc(d.ts || "–")}</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">BTC 4h</span><span class="v ${btc >= 0 ? "up" : "dn"}">${riSigned(btc, 2)}</span><span class="s">latest closed bar</span></div>
      <div class="risk-kpi"><span class="k">AR3 · 6m pctile</span><span class="v ${Number(d.ar3_pct6m) >= 75 ? "gold" : ""}">${riNum(d.ar3_pct6m, 0, "th")}</span><span class="s">Top-3 absorption</span></div>
      <div class="risk-kpi"><span class="k">PC1 variance</span><span class="v">${riNum(d["pc1_var%"], 1, "%")}</span><span class="s">1-factor share</span></div>
      <div class="risk-kpi"><span class="k">Avg ρ</span><span class="v">${riNum(d.avg_rho, 2)}</span><span class="s">pairwise correlation</span></div>
      <div class="risk-kpi"><span class="k">True bets</span><span class="v acc">${riNum(d.core_true_bets, 2)}</span><span class="s">of ${esc(d.core_n ?? "–")} core coins</span></div>
      <div class="risk-kpi"><span class="k">Spike gate</span><span class="v ${gate ? "dn" : "up"}">${gate ? "ON" : "OFF"}</span><span class="s">${riNum(d["blowout%"], 1, "%")} core ±2σ</span></div>
    </div>
    <div class="risk-note"><b>Honest caution:</b> AR3 ≥75th percentile is a <b>moderate caution / sizing</b> signal (2023–26 high-fragility weeks averaged 3.78% vol &amp; −2.15%/wk vs 3.17% &amp; +0.12% calm) — <b>not a short signal</b>. <b>Fact:</b> ${esc(d.fact || "")}</div>
    <div class="risk-section-lbl">Catalyst watch · ${movers2.length ? `${movers2.length} volume-confirmed mover${movers2.length === 1 ? "" : "s"}` : "none"}</div>
    ${riMoversTable(movers2, emptyMsg)}
    <div class="risk-note">4-year calibration (2023–2026): Δρ +0.11 (capped 0.95), 1.49× crash vol. Movers are news-check context only — never buy/sell signals. Absorption Ratio is a fragility gauge, not a directional forecast.</div>
  </div>`;
  }
  function riNewsHtml(d) {
    if (!d || d.available === false || d.error) {
      return `<div class="risk-empty"><b>News Gatekeeper unavailable</b><span>${esc(d && (d.reason || d.error) || "No market data returned.")}</span></div>`;
    }
    const wake = !!d.wake_llm;
    const targets = Array.isArray(d.targets) ? d.targets : [];
    RI.newsRowMap = {};
    targets.forEach((t) => {
      if (t && t.coin) RI.newsRowMap[String(t.coin).toUpperCase()] = riRowSnapshot(t);
    });
    const reason = String(d.reason || (wake ? "fresh_high_vol_decoupling" : "no_fresh_high_vol_decoupling"));
    return `<div class="risk-body-in">
    <div class="risk-banner ${wake ? "ok" : ""}">
      <span class="risk-pill ${wake ? "ok" : "acc"}">${wake ? "WAKE LLM" : "SLEEP"}</span>
      <span><b>${wake ? `${targets.length} fresh trigger${targets.length === 1 ? "" : "s"}` : "No fresh trigger"}</b> · ${esc(reason)}</span>
      <span class="risk-banner-note">${esc(d.ts || "–")}</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Decision</span><span class="v ${wake ? "up" : ""}">${wake ? "AWAKE" : "ASLEEP"}</span><span class="s">LLM gate</span></div>
      <div class="risk-kpi"><span class="k">Regime</span><span class="v">${esc(String(d.regime || "preview").replace(/_/g, " "))}</span><span class="s">4h weather</span></div>
      <div class="risk-kpi"><span class="k">Targets</span><span class="v acc">${targets.length}</span><span class="s">max 3 returned</span></div>
      <div class="risk-kpi"><span class="k">Min |Z|</span><span class="v">3.0</span><span class="s">residual decoupling</span></div>
      <div class="risk-kpi"><span class="k">Min VolZ</span><span class="v">1.0</span><span class="s">volume confirmation</span></div>
      <div class="risk-kpi"><span class="k">Cooldown</span><span class="v">24h</span><span class="s">per coin on wake</span></div>
    </div>
    <div class="risk-section-lbl">Trigger targets</div>
    ${riMoversTable(targets, wake ? "Targets were filtered by threshold or cooldown." : String(reason).includes("spike_gate") ? "Spike gate ON — pure beta event; no single-coin news trigger is woken." : "No coin cleared both |residual Z| ≥ 3.0 and volume Z ≥ 1.0 on fresh cooldown.", true)}
    <div class="risk-note"><b>Preview only:</b> this dashboard check calls the read-only preview (<code>consume=false</code>), so refreshing or polling never burns the 24h per-coin cooldown. The copilot tool <code>check_news_trigger</code> consumes the cooldown when it wakes the news analyzer. A wake is a research prompt, never a trade signal.</div>
  </div>`;
  }
  async function riOpenWhy(coin) {
    const c = String(coin || "").trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!c) return;
    if (!getApiKey()) {
      showKeyModal("Enter the session access key first");
      return;
    }
    const sym = c.endsWith("USDT") ? c : `${c}USDT`;
    const row = RI.newsRowMap && RI.newsRowMap[c];
    openChat(null, { skipHistory: true });
    try {
      await loadChatHistory();
    } catch {
    }
    const box = $("#sikaChatMsgs");
    const loading = document.createElement("div");
    loading.className = "sika-msg assistant";
    loading.id = "riWhyLoading";
    loading.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>Why? reading ${esc(sym)} positioning + catalyst…</span></div></div>`;
    box.appendChild(loading);
    scrollChatBottom(true);
    try {
      const payload = { symbol: sym };
      if (row) payload.row_snapshot = row;
      const d = await apiPost("/risk-intel/why", payload);
      loading.remove();
      riAppendWhyCard(d);
    } catch (err) {
      loading.remove();
      if (err && err.message === "Access key required") return;
      const msg = { role: "assistant", text: `Why? card failed: ${err && err.message ? err.message : err}`, ts_ms: Date.now(), isError: true };
      CHAT_HISTORY.push(msg);
      appendChatMessage("assistant", msg.text, msg);
      toast("Why? card failed");
    }
  }
  function riAppendWhyCard(d) {
    if (!d || typeof d !== "object") return;
    const summary = String(d.summary || "").trim() || "No confirmed public catalyst found — likely perp flow/liquidation.";
    const rawSym = String(d.ticker || d.symbol || "").toUpperCase();
    const ticker = rawSym.endsWith("USDT") ? rawSym : `${rawSym}USDT`;
    const meta2 = {
      role: "assistant",
      text: summary,
      ts_ms: Date.now(),
      symbol: d.symbol || ticker,
      chart_symbol: ticker,
      interval: "4H",
      whyCard: true,
      cached: !!d.cached,
      approx_tokens: d.approx_tokens,
      web_usage: d.web_usage || null
    };
    CHAT_HISTORY.push(meta2);
    appendChatMessage("assistant", summary, meta2);
    scrollChatBottom(true);
  }
  function riSetHideUsd(on) {
    RI.hideUsd = !!on;
    setRiskHideUsd(RI.hideUsd);
    try {
      localStorage.setItem("sikax7_risk_hide_usd", RI.hideUsd ? "1" : "0");
    } catch {
    }
    const b = $("#rxHideUsd");
    if (b) {
      b.textContent = RI.hideUsd ? "Show $" : "Hide $";
      b.setAttribute("aria-pressed", RI.hideUsd ? "true" : "false");
    }
    const out = $("#rxOut");
    if (out) out.innerHTML = riXrayOutHtml();
    if (S2.risk) riHeadlineSync();
  }
  function riSaveXrayForm() {
    const pos = $("#rxPos"), eq = $("#rxEq"), dd = $("#rxDd");
    if (!pos) return;
    RI.form = { pos: pos.value, eq: eq ? eq.value : "", dd: dd ? dd.value : "" };
    try {
      if (localStorage.getItem("sikax7_xray_pqc_v1") && !localStorage.getItem("sikax7_risk_xray_form")) return;
      localStorage.setItem("sikax7_risk_xray_form", JSON.stringify(RI.form));
    } catch {
    }
  }
  window.addEventListener("sikax7-xray-vault-unlocked", (e) => {
    try {
      const form = e && e.detail && typeof e.detail.plaintext === "string" ? JSON.parse(e.detail.plaintext) : {};
      RI.form = { pos: form.pos || "", eq: form.eq || "", dd: form.dd || "" };
      const pos = $("#rxPos");
      if (pos) pos.value = RI.form.pos;
      const eq = $("#rxEq");
      if (eq) eq.value = RI.form.eq;
      const dd = $("#rxDd");
      if (dd) dd.value = RI.form.dd;
      if (S2.risk && RI.tab === "xray") riXrayShellSync();
    } catch {
    }
  });
  function riXrayShellHtml() {
    const pos = RI.form.pos || "", eq = RI.form.eq || "", dd = RI.form.dd || "";
    return `<div class="risk-body-in">
    <div class="rx-form">
      <label class="rx-field"><span>Positions · ticker: signed USD notional (+ long, − short)</span>
        <textarea id="rxPos" class="rx-in" rows="2" spellcheck="false" placeholder='{"BTC": 5000, "ETH": -3000, "SOL": 2500}  or  BTC: 5000, ETH: -3000'>${esc(pos)}</textarea>
      </label>
      <label class="rx-field"><span>Equity USD</span><input id="rxEq" class="rx-in" type="number" min="0" step="any" inputmode="decimal" placeholder="10000" value="${esc(eq)}" /></label>
      <label class="rx-field"><span>Crash DD limit %</span><input id="rxDd" class="rx-in" type="number" min="0" max="100" step="any" inputmode="decimal" placeholder="5" value="${esc(dd)}" /></label>
      <button class="btn pri rx-run" id="rxRun" type="button">Compute X-Ray</button>
    </div>
    <div class="rx-xray-tools">
      <button class="btn" id="rxHideUsd" type="button" aria-pressed="${RI.hideUsd ? "true" : "false"}" title="Hide-$ / Show-$ dollar amounts for screen sharing">${RI.hideUsd ? "Show $" : "Hide $"}</button>
      <span class="sika-why-wm" title="sika_X7 · research context only">sika_X7</span>
    </div>
    <div class="risk-note">Exact 4h covariance X-Ray on closed bars (4-year calibrated): gentle shrinkage for small N/T, RMT otherwise; Euler risk shares, true independent bets, ±swing, 99% VaR and exact minimum-variance BTC hedge. Equity and DD limit are optional.</div>
    <div id="rxOut">${riXrayOutHtml()}</div>
  </div>`;
  }
  function riXrayOutHtml() {
    if (RI.loading.xray) {
      return `<div class="risk-empty risk-loading"><b>Computing X-Ray…</b><span>Fetching closed 4h candles and covariance for your positions plus BTCUSDT.</span></div>`;
    }
    let lead = "";
    if (RI.error.xray) lead = `<div class="risk-err">${esc(RI.error.xray)}</div>`;
    const wrap = RI.cache.xray;
    if (!wrap) {
      if (lead) return lead;
      return `<div class="risk-empty"><b>Portfolio X-Ray</b><span>Enter positions plus optional equity and daily drawdown cap, then Compute.</span></div>`;
    }
    const r = wrap.result || {};
    if (r.error) return lead + `<div class="risk-err">${esc(r.error)}</div>`;
    const coins = Array.isArray(r.coins) ? r.coins : [];
    const h = r.hedge || {};
    const m = r.margin;
    const tricks = Array.isArray(r.tricks) ? r.tricks : [];
    const skipped = Array.isArray(r.skipped) ? r.skipped : [];
    const fake = Number(r.n_coins) >= 3 && Number(r.true_bets) / Math.max(1, Number(r.n_coins)) < 0.45;
    const maxPct = Math.max(1, ...coins.map((c) => Math.max(Number(c["cap%"]) || 0, Number(c["rc%"]) || 0)));
    const bars = coins.map((c) => {
      const cap = Number(c["cap%"]) || 0, rc = Number(c["rc%"]) || 0;
      return `<div class="rx-bar-row" title="${esc(c.coin)} · ${esc(riDispUsd(c.usd))} · daily vol ${esc(String(c["dvol%"]))}% · ρBTC ${esc(String(c.rho_btc))}">
      <span class="rx-bar-coin">${esc(c.coin || "")}</span>
      <span class="rx-bar-track"><i class="rx-cap" style="width:${Math.max(2, cap / maxPct * 100).toFixed(1)}%"></i><i class="rx-risk" style="width:${Math.max(2, rc / maxPct * 100).toFixed(1)}%"></i></span>
      <span class="rx-bar-num"><b>${intlNum(rc, 1)}%</b> risk<br>${intlNum(cap, 1)}% cap</span>
    </div>`;
    }).join("");
    const rows = coins.map((c) => `<tr>
    <td><b>${esc(c.coin || "")}</b></td>
    <td class="num ${Number(c.usd) >= 0 ? "up" : "dn"}">${esc(riDispUsd(c.usd))}</td>
    <td class="num">${riNum(c["cap%"], 1, "%")}</td>
    <td class="num">${riNum(c["dvol%"], 2, "%")}</td>
    <td class="num">${riNum(c.rho_btc, 2)}</td>
    <td class="num">${esc(riDispUsd(c.rc_usd))}</td>
    <td class="num"><b>${riNum(c["rc%"], 1, "%")}</b></td>
  </tr>`).join("");
    let marginHtml = "";
    if (m && typeof m === "object") {
      const breach = !!m.breaches_crash_dd;
      marginHtml = `<div class="risk-section-lbl">Margin &amp; drawdown survival</div>
      ${breach ? `<div class="risk-banner danger"><span class="risk-pill danger">DD BREACH</span><span>Crash 99% day −${esc(riDispUsd(Math.abs(Number(r.var99_crash) || 0)))} hits ${riNum(m["var99_crash_eq%"], 0, "%")} of equity — breaches the ${riNum(m["dd_limit%"], 1, "%")} cap. Scale all sizes to <b>${riNum(m.safe_scale, 2, "x")}</b>.</span></div>` : ""}
      <div class="risk-kpis">
        <div class="risk-kpi"><span class="k">Equity</span><span class="v">${esc(riDispUsd(m.equity))}</span><span class="s">provided</span></div>
        <div class="risk-kpi"><span class="k">Effective leverage</span><span class="v ${Number(m.eff_lev) >= 3 ? "gold" : ""}">${riNum(m.eff_lev, 2, "x")}</span><span class="s">gross / equity</span></div>
        <div class="risk-kpi"><span class="k">99% VaR · normal</span><span class="v">${riNum(m["var99_norm_eq%"], 1, "%")}</span><span class="s">of equity</span></div>
        <div class="risk-kpi"><span class="k">99% VaR · crash</span><span class="v ${breach ? "dn" : "gold"}">${riNum(m["var99_crash_eq%"], 1, "%")}</span><span class="s">of equity</span></div>
        ${m["dd_limit%"] != null ? `<div class="risk-kpi"><span class="k">DD limit</span><span class="v">${riNum(m["dd_limit%"], 1, "%")}</span><span class="s">daily crash cap</span></div>` : ""}
        ${m.safe_scale != null ? `<div class="risk-kpi"><span class="k">Safe scale</span><span class="v ${breach ? "gold" : "up"}">${riNum(m.safe_scale, 2, "x")}</span><span class="s">to respect DD cap</span></div>` : ""}
      </div>`;
    }
    return `${lead}${RI.loading.xray ? "" : ""}<div class="risk-body-in">
    <div class="risk-banner ${fake ? "danger" : "ok"}">
      <span class="risk-pill ${fake ? "danger" : "ok"}">${fake ? "FAKE DIVERSIFICATION" : "TRUE BETS"}</span>
      <span><b>${riNum(r.true_bets, 2)}</b> independent bet${Number(r.true_bets) === 1 ? "" : "s"} across <b>${esc(r.n_coins ?? "–")}</b> coin${Number(r.n_coins) === 1 ? "" : "s"}</span>
      <span class="risk-pill">Hidden BTC ${esc(riDispUsd(r.hidden_btc_usd))}</span>
      ${r.weather ? `<span class="risk-pill acc">Weather ${esc(String(r.weather.regime || "").replace(/_/g, " "))} · AR3 ${esc(String(r.weather.ar3_pct6m ?? "–"))}th</span>` : ""}
      <span class="risk-banner-note">${esc(r.method || "")} · ${esc(r.window_bars ?? "–")} closed 4h bars</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Gross</span><span class="v">${esc(riDispUsd(r.gross))}</span><span class="s">abs notional</span></div>
      <div class="risk-kpi"><span class="k">Net</span><span class="v ${Number(r.net) >= 0 ? "up" : "dn"}">${esc(riDispUsd(r.net))}</span><span class="s">long − short</span></div>
      <div class="risk-kpi"><span class="k">24h swing</span><span class="v">±${esc(riDispUsd(r.swing_24h))}</span><span class="s">1σ daily</span></div>
      <div class="risk-kpi"><span class="k">Crash swing</span><span class="v gold">±${esc(riDispUsd(r.crash_24h))}</span><span class="s">Δρ +0.11 · 1.49×</span></div>
      <div class="risk-kpi"><span class="k">99% VaR · norm</span><span class="v dn">−${esc(riDispUsd(r.var99_norm))}</span><span class="s">2.33σ daily</span></div>
      <div class="risk-kpi"><span class="k">99% VaR · crash</span><span class="v dn">−${esc(riDispUsd(r.var99_crash))}</span><span class="s">4-yr calibrated</span></div>
    </div>
    <div class="rx-xray-grid">
      <div class="rx-col">
        <div class="risk-section-lbl">Capital vs risk · Euler decomposition</div>
        <div class="rx-legend"><span><i class="cap"></i>Capital share</span><span><i class="rsk"></i>Risk share</span></div>
        <div class="rx-bars">${bars || '<div class="risk-empty">No risk rows.</div>'}</div>
        <div class="risk-table-wrap"><table class="risk-table">
          <thead><tr><th>Coin</th><th class="num">Notional</th><th class="num">Cap %</th><th class="num">Daily vol</th><th class="num">ρ BTC</th><th class="num">Risk $</th><th class="num">Risk %</th></tr></thead>
          <tbody>${rows}</tbody>
        </table></div>
      </div>
      <div class="rx-col">
        <div class="risk-section-lbl">Exact minimum-variance BTC hedge</div>
        <div class="risk-banner ok">
          <span class="risk-pill ${h.action === "SHORT" ? "danger" : "ok"}">${esc(h.action || "–")} ${esc(riDispUsd(h.usd))} BTC</span>
          <span>cuts <b>${riNum(h["var_cut%"], 1, "%")}</b> of variance · crash swing ±${esc(riDispUsd(r.crash_24h))} → ±${esc(riDispUsd(h.crash_after))}</span>
        </div>
        <div class="risk-kpis">
          <div class="risk-kpi"><span class="k">Hedge action</span><span class="v ${h.action === "SHORT" ? "dn" : "up"}">${esc(h.action || "–")} BTC</span><span class="s">β-neutral overlay</span></div>
          <div class="risk-kpi"><span class="k">Variance cut</span><span class="v up">${riNum(h["var_cut%"], 1, "%")}</span><span class="s">exact min-variance</span></div>
          <div class="risk-kpi"><span class="k">Swing after</span><span class="v">±${esc(riDispUsd(h.swing_after))}</span><span class="s">from ±${esc(riDispUsd(r.swing_24h))}</span></div>
          <div class="risk-kpi"><span class="k">Crash after</span><span class="v">±${esc(riDispUsd(h.crash_after))}</span><span class="s">from ±${esc(riDispUsd(r.crash_24h))}</span></div>
        </div>
        ${marginHtml}
        <div class="risk-section-lbl">Zero-token tricks</div>
        <ul class="risk-tricks">${tricks.map((t) => `<li class="${riTrickClass(t)}">${esc(t)}</li>`).join("")}</ul>
      </div>
    </div>
    ${skipped.length ? `<div class="risk-note"><b>Skipped symbols:</b> ${esc(skipped.join("; "))}</div>` : ""}
    <div class="risk-section-lbl">Instant reply · render_text</div>
    <pre class="rx-text">${esc(RI.hideUsd ? riMaskUsdText(wrap.text || "") : wrap.text || "")}</pre>
    <div class="risk-wm"><span class="sika-why-wm">sika_X7</span> · research context only · not a trade signal</div>
  </div>`;
  }
  function riTabsSync() {
    document.querySelectorAll("#riskTabs .risk-tab").forEach((b) => {
      const on = b.dataset.rtab === RI.tab;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
  }
  function riHeadlineSync() {
    const hl = $("#riskHeadline"), meta2 = $("#riskMeta");
    if (!hl || !meta2) return;
    if (RI.tab === "weather") {
      const d = RI.cache.weather;
      if (RI.loading.weather) {
        hl.textContent = "Loading Market Weather…";
        meta2.textContent = "4h closed · context only";
      } else if (d && (d.available === false || d.error)) {
        hl.textContent = "Market Weather unavailable";
        meta2.textContent = "context only · never signals";
      } else if (d) {
        hl.textContent = `${String(d.regime || "NORMAL").replace(/_/g, " ")} · AR3 ${riNum(d.ar3_pct6m, 0, "th")} · true bets ${riNum(d.core_true_bets, 2)}/${d.core_n ?? "–"}`;
        meta2.textContent = `4h closed · ${d.ts || "–"} · context only`;
      } else {
        hl.textContent = RI.error.weather ? "Market Weather error" : "Market Weather ready";
        meta2.textContent = "context only · never signals";
      }
    } else if (RI.tab === "news") {
      const d = RI.cache.news;
      if (RI.loading.news) {
        hl.textContent = "Checking News Gate…";
        meta2.textContent = "24h cooldown preview · read-only";
      } else if (d) {
        const targets = Array.isArray(d.targets) ? d.targets.length : 0;
        hl.textContent = d.wake_llm ? `WAKE LLM · ${targets} target${targets === 1 ? "" : "s"}` : "SLEEP · no fresh trigger";
        meta2.textContent = `24h cooldown preview · ${d.ts || "–"}`;
      } else {
        hl.textContent = RI.error.news ? "News Gate error" : "News Gate ready";
        meta2.textContent = "24h cooldown preview · read-only";
      }
    } else if (RI.tab === "third") {
      const d = RI.cache.third;
      if (RI.loading.third) {
        hl.textContent = "3rd Eye scanning for surges / dumps…";
        meta2.textContent = "5m intra-bar · independent of 4h Risk Intel";
      } else if (d && (d.available === false || d.error)) {
        hl.textContent = "3rd Eye unavailable";
        meta2.textContent = "independent scanner · context only";
      } else if (d) {
        const spikes = Array.isArray(d.spikes) ? d.spikes : [];
        const top = spikes[0];
        hl.textContent = top ? `3RD EYE · ${spikes.length} live · ${top.direction === "DUMP" ? "▼" : "▲"} ${top.coin} ${Number(top.move1h || 0) >= 0 ? "+" : ""}${intlNum(Number(top.move1h || 0), 1)}% 1h` : "3RD EYE · calm · no surge/dump";
        meta2.textContent = `5m intra-bar · ${d.scanned || 0}/${d.candidates || 0} coins · ${d.ts || "–"}`;
      } else {
        hl.textContent = RI.error.third ? "3rd Eye error" : "3rd Eye ready";
        meta2.textContent = "5m intra-bar · independent scanner";
      }
    } else {
      const r = RI.cache.xray && RI.cache.xray.result || null;
      if (RI.loading.xray) {
        hl.textContent = "Computing Portfolio X-Ray…";
        meta2.textContent = "closed 4h covariance · context only";
      } else if (r && !r.error) {
        const h = r.hedge || {};
        hl.textContent = `${riNum(r.true_bets, 2)} true bets / ${r.n_coins ?? "–"} coins · hedge ${h.action || "–"} ${riDispUsd(h.usd)} BTC`;
        meta2.textContent = `${r.method || ""} · ${r.window_bars ?? "–"} bars · context only`;
      } else {
        hl.textContent = RI.error.xray ? "X-Ray error" : "Portfolio X-Ray";
        meta2.textContent = "exact hedge · context only, never signals";
      }
    }
  }
  function riThirdEyeHtml(d) {
    if (!d || d.available === false || d.error) {
      return `<div class="risk-empty"><b>3rd Eye unavailable</b><span>${esc(d && (d.reason || d.error) || "Scanner did not return data.")}</span></div>`;
    }
    const spikes = Array.isArray(d.spikes) ? d.spikes : [];
    const th = d.thresholds || {};
    const pct = (v) => `${Number(v) >= 0 ? "+" : ""}${intlNum(Number(v || 0), 2)}%`;
    const cls = (v) => Number(v) >= 0 ? "up" : "dn";
    const rows = spikes.map((s) => `
    <tr>
      <td><span class="ri-third-dir ${s.direction === "DUMP" ? "dn" : "up"}">${s.direction === "DUMP" ? "▼ DUMP" : "▲ SURGE"}</span></td>
      <td><button class="btn ri-third-jump" type="button" data-third-sym="${esc(s.symbol)}">${esc(s.coin)}</button></td>
      <td class="num"><b>${esc(String(s.price ?? "–"))}</b></td>
      <td class="num ${cls(s.move5m)}">${esc(pct(s.move5m))}</td>
      <td class="num ${cls(s.move15m)}">${esc(pct(s.move15m))}</td>
      <td class="num ${cls(s.move1h)}">${esc(pct(s.move1h))}</td>
      <td class="num ${cls(s.move4h)}">${esc(pct(s.move4h))}</td>
      <td class="num ${s.volRatio >= 1.5 ? "gold" : ""}">×${esc(intlNum(Number(s.volRatio || 0), 1))}</td>
      <td class="num">${esc(intlNum(Number(s.z5 || 0), 1))}</td>
      <td>${esc((s.reasons || []).join(" · "))}</td>
    </tr>`).join("");
    return `<div class="risk-body-in">
    <div class="risk-banner ${spikes.length ? "warn" : "ok"}">
      <span class="risk-pill ${spikes.length ? "high" : "ok"}">${spikes.length ? `${spikes.length} LIVE` : "CALM"}</span>
      <span><b>3rd Eye</b> · intra-bar 5m surge/dump watch · catches moves before the 4h candle closes · does not change Risk Intel</span>
      <span class="risk-banner-note">${esc(d.ts || "–")} · ${esc(String(d.scanned || 0))}/${esc(String(d.candidates || 0))} coins · ${esc(String(d.scan_ms || 0))}ms</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Scanned</span><span class="v">${esc(String(d.scanned || 0))}</span><span class="s">of ${esc(String(d.candidates || 0))} candidates</span></div>
      <div class="risk-kpi"><span class="k">Flagged</span><span class="v ${spikes.length ? "gold" : "up"}">${spikes.length}</span><span class="s">live surge/dump</span></div>
      <div class="risk-kpi"><span class="k">5m threshold</span><span class="v">${esc(String(th.move5mPct ?? "–"))}%</span><span class="s">or 15m ${esc(String(th.move15mPct ?? "–"))}%</span></div>
      <div class="risk-kpi"><span class="k">1h threshold</span><span class="v">${esc(String(th.move1hPct ?? "–"))}%</span><span class="s">or 4h range ${esc(String(th.range4hPct ?? "–"))}%</span></div>
      <div class="risk-kpi"><span class="k">Z / Volume</span><span class="v">|Z| ≥ ${esc(String(th.z ?? "–"))}</span><span class="s">vol × ≥ ${esc(String(th.volRatio ?? "–"))}</span></div>
      <div class="risk-kpi"><span class="k">Scope</span><span class="v">5m bars</span><span class="s">8h window · pre-4h close</span></div>
    </div>
    <div class="risk-section-lbl">Live surge / dump watch</div>
    ${spikes.length ? `<div class="risk-table-wrap"><table class="risk-table">
      <thead><tr><th>Signal</th><th>Coin</th><th class="num">Price</th><th class="num">5m</th><th class="num">15m</th><th class="num">1h</th><th class="num">4h</th><th class="num">Vol×</th><th class="num">Z</th><th>Why</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>` : `<div class="risk-empty"><b>No surge or dump above thresholds</b><span>5m ≥ ${esc(String(th.move5mPct ?? "–"))}% · 15m ≥ ${esc(String(th.move15mPct ?? "–"))}% · 1h ≥ ${esc(String(th.move1hPct ?? "–"))}% · 4h range ≥ ${esc(String(th.range4hPct ?? "–"))}%</span></div>`}
    <div class="risk-note"><b>3rd Eye is independent:</b> it scans live 5m bars across liquid perps + top 24h movers + your current chart symbol, so a pre-4h-close surge/dump like a fast +80% candle is flagged before Market Weather/News Gate run on closed 4h bars. Click a coin to jump the chart. Research context only — never a trade signal.</div>
  </div>`;
  }
  function riskPaint() {
    if (!S2.risk) return;
    const riskBodyState = !navigator.onLine ? "offline" : RI.loading[RI.tab] ? "loading" : RI.error[RI.tab] ? "error" : RI.cache[RI.tab] ? STALE ? "stale" : "ready" : "empty";
    const rb = $("#riskBody");
    if (rb) rb.dataset.panelState = riskBodyState;
    riTabsSync();
    riHeadlineSync();
    if (RI.tab === "xray") return;
    const tab = RI.tab, body = $("#riskBody");
    if (!body) return;
    const cache = RI.cache[tab], err = RI.error[tab], loading = RI.loading[tab];
    let html = "";
    if (loading && !cache) {
      html = `<div class="risk-empty risk-loading"><b>${tab === "weather" ? "Loading Market Weather…" : tab === "third" ? "Scanning live 5m surges / dumps…" : "Checking News Gate…"}</b><span>${tab === "weather" ? "Ranking liquid perps and measuring 6-month correlation fragility from closed 4h bars." : tab === "third" ? "3rd Eye is scanning liquid perps, top movers and the chart symbol for pre-4h-close moves." : "Evaluating fresh high-vol decoupling against the closed 4h market weather."}</span></div>`;
    } else if (err && !cache) {
      html = `<div class="risk-err">${esc(err)}</div><div class="risk-empty"><button class="btn" id="riskRetry" type="button">Retry</button></div>`;
    } else if (cache) {
      html = `${err ? `<div class="risk-err">Refresh failed: ${esc(err)}</div>` : ""}${loading ? '<div class="risk-note">Refreshing…</div>' : ""}${tab === "weather" ? riWeatherHtml(cache) : tab === "third" ? riThirdEyeHtml(cache) : riNewsHtml(cache)}`;
    } else {
      html = `<div class="risk-empty"><b>${tab === "weather" ? "Market Weather" : tab === "third" ? "3rd Eye Scanner" : "News Gatekeeper"}</b><span>Click Refresh to load.</span></div>`;
    }
    body.innerHTML = html;
  }
  async function riskLoad(tab, force) {
    if (RI.loading[tab]) return;
    if (force && !(tab === "third" && RI.cache[tab])) {
      RI.cache[tab] = null;
    }
    RI.loading[tab] = true;
    RI.error[tab] = null;
    if (S2.risk && RI.tab === tab) riskPaint();
    try {
      const path = tab === "weather" ? "/risk-intel/weather" : tab === "third" ? `/third-eye?symbol=${encodeURIComponent(S2.sym || "BTCUSDT")}&limit=10` : "/risk-intel/news-gate?consume=false";
      let d;
      try {
        d = await apiGet(path);
      } catch (err) {
        const msg = String(err && err.message || err || "");
        if (tab === "third" || !/404|not found/i.test(msg)) throw err;
        d = await apiGet(tab === "weather" ? RI_LEGACY_PATHS.weather : RI_LEGACY_PATHS.news);
      }
      RI.cache[tab] = d;
      if (tab === "weather") riApplyWeatherStatus(d);
    } catch (e) {
      RI.error[tab] = e && e.message ? e.message : String(e);
    } finally {
      RI.loading[tab] = false;
      if (S2.risk && RI.tab === tab) riskPaint();
    }
  }
  function riXrayShellSync() {
    if (RI.tab !== "xray" || !S2.risk) return;
    riTabsSync();
    riHeadlineSync();
    const body = $("#riskBody");
    if (!body) return;
    if (!$("#rxPos")) body.innerHTML = riXrayShellHtml();
    const out = $("#rxOut");
    if (out) out.innerHTML = riXrayOutHtml();
    riHeadlineSync();
  }
  function riskIntelActivate(force) {
    if (!S2.risk) return;
    riTabsSync();
    if (RI.tab === "xray") {
      riXrayShellSync();
      return;
    }
    const tab = RI.tab;
    if (!RI.cache[tab] || force) riskLoad(tab, force);
    else riskPaint();
  }
  function riSetXrayError(msg) {
    RI.error.xray = msg;
    RI.cache.xray = null;
    RI.loading.xray = false;
    riXrayShellSync();
  }
  async function runRiskXray() {
    if (RI.loading.xray) return;
    const posEl = $("#rxPos"), eqEl = $("#rxEq"), ddEl = $("#rxDd");
    riSaveXrayForm();
    const parsed = riParsePositions(posEl ? posEl.value : "");
    if (!parsed.ok) {
      riSetXrayError(parsed.error);
      return;
    }
    let eq = null, dd = null;
    const eqRaw = eqEl ? eqEl.value.trim() : "", ddRaw = ddEl ? ddEl.value.trim() : "";
    if (eqRaw) {
      eq = Number(eqRaw.replace(/,/g, ""));
      if (!Number.isFinite(eq) || eq <= 0) {
        riSetXrayError("Equity USD must be a positive finite number.");
        return;
      }
    }
    if (ddRaw) {
      dd = Number(ddRaw.replace(/,/g, ""));
      if (!Number.isFinite(dd) || dd <= 0 || dd > 100) {
        riSetXrayError("Crash DD limit % must be between 0 and 100.");
        return;
      }
    }
    const payload = { positions_usd: parsed.positions };
    if (eq != null) payload.equity_usd = eq;
    if (dd != null) payload.daily_dd_limit_pct = dd;
    RI.loading.xray = true;
    RI.error.xray = null;
    RI.cache.xray = null;
    riXrayShellSync();
    try {
      try {
        RI.cache.xray = await apiPost("/risk-intel/xray", payload);
      } catch (err) {
        const msg = String(err && err.message || err || "");
        if (!/404|not found/i.test(msg)) throw err;
        RI.cache.xray = await apiPost(RI_LEGACY_PATHS.xray, payload);
      }
    } catch (e) {
      RI.error.xray = e && e.message ? e.message : String(e);
    } finally {
      RI.loading.xray = false;
      if (S2.risk && RI.tab === "xray") riXrayShellSync();
    }
  }
  $("#riskTabs").onclick = (e) => {
    const b = e.target.closest(".risk-tab");
    if (!b) return;
    const tab = b.dataset.rtab;
    if (!tab || tab === RI.tab) return;
    RI.tab = tab;
    if (S2.risk) riskIntelActivate(false);
  };
  $("#bRiskRefresh").onclick = () => {
    if (!S2.risk) return;
    if (RI.tab === "xray") {
      runRiskXray();
      return;
    }
    riskLoad(RI.tab, true);
  };
  $("#riskBody").onclick = (e) => {
    const thirdBtn = e.target.closest("[data-third-sym]");
    if (thirdBtn) {
      jumpToChart(thirdBtn.dataset.thirdSym, S2.tf);
      return;
    }
    const whyBtn = e.target.closest(".ri-why-btn");
    if (whyBtn) {
      riOpenWhy(whyBtn.dataset.whyCoin || "");
      return;
    }
    if (e.target.closest("#rxHideUsd")) {
      riSetHideUsd(!RI.hideUsd);
      return;
    }
    if (e.target.closest("#riskRetry")) {
      if (RI.tab !== "xray") riskLoad(RI.tab, true);
      return;
    }
    if (e.target.closest("#rxRun")) {
      runRiskXray();
      return;
    }
  };
  $("#riskBody").addEventListener("input", (e) => {
    if (e.target && /^rx(Pos|Eq|Dd)$/.test(e.target.id)) riSaveXrayForm();
  });
  $("#riskBody").addEventListener("keydown", (e) => {
    if (e.target && e.target.id === "rxPos" && e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      runRiskXray();
    }
  });
  let IC = { k: "", d: null }, emaVersion = 1;
  function indData() {
    if (!candles.length) return null;
    const f = candles[0], l = candles[candles.length - 1];
    const key = `${S2.sym}|${S2.tf}|${candles.length}|${f.t}|${l.t}|${l.c}|${l.v}|${emaVersion}|${S2.volEma}|${S2.macdCfg.join(",")}|${S2.boll}|${S2.vwap}|${S2.rsi}`;
    if (IC.k !== key) {
      const cl = candles.map((c) => c.c), vols = candles.map((c) => c.v), emaMap = {};
      for (const em of S2.emas) if (em.on) emaMap[em.p] = emaTV(cl, em.p);
      const volEma = emaTV(vols, S2.volEma), rvol = vols.map((v, i) => volEma[i] && volEma[i] > 0 ? v / volEma[i] : 1);
      const macdObj = calcMACD(cl, S2.macdCfg[0], S2.macdCfg[1], S2.macdCfg[2]);
      const r = rsi(cl, 14);
      const bb = S2.boll ? boll(cl) : null;
      const vwap = S2.vwap ? calcVWAP(candles, S2.tf) : null;
      IC = { k: key, d: { emaMap, volEma, rvol, macd: macdObj, rsi: r, rma: smaN(r, 14), bb, vwap } };
    }
    return IC.d;
  }
  function vpMetrics(W) {
    if (window.innerWidth <= 680) {
      return { tier: "phone", axisW: 62, vpW: W - 62 < 380 ? 0 : 38, statsLabels: ["Vol", "Δ", "Time"], statsH: 48, cvdH: 42, defaultBarW: clamp((W - 62) / 3.8, 56, 80), defaultOff: 0.22 };
    }
    if (window.innerWidth <= 1099) {
      return { tier: "tablet", axisW: 70, vpW: 54, statsLabels: ["Vol", "Δ", "Δ%", "Liq", "Time"], statsH: 76, cvdH: 56, defaultBarW: clamp((W - 70) / 6.8, 72, 102), defaultOff: 0.35 };
    }
    return { tier: "desktop", axisW: 78, vpW: 84, statsLabels: ["Vol", "Δ", "Δ%", "MaxΔ", "MinΔ", "Liq", "Time"], statsH: 112, cvdH: 82, defaultBarW: 110, defaultOff: 0.55 };
  }
  function syncFpLiveUI() {
    const b = $("#fpLiveBtn");
    if (b) b.style.display = "none";
    if (typeof syncLatestPill === "function") syncLatestPill();
  }
  function pauseFpFollow() {
    if (!S2.fp) return;
    V.fpFollow = false;
    V.fpUserAt = Date.now();
    syncFpLiveUI();
  }
  function resumeFpFollow() {
    V.fpFollow = true;
    V.fpUserAt = 0;
    V.fpLo = null;
    V.fpHi = null;
    V.fpRangeAt = 0;
    if (V.yman) {
      V.yman = false;
      const ab = $("#bAuto");
      if (ab) ab.classList.add("on");
    }
    syncFpLiveUI();
    requestPaint(true);
  }
  function applyResponsiveFpDefaults() {
    const el = $("#cv");
    if (!el) return;
    const W = el.clientWidth || window.innerWidth;
    const vm = vpMetrics(W);
    S2.fpBarW = vm.defaultBarW;
    V.fpOff = vm.defaultOff;
    V.fpFollow = true;
    V.fpUserAt = 0;
    V.fpLo = null;
    V.fpHi = null;
    V.fpRangeAt = 0;
    V.fpLastBarT = fpBars.length ? fpBars[fpBars.length - 1].t : 0;
    fpAutoStepCand = 0;
    fpAutoStepSince = 0;
    syncFpLiveUI();
  }
  function setLed(el, mode) {
    if (!el) return;
    el.classList.remove("led-live", "led-warn", "led-alert");
    if (mode) el.classList.add(mode);
  }
  function syncHealthLeds(overrideState, overrideMsg, lat) {
    const h = meta.health || {};
    const invBad = (h.invariantFailures || 0) + clientInvFails > 0;
    const hasWarn = (h.gapEvents || 0) > 0 || h.rateLimited || lowNet;
    const pill = $("#statusPill"), symLed = $("#symLed"), st = $("#stext");
    if (!pill || !st) return;
    if (overrideState === "reconnecting" || overrideState === "error" || invBad) {
      setLed(pill, "led-alert");
      setLed(symLed, "led-alert");
      st.textContent = invBad ? "INV ERR" : prettyText(overrideMsg || "OFFLINE");
    } else if (overrideState === "loading" || hasWarn) {
      setLed(pill, "led-warn");
      setLed(symLed, "led-warn");
      st.textContent = overrideState === "loading" ? "SYNCING" : h.gapEvents > 0 ? `GAP ${h.gapEvents}` : h.rateLimited ? "429 PARTIAL" : "DEGRADED";
    } else if (overrideState === "live" || lastMsgTs > 0) {
      setLed(pill, "led-live");
      setLed(symLed, "led-live");
      st.textContent = lat ? `LIVE ${lat}ms` : "LIVE";
    }
  }
  function checkLowNet() {
    const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
    const slowConn = !!(conn && (conn.saveData || /^(slow-)?2g$|^3g$/.test(conn.effectiveType || "")));
    const stale = lastMsgTs > 0 && Date.now() - lastMsgTs > 3500;
    lowNet = slowConn || stale;
    document.documentElement.classList.toggle("low-net", lowNet);
  }
  setInterval(() => {
    checkLowNet();
    syncHealthLeds();
  }, 1500);
  const decFor = (p) => {
    const a = Math.abs(p || 0);
    return !a || a >= 1e3 ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.1 ? 5 : a >= 1e-3 ? 6 : 8;
  };
  const fUsd = (n) => Math.abs(n) >= 1e6 ? "$" + intlNum(n / 1e6, 2) + "M" : Math.abs(n) >= 1e3 ? "$" + intlNum(n / 1e3, 1) + "K" : "$" + intlNum(n || 0, 0);
  const baseAsset = () => String(S2.sym || "").replace(/(USDT|USDC|BUSD)$/, "") || "qty";
  const stepPrice = () => fpStepMult * meta.tickSpec.rawNum;
  const stepDec = () => {
    const s = stepPrice();
    if (s >= 1) return 0;
    const d = meta.tickSpec.decimals;
    const mag = Math.floor(Math.log10(fpStepMult));
    return Math.max(0, d - mag);
  };
  function rebuildCandles() {
    candles = Array.from(klinesMap.keys()).sort((a, b) => a - b).map((t) => klinesMap.get(t));
    IC.k = "";
    SMC_CACHE.k = "";
  }
  function buildFpBar(t, k, f, cum) {
    const ld = meta.lotDecimals;
    if (f && f.fp) {
      const tot2 = fpResolveBarTotals(f, k, ld, FP.lotsToNum);
      const px = f.pt && k ? { o: k.o, h: k.h, l: k.l, c: k.c } : { o: f.o, h: f.h, l: f.l, c: f.c };
      const bar2 = { ...f, ...px, ...tot2, cvdOpen: cum, cvdClose: tot2.d == null ? cum : cum + tot2.d };
      return { bar: bar2, d: tot2.d || 0 };
    }
    if (!k) return null;
    const tot = fpResolveBarTotals(null, k, ld, FP.lotsToNum);
    const bar = { t, o: k.o, h: k.h, l: k.l, c: k.c, ...tot, fp: false, pt: false, liqs: [], levels: /* @__PURE__ */ new Map(), rev: 0, cvdOpen: cum, cvdClose: tot.d == null ? cum : cum + tot.d };
    return { bar, d: tot.d || 0 };
  }
  function rebuildFpBars(onlyLast = false) {
    const allTimes = Array.from(/* @__PURE__ */ new Set([...klinesMap.keys(), ...fpBarsMap.keys()])).sort((a, b) => a - b).slice(-120);
    if (onlyLast && fpBars.length && allTimes.length === fpBars.length) {
      let same = true;
      for (let i = 0; i < allTimes.length - 1; i++) if (fpBars[i].t !== allTimes[i]) {
        same = false;
        break;
      }
      const t = allTimes[allTimes.length - 1];
      if (same && fpBars[fpBars.length - 1].t === t) {
        const prev = fpBars[fpBars.length - 1];
        const built = buildFpBar(t, klinesMap.get(t), fpBarsMap.get(t), prev.cvdOpen);
        if (built) {
          fpBars[fpBars.length - 1] = built.bar;
          cvdTotal = built.bar.cvdClose;
        }
        return;
      }
    }
    let cum = 0;
    fpBars = allTimes.map((t) => {
      const built = buildFpBar(t, klinesMap.get(t), fpBarsMap.get(t), cum);
      if (!built) return null;
      cum += built.d;
      return built.bar;
    }).filter(Boolean);
    cvdTotal = cum;
  }
  function syncFpFromTick() {
    if (!klinesMap.size && !fpBarsMap.size) return;
    const now = performance.now();
    if (now - lastFpRebuild < 140) return;
    lastFpRebuild = now;
    rebuildFpBars(true);
    if (S2.fp && fpStepAuto) computeAutoStep();
  }
  function fpMarkPartial(t, sinceTs) {
    if (t == null || !isFinite(t)) return;
    const since = sinceTs != null && isFinite(sinceTs) ? sinceTs : Date.now();
    const prev = fpPartialSince.get(t);
    const mergedSince = prev != null ? Math.min(prev, since) : since;
    fpPartialSince.set(t, mergedSince);
    const b = fpBarsMap.get(t);
    if (b) {
      if (!b.pt || b.ptSince !== mergedSince) b.rev++;
      b.pt = true;
      b.ptSince = mergedSince;
    }
  }
  function fpClearPartial(t) {
    fpPartialSince.delete(t);
    const b = fpBarsMap.get(t);
    if (b && (b.pt || b.ptSince != null)) {
      b.pt = false;
      b.ptSince = null;
      b.rev++;
    }
  }
  function fpNewBar(t, price) {
    const partialSince = fpPartialSince.get(t);
    const bar = {
      t,
      o: price,
      h: price,
      l: price,
      c: price,
      bL: 0n,
      aL: 0n,
      tL: 0n,
      dL: 0n,
      mnL: 0n,
      mxL: 0n,
      llL: 0n,
      lsL: 0n,
      cnt: 0,
      fp: true,
      pt: partialSince != null,
      ptSince: partialSince != null ? partialSince : null,
      liqs: [],
      levels: /* @__PURE__ */ new Map(),
      rev: 0,
      ld: meta.lotDecimals
    };
    fpBarsMap.set(t, bar);
    return bar;
  }
  function fpBookTrade(b, price, qty, isBuyerMaker) {
    const barLd = Number.isFinite(b.ld) ? b.ld : meta.lotDecimals;
    const lots = Math.round(qty * Math.pow(10, barLd));
    if (lots <= 0) return false;
    const tickIdx = Math.round(price / meta.tickSpec.rawNum);
    if (b.cnt > 0) {
      b.c = price;
      if (price > b.h) b.h = price;
      if (price < b.l) b.l = price;
    } else {
      b.o = b.h = b.l = b.c = price;
    }
    b.cnt++;
    b.rev++;
    const lv = b.levels.get(tickIdx) || [0n, 0n];
    if (isBuyerMaker) {
      lv[0] += BigInt(lots);
      b.bL += BigInt(lots);
      b.dL -= BigInt(lots);
    } else {
      lv[1] += BigInt(lots);
      b.aL += BigInt(lots);
      b.dL += BigInt(lots);
    }
    b.tL += BigInt(lots);
    if (b.dL < b.mnL) b.mnL = b.dL;
    if (b.dL > b.mxL) b.mxL = b.dL;
    b.levels.set(tickIdx, lv);
    return true;
  }
  function fpAddTrade(pStr, qStr, ts, isBuyerMaker, aggId) {
    const price = +pStr, qty = +qStr;
    if (!(price > 0) || !(qty > 0)) return;
    const aid = aggId != null ? +aggId : 0;
    const ivm = IV[S2.tf] || 6e4;
    const t = Math.floor(ts / ivm) * ivm;
    if (aid) {
      if (aid <= meta.health.lastAggId) {
        meta.health.dedupCount++;
        return;
      }
      if (meta.health.lastAggId > 0 && aid > meta.health.lastAggId + 1) {
        meta.health.gapEvents++;
        fpMarkPartial(t, ts);
      }
      meta.health.lastAggId = aid;
    }
    const b = fpBarsMap.get(t) || fpNewBar(t, price);
    if (!fpBookTrade(b, price, qty, isBuyerMaker)) return;
    tpsQ.push(Date.now());
    if (tpsQ.length > 8e3) tpsQ.splice(0, tpsQ.length - 8e3);
    meta.health.lastMsgMs = Date.now();
    if (b.cnt % 25 === 0) {
      const inv = FP.verifyBarInvariant(b);
      if (!inv.ok) {
        clientInvFails++;
        meta.health.lastError = `Client inv: ${inv.err}`;
        syncHealthLeds();
      }
    }
    if (price * qty >= (meta.whaleUsd || 1e5)) {
      tape.unshift({ kind: "trade", t: ts, p: price, q: qty, n: price * qty, s: isBuyerMaker ? "SELL" : "BUY" });
      if (tape.length > 80) tape.length = 80;
    }
  }
  function fpCurrentBarT() {
    if (candles.length) return candles[candles.length - 1].t;
    if (klinesMap.size) return Math.max(...klinesMap.keys());
    return null;
  }
  function fpStartBackfill(g) {
    if (FP_BF.loading) return;
    const barT = fpCurrentBarT();
    if (barT == null) return;
    const token = ++FP_BF.token;
    FP_BF.barT = barT;
    FP_BF.loading = true;
    FP_BF.buffer = [];
    const fail = () => {
      if (g !== gen || token !== FP_BF.token) return;
      FP_BF.loading = false;
      meta.health.backfillErrors++;
      meta.health.lastError = "backfill unavailable";
      fpMarkPartial(barT, Date.now());
      const buf = FP_BF.buffer.splice(0);
      for (const t of buf) fpAddTrade(t.p, t.q, t.T, !t.m, t.a);
      rebuildFpBars();
      requestPaint(true);
    };
    apiGet(`/market/agg-trades?symbol=${encodeURIComponent(S2.sym)}&interval=${encodeURIComponent(S2.tf)}&barOpen=${barT}`).then((resp) => {
      if (g !== gen || token !== FP_BF.token) return;
      const trades = Array.isArray(resp && resp.trades) ? resp.trades : [];
      const complete = !!(resp && resp.complete === true);
      const fromTs = resp && +resp.from_ts > 0 ? +resp.from_ts : barT;
      let b = fpBarsMap.get(barT);
      const keepLiqs = b ? { liqs: b.liqs || [], llL: b.llL || 0n, lsL: b.lsL || 0n } : null;
      const firstPx = trades.length ? +trades[0].p : b ? +b.c : +meta.last || 0;
      if (b) fpBarsMap.delete(barT);
      if (trades.length || keepLiqs) {
        b = fpNewBar(barT, firstPx > 0 ? firstPx : 1);
        if (keepLiqs) {
          b.liqs = keepLiqs.liqs;
          b.llL = keepLiqs.llL;
          b.lsL = keepLiqs.lsL;
        }
      }
      let maxA = 0;
      for (const tr of trades) {
        const price = +tr.p, qty = +tr.q, ts = +tr.T, aid = +tr.a;
        if (!(price > 0) || !(qty > 0)) continue;
        if (!b) b = fpNewBar(barT, price);
        if (fpBookTrade(b, price, qty, !tr.m)) {
          if (aid > maxA) maxA = aid;
        }
      }
      if (b) {
        if (complete) {
          fpClearPartial(barT);
        } else {
          fpMarkPartial(barT, fromTs);
        }
      }
      if (maxA > meta.health.lastAggId) meta.health.lastAggId = maxA;
      FP_BF.loading = false;
      const buf = FP_BF.buffer.splice(0);
      for (const t of buf) fpAddTrade(t.p, t.q, t.T, !t.m, t.a);
      rebuildFpBars();
      requestPaint(true);
    }).catch(fail);
  }
  function fpApplyKline(c) {
    const b = fpBarsMap.get(c.t);
    if (!b || !b.fp) return;
    b.o = c.o;
    b.h = c.h;
    b.l = c.l;
    b.c = c.c;
    b.rev++;
  }
  function fpApplyLiq(data) {
    const o = data && data.o ? data.o : data || {};
    const side = String(o.S || "SELL");
    const price = +(o.ap || o.p || meta.last || 0);
    const qty = +(o.q || 0);
    const ts = +(o.T || data.E || Date.now());
    if (!(price > 0) || !(qty > 0)) return;
    const ivm = IV[S2.tf] || 6e4;
    const t = Math.floor(ts / ivm) * ivm;
    const b = fpBarsMap.get(t) || fpNewBar(t, price);
    const lots = Math.round(qty * Math.pow(10, Number.isFinite(b.ld) ? b.ld : meta.lotDecimals));
    if (side === "SELL") b.llL += BigInt(lots);
    else b.lsL += BigInt(lots);
    b.liqs = b.liqs || [];
    if (b.liqs.length < 30) b.liqs.push({ t: ts, p: price, q: qty, n: price * qty, s: side });
    tape.unshift({ kind: "liq", t: ts, p: price, q: qty, n: price * qty, s: side });
    if (tape.length > 80) tape.length = 80;
    renderTapeUI();
    if (!isInteracting()) flashLiqRail();
    meta.health.lastMsgMs = Date.now();
  }
  function computeAutoStep(force = false) {
    const sample = fpBars.filter((b) => b.fp && b.h > b.l).slice(-18);
    if (!sample.length) return;
    const ranges = sample.map((b) => (b.h - b.l) / meta.tickSpec.rawNum).sort((a, b) => a - b);
    const target = (ranges[Math.floor(ranges.length / 2)] || 100) / 15;
    let chosen = NICE_MULTS[0];
    for (const m of NICE_MULTS) {
      chosen = m;
      if (m >= target) break;
    }
    if (force || !fpAutoStepCand) {
      fpStepMult = chosen;
      fpAutoStepCand = chosen;
      fpAutoStepSince = 0;
    } else if (chosen !== fpStepMult) {
      const now = Date.now();
      if (chosen !== fpAutoStepCand) {
        fpAutoStepCand = chosen;
        fpAutoStepSince = now;
      } else if (now - fpAutoStepSince > 4e3) {
        fpStepMult = chosen;
        fpAutoStepCand = chosen;
        fpAutoStepSince = 0;
      }
    } else {
      fpAutoStepCand = fpStepMult;
      fpAutoStepSince = 0;
    }
    updateStepLabel();
  }
  function updateStepLabel() {
    const el = $("#stepLabel"), btn = $("#stepAutoBtn");
    if (el) el.textContent = (fpStepAuto ? "A:" : "") + intlNum(stepPrice(), stepDec());
    if (btn) btn.classList.toggle("on", fpStepAuto);
  }
  function analyzeBar(b, isClosed) {
    const mult = fpStepMult;
    const key = `${b.t}|${b.rev}|${mult}|${S2.fpRatio}|${S2.fpMinVol}|${S2.fpVaPct}|${S2.fpStack}|${isClosed ? 1 : 0}|${b.pt ? 1 : 0}`;
    const c = fpCache.get(b.t);
    if (c && c.key === key) return c.data;
    const partial = !!b.pt;
    const ld = Number.isFinite(b.ld) ? b.ld : meta.lotDecimals, rowMap = /* @__PURE__ */ new Map();
    if (b.fp && b.levels.size) {
      for (const [ti, pair] of b.levels.entries()) {
        const ri = Math.floor(ti / mult) * mult;
        let r = rowMap.get(ri);
        if (!r) {
          r = { rIdx: ri, price: FP.tickIdxToPrice(ri, meta.tickSpec), bL: 0n, aL: 0n, bid: 0, ask: 0, tot: 0, delta: 0, buyImb: false, sellImb: false, inVA: false, isPOC: false };
          rowMap.set(ri, r);
        }
        r.bL += pair[0];
        r.aL += pair[1];
      }
    }
    const rows = Array.from(rowMap.values()).sort((a, b2) => a.rIdx - b2.rIdx);
    let maxRowVol = 0, maxDeltaAbs = 0, totVol = 0, pocIdx = -1;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      r.bid = FP.lotsToNum(r.bL, ld);
      r.ask = FP.lotsToNum(r.aL, ld);
      r.tot = r.bid + r.ask;
      r.delta = r.ask - r.bid;
      totVol += r.tot;
      if (r.tot > maxRowVol) {
        maxRowVol = r.tot;
        pocIdx = i;
      }
      if (Math.abs(r.delta) > maxDeltaAbs) maxDeltaAbs = Math.abs(r.delta);
    }
    let pocRow = null, vahRow = null, valRow = null;
    if (pocIdx >= 0 && !partial) {
      pocRow = rows[pocIdx];
      pocRow.isPOC = pocRow.inVA = true;
      let acc = pocRow.tot, lo = pocIdx, hi = pocIdx, targ = totVol * (S2.fpVaPct / 100);
      while (acc < targ && (lo > 0 || hi < rows.length - 1)) {
        const uv = hi + 1 < rows.length ? rows[hi + 1].tot : -1;
        const dv = lo - 1 >= 0 ? rows[lo - 1].tot : -1;
        if (uv >= dv) {
          hi++;
          rows[hi].inVA = true;
          acc += rows[hi].tot;
        } else {
          lo--;
          rows[lo].inVA = true;
          acc += rows[lo].tot;
        }
      }
      vahRow = rows[hi];
      valRow = rows[lo];
    }
    const minR = rows.length ? rows[0].rIdx : 0, maxR = rows.length ? rows[rows.length - 1].rIdx : 0;
    let imbCnt = 0;
    if (!partial) {
      for (const r of rows) {
        if (r.rIdx > minR) {
          const opp = (rowMap.get(r.rIdx - mult) || { bid: 0 }).bid;
          if (r.ask >= S2.fpMinVol && r.ask > 0 && (opp === 0 || r.ask / opp >= S2.fpRatio)) {
            r.buyImb = true;
            imbCnt++;
          }
        }
        if (r.rIdx < maxR) {
          const opp = (rowMap.get(r.rIdx + mult) || { ask: 0 }).ask;
          if (r.bid >= S2.fpMinVol && r.bid > 0 && (opp === 0 || r.bid / opp >= S2.fpRatio)) {
            r.sellImb = true;
            imbCnt++;
          }
        }
      }
    }
    const stacked = [];
    if (!partial) {
      for (const side of ["buy", "sell"]) {
        let run = [];
        for (const r of rows) {
          const flag = side === "buy" ? r.buyImb : r.sellImb;
          if (flag && (!run.length || r.rIdx === run[run.length - 1].rIdx + mult)) run.push(r);
          else {
            if (run.length >= S2.fpStack) stacked.push({ side, loP: run[0].price, hiP: FP.tickIdxToPrice(run[run.length - 1].rIdx + mult, meta.tickSpec) });
            run = flag ? [r] : [];
          }
        }
        if (run.length >= S2.fpStack) stacked.push({ side, loP: run[0].price, hiP: FP.tickIdxToPrice(run[run.length - 1].rIdx + mult, meta.tickSpec) });
      }
    }
    const uaHigh = !partial && isClosed && rows.length >= 2 && rows[rows.length - 1].bid > 0 && rows[rows.length - 1].ask > 0 ? rows[rows.length - 1].price + stepPrice() * 0.5 : null;
    const uaLow = !partial && isClosed && rows.length >= 2 && rows[0].bid > 0 && rows[0].ask > 0 ? rows[0].price + stepPrice() * 0.5 : null;
    let div = null, abs = null;
    if (b.fp && !partial && b.v > 0 && b.d != null) {
      const dr = b.d / b.v;
      if (b.c > b.o && dr < -0.05) div = "bear";
      else if (b.c < b.o && dr > 0.05) div = "bull";
      const rng = b.h - b.l;
      if (rng > 0 && rows.length >= 4) {
        const t2 = rows.slice(-2), tv = t2.reduce((s, x) => s + x.tot, 0), td = t2.reduce((s, x) => s + x.delta, 0);
        if (tv >= b.v * 0.18 && td > 0 && (b.h - Math.max(b.o, b.c)) / rng >= 0.3) abs = "sell";
        const b2 = rows.slice(0, 2), bv = b2.reduce((s, x) => s + x.tot, 0), bd = b2.reduce((s, x) => s + x.delta, 0);
        if (bv >= b.v * 0.18 && bd < 0 && (Math.min(b.o, b.c) - b.l) / rng >= 0.3) abs = "buy";
      }
    }
    const data = { rows, rowMap, maxRowVol, maxDeltaAbs, pocRow, vahRow, valRow, stacked, uaHigh, uaLow, div, abs, imbCnt };
    fpCache.set(b.t, { key, data });
    return data;
  }
  function renderLayerChips() {
    const el = $("#cLayers");
    if (!el) return;
    if (S2.centerTab === "ta") {
      el.replaceChildren();
      [["trendline", "Trend"], ["hline", "HLine"], ["fibRetrace", "Fib GP"], ["orderBlock", "OB"], ["fvg", "FVG"], ["longPos", "Long"], ["shortPos", "Short"], ["text", "Text"]].forEach(([id, lbl]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "smc-lbtn";
        b.textContent = lbl;
        b.onclick = () => TA?.setTool(id);
        el.appendChild(b);
      });
      return;
    }
    const frag = document.createDocumentFragment();
    if (S2.centerTab === "smc") {
      for (const [k, lbl] of SMC_LAYER_META) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "smc-lbtn" + (S2.smcLayers[k] ? " on" : "");
        b.dataset.layer = k;
        b.textContent = lbl;
        frag.appendChild(b);
      }
      const p = document.createElement("span");
      p.className = "smc-pill";
      p.style.marginLeft = "auto";
      p.textContent = `Sw${S2.smcCfg.sw}/In${S2.smcCfg.it}`;
      frag.appendChild(p);
    } else {
      for (const [k, lbl] of FP_LAYER_META) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "smc-lbtn" + (S2.fpLayers[k] ? " on" : "");
        b.dataset.fplayer = k;
        b.textContent = lbl;
        frag.appendChild(b);
      }
      const p = document.createElement("span");
      p.className = "smc-pill";
      p.style.marginLeft = "auto";
      p.textContent = `${Math.round(S2.fpRatio * 100)}% · VA${S2.fpVaPct}%`;
      frag.appendChild(p);
    }
    el.replaceChildren(frag);
  }
  function syncFpSetupInputs() {
    const set = (id, v) => {
      const el = $("#" + id);
      if (el) el.value = v;
    };
    set("cfgRatio", Math.round(S2.fpRatio * 100));
    set("cfgMinVol", S2.fpMinVol);
    set("cfgStack", S2.fpStack);
    set("cfgVa", S2.fpVaPct);
    set("cfgWhale", meta.whaleUsd || 1e5);
  }
  function commitFpCfg() {
    const r = $("#cfgRatio");
    if (!r) return;
    S2.fpRatio = Math.max(1.2, (parseFloat(r.value) || 300) / 100);
    S2.fpMinVol = Math.max(0, parseFloat($("#cfgMinVol").value) || 0);
    S2.fpStack = Math.max(2, parseInt($("#cfgStack").value, 10) || 3);
    S2.fpVaPct = clamp(parseFloat($("#cfgVa").value) || 68, 50, 90);
    meta.whaleUsd = Math.max(500, parseFloat($("#cfgWhale").value) || 1e5);
    fpCache.clear();
    save();
    renderLayerChips();
    updateStepLabel();
    updateCardsUI();
    requestPaint(true);
  }
  function updateMetaUI() {
    if (meta.last > 0) {
      const px = $("#px");
      if (px) {
        px.textContent = fp(meta.last);
        if (prevLast !== null && meta.last !== prevLast) {
          const nowF = performance.now();
          if (nowF - pxFlashAt >= 333) {
            pxFlashAt = nowF;
            px.classList.remove("fu", "fd");
            px.classList.add(meta.last > prevLast ? "fu" : "fd");
            clearTimeout(pxFlashTimer);
            pxFlashTimer = setTimeout(() => {
              try {
                px.classList.remove("fu", "fd");
              } catch {
              }
            }, 720);
          }
        }
      }
      prevLast = meta.last;
      const dl = $("#domLast");
      if (dl) dl.textContent = fp(meta.last);
      document.title = `${fp(meta.last)} ${meta.symbol} · sika_x7 v1.5`;
    }
    const pc = $("#pc");
    if (pc) {
      pc.textContent = (meta.pct24h >= 0 ? "+" : "") + intlNum(meta.pct24h || 0, 2) + "%";
      pc.className = meta.pct24h >= 0 ? "up" : "dn";
    }
    const sh = $("#sH"), sl = $("#sL"), sv = $("#sV"), sf = $("#sF"), so = $("#sO");
    if (sh) sh.textContent = meta.hi24 ? fp(meta.hi24) : "-";
    if (sl) sl.textContent = meta.lo24 ? fp(meta.lo24) : "-";
    if (sv) sv.textContent = meta.qv24 ? "$" + fv(meta.qv24) : "-";
    const cd = Math.max(0, (meta.nextFunding || 0) - Date.now()) / 1e3 | 0;
    if (sf) sf.textContent = `${intlNum((meta.funding || 0) * 100, 4)}% (${pad2(cd / 3600 | 0)}:${pad2(cd % 3600 / 60 | 0)})`;
    if (so) so.textContent = meta.oi != null ? fv(meta.oi) + " " + baseAsset() : "-";
    const pf = $("#pFlowPill");
    if (pf) pf.textContent = `Flow ${intlNum(meta.tps || 0, 1)}/s`;
  }
  function updateCardsUI() {
    const cardState = !loadOk ? "loading" : STALE ? "stale" : navigator.onLine === false ? "offline" : "ready";
    for (const id of ["#pulseCard", "#smcBar"]) {
      const el = $(id);
      if (el) el.dataset.panelState = cardState;
    }
    const curFp = fpBars[fpBars.length - 1];
    if (curFp) {
      const set = (id, v) => {
        const el = $("#" + id);
        if (el) el.textContent = v;
      };
      set("pkVol", fv(curFp.v));
      const dm = (v) => {
        if (v == null || !isFinite(v)) return "—";
        const a = Math.abs(v || 0), s = v < 0 ? "-" : "+";
        if (a >= 1e9) return s + intlNum(a / 1e9, 1) + "B";
        if (a >= 1e6) return s + intlNum(a / 1e6, 1) + "M";
        if (a >= 1e3) return s + intlNum(Math.round(a / 1e3), 0) + "K";
        return s + intlNum(a, 1);
      };
      set("pkMinMax", `${dm(curFp.maxD)}/${dm(curFp.minD)}`);
      const lq = (curFp.liqL || 0) + (curFp.liqS || 0);
      set("pkLiq", lq > 0 ? fv(lq) + " " + baseAsset() : "0");
      const hasAgg = curFp.av != null && curFp.bv != null && isFinite(curFp.av) && isFinite(curFp.bv);
      const totA = hasAgg ? (curFp.av || 0) + (curFp.bv || 0) : 0;
      const bp = totA > 0 ? Math.round(curFp.av / totA * 100) : null;
      const ab = $("#aggBuyBar"), as = $("#aggSellBar");
      if (ab) ab.style.width = (bp == null ? 0 : bp) + "%";
      if (as) as.style.width = (bp == null ? 0 : 100 - bp) + "%";
      set("aggBuyTxt", bp == null ? "Ask Lift —" : `Ask Lift ${bp}% (${fv(curFp.av)})`);
      set("aggSellTxt", bp == null ? "Bid Hit —" : `Bid Hit ${100 - bp}% (${fv(curFp.bv)})`);
    }
    if (S2.centerTab === "ta" && TA) {
      const s = TA.getStateSummary();
      const p1 = $("#cPill1"), p2 = $("#cPill2"), p3 = $("#cPill3"), p4 = $("#cPill4"), dg = $("#cDiag");
      if (p1) {
        p1.textContent = `TOOL ${String(s.tool || "").toUpperCase()}`;
        p1.className = "smc-pill";
      }
      if (p2) {
        p2.textContent = `${s.count} DRW`;
        p2.className = "smc-pill gold";
      }
      if (p3) {
        p3.textContent = s.locked ? "LOCKED" : "EDITABLE";
        p3.className = "smc-pill " + (s.locked ? "bear" : "bull");
      }
      if (p4) {
        p4.textContent = s.hidden ? "HIDDEN" : "VISIBLE";
        p4.className = "smc-pill";
      }
      if (dg) dg.innerHTML = `<b>TA Studio:</b> Draw over ${S2.fp ? "Footprint" : "Candles+SMC"} · Tap <b>Code</b> (or Alt+B) to share/load booking codes.`;
      return;
    }
    if (S2.centerTab === "smc") {
      const smc = smcData();
      if (!smc || !candles.length) return;
      const px = candles[candles.length - 1].c, sw = smc.sw.latest, it = smc.it.latest;
      const p1 = $("#cPill1"), p2 = $("#cPill2"), p3 = $("#cPill3"), p4 = $("#cPill4"), dg = $("#cDiag");
      if (p1) {
        p1.textContent = sw.trend === 1 ? "SWING ▲" : sw.trend === -1 ? "SWING ▼" : "SWING ·";
        p1.className = "smc-pill " + (sw.trend === 1 ? "bull" : sw.trend === -1 ? "bear" : "");
      }
      if (p2) {
        p2.textContent = it.trend === 1 ? "INT ▲" : it.trend === -1 ? "INT ▼" : "INT ·";
        p2.className = "smc-pill " + (it.trend === 1 ? "bull" : it.trend === -1 ? "bear" : "");
      }
      let zt = "ZONE ·", zc = "smc-pill";
      if (sw.top != null && sw.bot != null && sw.top > sw.bot) {
        const zp = clamp((px - sw.bot) / (sw.top - sw.bot) * 100, 0, 100);
        zt = zp < 45 ? `DISC ${intlNum(zp, 0)}%` : zp > 55 ? `PREM ${intlNum(zp, 0)}%` : `EQ ${intlNum(zp, 0)}%`;
        zc = "smc-pill " + (zp < 45 ? "bull" : zp > 55 ? "bear" : "gold");
      }
      if (p3) {
        p3.textContent = zt;
        p3.className = zc;
      }
      if (p4) p4.textContent = `OB ${it.obs.length + sw.obs.length} · FVG ${smc.fvg.latest.length}`;
      const evs = [...smc.it.events, ...smc.sw.events].sort((a, b) => a.x1 - b.x1);
      const le = evs[evs.length - 1];
      if (dg) dg.innerHTML = `<b>Last Break:</b> ${le ? `${le.dir === 1 ? "▲" : "▼"} ${le.kind} @ ${fp(le.level)}` : "Building structure…"}`;
      if (smcDetailOpen) {
        const obs = [...sw.obs.slice(-2).map((o) => ({ ...o, t: "SW OB" })), ...it.obs.slice(-3).map((o) => ({ ...o, t: "OB" }))].reverse().map((o) => `<div class="${o.dir === 1 ? "up" : "dn"}">${o.dir === 1 ? "▲" : "▼"} ${o.t}: ${fp(o.lo)}–${fp(o.hi)}</div>`).join("");
        const fvgs = smc.fvg.latest.slice(-4).reverse().map((f) => `<div class="${f.dir === 1 ? "up" : "dn"}">${f.dir === 1 ? "▲" : "▼"} FVG: ${fp(f.bot)}–${fp(f.top)}</div>`).join("");
        const cd = $("#cDetail");
        if (cd) cd.innerHTML = `<div class="fp-col"><h5>Order Blocks</h5>${obs || "None"}</div><div class="fp-col"><h5>Fair Value Gaps</h5>${fvgs || "None"}</div>`;
      }
    } else if (curFp) {
      const an = analyzeBar(curFp, false), sd = stepDec();
      const dC = curFp.d != null && isFinite(curFp.d) ? curFp.d : null;
      const dp = dC != null && curFp.v > 0 ? dC / curFp.v * 100 : null;
      const p1 = $("#cPill1"), p2 = $("#cPill2"), p3 = $("#cPill3"), p4 = $("#cPill4"), dg = $("#cDiag");
      if (p1) {
        p1.textContent = `Δ ${dC == null ? "—" : (dC >= 0 ? "+" : "") + fv(dC)} (${dp == null ? "—" : (dp >= 0 ? "+" : "") + intlNum(dp, 1) + "%"})`;
        p1.className = "smc-pill " + (dC == null ? "" : dC >= 0 ? "bull" : "bear");
      }
      if (p2) {
        p2.textContent = `CVD ${(cvdTotal >= 0 ? "+" : "") + fv(cvdTotal)}`;
        p2.className = "smc-pill " + (cvdTotal >= 0 ? "bull" : "bear");
      }
      if (p3) {
        p3.textContent = an.pocRow ? `POC ${fp(an.pocRow.price, sd)}` : "POC --";
        p3.className = "smc-pill gold";
      }
      if (p4) p4.textContent = `IMB ${an.imbCnt} · STK ${an.stacked.length}`;
      const warnLed = $("#fpWarnLed");
      if (warnLed) {
        if (an.div || an.abs || an.stacked.length) {
          warnLed.style.display = "inline-flex";
          setLed(warnLed, "led-warn");
        } else warnLed.style.display = "none";
      }
      const notes = [];
      if (an.div === "bear") notes.push("Bearish Δ DIV");
      else if (an.div === "bull") notes.push("Bullish Δ DIV");
      if (an.abs === "sell") notes.push("Upper ABS");
      else if (an.abs === "buy") notes.push("Lower ABS");
      const va = an.valRow && an.vahRow ? `VA ${fp(an.valRow.price, sd)}–${fp(an.vahRow.price, sd)}` : "Building VA";
      if (dg) dg.innerHTML = `<b>Flow Read:</b> ${va} · ${notes.join(" · ") || (curFp.fp ? "Tick-level active" : "OHLC seed")}${meta.health.gapEvents > 0 ? ` · <span class="gold">Gaps:${meta.health.gapEvents}</span>` : ""}`;
      if (smcDetailOpen) {
        const h = meta.health || {};
        const stk = an.stacked.map((z) => `<div class="${z.side === "buy" ? "up" : "dn"}">${z.side === "buy" ? "▲ Buy" : "▼ Sell"} ${fp(z.loP, sd)}–${fp(z.hiP, sd)}</div>`).join("");
        const cd = $("#cDetail");
        if (cd) cd.innerHTML = `
        <div class="fp-col"><h5>Value Area (${S2.fpVaPct}%)</h5><div>VAH: <b class="dn">${an.vahRow ? fp(an.vahRow.price + stepPrice(), sd) : "-"}</b></div><div>POC: <b class="gold">${an.pocRow ? fp(an.pocRow.price, sd) : "-"}</b></div><div>VAL: <b class="up">${an.valRow ? fp(an.valRow.price, sd) : "-"}</b></div></div>
        <div class="fp-col"><h5>Active Stacks</h5>${stk || '<span style="color:var(--mut)">None on bar</span>'}</div>
        <div class="fp-col"><h5>Zero-Silent-Error Health</h5>
          <div>AggID: <b>${h.lastAggId || 0}</b> · Dedup: <b>${h.dedupCount || 0}</b></div>
          <div>Gaps: <b class="${h.gapEvents > 0 ? "gold" : ""}">${h.gapEvents || 0}</b> · InvFail: <b class="${h.invariantFailures + clientInvFails > 0 ? "dn" : "up"}">${(h.invariantFailures || 0) + clientInvFails}</b></div>
          <div>RC(m/p): <b>${h.wsMarketReconnects || 0}/${h.wsPublicReconnects || 0}</b> · Net: <b>${lowNet ? "SAVER" : "FAST"}</b></div>
        </div>`;
      }
    }
  }
  function renderDepthUI() {
    const asks = depth.a.slice(0, 11), bids = depth.b.slice(0, 11);
    const domPane = $("#paneDom");
    if (!asks.length && !bids.length) {
      if (domPane && DOCK_OPEN && DOCK_TAB === "book" && !isInteracting()) setPanelState(domPane, navigator.onLine === false ? "offline" : "loading", navigator.onLine === false ? "Offline — reconnecting…" : "Waiting for order book…");
      return;
    }
    if (domPane) setPanelState(domPane, "ready");
    const aSum = asks.reduce((s, x) => s + x[1], 0), bSum = bids.reduce((s, x) => s + x[1], 0);
    const bp = Math.round(bSum / (aSum + bSum || 1) * 100);
    const bk = $("#pkBook");
    if (bk) bk.textContent = `${bp}B / ${100 - bp}A`;
    if (asks.length && bids.length) {
      const sp = asks[0][0] - bids[0][0], bps = bids[0][0] > 0 ? sp / bids[0][0] * 1e4 : 0;
      const ticks = meta.tickSpec.rawNum > 0 ? sp / meta.tickSpec.rawNum : 0;
      const tickTxt = ticks >= 0.5 && Math.abs(ticks - Math.round(ticks)) < 0.05 ? `${Math.round(ticks)}t · ` : "";
      const ds = $("#domSpread");
      if (ds) ds.textContent = `${intlNum(sp, meta.pricePrec)} (${tickTxt}${intlNum(bps, 2)}bp)`;
      const pp = $("#pSpreadPill");
      if (pp) pp.textContent = `Spread ${tickTxt}${intlNum(bps, 2)}bp`;
    }
    if (!DOCK_OPEN || DOCK_TAB !== "book" || isInteracting()) return;
    if (!asks.length && !bids.length) return;
    const maxQ = Math.max(...asks.map((x) => x[1]), ...bids.map((x) => x[1]), 1e-9);
    const build = (list, cls) => {
      const frag = document.createDocumentFragment();
      let cum = 0;
      const rows = list.map(([p, q]) => {
        cum += q;
        return { p, q, cum };
      });
      for (const r of cls === "ask" ? rows.reverse() : rows) {
        const d = document.createElement("div");
        d.className = "dom-row " + cls;
        const bar = document.createElement("div");
        bar.className = "dom-bar";
        bar.style.width = Math.min(100, r.q / maxQ * 100).toFixed(1) + "%";
        const c1 = document.createElement("span");
        c1.className = "dp";
        c1.textContent = fp(r.p);
        const c2 = document.createElement("span");
        c2.className = "dq";
        c2.textContent = fv(r.q);
        const c3 = document.createElement("span");
        c3.className = "dc";
        c3.textContent = fv(r.cum);
        d.append(bar, c1, c2, c3);
        frag.appendChild(d);
      }
      return frag;
    };
    const da = $("#domAsks"), db = $("#domBids");
    if (da) da.replaceChildren(build(asks, "ask"));
    if (db) db.replaceChildren(build(bids, "bid"));
  }
  function renderTapeUI() {
    if (isInteracting()) return;
    const pp = $("#pulsePrints"), top = tape.slice(0, 2);
    if (pp) {
      pp.classList.toggle("on", top.length > 0);
      if (!top.length) {
        pp.replaceChildren();
      } else {
        const pf = document.createDocumentFragment();
        for (const it of top) {
          const d = document.createElement("div");
          d.className = "pp-row";
          const isLiq = it.kind === "liq", tm = new Date(it.t);
          const c1 = document.createElement("span");
          c1.style.color = "var(--mut)";
          c1.textContent = `${pad2(tm.getHours())}:${pad2(tm.getMinutes())}:${pad2(tm.getSeconds())}`;
          const c2 = document.createElement("span");
          c2.style.color = isLiq ? "var(--gold)" : it.s === "BUY" ? "var(--up)" : "var(--dn)";
          c2.textContent = isLiq ? it.s === "SELL" ? UI.longLiq : UI.shortLiq : it.s;
          const c3 = document.createElement("span");
          c3.textContent = fp(it.p);
          const c4 = document.createElement("span");
          c4.style.color = "var(--fg-hi)";
          c4.textContent = fUsd(it.n);
          d.append(c1, c2, c3, c4);
          pf.appendChild(d);
        }
        pp.replaceChildren(pf);
      }
    }
    const pane = $("#paneTape");
    if (!pane) return;
    if (!DOCK_OPEN || DOCK_TAB !== "tape" || isInteracting()) return;
    if (!tape.length) {
      setPanelState(pane, navigator.onLine === false ? "offline" : "loading", navigator.onLine === false ? "Offline — reconnecting…" : "Waiting for the trade tape…");
      return;
    }
    setPanelState(pane, "ready");
    const frag = document.createDocumentFragment();
    for (const it of tape.slice(0, 50)) {
      const d = document.createElement("div");
      const isLiq = it.kind === "liq";
      d.className = "tape-row " + (isLiq ? "liq" : it.s === "BUY" ? "buy" : "sell");
      const tm = new Date(it.t), ts = `${pad2(tm.getHours())}:${pad2(tm.getMinutes())}:${pad2(tm.getSeconds())}`;
      const c1 = document.createElement("span");
      c1.style.color = "var(--mut)";
      c1.textContent = ts;
      const c2 = document.createElement("span");
      c2.style.color = isLiq ? "var(--gold)" : it.s === "BUY" ? "var(--up)" : "var(--dn)";
      c2.textContent = isLiq ? it.s === "SELL" ? UI.longLiq : UI.shortLiq : it.s;
      const c3 = document.createElement("span");
      c3.textContent = fp(it.p);
      const c4 = document.createElement("span");
      c4.style.textAlign = "right";
      c4.textContent = fUsd(it.n);
      d.append(c1, c2, c3, c4);
      frag.appendChild(d);
    }
    pane.replaceChildren(frag);
  }
  function renderMoversUI() {
    const listEl = $("#mvList");
    if (!listEl) return;
    const q = ($("#mvSearch") && $("#mvSearch").value || "").trim().toUpperCase();
    const base = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"];
    const list = movers.length ? movers.filter((x) => !q || x.sym.includes(q)) : base.filter((s) => !q || s.includes(q)).map((s) => ({ sym: s, px: 0, pct: 0, qv: 0 }));
    const pane = $("#paneMovers");
    if (pane) setPanelState(pane, "ready");
    if (!list.length) {
      if (pane) setPanelState(pane, "empty", "No markets matched.");
      return;
    }
    const frag = document.createDocumentFragment();
    for (const r of list.slice(0, 60)) {
      const d = document.createElement("div");
      d.className = "mv-row" + (r.sym === S2.sym ? " active" : "");
      d.dataset.sym = r.sym;
      const l = document.createElement("div");
      const nm = document.createElement("strong");
      nm.style.color = "var(--fg-hi)";
      nm.textContent = r.sym;
      const vl = document.createElement("div");
      vl.style.cssText = "font-size:11px;color:var(--mut)";
      vl.textContent = r.qv ? `${UI.vol || "Vol"} ${fUsd(r.qv)}` : "Perpetual";
      l.append(nm, vl);
      const px = document.createElement("div");
      px.textContent = r.px ? fp(r.px, decFor(r.px)) : "—";
      const pc = document.createElement("div");
      pc.className = r.pct >= 0 ? "up" : "dn";
      pc.style.textAlign = "right";
      pc.textContent = r.qv ? `${r.pct >= 0 ? "+" : ""}${intlNum(r.pct, 2)}%` : "";
      d.append(l, px, pc);
      frag.appendChild(d);
    }
    listEl.replaceChildren(frag);
  }
  function renderMovers() {
    renderMoversUI();
  }
  function loadMovers() {
    if (!movers.length) fetchMovers();
    else renderMoversUI();
  }
  const tooltip = $("#tooltip");
  let lastFcBottom = "", lastLatestShown = null, lastAutoOn = null;
  let STAGE = { W: 0, H: 0, lgH: 18 };
  function measureStage() {
    const W = cv.clientWidth || 0, H = cv.clientHeight || 0;
    const lgEl = $("#lg");
    const lgH = lgEl ? lgEl.getBoundingClientRect().height || 18 : 18;
    STAGE = { W, H, lgH };
    return STAGE;
  }
  function rrect(x, y, w, h, r) {
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, w, h, r);
    else ctx.rect(x, y, w, h);
  }
  function requestPaint(force = false) {
    if (force) {
      if (!raf) raf = requestAnimationFrame(draw);
      return;
    }
    const minGap = lowNet ? 250 : 16;
    const now = performance.now();
    if (now - lastPaintTs >= minGap) {
      if (!raf) raf = requestAnimationFrame(draw);
    } else if (!raf) {
      setTimeout(() => {
        if (!raf) raf = requestAnimationFrame(draw);
      }, minGap - (now - lastPaintTs));
    }
  }
  function render() {
    requestPaint(true);
  }
  function layout() {
    if (!STAGE.W || !STAGE.H) measureStage();
    const W = STAGE.W, H = STAGE.H;
    const T = Math.max(28, Math.round(STAGE.lgH + 14));
    const vm = vpMetrics(W);
    const fc = $("#flCtrl");
    const setFcBottom = (pxVal) => {
      const v = pxVal + "px";
      if (fc && lastFcBottom !== v) {
        fc.style.bottom = v;
        lastFcBottom = v;
      }
    };
    if (S2.fp) {
      const subH = vm.statsH + vm.cvdH;
      const pB2 = Math.max(90, H - subH);
      setFcBottom(subH + 8);
      return { W, H, L: 4, R: vm.axisW, pr: W - vm.axisW, T, pB: pB2, fullB: pB2, statsTop: pB2, cvdTop: pB2 + vm.statsH, vm };
    }
    const B = 20, fullB = H - B, totalH = Math.max(80, fullB - T), gap = 5, panes = [];
    if (S2.vol) panes.push({ id: "vol", ratio: 0.085 });
    if (S2.macd) panes.push({ id: "macd", ratio: 0.105 });
    if (S2.rsi) panes.push({ id: "rsi", ratio: 0.085 });
    let gapUse = gap, subTotal = 0;
    if (panes.length) {
      const budget = Math.floor(totalH * 0.3);
      const n = panes.length;
      gapUse = n > 1 ? Math.min(gap, Math.max(2, Math.floor(budget * 0.12 / (n - 1)))) : 0;
      const maxH = Math.max(n, budget - gapUse * (n - 1));
      const desired = panes.map((p) => Math.max(24, Math.round(totalH * p.ratio)));
      let sumDesired = desired.reduce((a, b) => a + b, 0);
      const sc = sumDesired > maxH ? maxH / sumDesired : 1;
      const heights = desired.map((h) => Math.max(1, Math.floor(h * sc)));
      let sumH = heights.reduce((a, b) => a + b, 0);
      while (sumH > maxH) {
        let idx = heights.indexOf(Math.max(...heights));
        if (heights[idx] <= 1) break;
        heights[idx]--;
        sumH--;
      }
      panes.forEach((p, i) => {
        p.h = heights[i];
      });
      subTotal = sumH + gapUse * (n - 1);
    }
    const pB = fullB - subTotal;
    let ct = pB + gapUse;
    const sub = {};
    for (const p of panes) {
      sub[p.id] = { t: ct, b: ct + p.h };
      ct += p.h + gapUse;
    }
    setFcBottom(H - pB + 8);
    return { W, H, L: 6, R: vm.axisW, pr: W - vm.axisW, T, B, pB, fullB, sub, vm };
  }
  function idxToX(i, g) {
    if (S2.fp) {
      const rightX = g.pr - (S2.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
      return rightX - (fpBars.length - 1 - i + V.fpOff) * S2.fpBarW - S2.fpBarW * 0.5;
    }
    return g.pr - (candles.length - 1 - i + V.off) * S2.bw - S2.bw / 2;
  }
  function xToIdx(x, g) {
    if (S2.fp) {
      const rightX = g.pr - (S2.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
      return fpBars.length - 1 + V.fpOff - (rightX - x - S2.fpBarW * 0.5) / S2.fpBarW;
    }
    return candles.length - 1 + V.off - (g.pr - x - S2.bw * 0.5) / S2.bw;
  }
  const priceToY = (p, g, b) => g.T + (1 - (p - b.lo) / (b.hi - b.lo || 1)) * (g.pB - g.T);
  const yToPrice = (y, g, b) => b.lo + (1 - (y - g.T) / (g.pB - g.T || 1)) * (b.hi - b.lo);
  function focusTimeRange(t0, t1, lo, hi) {
    const bars = S2.fp ? fpBars : candles;
    if (!bars.length) return;
    const tfMs = Math.max(1e3, (meta.tfSec || 60) * 1e3), g = layout();
    const toI = (ts) => {
      if (ts <= bars[0].t) return (ts - bars[0].t) / tfMs;
      if (ts >= bars[bars.length - 1].t) return bars.length - 1 + (ts - bars[bars.length - 1].t) / tfMs;
      let a = 0, b = bars.length - 1;
      while (b - a > 1) {
        const m = a + b >> 1;
        if (bars[m].t <= ts) a = m;
        else b = m;
      }
      return a + (ts - bars[a].t) / Math.max(1, bars[b].t - bars[a].t);
    };
    const i0 = toI(Math.min(t0, t1)), i1 = toI(Math.max(t0, t1));
    const pad = Math.max(3, (i1 - i0) * 0.16), span = Math.max(10, i1 - i0 + pad * 2);
    if (S2.fp) {
      const rightX = g.pr - (S2.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
      S2.fpBarW = clamp((rightX - g.L) / span, 18, 220);
      V.fpOff = clamp(bars.length - 1 - (i1 + pad), -3, Math.max(10, bars.length));
      V.fpFollow = false;
      V.fpUserAt = Date.now();
      V.fpLo = null;
      V.fpHi = null;
      V.fpRangeAt = 0;
      syncFpLiveUI();
    } else {
      S2.bw = clamp((g.pr - g.L) / span, 1.5, 60);
      V.off = clamp(bars.length - 1 - (i1 + pad), -bars.length + 3, 60);
    }
    if (lo != null && hi != null && isFinite(lo) && isFinite(hi) && hi > lo) {
      const pp = (hi - lo) * 0.14;
      V.yman = true;
      V.yLo = Math.max(1e-10, lo - pp);
      V.yHi = hi + pp;
      const ab = $("#bAuto");
      if (ab) ab.classList.remove("on");
    }
    requestPaint(true);
  }
  function switchFeed(sym, tf) {
    let changed = false;
    if (sym) {
      const s = String(sym).toUpperCase();
      if (s !== S2.sym) {
        S2.sym = s;
        $("#sym").value = s;
        changed = true;
      }
    }
    if (tf && IV[tf] && tf !== S2.tf) {
      S2.tf = tf;
      markTf();
      changed = true;
    }
    if (!changed) {
      if (TA) TA.onChartSnapshot(S2.sym, S2.tf);
      return;
    }
    SMC_CACHE.k = "";
    save();
    load();
    updateChatCtx();
  }
  function syncLatestPill(gIn) {
    const btn = $("#bLatest");
    if (!btn) return;
    let show = false;
    if (S2.fp) {
      if (fpBars.length) {
        const g = gIn || layout();
        const latestX = fpCenterX(fpBars.length - 1, g);
        const offscreen = latestX < g.L || latestX > g.pr;
        const offAway = !V.fpFollow || Math.abs(V.fpOff - g.vm.defaultOff) > 0.75;
        show = offscreen || offAway;
      }
    } else if (candles.length) {
      const g = gIn || layout();
      const latestX = g.pr - V.off * S2.bw - S2.bw / 2;
      const offscreen = latestX < g.L || latestX > g.pr;
      const offAway = Math.abs(V.off - 8) > 1.5;
      show = offscreen || offAway;
    }
    if (lastLatestShown !== show) {
      lastLatestShown = show;
      btn.hidden = !show;
      btn.classList.toggle("on", show);
    }
  }
  $("#bLatest") && ($("#bLatest").onclick = () => {
    stopPanInertia();
    if (S2.fp) {
      const vm = layout().vm;
      V.fpFollow = true;
      V.fpUserAt = 0;
      V.fpLo = null;
      V.fpHi = null;
      V.fpRangeAt = 0;
      V.fpOff = vm.defaultOff;
      syncFpLiveUI();
    } else {
      V.off = 8;
      V.yman = false;
      const ab = $("#bAuto");
      if (ab) ab.classList.add("on");
    }
    save();
    render();
  });
  function chartDpr() {
    return Math.min(window.devicePixelRatio || 1, frameMs < 8 ? 2.5 : 2);
  }
  function draw() {
    raf = 0;
    lastPaintTs = performance.now();
    const dNow = lastPaintTs;
    if (lastDrawAt > 0) frameMs = frameMs * 0.9 + Math.min(120, Math.max(1, dNow - lastDrawAt)) * 0.1;
    lastDrawAt = dNow;
    if (!candles.length && !fpBars.length) {
      const lb = $("#bLatest");
      if (lb) lb.hidden = true;
      return;
    }
    const g = layout(), { W, H } = g;
    if (!W || !H) return;
    const dpr = chartDpr();
    const px = (v) => Math.round(v * dpr) / dpr;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    const autoOn = !V.yman;
    if (lastAutoOn !== autoOn) {
      lastAutoOn = autoOn;
      const autoBtn = $("#bAuto");
      if (autoBtn) autoBtn.classList.toggle("on", autoOn);
    }
    if (S2.fp) drawFootprint(g);
    else drawCandlesticks(g);
    if (TA) TA.renderOverlay(ctx, g);
    syncLatestPill(g);
  }
  function drawWatermark(g) {
    ctx.save();
    ctx.globalAlpha = C.isLight ? 0.05 : 0.04;
    ctx.fillStyle = C.fgHi;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const pw = g.pr - g.L, ph = g.pB - g.T;
    const ws2 = clamp(pw / 9.5, 24, 68);
    ctx.font = `700 ${ws2}px "Playfair Display", Georgia, serif`;
    ctx.fillText(meta.symbol, g.L + pw * 0.5, g.T + ph * 0.48);
    ctx.font = `600 ${clamp(pw / 42, 11, 18)}px Inter, sans-serif`;
    ctx.fillText(meta.tf.toUpperCase(), g.L + pw * 0.5, g.T + ph * 0.48 + ws2 * 0.7);
    ctx.restore();
  }
  function drawSmcOverlay(g, smc, X, Y, i0, bw, alphaScale) {
    if (!smc) return;
    const { L, T, pr, pB } = g, sw = smc.sw.latest, it = smc.it.latest;
    ctx.save();
    ctx.globalAlpha = alphaScale;
    const zone = (x0, y0, w, h, color, a0, dashed) => {
      const hh = Math.max(2, h);
      const gr = ctx.createLinearGradient(x0, 0, x0 + w, 0);
      gr.addColorStop(0, withAlpha(color, a0));
      gr.addColorStop(1, withAlpha(color, 0.03));
      ctx.fillStyle = gr;
      rrect(x0, y0, w, hh, 3);
      ctx.fill();
      ctx.fillStyle = withAlpha(color, 0.72);
      if (dashed) {
        ctx.save();
        ctx.setLineDash([4, 3]);
        ctx.strokeStyle = withAlpha(color, 0.8);
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(x0 + 1, y0 + 1);
        ctx.lineTo(x0 + 1, y0 + hh - 1);
        ctx.stroke();
        ctx.restore();
      } else {
        ctx.fillRect(x0, y0 + 1, 2, Math.max(1, hh - 2));
      }
    };
    const tagBoxes = [];
    const zoneTag = (label, yTop, yBot, color) => {
      if (alphaScale <= 0.5) return;
      const visTop = Math.max(Math.min(yTop, yBot), T), visBot = Math.min(Math.max(yTop, yBot), pB);
      if (visBot < T + 1 || visTop > pB - 1) return;
      const mid = clamp((visTop + visBot) / 2, T + 9, pB - 9);
      ctx.save();
      ctx.font = "700 11px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const tw = ctx.measureText(label).width + 12, th = 16;
      const tx = Math.max(L + 3, pr - tw - 5);
      let ty = clamp(mid - th / 2, T + 2, pB - th - 2);
      const hit = (y) => tagBoxes.some((b) => !(y + th + 2 <= b.y || y >= b.y + b.h + 2));
      if (hit(ty)) {
        let placed = false;
        for (let d = 1; d <= 24 && !placed; d++) {
          const up = ty - d * (th + 2), down2 = ty + d * (th + 2);
          if (up >= T + 2 && !hit(up)) {
            ty = up;
            placed = true;
          } else if (down2 <= pB - th - 2 && !hit(down2)) {
            ty = down2;
            placed = true;
          }
        }
      }
      tagBoxes.push({ y: ty, h: th });
      ctx.globalAlpha = 0.94;
      ctx.fillStyle = color;
      rrect(tx, ty, tw, th, 5);
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.fillStyle = inkOn(color);
      ctx.fillText(label, tx + 6, ty + th / 2 + 0.5);
      ctx.restore();
    };
    if (S2.smcLayers.fvg) {
      for (const f of smc.fvg.latest.slice(-7)) {
        const color = f.dir === 1 ? C.up : C.dn;
        const x0 = clamp(X(f.idx) - bw / 2, L, pr - 8);
        const yT = Y(f.top), yB = Y(f.bot);
        zone(x0, yT, pr - x0, yB - yT, color, 0.1, true);
        zoneTag(f.dir === 1 ? "Bull FVG" : "Bear FVG", yT, yB, color);
      }
    }
    if (S2.smcLayers.ob) {
      const obs = [
        ...it.obs.slice(-5).map((o) => ({ ...o, lbl: "OB" })),
        ...sw.obs.slice(-2).map((o) => ({ ...o, lbl: "SW OB" }))
      ];
      for (const o of obs) {
        const color = o.dir === 1 ? C.up : C.dn;
        const x0 = clamp(X(o.idx) - bw / 2, L, pr - 8);
        const yT = Y(o.hi), yB = Y(o.lo);
        zone(x0, yT, pr - x0, yB - yT, color, 0.16, false);
        zoneTag(`${o.dir === 1 ? "Bull" : "Bear"} ${o.lbl}`, yT, yB, color);
      }
    }
    if (alphaScale > 0.5) {
      const drawEv = (list, solid) => {
        for (const e of list) {
          if (e.x1 < i0 - 20) continue;
          const x0 = Math.max(L, X(e.x0)), x1 = Math.min(pr, X(e.x1)), y = Y(e.level);
          if (y < T || y > pB || x1 < L || x0 > pr) continue;
          ctx.strokeStyle = e.dir === 1 ? C.up : C.dn;
          ctx.fillStyle = ctx.strokeStyle;
          ctx.lineWidth = solid ? 1.5 : 1;
          ctx.setLineDash(solid ? [] : [4, 3]);
          ctx.beginPath();
          ctx.moveTo(x0, y);
          ctx.lineTo(x1, y);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.font = solid ? "700 11px Inter, sans-serif" : "600 11px Inter, sans-serif";
          ctx.textAlign = "center";
          ctx.fillText(e.kind, clamp((x0 + x1) / 2, L + 22, pr - 22), y + (e.dir === 1 ? -7 : 8));
        }
      };
      if (S2.smcLayers.it) drawEv(smc.it.events.slice(-12), false);
      if (S2.smcLayers.sw) drawEv(smc.sw.events.slice(-6), true);
      if (S2.smcLayers.eq) drawEv(smc.eq.history.slice(-6), false);
      if (S2.smcLayers.hl) {
        ctx.font = "700 11px Inter, sans-serif";
        ctx.textAlign = "right";
        if (sw.top != null) {
          ctx.strokeStyle = ctx.fillStyle = C.dn;
          ctx.beginPath();
          ctx.moveTo(Math.max(L, X(sw.topI)), Y(sw.top));
          ctx.lineTo(pr, Y(sw.top));
          ctx.stroke();
          ctx.fillText(sw.trend === -1 ? "Strong High" : "Weak High", pr - 5, Y(sw.top) - 7);
        }
        if (sw.bot != null) {
          ctx.strokeStyle = ctx.fillStyle = C.up;
          ctx.beginPath();
          ctx.moveTo(Math.max(L, X(sw.botI)), Y(sw.bot));
          ctx.lineTo(pr, Y(sw.bot));
          ctx.stroke();
          ctx.fillText(sw.trend === 1 ? "Strong Low" : "Weak Low", pr - 5, Y(sw.bot) + 8);
        }
      }
    }
    ctx.restore();
  }
  function drawCandlesticks(g) {
    if (!candles.length) return;
    const dpr = chartDpr();
    const px = (v) => Math.round(v * dpr) / dpr;
    const { W, H, L, R, T, B, pr, pB, fullB, sub } = g;
    drawWatermark(g);
    const len = candles.length, bw = S2.bw, I = indData(), smc = S2.showCenter ? smcData() : null;
    const X = (i) => pr - (len - 1 - i + V.off) * bw - bw / 2;
    const i0 = Math.max(0, Math.floor(len - 1 + V.off - (pr - L) / bw) - 1), i1 = Math.min(len - 1, Math.ceil(len - 1 + V.off) + 1);
    if (i0 < 12) more();
    let lo, hi;
    if (V.yman) {
      lo = V.yLo;
      hi = V.yHi;
    } else {
      hi = -Infinity;
      lo = Infinity;
      for (let i = i0; i <= i1; i++) {
        hi = Math.max(hi, candles[i].h);
        lo = Math.min(lo, candles[i].l);
        if (S2.boll && I.bb && I.bb.up[i] != null) {
          hi = Math.max(hi, I.bb.up[i]);
          lo = Math.min(lo, I.bb.lo[i]);
        }
      }
      if (meta.last > 0 && isFinite(meta.last)) {
        hi = Math.max(hi, meta.last);
        lo = Math.min(lo, meta.last);
      }
      const sp = hi - lo || hi * 0.01;
      hi += sp * 0.1;
      lo -= sp * 0.09;
    }
    RNG = { lo, hi };
    const Y = (p) => T + (hi - p) / (hi - lo) * (pB - T);
    const step = nice(hi - lo, Math.max(2, Math.floor((pB - T) / 52)));
    ctx.lineWidth = 1;
    ctx.strokeStyle = C.grid;
    ctx.fillStyle = C.mut;
    ctx.font = "500 11px Inter, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    const liveTickY = px(Y(clamp(+meta.last || candles[len - 1].c, lo, hi)));
    for (let p = Math.ceil(lo / step) * step, k = 0; p <= hi && k < 32; p += step, k++) {
      const y = px(Y(p)) + 0.5 / dpr;
      if (y < T || y > pB) continue;
      ctx.beginPath();
      ctx.moveTo(L, y);
      ctx.lineTo(pr, y);
      ctx.stroke();
      if (Math.abs(y - (liveTickY + 0.5 / dpr)) > 14) ctx.fillText(fp(p), pr + 5, y);
    }
    ctx.strokeStyle = C.line;
    ctx.beginPath();
    ctx.moveTo(pr + 0.5, 0);
    ctx.lineTo(pr + 0.5, fullB);
    ctx.moveTo(L, fullB + 0.5);
    ctx.lineTo(W, fullB + 0.5);
    ctx.stroke();
    const bodyW = Math.max(1, Math.round(bw * 0.72));
    ctx.save();
    ctx.beginPath();
    ctx.rect(L, T, pr - L, pB - T);
    ctx.clip();
    drawSmcOverlay(g, smc, X, Y, i0, bw, 1);
    if (S2.boll && I.bb) {
      const pts = (k) => {
        const a = [];
        for (let i = i0; i <= i1; i++) if (I.bb[k][i] != null) a.push([X(i), Y(I.bb[k][i])]);
        return a;
      };
      const u = pts("up"), l = pts("lo");
      if (u.length) {
        ctx.beginPath();
        u.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
        l.slice().reverse().forEach(([x, y]) => ctx.lineTo(x, y));
        ctx.closePath();
        ctx.fillStyle = withAlpha(C.bol, 0.086);
        ctx.fill();
      }
      for (const k of ["up", "mid", "lo"]) {
        const a = pts(k);
        ctx.beginPath();
        a.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
        ctx.strokeStyle = C.bol;
        ctx.lineWidth = k === "mid" ? 1.1 : 0.8;
        ctx.stroke();
      }
    }
    if (S2.type === "candle" || S2.type === "hollow") {
      for (let i = i0; i <= i1; i++) {
        const c = candles[i], up = c.c >= c.o, xw = px(X(i));
        const yo = px(Y(c.o)), yc = px(Y(c.c)), yh = px(Y(c.h)), yl = px(Y(c.l));
        ctx.fillStyle = ctx.strokeStyle = up ? C.up : C.dn;
        ctx.fillRect(xw, yh, Math.max(1 / dpr, 1), Math.max(1 / dpr, yl - yh));
        const top = Math.min(yo, yc), h = Math.max(1 / dpr, Math.abs(yo - yc));
        const x = Math.round(X(i));
        if (S2.type === "hollow" && up && bodyW > 2) ctx.strokeRect(x - (bodyW >> 1) + 0.5, top + 0.5, bodyW - 1, Math.max(1, h - 1));
        else ctx.fillRect(x - (bodyW >> 1), top, bodyW, h);
      }
    } else {
      ctx.beginPath();
      for (let i = i0; i <= i1; i++) i === i0 ? ctx.moveTo(X(i), Y(candles[i].c)) : ctx.lineTo(X(i), Y(candles[i].c));
      ctx.strokeStyle = C.acc;
      ctx.lineWidth = 1.8;
      ctx.stroke();
      if (S2.type === "area") {
        ctx.lineTo(X(i1), pB);
        ctx.lineTo(X(i0), pB);
        ctx.closePath();
        ctx.fillStyle = withAlpha(C.acc, 0.133);
        ctx.fill();
      }
    }
    if (S2.vwap && I.vwap) {
      ctx.beginPath();
      for (let i = i0; i <= i1; i++) i === i0 ? ctx.moveTo(X(i), Y(I.vwap[i])) : ctx.lineTo(X(i), Y(I.vwap[i]));
      ctx.strokeStyle = C.vwap;
      ctx.lineWidth = 1.3;
      ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    for (const em of S2.emas) {
      if (!em.on || !I.emaMap[em.p]) continue;
      ctx.beginPath();
      let pen = false;
      for (let i = i0; i <= i1; i++) {
        const v = I.emaMap[em.p][i];
        if (v == null) {
          pen = false;
          continue;
        }
        pen ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v));
        pen = true;
      }
      ctx.strokeStyle = dispCol(em.c);
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }
    const lc = candles[len - 1], lcol = lc.c >= lc.o ? C.up : C.dn;
    ctx.setLineDash([2, 3]);
    ctx.strokeStyle = lcol;
    ctx.beginPath();
    ctx.moveTo(L, Y(lc.c));
    ctx.lineTo(pr, Y(lc.c));
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();
    ctx.fillStyle = C.mut;
    ctx.textAlign = "center";
    const every = Math.max(1, Math.ceil(78 / bw));
    let prevTickTs = null;
    for (let i = i0; i <= i1; i++) {
      if (i % every) continue;
      const x = X(i);
      if (x < L + 22 || x > pr - 22) continue;
      const lbl = formatAxisTick(candles[i].t, prevTickTs, IV[S2.tf], S2.tzMode === "utc");
      ctx.font = /[A-Za-z]/.test(lbl) ? "600 11px Inter, sans-serif" : "500 11px Inter, sans-serif";
      ctx.fillText(lbl, x, H - B / 2);
      prevTickTs = candles[i].t;
    }
    ctx.font = "500 11px Inter, sans-serif";
    const ly = clamp(Y(lc.c), 12, pB - 12);
    ctx.fillStyle = lcol;
    rrect(pr + 2, ly - 10, R - 5, 20, 8);
    ctx.fill();
    ctx.fillStyle = inkOn(lcol);
    ctx.font = "700 11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(fp(lc.c), pr + R * 0.5, ly + 0.5);
    if (S2.vol && sub.vol) {
      const { t: vt, b: vb } = sub.vol;
      ctx.strokeStyle = C.line;
      ctx.beginPath();
      ctx.moveTo(L, vt - 3);
      ctx.lineTo(W, vt - 3);
      ctx.stroke();
      let mv = 1;
      for (let i = i0; i <= i1; i++) mv = Math.max(mv, candles[i].v);
      const Yv = (v) => vb - 2 - v / mv * Math.max(10, vb - vt - 14);
      for (let i = i0; i <= i1; i++) {
        ctx.fillStyle = withAlpha(candles[i].c >= candles[i].o ? C.up : C.dn, 0.533);
        ctx.fillRect(Math.round(X(i) - bodyW / 2), Yv(candles[i].v), bodyW, Math.max(1, vb - Yv(candles[i].v)));
      }
      ctx.fillStyle = C.mut;
      ctx.font = "600 11px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(`VOL ${fv(lc.v)}`, L + 6, vt + 8);
    }
    if (S2.macd && sub.macd) {
      const { t: mt, b: mb } = sub.macd;
      ctx.strokeStyle = C.line;
      ctx.beginPath();
      ctx.moveTo(L, mt - 3);
      ctx.lineTo(W, mt - 3);
      ctx.stroke();
      let mLo = 0, mHi = 0;
      for (let i = i0; i <= i1; i++) for (const v of [I.macd.macd[i], I.macd.signal[i], I.macd.hist[i]]) if (v != null) {
        mLo = Math.min(mLo, v);
        mHi = Math.max(mHi, v);
      }
      const pad = (mHi - mLo) * 0.14 || 1e-6;
      mLo -= pad;
      mHi += pad;
      const Ym = (v) => mt + 12 + (mHi - v) / (mHi - mLo) * Math.max(10, mb - mt - 16), y0 = Ym(0);
      for (let i = i0; i <= i1; i++) {
        const h = I.macd.hist[i];
        if (h == null) continue;
        ctx.fillStyle = withAlpha(h >= 0 ? C.up : C.dn, 0.667);
        const yh = Ym(h);
        ctx.fillRect(Math.round(X(i) - bodyW / 2), Math.min(yh, y0), bodyW, Math.max(1, Math.abs(yh - y0)));
      }
      const drawL = (arr, col) => {
        ctx.beginPath();
        let p = false;
        for (let i = i0; i <= i1; i++) {
          if (arr[i] == null) {
            p = false;
            continue;
          }
          p ? ctx.lineTo(X(i), Ym(arr[i])) : ctx.moveTo(X(i), Ym(arr[i]));
          p = true;
        }
        ctx.strokeStyle = col;
        ctx.lineWidth = 1.2;
        ctx.stroke();
      };
      drawL(I.macd.signal, C.msig);
      drawL(I.macd.macd, C.macd);
      ctx.fillStyle = C.mut;
      ctx.font = "600 11px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(`MACD(${S2.macdCfg.join(",")})`, L + 6, mt + 8);
    }
    if (S2.rsi && sub.rsi) {
      const { t: rt, b: rb } = sub.rsi, Yr = (v) => rt + 10 + (100 - v) / 100 * Math.max(10, rb - rt - 14);
      ctx.strokeStyle = C.line;
      ctx.beginPath();
      ctx.moveTo(L, rt - 3);
      ctx.lineTo(W, rt - 3);
      ctx.stroke();
      ctx.beginPath();
      let p = false;
      for (let i = i0; i <= i1; i++) {
        if (I.rsi[i] == null) {
          p = false;
          continue;
        }
        p ? ctx.lineTo(X(i), Yr(I.rsi[i])) : ctx.moveTo(X(i), Yr(I.rsi[i]));
        p = true;
      }
      ctx.strokeStyle = C.pur;
      ctx.lineWidth = 1.3;
      ctx.stroke();
      ctx.fillStyle = C.mut;
      ctx.font = "600 11px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(`RSI(14) ${I.rsi[len - 1] != null ? intlNum(I.rsi[len - 1], 1) : "-"}`, L + 6, rt + 8);
    }
    const chg = lc.o > 0 ? (lc.c - lc.o) / lc.o * 100 : 0;
    const livePx = +meta.last || lc.c;
    const pxChg = lc.o > 0 ? (livePx - lc.o) / lc.o * 100 : chg;
    const figArrow = (v) => v > 0 ? "▲" : v < 0 ? "▼" : "•";
    const fmtFig = (v) => {
      if (v == null || !isFinite(v)) return "--";
      const a = Math.abs(v), d = a >= 100 ? 1 : a >= 1 ? 2 : a >= 0.01 ? 3 : a >= 1e-4 ? 5 : 8;
      return (v > 0 ? "+" : "") + intlNum(v, d);
    };
    const rsiNow = I.rsi && I.rsi[len - 1] != null ? I.rsi[len - 1] : null;
    const rsiPrev = I.rsi && len > 1 && I.rsi[len - 2] != null ? I.rsi[len - 2] : null;
    const rsiDir = rsiNow != null && rsiPrev != null ? rsiNow - rsiPrev : 0;
    const volNow = lc.v || 0;
    const volPrev = len > 1 ? candles[len - 2].v || 0 : volNow;
    const volDir = volNow - volPrev;
    const rvol = I.rvol && len ? I.rvol[len - 1] : null;
    const histNow = I.macd && I.macd.hist ? I.macd.hist[len - 1] : null;
    const histPrev = I.macd && I.macd.hist && len > 1 ? I.macd.hist[len - 2] : null;
    const macdLineNow = I.macd && I.macd.macd ? I.macd.macd[len - 1] : null;
    const macdSigNow = I.macd && I.macd.signal ? I.macd.signal[len - 1] : null;
    const macdDir = histNow != null && histPrev != null ? histNow - histPrev : 0;
    const figs = `<span class="ind-fig" title="Live price vs candle open"><span class="fig-k">PX</span> <b>${fp(livePx)}</b> <b class="${pxChg >= 0 ? "up" : "dn"}">${figArrow(pxChg)} ${intlNum(Math.abs(pxChg), 2)}%</b></span><span class="ind-fig" title="RSI(14) ${rsiDir >= 0 ? "rising" : "falling"} vs previous bar"><span class="fig-k">RSI</span> <b>${rsiNow != null ? intlNum(rsiNow, 1) : "--"}</b> <b class="${rsiDir >= 0 ? "up" : "dn"}">${figArrow(rsiDir)}</b></span><span class="ind-fig" title="Bar volume vs previous bar${rvol != null ? " · " + intlNum(rvol, 2) + "x 20-bar average" : ""}"><span class="fig-k">VOL</span> <b>${fv(volNow)}</b> <b class="${volDir >= 0 ? "up" : "dn"}">${figArrow(volDir)}</b>${rvol != null ? `<span class="fig-k">×${intlNum(rvol, 1)}</span>` : ""}</span><span class="ind-fig" title="MACD histogram ${fmtFig(histNow)} · line ${fmtFig(macdLineNow)} · signal ${fmtFig(macdSigNow)}"><span class="fig-k">MACD</span> <b>${fmtFig(histNow)}</b> <b class="${macdDir >= 0 ? "up" : "dn"}">${figArrow(macdDir)}</b></span>`;
    const lg = `<span>O <b>${fp(lc.o)}</b> H <b>${fp(lc.h)}</b> L <b>${fp(lc.l)}</b> C <b>${fp(lc.c)}</b> <b class="${chg >= 0 ? "up" : "dn"}">${(chg >= 0 ? "+" : "") + intlNum(chg, 2)}%</b></span>` + figs;
    if (!isInteracting() && lg !== lastLg) {
      const el = $("#lg");
      if (el) el.innerHTML = lg;
      lastLg = lg;
    }
  }
  function fpCenterX(i, g) {
    const rightX = g.pr - (S2.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
    return rightX - (fpBars.length - 1 - i + V.fpOff) * S2.fpBarW - S2.fpBarW * 0.5;
  }
  function drawFootprint(g) {
    if (!fpBars.length) return;
    const dpr = chartDpr();
    const px = (v) => Math.round(v * dpr) / dpr;
    const { W, H, L, R, T, pr, pB, statsTop, cvdTop, vm } = g;
    const n = fpBars.length, barW = S2.fpBarW, sp = stepPrice(), sd = stepDec();
    let animMore = false;
    const now = performance.now();
    const lastBar = fpBars[n - 1];
    if (lastBar && lastBar.t !== V.fpLastBarT) {
      const hadLast = V.fpLastBarT;
      V.fpLastBarT = lastBar.t;
      if (hadLast) {
        V.fpOff = clamp(V.fpOff - 1, -3, Math.max(10, n));
        V.fpLo = null;
        V.fpHi = null;
        V.fpRangeAt = 0;
        if (!V.fpFollow && V.fpUserAt && Date.now() - V.fpUserAt > 6e3) {
          V.fpFollow = true;
          V.fpUserAt = 0;
        }
      }
    }
    if (V.fpFollow) {
      const targetOff = vm.defaultOff;
      const d = targetOff - V.fpOff;
      if (Math.abs(d) > 2e-3) {
        V.fpOff += d * 0.18;
        animMore = true;
      } else V.fpOff = targetOff;
    }
    syncFpLiveUI();
    const X = (i) => fpCenterX(i, g);
    const vis = [];
    for (let i = 0; i < n; i++) {
      const cx = X(i);
      if (cx + barW * 0.6 < L || cx - barW * 0.6 > pr) continue;
      vis.push(i);
    }
    let lo, hi;
    if (V.yman) {
      lo = V.yLo;
      hi = V.yHi;
      V.fpLo = null;
      V.fpHi = null;
      V.fpRangeAt = 0;
    } else {
      const liveVis = vis.length && vis[vis.length - 1] === n - 1;
      lo = Infinity;
      hi = -Infinity;
      for (const i of vis) {
        const b = fpBars[i];
        if (b.l > 0 && b.l < lo) lo = b.l;
        if (b.h > hi) hi = b.h;
      }
      if (!isFinite(lo) || !isFinite(hi)) {
        lo = fpBars[n - 1].l;
        hi = fpBars[n - 1].h;
      }
      if (liveVis && meta.last > 0 && isFinite(meta.last)) {
        lo = Math.min(lo, meta.last);
        hi = Math.max(hi, meta.last);
      }
      if (hi - lo < sp * 10) {
        const m = (hi + lo) * 0.5;
        lo = m - sp * 5;
        hi = m + sp * 5;
      }
      const pad = (hi - lo) * 0.14;
      lo -= pad;
      hi += pad;
      if (V.fpLo == null || V.fpHi == null) {
        V.fpLo = lo;
        V.fpHi = hi;
        V.fpRangeAt = now;
      } else {
        const dt = Math.max(16, Math.min(400, now - (V.fpRangeAt || now - 16)));
        V.fpRangeAt = now;
        const k = 1 - Math.exp(-dt / 110);
        const curSpan = Math.max(1e-12, V.fpHi - V.fpLo);
        const bigMove = Math.abs((lo + hi) / 2 - (V.fpLo + V.fpHi) / 2) > curSpan * 0.9 || Math.abs(hi - lo - curSpan) > curSpan * 1.2;
        const kk = bigMove ? Math.max(k, 0.55) : k;
        V.fpLo += (lo - V.fpLo) * kk;
        V.fpHi += (hi - V.fpHi) * kk;
        const tol = Math.max(sp * 0.15, (hi - lo) * 2e-3);
        if (Math.abs(lo - V.fpLo) > tol || Math.abs(hi - V.fpHi) > tol) animMore = true;
        lo = V.fpLo;
        hi = V.fpHi;
      }
    }
    RNG = { lo, hi };
    const Y = (p) => T + (1 - (p - lo) / (hi - lo || 1)) * (pB - T);
    drawWatermark(g);
    let flowDivider = null;
    if (n > 1) {
      let firstFp = -1;
      for (let i = 0; i < n; i++) {
        const fb = fpBars[i];
        if (fb.fp && fb.levels && fb.levels.size) {
          firstFp = i;
          break;
        }
      }
      const hasHistory = firstFp > 0 && fpBars.slice(0, firstFp).some((fb) => !fb.fp || !fb.levels || !fb.levels.size);
      if (hasHistory) {
        const xDiv = Math.round(X(firstFp) - barW * 0.5) + 0.5;
        if (xDiv > L + 6 && xDiv < pr - 6) {
          const td = new Date(fpBars[firstFp].t), utc = S2.tzMode === "utc";
          const hhmm = `${pad2(utc ? td.getUTCHours() : td.getHours())}:${pad2(utc ? td.getUTCMinutes() : td.getMinutes())}`;
          ctx.save();
          ctx.strokeStyle = C.line;
          ctx.lineWidth = 1;
          ctx.setLineDash([4, 4]);
          ctx.beginPath();
          ctx.moveTo(xDiv, T);
          ctx.lineTo(xDiv, pB);
          ctx.stroke();
          ctx.setLineDash([]);
          ctx.globalAlpha = 1;
          ctx.font = "700 11px Inter, sans-serif";
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          const vtxt = `Order flow from ${hhmm}`;
          const tw = ctx.measureText(vtxt).width;
          ctx.translate(xDiv + 8, T + 4);
          ctx.rotate(Math.PI / 2);
          ctx.fillStyle = C.hud;
          ctx.fillRect(-4, -9, tw + 8, 18);
          ctx.fillStyle = C.mut;
          ctx.fillText(vtxt, 0, 0);
          ctx.restore();
          flowDivider = { left: xDiv - 2, right: xDiv + 18, top: T, bottom: T + tw + 10 };
        }
      }
    }
    const yTicks = [];
    const st = nice(hi - lo, Math.max(4, Math.floor((pB - T) / 48)));
    for (let p = Math.ceil(lo / st) * st, k = 0; p <= hi && k < 30; p += st, k++) yTicks.push(p);
    ctx.strokeStyle = C.grid;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const p of yTicks) {
      const y = px(Y(p)) + 0.5 / dpr;
      if (y >= T && y <= pB) {
        ctx.moveTo(L, y);
        ctx.lineTo(pr, y);
      }
    }
    ctx.stroke();
    ctx.save();
    ctx.beginPath();
    ctx.rect(L, T, pr - L, pB - T);
    ctx.clip();
    const rowH = Math.abs(Y(0) - Y(sp));
    const showFull = barW >= 80 && rowH >= 11;
    const showCompact = barW >= 42 && rowH >= 9.5;
    const fontSz = Math.max(8, Math.min(11, Math.floor(rowH * 0.7), Math.floor(barW / 9.2)));
    const vpMap = /* @__PURE__ */ new Map();
    let maxVp = 0;
    for (const i of vis) {
      const b = fpBars[i];
      if (S2.fpLayers.vp && vm.vpW > 0 && b.fp) {
        for (const [ti, pair] of b.levels.entries()) {
          const ri = Math.floor(ti / fpStepMult) * fpStepMult;
          const v = (vpMap.get(ri) || 0) + FP.lotsToNum(pair[0] + pair[1], Number.isFinite(b.ld) ? b.ld : meta.lotDecimals);
          vpMap.set(ri, v);
          if (v > maxVp) maxVp = v;
        }
      }
    }
    if (S2.fpLayers.smcUnderlay && candles.length) {
      drawSmcOverlay(g, smcData(), (i) => pr - (candles.length - 1 - i + V.fpOff) * barW - barW * 0.5, Y, 0, barW, 0.28);
    }
    if (S2.fpLayers.zones || S2.fpLayers.ua) {
      const edgeR = pr - (S2.fpLayers.vp && vm.vpW > 0 ? vm.vpW + 4 : 0);
      for (const i of vis) {
        const b = fpBars[i];
        if (!b.fp) continue;
        const an = analyzeBar(b, i < n - 1), sx = X(i) + barW * 0.43;
        if (S2.fpLayers.zones) {
          for (const z of an.stacked) {
            let ex = edgeR;
            for (let j = i + 1; j < n; j++) if (fpBars[j].l <= z.hiP && fpBars[j].h >= z.loP) {
              ex = X(j);
              break;
            }
            if (ex > sx) {
              const yt = Y(z.hiP), yb = Y(z.loP);
              ctx.fillStyle = z.side === "buy" ? C.zoneBuy : C.zoneSell;
              rrect(sx, yt, ex - sx, Math.max(2, yb - yt), 2);
              ctx.fill();
              ctx.fillStyle = z.side === "buy" ? C.up : C.dn;
              ctx.fillRect(sx, yt + 1, 2, Math.max(1, yb - yt - 2));
            }
          }
        }
        if (S2.fpLayers.ua) {
          ctx.save();
          ctx.strokeStyle = C.pink;
          ctx.globalAlpha = 0.5;
          ctx.setLineDash([4, 4]);
          for (const u of [an.uaHigh, an.uaLow]) {
            if (u === null) continue;
            let ex = edgeR;
            for (let j = i + 1; j < n; j++) if (fpBars[j].h >= u && fpBars[j].l <= u) {
              ex = X(j);
              break;
            }
            if (ex > sx) {
              ctx.beginPath();
              ctx.moveTo(sx, Math.round(Y(u)) + 0.5);
              ctx.lineTo(ex, Math.round(Y(u)) + 0.5);
              ctx.stroke();
            }
          }
          ctx.restore();
        }
      }
    }
    ctx.textBaseline = "middle";
    const [br, bg, bb] = C.buyRGB, [sr, sg, sb] = C.sellRGB;
    for (const i of vis) {
      const b = fpBars[i], cx = X(i), isUp = b.c >= b.o;
      const hiY = Y(b.h), loY = Y(b.l), bt = Y(Math.max(b.o, b.c)), bbY = Y(Math.min(b.o, b.c));
      const colW = Math.max(4, barW - 7), colL = cx - colW * 0.5;
      ctx.strokeStyle = C.grid;
      ctx.beginPath();
      ctx.moveTo(Math.round(cx + barW * 0.5) + 0.5, T);
      ctx.lineTo(Math.round(cx + barW * 0.5) + 0.5, pB);
      ctx.stroke();
      if (!b.fp || !b.levels.size) {
        const cw = Math.max(3, Math.min(colW * 0.42, 16));
        ctx.strokeStyle = isUp ? C.up : C.dn;
        ctx.globalAlpha = 0.5;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(Math.round(cx) + 0.5, Math.round(hiY));
        ctx.lineTo(Math.round(cx) + 0.5, Math.round(loY));
        ctx.stroke();
        ctx.fillStyle = isUp ? C.up : C.dn;
        ctx.globalAlpha = 0.34;
        ctx.fillRect(Math.round(cx - cw * 0.5), Math.round(bt), Math.max(1, Math.round(cw)), Math.max(2, Math.round(bbY - bt)));
        ctx.globalAlpha = 1;
        continue;
      }
      const an = analyzeBar(b, i < n - 1);
      const spineW = showFull ? 4 : 3, spineX = colL - 2;
      ctx.fillStyle = isUp ? C.up : C.dn;
      ctx.globalAlpha = 0.78;
      ctx.fillRect(spineX + spineW * 0.5 - 0.75, hiY, 1.5, Math.max(1, loY - hiY));
      rrect(spineX, bt, spineW, Math.max(2, bbY - bt), 1.5);
      ctx.fill();
      ctx.globalAlpha = 1;
      const boxL = showFull ? colL + 4 : colL;
      const liqAgg = /* @__PURE__ */ new Map();
      if (S2.fpLayers.liqs && b.liqs && b.liqs.length) {
        for (const lq of b.liqs) {
          if (!(lq.p > 0) || !(lq.n > 0)) continue;
          const ri = Math.floor(Math.round(lq.p / meta.tickSpec.rawNum) / fpStepMult) * fpStepMult;
          let a = liqAgg.get(ri);
          if (!a) {
            a = { ri, n: 0, usd: 0, sell: 0, buy: 0 };
            liqAgg.set(ri, a);
          }
          a.n++;
          a.usd += +lq.n || 0;
          if (lq.s === "SELL") a.sell++;
          else a.buy++;
        }
      }
      const gutterW = S2.fpLayers.liqs && liqAgg.size && barW >= 62 ? 7 : 0;
      const boxW = (showFull ? colW - 4 : colW) - gutterW;
      const midX = boxL + boxW * 0.5;
      for (const r of an.rows) {
        const yB = Y(r.price), yT = Y(r.price + sp), cellH = Math.max(1, yB - yT);
        if (yB < T - 4 || yT > pB + 4) continue;
        const cy = (yT + yB) * 0.5;
        const dim = S2.fpLayers.vaShade && !r.inVA && !r.isPOC ? 0.42 : 1;
        const vr = an.maxRowVol > 0 ? r.tot / an.maxRowVol : 0;
        const dr = an.maxDeltaAbs > 0 ? Math.abs(r.delta) / an.maxDeltaAbs : 0;
        if (S2.fpMode === "ba") {
          const shareB = an.maxRowVol > 0 ? r.bid / an.maxRowVol : 0;
          const shareA = an.maxRowVol > 0 ? r.ask / an.maxRowVol : 0;
          const bA = Math.min(1, 0.07 + shareB * 0.35) * dim;
          const aA = Math.min(1, 0.07 + shareA * 0.35) * dim;
          ctx.fillStyle = `rgba(${sr},${sg},${sb},${bA.toFixed(3)})`;
          ctx.fillRect(boxL, yT + 0.5, boxW * 0.5 - 0.5, Math.max(1, cellH - 1));
          ctx.fillStyle = `rgba(${br},${bg},${bb},${aA.toFixed(3)})`;
          ctx.fillRect(midX + 0.5, yT + 0.5, boxW * 0.5 - 0.5, Math.max(1, cellH - 1));
        } else if (S2.fpMode === "bah") {
          const alpha = (0.07 + vr * 0.35) * dim, hb2 = boxW * 0.5 - 1;
          const bw = an.maxRowVol > 0 ? r.bid / an.maxRowVol * hb2 : 0;
          const aw = an.maxRowVol > 0 ? r.ask / an.maxRowVol * hb2 : 0;
          ctx.fillStyle = `rgba(${sr},${sg},${sb},0.07)`;
          ctx.fillRect(boxL, yT + 0.5, hb2, Math.max(1, cellH - 1));
          ctx.fillStyle = `rgba(${br},${bg},${bb},0.07)`;
          ctx.fillRect(midX + 0.5, yT + 0.5, hb2, Math.max(1, cellH - 1));
          if (bw > 0.5) {
            ctx.fillStyle = `rgba(${sr},${sg},${sb},${alpha.toFixed(3)})`;
            ctx.fillRect(midX - 0.5 - bw, yT + 1, bw, Math.max(1, cellH - 2));
          }
          if (aw > 0.5) {
            ctx.fillStyle = `rgba(${br},${bg},${bb},${alpha.toFixed(3)})`;
            ctx.fillRect(midX + 0.5, yT + 1, aw, Math.max(1, cellH - 2));
          }
        } else if (S2.fpMode === "delta") {
          const [rr, rg, rb] = r.delta >= 0 ? C.buyRGB : C.sellRGB;
          ctx.fillStyle = withAlpha(r.delta >= 0 ? C.up : C.dn, (0.1 + dr * 0.32) * dim);
          ctx.fillRect(boxL, yT + 0.5, boxW, Math.max(1, cellH - 1));
        } else {
          const [rr, rg, rb] = r.delta >= 0 ? C.buyRGB : C.sellRGB;
          ctx.fillStyle = withAlpha(r.delta >= 0 ? C.up : C.dn, (0.1 + vr * 0.32) * dim);
          ctx.fillRect(boxL, yT + 0.5, vr * boxW, Math.max(1, cellH - 1));
        }
        if (S2.fpLayers.poc && r.isPOC) {
          ctx.fillStyle = C.pocFill;
          ctx.fillRect(boxL, yT + 0.5, boxW, Math.max(1, cellH - 1));
          ctx.strokeStyle = C.gold;
          ctx.lineWidth = 1.4;
          rrect(boxL + 0.5, yT + 0.5, boxW - 1, Math.max(1, cellH - 1), 2);
          ctx.stroke();
        }
        if ((showFull || showCompact) && cellH >= 9.2) {
          const sImb = S2.fpLayers.imb && r.sellImb;
          const bImb = S2.fpLayers.imb && r.buyImb;
          if (sImb) {
            ctx.fillStyle = C.dn;
            ctx.fillRect(boxL, yT + 0.5, 2 / dpr, Math.max(1, cellH - 1));
          }
          if (bImb) {
            ctx.fillStyle = C.up;
            ctx.fillRect(boxL + boxW - 2 / dpr, yT + 0.5, 2 / dpr, Math.max(1, cellH - 1));
          }
          if ((S2.fpMode === "ba" || S2.fpMode === "bah") && (showFull || barW >= 58)) {
            ctx.textAlign = "right";
            ctx.fillStyle = sImb ? C.sellImb : C.sellText;
            ctx.font = `${sImb || r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
            ctx.fillText(fv(r.bid), midX - 3, cy + 0.5);
            ctx.textAlign = "left";
            ctx.fillStyle = bImb ? C.buyImb : C.buyText;
            ctx.font = `${bImb || r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
            ctx.fillText(fv(r.ask), midX + 3, cy + 0.5);
          } else if (S2.fpMode === "vol") {
            ctx.textAlign = "center";
            ctx.fillStyle = dim < 1 ? C.fg : C.fgHi;
            ctx.font = `${r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
            ctx.fillText(fv(r.tot), midX, cy + 0.5);
          } else {
            ctx.textAlign = "center";
            ctx.fillStyle = dim < 1 ? C.fg : C.sellText;
            ctx.font = `${r.isPOC ? 700 : 600} ${fontSz}px Inter, ui-monospace, monospace`;
            ctx.fillText((r.delta >= 0 ? "+" : "") + fv(r.delta), midX, cy + 0.5);
          }
        }
      }
      if (b.pt) {
        const since = +(b.ptSince || b.t) || b.t;
        const sd0 = new Date(since), su = S2.tzMode === "utc";
        const hhmm = `${pad2(su ? sd0.getUTCHours() : sd0.getHours())}:${pad2(su ? sd0.getUTCMinutes() : sd0.getMinutes())}`;
        const plbl = `● Order flow since ${hhmm}`;
        if (barW >= 24 || b.pt) {
          ctx.font = "700 11px Inter, sans-serif";
          const pw = ctx.measureText(plbl).width + 10;
          let px0 = clamp(cx - pw / 2, L + 2, Math.max(L + 2, pr - pw - 2));
          let py0 = Math.max(T + 4, Math.min(pB - 20, hiY - 22));
          if (flowDivider && px0 < flowDivider.right && px0 + pw > flowDivider.left && py0 < flowDivider.bottom && py0 + 17 > flowDivider.top) {
            const rx = flowDivider.right + 4, lx = flowDivider.left - pw - 4;
            if (rx + pw <= pr - 2) px0 = rx;
            else if (lx >= L + 2) px0 = lx;
            else py0 = Math.min(pB - 20, flowDivider.bottom + 4);
          }
          ctx.fillStyle = C.hud;
          rrect(px0, py0, pw, 17, 5);
          ctx.fill();
          ctx.fillStyle = C.gold;
          ctx.textAlign = "left";
          ctx.textBaseline = "middle";
          ctx.fillText(plbl, px0 + 5, py0 + 9);
        }
      }
      if (!b.pt && S2.fpLayers.badges && barW >= 36) {
        ctx.font = "700 11px Inter, sans-serif";
        ctx.textAlign = "center";
        if (an.div === "bear") {
          ctx.fillStyle = C.dn;
          ctx.fillText("DIV▼", cx, Math.max(T + 9, hiY - 9));
        } else if (an.div === "bull") {
          ctx.fillStyle = C.up;
          ctx.fillText("DIV▲", cx, Math.min(pB - 8, loY + 10));
        }
        if (an.abs === "sell") {
          ctx.fillStyle = C.gold;
          ctx.fillText("ABS", cx, Math.max(T + 9, hiY - (an.div === "bear" ? 19 : 9)));
        } else if (an.abs === "buy") {
          ctx.fillStyle = C.gold;
          ctx.fillText("ABS", cx, Math.min(pB - 8, loY + (an.div === "bull" ? 20 : 10)));
        }
      }
      if (gutterW) {
        const gx = boxL + boxW + gutterW * 0.5;
        for (const a of liqAgg.values()) {
          const y = Y(FP.tickIdxToPrice(a.ri, meta.tickSpec) + sp * 0.5);
          if (y < T - 4 || y > pB + 4) continue;
          const col = a.sell >= a.buy ? C.acc : C.cyan;
          const rad = Math.min(4.5, 2.5 + Math.log2(a.n + 1) * 0.8);
          ctx.save();
          ctx.translate(gx, y);
          ctx.rotate(Math.PI / 4);
          ctx.fillStyle = col;
          ctx.globalAlpha = Math.min(1, 0.55 + a.n * 0.12);
          ctx.fillRect(-rad, -rad, rad * 2, rad * 2);
          ctx.globalAlpha = 1;
          ctx.strokeStyle = C.bg;
          ctx.lineWidth = 0.8;
          ctx.strokeRect(-rad, -rad, rad * 2, rad * 2);
          ctx.restore();
        }
      }
    }
    if (S2.fpLayers.vp && vm.vpW > 0 && vpMap.size > 0 && maxVp > 0) {
      const vpR = pr - 2, vpMaxW = vm.vpW - 8;
      let vpocR = null, vpocV = 0, vpTot = 0;
      const entries = [];
      for (const [ri, v] of vpMap.entries()) {
        vpTot += v;
        if (v > vpocV) {
          vpocV = v;
          vpocR = ri;
        }
        entries.push({ ri, v });
      }
      entries.sort((a, b) => a.ri - b.ri);
      const vi = entries.findIndex((e) => e.ri === vpocR), vaSet = /* @__PURE__ */ new Set();
      if (vi >= 0) {
        vaSet.add(entries[vi].ri);
        let acc = entries[vi].v, vLo = vi, vHi = vi, targ = vpTot * (S2.fpVaPct / 100);
        while (acc < targ && (vLo > 0 || vHi < entries.length - 1)) {
          const uv = vHi + 1 < entries.length ? entries[vHi + 1].v : -1;
          const dv = vLo - 1 >= 0 ? entries[vLo - 1].v : -1;
          if (uv >= dv) {
            vHi++;
            vaSet.add(entries[vHi].ri);
            acc += entries[vHi].v;
          } else {
            vLo--;
            vaSet.add(entries[vLo].ri);
            acc += entries[vLo].v;
          }
        }
        ctx.save();
        ctx.setLineDash([2, 4]);
        ctx.strokeStyle = C.cyan;
        ctx.globalAlpha = 0.42;
        const yh = Y(FP.tickIdxToPrice(entries[vHi].ri + fpStepMult, meta.tickSpec));
        const yl = Y(FP.tickIdxToPrice(entries[vLo].ri, meta.tickSpec));
        ctx.beginPath();
        ctx.moveTo(L, yh);
        ctx.lineTo(pr, yh);
        ctx.moveTo(L, yl);
        ctx.lineTo(pr, yl);
        ctx.stroke();
        ctx.restore();
      }
      for (const e of entries) {
        const p = FP.tickIdxToPrice(e.ri, meta.tickSpec);
        const yB = Y(p), yT = Y(p + sp), w = e.v / maxVp * vpMaxW;
        ctx.fillStyle = e.ri === vpocR ? C.gold : vaSet.has(e.ri) ? C.vpVa : C.vpFill;
        ctx.globalAlpha = e.ri === vpocR ? 0.65 : 1;
        rrect(vpR - w, yT + 0.5, w, Math.max(1, yB - yT - 1), 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (vpocR !== null) {
        const py = Math.round(Y(FP.tickIdxToPrice(vpocR, meta.tickSpec) + sp * 0.5)) + 0.5;
        ctx.save();
        ctx.setLineDash([5, 4]);
        ctx.strokeStyle = C.gold;
        ctx.globalAlpha = 0.5;
        ctx.beginPath();
        ctx.moveTo(L, py);
        ctx.lineTo(pr, py);
        ctx.stroke();
        ctx.restore();
      }
    }
    const lastB = fpBars[n - 1], lPrice = meta.last || lastB.c;
    if (lPrice > 0) {
      const ly = Math.round(Y(lPrice)) + 0.5;
      if (ly >= T && ly <= pB) {
        ctx.save();
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = lastB.c >= lastB.o ? C.up : C.dn;
        ctx.beginPath();
        ctx.moveTo(L, ly);
        ctx.lineTo(pr, ly);
        ctx.stroke();
        ctx.restore();
      }
    }
    if (hx !== null && hy !== null && hx < pr && hy < pB) {
      ctx.save();
      ctx.strokeStyle = C.mut;
      ctx.globalAlpha = 0.5;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(L, Math.round(hy) + 0.5);
      ctx.lineTo(pr, Math.round(hy) + 0.5);
      ctx.moveTo(Math.round(hx) + 0.5, T);
      ctx.lineTo(Math.round(hx) + 0.5, H);
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
    ctx.strokeStyle = C.line;
    ctx.beginPath();
    ctx.moveTo(pr + 0.5, 0);
    ctx.lineTo(pr + 0.5, H);
    ctx.stroke();
    ctx.font = "500 11px Inter, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillStyle = C.mut;
    const axisDec = Math.max(meta.pricePrec, sd);
    const liveAxisY = lPrice > 0 ? clamp(Y(lPrice), T + 10, pB - 10) : -1e9;
    for (const p of yTicks) {
      const y = Y(p);
      if (y < T + 4 || y > pB - 8) continue;
      if (Math.abs(y - liveAxisY) <= 14) continue;
      ctx.fillText(fp(p, axisDec), pr + 5, y);
    }
    if (lPrice > 0) {
      const ly = clamp(Y(lPrice), T + 10, pB - 10), col = lastB.c >= lastB.o ? C.up : C.dn;
      ctx.save();
      ctx.fillStyle = col;
      if (!C.isLight && window.innerWidth > 680 && !isInteracting()) {
        ctx.shadowColor = col;
        ctx.shadowBlur = 7;
      }
      rrect(pr + 2, ly - 10, R - 5, 20, 8);
      ctx.fill();
      ctx.restore();
      ctx.fillStyle = inkOn(col);
      ctx.font = "700 11px Inter, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(fp(lPrice), pr + (R - 1) * 0.5, ly + 0.5);
    }
    if (hx !== null && hy !== null && hy >= T && hy < pB) {
      const hp = lo + (1 - (hy - T) / (pB - T)) * (hi - lo);
      const cy = clamp(hy, T + 9, pB - 9);
      ctx.fillStyle = C.tag;
      rrect(pr + 2, cy - 8.5, R - 5, 17, 6);
      ctx.fill();
      ctx.fillStyle = C.tagFg;
      ctx.font = "600 11px Inter, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(fp(hp), pr + (R - 1) * 0.5, cy + 0.5);
    }
    ctx.strokeStyle = C.line;
    ctx.beginPath();
    ctx.moveTo(L, statsTop + 0.5);
    ctx.lineTo(W, statsTop + 0.5);
    ctx.stroke();
    const labels = vm.statsLabels, sRowH = vm.statsH / labels.length;
    let maxD = 1e-9;
    for (const i of vis) {
      const dv = fpBars[i].d;
      if (dv != null && isFinite(dv)) maxD = Math.max(maxD, Math.abs(dv));
    }
    ctx.save();
    ctx.beginPath();
    ctx.rect(L, statsTop, pr - L, vm.statsH);
    ctx.clip();
    ctx.strokeStyle = C.grid;
    ctx.beginPath();
    for (let r = 1; r < labels.length; r++) {
      const ry = statsTop + r * sRowH;
      ctx.moveTo(L, ry + 0.5);
      ctx.lineTo(pr, ry + 0.5);
    }
    ctx.stroke();
    ctx.font = "600 11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (const i of vis) {
      const b = fpBars[i], cx = X(i);
      if (cx < L + 10 || cx > pr - 10) continue;
      if (barW < 34) {
        if (i % Math.ceil(60 / barW) === 0) {
          ctx.fillStyle = C.mut;
          ctx.fillText(formatAxisTick(b.t, i > 0 ? fpBars[i - 1].t : null, IV[S2.tf], S2.tzMode === "utc"), cx, statsTop + (labels.length - 0.5) * sRowH);
        }
        continue;
      }
      const dIdx = labels.indexOf("Δ");
      const dVal = b.d != null && isFinite(b.d) ? b.d : null;
      if (dIdx >= 0 && dVal != null) {
        const dRat = Math.min(1, Math.abs(dVal) / maxD);
        const [rr, rg, rb] = dVal >= 0 ? C.buyRGB : C.sellRGB;
        ctx.fillStyle = `rgba(${rr},${rg},${rb},${(0.1 + dRat * 0.34).toFixed(2)})`;
        rrect(cx - barW * 0.5 + 2, statsTop + dIdx * sRowH + 1.5, barW - 4, sRowH - 3, 3);
        ctx.fill();
      }
      const dPct = dVal != null && b.v > 0 ? dVal / b.v * 100 : null;
      const liqTot = (b.liqL || 0) + (b.liqS || 0);
      labels.forEach((lbl, ri) => {
        const cy = statsTop + (ri + 0.5) * sRowH;
        if (lbl === "Vol") {
          ctx.fillStyle = C.fgHi;
          ctx.fillText(fv(b.v), cx, cy);
        } else if (lbl === "Δ") {
          ctx.fillStyle = dVal == null ? C.mut : dVal >= 0 ? C.buyText : C.sellText;
          ctx.fillText(dVal == null ? "—" : (dVal >= 0 ? "+" : "") + fv(dVal), cx, cy);
        } else if (lbl === "Δ%") {
          ctx.fillStyle = dPct == null ? C.mut : dPct >= 0 ? C.up : C.dn;
          ctx.fillText(dPct == null ? "—" : (dPct >= 0 ? "+" : "") + intlNum(dPct, 1) + "%", cx, cy);
        } else if (lbl === "MaxΔ") {
          ctx.fillStyle = b.maxD == null ? C.mut : C.up;
          ctx.fillText(b.maxD == null ? "—" : b.maxD > 0 ? "+" + fv(b.maxD) : "0", cx, cy);
        } else if (lbl === "MinΔ") {
          ctx.fillStyle = b.minD == null ? C.mut : C.dn;
          ctx.fillText(b.minD == null ? "—" : b.minD < 0 ? fv(b.minD) : "0", cx, cy);
        } else if (lbl === "Liq") {
          ctx.fillStyle = liqTot > 0 ? C.gold : C.mut;
          ctx.fillText(liqTot > 0 ? fv(liqTot) : "—", cx, cy);
        } else if (lbl === "Time") {
          ctx.fillStyle = C.mut;
          ctx.fillText(formatAxisTick(b.t, i > 0 ? fpBars[i - 1].t : null, IV[S2.tf], S2.tzMode === "utc"), cx, cy);
        }
      });
    }
    ctx.restore();
    ctx.fillStyle = C.mut;
    ctx.font = "600 11px Inter, sans-serif";
    ctx.textAlign = "left";
    labels.forEach((lbl, ri) => ctx.fillText(lbl === "Liq" ? `Liq (${baseAsset()})` : lbl, pr + 6, statsTop + (ri + 0.5) * sRowH));
    ctx.strokeStyle = C.line;
    ctx.beginPath();
    ctx.moveTo(L, cvdTop + 0.5);
    ctx.lineTo(W, cvdTop + 0.5);
    ctx.stroke();
    if (vis.length) {
      let cLo = Infinity, cHi = -Infinity;
      for (const i of vis) {
        cLo = Math.min(cLo, fpBars[i].cvdOpen, fpBars[i].cvdClose);
        cHi = Math.max(cHi, fpBars[i].cvdOpen, fpBars[i].cvdClose);
      }
      if (cHi - cLo < 1e-6) {
        cHi += 1;
        cLo -= 1;
      }
      const cPad = (cHi - cLo) * 0.16;
      cLo -= cPad;
      cHi += cPad;
      const cvdY = (v) => cvdTop + 5 + (1 - (v - cLo) / (cHi - cLo)) * (vm.cvdH - 10);
      ctx.save();
      ctx.beginPath();
      ctx.rect(L, cvdTop, pr - L, vm.cvdH);
      ctx.clip();
      if (cLo <= 0 && cHi >= 0) {
        const zy = Math.round(cvdY(0)) + 0.5;
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = C.line;
        ctx.beginPath();
        ctx.moveTo(L, zy);
        ctx.lineTo(pr, zy);
        ctx.stroke();
        ctx.setLineDash([]);
      }
      const cw = Math.max(2, Math.min(barW * 0.25, 12));
      for (const i of vis) {
        const b = fpBars[i], cx = X(i), yo = cvdY(b.cvdOpen), yc = cvdY(b.cvdClose);
        const dNum = b.d != null && isFinite(b.d) ? b.d : null;
        ctx.fillStyle = dNum == null ? C.mut : dNum >= 0 ? C.up : C.dn;
        ctx.globalAlpha = 0.72;
        ctx.fillRect(cx - cw * 0.5, Math.min(yo, yc), cw, Math.max(1.5, Math.abs(yc - yo)));
      }
      ctx.globalAlpha = 1;
      ctx.strokeStyle = C.acc;
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      vis.forEach((idx, k) => {
        const cx = X(idx), cy = cvdY(fpBars[idx].cvdClose);
        if (k === 0) ctx.moveTo(cx, cy);
        else ctx.lineTo(cx, cy);
      });
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = C.mut;
      ctx.font = "700 11px Inter, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText("CVD", pr + 6, cvdTop + 12);
      ctx.fillStyle = cvdTotal >= 0 ? C.up : C.dn;
      ctx.fillText((cvdTotal >= 0 ? "+" : "") + fv(cvdTotal), pr + 6, cvdTop + 26);
    }
    const hb = hx !== null && hx < pr ? fpBars[findFpBarAtX(hx, g)] || lastB : lastB;
    const hbD = hb.d != null && isFinite(hb.d) ? hb.d : null;
    const dp = hbD != null && hb.v > 0 ? hbD / hb.v * 100 : null;
    const lg = `<span>O <b>${fp(hb.o)}</b> H <b>${fp(hb.h)}</b> L <b>${fp(hb.l)}</b> C <b>${fp(hb.c)}</b></span><span>V <b>${fv(hb.v)}</b> · Δ <b class="${hbD == null ? "" : hbD >= 0 ? "up" : "dn"}">${hbD == null ? "—" : (hbD >= 0 ? "+" : "") + fv(hbD)}</b> (${dp == null ? "—" : (dp >= 0 ? "+" : "") + intlNum(dp, 1) + "%"})</span>`;
    if (!isInteracting() && lg !== lastLg) {
      const el = $("#lg");
      if (el) el.innerHTML = lg;
      lastLg = lg;
    }
    if (animMore) requestPaint(false);
  }
  function findFpBarAtX(x, g) {
    let best = -1, bestD = S2.fpBarW * 0.55;
    for (let i = 0; i < fpBars.length; i++) {
      const d = Math.abs(fpCenterX(i, g) - x);
      if (d <= bestD) {
        bestD = d;
        best = i;
      }
    }
    return best;
  }
  function renderInspectHud(x, y, isTouchPin) {
    const g = layout();
    if (!S2.fp || !fpBars.length || x >= g.pr || y < g.T || y >= g.pB) {
      if (!isTouchPin && tooltip) tooltip.style.display = "none";
      return;
    }
    const idx = findFpBarAtX(x, g);
    if (idx < 0) {
      if (tooltip) tooltip.style.display = "none";
      return;
    }
    const b = fpBars[idx], sp = stepPrice(), sd = stepDec();
    const dB = b.d != null && isFinite(b.d) ? b.d : null;
    const p = RNG.lo + (1 - (y - g.T) / (g.pB - g.T)) * (RNG.hi - RNG.lo);
    const rIdx = Math.floor(Math.round(p / meta.tickSpec.rawNum) / fpStepMult) * fpStepMult;
    const an = b.fp ? analyzeBar(b, idx < fpBars.length - 1) : null;
    const row = an ? an.rowMap.get(rIdx) : null;
    let liqRow = null;
    if (b.liqs && b.liqs.length) {
      let n = 0, usd = 0;
      for (const lq of b.liqs) {
        if (!(lq.p > 0)) continue;
        const ri = Math.floor(Math.round(lq.p / meta.tickSpec.rawNum) / fpStepMult) * fpStepMult;
        if (ri === rIdx) {
          n++;
          usd += +lq.n || 0;
        }
      }
      if (n) liqRow = { n, usd };
    }
    if (isTouchPin) {
      const hud = $("#fpTapHud");
      if (!hud) return;
      if (row) {
        hud.innerHTML = `<span>${ft(b.t)} · ${fp(row.price, sd)}</span><span><b class="dn">${fv(row.bid)}</b>×<b class="up">${fv(row.ask)}</b></span><span class="${row.delta >= 0 ? "up" : "dn"}">Δ ${(row.delta >= 0 ? "+" : "") + fv(row.delta)}</span>${liqRow ? `<b class="gold">LIQ ${liqRow.n} · ${fUsd(liqRow.usd)}</b>` : ""}${row.isPOC ? '<b class="gold">POC</b>' : ""}`;
      } else {
        hud.innerHTML = `<span>${ft(b.t)} ${b.fp ? "" : "(OHLC)"}</span><span>V ${fv(b.v)}</span><span class="${dB == null ? "" : dB >= 0 ? "up" : "dn"}">Δ ${dB == null ? "—" : (dB >= 0 ? "+" : "") + fv(dB)}</span>`;
      }
      hud.classList.add("on");
      if (tooltip) tooltip.style.display = "none";
      return;
    }
    let html = `<div class="tt-hdr"><span>${ft(b.t, true)} ${b.fp ? "" : "(OHLC)"}</span><span class="${dB == null ? "" : dB >= 0 ? "up" : "dn"}">Δ ${dB == null ? "—" : (dB >= 0 ? "+" : "") + fv(dB)}</span></div>`;
    html += `<div class="tt-row"><span class="k">OHLC</span><span>${fp(b.o)} / ${fp(b.h)} / ${fp(b.l)} / ${fp(b.c)}</span></div>`;
    html += `<div class="tt-row"><span class="k">Vol</span><span>${fv(b.v)} (${b.v > 0 && dB != null ? intlNum(dB / b.v * 100, 1) : "—"}%)</span></div>`;
    if (row) {
      html += `<div style="border-top:1px solid var(--line);margin:3px 0;padding-top:3px"></div>`;
      html += `<div class="tt-row"><span class="k">Row</span><span>${fp(row.price, sd)}–${fp(row.price + sp, sd)}</span></div>`;
      html += `<div class="tt-row"><span class="k">Bid × Ask</span><span><b class="dn">${fv(row.bid)}</b> × <b class="up">${fv(row.ask)}</b></span></div>`;
      html += `<div class="tt-row"><span class="k">Row Δ / V</span><span>${(row.delta >= 0 ? "+" : "") + fv(row.delta)} / ${fv(row.tot)}</span></div>`;
      if (liqRow) html += `<div class="tt-row"><span class="k">Liq</span><span>${liqRow.n} · ${fUsd(liqRow.usd)}</span></div>`;
      const fl = [];
      if (row.isPOC) fl.push('<b class="gold">POC</b>');
      if (row.inVA) fl.push("VA");
      if (row.buyImb) fl.push('<b class="up">BUY IMB</b>');
      if (row.sellImb) fl.push('<b class="dn">SELL IMB</b>');
      if (fl.length) html += `<div class="tt-row"><span class="k">Flags</span><span>${fl.join(" · ")}</span></div>`;
    }
    if (!tooltip) return;
    tooltip.innerHTML = html;
    tooltip.style.display = "block";
    tooltip.style.left = (x + 224 > g.pr ? Math.max(8, x - 216) : x + 16) + "px";
    tooltip.style.top = clamp(y - 18, g.T + 4, Math.max(g.T + 4, g.pB - 140)) + "px";
  }
  const ptr = /* @__PURE__ */ new Map();
  let drag = null, pinch = null, down = null, lastTap = null, taOwnsDrag = false, panAnim = 0;
  let cvRect = null;
  function measureCvRect() {
    try {
      cvRect = cv.getBoundingClientRect();
    } catch {
      cvRect = null;
    }
  }
  const posOf = (e) => {
    const r = cvRect || cv.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };
  function panBounds() {
    return S2.fp ? { min: -3, max: Math.max(10, fpBars.length), barW: Math.max(18, S2.fpBarW) } : { min: -candles.length + 3, max: 60, barW: Math.max(1.5, S2.bw) };
  }
  function rubberClamp(v, min, max) {
    if (v < min) return min - Math.min(2.2, Math.sqrt(min - v) * 0.6);
    if (v > max) return max + Math.min(2.2, Math.sqrt(v - max) * 0.6);
    return v;
  }
  function setPanOffset(v) {
    if (S2.fp) {
      if (V.fpFollow) pauseFpFollow();
      V.fpOff = v;
    } else V.off = v;
  }
  function stopPanInertia() {
    if (panAnim) {
      cancelAnimationFrame(panAnim);
      panAnim = 0;
    }
  }
  function snapPanBack() {
    const b = panBounds(), cur = S2.fp ? V.fpOff : V.off, tgt = clamp(cur, b.min, b.max);
    if (Math.abs(tgt - cur) < 2e-3) return;
    stopPanInertia();
    const start = cur, t0 = performance.now();
    const tick2 = (t) => {
      panAnim = 0;
      const k = Math.min(1, (t - t0) / 190), e = 1 - Math.pow(1 - k, 3);
      setPanOffset(start + (tgt - start) * e);
      requestPaint(false);
      if (k < 1) panAnim = requestAnimationFrame(tick2);
      else {
        save();
        requestPaint(true);
      }
    };
    panAnim = requestAnimationFrame(tick2);
  }
  function startPanInertia(vpx) {
    stopPanInertia();
    const b = panBounds(), cur = S2.fp ? V.fpOff : V.off;
    if (!isFinite(vpx) || Math.abs(vpx) < 0.09 || cur < b.min || cur > b.max) {
      snapPanBack();
      return;
    }
    let last = performance.now(), v = clamp(vpx, -8, 8);
    const tick2 = (t) => {
      panAnim = 0;
      const dt = Math.min(48, Math.max(1, t - last));
      last = t;
      const bb = panBounds(), c = S2.fp ? V.fpOff : V.off;
      let next = panOffset(c, v * dt, bb.barW);
      if (next < bb.min || next > bb.max) {
        next = clamp(next, bb.min, bb.max);
        v = 0;
      } else v *= Math.exp(-dt / 260);
      setPanOffset(next);
      requestPaint(false);
      if (Math.abs(v) > 0.02 && !TA?.isDragging?.()) panAnim = requestAnimationFrame(tick2);
      else {
        save();
        requestPaint(true);
      }
    };
    panAnim = requestAnimationFrame(tick2);
  }
  cv.addEventListener("pointerdown", (e) => {
    stopPanInertia();
    measureCvRect();
    cv.setPointerCapture(e.pointerId);
    const p = posOf(e), g = layout();
    if (S2.fp) V.fpUserAt = Date.now();
    ptr.set(e.pointerId, p);
    if (ptr.size === 2) {
      if (taOwnsDrag) {
        TA?.cancelTransient?.();
        taOwnsDrag = false;
      }
      const [a, b] = [...ptr.values()];
      pinch = { dx: Math.max(24, Math.abs(a.x - b.x)), dy: Math.max(24, Math.abs(a.y - b.y)), barW: S2.fp ? S2.fpBarW : S2.bw, lo: RNG.lo, hi: RNG.hi };
      drag = null;
      down = null;
      return;
    }
    if (e.button !== 2 && TA && TA.handlePointerDown(e, p.x, p.y, g)) {
      taOwnsDrag = true;
      drag = null;
      down = null;
      return;
    }
    taOwnsDrag = false;
    drag = { mode: p.x >= g.pr ? "y" : "pan", x: p.x, y: p.y, off: S2.fp ? V.fpOff : V.off, yLo: RNG.lo, yHi: RNG.hi, lastX: p.x, lastT: performance.now(), vpx: 0 };
    down = { t: Date.now(), x: p.x, y: p.y, moved: 0 };
  });
  cv.addEventListener("pointermove", (e) => {
    const p = posOf(e), g = layout();
    if (ptr.has(e.pointerId)) ptr.set(e.pointerId, p);
    if (taOwnsDrag) {
      if (TA) TA.handlePointerMove(e, p.x, p.y, g);
      return;
    }
    if (!drag && !pinch && TA && TA.handlePointerMove(e, p.x, p.y, g)) return;
    if (e.pointerType === "mouse") {
      hx = p.x;
      hy = p.y;
      cv.style.cursor = p.x >= g.pr ? "ns-resize" : "crosshair";
    }
    if (pinch && ptr.size === 2) {
      const [a, b] = [...ptr.values()];
      const dx = Math.max(24, Math.abs(a.x - b.x)), dy = Math.max(24, Math.abs(a.y - b.y));
      if (S2.fp) S2.fpBarW = clamp(pinch.barW * (dx / pinch.dx), 18, 220);
      else S2.bw = clamp(pinch.barW * (dx / pinch.dx), 1.5, 60);
      V.yman = true;
      $("#bAuto").classList.remove("on");
      const mid = (pinch.lo + pinch.hi) * 0.5, half = (pinch.hi - pinch.lo) * 0.5 * (pinch.dy / dy);
      V.yLo = mid - half;
      V.yHi = mid + half;
      requestPaint(false);
      return;
    }
    if (drag) {
      const dx = p.x - drag.x, dy = p.y - drag.y;
      if (down) down.moved += Math.abs(dx) + Math.abs(dy);
      if (down && down.moved > 6) {
        if (tooltip) tooltip.style.display = "none";
        $("#fpTapHud").classList.remove("on");
      }
      if (drag.mode === "y") {
        V.yman = true;
        $("#bAuto").classList.remove("on");
        const mid = (drag.yLo + drag.yHi) * 0.5, h = (drag.yHi - drag.yLo) * 0.5 * Math.pow(1.006, dy);
        V.yLo = mid - h;
        V.yHi = mid + h;
      } else {
        const b = panBounds();
        const nx = rubberClamp(panOffset(drag.off, dx, b.barW), b.min, b.max);
        if (S2.fp) {
          V.fpOff = nx;
          if (Math.abs(dx) > 3) pauseFpFollow();
        } else V.off = nx;
        const nowT = performance.now(), dt = Math.max(1, nowT - drag.lastT);
        drag.vpx = drag.vpx * 0.7 + (p.x - drag.lastX) / dt * 0.3;
        drag.lastX = p.x;
        drag.lastT = nowT;
        if (Math.abs(dy) > 3) {
          V.yman = true;
          $("#bAuto").classList.remove("on");
          const shift = dy / Math.max(100, g.pB - g.T) * (drag.yHi - drag.yLo);
          V.yLo = drag.yLo + shift;
          V.yHi = drag.yHi + shift;
        }
      }
      requestPaint(false);
      return;
    }
    if (e.pointerType === "mouse") {
      renderInspectHud(p.x, p.y, false);
      requestPaint(true);
    }
  });
  function endPtr(e) {
    if (taOwnsDrag) {
      const p = posOf(e), g = layout();
      if (TA) TA.handlePointerUp(e, p.x, p.y, g);
      taOwnsDrag = false;
      ptr.delete(e.pointerId);
      if (ptr.size < 2) pinch = null;
      drag = null;
      down = null;
      return;
    }
    const was = ptr.size;
    ptr.delete(e.pointerId);
    if (ptr.size < 2) pinch = null;
    if (was === 1 && down && down.moved < 9 && Date.now() - down.t < 350) {
      const p = { x: down.x, y: down.y }, g = layout();
      if (lastTap && Date.now() - lastTap.t < 320 && Math.hypot(p.x - lastTap.x, p.y - lastTap.y) < 32) {
        if (TA && TA.handleDblClick()) {
          lastTap = null;
          if (ptr.size === 0) {
            if (S2.fp) V.fpUserAt = Date.now();
            drag = null;
            down = null;
            save();
          }
          requestPaint(true);
          return;
        }
        if (p.x >= g.pr) {
          V.yman = false;
          $("#bAuto").classList.add("on");
        } else {
          V.yman = false;
          $("#bAuto").classList.add("on");
          if (S2.fp) applyResponsiveFpDefaults();
          else {
            S2.bw = 8.5;
            V.off = 8;
          }
        }
        V.fpLo = null;
        V.fpHi = null;
        V.fpRangeAt = 0;
        if (S2.fp) {
          V.fpFollow = true;
          V.fpUserAt = 0;
          syncFpLiveUI();
        }
        lastTap = null;
        $("#fpTapHud").classList.remove("on");
      } else {
        lastTap = { t: Date.now(), x: p.x, y: p.y };
        if (e.pointerType !== "mouse" && S2.fp) {
          hx = p.x;
          hy = p.y;
          renderInspectHud(p.x, p.y, true);
        }
      }
    }
    if (ptr.size === 0) {
      if (S2.fp) V.fpUserAt = Date.now();
      const inertia = drag && drag.mode === "pan" && !taOwnsDrag ? drag.vpx : 0;
      drag = null;
      down = null;
      save();
      if (Math.abs(inertia) > 0.09) startPanInertia(inertia);
      else snapPanBack();
    }
    requestPaint(true);
  }
  cv.addEventListener("pointerup", endPtr);
  cv.addEventListener("pointercancel", endPtr);
  cv.addEventListener("pointerleave", (e) => {
    if (e.pointerType === "mouse") {
      hx = hy = null;
      if (tooltip) tooltip.style.display = "none";
      requestPaint(true);
    }
  });
  cv.addEventListener("contextmenu", (e) => {
    if (TA?.handleContextMenu()) e.preventDefault();
  });
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    stopPanInertia();
    wheelBoostUntil = performance.now() + 220;
    const p = posOf(e), g = layout();
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      const b = panBounds();
      const next = panOffset(S2.fp ? V.fpOff : V.off, e.deltaX, b.barW);
      if (S2.fp) {
        V.fpOff = clamp(next, b.min, b.max);
        pauseFpFollow();
      } else V.off = clamp(next, b.min, b.max);
      save();
      requestPaint(true);
      return;
    }
    if (p.x >= g.pr || e.shiftKey) {
      V.yman = true;
      $("#bAuto").classList.remove("on");
      const mid = (RNG.lo + RNG.hi) * 0.5, h = (RNG.hi - RNG.lo) * 0.5 * (e.deltaY > 0 ? 1.12 : 0.89);
      V.yLo = mid - h;
      V.yHi = mid + h;
    } else if (S2.fp) S2.fpBarW = clamp(S2.fpBarW * (e.deltaY > 0 ? 0.88 : 1.14), 18, 220);
    else S2.bw = clamp(S2.bw * (e.deltaY > 0 ? 0.88 : 1.14), 1.5, 60);
    save();
    requestPaint(true);
  }, { passive: false });
  const chartWrapEl = $("#chartWrap") || cv;
  const stageRO = new ResizeObserver(() => {
    lastLg = "";
    lastFcBottom = "";
    measureStage();
    measureCvRect();
    requestPaint(true);
  });
  stageRO.observe(chartWrapEl);
  const lgElRO = $("#lg");
  if (lgElRO) stageRO.observe(lgElRO);
  function guessTick(px) {
    const a = Math.abs(px || 0);
    return a >= 100 ? "0.01" : a >= 1 ? "0.001" : a >= 0.1 ? "0.0001" : a >= 0.01 ? "0.00001" : "0.000001";
  }
  async function loadSpec(g = gen) {
    try {
      const sp = await apiGet(`/market/spec?symbol=${encodeURIComponent(S2.sym)}`);
      if (g !== gen) return;
      if (sp && sp.tickSize) meta.tickSpec = FP.parseUnit(sp.tickSize, guessTick(meta.last));
      if (sp && Number.isFinite(+sp.lotDecimals)) meta.lotDecimals = +sp.lotDecimals;
      if (sp && Number.isFinite(+sp.pricePrec)) meta.pricePrec = +sp.pricePrec;
      if (S2.fp && fpStepAuto) computeAutoStep(true);
      updateStepLabel();
      requestPaint(true);
    } catch {
      if (g !== gen) return;
      meta.tickSpec = FP.parseUnit(guessTick(meta.last));
      meta.pricePrec = meta.tickSpec.decimals;
      updateStepLabel();
    }
  }
  function connectDepth(g) {
    if (!loadOk) return;
    const domPane = $("#paneDom");
    if (domPane && !depth.b.length && !depth.a.length) setPanelState(domPane, navigator.onLine === false ? "offline" : "loading", navigator.onLine === false ? "Offline — reconnecting…" : "Waiting for order book…");
    if (dws) {
      try {
        dws.onclose = null;
        dws.close();
      } catch {
      }
      dws = null;
    }
    try {
      dws = new WebSocket(`wss://fstream.binance.com/public/stream?streams=${S2.sym.toLowerCase()}@depth20@100ms`);
    } catch {
      dws = null;
      return;
    }
    dws.onmessage = (ev) => {
      if (g !== gen) return;
      let m;
      try {
        m = JSON.parse(ev.data);
      } catch {
        return;
      }
      const d = m.data;
      if (!d) return;
      const b = d.b || d.bids || [], a = d.a || d.asks || [];
      depth = { b: b.map((x) => [+x[0], +x[1]]), a: a.map((x) => [+x[0], +x[1]]) };
      if (!lowNet) renderDepthUI();
    };
    dws.onclose = () => {
      if (domPane && !depth.b.length && !depth.a.length) setPanelState(domPane, navigator.onLine === false ? "offline" : "loading", navigator.onLine === false ? "Offline — reconnecting…" : "Reconnecting order book…");
      if (g === gen) setTimeout(() => {
        if (g === gen && loadOk) connectDepth(g);
      }, 3500);
    };
  }
  function sendDemand() {
    if (!loadOk) return;
    const need = S2.showPulse || S2.fp || DOCK_OPEN && DOCK_TAB === "book";
    if (need) {
      if (!dws || dws.readyState > 1) connectDepth(gen);
    } else if (dws) {
      try {
        dws.onclose = null;
        dws.close();
      } catch {
      }
      dws = null;
    }
  }
  function flashLiqRail() {
    for (const id of ["#pulseCard", "#smcBar"]) {
      const el = $(id);
      if (!el) continue;
      el.classList.remove("fp-liq-flash");
      requestAnimationFrame(() => {
        try {
          el.classList.add("fp-liq-flash");
        } catch {
        }
      });
      setTimeout(() => {
        try {
          el.classList.remove("fp-liq-flash");
        } catch {
        }
      }, 1150);
    }
  }
  function setDrawer(open, tab) {
    if (!open) {
      closeDock();
      return;
    }
    const map = { movers: "markets", dom: "book", tape: "tape", markets: "markets", book: "book", copilot: "copilot", videos: "videos", music: "music" };
    const target = normDockTab(map[tab] || tab || "markets");
    dTab = target === "book" ? "dom" : target === "tape" ? "tape" : target === "markets" ? "movers" : target;
    if (target === "copilot") openChat();
    else setDockTab(target);
    sendDemand();
    setTimeout(() => requestPaint(true), 30);
  }
  function setMasterFootprint(on) {
    S2.fp = !!on;
    if (S2.fp) {
      S2.centerTab = "fp";
      S2.showCenter = true;
      S2.smc = true;
      applyResponsiveFpDefaults();
      if (!fpBars.length) rebuildFpBars();
      computeAutoStep(true);
    } else {
      S2.centerTab = S2.taOn ? "ta" : "smc";
      const hud = $("#fpTapHud");
      if (hud) hud.classList.remove("on");
      if (tooltip) tooltip.style.display = "none";
    }
    V.yman = false;
    $("#bAuto").classList.add("on");
    if (S2.fp) {
      V.fpLo = null;
      V.fpHi = null;
      V.fpRangeAt = 0;
    }
    syncFpLiveUI();
    applyTheme();
    updateCardsUI();
    requestPaint(true);
    sendDemand();
    toast(S2.fp ? "Footprint ON (P to toggle)" : S2.centerTab === "ta" ? "Candlestick + TA Studio" : "Candlestick + SMC mode");
  }
  $("#bDock") && ($("#bDock").onclick = () => {
    if (DOCK_OPEN) closeDock();
    else {
      const t = normDockTab(DOCK_TAB || "copilot");
      if (t === "copilot") openChat();
      else setDockTab(t);
    }
  });
  $("#bMovers") && ($("#bMovers").onclick = () => {
    if (DOCK_OPEN && DOCK_TAB === "markets") closeDock();
    else setDockTab("markets");
  });
  $("#bOpenDom") && ($("#bOpenDom").onclick = () => setDockTab("book"));
  $("#bCloseDrawer") && ($("#bCloseDrawer").onclick = () => closeDock());
  $("#drawerBg") && ($("#drawerBg").onclick = () => closeDock());
  $("#mvSearch") && $("#mvSearch").addEventListener("input", renderMoversUI);
  $("#mvList") && $("#mvList").addEventListener("click", (e) => {
    const r = e.target.closest(".mv-row");
    if (r) {
      switchSymbol(r.dataset.sym);
      if (window.innerWidth <= 1099) setDrawer(false);
    }
  });
  $("#centerSeg") && $("#centerSeg").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.ctab === "fp") {
      if (!S2.fp) setMasterFootprint(true);
      return;
    }
    if (b.dataset.ctab === "candle") {
      if (S2.fp) setMasterFootprint(false);
      return;
    }
  });
  $("#tPulse") && ($("#tPulse").onclick = () => {
    if (compactDeckPortrait()) {
      const deck = $("#panelDeck");
      const open = document.documentElement.classList.contains("deck-sheet-open") && deck && deck.dataset.mobileTab === "pulse";
      if (!open) {
        S2.hidePanels = false;
        S2.showPulse = true;
        applyTheme();
        setDeckSheet(true, "pulse");
      } else setDeckSheet(false);
      sendDemand();
      return;
    }
    if (S2.hidePanels) {
      S2.hidePanels = false;
      S2.showPulse = true;
    } else S2.showPulse = !S2.showPulse;
    applyTheme();
    sendDemand();
  });
  $("#tSmc") && ($("#tSmc").onclick = () => {
    S2.taOn = false;
    if (compactDeckPortrait()) {
      const deck = $("#panelDeck");
      const open = document.documentElement.classList.contains("deck-sheet-open") && deck && deck.dataset.mobileTab === "smc";
      if (!open) {
        S2.hidePanels = false;
        S2.showCenter = true;
        S2.centerTab = "smc";
        S2.smc = true;
        applyTheme();
        setDeckSheet(true, "smc");
      } else setDeckSheet(false);
      updateCardsUI();
      requestPaint(true);
      return;
    }
    if (S2.hidePanels) {
      S2.hidePanels = false;
      S2.showCenter = true;
      S2.centerTab = "smc";
    } else if (S2.showCenter && S2.centerTab === "smc" && !S2.fp) S2.showCenter = false;
    else {
      S2.showCenter = true;
      S2.centerTab = "smc";
    }
    S2.smc = S2.showCenter;
    applyTheme();
    updateCardsUI();
    requestPaint(true);
  });
  $("#tFp") && ($("#tFp").onclick = () => setMasterFootprint(!S2.fp));
  $("#tTa") && ($("#tTa").onclick = () => {
    if (S2.fp) return;
    const on = !(S2.taOn && S2.centerTab === "ta" && S2.showCenter !== false);
    S2.taOn = on;
    if (on) {
      S2.hidePanels = false;
      S2.showCenter = true;
      S2.centerTab = "ta";
    } else if (S2.centerTab === "ta") S2.centerTab = "smc";
    save();
    applyTheme();
    updateCardsUI();
    requestPaint(true);
    toast(on ? "TA Studio ON — candlestick chart" : "TA Studio OFF");
  });
  $("#bPanels") && ($("#bPanels").onclick = () => {
    S2.hidePanels = !S2.hidePanels;
    applyTheme();
    toast(S2.hidePanels ? "Focus mode ON (F)" : "Cards restored");
  });
  $("#bFocusChart") && ($("#bFocusChart").onclick = () => {
    S2.hidePanels = !S2.hidePanels;
    applyTheme();
    toast(S2.hidePanels ? "Chart expanded (F to restore)" : "Cards restored");
  });
  $("#fpModeRow") && $("#fpModeRow").addEventListener("click", (e) => {
    const b = e.target.closest("[data-fpmode]");
    if (!b) return;
    S2.fpMode = b.dataset.fpmode;
    applyTheme();
    requestPaint(true);
  });
  function stepAdj(dir) {
    fpStepAuto = false;
    let i = NICE_MULTS.findIndex((m) => m >= fpStepMult);
    if (i < 0) i = NICE_MULTS.length - 1;
    fpStepMult = NICE_MULTS[clamp(i + dir, 0, NICE_MULTS.length - 1)];
    updateStepLabel();
    updateCardsUI();
    requestPaint(true);
  }
  $("#stepDown") && ($("#stepDown").onclick = () => stepAdj(-1));
  $("#stepUp") && ($("#stepUp").onclick = () => stepAdj(1));
  $("#stepAutoBtn") && ($("#stepAutoBtn").onclick = () => {
    fpStepAuto = true;
    computeAutoStep(true);
    updateCardsUI();
    requestPaint(true);
  });
  $("#bReAutoStep") && ($("#bReAutoStep").onclick = () => {
    fpStepAuto = true;
    computeAutoStep(true);
    updateCardsUI();
    requestPaint(true);
    toast("Auto step recalculated");
  });
  $("#bDetail") && ($("#bDetail").onclick = () => {
    smcDetailOpen = !smcDetailOpen;
    $("#bDetail").classList.toggle("smc-on", smcDetailOpen);
    const cd = $("#cDetail");
    if (cd) cd.classList.toggle("on", smcDetailOpen);
    updateCardsUI();
    setTimeout(() => requestPaint(true), 20);
  });
  $("#cLayers") && $("#cLayers").addEventListener("click", (e) => {
    const b = e.target.closest(".smc-lbtn");
    if (!b) return;
    if (b.dataset.layer) S2.smcLayers[b.dataset.layer] = !S2.smcLayers[b.dataset.layer];
    else if (b.dataset.fplayer) S2.fpLayers[b.dataset.fplayer] = !S2.fpLayers[b.dataset.fplayer];
    renderLayerChips();
    save();
    updateCardsUI();
    requestPaint(true);
  });
  $("#bRetry") && ($("#bRetry").onclick = () => load());
  function enableHorizontalWheel(el) {
    if (!el || el.dataset.hscroll === "1") return;
    el.dataset.hscroll = "1";
    el.addEventListener("wheel", (e) => {
      if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
      if (el.scrollWidth <= el.clientWidth + 1) return;
      e.preventDefault();
      el.scrollLeft += e.deltaY;
    }, { passive: false });
  }
  function syncAppScrollable() {
    const app = document.querySelector(".app");
    if (!app) return;
    const scrollable = app.scrollHeight > app.clientHeight + 2;
    document.documentElement.classList.toggle("app-scrollable", scrollable);
  }
  [
    "#tfbar",
    "#cLayers",
    "#riskTabs",
    "#drawerTabs",
    ".sika-suggest",
    ".sika-ctxbar",
    ".dock"
  ].forEach((sel) => document.querySelectorAll(sel).forEach(enableHorizontalWheel));
  const appScrollEl = document.querySelector(".app");
  if (appScrollEl && "ResizeObserver" in window) {
    const ro = new ResizeObserver(() => syncAppScrollable());
    ro.observe(appScrollEl);
    const deckEl = document.querySelector("#panelDeck");
    if (deckEl) ro.observe(deckEl);
    const wsEl = document.querySelector(".workspace");
    if (wsEl) ro.observe(wsEl);
  }
  window.addEventListener("resize", syncAppScrollable, { passive: true });
  setTimeout(syncAppScrollable, 0);
  setTimeout(syncAppScrollable, 500);
  setTimeout(syncAppScrollable, 1500);
  {
    const sk = $("#skBars");
    if (sk) sk.innerHTML = Array.from({ length: 26 }, (_, i) => `<i style="--h:${28 + Math.abs(Math.sin(i * 1.7)) * 56 | 0}%;--d:${i * 42}ms"></i>`).join("");
  }
  TA?.init({
    getBars: () => S2.fp ? fpBars : candles,
    getTfSec: () => meta.tfSec,
    getTickSize: () => meta.tickSpec && meta.tickSpec.rawNum || 0.1,
    getBounds: () => RNG,
    getLayout: () => layout(),
    idxToX,
    xToIdx,
    priceToY,
    yToPrice,
    formatPrice: fp,
    requestPaint,
    toast,
    switchFeed,
    focusTimeRange,
    resetView,
    isFootprint: () => S2.fp
  });
  $("#sym").value = S2.sym;
  markTf();
  renderEmaChips();
  applyTheme();
  if (S2.risk) riskIntelActivate(false);
  if (getApiKey()) {
    load();
    fetchMovers();
    loadRiskStatus();
  } else showKeyModal("Enter the session access key to load data");
  setTimeout(updateSrSummary, 800);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => {
    try {
      render();
    } catch (e) {
    }
  });
})();
