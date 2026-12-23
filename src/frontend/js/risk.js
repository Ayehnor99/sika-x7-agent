// Risk Intel pure formatting/parsing helpers.
const _RI_NF = new Map();
function riFmt(v, digits = 1) {
  const d = Math.max(0, Math.min(8, Number(digits) || 0));
  let nf = _RI_NF.get(d);
  if (!nf) { nf = new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d, useGrouping: true }); _RI_NF.set(d, nf); }
  return nf.format(Number(v));
}
let riskHideUsd = false;
export function setRiskHideUsd(v) { riskHideUsd = !!v; }

export function riNum(v, digits = 1, suffix = '') {
  if (v == null || v === '' || !Number.isFinite(Number(v))) return '–';
  return riFmt(Number(v), digits) + suffix;
}
export function riSigned(v, digits = 1, suffix = '%') {
  if (v == null || v === '' || !Number.isFinite(Number(v))) return '–';
  const n = Number(v);
  return (n > 0 ? '+' : '') + riFmt(n, digits) + suffix;
}
export function riUsd(v, digits = 0) {
  if (v == null || v === '' || !Number.isFinite(Number(v))) return '–';
  const n = Number(v), sign = n < 0 ? '-' : '';
  return sign + '$' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: digits });
}
export function riBp(v) {
  if (v == null || v === '' || !Number.isFinite(Number(v))) return '–';
  const n = Number(v);
  return (n > 0 ? '+' : '') + riFmt(n, 1) + ' bp';
}
export function riFlow(v) {
  return String(v || 'unknown').replace(/_/g, ' ');
}
export function riRowSnapshot(m) {
  if (!m || typeof m !== 'object') return null;
  return {
    coin: m.coin, tier: m.tier, ret4h: m['ret%'], resid4h: m['resid%'],
    z: m.z, volZ: m.volZ, oi1b: m['oi1b%'], oi3b: m['oi3b%'],
    fund_bp: m.fund_bp, flow: m.flow
  };
}
export function riWhyCardMd(raw) {
  return String(raw ?? '').replace(/^(\s*[-*\u2022]\s*)(Driver|Flow Type|BTC Link|Risk Trap)(\s*:)/gm, '$1**$2**$3');
}
export function riDispUsd(v, digits = 0) { return riskHideUsd ? '•••' : riUsd(v, digits); }
export function riMaskUsdText(s) { return String(s ?? '').replace(/-?\$\s?[\d,]+(?:\.\d+)?/g, '•••'); }

export function riParsePositions(text) {
  const raw = String(text || '').trim();
  if (!raw) return { ok: false, error: 'Enter at least one position, e.g. BTC: 5000, ETH: -3000.' };
  let obj = null;
  if (raw.startsWith('{')) {
    try { obj = JSON.parse(raw); } catch { return { ok: false, error: 'Invalid JSON positions object.' }; }
  }
  if (!obj) {
    obj = {};
    const parts = raw.split(/[\n,;]+/).map(s => s.trim()).filter(Boolean);
    for (const part of parts) {
      const m = part.match(/^([A-Za-z0-9/_-]+)\s*[:=\s]\s*([+-]?\$?[\d,]+(?:\.\d+)?)$/);
      if (!m) return { ok: false, error: `Could not parse "${part}". Use COIN: signed USD (e.g. BTC: 5000).` };
      const val = Number(m[2].replace(/[$,]/g, ''));
      if (!Number.isFinite(val)) return { ok: false, error: `Invalid notional for ${m[1]}.` };
      obj[m[1]] = val;
    }
  }
  if (!obj || typeof obj !== 'object' || Array.isArray(obj)) return { ok: false, error: 'Positions must be COIN → signed USD.' };
  const keys = Object.keys(obj);
  if (keys.length > 30) return { ok: false, error: 'Too many positions (max 30).' };
  const out = {};
  let count = 0;
  for (const k of keys) {
    const v = obj[k];
    if (typeof v === 'boolean' || v == null || v === '' || !Number.isFinite(Number(v))) return { ok: false, error: `Invalid notional for ${k}.` };
    const n = Number(v);
    const sym = String(k).trim().toUpperCase();
    if (!sym) return { ok: false, error: 'Empty ticker key.' };
    if (Math.abs(n) > 1e15) return { ok: false, error: `Notional too large for ${sym}.` };
    if (n !== 0) { out[sym] = (out[sym] || 0) + n; count++; }
  }
  if (!count) return { ok: false, error: 'Include at least one non-zero position.' };
  return { ok: true, positions: out };
}
export function riTrickClass(t) {
  const s = String(t || '');
  if (s.includes('danger') || s.includes('breaching')) return 'danger';
  if (s.includes('Fake diversification') || s.includes('Hidden risk hog') || s.includes('Prop/margin')) return 'warn';
  return '';
}
