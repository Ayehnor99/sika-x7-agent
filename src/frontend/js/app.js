import { SikaCore } from './chart.js';
import { SikaFootprintCore, fpResolveBarTotals, rollTps } from './footprint.js';
import { SikaDrawings } from './ta.js';
import { withAlpha, SCHEMES, TYPES, EMA_PALETTE, LIGHT_COLOR_MAP, LEGACY_EMA_COLORS } from './tokens.js';
import { fv, intlNum, pad2 as pad, MONTHS_SHORT, formatFullTime, formatAxisTick, esc, UI, panOffset } from './strings.js';
import { setIcon } from './icons.js';
import { mapErrorCode, errTextFromBody } from './errors.js';
import { mdToHtml, chatTime } from './chat.js';
import { riNum, riSigned, riUsd, riBp, riFlow, riRowSnapshot, riWhyCardMd, riDispUsd, riMaskUsdText, riParsePositions, riTrickClass, setRiskHideUsd } from './risk.js';
import './media.js';
import './ui.js';
import './security.js';


(() => {
const { IV, clamp, emaTV, calcMACD, boll, rsi, smaN, calcATR, calcVWAP, buildSmcContext } = SikaCore;
const FP = SikaFootprintCore;
const TA = SikaDrawings;
const WSURL = 'wss://fstream.binance.com/market/stream?streams=';
const KEY_STORE = ['sika_x7','api','key'].join('_');
function getApiKey() { try { return sessionStorage.getItem(KEY_STORE) || ''; } catch { return ''; } }
function setApiKey(v) { try { if (v) sessionStorage.setItem(KEY_STORE, v); else sessionStorage.removeItem(KEY_STORE); } catch {} }
function hideNewKey() { $('#newKeyOut').value = ''; $('#newKeyBox').hidden = true; }
function showKeyModal(msg) { const m = $('#keyModal'); if (!m) return; hideNewKey(); m.classList.add('on'); $('#apiKeyInput').value = ''; if (msg) toast(msg); setTimeout(() => { try { $('#apiKeyInput').focus(); } catch {} }, 60); }
function authHeaders(extra) { const h = new Headers(extra || {}); const k = getApiKey(); if (k) h.set('X-API-Key', k); return h; }
async function apiFetch(path, opts = {}) {
  const isGet = !opts.method || opts.method === 'GET';
  const ms = /\/risk\b/.test(path) ? 12e4 : /\/(chat|voice|judge|tts|terminal\/scan)/.test(path) ? 9e4 : path.includes('/terminal') ? 25e3 : 9e3; // NEW 9
  let res;
  for (let a = 0; ; a++) {
    const ac = new AbortController(), to = setTimeout(() => ac.abort(), ms);
    let sig = ac.signal;
    try { if (opts.signal) sig = AbortSignal.any([opts.signal, ac.signal]); } catch { sig = opts.signal || ac.signal; }
    try { res = await fetch(path, { ...opts, headers: authHeaders(opts.headers), cache: 'no-store', signal: sig }); clearTimeout(to); break; }
    catch (err) { clearTimeout(to); if (!isGet || a >= 1) throw new Error(err.name === 'AbortError' ? 'Request timed out' : err.message); await new Promise(r => setTimeout(r, 350)); }
  }
  if (res.status === 401) { setApiKey(''); showKeyModal('Access key required (session only)'); throw new Error('Access key required'); }
  if (res.status === 429) throw new Error('Rate limited (429) - retry shortly');
  return res;
}
async function apiJson(path, opts = {}) {
  const r = await apiFetch(path, opts); let j = null; try { j = await r.json(); } catch {}
  if (!r.ok) throw new Error(errTextFromBody(j, r.status));
  return j;
}
async function apiPost(path, body, opts = {}) { return apiJson('/api' + path, { ...opts, method: 'POST', headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) }, body: JSON.stringify(body || {}) }); }
const TFS = [['1m','1m'],['3m','3m'],['5m','5m'],['15m','15m'],['30m','30m'],['1h','1H'],['2h','2H'],['4h','4H'],['6h','6H'],['12h','12H'],['1d','1D'],['1w','1W'],['1M','1M']];
const NICE_MULTS = [1,2,5,10,20,25,50,100,200,250,500,1000,2000,2500,5000,10000,25000,50000];
const FP_LAYER_META = [['vaShade','VA Shade'],['poc','POC Box'],['imb','Imbalance'],['zones','Stacked'],['ua','Unfinished'],['badges','DIV / ABS'],['vp','Session VP'],['liqs','Liqs'],['smcUnderlay','SMC Underlay']];

const store = {
  get() { try { return JSON.parse(localStorage.getItem('sikax7_v1') || localStorage.getItem('sikax_v7') || '{}'); } catch { return {}; } },
  set(v) { try { localStorage.setItem('sikax7_v1', JSON.stringify(v)); } catch (e) { console.warn('Storage write failed:', e); } }
};

const DEFAULT_SMC_LAYERS = { sw: true, it: true, ob: true, fvg: true, eq: true, hl: true, pd: true };
const DEFAULT_FP_LAYERS = { vaShade: true, poc: true, imb: true, zones: true, ua: true, badges: true, vp: true, liqs: true, smcUnderlay: false };
const DEFAULT_SMC_CFG = { sw: 50, it: 5, eq: 3 };
const DEFAULT_STATE = {
  sym: 'BTCUSDT', tf: '4h', theme: 'dark', scheme: 'tv', type: 'candle',
  vol: true, macd: true, rsi: false, boll: false, vwap: false, risk: false, benjamin: true, smc: true, sniper: false,
  comfort: false, tzMode: 'local',
  hidePanels: false, showPulse: true, showCenter: true, fp: false, centerTab: 'smc', taOn: false,
  fpMode: 'ba', fpRatio: 3, fpMinVol: 0, fpStack: 3, fpVaPct: 68, fpBarW: 104,
  fpLayers: Object.assign({}, DEFAULT_FP_LAYERS),
  smcLayers: Object.assign({}, DEFAULT_SMC_LAYERS), smcCfg: Object.assign({}, DEFAULT_SMC_CFG),
  emas: [{ p: 20, c: '#f0b54a', on: true }, { p: 60, c: '#e48ad0', on: true }, { p: 200, c: '#cfd3da', on: false }],
  volEma: 20, macdCfg: [12, 26, 9], bw: 8.5, dockW: null
};

const S = Object.assign({}, DEFAULT_STATE, store.get());
S.sniper = false;
S.benjamin = true;
// The SMC card now carries the timeframe strip and chart indicator controls, so keep it open on load.
S.smc = true;
if (!Array.isArray(S.emas) || !S.emas.length) S.emas = DEFAULT_STATE.emas.map(e => ({ ...e }));
else {
  const clean = S.emas.filter(e => e && Number.isFinite(+e.p) && +e.p >= 1 && +e.p <= 1000).map((e, i) => ({
    p: clamp(Math.round(+e.p), 1, 1000),
    c: (typeof e.c === 'string' && /^#[0-9a-f]{3,8}$/i.test(e.c)) ? e.c : EMA_PALETTE[i % EMA_PALETTE.length],
    on: e.on !== false
  }));
  S.emas = clean.length ? clean : DEFAULT_STATE.emas.map(e => ({ ...e }));
}
// Phase 3: migrate only saved defaults that match the pre-obsidian palette.
S.emas = S.emas.map(e => ({ ...e, c: LEGACY_EMA_COLORS[String(e.c || '').toLowerCase()] || e.c }));
if (!Array.isArray(S.macdCfg) || S.macdCfg.length !== 3) S.macdCfg = [12, 26, 9];
{
  const f = clamp(parseInt(S.macdCfg[0], 10) || 12, 2, 200), s = clamp(parseInt(S.macdCfg[1], 10) || 26, f + 1, 400), g = clamp(parseInt(S.macdCfg[2], 10) || 9, 2, 100);
  S.macdCfg = [f, s, g];
}
S.smcLayers = Object.assign({}, DEFAULT_SMC_LAYERS, S.smcLayers || {});
S.smcCfg = { sw: clamp(parseInt(S.smcCfg?.sw, 10) || 50, 15, 150), it: clamp(parseInt(S.smcCfg?.it, 10) || 5, 2, 25), eq: clamp(parseInt(S.smcCfg?.eq, 10) || 3, 2, 15) };
if (!S.volEma || S.volEma < 2 || S.volEma > 500) S.volEma = 20;
S.tzMode = S.tzMode === 'utc' ? 'utc' : 'local';
if (!IV[S.tf]) S.tf = '4h'; if (!TYPES[S.type]) S.type = 'candle'; if (!SCHEMES[S.scheme]) S.scheme = 'tv';
S.bw = clamp(Number(S.bw) || 8.5, 1.5, 60);
S.hidePanels = !!S.hidePanels;
S.showPulse = S.showPulse !== false;
S.showCenter = S.showCenter !== false;
S.fabEdge = S.fabEdge === 'left' ? 'left' : (S.fabEdge === 'right' ? 'right' : null);
S.fabYPct = Number.isFinite(+S.fabYPct) && +S.fabYPct > 0 ? +S.fabYPct : null;
// Always boot into the main candlestick + SMC terminal. Footprint remains
// available via the dock/segmented switch but is never restored as the landing chart.
S.fp = false;
S.centerTab = 'smc';
S.type = 'candle';
S.taOn = !!S.taOn;
if (S.taOn) S.centerTab = 'ta';
S.fpMode = ['ba','bah','delta','vol'].includes(S.fpMode) ? S.fpMode : 'ba';
S.fpRatio = clamp(Number(S.fpRatio) || 3, 1.2, 10);
S.fpMinVol = Math.max(0, Number(S.fpMinVol) || 0);
S.fpStack = clamp(Math.round(Number(S.fpStack) || 3), 2, 8);
S.fpVaPct = clamp(Number(S.fpVaPct) || 68, 50, 90);
S.fpLayers = Object.assign({}, DEFAULT_FP_LAYERS, S.fpLayers || {});
S.fpBarW = clamp(Number(S.fpBarW) || 104, 18, 220);
S.dockW = (Number.isFinite(+S.dockW) && +S.dockW >= 320 && +S.dockW <= 560) ? Math.round(+S.dockW) : null;
{
  const appEl = document.querySelector('.app');
  if (appEl && S.dockW != null) appEl.style.setProperty('--dock-saved-w', S.dockW + 'px');
}

const save = () => store.set(S);
const $ = s => document.querySelector(s);
const cv = $('#cv'), ctx = cv.getContext('2d');

let candles = [], tick = {}, ws = null, dws = null, gen = 0, raf = 0, prevLast = null, C = {};
let hx = null, hy = null, lastMsgTs = 0, lastPaintTs = 0, lastLg = '', pollBusy = false, loadingMore = false, noMore = false;
let klinesMap = new Map(), fpBarsMap = new Map(), fpBars = [], fpCache = new Map();
let cvdTotal = 0, tpsQ = [];
let fpPartialSince = new Map();
let FP_BF = { token: 0, barT: 0, loading: false, buffer: [] };
let movers = [], depth = { b: [], a: [] }, tape = [], dTab = 'movers';
let fpStepAuto = true, fpStepMult = 50, fpAutoStepCand = 0, fpAutoStepSince = 0, lastFpRebuild = 0, clientInvFails = 0, lowNet = false;
const meta = {
  symbol: 'BTCUSDT', tf: '4h', tfSec: 14400,
  tickSpec: FP.parseUnit('0.1'), lotDecimals: 3, pricePrec: 1,
  last: 0, mark: 0, funding: 0, nextFunding: 0,
  hi24: 0, lo24: 0, qv24: 0, pct24h: 0, oi: null, oiDelta: 0, tps: 0, whaleUsd: 100000,
  health: { dedupCount: 0, gapEvents: 0, invariantFailures: 0, parseErrors: 0, backfillErrors: 0, wsMarketReconnects: 0, wsPublicReconnects: 0, rateLimited: false, lastError: '', lastAggId: 0, lastMsgMs: 0 },
};
let loadOk = false, moreCooldownUntil = 0;
const V = { off: 8, yman: false, yLo: 0, yHi: 1, fpFollow: true, fpLo: null, fpHi: null, fpRangeAt: 0, fpLastBarT: 0, fpUserAt: 0 };
// Paint scheduler state (Phase 4 perf): DOM telemetry is decoupled from canvas frames.
let lastDomPaint = 0, wheelBoostUntil = 0, lastScrollTs = 0, pxFlashAt = 0, pxFlashTimer = 0, lastDrawAt = 0, frameMs = 16;
window.addEventListener('scroll', () => { lastScrollTs = performance.now(); }, { passive: true, capture: true });
function isInteracting() {
  const now = performance.now();
  return !!(drag || pinch || panAnim || now < wheelBoostUntil || now - lastScrollTs < 220);
}
let RNG = { lo: 0, hi: 1 }, moversData = [], moverTab = 'abs';
let CHAT_HISTORY = [], CHAT_BUSY = false, CHAT_LOADED = false, CHAT_ABORT = null, CHAT_LAST_ASK = '';
let VOICE_STATUS = null, VOICE_WARMED = false, VOICE_BUSY = false, VOICE_REC = null, VOICE_STREAM = null;
let VOICE_PREFS = (() => {
  try {
    return Object.assign(
      { language_mode: 'gh_english', level: 'beginner', voice: 'male', autoSpeak: false },
      JSON.parse(localStorage.getItem('sikax7_voice_prefs') || '{}')
    );
  } catch { return { language_mode: 'gh_english', level: 'beginner', voice: 'male', autoSpeak: false }; }
})();
function saveVoicePrefs() { try { localStorage.setItem('sikax7_voice_prefs', JSON.stringify(VOICE_PREFS)); } catch {} }
function syncVoiceControls() {
  const lang = $('#sikaLang'), lvl = $('#sikaLevel'), vox = $('#sikaVoice'), auto = $('#sikaAutoSpeak');
  if (lang) lang.value = VOICE_PREFS.language_mode;
  if (lvl) lvl.value = VOICE_PREFS.level;
  if (vox) {
    const want = VOICE_PREFS.voice || 'male';
    if (![...vox.options].some(o => o.value === want)) {
      const opt = document.createElement('option'); opt.value = want; opt.textContent = want === 'male' ? 'Male' : want.replace(/_/g, ' ');
      vox.appendChild(opt);
    }
    vox.value = want;
  }
  if (auto) {
    auto.textContent = `Auto-Speak ${VOICE_PREFS.autoSpeak ? 'ON' : 'OFF'}`;
    auto.setAttribute('aria-pressed', VOICE_PREFS.autoSpeak ? 'true' : 'false');
    auto.classList.toggle('on', !!VOICE_PREFS.autoSpeak);
  }
}
function applyVoiceControlChange() {
  const lang = $('#sikaLang'), lvl = $('#sikaLevel'), vox = $('#sikaVoice');
  if (lang) VOICE_PREFS.language_mode = lang.value || 'gh_english';
  if (lvl) VOICE_PREFS.level = lvl.value || 'beginner';
  if (vox) VOICE_PREFS.voice = vox.value || 'male';
  saveVoicePrefs(); syncVoiceControls();
}
const VOICE_PLAY = { audio: null, queue: [], playing: false, token: 0, unlocked: false };
function voiceAudioEl() {
  if (!VOICE_PLAY.audio) {
    const a = new Audio();
    a.preload = 'auto';
    a.playsInline = true;
    a.setAttribute('playsinline', '');
    VOICE_PLAY.audio = a;
  }
  return VOICE_PLAY.audio;
}
function unlockVoiceAudio() {
  if (VOICE_PLAY.unlocked) return;
  const a = voiceAudioEl();
  try {
    a.muted = true;
    a.src = 'data:audio/wav;base64,UklGRsQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YaAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA';
    const finish = () => {
      try { a.pause(); a.currentTime = 0; a.removeAttribute('src'); } catch {}
      try { a.muted = false; } catch {}
      VOICE_PLAY.unlocked = true;
    };
    const p = a.play();
    if (p && p.then) p.then(finish).catch(() => { try { a.muted = false; } catch {} });
    else finish();
  } catch { try { a.muted = false; } catch {} }
}
function stopVoicePlayback() {
  VOICE_PLAY.token++;
  VOICE_PLAY.queue = [];
  VOICE_PLAY.playing = false;
  const a = VOICE_PLAY.audio;
  if (!a) return;
  try { a.onended = null; a.pause(); a.currentTime = 0; } catch {}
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
  } catch { VOICE_PLAY.playing = false; return; }
  a.play().catch(() => {
    if (token !== VOICE_PLAY.token) return;
    VOICE_PLAY.playing = false;
    VOICE_PLAY.queue.unshift(url);
    toast('Tap Replay to hear btc_lord');
  });
}
function setSpeechStatusText(txt, cls) {
  const el = $('#speechUrlStatus');
  if (!el) return;
  el.textContent = txt;
  el.style.color = cls === 'ok' ? 'var(--up)' : cls === 'bad' ? 'var(--dn)' : 'var(--mut)';
}
async function saveSpeechSettings() {
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return; }
  const url = ($('#speechUrlIn') && $('#speechUrlIn').value || '').trim();
  const admin = ($('#speechAdminKey') && $('#speechAdminKey').value || '').trim();
  const headers = { 'Content-Type': 'application/json' };
  if (admin) headers['X-Admin-Key'] = admin;
  setSpeechStatusText('Saving…', '');
  try {
    const j = await apiJson('/api/sika/config', {
      method: 'POST', headers, body: JSON.stringify({ speech_url: url || null })
    });
    if (!j.ok) throw new Error('save_failed');
    if ($('#speechAdminKey')) $('#speechAdminKey').value = '';
    if ($('#speechUrlIn')) $('#speechUrlIn').value = '';
    VOICE_STATUS = null; loadVoiceStatus().catch(() => {});
    setSpeechStatusText(j.speech_url_configured ? `Connected target: ${j.speech_host || 'configured'}` : 'Using server-configured speech service', 'ok');
    toast('Speech server URL updated');
  } catch (err) {
    if (err.message === 'Access key required') return;
    setSpeechStatusText('Save failed', 'bad');
    toast(`Speech URL save failed: ${err.message === 'bad admin key' ? 'admin key required/invalid' : err.message}`);
  }
}
let VOICE_CHUNKS = [], VOICE_TIMER = 0, VOICE_STARTED = 0, VOICE_CANCEL = false;
const VOICE_URLS = new Set();
// NEW 9/13: resilience helpers (stale-while-revalidate cache, retry backoff, loading/offline state)
let WS_BO = 0, STALE = false, RT = 0, RT_D = 0, PQ = 0;
const CK = (s, f) => `sx7c|${s}|${f}`;
function cacheGet() { try { const j = JSON.parse(localStorage.getItem(CK(S.sym, S.tf)) || 'null'); return j && Date.now() - j.t < 6 * 36e5 ? j.k : null; } catch { return null; } }
function cachePut() {
  try {
    if (!candles.length) return;
    localStorage.setItem(CK(S.sym, S.tf), JSON.stringify({ t: Date.now(), k: candles.slice(-400).map(c => [c.t, c.o, c.h, c.l, c.c, c.v, c.qv, c.tbv]) }));
    const ks = Object.keys(localStorage).filter(k => k.startsWith('sx7c|'));
    if (ks.length > 12) ks.map(k => [k, (JSON.parse(localStorage.getItem(k) || '{}').t || 0)]).sort((a, b) => a[1] - b[1]).slice(0, ks.length - 12).forEach(([k]) => localStorage.removeItem(k));
  } catch {}
}
function setEmpty(state, msg) {
  const el = document.getElementById('chartEmpty'); if (!el) return;
  if (!el.firstChild) el.innerHTML = '<div class="sk">' + Array.from({ length: 30 }, (_, i) => `<i style="--h:${28 + Math.abs(Math.sin(i * 1.7)) * 56 | 0}%;--d:${i * 45}ms"></i>`).join('') + '</div><div class="ce-t"></div><div class="ce-s"></div><button class="btn" id="bRetry" type="button">Retry</button>';
  el.classList.toggle('on', !!state && !(state === 'loading' && candles.length) && !(state === 'error' && STALE));
  el.dataset.state = state || '';
  const offline = state === 'offline' || (navigator.onLine === false && !!state);
  const stale = state === 'stale';
  el.querySelector('.ce-t').textContent = state === 'error' ? "Can't reach the btc_lord server" : offline ? 'Offline — showing last cached data' : stale ? 'Showing cached data — refreshing…' : 'Loading ' + S.sym + '…';
  el.querySelector('.ce-s').textContent = state === 'error' ? (msg || 'Check that the backend is running, then retry.') : offline ? 'Reconnecting when the connection returns.' : 'Fetching candles…';
  el.querySelector('#bRetry').onclick = () => load();
}
document.addEventListener('visibilitychange', () => { if (!document.hidden && loadOk) paint(); });

const dispCol = c => (S.theme === 'light' && LIGHT_COLOR_MAP[c]) ? LIGHT_COLOR_MAP[c] : c;
const dec = p => { const a = Math.abs(p || 0); return (!a || a >= 1000) ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.1 ? 5 : a >= 0.001 ? 6 : a >= 0.0001 ? 7 : 8; };
const fp = (p, d) => (p == null || isNaN(p)) ? '-' : intlNum(p, d != null ? d : dec(p));
const ft = (t, long) => {
  if (t == null || !isFinite(t)) return '—';
  const useUtc = S.tzMode === 'utc';
  if (long) return formatFullTime(t, useUtc);
  const d = new Date(t), gM = useUtc ? d.getUTCMonth() : d.getMonth(), gD = useUtc ? d.getUTCDate() : d.getDate();
  const gH = useUtc ? d.getUTCHours() : d.getHours(), gMi = useUtc ? d.getUTCMinutes() : d.getMinutes();
  const dm = `${pad(gD)} ${MONTHS_SHORT[gM]}`, hm = `${pad(gH)}:${pad(gMi)}`;
  return IV[S.tf] >= 864e5 ? dm : hm;
};
const nice = (r, n) => { if (!r || !isFinite(r) || r <= 0) return 1; const raw = r / Math.max(1, n), m = Math.pow(10, Math.floor(Math.log10(raw))), x = raw / m; return (x < 1.5 ? 1 : x < 3 ? 2 : x < 7 ? 5 : 10) * m; };
function toast(m) { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('on'), 3200); }
const prettyText = (v) => String(v || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
$('#bApiKey').onclick = () => showKeyModal();
$('#bCloseKey').onclick = () => { hideNewKey(); $('#keyModal').classList.remove('on'); };
$('#keyModal').onclick = e => { if (e.target === $('#keyModal')) $('#bCloseKey').onclick(); };
$('#bRotateKey').onclick = async () => {
  if (!getApiKey()) { toast('Enter the current key and press Use Key first'); return; }
  if (!window.confirm('Generate a new key? The current key stops working everywhere.')) return;
  const btn = $('#bRotateKey'); btn.disabled = true;
  try {
    const j = await apiPost('/key/rotate');
    setApiKey(j.access_key); $('#apiKeyInput').value = '';
    $('#newKeyOut').value = j.access_key; $('#newKeyBox').hidden = false;
  } catch (e) { toast(e.message || 'Could not generate a key'); }
  finally { btn.disabled = false; }
};
$('#bCopyKey').onclick = async () => {
  try { await navigator.clipboard.writeText($('#newKeyOut').value); toast('Key copied'); }
  catch { $('#newKeyOut').select(); toast('Select and copy the key'); }
};
$('#bSaveKey').onclick = () => { const k = $('#apiKeyInput').value.trim(); if (!k) { toast('Enter access key'); return; } setApiKey(k); $('#keyModal').classList.remove('on'); toast('Access key set for this tab'); refreshAll(); };
$('#bClearKey').onclick = () => { setApiKey(''); $('#apiKeyInput').value = ''; toast('Access key cleared for this tab'); };

function applyTheme() {
  document.documentElement.dataset.theme = S.theme;
  document.documentElement.dataset.scheme = S.scheme;
  document.documentElement.dataset.comfort = S.comfort ? '1' : '0';
  document.documentElement.classList.toggle('hide-panels', !!S.hidePanels);
  document.documentElement.classList.toggle('risk-open', !!S.risk);
  document.documentElement.classList.toggle('ta-open', S.centerTab === 'ta' && S.showCenter !== false);
  document.documentElement.classList.toggle('chart-fp', !!S.fp);
  const gs = getComputedStyle(document.documentElement), g = k => gs.getPropertyValue(k).trim();
  const isLight = S.theme === 'light', up = g('--up'), dn = g('--dn');
  const rgb = hex => { const m = /^#([0-9a-f]{6})$/i.exec(String(hex || '').trim()); if (!m) return [120, 130, 150]; const n = parseInt(m[1], 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  C = {
    up, dn, buyRGB: rgb(up), sellRGB: rgb(dn),
    fg: g('--fg'), fgHi: g('--fg-hi'), mut: g('--mut'), grid: g('--grid'), bg: g('--bg'),
    line: g('--line'), hud: g('--hud'), tag: g('--tag'), tagFg: g('--tag-fg'),
    acc: g('--acc'), accText: g('--acc-text'), smc: g('--smc'), gold: g('--gold'), ema: g('--ema'), bol: g('--bol'), pur: g('--pur'), vwap: g('--vwap'),
    macd: g('--macd'), msig: g('--msig'), vema: g('--vema'), vemaFg: g('--vema-fg'), pink: g('--orchid'), cyan: g('--cyan'), blue: g('--blue'), orchid: g('--orchid'),
    fpText: isLight ? g('--fg-hi') : g('--fp-text'), white: g('--white'), upText: g('--up-text'), dnText: g('--dn-text'), lineControl: g('--line-control'),
    buyText: g('--fp-text') || (isLight ? '#1e2a5a' : '#eef0f3'), sellText: g('--fp-text') || (isLight ? '#1e2a5a' : '#eef0f3'),
    buyImb: g('--white'), sellImb: g('--white'),
    pocFill: withAlpha(g('--gold'), 0.14),
    vpFill: withAlpha(g('--mut'), 0.20),
    vpVa: withAlpha(g('--cyan'), 0.22),
    zoneBuy: withAlpha(up, 0.14),
    zoneSell: withAlpha(dn, 0.14),
    isLight,
  };
  const mt = document.querySelector('meta[name="theme-color"]');
  if (mt) mt.content = g('--bg');
  const setLbl = (id, full, short) => { const el = $(id); if (!el) return; const f = el.querySelector('.lbl-full'), sh = el.querySelector('.lbl-short'); if (f) f.textContent = full; if (sh) sh.textContent = short; };
  setLbl('#bCol', SCHEMES[S.scheme], S.scheme.toUpperCase());
  setLbl('#bTheme', S.theme === 'dark' ? 'Dark' : 'Light', S.theme === 'dark' ? 'Dark' : 'Light');
  const tzBtn = $('#bTz'); if (tzBtn) { tzBtn.textContent = S.tzMode === 'utc' ? 'UTC' : 'LOCAL'; tzBtn.classList.toggle('on', S.tzMode === 'utc'); }
  const bw = $('#bWarm'); if (bw) bw.classList.toggle('on', !!S.comfort);
  const bp = $('#bPanels'); if (bp) bp.classList.toggle('acc-on', !!S.hidePanels);
  const bfc = $('#bFocusChart'); if (bfc) bfc.classList.toggle('on', !!S.hidePanels);
  const pc = $('#pulseCard'); if (pc) pc.classList.toggle('on', S.showPulse !== false);
  const pd = $('#panelDeck'); if (pd) pd.classList.toggle('no-pulse', S.showPulse === false);
  const sc = $('#smcBar'); if (sc) { sc.classList.add('center-card'); sc.classList.toggle('on', S.showCenter !== false); sc.classList.toggle('fp-mode', S.centerTab === 'fp'); sc.classList.toggle('ta-mode', S.centerTab === 'ta'); }
  const bb = $('#benBar'); if (bb) bb.classList.toggle('on', !!S.benjamin);
  const tp = $('#tPulse'); if (tp) tp.classList.toggle('on', S.showPulse !== false && !S.hidePanels);
  const ts = $('#tSmc'); if (ts) ts.classList.toggle('on', S.showCenter !== false && !S.hidePanels && S.centerTab === 'smc');
  const tf = $('#tFp'); if (tf) tf.classList.toggle('on', !!S.fp);
  const tta = $('#tTa');
  if (tta) { tta.style.display = S.fp ? 'none' : ''; tta.classList.toggle('on', S.centerTab === 'ta' && !S.fp); }
  const tt = $('#tType'); if (tt) tt.textContent = TYPES[S.type];
  for (const [id, k] of [['#tVol','vol'],['#tMacd','macd'],['#tRsi','rsi'],['#tBoll','boll'],['#tVwap','vwap'],['#tRisk','risk']]) { const el = $(id); if (el) el.classList.toggle('on', !!S[k]); }
  $('#riskBar').classList.toggle('on', !!S.risk);
  document.querySelectorAll('#centerSeg button').forEach(b => {
    const active = S.fp ? b.dataset.ctab === 'fp' : b.dataset.ctab === 'candle';
    b.classList.toggle('on', active);
    b.setAttribute('aria-selected', String(active));
    b.tabIndex = active ? 0 : -1;
  });
  const ir = $('#smcIndRow'); if (ir) ir.style.display = (!S.fp && S.centerTab === 'smc') ? 'flex' : 'none';
  const fr = $('#fpModeRow'); if (fr) fr.style.display = S.fp ? 'flex' : 'none';
  const tr = $('#taModeRow'); if (tr) tr.style.display = (!S.fp && S.centerTab === 'ta') ? 'flex' : 'none';
  for (const id of ['#tVol', '#tMacd', '#tRsi']) { const el = $(id); if (el) el.style.display = S.fp ? 'none' : ''; }
  if (tt) tt.style.display = S.fp ? 'none' : 'inline-flex';
  document.querySelectorAll('#fpModeRow [data-fpmode]').forEach(b => b.classList.toggle('on', b.dataset.fpmode === S.fpMode));
  for (const [id, on] of [['#tPulse', S.showPulse !== false && !S.hidePanels], ['#tSmc', S.showCenter !== false && !S.hidePanels], ['#tFp', !!S.fp], ['#tTa', S.centerTab === 'ta' && !S.fp], ['#tVol', !!S.vol], ['#tMacd', !!S.macd], ['#tRsi', !!S.rsi], ['#tBoll', !!S.boll], ['#tVwap', !!S.vwap], ['#tRisk', !!S.risk], ['#bPanels', !!S.hidePanels], ['#bWarm', !!S.comfort], ['#bTz', S.tzMode === 'utc']]) {
    const el = $(id); if (el) el.setAttribute('aria-pressed', String(!!on));
  }
  renderLayerChips(); renderEmaChips(); updateStepLabel(); save();
  if (typeof sendDemand === 'function') sendDemand();
  lastLg = ''; if (typeof requestPaint === 'function') requestPaint(true);
  if (typeof syncAppScrollable === 'function') syncAppScrollable();
}
$('#tfs').innerHTML = TFS.map(([v, l]) => `<button data-tf="${v}">${l}</button>`).join('');
function markTf() {
  document.querySelectorAll('#tfs button').forEach(b => b.classList.toggle('on', b.dataset.tf === S.tf));
  const badge = $('#tfBadge');
  if (badge) badge.textContent = String(S.tf || '').toUpperCase();
  const on = $('#tfs button.on'), bar = $('#tfbar');
  if (on && bar && bar.scrollWidth > bar.clientWidth) {
    const left = on.offsetLeft - (bar.clientWidth - on.offsetWidth) / 2;
    try { bar.scrollTo({ left: Math.max(0, left), behavior: 'smooth' }); } catch { bar.scrollLeft = Math.max(0, left); }
  }
}
const tfMenuEl = document.createElement('div');
tfMenuEl.id = 'tfMenu'; tfMenuEl.className = 'tf-menu';
tfMenuEl.setAttribute('role', 'listbox'); tfMenuEl.setAttribute('aria-label', 'Select timeframe');
document.body.appendChild(tfMenuEl);
function renderTfMenu() {
  tfMenuEl.innerHTML = TFS.map(([v, l]) => `<button type="button" role="option" data-tf="${v}" class="${v === S.tf ? 'on' : ''}" aria-selected="${v === S.tf}">${l}</button>`).join('');
}
function closeTfMenu() {
  if (!tfMenuEl.classList.contains('on')) return;
  tfMenuEl.classList.remove('on');
  const b = $('#tfBadge'); if (b) b.setAttribute('aria-expanded', 'false');
}
function openTfMenu() {
  const b = $('#tfBadge'); if (!b) return;
  renderTfMenu();
  tfMenuEl.classList.add('on');
  b.setAttribute('aria-expanded', 'true');
  if (window.innerWidth <= 680 || (window.innerHeight <= 500 && window.innerWidth > window.innerHeight)) {
    tfMenuEl.style.left = ''; tfMenuEl.style.top = '';
    return;
  }
  const r = b.getBoundingClientRect(), mw = tfMenuEl.offsetWidth || 270, mh = tfMenuEl.offsetHeight || 200;
  const left = Math.min(Math.max(8, r.left), Math.max(8, innerWidth - mw - 8));
  const top = Math.min(r.bottom + 8, Math.max(8, innerHeight - mh - 8));
  tfMenuEl.style.left = left + 'px'; tfMenuEl.style.top = top + 'px';
}
function toggleTfMenu() { if (tfMenuEl.classList.contains('on')) closeTfMenu(); else openTfMenu(); }
function selectTfFromPicker(tf) {
  if (!tf || !IV[tf]) return;
  S.tf = tf; markTf(); save(); load(); updateChatCtx(); closeTfMenu();
}
$('#tfs').onclick = e => { const b = e.target.closest('button'); if (!b) return; S.tf = b.dataset.tf; markTf(); save(); load(); updateChatCtx(); closeTfMenu(); };
$('#tfBadge').onclick = e => { e.stopPropagation(); toggleTfMenu(); };
tfMenuEl.onclick = e => { const b = e.target.closest('button[data-tf]'); if (!b) return; e.stopPropagation(); selectTfFromPicker(b.dataset.tf); };
document.addEventListener('pointerdown', e => {
  if (!tfMenuEl.classList.contains('on')) return;
  if (e.target.closest('#tfMenu') || e.target.closest('#tfBadge')) return;
  closeTfMenu();
});
window.addEventListener('resize', closeTfMenu, { passive: true });
window.addEventListener('scroll', () => closeTfMenu(), true);
$('#tType').onclick = () => { const k = Object.keys(TYPES); S.type = k[(k.indexOf(S.type)+1)%k.length]; applyTheme(); };
$('#bCol').onclick = () => { const k = Object.keys(SCHEMES); S.scheme = k[(k.indexOf(S.scheme)+1)%k.length]; applyTheme(); };
$('#bTheme').onclick = () => { S.theme = S.theme === 'dark' ? 'light' : 'dark'; applyTheme(); };
$('#bTz').onclick = () => { S.tzMode = S.tzMode === 'utc' ? 'local' : 'utc'; save(); applyTheme(); updateMetaUI(); requestPaint(true); toast(S.tzMode === 'utc' ? 'Time axis: UTC' : 'Time axis: Local'); };
// NEW 2 + 7: Warm toggle and keyboard shortcuts (W warm, F focus, [ ] timeframe)
$('#bWarm').onclick = () => { S.comfort = !S.comfort; applyTheme(); toast(S.comfort ? 'Warm mode on' : 'Warm mode off'); };
document.addEventListener('keydown', e => {
  if (TA && TA.handleKeyDown(e)) return;
  if (e.ctrlKey || e.metaKey || e.altKey || (e.target.closest && e.target.closest('input,textarea,select,[contenteditable]'))) return;
  if (e.key === 'Escape') {
    const sm = $('#setupModal'); if (sm) sm.classList.remove('on');
    closeTfMenu();
    setDrawer(false); const hud = $('#fpTapHud'); if (hud) hud.classList.remove('on');
    return;
  }
  const k = e.key.toLowerCase();
  if (k === 'w') $('#bWarm').click();
  else if (k === 'd') { const b = $('#bDock'); if (b) b.click(); }
  else if (k === 'f') { const p = $('#bPanels'); if (p) p.click(); }
  else if (k === 'p') { if (typeof setMasterFootprint === 'function') setMasterFootprint(!S.fp); }
  else if (k === '[' || k === ']') {
    const b = [...document.querySelectorAll('#tfs button')], i = b.findIndex(x => x.classList.contains('on')), n = b[i + (k === ']' ? 1 : -1)];
    if (n) n.click();
  }
});
for (const [id, k] of [['#tVol','vol'],['#tMacd','macd'],['#tRsi','rsi'],['#tBoll','boll'],['#tVwap','vwap']]) $(id).onclick = () => { S[k] = !S[k]; applyTheme(); };
$('#tRisk').onclick = () => { S.risk = !S.risk; applyTheme(); if (S.risk) riskIntelActivate(false); if (S.risk && S.hidePanels) { S.hidePanels = false; applyTheme(); } };
$('#bRiskClose') && ($('#bRiskClose').onclick = () => { S.risk = false; applyTheme(); });
$('#tSmc').onclick = () => { S.smc = !S.smc; applyTheme(); };
$('#bAuto').onclick = () => {
  stopPanInertia();
  V.yman = false; V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
  if (S.fp) { V.fpFollow = true; V.fpUserAt = 0; syncFpLiveUI(); }
  render();
};
$('#bFit').onclick = resetView;
$('#fpLiveBtn') && ($('#fpLiveBtn').onclick = () => resumeFpFollow());
function resetView() { stopPanInertia(); V.yman = false; V.off = 8; S.bw = 8.5; V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0; if (S.fp) applyResponsiveFpDefaults(); save(); render(); }

$('#sym').onchange = e => { let s = e.target.value.trim().toUpperCase().replace(/[^A-Z0-9]/g, ''); if (!s) return; if (!/(USDT|USDC|BUSD)$/.test(s)) s += 'USDT'; switchSymbol(s); e.target.blur(); };
function switchSymbol(s) { S.sym = s; $('#sym').value = s; SMC_CACHE.k = ''; save(); load(); renderMovers(); updateChatCtx(); if (innerWidth <= 1099) setDrawer(false); }
function jumpToChart(sym, tf) {
  const targetTf = tf && IV[tf] ? tf : S.tf, changed = (sym && sym !== S.sym) || (targetTf !== S.tf);
  if (sym) S.sym = sym; S.tf = targetTf;
  $('#sym').value = S.sym; markTf(); SMC_CACHE.k = ''; save(); renderMovers();
  if (innerWidth <= 1099) setDrawer(false);
  updateChatCtx();
  if (changed || !loadOk) load(); else render();
}

// ---------------- Phase 4–5: mobile deck, tabs, dialogs, icons, SR summary ----------------
// Generic panel states: loading / empty / error / stale / offline.
function setPanelState(el, state, message) {
  if (!el) return;
  const kind = state === 'ready' ? '' : state;
  const cur = el.querySelector(':scope > .panel-state');
  if (state === 'ready') {
    if (el.dataset.state) delete el.dataset.state;
    el.removeAttribute('aria-busy');
    if (cur) cur.remove();
    return;
  }
  const text = message || (state === 'loading' ? 'Loading…' : state === 'error' ? 'Unavailable right now.' : state === 'offline' ? 'Offline — reconnecting…' : state === 'stale' ? 'Showing stale data — refreshing…' : 'Nothing here yet.');
  if (el.dataset.state === kind && cur && cur.dataset.kind === kind && cur.textContent !== text) {
    cur.textContent = text;
  } else if (!cur || el.dataset.state !== kind) {
    el.dataset.state = kind;
    if (kind === 'loading') el.setAttribute('aria-busy', 'true'); else el.removeAttribute('aria-busy');
    const box = cur || document.createElement('div');
    box.className = 'panel-state';
    box.dataset.kind = kind;
    box.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    box.textContent = text;
    if (!cur) el.prepend(box);
  }
}
function syncOnlineState() {
  const off = navigator.onLine === false;
  document.documentElement.classList.toggle('is-offline', off);
  const b = $('#offlineBanner'); if (b) { b.hidden = !off; const t = $('#stext'); if (off && t) t.textContent = 'OFFLINE'; }
  for (const sel of ['#paneMovers', '#paneDom', '#paneTape', '#sikaChatPanel', '#benMusPane', '#benVidPane', '#riskBody', '#benPqcRows', '#pulseCard', '#smcBar']) {
    const el = $(sel); if (!el) continue;
    if (off) {
      el.dataset.panelState = 'offline';
      if (sel === '#riskBody' && !el.querySelector('.risk-body-in') && !el.querySelector('#rxPos')) setPanelState(el, 'offline', 'Offline — reconnecting…');
    } else if (el.dataset.panelState === 'offline') {
      el.dataset.panelState = '';
    }
    if (sel === '#paneMovers' || sel === '#paneDom' || sel === '#paneTape') {
      if (off) setPanelState(el, 'offline', 'Offline — reconnecting…');
      else if (el.dataset.state === 'offline') setPanelState(el, 'loading', 'Reconnecting…');
    }
  }
}
window.addEventListener('online', syncOnlineState);
window.addEventListener('offline', syncOnlineState);
syncOnlineState();
function initChromeIcons() {
  const map = {
    bSetup: ['sliders', 'Chart indicators'], bPanels: ['cards', 'Focus mode'], bDeckToggle: ['cards', 'Show info cards'],
    benExpandBtn: ['expand', 'Open media dock'], benGear: ['gear', 'Adjust flag and bot'],
    bFit: ['fit', 'Reset view'], bFocusChart: ['expand', 'Expand chart'],
    benVidRefresh: ['refresh', 'Refresh search'], benVidFeedRefresh: ['refresh', 'Refresh desk feed'], benVidCoinClear: ['close', 'Remove coin filter'],
    benMusPrev: ['prev', 'Previous track'], benMusNext: ['next', 'Next track'], benMusStop: ['stop', 'Stop music'],
    benMusToggle: ['play', 'Play or pause'], taCloneBtn: ['copy', 'Duplicate drawing'],
    bCloseDrawer: ['close', 'Close dock'], benPqcClose: ['close', 'Close security panel'], sikaChatClose: ['close', 'Close Copilot'],
    bRiskClose: ['close', 'Close Risk Intel'], taBtnUndo: ['undo', 'Undo drawing'], taDelBtn: ['trash', 'Delete drawing'],
    taLockBtn: ['lock', 'Lock drawing'], deckSheetClose: ['close', 'Close info cards'],
  };
  for (const [id, [icon, label]] of Object.entries(map)) setIcon(document.getElementById(id), icon, label);
  document.querySelectorAll('button').forEach((b) => {
    if (!b.getAttribute('aria-label') && !String(b.textContent || '').trim() && b.title) b.setAttribute('aria-label', b.title);
  });
}
function syncTabIndex(group) {
  const tabs = [...group.querySelectorAll('[role="tab"]')];
  let active = tabs.findIndex((t) => t.getAttribute('aria-selected') === 'true');
  if (active < 0) active = 0;
  tabs.forEach((t, i) => { t.tabIndex = i === active ? 0 : -1; });
}
function initTabs() {
  document.querySelectorAll('[role="tablist"]').forEach(syncTabIndex);
  document.addEventListener('keydown', (e) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
    const list = e.target.closest('[role="tablist"]');
    if (!list) return;
    const tabs = [...list.querySelectorAll('[role="tab"]')].filter((t) => t.getBoundingClientRect().width > 0);
    if (!tabs.length) return;
    e.preventDefault();
    const i = Math.max(0, tabs.indexOf(e.target));
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    tabs[n].focus();
    tabs[n].click();
    syncTabIndex(list);
  });
}
function syncAriaTabs(ev) {
  const list = ev.target.closest && ev.target.closest('[role="tablist"]');
  if (!list) return;
  list.querySelectorAll('[role="tab"]').forEach((t) => {
    const on = t.classList.contains('on');
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
}
document.addEventListener('click', syncAriaTabs);
document.addEventListener('click', () => {
  if (activeDialog() || !dialogOpener) return;
  const o = dialogOpener; dialogOpener = null;
  if (o && document.contains(o) && typeof o.focus === 'function') { try { o.focus(); } catch {} }
});
const mobileMq = window.matchMedia('(max-width: 680px)');
const compactDeckMq = window.matchMedia('(max-width: 999px)');
const landscapePhoneMq = window.matchMedia('(max-height: 500px) and (orientation: landscape)');
function compactDeckPortrait() { return compactDeckMq.matches && !landscapePhoneMq.matches; }
function syncDeckSheetAria() {
  const deck = $('#panelDeck'); if (!deck) return;
  const open = document.documentElement.classList.contains('deck-sheet-open');
  const tab = deck.dataset.mobileTab || 'pulse';
  const tp = $('#tPulse'), ts = $('#tSmc');
  if (tp) tp.setAttribute('aria-expanded', String(open && tab === 'pulse'));
  if (ts) ts.setAttribute('aria-expanded', String(open && tab === 'smc'));
}
function setMobileDeckTab(tab) {
  const deck = $('#panelDeck'); if (!deck) return;
  const t = ['pulse', 'smc', 'media'].includes(tab) ? tab : 'pulse';
  deck.dataset.mobileTab = t;
  document.querySelectorAll('#deckMobileTabs [data-deck-tab]').forEach((b) => {
    const on = b.dataset.deckTab === t;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', String(on));
    b.tabIndex = on ? 0 : -1;
  });
  syncDeckSheetAria();
}
function setDeckSheet(open, tab) {
  const next = !!open && compactDeckPortrait();
  if (tab) setMobileDeckTab(tab);
  // Single-sheet rule: opening the Deck sheet closes the Unified Dock sheet.
  if (next && DOCK_OPEN) closeDock();
  document.documentElement.classList.toggle('deck-sheet-open', next);
  const btn = $('#deckSheetBg');
  if (btn) btn.setAttribute('aria-hidden', String(!next));
  if (next && S.hidePanels) { S.hidePanels = false; applyTheme(); }
  syncDeckSheetAria();
}
setMobileDeckTab('pulse');
$('#deckMobileTabs') && $('#deckMobileTabs').addEventListener('click', (e) => {
  const b = e.target.closest('[data-deck-tab]'); if (b) setMobileDeckTab(b.dataset.deckTab);
});
$('#deckSheetClose') && ($('#deckSheetClose').onclick = () => setDeckSheet(false));
$('#deckSheetBg') && $('#deckSheetBg').addEventListener('click', () => setDeckSheet(false));
$('#bDeckToggle') && ($('#bDeckToggle').onclick = () => {
  const open = document.documentElement.classList.toggle('deck-mobile-open');
  $('#bDeckToggle').setAttribute('aria-expanded', String(open));
});
window.addEventListener('resize', () => { if (!compactDeckPortrait() && document.documentElement.classList.contains('deck-sheet-open')) setDeckSheet(false); }, { passive: true });
$('#benBar') && $('#benBar').addEventListener('click', (e) => {
  if (!compactDeckMq.matches || landscapePhoneMq.matches || document.documentElement.classList.contains('deck-sheet-open') || e.target.closest('button')) return;
  setDeckSheet(true, 'media');
});

// Dialog focus trap, Escape restore and the shortcuts sheet.
let dialogOpener = null;
document.addEventListener('click', (e) => { const b = e.target.closest && e.target.closest('button'); if (b && !activeDialog()) dialogOpener = b; }, true);
function activeDialog() {
  const open = [...document.querySelectorAll('.modal-bg.on, #benPqcSheet:not([hidden])')];
  return open[open.length - 1] || null;
}
function openShortcuts() {
  dialogOpener = document.activeElement;
  const m = $('#shortcutsModal');
  const grid = $('#shortcutGrid');
  if (grid && !grid.children.length) {
    const rows = [['Focus mode', 'F'], ['Warm mode', 'W'], ['Dock', 'D'], ['Footprint', 'P'], ['Timeframe', '[ / ]'], ['Shortcuts', '?'], ['Escape dialogs', 'Esc']];
    grid.innerHTML = rows.map(([k, v]) => `<span>${esc(k)}</span><kbd>${esc(v)}</kbd>`).join('');
  }
  if (m) { m.classList.add('on'); setTimeout(() => { const f = m.querySelector('button, [tabindex]'); if (f) f.focus(); }, 30); }
  const b = $('#bCloseShortcuts'); if (b) b.setAttribute('aria-label', 'Close shortcuts');
}
function closeShortcuts() {
  const m = $('#shortcutsModal'); if (!m) return;
  m.classList.remove('on');
  if (dialogOpener && typeof dialogOpener.focus === 'function') { try { dialogOpener.focus(); } catch {} }
  dialogOpener = null;
}
$('#bCloseShortcuts') && ($('#bCloseShortcuts').onclick = closeShortcuts);
$('#sikaInfoBtn') && ($('#sikaInfoBtn').onclick = () => {
  const n = $('#sikaPanelNote'), b = $('#sikaInfoBtn'); if (!n) return;
  const open = n.classList.toggle('open');
  if (b) { b.setAttribute('aria-expanded', String(open)); b.classList.toggle('on', open); }
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (document.documentElement.classList.contains('deck-sheet-open')) { setDeckSheet(false); return; }
    const m = $('#shortcutsModal');
    if (m && m.classList.contains('on')) { closeShortcuts(); return; }
    const d = activeDialog();
    if (d) {
      if (d.id === 'benPqcSheet') { const c = $('#benPqcClose'); if (c) c.click(); }
      else d.classList.remove('on');
      if (dialogOpener && typeof dialogOpener.focus === 'function') { try { dialogOpener.focus(); } catch {} }
      dialogOpener = null;
    }
    return;
  }
  if (e.key === 'Tab') {
    const d = activeDialog(); if (!d) return;
    const f = [...d.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter((el) => !el.disabled && el.getBoundingClientRect().width > 0);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
  if (e.key === '?') {
    if (e.target.closest && e.target.closest('input,textarea,select,[contenteditable]')) return;
    e.preventDefault(); openShortcuts();
  }
});
document.addEventListener('focusin', (e) => {
  if (e.target.closest && e.target.closest('.modal-bg.on, #benPqcSheet:not([hidden])')) { dialogOpener = dialogOpener || document.activeElement; }
}, true);

function updateSrSummary() {
  const el = $('#srChart'); if (!el) return;
  const smc = S.showCenter ? smcData() : null;
  const trend = smc ? (smc.sw.latest.trend === 1 ? 'up' : smc.sw.latest.trend === -1 ? 'down' : 'sideways') : 'hidden';
  const mode = S.fp ? 'Footprint' : (S.centerTab === 'ta' ? 'Candles + TA' : 'Candles + SMC');
  const pct = Number(meta.pct24h || 0);
  el.textContent = `${S.sym} ${S.tf}, last ${fp(meta.last)}, 24 hour ${pct >= 0 ? 'up' : 'down'} ${intlNum(Math.abs(pct), 2)} percent, ${mode}, SMC trend ${trend}.`;
}
setInterval(updateSrSummary, 1200);

initChromeIcons();
initTabs();

function refreshAll() {
  if (!getApiKey()) return;
  load(); fetchMovers();
  updateChatCtx();
  loadRiskStatus();
  if ($('#sikaChatPanel') && $('#sikaChatPanel').classList.contains('on')) loadChatHistory(true);
}
function modelLabel() { return 'btc_lord'; }
function updateChatCtx() {
  globalThis.SikaChartContext = { symbol: S.sym || '', tf: S.tf || '' };
  const symEl = $('#sikaCtxChart');
  if (symEl) symEl.innerHTML = `Chart <b>${esc(S.sym || '--')} · ${esc(S.tf || '--')}</b>`;
  riApplyWeatherStatus(RI.cache.weather);
}
function scrollChatBottom(force) {
  const box = $('#sikaChatMsgs'); if (!box) return;
  const near = box.scrollHeight - box.scrollTop - box.clientHeight < 140;
  if (force || near) box.scrollTop = box.scrollHeight;
  const jump = $('#sikaChatJump'); if (jump) jump.hidden = near;
}
function syncChatJump() { const box = $('#sikaChatMsgs'), jump = $('#sikaChatJump'); if (!box || !jump) return; jump.hidden = box.scrollHeight - box.scrollTop - box.clientHeight < 140; }
function renderChatHistory() {
  const box = $('#sikaChatMsgs');
  box.innerHTML = '';
  if (!CHAT_HISTORY.length) {
    const empty = document.createElement('div');
    empty.style.cssText = 'color:var(--mut);font-size:12px;line-height:1.5;padding:10px 4px;text-align:center';
    empty.textContent = 'Ask btc_lord about the current chart, its selected timeframe, the Core Watchlist, stored Judge verdicts, BTC regime or exposure. It reads compact facts only and cannot trade.';
    box.appendChild(empty);
    return;
  }
  for (const m of CHAT_HISTORY) appendChatMessage(m.role, m.text, m, true);
  scrollChatBottom(true);
}
function appendChatMessage(role, text, meta, isHistory) {
  const box = $('#sikaChatMsgs');
  const isUser = role === 'user';
  const wrap = document.createElement('div');
  wrap.className = `sika-msg ${isUser ? 'user' : 'assistant'}`;
  if (!isUser) {
    const img = document.createElement('img');
    img.className = 'sika-bubble-avatar'; img.src = '/assets/avatar.png'; img.alt = 'btc_lord';
    wrap.appendChild(img);
  }
  const bubble = document.createElement('div');
  bubble.className = 'sika-bubble' + (meta && meta.isError ? ' err' : '') + (meta && meta.whyCard ? ' sika-why-card' : '');
  if (meta && meta.whyCard) {
    const head = document.createElement('div');
    head.className = 'sika-why-head';
    const lbl = document.createElement('span');
    lbl.textContent = `Why? ${meta.chart_symbol || meta.symbol || ''}`.trim();
    const wm = document.createElement('span');
    wm.className = 'sika-why-wm'; wm.textContent = 'sika_X7';
    head.appendChild(lbl); head.appendChild(wm); bubble.appendChild(head);
  }
  const body = document.createElement('div');
  if (isUser || (meta && meta.isError)) {
    body.textContent = String(text ?? '');
    body.style.whiteSpace = 'pre-wrap';
  } else {
    body.className = 'sika-md';
    body.innerHTML = mdToHtml(meta && meta.whyCard ? riWhyCardMd(text) : text);
  }
  bubble.appendChild(body);
  if (!isUser && meta && !meta.isError) {
    const foot = document.createElement('div');
    foot.className = 'sika-msg-foot';
    const metaEl = document.createElement('div');
    metaEl.className = 'sika-msg-meta';
    const sym = meta.chart_symbol || meta.symbol;
    if (sym) {
      const chip = document.createElement('span'); chip.className = 'sika-chip';
      chip.textContent = meta.interval ? `${sym} · ${meta.interval}` : String(sym);
      metaEl.appendChild(chip);
    }
    if (meta.whyCard && meta.web_usage) {
      const u = meta.web_usage;
      const used = Number.isFinite(Number(u.used)) ? Number(u.used) : 0;
      const cap = Number.isFinite(Number(u.daily_cap)) ? Number(u.daily_cap) : 25;
      const tv = document.createElement('span');
      tv.className = 'sika-why-web';
      tv.textContent = `${used} of ${cap} web lookups used today`;
      tv.title = `${used} of ${cap} web lookups used today (${u.day_utc || 'UTC'}) · cached single-turn Why? card`;
      metaEl.appendChild(tv);
    }
    if (meta.whyCard && meta.cached) {
      const c = document.createElement('span'); c.className = 'sika-chip'; c.textContent = 'cached'; c.title = '60-min summary cache hit · 0 LLM tokens';
      metaEl.appendChild(c);
    }
    if (Array.isArray(meta.sources) && meta.sources.length) {
      meta.sources.slice(0, 4).forEach((s) => {
        if (!s || !/^https?:\/\//i.test(String(s.url || ''))) return;
        const a = document.createElement('a');
        a.className = 'sika-chip sika-src-chip';
        a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
        a.textContent = s.domain || s.title || 'source';
        metaEl.appendChild(a);
      });
    }
    const parts = [];
    parts.push('btc_lord');
    if (meta.ts_ms) parts.push(chatTime(meta.ts_ms));
    if (parts.length) { const t = document.createElement('span'); t.textContent = parts.join(' · '); metaEl.appendChild(t); }
    if (meta.input_tokens || meta.output_tokens) metaEl.title = `Context ${meta.context_bytes ?? 0} B · ${meta.input_tokens || 0} in / ${meta.output_tokens || 0} out tokens · ${meta.requests || 1} request(s)`;
    const actions = document.createElement('div');
    actions.style.cssText = 'display:flex;gap:6px;align-items:center';
    if (meta.audio_url) {
      const play = document.createElement('button');
      play.type = 'button'; play.className = 'sika-copy'; play.textContent = 'Play'; play.title = 'Play voice reply';
      play.onclick = () => playVoiceUrl(meta.audio_url);
      actions.appendChild(play);
    } else if (!meta.whyCard) {
      const speak = document.createElement('button');
      speak.type = 'button'; speak.className = 'sika-copy'; speak.textContent = 'Speak'; speak.title = 'Speak reply';
      speak.onclick = async () => {
        if (meta.tts_urls && meta.tts_urls.length) { playVoiceSequence(meta.tts_urls); return; }
        if (meta.tts_url) { playVoiceUrl(meta.tts_url); return; }
        const urls = await fetchSpokenReply((meta && meta.voice_script) || text, speak);
        if (urls && urls.length) { meta.tts_urls = urls; meta.tts_url = urls[0]; speak.textContent = 'Replay'; speak.title = 'Replay spoken reply'; }
      };
      actions.appendChild(speak);
    }
    const copy = document.createElement('button');
    copy.type = 'button'; copy.className = 'sika-copy'; copy.textContent = 'Copy'; copy.title = 'Copy reply';
    copy.onclick = async () => {
      try { await navigator.clipboard.writeText(String(text ?? '')); copy.textContent = 'Copied'; setTimeout(() => { copy.textContent = 'Copy'; }, 1200); }
      catch { copy.textContent = 'Failed'; }
    };
    actions.appendChild(copy);
    if (meta.whyCard) {
      const share = document.createElement('button');
      share.type = 'button'; share.className = 'sika-copy'; share.textContent = 'Share'; share.title = 'Share Why? card';
      share.onclick = async () => {
        const payload = `Why ${sym || ''}? — sika_X7\n${String(text ?? '')}\nResearch context only — not a trade signal.`;
        try {
          if (navigator.share) await navigator.share({ title: `sika_X7 · ${sym || 'Why?'}`, text: payload });
          else { await navigator.clipboard.writeText(payload); toast('Why? card copied to clipboard'); }
        } catch (err) {
          if (!err || err.name !== 'AbortError') { try { await navigator.clipboard.writeText(payload); toast('Why? card copied'); } catch {} }
        }
      };
      actions.appendChild(share);
    }
    foot.appendChild(metaEl); foot.appendChild(actions); bubble.appendChild(foot);
  }
  if (!isUser && meta && meta.isError) {
    const retry = document.createElement('button');
    retry.type = 'button'; retry.className = 'sika-copy sika-retry'; retry.textContent = 'Retry';
    retry.onclick = () => { if (CHAT_LAST_ASK) sendChat(CHAT_LAST_ASK); };
    bubble.appendChild(retry);
  }
  wrap.appendChild(bubble);
  box.appendChild(wrap);
  if (!isHistory) scrollChatBottom(true);
  return body;
}
function chatModelLabel() {
  const el = $('#sikaChatModel');
  if (el) el.textContent = 'btc_lord';
}
async function loadChatHistory(force = false) {
  if (!getApiKey() || (CHAT_LOADED && !force)) return;
  try {
    const h = await apiGet('/chat/history');
    CHAT_HISTORY = Array.isArray(h.messages) ? h.messages : [];
    chatModelLabel(h.model_slug || h.model);
    renderChatHistory();
    CHAT_LOADED = true;
  } catch (err) {
    if (err.message !== 'API key required') toast(`Chat history failed: ${err.message}`);
  }
}
function autoGrowChat() {
  const inp = $('#sikaChatInput'); if (!inp) return;
  inp.style.height = 'auto'; inp.style.height = Math.min(inp.scrollHeight, 120) + 'px';
}
function syncKeyboardInset() {
  const vv = window.visualViewport;
  const inset = vv ? Math.max(0, window.innerHeight - vv.height - vv.offsetTop) : 0;
  document.documentElement.style.setProperty('--kb-offset', Math.round(inset) + 'px');
}
if (window.visualViewport) {
  window.visualViewport.addEventListener('resize', syncKeyboardInset, { passive: true });
  window.visualViewport.addEventListener('scroll', syncKeyboardInset, { passive: true });
}
window.addEventListener('orientationchange', () => setTimeout(syncKeyboardInset, 250), { passive: true });
function syncPulseDockHint() {
  const tp = $('#tPulse'); if (tp) tp.title = 'Toggle Order Flow Pulse card';
}
window.addEventListener('resize', syncPulseDockHint, { passive: true });

// ---------------- Unified right dock (Copilot · Videos · Music · Markets · Book · Tape) ----------------
let DOCK_OPEN = false, DOCK_TAB = 'copilot', DOCK_SNAP = 'half';
const DOCK_TABS = ['copilot', 'videos', 'music', 'markets', 'book', 'tape'];
const normDockTab = t => DOCK_TABS.includes(t) ? t : 'copilot';
function dockSheetHeights() {
  if (window.innerWidth <= 680) {
    // Phone sheet is a fixed overlay sitting just above the bottom toolbar.
    const vh = Math.max(160, window.innerHeight || 640);
    const avail = Math.max(100, vh - 60);
    const peek = Math.min(54, avail);
    const half = Math.max(peek, Math.min(Math.round(avail * 0.5), avail));
    const full = Math.max(peek, Math.min(Math.round(vh * 0.82), avail));
    return { peek, half, full };
  }
  const ws = document.querySelector('.workspace');
  const wsH = Math.max(120, ws ? ws.clientHeight : window.innerHeight);
  const avail = Math.max(80, wsH - 8);
  const peek = Math.min(54, avail);
  const half = Math.max(peek, Math.min(Math.round(avail * 0.5), Math.max(peek, avail - 90)));
  const full = Math.max(half, avail - 70);
  return { peek, half, full: Math.max(peek, Math.min(full, avail)) };
}
function applyDockSheetSize() {
  const d = $('#drawer'); if (!d) return;
  if (DOCK_OPEN && window.matchMedia('(max-width: 1099px)').matches) {
    const hs = dockSheetHeights();
    d.style.setProperty('--sheet-h', (hs[DOCK_SNAP] || hs.half) + 'px');
  } else if (!window.matchMedia('(max-width: 1099px)').matches) {
    d.style.removeProperty('--sheet-h');
  }
}
function setDockSnap(snap) {
  DOCK_SNAP = ['peek', 'half', 'full'].includes(snap) ? snap : 'half';
  const d = $('#drawer'); if (d) d.dataset.snap = DOCK_SNAP;
  document.documentElement.dataset.dockSnap = DOCK_SNAP;
  const rz = $('#dockResize');
  if (rz) rz.setAttribute('aria-valuetext', `Sheet ${DOCK_SNAP}`);
  applyDockSheetSize();
}
function initCopilotTab(opts) {
  updateChatCtx();
  if (!opts || !opts.skipHistory) loadChatHistory();
  loadRiskStatus();
  loadVoiceStatus().catch(() => {});
  syncVoiceControls();
  if (VOICE_PREFS.autoSpeak) apiFetch('/api/voice/warm', { method: 'POST' }).catch(() => {});
}
function setDockTab(tab, opts = {}) {
  tab = normDockTab(tab);
  const prevOpen = DOCK_OPEN, prevTab = DOCK_TAB;
  DOCK_TAB = tab;
  DOCK_OPEN = true;
  const root = document.documentElement;
  root.classList.add('dock-open');
  root.dataset.dockTab = tab;
  // Single-sheet rule: the Unified Dock and the Deck sheet never stack.
  if (root.classList.contains('deck-sheet-open')) setDeckSheet(false);
  const dock = $('#drawer');
  if (dock) {
    dock.classList.add('on');
    dock.dataset.tab = tab;
    if (!dock.dataset.snap) dock.dataset.snap = DOCK_SNAP;
  }
  if (!prevOpen) setDockSnap(DOCK_SNAP || 'half'); else applyDockSheetSize();
  if (tab === 'copilot' && window.matchMedia('(max-width: 680px)').matches) setDockSnap('full');
  document.querySelectorAll('#drawerTabs [data-dock-tab]').forEach((b) => {
    const on = b.dataset.dockTab === tab;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', String(on));
  });
  document.querySelectorAll('[data-dock-pane]').forEach((p) => {
    const on = p.dataset.dockPane === tab;
    p.classList.toggle('on', on);
    p.setAttribute('aria-hidden', String(!on));
  });
  const chatPane = $('#sikaChatPanel'); if (chatPane) chatPane.classList.toggle('on', tab === 'copilot');
  const fab = $('#sikaChatFab'); if (fab) fab.setAttribute('aria-expanded', String(tab === 'copilot'));
  const bd = $('#bDock'); if (bd) bd.classList.add('acc-on');
  const bm = $('#bMovers'); if (bm) bm.classList.toggle('gold-on', tab === 'markets');
  if (typeof syncAppScrollable === 'function') syncAppScrollable();
  const changed = !prevOpen || prevTab !== tab;
  if (tab === 'copilot') {
    initCopilotTab(opts);
  } else if (tab === 'videos' || tab === 'music') {
    try { globalThis.SikaBenCard && globalThis.SikaBenCard.setMode && globalThis.SikaBenCard.setMode(tab); } catch (e) { /* ignore */ }
  } else if (changed) {
    if (tab === 'markets') { if (!movers.length) fetchMovers(); renderMoversUI(); }
    else if (tab === 'book') { renderDepthUI(); sendDemand(); }
    else if (tab === 'tape') renderTapeUI();
  }
  requestAnimationFrame(() => { if (typeof requestPaint === 'function') requestPaint(true); });
}
function closeDock() {
  DOCK_OPEN = false;
  const root = document.documentElement;
  root.classList.remove('dock-open');
  const dock = $('#drawer');
  if (dock) { dock.classList.remove('on'); dock.style.removeProperty('--sheet-h'); }
  document.querySelectorAll('[data-dock-pane]').forEach((p) => {
    p.classList.remove('on');
    p.setAttribute('aria-hidden', 'true');
  });
  const chatPane = $('#sikaChatPanel'); if (chatPane) chatPane.classList.remove('on');
  const fab = $('#sikaChatFab'); if (fab) fab.setAttribute('aria-expanded', 'false');
  const bd = $('#bDock'); if (bd) bd.classList.remove('acc-on');
  const bm = $('#bMovers'); if (bm) bm.classList.remove('gold-on');
  requestAnimationFrame(() => { if (typeof requestPaint === 'function') requestPaint(true); });
}
function openChat(prefill, opts) {
  setDockTab('copilot', opts || {});
  if (prefill) {
    const inp = $('#sikaChatInput');
    inp.value = String(prefill);
    autoGrowChat();
    setTimeout(() => { try { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); } catch {} }, 40);
  }
  const box = $('#sikaChatMsgs');
  if (box) box.scrollTop = box.scrollHeight;
}
function closeChat() {
  cancelVoice();
  closeDock();
}
$('#drawerTabs') && $('#drawerTabs').addEventListener('click', e => {
  const b = e.target.closest('[data-dock-tab]');
  if (!b) return;
  const tab = normDockTab(b.dataset.dockTab);
  if (tab === 'copilot') openChat(); else setDockTab(tab);
});
(function initDockResize() {
  const handle = $('#dockResize'), dock = $('#drawer');
  if (!handle || !dock) return;
  const isMobile = () => window.matchMedia('(max-width: 1099px)').matches;
  let drag = null;
  const cycleSnap = () => {
    const order = ['peek', 'half', 'full'];
    setDockSnap(order[(order.indexOf(DOCK_SNAP) + 1) % order.length]);
  };
  handle.addEventListener('pointerdown', e => {
    if (!DOCK_OPEN) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    try { handle.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    const hs = dockSheetHeights();
    drag = isMobile()
      ? { mode: 'sheet', y: e.clientY, moved: false, curH: null, startH: dock.getBoundingClientRect().height || hs[DOCK_SNAP] || hs.half, minH: hs.peek, maxH: hs.full }
      : { mode: 'desk', x: e.clientX, w: dock.getBoundingClientRect().width || S.dockW || 420, moved: false, wCur: null };
    handle.classList.add('dragging');
  });
  handle.addEventListener('pointermove', e => {
    if (!drag) return;
    if (drag.mode === 'desk') {
      if (Math.abs(e.clientX - drag.x) > 1) drag.moved = true;
      const w = Math.round(clamp(drag.w - (e.clientX - drag.x), 320, 560));
      drag.wCur = w;
      const appEl = document.querySelector('.app'); if (appEl) appEl.style.setProperty('--dock-saved-w', w + 'px');
    } else {
      const dy = drag.y - e.clientY;
      if (Math.abs(dy) > 3) drag.moved = true;
      const h2 = Math.round(clamp(drag.startH + dy, drag.minH, drag.maxH));
      drag.curH = h2;
      dock.style.setProperty('--sheet-h', h2 + 'px');
    }
  });
  const finish = e => {
    if (!drag) return;
    const d = drag; drag = null;
    handle.classList.remove('dragging');
    try { handle.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    if (d.mode === 'desk') {
      if (d.moved && d.wCur != null) {
        S.dockW = d.wCur;
        save();
        const appEl = document.querySelector('.app'); if (appEl) appEl.style.setProperty('--dock-saved-w', S.dockW + 'px');
      }
    } else {
      if (!d.moved) { dock.style.removeProperty('--sheet-h'); return; }
      const hs = dockSheetHeights();
      const height = d.curH != null ? d.curH : dock.getBoundingClientRect().height;
      const near = [['peek', Math.abs(height - hs.peek)], ['half', Math.abs(height - hs.half)], ['full', Math.abs(height - hs.full)]]
        .sort((a, b) => a[1] - b[1])[0][0];
      setDockSnap(near);
    }
  };
  handle.addEventListener('pointerup', finish);
  handle.addEventListener('pointercancel', finish);
  handle.addEventListener('click', () => { if (!DOCK_OPEN || !isMobile()) return; cycleSnap(); });
  handle.addEventListener('keydown', e => {
    if (!DOCK_OPEN) return;
    if (isMobile()) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); cycleSnap(); }
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const cur = S.dockW || Math.round(dock.getBoundingClientRect().width) || 420;
      S.dockW = Math.round(clamp(cur + (e.key === 'ArrowLeft' ? 24 : -24), 320, 560));
      save();
      const appEl = document.querySelector('.app'); if (appEl) appEl.style.setProperty('--dock-saved-w', S.dockW + 'px');
    }
  });
})();
window.addEventListener('resize', () => { applyDockSheetSize(); measureCvRect(); }, { passive: true });
window.addEventListener('scroll', measureCvRect, { passive: true, capture: true });
globalThis.SikaDock = {
  openTab(tab) { const t = normDockTab(tab); if (t === 'copilot') openChat(); else setDockTab(t); },
  close() { closeDock(); },
  getTab() { return DOCK_OPEN ? DOCK_TAB : ''; },
  isOpen() { return DOCK_OPEN; },
  setSnap(snap) { setDockSnap(snap); },
};
async function clearChat() {
  if (CHAT_BUSY) return;
  cancelVoice();
  try {
    await apiPost('/chat/clear');
    CHAT_HISTORY = [];
    CHAT_LOADED = true;
    stopVoicePlayback();
    revokeVoiceUrls();
    renderChatHistory();
    toast('btc_lord chat cleared');
  } catch (err) { if (err.message !== 'API key required') toast(`Clear failed: ${err.message}`); }
}
function playVoiceUrl(url) {
  try {
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll('tts');
    stopVoicePlayback();
    VOICE_PLAY.queue = url ? [url] : [];
    playNextVoice();
  } catch { toast('Voice playback failed'); }
}
function playVoiceSequence(urls) {
  stopVoicePlayback();
  VOICE_PLAY.queue = Array.isArray(urls) ? urls.slice() : (urls ? [urls] : []);
  playNextVoice();
}
function speechChunks(raw) {
  // Keep every sentence: long replies become as many TTS chunks as needed.
  const s = String(raw || '').replace(/\s+/g, ' ').trim();
  if (!s) return [];
  const CHUNK_TARGET = 300, CHUNK_MAX = 360;
  const sentences = [];
  const re = /.*?[.!?]+(?=\s|$)/g;
  let m, last = 0;
  while ((m = re.exec(s))) {
    const t = m[0].trim();
    if (t) sentences.push(t);
    last = re.lastIndex;
  }
  const tail = s.slice(last).trim();
  if (tail) sentences.push(tail);
  if (!sentences.length) sentences.push(s);
  const chunks = [];
  let cur = '', curSents = 0;
  const flush = () => { if (cur.trim()) chunks.push(cur.trim()); cur = ''; curSents = 0; };
  for (const sent of sentences) {
    const piece = sent.trim();
    if (!piece) continue;
    if (piece.length > CHUNK_MAX) {
      flush();
      let buf = '';
      for (const word of piece.split(/\s+/)) {
        if (buf && buf.length + 1 + word.length > CHUNK_TARGET) { chunks.push(buf); buf = word; }
        else buf = buf ? buf + ' ' + word : word;
      }
      if (buf) chunks.push(buf);
      continue;
    }
    if (cur && (cur.length + 1 + piece.length > CHUNK_MAX || curSents >= 4)) flush();
    cur = cur ? cur + ' ' + piece : piece;
    curSents++;
  }
  flush();
  return chunks;
}
async function fetchSpokenReply(text, btn) {
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return null; }
  const raw = String(text || '').trim();
  if (!raw) return null;
  if (raw.length > 20000) { toast('Reply too long to speak (max 20000 chars)'); return null; }
  const status = await loadVoiceStatus().catch(() => null);
  if (status && !status.tts_configured) {
    toast('Spoken replies are not configured on the server yet.');
    return null;
  }
  const chunks = speechChunks(raw);
  if (!chunks.length) { toast('Nothing to speak in that reply.'); return null; }
  const prev = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = 'Speaking…'; }
  if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll('tts');
  stopVoicePlayback();
  const token = VOICE_PLAY.token;
  const urls = [];
  try {
    for (let i = 0; i < chunks.length; i++) {
      if (token !== VOICE_PLAY.token) break;
      const j = await apiPost('/tts', { text: chunks[i], language_mode: VOICE_PREFS.language_mode, level: VOICE_PREFS.level, voice: VOICE_PREFS.voice, tone: 'steady' });
      if (token !== VOICE_PLAY.token) break;
      const v = (j && j.voice) || {};
      if (!v.audio_b64 || !v.mime) throw new Error('tts_failed');
      const url = b64AudioUrl(v.audio_b64, v.mime);
      urls.push(url);
      VOICE_PLAY.queue.push(url);
      playNextVoice();
    }
    return urls.length ? urls : null;
  } catch (err) {
    if (err.message === 'Access key required') return null;
    const hint = err.message === 'tts_unavailable' ? 'Spoken replies are not configured on the server yet.'
      : err.message === 'tts_failed' ? 'Voice synthesis failed. Check server logs or provider status.'
      : err.message === 'empty_tts_text' ? 'Nothing to speak in that reply.'
      : /Rate limited|tts_rate_limited/.test(String(err.message || '')) ? 'Voice rate limit hit — wait a minute and try again.'
      : err.message;
    toast(`btc_lord voice failed: ${hint}`);
    return null;
  } finally {
    if (btn) { btn.disabled = false; if (btn.textContent === 'Speaking…') btn.textContent = prev || 'Speak'; }
  }
}
function revokeVoiceUrls() {
  for (const u of VOICE_URLS) { try { URL.revokeObjectURL(u); } catch {} }
  VOICE_URLS.clear();
}
function b64AudioUrl(b64, mime) {
  const bin = atob(String(b64));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([bytes], { type: mime || 'audio/wav' }));
  VOICE_URLS.add(url);
  return url;
}
async function loadVoiceStatus() {
  if (!getApiKey()) return null;
  if (VOICE_STATUS) return VOICE_STATUS;
  try {
    try { VOICE_STATUS = await apiGet('/sika/status'); }
    catch { VOICE_STATUS = await apiGet('/voice/status'); }
    const mic = $('#sikaChatMic');
    if (mic) {
      const prov = VOICE_STATUS.stt_provider ? ` (${VOICE_STATUS.stt_provider})` : '';
      mic.title = VOICE_STATUS.stt_configured
        ? (VOICE_STATUS.tts_configured ? `Voice input${prov} + spoken replies (click to start, click to stop)` : `Voice input${prov} (spoken replies not configured)`)
        : 'Voice input is unavailable on the server right now.';
    }
    const vs = $('#sikaVoice');
    if (vs && Array.isArray(VOICE_STATUS.voices) && VOICE_STATUS.voices.length) {
      const current = VOICE_PREFS.voice || 'male';
      vs.replaceChildren(...VOICE_STATUS.voices.map(v => {
        const opt = document.createElement('option');
        opt.value = v.id || 'male';
        opt.textContent = v.label || (v.id === 'male' ? 'Male' : String(v.id || '').replace(/_/g, ' '));
        return opt;
      }));
      if ([...vs.options].some(o => o.value === current)) vs.value = current;
      else VOICE_PREFS.voice = vs.value;
    }
    syncVoiceControls();
    if (VOICE_STATUS.speech_url_configured === false) {
      setSpeechStatusText('Speech URL not configured', 'bad');
    } else if (VOICE_STATUS.tts_configured) {
      setSpeechStatusText(`Speech ready${VOICE_STATUS.tts_provider ? ' · ' + VOICE_STATUS.tts_provider : ''}`, 'ok');
    } else {
      setSpeechStatusText('Speech offline', 'bad');
    }
  } catch { VOICE_STATUS = null; }
  return VOICE_STATUS;
}
function pickAudioMime() {
  if (typeof MediaRecorder === 'undefined') return '';
  const opts = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
  for (const m of opts) {
    try { if (!MediaRecorder.isTypeSupported || MediaRecorder.isTypeSupported(m)) return m; } catch {}
  }
  return '';
}
function resetMicUi() {
  const mic = $('#sikaChatMic');
  if (mic) { mic.classList.remove('rec'); mic.setAttribute('aria-pressed', 'false'); mic.disabled = false; }
  if (VOICE_TIMER) { clearTimeout(VOICE_TIMER); VOICE_TIMER = 0; }
}
function releaseMic() {
  if (VOICE_STREAM) { try { VOICE_STREAM.getTracks().forEach(t => t.stop()); } catch {} VOICE_STREAM = null; }
  VOICE_REC = null;
}
function stopVoice() {
  if (!VOICE_REC) return;
  const rec = VOICE_REC;
  resetMicUi();
  if (rec.state !== 'inactive') { try { rec.stop(); } catch {} }
}
function cancelVoice() {
  if (!VOICE_REC) return;
  VOICE_CANCEL = true;
  stopVoice();
}
async function startVoice() {
  if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.pauseAll('mic');
  stopVoicePlayback();
  if (CHAT_BUSY) { toast('Wait for btc_lord to finish answering'); return; }
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return; }
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
    toast('Voice recording is not supported in this browser'); return;
  }
  if (VOICE_STATUS && !VOICE_STATUS.stt_configured) {
    toast('Voice input is not configured on the server yet.'); return;
  }
  loadVoiceStatus().catch(() => {});
  if (!VOICE_WARMED) {
    VOICE_WARMED = true;
    if (!VOICE_STATUS || VOICE_STATUS.tts_configured) {
      apiFetch('/api/voice/warm', { method: 'POST' }).catch(() => {});
    }
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  } catch { toast('Microphone permission denied or unavailable'); return; }
  const mime = pickAudioMime();
  let rec;
  try { rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream); }
  catch { try { stream.getTracks().forEach(t => t.stop()); } catch {} toast('Could not start voice recorder'); return; }
  VOICE_STREAM = stream; VOICE_REC = rec; VOICE_CHUNKS = []; VOICE_CANCEL = false; VOICE_STARTED = Date.now();
  rec.ondataavailable = ev => { if (ev.data && ev.data.size) VOICE_CHUNKS.push(ev.data); };
  rec.onerror = () => { VOICE_CANCEL = true; toast('Voice recording failed'); releaseMic(); resetMicUi(); };
  rec.onstop = () => {
    const chunks = VOICE_CHUNKS.slice(); VOICE_CHUNKS = [];
    const type = rec.mimeType || mime || 'audio/webm';
    const secs = Math.max(1, Math.round((Date.now() - VOICE_STARTED) / 1000));
    releaseMic(); resetMicUi();
    if (VOICE_CANCEL) { VOICE_CANCEL = false; return; }
    if (!chunks.length) { toast('No audio recorded'); return; }
    sendVoice(new Blob(chunks, { type }), secs).catch(err => toast(`Voice failed: ${err.message || err}`));
  };
  const mic = $('#sikaChatMic');
  if (mic) { mic.classList.add('rec'); mic.setAttribute('aria-pressed', 'true'); }
  rec.start(250);
  VOICE_TIMER = setTimeout(() => { if (VOICE_REC) { toast('60s limit reached — sending voice note'); stopVoice(); } }, 60000);
  toast('Listening… tap the mic again to stop');
}
async function sendVoice(blob, secs) {
  if (VOICE_BUSY || CHAT_BUSY) return;
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return; }
  const maxBytes = (VOICE_STATUS && VOICE_STATUS.max_upload_bytes) || 10000000;
  if (blob.size > maxBytes) { toast(`Voice note too large (max ${Math.round(maxBytes / 1000000)} MB)`); return; }
  VOICE_BUSY = true; CHAT_BUSY = true;
  const sendBtn = $('#sikaChatSend'), micBtn = $('#sikaChatMic'), box = $('#sikaChatMsgs');
  sendBtn.disabled = true; if (micBtn) micBtn.disabled = true;
  if (!CHAT_HISTORY.length) box.innerHTML = '';
  const userMsg = { role: 'user', text: `Voice note (${secs}s)`, ts_ms: Date.now(), symbol: S.sym, interval: S.tf, voice: true };
  CHAT_HISTORY.push(userMsg);
  const userBody = appendChatMessage('user', userMsg.text, userMsg);
  const typing = document.createElement('div');
  typing.className = 'sika-msg assistant'; typing.id = 'sikaChatTyping';
  typing.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>btc_lord is transcribing &amp; reading your voice note…</span></div></div>`;
  box.appendChild(typing); scrollChatBottom(true);
  try {
    const params = new URLSearchParams();
    const voiceSym = /^[A-Z0-9]{3,30}$/.test(String(S.sym || '')) ? S.sym : 'BTCUSDT';
    params.set('symbol', voiceSym);
    if (S.tf) { params.set('interval', S.tf); params.set('timeframe', S.tf); }
    params.set('language_mode', VOICE_PREFS.language_mode || 'gh_english');
    params.set('level', VOICE_PREFS.level || 'beginner');
    params.set('voice', VOICE_PREFS.voice || 'male');
    params.set('tone', 'steady');
    params.set('voice_enabled', 'true');
    const qs = params.toString();
    const res = await apiFetch('/api/voice/chat' + (qs ? `?${qs}` : ''), {
      method: 'POST', headers: { 'Content-Type': blob.type || 'audio/webm' }, body: blob,
    });
    let j = null; try { j = await res.json(); } catch {}
    if (!res.ok) throw new Error(errTextFromBody(j, res.status));
    const t = $('#sikaChatTyping'); if (t) t.remove();
    const transcript = String(j.transcript || '').trim() || '(no transcript)';
    userMsg.text = transcript;
    if (userBody) { userBody.textContent = transcript; userBody.style.whiteSpace = 'pre-wrap'; }
    const v = j.voice || {};
    let audioUrl = null;
    if (v.audio_b64 && v.mime) { try { audioUrl = b64AudioUrl(v.audio_b64, v.mime); } catch {} }
    if (audioUrl) playVoiceUrl(audioUrl);
    const replyText = j.reply || '(no reply)';
    const aMsg = { role: 'assistant', text: replyText, ts_ms: j.ts_ms || Date.now(), symbol: j.symbol, chart_symbol: j.chart_symbol || S.sym, interval: j.interval || S.tf, model: j.model, input_tokens: j.input_tokens, output_tokens: j.output_tokens, requests: j.requests, context_bytes: j.context_bytes, audio_url: audioUrl, mood: v.mood, voice_script: v.script };
    CHAT_HISTORY.push(aMsg);
    appendChatMessage('assistant', replyText, aMsg);
    benMediaFromChat(j);
    chatModelLabel(j.model_slug || j.model);
    CHAT_LOADED = true;
    updateChatCtx();
  } catch (err) {
    const t = $('#sikaChatTyping'); if (t) t.remove();
    if (err.message === 'Access key required') return;
    const hint = err.message === 'stt_unavailable' ? 'Voice input is not configured on the server yet.'
      : err.message === 'empty_transcript' ? "I didn't catch that — try speaking closer to the mic."
      : err.message === 'unsupported_audio_type' ? 'This browser audio format is not supported.'
      : err.message === 'audio_too_large' ? 'Voice note too large (max 10 MB).'
      : err.message === 'llm_unavailable' ? 'btc_lord chat is not configured on the server yet.'
      : err.message === 'voice_rate_limited' ? 'Voice rate limit hit — wait a minute and try again.'
      : err.message === 'chat_failed' ? 'LLM request failed. Check server logs or provider status.'
      : err.message;
    const eMsg = { role: 'assistant', text: `I couldn't answer: ${hint}`, ts_ms: Date.now(), isError: true };
    CHAT_HISTORY.push(eMsg);
    appendChatMessage('assistant', eMsg.text, eMsg);
    toast(`btc_lord voice failed: ${hint}`);
  } finally {
    VOICE_BUSY = false; CHAT_BUSY = false;
    sendBtn.disabled = false; if (micBtn) micBtn.disabled = false;
    if ($('#sikaChatPanel').classList.contains('on')) { try { $('#sikaChatInput').focus(); } catch {} }
  }
}
function benMediaFromChat(j) {
  try {
    const card = globalThis.SikaBenCard;
    if (card && j) card.attachChatPayload(j);
  } catch (e) { /* media card must never break chat */ }
}
async function sendChat(text) {
  cancelVoice();
  stopVoicePlayback();
  const msg = String(text || '').trim();
  if (!msg) { toast('Type a question for btc_lord'); return; }
  if (msg.length > 1200) { toast('Message too long (max 1200 chars)'); return; }
  if (CHAT_BUSY) return;
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return; }
  if (CHAT_ABORT) { try { CHAT_ABORT.abort(); } catch {} }
  CHAT_ABORT = new AbortController();
  CHAT_LAST_ASK = msg;
  CHAT_BUSY = true;
  const stopBtn = $('#sikaChatStop'); if (stopBtn) stopBtn.hidden = false;
  const sendBtn = $('#sikaChatSend'), inp = $('#sikaChatInput'), box = $('#sikaChatMsgs');
  sendBtn.disabled = true;
  if (!CHAT_HISTORY.length) box.innerHTML = '';
  const userMsg = { role: 'user', text: msg, ts_ms: Date.now(), symbol: S.sym, interval: S.tf };
  CHAT_HISTORY.push(userMsg);
  appendChatMessage('user', msg, userMsg);
  inp.value = ''; autoGrowChat();
  const typing = document.createElement('div');
  typing.className = 'sika-msg assistant'; typing.id = 'sikaChatTyping';
  typing.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>btc_lord is reading the chart + context…</span></div></div>`;
  box.appendChild(typing); scrollChatBottom(true);
  try {
    const chatSym = /^[A-Z0-9]{3,30}$/.test(String(S.sym || '')) ? S.sym : 'BTCUSDT';
    const body = { message: msg, symbol: chatSym, timeframe: S.tf, interval: S.tf, language_mode: VOICE_PREFS.language_mode || 'gh_english', level: VOICE_PREFS.level || 'beginner', live_price: (+meta.last > 0 ? +meta.last : undefined) };
    const j = await apiPost('/chat', body, { signal: CHAT_ABORT.signal });
    const t = $('#sikaChatTyping'); if (t) t.remove();
    const replyText = j.reply || '(no reply)';
    const aMsg = { role: 'assistant', text: replyText, ts_ms: j.ts_ms || Date.now(), symbol: j.symbol, chart_symbol: j.chart_symbol || S.sym, interval: j.interval || S.tf, model: j.model, input_tokens: j.input_tokens, output_tokens: j.output_tokens, requests: j.requests, context_bytes: j.context_bytes };
    CHAT_HISTORY.push(aMsg);
    appendChatMessage('assistant', replyText, aMsg);
    benMediaFromChat(j);
    chatModelLabel(j.model_slug || j.model);
    CHAT_LOADED = true;
    updateChatCtx();
    if (VOICE_PREFS.autoSpeak && replyText) {
      const speakBtn = [...box.querySelectorAll('.sika-msg.assistant:last-child button.sika-copy')].find(b => b.textContent === 'Speak');
      setTimeout(async () => {
        const urls = await fetchSpokenReply(replyText, null).catch(() => null);
        if (urls && urls.length) {
          aMsg.tts_urls = urls; aMsg.tts_url = urls[0];
          if (speakBtn) { speakBtn.textContent = 'Replay'; speakBtn.title = 'Replay spoken reply'; speakBtn.onclick = () => playVoiceSequence(urls); }
        }
      }, 60);
    }
  } catch (err) {
    const t = $('#sikaChatTyping'); if (t) t.remove();
    if (err.message === 'Access key required') { CHAT_BUSY = false; sendBtn.disabled = false; return; }
    if (err && (err.name === 'AbortError' || /aborted/i.test(String(err.message || '')))) {
      toast('Stopped');
      return;
    }
    const hint = err.message === 'llm_unavailable'
      ? 'btc_lord chat is not configured on the server yet.'
      : err.message === 'chat_failed' ? 'LLM request failed. Check server logs or provider status.' : err.message;
    const eMsg = { role: 'assistant', text: `I couldn't answer: ${hint}`, ts_ms: Date.now(), isError: true };
    CHAT_HISTORY.push(eMsg);
    appendChatMessage('assistant', eMsg.text, eMsg);
    toast(`btc_lord chat failed: ${hint}`);
  } finally {
    CHAT_BUSY = false;
    CHAT_ABORT = null;
    const stopBtn = $('#sikaChatStop'); if (stopBtn) stopBtn.hidden = true;
    sendBtn.disabled = false;
    if ($('#sikaChatPanel').classList.contains('on')) { try { inp.focus(); } catch {} }
  }
}
/* Floating btc_lord FAB: tap vs drag guard, viewport-safe clamping, edge snap
   with {edge, yPct} persisted in sikax7_v1, and gentle idle dimming. */
(function initFab() {
  const fab = $('#sikaChatFab');
  if (!fab) return;
  const GAP = 8;
  const size = () => fab.offsetWidth || 46;
  const axisReserve = () => {
    const tier = window.innerWidth <= 680 ? 62 : window.innerWidth <= 1099 ? 70 : 78;
    const cv = document.querySelector('#cv');
    const right = cv ? cv.getBoundingClientRect().right : window.innerWidth;
    return Math.max(8, window.innerWidth - (right - tier) + 4);
  };
  const topBound = () => {
    const tb = document.querySelector('.topbar');
    return (tb ? tb.getBoundingClientRect().bottom : 0) + 8;
  };
  const bottomBound = () => {
    const tw = document.querySelector('.dock-wrap');
    return window.innerHeight - (tw ? tw.offsetHeight : 0) - size() - 8;
  };
  const clampY = (y) => Math.min(Math.max(y, topBound()), Math.max(topBound(), bottomBound()));
  const place = (edge, yPct) => {
    const s = size();
    const y = clampY(Math.round(yPct * window.innerHeight));
    fab.style.left = (edge === 'left' ? GAP : Math.max(GAP, window.innerWidth - s - Math.max(GAP, axisReserve()))) + 'px';
    fab.style.right = 'auto';
    fab.style.top = y + 'px';
    fab.style.bottom = 'auto';
  };
  let curEdge = S.fabEdge || 'right';
  let curY = Number.isFinite(S.fabYPct) ? S.fabYPct : null;
  const bootPlace = () => {
    if (!fab.offsetWidth) return; // hidden (Copilot open) — CSS default stays axis-clear
    if (curY == null) {
      const r = fab.getBoundingClientRect();
      if (!S.fabEdge) curEdge = r.left < window.innerWidth / 2 ? 'left' : 'right';
      curY = Math.min(Math.max(r.top / window.innerHeight, 0.05), 0.92);
    }
    place(curEdge, curY);
  };
  bootPlace();
  let drag = null;
  let suppressClick = false;
  fab.addEventListener('pointerdown', (e) => {
    if (e.button != null && e.button !== 0) return;
    const r = fab.getBoundingClientRect();
    drag = { id: e.pointerId, x0: e.clientX, y0: e.clientY, ox: r.left, oy: r.top, moved: 0, started: false };
    try { fab.setPointerCapture(e.pointerId); } catch { /* ignore */ }
  });
  fab.addEventListener('pointermove', (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.x0;
    const dy = e.clientY - drag.y0;
    drag.moved = Math.max(drag.moved, Math.hypot(dx, dy));
    if (!drag.started && drag.moved >= 6) { drag.started = true; fab.classList.add('dragging'); }
    if (!drag.started) return;
    const s = size();
    fab.style.left = Math.min(Math.max(drag.ox + dx, GAP), window.innerWidth - s - GAP) + 'px';
    fab.style.right = 'auto';
    fab.style.top = clampY(drag.oy + dy) + 'px';
    fab.style.bottom = 'auto';
  });
  const endDrag = (e) => {
    if (!drag || (e && e.pointerId !== drag.id)) return;
    const started = drag.started;
    try { fab.releasePointerCapture(drag.id); } catch { /* ignore */ }
    drag = null;
    fab.classList.remove('dragging');
    if (!started) return; // tap: the click handler opens Copilot
    suppressClick = true;
    setTimeout(() => { suppressClick = false; }, 0);
    const r = fab.getBoundingClientRect();
    const rightX = Math.max(GAP, window.innerWidth - r.width - Math.max(GAP, axisReserve()));
    curEdge = (r.left - GAP) <= (rightX - r.left) ? 'left' : 'right';
    curY = Math.round((r.top / window.innerHeight) * 1000) / 1000;
    S.fabEdge = curEdge;
    S.fabYPct = curY;
    save();
    place(curEdge, curY);
  };
  fab.addEventListener('pointerup', endDrag);
  fab.addEventListener('pointercancel', endDrag);
  fab.addEventListener('click', () => {
    if (suppressClick) return;
    if (DOCK_OPEN && DOCK_TAB === 'copilot') closeChat(); else openChat();
  });
  window.addEventListener('resize', () => { if (curY != null) place(curEdge, curY); }, { passive: true });
  // Gently dim after 4s idle; wake on touch/pointer/key activity.
  let idle = null;
  const wake = () => {
    if (fab.classList.contains('dim')) fab.classList.remove('dim');
    clearTimeout(idle);
    idle = setTimeout(() => fab.classList.add('dim'), 4000);
  };
  ['pointermove', 'pointerdown', 'keydown', 'touchstart'].forEach((t) => window.addEventListener(t, wake, { passive: true }));
  fab.addEventListener('pointerenter', wake);
  wake();
})();
$('#sikaChatClose').onclick = closeChat;
$('#sikaChatClear').onclick = clearChat;
$('#sikaChatForm').onsubmit = e => { e.preventDefault(); sendChat($('#sikaChatInput').value); };
$('#sikaChatMic').onclick = () => { if (VOICE_REC) stopVoice(); else startVoice(); };
$('#sikaChatStop') && ($('#sikaChatStop').onclick = () => {
  if (CHAT_ABORT) { try { CHAT_ABORT.abort(); } catch {} }
  toast('Stopping…');
});
$('#sikaVoiceBtn') && ($('#sikaVoiceBtn').onclick = (e) => {
  e.stopPropagation();
  const pop = $('#sikaVoicePop'); if (!pop) return;
  const open = pop.hidden;
  pop.hidden = !open;
  $('#sikaVoiceBtn').setAttribute('aria-expanded', String(open));
});
document.addEventListener('click', (e) => {
  const pop = $('#sikaVoicePop'), btn = $('#sikaVoiceBtn');
  if (!pop || pop.hidden) return;
  if (!pop.contains(e.target) && !btn.contains(e.target)) { pop.hidden = true; btn.setAttribute('aria-expanded', 'false'); }
});
$('#sikaSuggestMore') && ($('#sikaSuggestMore').onclick = () => {
  const box = $('#sikaChatSuggest'); if (!box) return;
  const open = box.classList.toggle('expanded');
  $('#sikaSuggestMore').setAttribute('aria-expanded', String(open));
  $('#sikaSuggestMore').textContent = open ? 'Less' : 'More';
});
$('#sikaChatJump') && ($('#sikaChatJump').onclick = () => scrollChatBottom(true));
['sikaLang', 'sikaLevel', 'sikaVoice'].forEach(id => { const el = document.getElementById(id); if (el) el.onchange = applyVoiceControlChange; });
$('#sikaAutoSpeak') && ($('#sikaAutoSpeak').onclick = () => {
  VOICE_PREFS.autoSpeak = !VOICE_PREFS.autoSpeak;
  saveVoicePrefs(); syncVoiceControls();
  if (VOICE_PREFS.autoSpeak) { unlockVoiceAudio(); apiFetch('/api/voice/warm', { method: 'POST' }).catch(() => {}); }
  toast(VOICE_PREFS.autoSpeak ? 'Auto-Speak ON' : 'Auto-Speak OFF');
});
['pointerdown', 'touchstart', 'keydown'].forEach(ev => window.addEventListener(ev, unlockVoiceAudio, { capture: true, passive: true }));
$('#bSaveSpeechUrl') && ($('#bSaveSpeechUrl').onclick = saveSpeechSettings);
syncVoiceControls();
$('#sikaChatInput').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChat($('#sikaChatInput').value); }
});
$('#sikaChatInput').addEventListener('input', autoGrowChat);
$('#sikaChatMsgs') && $('#sikaChatMsgs').addEventListener('scroll', () => { syncChatJump(); }, { passive: true });
$('#sikaChatInput') && $('#sikaChatInput').addEventListener('focus', () => { setTimeout(syncKeyboardInset, 60); });
$('#sikaChatInput') && $('#sikaChatInput').addEventListener('blur', () => setTimeout(() => document.documentElement.style.setProperty('--kb-offset', '0px'), 80));
$('#sikaChatSuggest').onclick = e => {
  const b = e.target.closest('[data-ask]');
  if (!b) return;
  if (!$('#sikaChatPanel').classList.contains('on')) openChat();
  sendChat(b.dataset.ask);
};
// ---------------- Setup Modal ----------------
function openSetup(focusEma = false) { $('#setupModal').classList.add('on'); renderEmaChips(); syncFpSetupInputs(); loadVoiceStatus().catch(() => {}); syncVoiceControls(); if (focusEma) setTimeout(() => $('#emaIn').focus(), 80); }
function closeSetup() { commitVolEma(true); updateMacdCfg(); updateSmcCfg(); commitFpCfg(); $('#setupModal').classList.remove('on'); }
$('#bSetup').onclick = () => openSetup(false); $('#bEmaSheet').onclick = () => openSetup(true); $('#bCloseSetup').onclick = closeSetup;
$('#setupModal').onclick = e => { if (e.target === $('#setupModal')) closeSetup(); };

function renderEmaChips() {
  $('#emaChips').innerHTML = S.emas.map((em, idx) => { const dc = dispCol(em.c); return `<span class="chip ${em.on ? '' : 'off'}" data-idx="${idx}" style="${em.on ? `border-color:${esc(dc)}` : ''}"><span class="sw" style="background:${esc(dc)}"></span><span>EMA ${em.p}</span><span class="x" data-del="${idx}">&times;</span></span>`; }).join('');
}
function addCustomEma() {
  const raw = parseInt($('#emaIn').value, 10); if (!Number.isFinite(raw) || raw < 2 || raw > 1000) { toast('Enter EMA 2–1000'); return; }
  const ex = S.emas.find(e => e.p === raw);
  if (ex) ex.on = true;
  else { const used = new Set(S.emas.map(e => e.c)); S.emas.push({ p: raw, c: EMA_PALETTE.find(c => !used.has(c)) || EMA_PALETTE[S.emas.length % EMA_PALETTE.length], on: true }); S.emas.sort((a, b) => a.p - b.p); }
  emaVersion++; $('#emaIn').value = ''; IC.k = ''; lastLg = ''; renderEmaChips(); save(); render();
}
$('#emaAdd').onclick = addCustomEma; $('#emaIn').addEventListener('keydown', e => { if (e.key === 'Enter') addCustomEma(); });
$('#emaChips').onclick = e => {
  const del = e.target.getAttribute('data-del');
  if (del != null) { S.emas.splice(Number(del), 1); emaVersion++; IC.k = ''; lastLg = ''; renderEmaChips(); save(); render(); return; }
  const chip = e.target.closest('.chip');
  if (chip && S.emas[Number(chip.dataset.idx)]) { S.emas[Number(chip.dataset.idx)].on = !S.emas[Number(chip.dataset.idx)].on; emaVersion++; IC.k = ''; lastLg = ''; renderEmaChips(); save(); render(); }
};
$('#volEmaIn').value = S.volEma;
function commitVolEma(silent = false) {
  const v = parseInt($('#volEmaIn').value, 10);
  if (!Number.isFinite(v) || v < 2 || v > 500) { $('#volEmaIn').value = S.volEma; if (!silent) toast('Volume EMA must be 2–500'); return false; }
  if (v !== S.volEma) { S.volEma = v; IC.k = ''; save(); render(); } return true;
}
$('#volEmaIn').onchange = () => commitVolEma(false);
$('#macdFast').value = S.macdCfg[0]; $('#macdSlow').value = S.macdCfg[1]; $('#macdSig').value = S.macdCfg[2];
function updateMacdCfg() {
  const f = clamp(parseInt($('#macdFast').value, 10) || 12, 2, 200), s = clamp(parseInt($('#macdSlow').value, 10) || 26, f + 1, 400), g = clamp(parseInt($('#macdSig').value, 10) || 9, 2, 100);
  $('#macdFast').value = f; $('#macdSlow').value = s; $('#macdSig').value = g;
  if (S.macdCfg[0] !== f || S.macdCfg[1] !== s || S.macdCfg[2] !== g) { S.macdCfg = [f, s, g]; IC.k = ''; save(); render(); }
}
$('#macdFast').onchange = updateMacdCfg; $('#macdSlow').onchange = updateMacdCfg; $('#macdSig').onchange = updateMacdCfg;
$('#smcSwLen').value = S.smcCfg.sw; $('#smcItLen').value = S.smcCfg.it; $('#smcEqLen').value = S.smcCfg.eq;
function updateSmcCfg() {
  const sw = clamp(parseInt($('#smcSwLen').value, 10) || 50, 15, 150), it = clamp(parseInt($('#smcItLen').value, 10) || 5, 2, 25), eq = clamp(parseInt($('#smcEqLen').value, 10) || 3, 2, 15);
  $('#smcSwLen').value = sw; $('#smcItLen').value = it; $('#smcEqLen').value = eq;
  if (S.smcCfg.sw !== sw || S.smcCfg.it !== it || S.smcCfg.eq !== eq) { S.smcCfg = { sw, it, eq }; SMC_CACHE.k = ''; save(); render(); }
}
$('#smcSwLen').onchange = updateSmcCfg; $('#smcItLen').onchange = updateSmcCfg; $('#smcEqLen').onchange = updateSmcCfg;

// ---------------- Movers Drawer ----------------
async function fetchMovers() {
  if (!getApiKey()) return;
  const mvPane = $('#paneMovers');
  if (mvPane && !movers.length && navigator.onLine !== false) setPanelState(mvPane, 'loading', 'Loading markets…');
  try {
    const all = await apiGet('/market/movers');
    if (!Array.isArray(all)) throw new Error('Unexpected movers payload');
    movers = all.filter(x => x.symbol && x.symbol.endsWith('USDT') && +x.quoteVolume >= 10e6)
      .map(x => ({ sym: x.symbol, px: +x.lastPrice, pct: +x.priceChangePercent, qv: +x.quoteVolume }));
    moversData = movers;
    const topHot = [...movers].sort((a, b) => Math.abs(b.pct) - Math.abs(a.pct)).slice(0, 24).map(x => x.sym);
    $('#syms').innerHTML = [...new Set(['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT', ...topHot])].map(s => `<option value="${esc(s)}"></option>`).join('');
    if (mvPane) setPanelState(mvPane, movers.length ? 'ready' : 'empty', 'No markets matched.');
    renderMoversUI();
  } catch (err) {
    if (err.message === 'Access key required') return;
    const list = $('#mvList');
    if (mvPane) setPanelState(mvPane, navigator.onLine === false ? 'offline' : 'error', navigator.onLine === false ? 'Offline — reconnecting…' : 'Markets unavailable: ' + err.message);
    if (list) list.replaceChildren();
  }
}

// ---------------- Chart Data & WebSocket ----------------
const setDot = c => $('#dot').className = 'dot ' + c;
async function readErrMsg(resp) { try { const j = JSON.parse(await resp.text()); return errTextFromBody(j, resp.status); } catch { return `Request failed (HTTP ${resp.status})`; } }
async function apiGet(path) {
  const r = await apiFetch('/api' + path);
  if (!r.ok) throw new Error(await readErrMsg(r));
  return await r.json();
}
const mapK = a => {
  if (a.length >= 12) return { t: a[0], o: +a[1], h: +a[2], l: +a[3], c: +a[4], v: +a[5], qv: +a[7], tbv: a[9] != null && isFinite(+a[9]) ? +a[9] : null };
  return { t: a[0], o: +a[1], h: +a[2], l: +a[3], c: +a[4], v: +a[5], qv: a[6] != null ? +a[6] : 0, tbv: null };
};

async function syncIndicatorMemory(g = gen) {
  if (!getApiKey()) return;
  try {
    await apiGet(`/market/indicators?symbol=${encodeURIComponent(S.sym)}&interval=${encodeURIComponent(S.tf)}`);
  } catch {}
}

async function load() {
  if (!getApiKey()) { showKeyModal('Enter the session access key to load data'); return; }
  const g = ++gen;
  if (ws) { ws.onclose = null; ws.onerror = null; ws.close(); ws = null; }
  if (dws) { dws.onclose = null; dws.close(); dws = null; }
  klinesMap.clear(); fpBarsMap.clear(); fpCache.clear(); fpBars = []; tape = []; depth = { b: [], a: [] };
  fpPartialSince.clear(); FP_BF = { token: FP_BF.token + 1, barT: 0, loading: false, buffer: [] };
  meta.health = { dedupCount: 0, gapEvents: 0, invariantFailures: 0, parseErrors: 0, backfillErrors: 0, wsMarketReconnects: 0, wsPublicReconnects: 0, rateLimited: false, lastError: '', lastAggId: 0, lastMsgMs: 0 };
  clientInvFails = 0;
  setDot(''); noMore = false; lastMsgTs = 0; loadOk = false;
  clearTimeout(RT); STALE = false; document.documentElement.classList.remove('is-stale');
  { const cc = cacheGet(); // NEW 9: show the last known chart instantly, then refresh it
    if (cc && cc.length > 30) {
      candles = cc.map(a => ({ t: a[0], o: a[1], h: a[2], l: a[3], c: a[4], v: a[5], qv: a[6], tbv: a[7] }));
      klinesMap = new Map(candles.map(c => [c.t, c])); rebuildCandles(); rebuildFpBars();
      tick = { last: candles[candles.length - 1].c, pct: 0 }; V.off = 8; V.yman = false; prevLast = null; IC.k = ''; SMC_CACHE.k = '';
      if (S.fp) applyResponsiveFpDefaults(); else { V.fpFollow = true; V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0; V.fpLastBarT = 0; V.fpUserAt = 0; }
      STALE = true; loadOk = true; document.documentElement.classList.add('is-stale'); paint();
    } }
  setEmpty('loading');
  try {
    const snap = await apiGet(`/market/snapshot?symbol=${encodeURIComponent(S.sym)}&interval=${S.tf}&limit=1000`);
    if (g !== gen) return;
    const k = snap.klines, t = snap.ticker || {}, p = snap.premium || {}, o = snap.openInterest || {};
    if (!Array.isArray(k) || !k.length) throw new Error(`No klines returned for ${S.sym}`);
    candles = k.map(mapK);
    klinesMap = new Map(candles.map(c => [c.t, c])); rebuildCandles(); rebuildFpBars();
    tick = { last: +t.lastPrice, pct: +t.priceChangePercent, hi: +t.highPrice, lo: +t.lowPrice, qv: +t.quoteVolume, mark: +p.markPrice, fr: +p.lastFundingRate, nft: +p.nextFundingTime, oi: o.openInterest != null ? +o.openInterest : null };
    V.off = 8; V.yman = false; prevLast = null; IC.k = ''; SMC_CACHE.k = ''; loadOk = true; STALE = false; RT_D = 0; document.documentElement.classList.remove('is-stale'); setEmpty(''); setTimeout(cachePut, 0);
    if (S.fp) applyResponsiveFpDefaults(); else { V.fpFollow = true; V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0; V.fpLastBarT = 0; V.fpUserAt = 0; }
    paint(); connect(g); connectDepth(g); loadSpec(g); syncIndicatorMemory(g); sendDemand();
    if (TA) TA.onChartSnapshot(S.sym, S.tf);
  } catch (err) {
    if (g !== gen || err.message === 'Access key required') return;
    setDot('err'); setEmpty('error', err.message);
    clearTimeout(RT); RT = setTimeout(() => load(), (RT_D = Math.min((RT_D || 2500) * 1.8, 30000))); // NEW 9: auto-retry with backoff
    if (STALE) { toast('Offline: showing the last cached chart'); return; }
    loadOk = false; $('#px').textContent = 'Error'; $('#pc').textContent = '--'; $('#pc').className = '';
    toast(`Load failed (${S.sym}): ${err.message || err}`);
  }
}

async function more() {
  if (loadingMore || noMore || !candles.length || !loadOk || Date.now() < moreCooldownUntil) return;
  loadingMore = true; const g = gen;
  try {
    const k = await apiGet(`/market/klines?symbol=${encodeURIComponent(S.sym)}&interval=${S.tf}&limit=1000&endTime=${candles[0].t - 1}`);
    if (g !== gen) return;
    if (!Array.isArray(k)) throw new Error('Invalid history payload');
    if (!k.length) noMore = true; else {
      const older = k.map(mapK); for (const c of older) klinesMap.set(c.t, c);
      candles = older.concat(candles); IC.k = ''; SMC_CACHE.k = ''; rebuildFpBars();
    }
  } catch (err) { moreCooldownUntil = Date.now() + 8000; toast(`History error: ${err.message || err}`); }
  finally { loadingMore = false; } render();
}

function connect(g) {
  const s = S.sym.toLowerCase();
  fpStartBackfill(g);
  try { ws = new WebSocket(`${WSURL}${s}@aggTrade/${s}@kline_${S.tf}/${s}@ticker/${s}@markPrice@1s/${s}@forceOrder`); } catch { setDot('err'); return; }
  ws.onopen = () => { if (g === gen) { lastMsgTs = Date.now(); WS_BO = 0; setDot('live'); syncHealthLeds('live', 'LIVE'); } };
  ws.onerror = () => { if (g === gen) { setDot('err'); meta.health.lastError = 'market ws error'; } };
  ws.onclose = () => {
    if (g !== gen) return;
    const curT = fpCurrentBarT();
    if (curT != null) fpMarkPartial(curT, Date.now());
    FP_BF.token++; FP_BF.loading = false; FP_BF.buffer = [];
    setDot('err'); meta.health.wsMarketReconnects++; syncHealthLeds('reconnecting', 'RETRYING');
    setTimeout(() => g === gen && loadOk && connect(g), (WS_BO = Math.min((WS_BO || 1200) * 1.8, 20000)));
  };
  ws.onmessage = ev => {
    if (g !== gen) return;
    let m; try { m = JSON.parse(ev.data); } catch { meta.health.parseErrors++; return; }
    const d = m.data, st = m.stream || ''; if (!d) return;
    lastMsgTs = Date.now(); setDot('live');
    if (st.includes('@aggTrade')) {
      const p = +d.p, q = +d.q, tm = +d.T, isBuy = !d.m;
      if (p > 0) {
        tick.last = p;
        if (FP_BF.loading) {
          FP_BF.buffer.push({ p: d.p, q: d.q, T: tm, m: !!d.m, a: d.a });
        } else {
          fpAddTrade(d.p, d.q, tm, isBuy, d.a);
          const ivm = IV[S.tf], last = candles[candles.length - 1];
          if (last) {
            if (S.tf !== '1M' && S.tf !== '1w' && tm >= last.t + ivm) {
              const nc = { t: Math.floor(tm / ivm) * ivm, o: p, h: p, l: p, c: p, v: q, qv: p * q, tbv: isBuy ? q : 0 };
              candles.push(nc); klinesMap.set(nc.t, nc); if (candles.length > 6000) candles.shift();
            } else if (tm >= last.t) {
              last.c = p; if (p > last.h) last.h = p; if (p < last.l) last.l = p; last.v += q; if (isBuy) last.tbv = (last.tbv || 0) + q;
              klinesMap.set(last.t, last);
            }
          }
        }
      }
    } else if (st.includes('@kline')) {
      const k = d.k, tbv = k.V != null && isFinite(+k.V) ? +k.V : null, c = { t: k.t, o: +k.o, h: +k.h, l: +k.l, c: +k.c, v: +k.v, qv: +k.q, tbv };
      klinesMap.set(c.t, c); fpApplyKline(c); rebuildCandles();
      if (c.c > 0) tick.last = c.c;
    } else if (st.includes('@forceOrder')) {
      fpApplyLiq(d);
    } else if (st.includes('@ticker')) Object.assign(tick, { last: +d.c, pct: +d.P, hi: +d.h, lo: +d.l, qv: +d.q });
    else if (st.includes('@markPrice')) Object.assign(tick, { mark: +d.p, fr: +d.r, nft: +d.T });
    if (!PQ) PQ = requestAnimationFrame(() => { PQ = 0; paint(); });
  };
}

setInterval(async () => {
  if (!candles.length || !loadOk || pollBusy || document.hidden) return;
  const g = gen, now = Date.now();
  if (ws && ws.readyState === WebSocket.OPEN && (now - lastMsgTs < 3000)) return;
  if (ws && ws.readyState === WebSocket.OPEN && (now - lastMsgTs > 10000)) { try { ws.close(); } catch {} }
  pollBusy = true;
  try {
    const snap = await apiGet(`/market/snapshot?symbol=${encodeURIComponent(S.sym)}&interval=${S.tf}&limit=5`);
    if (g !== gen) return;
    const k = snap.klines || [], t = snap.ticker || {}, p = snap.premium || {};
    for (const c of k.map(mapK)) { klinesMap.set(c.t, c); const last = candles[candles.length - 1]; if (last && last.t === c.t) candles[candles.length - 1] = c; else if (!last || c.t > last.t) { candles.push(c); if (candles.length > 6000) candles.shift(); } }
    rebuildCandles();
    Object.assign(tick, { last: +t.lastPrice, pct: +t.priceChangePercent, hi: +t.highPrice, lo: +t.lowPrice, qv: +t.quoteVolume, mark: +p.markPrice, fr: +p.lastFundingRate, nft: +p.nextFundingTime });
    setDot('live'); paint();
  } catch { setDot('err'); } finally { pollBusy = false; }
}, 2500);

setInterval(() => { if (loadOk) apiGet(`/market/open-interest?symbol=${encodeURIComponent(S.sym)}`).then(o => { tick.oi = +o.openInterest; paint(); }).catch(() => {}); }, 30000);
setInterval(() => { if (loadOk) syncIndicatorMemory(); }, 30000);
setInterval(() => { if (!document.hidden) fetchMovers(); }, 30000);
setInterval(() => { if (S.risk && RI.tab === 'third' && !RI.loading.third && !document.hidden) riskLoad('third', true); }, 15000);
setInterval(() => { if (loadOk && !document.hidden) paint(); }, 1000);

function paint() {
  if (!candles.length || !loadOk) return;
  meta.symbol = S.sym; meta.tf = S.tf; meta.tfSec = (IV[S.tf] || 6e4) / 1000;
  const last = +tick.last || 0;
  if (last > 0) meta.last = last;
  meta.mark = +tick.mark || meta.mark;
  meta.funding = +tick.fr || 0; meta.nextFunding = +tick.nft || 0;
  meta.hi24 = +tick.hi || 0; meta.lo24 = +tick.lo || 0; meta.qv24 = +tick.qv || 0; meta.pct24h = +tick.pct || 0;
  meta.oi = tick.oi != null ? +tick.oi : meta.oi;
  { const nowMs = Date.now(); meta.tps = rollTps(tpsQ, nowMs); tick.tps = meta.tps; }
  const hot = isInteracting();
  if (!hot) {
    syncFpFromTick();
    const tNow = performance.now();
    if (tNow - lastDomPaint >= 250) {
      lastDomPaint = tNow;
      updateMetaUI(); updateCardsUI();
    }
  }
  render();
}

// ---------------- SMC Engine Inspector ----------------
const SMC_LAYER_META = [['sw','Swing BOS'],['it','Internal'],['ob','Order Blocks'],['fvg','FVGs'],['eq','EQH/EQL'],['hl','Strong/Weak'],['pd','Prem/Disc']];
let SMC_CACHE = { k: '', ctx: null }, smcDetailOpen = false;
// SMC layer/detail controls are wired by the v1.5 renderer below.
function smcData() {
  if (!candles.length || !loadOk) return null;
  const f = candles[0], l = candles[candles.length - 1], smcKey = `${S.smcCfg.sw},${S.smcCfg.it},${S.smcCfg.eq}`, k = `${S.sym}|${S.tf}|${candles.length}|${f.t}|${l.t}|${l.h}|${l.l}|${l.c}|${smcKey}`;
  if (SMC_CACHE.k !== k) SMC_CACHE = { k, ctx: buildSmcContext(candles, S.smcCfg) };
  return SMC_CACHE.ctx;
}
// Neumorphic shaded zone: gradient fade (strong at origin -> faint to the right), glow, rounded, solid left edge
function inkOn(col) { // NEW 5: pick readable ink for a coloured tag
  const m = /^#([0-9a-f]{6})$/i.exec(String(col).trim()); if (!m) return '#fff';
  const n = parseInt(m[1], 16), lin = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; };
  const L = .2126 * lin(n >> 16) + .7152 * lin((n >> 8) & 255) + .0722 * lin(n & 255);
  return (L + .05) / .053 > 1.05 / (L + .05) ? '#0b0d10' : '#fff';
}
// ---------------- Risk Intel (Market Weather · News Gate · Portfolio X-Ray) ----------------
const RI = {
  tab: 'weather',
  cache: { weather: null, news: null, xray: null, third: null },
  loading: { weather: false, news: false, xray: false, third: false },
  error: { weather: null, news: null, xray: null, third: null },
  newsRowMap: {},
  statusPromise: null,
  hideUsd: (() => { try { return localStorage.getItem('sikax7_risk_hide_usd') === '1'; } catch { return false; } })(),
  form: (() => { try { return JSON.parse(localStorage.getItem('sikax7_risk_xray_form') || '{}') || {}; } catch { return {}; } })()
};
// Legacy /risk/* routes stay available alongside the v1.2 /risk-intel/* endpoints.
const RI_LEGACY_PATHS = { weather: '/risk/weather', news: '/risk/news-trigger', xray: '/risk/xray' };
setRiskHideUsd(RI.hideUsd);
function riWeatherStatus(d) {
  const ok = !!(d && d.available !== false && !d.error);
  const raw = ok ? String(d.regime || 'NORMAL').toUpperCase() : '';
  const ar3 = ok && d.ar3_pct6m != null ? ` · AR3 ${riNum(d.ar3_pct6m, 0, 'th')}` : '';
  if (raw === 'HIGH_FRAGILITY') return { key: 'high', label: UI.highFragility, short: 'High', cls: 'high', raw, title: `Risk Intel · High fragility${ar3} · 4H closed bars · context only` };
  if (raw === 'CALM_DISPERSED') return { key: 'calm', label: 'Calm', short: 'Calm', cls: 'calm', raw, title: `Risk Intel · calm market weather${ar3} · 4H closed bars · context only` };
  if (raw === 'NORMAL') return { key: 'normal', label: 'Normal', short: 'Normal', cls: 'normal', raw, title: `Risk Intel · normal market weather${ar3} · 4H closed bars · context only` };
  return { key: 'unknown', label: '--', short: '--', cls: '', raw, title: 'Risk Intel · waiting for 4H market weather · context only' };
}
function riApplyWeatherStatus(d) {
  if (d === undefined) d = RI.cache.weather;
  const st = riWeatherStatus(d);
  const pill = $('#riStatusPill'), txt = $('#riStatusText'), dot = $('#riStatusDot');
  if (pill) {
    pill.classList.remove('calm', 'normal', 'high');
    if (st.cls) pill.classList.add(st.cls);
    pill.dataset.regime = st.raw || '';
    pill.title = st.title;
  }
  if (dot) {
    dot.classList.remove('calm', 'normal', 'high');
    if (st.cls) dot.classList.add(st.cls);
  }
  if (txt) txt.textContent = st.label;
  const rad = $('#sikaCtxRadar');
  if (rad) {
    rad.innerHTML = `<i class="ri-dot ${esc(st.cls)}" aria-hidden="true"></i>Risk Intel · <b>${esc(st.label)}</b>`;
    rad.title = st.title;
  }
}
async function loadRiskStatus(force) {
  if (!getApiKey()) { riApplyWeatherStatus(null); return; }
  if (!force && RI.cache.weather) { riApplyWeatherStatus(RI.cache.weather); return; }
  if (RI.statusPromise) return RI.statusPromise;
  RI.statusPromise = (async () => {
    try {
      const d = await apiGet('/risk-intel/weather');
      RI.cache.weather = d;
      riApplyWeatherStatus(d);
      if (S.risk && RI.tab === 'weather' && !RI.loading.weather) riskPaint();
    } catch (e) {
      if (e.message !== 'API key required') riApplyWeatherStatus(RI.cache.weather);
    } finally { RI.statusPromise = null; }
  })();
  return RI.statusPromise;
}
function riMoverRows(rows, withWhy) {
  return rows.map(m => {
    const ret = Number(m['ret%']), resid = Number(m['resid%']), z = Number(m.z), vz = Number(m.volZ);
    const cls = ret >= 0 ? 'up' : 'dn';
    return `<tr>
      <td><b>${esc(m.coin || '')}</b></td>
      <td><span class="risk-pill ${m.tier === 'CORE' ? 'acc' : ''}">${esc(m.tier || '–')}</span></td>
      <td class="num ${cls}">${riSigned(ret, 2)}</td>
      <td class="num ${resid >= 0 ? 'up' : 'dn'}">${riSigned(resid, 2)}</td>
      <td class="num ${Math.abs(z) >= 3 ? 'gold' : ''}">${riSigned(z, 1, '')}</td>
      <td class="num">${riNum(vz, 1)}</td>
      <td class="num">${riSigned(m['oi1b%'], 1)}</td>
      <td class="num">${riSigned(m['oi3b%'], 1)}</td>
      <td class="num">${esc(riBp(m.fund_bp))}</td>
      <td>${esc(riFlow(m.flow))}</td>
      ${withWhy ? `<td><button class="btn ri-why-btn" type="button" data-why-coin="${esc(String(m.coin || '').toUpperCase())}" title="Why? cached inspect + catalyst card">Why?</button></td>` : ''}
    </tr>`;
  }).join('');
}
function riMoversTable(rows, emptyMsg, withWhy) {
  if (!Array.isArray(rows) || !rows.length) return `<div class="risk-empty"><b>No movers flagged</b><span>${esc(emptyMsg)}</span></div>`;
  return `<div class="risk-table-wrap"><table class="risk-table">
    <thead><tr><th>Coin</th><th>Tier</th><th class="num">4h %</th><th class="num">Resid %</th><th class="num">Z</th><th class="num">VolZ</th><th class="num">OI 1b</th><th class="num">OI 3b</th><th class="num">Funding</th><th>Flow</th>${withWhy ? '<th>Why</th>' : ''}</tr></thead>
    <tbody>${riMoverRows(rows, withWhy)}</tbody>
  </table></div>`;
}
function riWeatherHtml(d) {
  if (!d || d.available === false || d.error) {
    return `<div class="risk-empty"><b>Market Weather unavailable</b><span>${esc((d && (d.reason || d.error)) || 'No market data returned.')}</span></div>`;
  }
  const reg = String(d.regime || 'NORMAL');
  const regCls = reg === 'HIGH_FRAGILITY' ? 'warn' : reg === 'CALM_DISPERSED' ? 'ok' : '';
  const regPill = reg === 'HIGH_FRAGILITY' ? 'high' : reg === 'CALM_DISPERSED' ? 'calm' : 'acc';
  const gate = !!d.spike_gate;
  const btc = Number(d['btc_4h%']);
  const movers = Array.isArray(d.catalyst_watch) ? d.catalyst_watch : [];
  const emptyMsg = gate
    ? 'Spike gate is ON (pure market-wide beta event) — decoupled movers are suppressed until it clears.'
    : 'No volume-confirmed decoupled movers on the latest closed 4h bar.';
  return `<div class="risk-body-in">
    <div class="risk-banner ${regCls}">
      <span class="risk-pill ${regPill}">${esc(reg.replace(/_/g, ' '))}</span>
      <span><b>${esc(d.note || '')}</b></span>
      <span class="risk-banner-note">closed 4h · ${esc(d.ts || '–')}</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">BTC 4h</span><span class="v ${btc >= 0 ? 'up' : 'dn'}">${riSigned(btc, 2)}</span><span class="s">latest closed bar</span></div>
      <div class="risk-kpi"><span class="k">AR3 · 6m pctile</span><span class="v ${Number(d.ar3_pct6m) >= 75 ? 'gold' : ''}">${riNum(d.ar3_pct6m, 0, 'th')}</span><span class="s">Top-3 absorption</span></div>
      <div class="risk-kpi"><span class="k">PC1 variance</span><span class="v">${riNum(d['pc1_var%'], 1, '%')}</span><span class="s">1-factor share</span></div>
      <div class="risk-kpi"><span class="k">Avg ρ</span><span class="v">${riNum(d.avg_rho, 2)}</span><span class="s">pairwise correlation</span></div>
      <div class="risk-kpi"><span class="k">True bets</span><span class="v acc">${riNum(d.core_true_bets, 2)}</span><span class="s">of ${esc(d.core_n ?? '–')} core coins</span></div>
      <div class="risk-kpi"><span class="k">Spike gate</span><span class="v ${gate ? 'dn' : 'up'}">${gate ? 'ON' : 'OFF'}</span><span class="s">${riNum(d['blowout%'], 1, '%')} core ±2σ</span></div>
    </div>
    <div class="risk-note"><b>Honest caution:</b> AR3 ≥75th percentile is a <b>moderate caution / sizing</b> signal (2023–26 high-fragility weeks averaged 3.78% vol &amp; −2.15%/wk vs 3.17% &amp; +0.12% calm) — <b>not a short signal</b>. <b>Fact:</b> ${esc(d.fact || '')}</div>
    <div class="risk-section-lbl">Catalyst watch · ${movers.length ? `${movers.length} volume-confirmed mover${movers.length === 1 ? '' : 's'}` : 'none'}</div>
    ${riMoversTable(movers, emptyMsg)}
    <div class="risk-note">4-year calibration (2023–2026): Δρ +0.11 (capped 0.95), 1.49× crash vol. Movers are news-check context only — never buy/sell signals. Absorption Ratio is a fragility gauge, not a directional forecast.</div>
  </div>`;
}
function riNewsHtml(d) {
  if (!d || d.available === false || d.error) {
    return `<div class="risk-empty"><b>News Gatekeeper unavailable</b><span>${esc((d && (d.reason || d.error)) || 'No market data returned.')}</span></div>`;
  }
  const wake = !!d.wake_llm;
  const targets = Array.isArray(d.targets) ? d.targets : [];
  RI.newsRowMap = {};
  targets.forEach(t => { if (t && t.coin) RI.newsRowMap[String(t.coin).toUpperCase()] = riRowSnapshot(t); });
  const reason = String(d.reason || (wake ? 'fresh_high_vol_decoupling' : 'no_fresh_high_vol_decoupling'));
  return `<div class="risk-body-in">
    <div class="risk-banner ${wake ? 'ok' : ''}">
      <span class="risk-pill ${wake ? 'ok' : 'acc'}">${wake ? 'WAKE LLM' : 'SLEEP'}</span>
      <span><b>${wake ? `${targets.length} fresh trigger${targets.length === 1 ? '' : 's'}` : 'No fresh trigger'}</b> · ${esc(reason)}</span>
      <span class="risk-banner-note">${esc(d.ts || '–')}</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Decision</span><span class="v ${wake ? 'up' : ''}">${wake ? 'AWAKE' : 'ASLEEP'}</span><span class="s">LLM gate</span></div>
      <div class="risk-kpi"><span class="k">Regime</span><span class="v">${esc(String(d.regime || 'preview').replace(/_/g, ' '))}</span><span class="s">4h weather</span></div>
      <div class="risk-kpi"><span class="k">Targets</span><span class="v acc">${targets.length}</span><span class="s">max 3 returned</span></div>
      <div class="risk-kpi"><span class="k">Min |Z|</span><span class="v">3.0</span><span class="s">residual decoupling</span></div>
      <div class="risk-kpi"><span class="k">Min VolZ</span><span class="v">1.0</span><span class="s">volume confirmation</span></div>
      <div class="risk-kpi"><span class="k">Cooldown</span><span class="v">24h</span><span class="s">per coin on wake</span></div>
    </div>
    <div class="risk-section-lbl">Trigger targets</div>
    ${riMoversTable(targets, wake ? 'Targets were filtered by threshold or cooldown.' : (String(reason).includes('spike_gate') ? 'Spike gate ON — pure beta event; no single-coin news trigger is woken.' : 'No coin cleared both |residual Z| ≥ 3.0 and volume Z ≥ 1.0 on fresh cooldown.'), true)}
    <div class="risk-note"><b>Preview only:</b> this dashboard check calls the read-only preview (<code>consume=false</code>), so refreshing or polling never burns the 24h per-coin cooldown. The copilot tool <code>check_news_trigger</code> consumes the cooldown when it wakes the news analyzer. A wake is a research prompt, never a trade signal.</div>
  </div>`;
}
async function riOpenWhy(coin) {
  const c = String(coin || '').trim().toUpperCase().replace(/[^A-Z0-9]/g, '');
  if (!c) return;
  if (!getApiKey()) { showKeyModal('Enter the session access key first'); return; }
  const sym = c.endsWith('USDT') ? c : `${c}USDT`;
  const row = RI.newsRowMap && RI.newsRowMap[c];
  openChat(null, { skipHistory: true });
  try { await loadChatHistory(); } catch {}
  const box = $('#sikaChatMsgs');
  const loading = document.createElement('div');
  loading.className = 'sika-msg assistant'; loading.id = 'riWhyLoading';
  loading.innerHTML = `<img class="sika-bubble-avatar" src="/assets/avatar.png" alt="btc_lord" /><div class="sika-bubble"><div class="sika-typing"><span class="sika-dots"><i></i><i></i><i></i></span><span>Why? reading ${esc(sym)} positioning + catalyst…</span></div></div>`;
  box.appendChild(loading); scrollChatBottom(true);
  try {
    const payload = { symbol: sym };
    if (row) payload.row_snapshot = row;
    const d = await apiPost('/risk-intel/why', payload);
    loading.remove();
    riAppendWhyCard(d);
  } catch (err) {
    loading.remove();
    if (err && err.message === 'Access key required') return;
    const msg = { role: 'assistant', text: `Why? card failed: ${(err && err.message) ? err.message : err}`, ts_ms: Date.now(), isError: true };
    CHAT_HISTORY.push(msg);
    appendChatMessage('assistant', msg.text, msg);
    toast('Why? card failed');
  }
}
function riAppendWhyCard(d) {
  if (!d || typeof d !== 'object') return;
  const summary = String(d.summary || '').trim() || 'No confirmed public catalyst found — likely perp flow/liquidation.';
  const rawSym = String(d.ticker || d.symbol || '').toUpperCase();
  const ticker = rawSym.endsWith('USDT') ? rawSym : `${rawSym}USDT`;
  const meta = {
    role: 'assistant', text: summary, ts_ms: Date.now(),
    symbol: d.symbol || ticker, chart_symbol: ticker, interval: '4H',
    whyCard: true, cached: !!d.cached, approx_tokens: d.approx_tokens,
    web_usage: d.web_usage || null
  };
  CHAT_HISTORY.push(meta);
  appendChatMessage('assistant', summary, meta);
  scrollChatBottom(true);
}
function riSetHideUsd(on) {
  RI.hideUsd = !!on;
  setRiskHideUsd(RI.hideUsd);
  try { localStorage.setItem('sikax7_risk_hide_usd', RI.hideUsd ? '1' : '0'); } catch {}
  const b = $('#rxHideUsd');
  if (b) { b.textContent = RI.hideUsd ? 'Show $' : 'Hide $'; b.setAttribute('aria-pressed', RI.hideUsd ? 'true' : 'false'); }
  const out = $('#rxOut'); if (out) out.innerHTML = riXrayOutHtml();
  if (S.risk) riHeadlineSync();
}
function riSaveXrayForm() {
  const pos = $('#rxPos'), eq = $('#rxEq'), dd = $('#rxDd');
  if (!pos) return;
  RI.form = { pos: pos.value, eq: eq ? eq.value : '', dd: dd ? dd.value : '' };
  try {
    // PQC vault: never recreate plaintext localStorage while a sealed envelope is active.
    if (localStorage.getItem('sikax7_xray_pqc_v1') && !localStorage.getItem('sikax7_risk_xray_form')) return;
    localStorage.setItem('sikax7_risk_xray_form', JSON.stringify(RI.form));
  } catch {}
}
window.addEventListener('sikax7-xray-vault-unlocked', e => {
  try {
    const form = (e && e.detail && typeof e.detail.plaintext === 'string') ? JSON.parse(e.detail.plaintext) : {};
    RI.form = { pos: form.pos || '', eq: form.eq || '', dd: form.dd || '' };
    const pos = $('#rxPos'); if (pos) pos.value = RI.form.pos;
    const eq = $('#rxEq'); if (eq) eq.value = RI.form.eq;
    const dd = $('#rxDd'); if (dd) dd.value = RI.form.dd;
    if (S.risk && RI.tab === 'xray') riXrayShellSync();
  } catch {}
});
function riXrayShellHtml() {
  const pos = RI.form.pos || '', eq = RI.form.eq || '', dd = RI.form.dd || '';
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
      <button class="btn" id="rxHideUsd" type="button" aria-pressed="${RI.hideUsd ? 'true' : 'false'}" title="Hide-$ / Show-$ dollar amounts for screen sharing">${RI.hideUsd ? 'Show $' : 'Hide $'}</button>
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
  let lead = '';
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
  const fake = Number(r.n_coins) >= 3 && (Number(r.true_bets) / Math.max(1, Number(r.n_coins))) < 0.45;
  const maxPct = Math.max(1, ...coins.map(c => Math.max(Number(c['cap%']) || 0, Number(c['rc%']) || 0)));
  const bars = coins.map(c => {
    const cap = Number(c['cap%']) || 0, rc = Number(c['rc%']) || 0;
    return `<div class="rx-bar-row" title="${esc(c.coin)} · ${esc(riDispUsd(c.usd))} · daily vol ${esc(String(c['dvol%']))}% · ρBTC ${esc(String(c.rho_btc))}">
      <span class="rx-bar-coin">${esc(c.coin || '')}</span>
      <span class="rx-bar-track"><i class="rx-cap" style="width:${Math.max(2, cap / maxPct * 100).toFixed(1)}%"></i><i class="rx-risk" style="width:${Math.max(2, rc / maxPct * 100).toFixed(1)}%"></i></span>
      <span class="rx-bar-num"><b>${intlNum(rc, 1)}%</b> risk<br>${intlNum(cap, 1)}% cap</span>
    </div>`;
  }).join('');
  const rows = coins.map(c => `<tr>
    <td><b>${esc(c.coin || '')}</b></td>
    <td class="num ${Number(c.usd) >= 0 ? 'up' : 'dn'}">${esc(riDispUsd(c.usd))}</td>
    <td class="num">${riNum(c['cap%'], 1, '%')}</td>
    <td class="num">${riNum(c['dvol%'], 2, '%')}</td>
    <td class="num">${riNum(c.rho_btc, 2)}</td>
    <td class="num">${esc(riDispUsd(c.rc_usd))}</td>
    <td class="num"><b>${riNum(c['rc%'], 1, '%')}</b></td>
  </tr>`).join('');
  let marginHtml = '';
  if (m && typeof m === 'object') {
    const breach = !!m.breaches_crash_dd;
    marginHtml = `<div class="risk-section-lbl">Margin &amp; drawdown survival</div>
      ${breach ? `<div class="risk-banner danger"><span class="risk-pill danger">DD BREACH</span><span>Crash 99% day −${esc(riDispUsd(Math.abs(Number(r.var99_crash) || 0)))} hits ${riNum(m['var99_crash_eq%'], 0, '%')} of equity — breaches the ${riNum(m['dd_limit%'], 1, '%')} cap. Scale all sizes to <b>${riNum(m.safe_scale, 2, 'x')}</b>.</span></div>` : ''}
      <div class="risk-kpis">
        <div class="risk-kpi"><span class="k">Equity</span><span class="v">${esc(riDispUsd(m.equity))}</span><span class="s">provided</span></div>
        <div class="risk-kpi"><span class="k">Effective leverage</span><span class="v ${Number(m.eff_lev) >= 3 ? 'gold' : ''}">${riNum(m.eff_lev, 2, 'x')}</span><span class="s">gross / equity</span></div>
        <div class="risk-kpi"><span class="k">99% VaR · normal</span><span class="v">${riNum(m['var99_norm_eq%'], 1, '%')}</span><span class="s">of equity</span></div>
        <div class="risk-kpi"><span class="k">99% VaR · crash</span><span class="v ${breach ? 'dn' : 'gold'}">${riNum(m['var99_crash_eq%'], 1, '%')}</span><span class="s">of equity</span></div>
        ${m['dd_limit%'] != null ? `<div class="risk-kpi"><span class="k">DD limit</span><span class="v">${riNum(m['dd_limit%'], 1, '%')}</span><span class="s">daily crash cap</span></div>` : ''}
        ${m.safe_scale != null ? `<div class="risk-kpi"><span class="k">Safe scale</span><span class="v ${breach ? 'gold' : 'up'}">${riNum(m.safe_scale, 2, 'x')}</span><span class="s">to respect DD cap</span></div>` : ''}
      </div>`;
  }
  return `${lead}${RI.loading.xray ? '' : ''}<div class="risk-body-in">
    <div class="risk-banner ${fake ? 'danger' : 'ok'}">
      <span class="risk-pill ${fake ? 'danger' : 'ok'}">${fake ? 'FAKE DIVERSIFICATION' : 'TRUE BETS'}</span>
      <span><b>${riNum(r.true_bets, 2)}</b> independent bet${Number(r.true_bets) === 1 ? '' : 's'} across <b>${esc(r.n_coins ?? '–')}</b> coin${Number(r.n_coins) === 1 ? '' : 's'}</span>
      <span class="risk-pill">Hidden BTC ${esc(riDispUsd(r.hidden_btc_usd))}</span>
      ${r.weather ? `<span class="risk-pill acc">Weather ${esc(String(r.weather.regime || '').replace(/_/g, ' '))} · AR3 ${esc(String(r.weather.ar3_pct6m ?? '–'))}th</span>` : ''}
      <span class="risk-banner-note">${esc(r.method || '')} · ${esc(r.window_bars ?? '–')} closed 4h bars</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Gross</span><span class="v">${esc(riDispUsd(r.gross))}</span><span class="s">abs notional</span></div>
      <div class="risk-kpi"><span class="k">Net</span><span class="v ${Number(r.net) >= 0 ? 'up' : 'dn'}">${esc(riDispUsd(r.net))}</span><span class="s">long − short</span></div>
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
          <span class="risk-pill ${h.action === 'SHORT' ? 'danger' : 'ok'}">${esc(h.action || '–')} ${esc(riDispUsd(h.usd))} BTC</span>
          <span>cuts <b>${riNum(h['var_cut%'], 1, '%')}</b> of variance · crash swing ±${esc(riDispUsd(r.crash_24h))} → ±${esc(riDispUsd(h.crash_after))}</span>
        </div>
        <div class="risk-kpis">
          <div class="risk-kpi"><span class="k">Hedge action</span><span class="v ${h.action === 'SHORT' ? 'dn' : 'up'}">${esc(h.action || '–')} BTC</span><span class="s">β-neutral overlay</span></div>
          <div class="risk-kpi"><span class="k">Variance cut</span><span class="v up">${riNum(h['var_cut%'], 1, '%')}</span><span class="s">exact min-variance</span></div>
          <div class="risk-kpi"><span class="k">Swing after</span><span class="v">±${esc(riDispUsd(h.swing_after))}</span><span class="s">from ±${esc(riDispUsd(r.swing_24h))}</span></div>
          <div class="risk-kpi"><span class="k">Crash after</span><span class="v">±${esc(riDispUsd(h.crash_after))}</span><span class="s">from ±${esc(riDispUsd(r.crash_24h))}</span></div>
        </div>
        ${marginHtml}
        <div class="risk-section-lbl">Zero-token tricks</div>
        <ul class="risk-tricks">${tricks.map(t => `<li class="${riTrickClass(t)}">${esc(t)}</li>`).join('')}</ul>
      </div>
    </div>
    ${skipped.length ? `<div class="risk-note"><b>Skipped symbols:</b> ${esc(skipped.join('; '))}</div>` : ''}
    <div class="risk-section-lbl">Instant reply · render_text</div>
    <pre class="rx-text">${esc(RI.hideUsd ? riMaskUsdText(wrap.text || '') : (wrap.text || ''))}</pre>
    <div class="risk-wm"><span class="sika-why-wm">sika_X7</span> · research context only · not a trade signal</div>
  </div>`;
}
function riTabsSync() {
  document.querySelectorAll('#riskTabs .risk-tab').forEach(b => {
    const on = b.dataset.rtab === RI.tab;
    b.classList.toggle('on', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
}
function riHeadlineSync() {
  const hl = $('#riskHeadline'), meta = $('#riskMeta');
  if (!hl || !meta) return;
  if (RI.tab === 'weather') {
    const d = RI.cache.weather;
    if (RI.loading.weather) {
      hl.textContent = 'Loading Market Weather…';
      meta.textContent = '4h closed · context only';
    } else if (d && (d.available === false || d.error)) {
      hl.textContent = 'Market Weather unavailable';
      meta.textContent = 'context only · never signals';
    } else if (d) {
      hl.textContent = `${String(d.regime || 'NORMAL').replace(/_/g, ' ')} · AR3 ${riNum(d.ar3_pct6m, 0, 'th')} · true bets ${riNum(d.core_true_bets, 2)}/${d.core_n ?? '–'}`;
      meta.textContent = `4h closed · ${d.ts || '–'} · context only`;
    } else {
      hl.textContent = RI.error.weather ? 'Market Weather error' : 'Market Weather ready';
      meta.textContent = 'context only · never signals';
    }
  } else if (RI.tab === 'news') {
    const d = RI.cache.news;
    if (RI.loading.news) {
      hl.textContent = 'Checking News Gate…';
      meta.textContent = '24h cooldown preview · read-only';
    } else if (d) {
      const targets = Array.isArray(d.targets) ? d.targets.length : 0;
      hl.textContent = d.wake_llm ? `WAKE LLM · ${targets} target${targets === 1 ? '' : 's'}` : 'SLEEP · no fresh trigger';
      meta.textContent = `24h cooldown preview · ${d.ts || '–'}`;
    } else {
      hl.textContent = RI.error.news ? 'News Gate error' : 'News Gate ready';
      meta.textContent = '24h cooldown preview · read-only';
    }
  } else if (RI.tab === 'third') {
    const d = RI.cache.third;
    if (RI.loading.third) {
      hl.textContent = '3rd Eye scanning for surges / dumps…';
      meta.textContent = '5m intra-bar · independent of 4h Risk Intel';
    } else if (d && (d.available === false || d.error)) {
      hl.textContent = '3rd Eye unavailable';
      meta.textContent = 'independent scanner · context only';
    } else if (d) {
      const spikes = Array.isArray(d.spikes) ? d.spikes : [];
      const top = spikes[0];
      hl.textContent = top
        ? `3RD EYE · ${spikes.length} live · ${top.direction === 'DUMP' ? '▼' : '▲'} ${top.coin} ${Number(top.move1h || 0) >= 0 ? '+' : ''}${intlNum(Number(top.move1h || 0), 1)}% 1h`
        : '3RD EYE · calm · no surge/dump';
      meta.textContent = `5m intra-bar · ${d.scanned || 0}/${d.candidates || 0} coins · ${d.ts || '–'}`;
    } else {
      hl.textContent = RI.error.third ? '3rd Eye error' : '3rd Eye ready';
      meta.textContent = '5m intra-bar · independent scanner';
    }
  } else {
    const r = (RI.cache.xray && RI.cache.xray.result) || null;
    if (RI.loading.xray) {
      hl.textContent = 'Computing Portfolio X-Ray…';
      meta.textContent = 'closed 4h covariance · context only';
    } else if (r && !r.error) {
      const h = r.hedge || {};
      hl.textContent = `${riNum(r.true_bets, 2)} true bets / ${r.n_coins ?? '–'} coins · hedge ${h.action || '–'} ${riDispUsd(h.usd)} BTC`;
      meta.textContent = `${r.method || ''} · ${r.window_bars ?? '–'} bars · context only`;
    } else {
      hl.textContent = RI.error.xray ? 'X-Ray error' : 'Portfolio X-Ray';
      meta.textContent = 'exact hedge · context only, never signals';
    }
  }
}
function riThirdEyeHtml(d) {
  if (!d || d.available === false || d.error) {
    return `<div class="risk-empty"><b>3rd Eye unavailable</b><span>${esc((d && (d.reason || d.error)) || 'Scanner did not return data.')}</span></div>`;
  }
  const spikes = Array.isArray(d.spikes) ? d.spikes : [];
  const th = d.thresholds || {};
  const pct = v => `${Number(v) >= 0 ? '+' : ''}${intlNum(Number(v || 0), 2)}%`;
  const cls = v => Number(v) >= 0 ? 'up' : 'dn';
  const rows = spikes.map(s => `
    <tr>
      <td><span class="ri-third-dir ${s.direction === 'DUMP' ? 'dn' : 'up'}">${s.direction === 'DUMP' ? '▼ DUMP' : '▲ SURGE'}</span></td>
      <td><button class="btn ri-third-jump" type="button" data-third-sym="${esc(s.symbol)}">${esc(s.coin)}</button></td>
      <td class="num"><b>${esc(String(s.price ?? '–'))}</b></td>
      <td class="num ${cls(s.move5m)}">${esc(pct(s.move5m))}</td>
      <td class="num ${cls(s.move15m)}">${esc(pct(s.move15m))}</td>
      <td class="num ${cls(s.move1h)}">${esc(pct(s.move1h))}</td>
      <td class="num ${cls(s.move4h)}">${esc(pct(s.move4h))}</td>
      <td class="num ${s.volRatio >= 1.5 ? 'gold' : ''}">×${esc(intlNum(Number(s.volRatio || 0), 1))}</td>
      <td class="num">${esc(intlNum(Number(s.z5 || 0), 1))}</td>
      <td>${esc((s.reasons || []).join(' · '))}</td>
    </tr>`).join('');
  return `<div class="risk-body-in">
    <div class="risk-banner ${spikes.length ? 'warn' : 'ok'}">
      <span class="risk-pill ${spikes.length ? 'high' : 'ok'}">${spikes.length ? `${spikes.length} LIVE` : 'CALM'}</span>
      <span><b>3rd Eye</b> · intra-bar 5m surge/dump watch · catches moves before the 4h candle closes · does not change Risk Intel</span>
      <span class="risk-banner-note">${esc(d.ts || '–')} · ${esc(String(d.scanned || 0))}/${esc(String(d.candidates || 0))} coins · ${esc(String(d.scan_ms || 0))}ms</span>
    </div>
    <div class="risk-kpis">
      <div class="risk-kpi"><span class="k">Scanned</span><span class="v">${esc(String(d.scanned || 0))}</span><span class="s">of ${esc(String(d.candidates || 0))} candidates</span></div>
      <div class="risk-kpi"><span class="k">Flagged</span><span class="v ${spikes.length ? 'gold' : 'up'}">${spikes.length}</span><span class="s">live surge/dump</span></div>
      <div class="risk-kpi"><span class="k">5m threshold</span><span class="v">${esc(String(th.move5mPct ?? '–'))}%</span><span class="s">or 15m ${esc(String(th.move15mPct ?? '–'))}%</span></div>
      <div class="risk-kpi"><span class="k">1h threshold</span><span class="v">${esc(String(th.move1hPct ?? '–'))}%</span><span class="s">or 4h range ${esc(String(th.range4hPct ?? '–'))}%</span></div>
      <div class="risk-kpi"><span class="k">Z / Volume</span><span class="v">|Z| ≥ ${esc(String(th.z ?? '–'))}</span><span class="s">vol × ≥ ${esc(String(th.volRatio ?? '–'))}</span></div>
      <div class="risk-kpi"><span class="k">Scope</span><span class="v">5m bars</span><span class="s">8h window · pre-4h close</span></div>
    </div>
    <div class="risk-section-lbl">Live surge / dump watch</div>
    ${spikes.length ? `<div class="risk-table-wrap"><table class="risk-table">
      <thead><tr><th>Signal</th><th>Coin</th><th class="num">Price</th><th class="num">5m</th><th class="num">15m</th><th class="num">1h</th><th class="num">4h</th><th class="num">Vol×</th><th class="num">Z</th><th>Why</th></tr></thead>
      <tbody>${rows}</tbody>
    </table></div>` : `<div class="risk-empty"><b>No surge or dump above thresholds</b><span>5m ≥ ${esc(String(th.move5mPct ?? '–'))}% · 15m ≥ ${esc(String(th.move15mPct ?? '–'))}% · 1h ≥ ${esc(String(th.move1hPct ?? '–'))}% · 4h range ≥ ${esc(String(th.range4hPct ?? '–'))}%</span></div>`}
    <div class="risk-note"><b>3rd Eye is independent:</b> it scans live 5m bars across liquid perps + top 24h movers + your current chart symbol, so a pre-4h-close surge/dump like a fast +80% candle is flagged before Market Weather/News Gate run on closed 4h bars. Click a coin to jump the chart. Research context only — never a trade signal.</div>
  </div>`;
}
function riskPaint() {
  if (!S.risk) return;
  const riskBodyState = !navigator.onLine ? 'offline' : RI.loading[RI.tab] ? 'loading' : RI.error[RI.tab] ? 'error' : RI.cache[RI.tab] ? (STALE ? 'stale' : 'ready') : 'empty';
  const rb = $('#riskBody'); if (rb) rb.dataset.panelState = riskBodyState;
  riTabsSync();
  riHeadlineSync();
  if (RI.tab === 'xray') return;
  const tab = RI.tab, body = $('#riskBody');
  if (!body) return;
  const cache = RI.cache[tab], err = RI.error[tab], loading = RI.loading[tab];
  let html = '';
  if (loading && !cache) {
    html = `<div class="risk-empty risk-loading"><b>${tab === 'weather' ? 'Loading Market Weather…' : tab === 'third' ? 'Scanning live 5m surges / dumps…' : 'Checking News Gate…'}</b><span>${tab === 'weather' ? 'Ranking liquid perps and measuring 6-month correlation fragility from closed 4h bars.' : tab === 'third' ? '3rd Eye is scanning liquid perps, top movers and the chart symbol for pre-4h-close moves.' : 'Evaluating fresh high-vol decoupling against the closed 4h market weather.'}</span></div>`;
  } else if (err && !cache) {
    html = `<div class="risk-err">${esc(err)}</div><div class="risk-empty"><button class="btn" id="riskRetry" type="button">Retry</button></div>`;
  } else if (cache) {
    html = `${err ? `<div class="risk-err">Refresh failed: ${esc(err)}</div>` : ''}${loading ? '<div class="risk-note">Refreshing…</div>' : ''}${tab === 'weather' ? riWeatherHtml(cache) : tab === 'third' ? riThirdEyeHtml(cache) : riNewsHtml(cache)}`;
  } else {
    html = `<div class="risk-empty"><b>${tab === 'weather' ? 'Market Weather' : tab === 'third' ? '3rd Eye Scanner' : 'News Gatekeeper'}</b><span>Click Refresh to load.</span></div>`;
  }
  body.innerHTML = html;
}
async function riskLoad(tab, force) {
  if (RI.loading[tab]) return;
  if (force && !(tab === 'third' && RI.cache[tab])) { RI.cache[tab] = null; }
  RI.loading[tab] = true;
  RI.error[tab] = null;
  if (S.risk && RI.tab === tab) riskPaint();
  try {
    const path = tab === 'weather' ? '/risk-intel/weather'
      : tab === 'third' ? `/third-eye?symbol=${encodeURIComponent(S.sym || 'BTCUSDT')}&limit=10`
      : '/risk-intel/news-gate?consume=false';
    let d;
    try {
      d = await apiGet(path);
    } catch (err) {
      const msg = String((err && err.message) || err || '');
      if (tab === 'third' || !/404|not found/i.test(msg)) throw err;
      d = await apiGet(tab === 'weather' ? RI_LEGACY_PATHS.weather : RI_LEGACY_PATHS.news);
    }
    RI.cache[tab] = d;
    if (tab === 'weather') riApplyWeatherStatus(d);
  } catch (e) {
    RI.error[tab] = (e && e.message) ? e.message : String(e);
  } finally {
    RI.loading[tab] = false;
    if (S.risk && RI.tab === tab) riskPaint();
  }
}
function riXrayShellSync() {
  if (RI.tab !== 'xray' || !S.risk) return;
  riTabsSync(); riHeadlineSync();
  const body = $('#riskBody'); if (!body) return;
  if (!$('#rxPos')) body.innerHTML = riXrayShellHtml();
  const out = $('#rxOut'); if (out) out.innerHTML = riXrayOutHtml();
  riHeadlineSync();
}
function riskIntelActivate(force) {
  if (!S.risk) return;
  riTabsSync();
  if (RI.tab === 'xray') { riXrayShellSync(); return; }
  const tab = RI.tab;
  if (!RI.cache[tab] || force) riskLoad(tab, force); else riskPaint();
}
function riSetXrayError(msg) {
  RI.error.xray = msg; RI.cache.xray = null; RI.loading.xray = false;
  riXrayShellSync();
}
async function runRiskXray() {
  if (RI.loading.xray) return;
  const posEl = $('#rxPos'), eqEl = $('#rxEq'), ddEl = $('#rxDd');
  riSaveXrayForm();
  const parsed = riParsePositions(posEl ? posEl.value : '');
  if (!parsed.ok) { riSetXrayError(parsed.error); return; }
  let eq = null, dd = null;
  const eqRaw = eqEl ? eqEl.value.trim() : '', ddRaw = ddEl ? ddEl.value.trim() : '';
  if (eqRaw) { eq = Number(eqRaw.replace(/,/g, '')); if (!Number.isFinite(eq) || eq <= 0) { riSetXrayError('Equity USD must be a positive finite number.'); return; } }
  if (ddRaw) { dd = Number(ddRaw.replace(/,/g, '')); if (!Number.isFinite(dd) || dd <= 0 || dd > 100) { riSetXrayError('Crash DD limit % must be between 0 and 100.'); return; } }
  const payload = { positions_usd: parsed.positions };
  if (eq != null) payload.equity_usd = eq;
  if (dd != null) payload.daily_dd_limit_pct = dd;
  RI.loading.xray = true; RI.error.xray = null; RI.cache.xray = null;
  riXrayShellSync();
  try {
    try {
      RI.cache.xray = await apiPost('/risk-intel/xray', payload);
    } catch (err) {
      const msg = String((err && err.message) || err || '');
      if (!/404|not found/i.test(msg)) throw err;
      RI.cache.xray = await apiPost(RI_LEGACY_PATHS.xray, payload);
    }
  } catch (e) {
    RI.error.xray = (e && e.message) ? e.message : String(e);
  } finally {
    RI.loading.xray = false;
    if (S.risk && RI.tab === 'xray') riXrayShellSync();
  }
}
$('#riskTabs').onclick = e => {
  const b = e.target.closest('.risk-tab'); if (!b) return;
  const tab = b.dataset.rtab; if (!tab || tab === RI.tab) return;
  RI.tab = tab;
  if (S.risk) riskIntelActivate(false);
};
$('#bRiskRefresh').onclick = () => {
  if (!S.risk) return;
  if (RI.tab === 'xray') { runRiskXray(); return; }
  riskLoad(RI.tab, true);
};
$('#riskBody').onclick = e => {
  const thirdBtn = e.target.closest('[data-third-sym]');
  if (thirdBtn) { jumpToChart(thirdBtn.dataset.thirdSym, S.tf); return; }
  const whyBtn = e.target.closest('.ri-why-btn');
  if (whyBtn) { riOpenWhy(whyBtn.dataset.whyCoin || ''); return; }
  if (e.target.closest('#rxHideUsd')) { riSetHideUsd(!RI.hideUsd); return; }
  if (e.target.closest('#riskRetry')) { if (RI.tab !== 'xray') riskLoad(RI.tab, true); return; }
  if (e.target.closest('#rxRun')) { runRiskXray(); return; }
};
$('#riskBody').addEventListener('input', e => { if (e.target && /^rx(Pos|Eq|Dd)$/.test(e.target.id)) riSaveXrayForm(); });
$('#riskBody').addEventListener('keydown', e => {
  if (e.target && e.target.id === 'rxPos' && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); runRiskXray(); }
});
let IC = { k: '', d: null }, emaVersion = 1;
function indData() {
  if (!candles.length) return null;
  const f = candles[0], l = candles[candles.length - 1];
  const key = `${S.sym}|${S.tf}|${candles.length}|${f.t}|${l.t}|${l.c}|${l.v}|${emaVersion}|${S.volEma}|${S.macdCfg.join(',')}|${S.boll}|${S.vwap}|${S.rsi}`;
  if (IC.k !== key) {
    const cl = candles.map(c => c.c), vols = candles.map(c => c.v), emaMap = {};
    for (const em of S.emas) if (em.on) emaMap[em.p] = emaTV(cl, em.p);
    const volEma = emaTV(vols, S.volEma), rvol = vols.map((v, i) => (volEma[i] && volEma[i] > 0) ? v / volEma[i] : 1);
    const macdObj = calcMACD(cl, S.macdCfg[0], S.macdCfg[1], S.macdCfg[2]);
    const r = rsi(cl, 14);
    const bb = S.boll ? boll(cl) : null;
    const vwap = S.vwap ? calcVWAP(candles, S.tf) : null;
    IC = { k: key, d: { emaMap, volEma, rvol, macd: macdObj, rsi: r, rma: smaN(r, 14), bb, vwap } };
  }
  return IC.d;
}

// ---------------- Footprint timers / responsive viewport ----------------
function vpMetrics(W) {
  if (window.innerWidth <= 680) {
    return { tier: 'phone', axisW: 62, vpW: (W - 62) < 380 ? 0 : 38, statsLabels: ['Vol', 'Δ', 'Time'], statsH: 48, cvdH: 42, defaultBarW: clamp((W - 62) / 3.8, 56, 80), defaultOff: 0.22 };
  }
  if (window.innerWidth <= 1099) {
    return { tier: 'tablet', axisW: 70, vpW: 54, statsLabels: ['Vol', 'Δ', 'Δ%', 'Liq', 'Time'], statsH: 76, cvdH: 56, defaultBarW: clamp((W - 70) / 6.8, 72, 102), defaultOff: 0.35 };
  }
  return { tier: 'desktop', axisW: 78, vpW: 84, statsLabels: ['Vol', 'Δ', 'Δ%', 'MaxΔ', 'MinΔ', 'Liq', 'Time'], statsH: 112, cvdH: 82, defaultBarW: 110, defaultOff: 0.55 };
}
function syncFpLiveUI() {
  // Single merged "Latest" pill (Phase 4): the old in-chart LIVE/FOLLOW toggle stays
  // in the DOM for hook compatibility but is never shown.
  const b = $('#fpLiveBtn');
  if (b) b.style.display = 'none';
  if (typeof syncLatestPill === 'function') syncLatestPill();
}
function pauseFpFollow() {
  if (!S.fp) return;
  V.fpFollow = false; V.fpUserAt = Date.now();
  syncFpLiveUI();
}
function resumeFpFollow() {
  V.fpFollow = true; V.fpUserAt = 0;
  V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
  if (V.yman) { V.yman = false; const ab = $('#bAuto'); if (ab) ab.classList.add('on'); }
  syncFpLiveUI(); requestPaint(true);
}
function applyResponsiveFpDefaults() {
  const el = $('#cv'); if (!el) return;
  const W = el.clientWidth || window.innerWidth;
  const vm = vpMetrics(W);
  S.fpBarW = vm.defaultBarW; V.fpOff = vm.defaultOff;
  V.fpFollow = true; V.fpUserAt = 0; V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
  V.fpLastBarT = fpBars.length ? fpBars[fpBars.length - 1].t : 0;
  fpAutoStepCand = 0; fpAutoStepSince = 0;
  syncFpLiveUI();
}

// ---------------- Health / LEDs / bad-network saver ----------------
function setLed(el, mode) {
  if (!el) return;
  el.classList.remove('led-live', 'led-warn', 'led-alert');
  if (mode) el.classList.add(mode);
}
function syncHealthLeds(overrideState, overrideMsg, lat) {
  const h = meta.health || {};
  const invBad = (h.invariantFailures || 0) + clientInvFails > 0;
  const hasWarn = (h.gapEvents || 0) > 0 || h.rateLimited || lowNet;
  const pill = $('#statusPill'), symLed = $('#symLed'), st = $('#stext');
  if (!pill || !st) return;
  if (overrideState === 'reconnecting' || overrideState === 'error' || invBad) {
    setLed(pill, 'led-alert'); setLed(symLed, 'led-alert');
    st.textContent = invBad ? 'INV ERR' : prettyText(overrideMsg || 'OFFLINE');
  } else if (overrideState === 'loading' || hasWarn) {
    setLed(pill, 'led-warn'); setLed(symLed, 'led-warn');
    st.textContent = overrideState === 'loading' ? 'SYNCING' : (h.gapEvents > 0 ? `GAP ${h.gapEvents}` : (h.rateLimited ? '429 PARTIAL' : 'DEGRADED'));
  } else if (overrideState === 'live' || lastMsgTs > 0) {
    setLed(pill, 'led-live'); setLed(symLed, 'led-live');
    st.textContent = lat ? `LIVE ${lat}ms` : 'LIVE';
  }
}
function checkLowNet() {
  const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
  const slowConn = !!(conn && (conn.saveData || /^(slow-)?2g$|^3g$/.test(conn.effectiveType || '')));
  const stale = lastMsgTs > 0 && (Date.now() - lastMsgTs > 3500);
  lowNet = slowConn || stale;
  document.documentElement.classList.toggle('low-net', lowNet);
}
setInterval(() => { checkLowNet(); syncHealthLeds(); }, 1500);

// ---------------- Formatters & tick math ----------------
const decFor = p => { const a = Math.abs(p || 0); return (!a || a >= 1000) ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.1 ? 5 : a >= 0.001 ? 6 : 8; };
const fUsd = n => Math.abs(n) >= 1e6 ? '$' + intlNum(n / 1e6, 2) + 'M' : Math.abs(n) >= 1e3 ? '$' + intlNum(n / 1e3, 1) + 'K' : '$' + intlNum(n || 0, 0);
const baseAsset = () => String(S.sym || '').replace(/(USDT|USDC|BUSD)$/, '') || 'qty';
const stepPrice = () => fpStepMult * meta.tickSpec.rawNum;
const stepDec = () => { const s = stepPrice(); if (s >= 1) return 0; const d = meta.tickSpec.decimals; const mag = Math.floor(Math.log10(fpStepMult)); return Math.max(0, d - mag); };

// ---------------- Data merge: klines vs footprint bars ----------------
function rebuildCandles() {
  candles = Array.from(klinesMap.keys()).sort((a, b) => a - b).map(t => klinesMap.get(t));
  IC.k = ''; SMC_CACHE.k = '';
}
function buildFpBar(t, k, f, cum) {
  const ld = meta.lotDecimals;
  if (f && f.fp) {
    const tot = fpResolveBarTotals(f, k, ld, FP.lotsToNum);
    const px = (f.pt && k) ? { o: k.o, h: k.h, l: k.l, c: k.c } : { o: f.o, h: f.h, l: f.l, c: f.c };
    const bar = { ...f, ...px, ...tot, cvdOpen: cum, cvdClose: tot.d == null ? cum : cum + tot.d };
    return { bar, d: tot.d || 0 };
  }
  if (!k) return null;
  const tot = fpResolveBarTotals(null, k, ld, FP.lotsToNum);
  const bar = { t, o: k.o, h: k.h, l: k.l, c: k.c, ...tot, fp: false, pt: false, liqs: [], levels: new Map(), rev: 0, cvdOpen: cum, cvdClose: tot.d == null ? cum : cum + tot.d };
  return { bar, d: tot.d || 0 };
}
function rebuildFpBars(onlyLast = false) {
  const allTimes = Array.from(new Set([...klinesMap.keys(), ...fpBarsMap.keys()])).sort((a, b) => a - b).slice(-120);
  if (onlyLast && fpBars.length && allTimes.length === fpBars.length) {
    let same = true;
    for (let i = 0; i < allTimes.length - 1; i++) if (fpBars[i].t !== allTimes[i]) { same = false; break; }
    const t = allTimes[allTimes.length - 1];
    if (same && fpBars[fpBars.length - 1].t === t) {
      const prev = fpBars[fpBars.length - 1];
      const built = buildFpBar(t, klinesMap.get(t), fpBarsMap.get(t), prev.cvdOpen);
      if (built) { fpBars[fpBars.length - 1] = built.bar; cvdTotal = built.bar.cvdClose; }
      return;
    }
  }
  let cum = 0;
  fpBars = allTimes.map(t => {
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
  if (S.fp && fpStepAuto) computeAutoStep();
}
function fpMarkPartial(t, sinceTs) {
  if (t == null || !isFinite(t)) return;
  const since = (sinceTs != null && isFinite(sinceTs)) ? sinceTs : Date.now();
  const prev = fpPartialSince.get(t);
  const mergedSince = prev != null ? Math.min(prev, since) : since;
  fpPartialSince.set(t, mergedSince);
  const b = fpBarsMap.get(t);
  if (b) {
    if (!b.pt || b.ptSince !== mergedSince) b.rev++;
    b.pt = true; b.ptSince = mergedSince;
  }
}
function fpClearPartial(t) {
  fpPartialSince.delete(t);
  const b = fpBarsMap.get(t);
  if (b && (b.pt || b.ptSince != null)) { b.pt = false; b.ptSince = null; b.rev++; }
}
function fpNewBar(t, price) {
  const partialSince = fpPartialSince.get(t);
  const bar = {
    t, o: price, h: price, l: price, c: price,
    bL: 0n, aL: 0n, tL: 0n, dL: 0n, mnL: 0n, mxL: 0n, llL: 0n, lsL: 0n,
    cnt: 0, fp: true, pt: partialSince != null, ptSince: partialSince != null ? partialSince : null,
    liqs: [], levels: new Map(), rev: 0, ld: meta.lotDecimals,
  };
  fpBarsMap.set(t, bar);
  return bar;
}
function fpBookTrade(b, price, qty, isBuyerMaker) {
  const barLd = Number.isFinite(b.ld) ? b.ld : meta.lotDecimals;
  const lots = Math.round(qty * Math.pow(10, barLd));
  if (lots <= 0) return false;
  const tickIdx = Math.round(price / meta.tickSpec.rawNum);
  if (b.cnt > 0) { b.c = price; if (price > b.h) b.h = price; if (price < b.l) b.l = price; }
  else { b.o = b.h = b.l = b.c = price; }
  b.cnt++; b.rev++;
  const lv = b.levels.get(tickIdx) || [0n, 0n];
  if (isBuyerMaker) { lv[0] += BigInt(lots); b.bL += BigInt(lots); b.dL -= BigInt(lots); }
  else { lv[1] += BigInt(lots); b.aL += BigInt(lots); b.dL += BigInt(lots); }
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
  const ivm = IV[S.tf] || 6e4;
  const t = Math.floor(ts / ivm) * ivm;
  if (aid) {
    if (aid <= meta.health.lastAggId) { meta.health.dedupCount++; return; }
    if (meta.health.lastAggId > 0 && aid > meta.health.lastAggId + 1) {
      meta.health.gapEvents++;
      fpMarkPartial(t, ts);
    }
    meta.health.lastAggId = aid;
  }
  const b = fpBarsMap.get(t) || fpNewBar(t, price);
  if (!fpBookTrade(b, price, qty, isBuyerMaker)) return;
  tpsQ.push(Date.now());
  if (tpsQ.length > 8000) tpsQ.splice(0, tpsQ.length - 8000);
  meta.health.lastMsgMs = Date.now();
  if (b.cnt % 25 === 0) {
    const inv = FP.verifyBarInvariant(b);
    if (!inv.ok) {
      clientInvFails++;
      meta.health.lastError = `Client inv: ${inv.err}`;
      syncHealthLeds();
    }
  }
  if (price * qty >= (meta.whaleUsd || 100000)) {
    tape.unshift({ kind: 'trade', t: ts, p: price, q: qty, n: price * qty, s: isBuyerMaker ? 'SELL' : 'BUY' });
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
    meta.health.lastError = 'backfill unavailable';
    fpMarkPartial(barT, Date.now());
    const buf = FP_BF.buffer.splice(0);
    for (const t of buf) fpAddTrade(t.p, t.q, t.T, !t.m, t.a);
    rebuildFpBars(); requestPaint(true);
  };
  apiGet(`/market/agg-trades?symbol=${encodeURIComponent(S.sym)}&interval=${encodeURIComponent(S.tf)}&barOpen=${barT}`)
    .then(resp => {
      if (g !== gen || token !== FP_BF.token) return;
      const trades = Array.isArray(resp && resp.trades) ? resp.trades : [];
      const complete = !!(resp && resp.complete === true);
      const fromTs = (resp && +resp.from_ts > 0) ? +resp.from_ts : barT;
      let b = fpBarsMap.get(barT);
      const keepLiqs = b ? { liqs: b.liqs || [], llL: b.llL || 0n, lsL: b.lsL || 0n } : null;
      const firstPx = trades.length ? +trades[0].p : (b ? +b.c : (+(meta.last) || 0));
      if (b) fpBarsMap.delete(barT);
      if (trades.length || keepLiqs) {
        b = fpNewBar(barT, firstPx > 0 ? firstPx : 1);
        if (keepLiqs) { b.liqs = keepLiqs.liqs; b.llL = keepLiqs.llL; b.lsL = keepLiqs.lsL; }
      }
      let maxA = 0;
      for (const tr of trades) {
        const price = +tr.p, qty = +tr.q, ts = +tr.T, aid = +tr.a;
        if (!(price > 0) || !(qty > 0)) continue;
        if (!b) b = fpNewBar(barT, price);
        if (fpBookTrade(b, price, qty, !tr.m)) { if (aid > maxA) maxA = aid; }
      }
      if (b) {
        if (complete) { fpClearPartial(barT); }
        else { fpMarkPartial(barT, fromTs); }
      }
      if (maxA > meta.health.lastAggId) meta.health.lastAggId = maxA;
      FP_BF.loading = false;
      const buf = FP_BF.buffer.splice(0);
      for (const t of buf) fpAddTrade(t.p, t.q, t.T, !t.m, t.a);
      rebuildFpBars(); requestPaint(true);
    })
    .catch(fail);
}
function fpApplyKline(c) {
  const b = fpBarsMap.get(c.t);
  if (!b || !b.fp) return;
  b.o = c.o; b.h = c.h; b.l = c.l; b.c = c.c;
  b.rev++;
}
function fpApplyLiq(data) {
  const o = (data && data.o) ? data.o : (data || {});
  const side = String(o.S || 'SELL');
  const price = +(o.ap || o.p || meta.last || 0);
  const qty = +(o.q || 0);
  const ts = +(o.T || data.E || Date.now());
  if (!(price > 0) || !(qty > 0)) return;
  const ivm = IV[S.tf] || 6e4;
  const t = Math.floor(ts / ivm) * ivm;
  const b = fpBarsMap.get(t) || fpNewBar(t, price);
  const lots = Math.round(qty * Math.pow(10, Number.isFinite(b.ld) ? b.ld : meta.lotDecimals));
  if (side === 'SELL') b.llL += BigInt(lots); else b.lsL += BigInt(lots);
  b.liqs = b.liqs || [];
  if (b.liqs.length < 30) b.liqs.push({ t: ts, p: price, q: qty, n: price * qty, s: side });
  tape.unshift({ kind: 'liq', t: ts, p: price, q: qty, n: price * qty, s: side });
  if (tape.length > 80) tape.length = 80;
  renderTapeUI();
  if (!isInteracting()) flashLiqRail();
  meta.health.lastMsgMs = Date.now();
}
function computeAutoStep(force = false) {
  const sample = fpBars.filter(b => b.fp && b.h > b.l).slice(-18);
  if (!sample.length) return;
  const ranges = sample.map(b => (b.h - b.l) / meta.tickSpec.rawNum).sort((a, b) => a - b);
  const target = (ranges[Math.floor(ranges.length / 2)] || 100) / 15;
  let chosen = NICE_MULTS[0];
  for (const m of NICE_MULTS) { chosen = m; if (m >= target) break; }
  if (force || !fpAutoStepCand) {
    fpStepMult = chosen; fpAutoStepCand = chosen; fpAutoStepSince = 0;
  } else if (chosen !== fpStepMult) {
    const now = Date.now();
    if (chosen !== fpAutoStepCand) { fpAutoStepCand = chosen; fpAutoStepSince = now; }
    else if (now - fpAutoStepSince > 4000) { fpStepMult = chosen; fpAutoStepCand = chosen; fpAutoStepSince = 0; }
  } else {
    fpAutoStepCand = fpStepMult; fpAutoStepSince = 0;
  }
  updateStepLabel();
}
function updateStepLabel() {
  const el = $('#stepLabel'), btn = $('#stepAutoBtn');
  if (el) el.textContent = (fpStepAuto ? 'A:' : '') + intlNum(stepPrice(), stepDec());
  if (btn) btn.classList.toggle('on', fpStepAuto);
}

// ---------------- Footprint analytics ----------------
function analyzeBar(b, isClosed) {
  const mult = fpStepMult;
  const key = `${b.t}|${b.rev}|${mult}|${S.fpRatio}|${S.fpMinVol}|${S.fpVaPct}|${S.fpStack}|${isClosed ? 1 : 0}|${b.pt ? 1 : 0}`;
  const c = fpCache.get(b.t);
  if (c && c.key === key) return c.data;
  const partial = !!b.pt;

  const ld = Number.isFinite(b.ld) ? b.ld : meta.lotDecimals, rowMap = new Map();
  if (b.fp && b.levels.size) {
    for (const [ti, pair] of b.levels.entries()) {
      const ri = Math.floor(ti / mult) * mult;
      let r = rowMap.get(ri);
      if (!r) {
        r = { rIdx: ri, price: FP.tickIdxToPrice(ri, meta.tickSpec), bL: 0n, aL: 0n, bid: 0, ask: 0, tot: 0, delta: 0, buyImb: false, sellImb: false, inVA: false, isPOC: false };
        rowMap.set(ri, r);
      }
      r.bL += pair[0]; r.aL += pair[1];
    }
  }
  const rows = Array.from(rowMap.values()).sort((a, b) => a.rIdx - b.rIdx);
  let maxRowVol = 0, maxDeltaAbs = 0, totVol = 0, pocIdx = -1;
  for (let i = 0; i < rows.length; i++) {
    const r = rows[i];
    r.bid = FP.lotsToNum(r.bL, ld); r.ask = FP.lotsToNum(r.aL, ld);
    r.tot = r.bid + r.ask; r.delta = r.ask - r.bid; totVol += r.tot;
    if (r.tot > maxRowVol) { maxRowVol = r.tot; pocIdx = i; }
    if (Math.abs(r.delta) > maxDeltaAbs) maxDeltaAbs = Math.abs(r.delta);
  }
  let pocRow = null, vahRow = null, valRow = null;
  if (pocIdx >= 0 && !partial) {
    pocRow = rows[pocIdx]; pocRow.isPOC = pocRow.inVA = true;
    let acc = pocRow.tot, lo = pocIdx, hi = pocIdx, targ = totVol * (S.fpVaPct / 100);
    while (acc < targ && (lo > 0 || hi < rows.length - 1)) {
      const uv = hi + 1 < rows.length ? rows[hi + 1].tot : -1;
      const dv = lo - 1 >= 0 ? rows[lo - 1].tot : -1;
      if (uv >= dv) { hi++; rows[hi].inVA = true; acc += rows[hi].tot; }
      else { lo--; rows[lo].inVA = true; acc += rows[lo].tot; }
    }
    vahRow = rows[hi]; valRow = rows[lo];
  }
  const minR = rows.length ? rows[0].rIdx : 0, maxR = rows.length ? rows[rows.length - 1].rIdx : 0;
  let imbCnt = 0;
  if (!partial) {
    for (const r of rows) {
      if (r.rIdx > minR) {
        const opp = (rowMap.get(r.rIdx - mult) || { bid: 0 }).bid;
        if (r.ask >= S.fpMinVol && r.ask > 0 && (opp === 0 || r.ask / opp >= S.fpRatio)) { r.buyImb = true; imbCnt++; }
      }
      if (r.rIdx < maxR) {
        const opp = (rowMap.get(r.rIdx + mult) || { ask: 0 }).ask;
        if (r.bid >= S.fpMinVol && r.bid > 0 && (opp === 0 || r.bid / opp >= S.fpRatio)) { r.sellImb = true; imbCnt++; }
      }
    }
  }
  const stacked = [];
  if (!partial) {
    for (const side of ['buy', 'sell']) {
      let run = [];
      for (const r of rows) {
        const flag = side === 'buy' ? r.buyImb : r.sellImb;
        if (flag && (!run.length || r.rIdx === run[run.length - 1].rIdx + mult)) run.push(r);
        else {
          if (run.length >= S.fpStack) stacked.push({ side, loP: run[0].price, hiP: FP.tickIdxToPrice(run[run.length - 1].rIdx + mult, meta.tickSpec) });
          run = flag ? [r] : [];
        }
      }
      if (run.length >= S.fpStack) stacked.push({ side, loP: run[0].price, hiP: FP.tickIdxToPrice(run[run.length - 1].rIdx + mult, meta.tickSpec) });
    }
  }
  const uaHigh = (!partial && isClosed && rows.length >= 2 && rows[rows.length - 1].bid > 0 && rows[rows.length - 1].ask > 0) ? rows[rows.length - 1].price + stepPrice() * 0.5 : null;
  const uaLow = (!partial && isClosed && rows.length >= 2 && rows[0].bid > 0 && rows[0].ask > 0) ? rows[0].price + stepPrice() * 0.5 : null;

  let div = null, abs = null;
  if (b.fp && !partial && b.v > 0 && b.d != null) {
    const dr = b.d / b.v;
    if (b.c > b.o && dr < -0.05) div = 'bear';
    else if (b.c < b.o && dr > 0.05) div = 'bull';
    const rng = b.h - b.l;
    if (rng > 0 && rows.length >= 4) {
      const t2 = rows.slice(-2), tv = t2.reduce((s, x) => s + x.tot, 0), td = t2.reduce((s, x) => s + x.delta, 0);
      if (tv >= b.v * 0.18 && td > 0 && (b.h - Math.max(b.o, b.c)) / rng >= 0.30) abs = 'sell';
      const b2 = rows.slice(0, 2), bv = b2.reduce((s, x) => s + x.tot, 0), bd = b2.reduce((s, x) => s + x.delta, 0);
      if (bv >= b.v * 0.18 && bd < 0 && (Math.min(b.o, b.c) - b.l) / rng >= 0.30) abs = 'buy';
    }
  }
  const data = { rows, rowMap, maxRowVol, maxDeltaAbs, pocRow, vahRow, valRow, stacked, uaHigh, uaLow, div, abs, imbCnt };
  fpCache.set(b.t, { key, data });
  return data;
}

// ---------------- Layer chips / setup sync ----------------
function renderLayerChips() {
  const el = $('#cLayers'); if (!el) return;
  if (S.centerTab === 'ta') {
    el.replaceChildren();
    [['trendline','Trend'],['hline','HLine'],['fibRetrace','Fib GP'],['orderBlock','OB'],['fvg','FVG'],['longPos','Long'],['shortPos','Short'],['text','Text']].forEach(([id, lbl]) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'smc-lbtn'; b.textContent = lbl;
      b.onclick = () => TA?.setTool(id); el.appendChild(b);
    });
    return;
  }
  const frag = document.createDocumentFragment();
  if (S.centerTab === 'smc') {
    for (const [k, lbl] of SMC_LAYER_META) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'smc-lbtn' + (S.smcLayers[k] ? ' on' : '');
      b.dataset.layer = k; b.textContent = lbl; frag.appendChild(b);
    }
    const p = document.createElement('span'); p.className = 'smc-pill'; p.style.marginLeft = 'auto';
    p.textContent = `Sw${S.smcCfg.sw}/In${S.smcCfg.it}`; frag.appendChild(p);
  } else {
    for (const [k, lbl] of FP_LAYER_META) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'smc-lbtn' + (S.fpLayers[k] ? ' on' : '');
      b.dataset.fplayer = k; b.textContent = lbl; frag.appendChild(b);
    }
    const p = document.createElement('span'); p.className = 'smc-pill'; p.style.marginLeft = 'auto';
    p.textContent = `${Math.round(S.fpRatio * 100)}% · VA${S.fpVaPct}%`; frag.appendChild(p);
  }
  el.replaceChildren(frag);
}
function syncFpSetupInputs() {
  const set = (id, v) => { const el = $('#' + id); if (el) el.value = v; };
  set('cfgRatio', Math.round(S.fpRatio * 100));
  set('cfgMinVol', S.fpMinVol);
  set('cfgStack', S.fpStack);
  set('cfgVa', S.fpVaPct);
  set('cfgWhale', meta.whaleUsd || 100000);
}
function commitFpCfg() {
  const r = $('#cfgRatio'); if (!r) return;
  S.fpRatio = Math.max(1.2, (parseFloat(r.value) || 300) / 100);
  S.fpMinVol = Math.max(0, parseFloat($('#cfgMinVol').value) || 0);
  S.fpStack = Math.max(2, parseInt($('#cfgStack').value, 10) || 3);
  S.fpVaPct = clamp(parseFloat($('#cfgVa').value) || 68, 50, 90);
  meta.whaleUsd = Math.max(500, parseFloat($('#cfgWhale').value) || 100000);
  fpCache.clear(); save(); renderLayerChips(); updateStepLabel(); updateCardsUI(); requestPaint(true);
}

// ---------------- Header / cards / depth / tape / movers UI ----------------
function updateMetaUI() {
  if (meta.last > 0) {
    const px = $('#px'); if (px) {
      px.textContent = fp(meta.last);
      if (prevLast !== null && meta.last !== prevLast) {
        // Price flash is capped at max 3 Hz and never forces a reflow.
        const nowF = performance.now();
        if (nowF - pxFlashAt >= 333) {
          pxFlashAt = nowF;
          px.classList.remove('fu', 'fd');
          px.classList.add(meta.last > prevLast ? 'fu' : 'fd');
          clearTimeout(pxFlashTimer);
          pxFlashTimer = setTimeout(() => { try { px.classList.remove('fu', 'fd'); } catch {} }, 720);
        }
      }
    }
    prevLast = meta.last;
    const dl = $('#domLast'); if (dl) dl.textContent = fp(meta.last);
    document.title = `${fp(meta.last)} ${meta.symbol} · sika_x7 v1.5`;
  }
  const pc = $('#pc');
  if (pc) { pc.textContent = (meta.pct24h >= 0 ? '+' : '') + intlNum(meta.pct24h || 0, 2) + '%'; pc.className = meta.pct24h >= 0 ? 'up' : 'dn'; }
  const sh = $('#sH'), sl = $('#sL'), sv = $('#sV'), sf = $('#sF'), so = $('#sO');
  if (sh) sh.textContent = meta.hi24 ? fp(meta.hi24) : '-';
  if (sl) sl.textContent = meta.lo24 ? fp(meta.lo24) : '-';
  if (sv) sv.textContent = meta.qv24 ? '$' + fv(meta.qv24) : '-';
  const cd = Math.max(0, (meta.nextFunding || 0) - Date.now()) / 1000 | 0;
  if (sf) sf.textContent = `${intlNum((meta.funding || 0) * 100, 4)}% (${pad(cd / 3600 | 0)}:${pad((cd % 3600 / 60) | 0)})`;
  if (so) so.textContent = meta.oi != null ? fv(meta.oi) + ' ' + baseAsset() : '-';
  const pf = $('#pFlowPill'); if (pf) pf.textContent = `Flow ${intlNum(meta.tps || 0, 1)}/s`;
}
function updateCardsUI() {
  const cardState = !loadOk ? 'loading' : STALE ? 'stale' : navigator.onLine === false ? 'offline' : 'ready';
  for (const id of ['#pulseCard', '#smcBar']) { const el = $(id); if (el) el.dataset.panelState = cardState; }
  const curFp = fpBars[fpBars.length - 1];
  if (curFp) {
    const set = (id, v) => { const el = $('#' + id); if (el) el.textContent = v; };
    set('pkVol', fv(curFp.v));
    const dm = v => {
      if (v == null || !isFinite(v)) return '—';
      const a = Math.abs(v || 0), s = v < 0 ? '-' : '+';
      if (a >= 1e9) return s + intlNum(a / 1e9, 1) + 'B';
      if (a >= 1e6) return s + intlNum(a / 1e6, 1) + 'M';
      if (a >= 1e3) return s + intlNum(Math.round(a / 1e3), 0) + 'K';
      return s + intlNum(a, 1);
    };
    set('pkMinMax', `${dm(curFp.maxD)}/${dm(curFp.minD)}`);
    const lq = (curFp.liqL || 0) + (curFp.liqS || 0);
    set('pkLiq', lq > 0 ? fv(lq) + ' ' + baseAsset() : '0');
    const hasAgg = curFp.av != null && curFp.bv != null && isFinite(curFp.av) && isFinite(curFp.bv);
    const totA = hasAgg ? ((curFp.av || 0) + (curFp.bv || 0)) : 0;
    const bp = totA > 0 ? Math.round((curFp.av / totA) * 100) : null;
    const ab = $('#aggBuyBar'), as = $('#aggSellBar');
    if (ab) ab.style.width = (bp == null ? 0 : bp) + '%';
    if (as) as.style.width = (bp == null ? 0 : 100 - bp) + '%';
    set('aggBuyTxt', bp == null ? 'Ask Lift —' : `Ask Lift ${bp}% (${fv(curFp.av)})`);
    set('aggSellTxt', bp == null ? 'Bid Hit —' : `Bid Hit ${100 - bp}% (${fv(curFp.bv)})`);
  }
  if (S.centerTab === 'ta' && TA) {
    const s = TA.getStateSummary();
    const p1 = $('#cPill1'), p2 = $('#cPill2'), p3 = $('#cPill3'), p4 = $('#cPill4'), dg = $('#cDiag');
    if (p1) { p1.textContent = `TOOL ${String(s.tool || '').toUpperCase()}`; p1.className = 'smc-pill'; }
    if (p2) { p2.textContent = `${s.count} DRW`; p2.className = 'smc-pill gold'; }
    if (p3) { p3.textContent = s.locked ? 'LOCKED' : 'EDITABLE'; p3.className = 'smc-pill ' + (s.locked ? 'bear' : 'bull'); }
    if (p4) { p4.textContent = s.hidden ? 'HIDDEN' : 'VISIBLE'; p4.className = 'smc-pill'; }
    if (dg) dg.innerHTML = `<b>TA Studio:</b> Draw over ${S.fp ? 'Footprint' : 'Candles+SMC'} · Tap <b>Code</b> (or Alt+B) to share/load booking codes.`;
    return;
  }
  if (S.centerTab === 'smc') {
    const smc = smcData(); if (!smc || !candles.length) return;
    const px = candles[candles.length - 1].c, sw = smc.sw.latest, it = smc.it.latest;
    const p1 = $('#cPill1'), p2 = $('#cPill2'), p3 = $('#cPill3'), p4 = $('#cPill4'), dg = $('#cDiag');
    if (p1) { p1.textContent = sw.trend === 1 ? 'SWING ▲' : sw.trend === -1 ? 'SWING ▼' : 'SWING ·'; p1.className = 'smc-pill ' + (sw.trend === 1 ? 'bull' : sw.trend === -1 ? 'bear' : ''); }
    if (p2) { p2.textContent = it.trend === 1 ? 'INT ▲' : it.trend === -1 ? 'INT ▼' : 'INT ·'; p2.className = 'smc-pill ' + (it.trend === 1 ? 'bull' : it.trend === -1 ? 'bear' : ''); }
    let zt = 'ZONE ·', zc = 'smc-pill';
    if (sw.top != null && sw.bot != null && sw.top > sw.bot) {
      const zp = clamp((px - sw.bot) / (sw.top - sw.bot) * 100, 0, 100);
      zt = zp < 45 ? `DISC ${intlNum(zp, 0)}%` : zp > 55 ? `PREM ${intlNum(zp, 0)}%` : `EQ ${intlNum(zp, 0)}%`;
      zc = 'smc-pill ' + (zp < 45 ? 'bull' : zp > 55 ? 'bear' : 'gold');
    }
    if (p3) { p3.textContent = zt; p3.className = zc; }
    if (p4) p4.textContent = `OB ${it.obs.length + sw.obs.length} · FVG ${smc.fvg.latest.length}`;
    const evs = [...smc.it.events, ...smc.sw.events].sort((a, b) => a.x1 - b.x1);
    const le = evs[evs.length - 1];
    if (dg) dg.innerHTML = `<b>Last Break:</b> ${le ? `${le.dir === 1 ? '▲' : '▼'} ${le.kind} @ ${fp(le.level)}` : 'Building structure…'}`;
    if (smcDetailOpen) {
      const obs = [...sw.obs.slice(-2).map(o => ({ ...o, t: 'SW OB' })), ...it.obs.slice(-3).map(o => ({ ...o, t: 'OB' }))].reverse()
        .map(o => `<div class="${o.dir === 1 ? 'up' : 'dn'}">${o.dir === 1 ? '▲' : '▼'} ${o.t}: ${fp(o.lo)}–${fp(o.hi)}</div>`).join('');
      const fvgs = smc.fvg.latest.slice(-4).reverse().map(f => `<div class="${f.dir === 1 ? 'up' : 'dn'}">${f.dir === 1 ? '▲' : '▼'} FVG: ${fp(f.bot)}–${fp(f.top)}</div>`).join('');
      const cd = $('#cDetail'); if (cd) cd.innerHTML = `<div class="fp-col"><h5>Order Blocks</h5>${obs || 'None'}</div><div class="fp-col"><h5>Fair Value Gaps</h5>${fvgs || 'None'}</div>`;
    }
  } else if (curFp) {
    const an = analyzeBar(curFp, false), sd = stepDec();
    const dC = (curFp.d != null && isFinite(curFp.d)) ? curFp.d : null;
    const dp = (dC != null && curFp.v > 0) ? (dC / curFp.v) * 100 : null;
    const p1 = $('#cPill1'), p2 = $('#cPill2'), p3 = $('#cPill3'), p4 = $('#cPill4'), dg = $('#cDiag');
    if (p1) { p1.textContent = `Δ ${dC == null ? '—' : (dC >= 0 ? '+' : '') + fv(dC)} (${dp == null ? '—' : (dp >= 0 ? '+' : '') + intlNum(dp, 1) + '%'})`; p1.className = 'smc-pill ' + (dC == null ? '' : dC >= 0 ? 'bull' : 'bear'); }
    if (p2) { p2.textContent = `CVD ${(cvdTotal >= 0 ? '+' : '') + fv(cvdTotal)}`; p2.className = 'smc-pill ' + (cvdTotal >= 0 ? 'bull' : 'bear'); }
    if (p3) { p3.textContent = an.pocRow ? `POC ${fp(an.pocRow.price, sd)}` : 'POC --'; p3.className = 'smc-pill gold'; }
    if (p4) p4.textContent = `IMB ${an.imbCnt} · STK ${an.stacked.length}`;
    const warnLed = $('#fpWarnLed');
    if (warnLed) {
      if (an.div || an.abs || an.stacked.length) { warnLed.style.display = 'inline-flex'; setLed(warnLed, 'led-warn'); }
      else warnLed.style.display = 'none';
    }
    const notes = [];
    if (an.div === 'bear') notes.push('Bearish Δ DIV'); else if (an.div === 'bull') notes.push('Bullish Δ DIV');
    if (an.abs === 'sell') notes.push('Upper ABS'); else if (an.abs === 'buy') notes.push('Lower ABS');
    const va = an.valRow && an.vahRow ? `VA ${fp(an.valRow.price, sd)}–${fp(an.vahRow.price, sd)}` : 'Building VA';
    if (dg) dg.innerHTML = `<b>Flow Read:</b> ${va} · ${notes.join(' · ') || (curFp.fp ? 'Tick-level active' : 'OHLC seed')}${meta.health.gapEvents > 0 ? ` · <span class="gold">Gaps:${meta.health.gapEvents}</span>` : ''}`;
    if (smcDetailOpen) {
      const h = meta.health || {};
      const stk = an.stacked.map(z => `<div class="${z.side === 'buy' ? 'up' : 'dn'}">${z.side === 'buy' ? '▲ Buy' : '▼ Sell'} ${fp(z.loP, sd)}–${fp(z.hiP, sd)}</div>`).join('');
      const cd = $('#cDetail'); if (cd) cd.innerHTML = `
        <div class="fp-col"><h5>Value Area (${S.fpVaPct}%)</h5><div>VAH: <b class="dn">${an.vahRow ? fp(an.vahRow.price + stepPrice(), sd) : '-'}</b></div><div>POC: <b class="gold">${an.pocRow ? fp(an.pocRow.price, sd) : '-'}</b></div><div>VAL: <b class="up">${an.valRow ? fp(an.valRow.price, sd) : '-'}</b></div></div>
        <div class="fp-col"><h5>Active Stacks</h5>${stk || '<span style="color:var(--mut)">None on bar</span>'}</div>
        <div class="fp-col"><h5>Zero-Silent-Error Health</h5>
          <div>AggID: <b>${h.lastAggId || 0}</b> · Dedup: <b>${h.dedupCount || 0}</b></div>
          <div>Gaps: <b class="${h.gapEvents > 0 ? 'gold' : ''}">${h.gapEvents || 0}</b> · InvFail: <b class="${(h.invariantFailures + clientInvFails) > 0 ? 'dn' : 'up'}">${(h.invariantFailures || 0) + clientInvFails}</b></div>
          <div>RC(m/p): <b>${h.wsMarketReconnects || 0}/${h.wsPublicReconnects || 0}</b> · Net: <b>${lowNet ? 'SAVER' : 'FAST'}</b></div>
        </div>`;
    }
  }
}
function renderDepthUI() {
  const asks = depth.a.slice(0, 11), bids = depth.b.slice(0, 11);
  const domPane = $('#paneDom');
  if (!asks.length && !bids.length) {
    if (domPane && DOCK_OPEN && DOCK_TAB === 'book' && !isInteracting()) setPanelState(domPane, navigator.onLine === false ? 'offline' : 'loading', navigator.onLine === false ? 'Offline — reconnecting…' : 'Waiting for order book…');
    return;
  }
  if (domPane) setPanelState(domPane, 'ready');
  const aSum = asks.reduce((s, x) => s + x[1], 0), bSum = bids.reduce((s, x) => s + x[1], 0);
  const bp = Math.round((bSum / (aSum + bSum || 1)) * 100);
  const bk = $('#pkBook'); if (bk) bk.textContent = `${bp}B / ${100 - bp}A`;
  if (asks.length && bids.length) {
    const sp = asks[0][0] - bids[0][0], bps = bids[0][0] > 0 ? (sp / bids[0][0]) * 10000 : 0;
    const ticks = meta.tickSpec.rawNum > 0 ? sp / meta.tickSpec.rawNum : 0;
    const tickTxt = (ticks >= 0.5 && Math.abs(ticks - Math.round(ticks)) < 0.05) ? `${Math.round(ticks)}t · ` : '';
    const ds = $('#domSpread'); if (ds) ds.textContent = `${intlNum(sp, meta.pricePrec)} (${tickTxt}${intlNum(bps, 2)}bp)`;
    const pp = $('#pSpreadPill'); if (pp) pp.textContent = `Spread ${tickTxt}${intlNum(bps, 2)}bp`;
  }
  // DOM ladder rows only exist for the active Book dock tab.
  if (!DOCK_OPEN || DOCK_TAB !== 'book' || isInteracting()) return;
  if (!asks.length && !bids.length) return;
  const maxQ = Math.max(...asks.map(x => x[1]), ...bids.map(x => x[1]), 1e-9);
  const build = (list, cls) => {
    const frag = document.createDocumentFragment(); let cum = 0;
    const rows = list.map(([p, q]) => { cum += q; return { p, q, cum }; });
    for (const r of (cls === 'ask' ? rows.reverse() : rows)) {
      const d = document.createElement('div'); d.className = 'dom-row ' + cls;
      const bar = document.createElement('div'); bar.className = 'dom-bar'; bar.style.width = Math.min(100, (r.q / maxQ) * 100).toFixed(1) + '%';
      const c1 = document.createElement('span'); c1.className = 'dp'; c1.textContent = fp(r.p);
      const c2 = document.createElement('span'); c2.className = 'dq'; c2.textContent = fv(r.q);
      const c3 = document.createElement('span'); c3.className = 'dc'; c3.textContent = fv(r.cum);
      d.append(bar, c1, c2, c3); frag.appendChild(d);
    }
    return frag;
  };
  const da = $('#domAsks'), db = $('#domBids');
  if (da) da.replaceChildren(build(asks, 'ask'));
  if (db) db.replaceChildren(build(bids, 'bid'));
}
function renderTapeUI() {
  if (isInteracting()) return;
  const pp = $('#pulsePrints'), top = tape.slice(0, 2);
  if (pp) {
    pp.classList.toggle('on', top.length > 0);
    if (!top.length) { pp.replaceChildren(); }
    else {
      const pf = document.createDocumentFragment();
      for (const it of top) {
        const d = document.createElement('div'); d.className = 'pp-row';
        const isLiq = it.kind === 'liq', tm = new Date(it.t);
        const c1 = document.createElement('span'); c1.style.color = 'var(--mut)'; c1.textContent = `${pad(tm.getHours())}:${pad(tm.getMinutes())}:${pad(tm.getSeconds())}`;
        const c2 = document.createElement('span'); c2.style.color = isLiq ? 'var(--gold)' : (it.s === 'BUY' ? 'var(--up)' : 'var(--dn)'); c2.textContent = isLiq ? (it.s === 'SELL' ? UI.longLiq : UI.shortLiq) : it.s;
        const c3 = document.createElement('span'); c3.textContent = fp(it.p);
        const c4 = document.createElement('span'); c4.style.color = 'var(--fg-hi)'; c4.textContent = fUsd(it.n);
        d.append(c1, c2, c3, c4); pf.appendChild(d);
      }
      pp.replaceChildren(pf);
    }
  }
  // Full tape ladder rows only exist for the active Tape dock tab.
  const pane = $('#paneTape'); if (!pane) return;
  if (!DOCK_OPEN || DOCK_TAB !== 'tape' || isInteracting()) return;
  if (!tape.length) {
    setPanelState(pane, navigator.onLine === false ? 'offline' : 'loading', navigator.onLine === false ? 'Offline — reconnecting…' : 'Waiting for the trade tape…');
    return;
  }
  setPanelState(pane, 'ready');
  const frag = document.createDocumentFragment();
  for (const it of tape.slice(0, 50)) {
    const d = document.createElement('div');
    const isLiq = it.kind === 'liq';
    d.className = 'tape-row ' + (isLiq ? 'liq' : (it.s === 'BUY' ? 'buy' : 'sell'));
    const tm = new Date(it.t), ts = `${pad(tm.getHours())}:${pad(tm.getMinutes())}:${pad(tm.getSeconds())}`;
    const c1 = document.createElement('span'); c1.style.color = 'var(--mut)'; c1.textContent = ts;
    const c2 = document.createElement('span'); c2.style.color = isLiq ? 'var(--gold)' : (it.s === 'BUY' ? 'var(--up)' : 'var(--dn)'); c2.textContent = isLiq ? (it.s === 'SELL' ? UI.longLiq : UI.shortLiq) : it.s;
    const c3 = document.createElement('span'); c3.textContent = fp(it.p);
    const c4 = document.createElement('span'); c4.style.textAlign = 'right'; c4.textContent = fUsd(it.n);
    d.append(c1, c2, c3, c4); frag.appendChild(d);
  }
  pane.replaceChildren(frag);
}
function renderMoversUI() {
  const listEl = $('#mvList'); if (!listEl) return;
  const q = (($('#mvSearch') && $('#mvSearch').value) || '').trim().toUpperCase();
  const base = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'XRPUSDT', 'DOGEUSDT'];
  const list = movers.length ? movers.filter(x => !q || x.sym.includes(q)) : base.filter(s => !q || s.includes(q)).map(s => ({ sym: s, px: 0, pct: 0, qv: 0 }));
  const pane = $('#paneMovers');
  if (pane) setPanelState(pane, 'ready');
  if (!list.length) { if (pane) setPanelState(pane, 'empty', 'No markets matched.'); return; }
  const frag = document.createDocumentFragment();
  for (const r of list.slice(0, 60)) {
    const d = document.createElement('div'); d.className = 'mv-row' + (r.sym === S.sym ? ' active' : ''); d.dataset.sym = r.sym;
    const l = document.createElement('div');
    const nm = document.createElement('strong'); nm.style.color = 'var(--fg-hi)'; nm.textContent = r.sym;
    const vl = document.createElement('div'); vl.style.cssText = 'font-size:11px;color:var(--mut)'; vl.textContent = r.qv ? `${UI.vol || 'Vol'} ${fUsd(r.qv)}` : 'Perpetual';
    l.append(nm, vl);
    const px = document.createElement('div'); px.textContent = r.px ? fp(r.px, decFor(r.px)) : '—';
    const pc = document.createElement('div'); pc.className = r.pct >= 0 ? 'up' : 'dn'; pc.style.textAlign = 'right'; pc.textContent = r.qv ? `${r.pct >= 0 ? '+' : ''}${intlNum(r.pct, 2)}%` : '';
    d.append(l, px, pc); frag.appendChild(d);
  }
  listEl.replaceChildren(frag);
}
function renderMovers() { renderMoversUI(); }
function loadMovers() { if (!movers.length) fetchMovers(); else renderMoversUI(); }

// ---------------- Canvas: shared candles + SMC or footprint ----------------
const tooltip = $('#tooltip');
let lastFcBottom = '', lastLatestShown = null, lastAutoOn = null;
// Cached stage geometry: updated on resize so canvas paints never read layout.
let STAGE = { W: 0, H: 0, lgH: 18 };
function measureStage() {
  const W = cv.clientWidth || 0, H = cv.clientHeight || 0;
  const lgEl = $('#lg');
  const lgH = lgEl ? (lgEl.getBoundingClientRect().height || 18) : 18;
  STAGE = { W, H, lgH };
  return STAGE;
}
function rrect(x, y, w, h, r) { ctx.beginPath(); if (ctx.roundRect) ctx.roundRect(x, y, w, h, r); else ctx.rect(x, y, w, h); }
function requestPaint(force = false) {
  if (force) { if (!raf) raf = requestAnimationFrame(draw); return; }
  const minGap = lowNet ? 250 : 16;
  const now = performance.now();
  if (now - lastPaintTs >= minGap) { if (!raf) raf = requestAnimationFrame(draw); }
  else if (!raf) { setTimeout(() => { if (!raf) raf = requestAnimationFrame(draw); }, minGap - (now - lastPaintTs)); }
}
function render() { requestPaint(true); }
function layout() {
  if (!STAGE.W || !STAGE.H) measureStage();
  const W = STAGE.W, H = STAGE.H;
  const T = Math.max(28, Math.round(STAGE.lgH + 14));
  const vm = vpMetrics(W);
  const fc = $('#flCtrl');
  const setFcBottom = (pxVal) => {
    const v = pxVal + 'px';
    if (fc && lastFcBottom !== v) { fc.style.bottom = v; lastFcBottom = v; }
  };
  if (S.fp) {
    const subH = vm.statsH + vm.cvdH;
    const pB = Math.max(90, H - subH);
    setFcBottom(subH + 8);
    return { W, H, L: 4, R: vm.axisW, pr: W - vm.axisW, T, pB, fullB: pB, statsTop: pB, cvdTop: pB + vm.statsH, vm };
  }
  const B = 20, fullB = H - B, totalH = Math.max(80, fullB - T), gap = 5, panes = [];
  // Compact indicator panes: cap VOL+MACD+RSI so candlesticks always keep >= 70% of the plot canvas.
  if (S.vol) panes.push({ id: 'vol', ratio: 0.085 });
  if (S.macd) panes.push({ id: 'macd', ratio: 0.105 });
  if (S.rsi) panes.push({ id: 'rsi', ratio: 0.085 });
  let gapUse = gap, subTotal = 0;
  if (panes.length) {
    const budget = Math.floor(totalH * 0.30);
    const n = panes.length;
    gapUse = n > 1 ? Math.min(gap, Math.max(2, Math.floor((budget * 0.12) / (n - 1)))) : 0;
    const maxH = Math.max(n, budget - gapUse * (n - 1));
    const desired = panes.map(p => Math.max(24, Math.round(totalH * p.ratio)));
    let sumDesired = desired.reduce((a, b) => a + b, 0);
    const sc = sumDesired > maxH ? maxH / sumDesired : 1;
    const heights = desired.map(h => Math.max(1, Math.floor(h * sc)));
    let sumH = heights.reduce((a, b) => a + b, 0);
    // Guard against rounding pushing the stack past its 30% budget.
    while (sumH > maxH) {
      let idx = heights.indexOf(Math.max(...heights));
      if (heights[idx] <= 1) break;
      heights[idx]--; sumH--;
    }
    panes.forEach((p, i) => { p.h = heights[i]; });
    subTotal = sumH + gapUse * (n - 1);
  }
  const pB = fullB - subTotal; let ct = pB + gapUse; const sub = {};
  for (const p of panes) { sub[p.id] = { t: ct, b: ct + p.h }; ct += p.h + gapUse; }
  // Keep the view controls in the candlestick pane, clear of the VOL/MACD/RSI lanes.
  setFcBottom(H - pB + 8);
  return { W, H, L: 6, R: vm.axisW, pr: W - vm.axisW, T, B, pB, fullB, sub, vm };
}
// ---------------- TA toolkit coordinate + view helpers ----------------
function idxToX(i, g) {
  if (S.fp) {
    const rightX = g.pr - (S.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
    return rightX - ((fpBars.length - 1 - i) + V.fpOff) * S.fpBarW - S.fpBarW * 0.5;
  }
  return g.pr - (candles.length - 1 - i + V.off) * S.bw - S.bw / 2;
}
function xToIdx(x, g) {
  if (S.fp) {
    const rightX = g.pr - (S.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
    return (fpBars.length - 1 + V.fpOff) - (rightX - x - S.fpBarW * 0.5) / S.fpBarW;
  }
  return (candles.length - 1 + V.off) - (g.pr - x - S.bw * 0.5) / S.bw;
}
const priceToY = (p, g, b) => g.T + (1 - (p - b.lo) / (b.hi - b.lo || 1)) * (g.pB - g.T);
const yToPrice = (y, g, b) => b.lo + (1 - (y - g.T) / (g.pB - g.T || 1)) * (b.hi - b.lo);
function focusTimeRange(t0, t1, lo, hi) {
  const bars = S.fp ? fpBars : candles; if (!bars.length) return;
  const tfMs = Math.max(1000, (meta.tfSec || 60) * 1000), g = layout();
  const toI = ts => {
    if (ts <= bars[0].t) return (ts - bars[0].t) / tfMs;
    if (ts >= bars[bars.length - 1].t) return (bars.length - 1) + (ts - bars[bars.length - 1].t) / tfMs;
    let a = 0, b = bars.length - 1;
    while (b - a > 1) { const m = (a + b) >> 1; if (bars[m].t <= ts) a = m; else b = m; }
    return a + (ts - bars[a].t) / Math.max(1, bars[b].t - bars[a].t);
  };
  const i0 = toI(Math.min(t0, t1)), i1 = toI(Math.max(t0, t1));
  const pad = Math.max(3, (i1 - i0) * 0.16), span = Math.max(10, (i1 - i0) + pad * 2);
  if (S.fp) {
    const rightX = g.pr - (S.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
    S.fpBarW = clamp((rightX - g.L) / span, 18, 220);
    V.fpOff = clamp((bars.length - 1) - (i1 + pad), -3, Math.max(10, bars.length));
    V.fpFollow = false; V.fpUserAt = Date.now();
    V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
    syncFpLiveUI();
  } else {
    S.bw = clamp((g.pr - g.L) / span, 1.5, 60);
    V.off = clamp((bars.length - 1) - (i1 + pad), -bars.length + 3, 60);
  }
  if (lo != null && hi != null && isFinite(lo) && isFinite(hi) && hi > lo) {
    const pp = (hi - lo) * 0.14;
    V.yman = true; V.yLo = Math.max(1e-10, lo - pp); V.yHi = hi + pp;
    const ab = $('#bAuto'); if (ab) ab.classList.remove('on');
  }
  requestPaint(true);
}
function switchFeed(sym, tf) {
  let changed = false;
  if (sym) {
    const s = String(sym).toUpperCase();
    if (s !== S.sym) { S.sym = s; $('#sym').value = s; changed = true; }
  }
  if (tf && IV[tf] && tf !== S.tf) { S.tf = tf; markTf(); changed = true; }
  if (!changed) { if (TA) TA.onChartSnapshot(S.sym, S.tf); return; }
  SMC_CACHE.k = ''; save(); load(); updateChatCtx();
}
function syncLatestPill(gIn) {
  const btn = $('#bLatest'); if (!btn) return;
  let show = false;
  if (S.fp) {
    if (fpBars.length) {
      const g = gIn || layout();
      const latestX = fpCenterX(fpBars.length - 1, g);
      const offscreen = latestX < g.L || latestX > g.pr;
      const offAway = !V.fpFollow || Math.abs(V.fpOff - g.vm.defaultOff) > 0.75;
      show = offscreen || offAway;
    }
  } else if (candles.length) {
    const g = gIn || layout();
    const latestX = g.pr - V.off * S.bw - S.bw / 2;
    const offscreen = latestX < g.L || latestX > g.pr;
    const offAway = Math.abs(V.off - 8) > 1.5;
    show = offscreen || offAway;
  }
  if (lastLatestShown !== show) {
    lastLatestShown = show;
    btn.hidden = !show;
    btn.classList.toggle('on', show);
  }
}
$('#bLatest') && ($('#bLatest').onclick = () => {
  stopPanInertia();
  if (S.fp) {
    const vm = layout().vm;
    V.fpFollow = true; V.fpUserAt = 0;
    V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
    V.fpOff = vm.defaultOff;
    syncFpLiveUI();
  } else {
    V.off = 8; V.yman = false;
    const ab = $('#bAuto'); if (ab) ab.classList.add('on');
  }
  save(); render();
});
function chartDpr() { return Math.min(window.devicePixelRatio || 1, frameMs < 8 ? 2.5 : 2); }
function draw() {
  raf = 0; lastPaintTs = performance.now();
  const dNow = lastPaintTs;
  if (lastDrawAt > 0) frameMs = frameMs * 0.9 + Math.min(120, Math.max(1, dNow - lastDrawAt)) * 0.1;
  lastDrawAt = dNow;
  if (!candles.length && !fpBars.length) { const lb = $('#bLatest'); if (lb) lb.hidden = true; return; }
  const g = layout(), { W, H } = g;
  if (!W || !H) return;
  const dpr = chartDpr();
  const px = v => Math.round(v * dpr) / dpr;
  if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
  const autoOn = !V.yman;
  if (lastAutoOn !== autoOn) { lastAutoOn = autoOn; const autoBtn = $('#bAuto'); if (autoBtn) autoBtn.classList.toggle('on', autoOn); }
  if (S.fp) drawFootprint(g); else drawCandlesticks(g);
  if (TA) TA.renderOverlay(ctx, g);
  syncLatestPill(g);
}
function drawWatermark(g) {
  ctx.save(); ctx.globalAlpha = C.isLight ? 0.05 : 0.04; ctx.fillStyle = C.fgHi;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  const pw = g.pr - g.L, ph = g.pB - g.T;
  const ws = clamp(pw / 9.5, 24, 68);
  ctx.font = `700 ${ws}px "Playfair Display", Georgia, serif`;
  ctx.fillText(meta.symbol, g.L + pw * 0.5, g.T + ph * 0.48);
  ctx.font = `600 ${clamp(pw / 42, 11, 18)}px Inter, sans-serif`;
  ctx.fillText(meta.tf.toUpperCase(), g.L + pw * 0.5, g.T + ph * 0.48 + ws * 0.7);
  ctx.restore();
}
function drawSmcOverlay(g, smc, X, Y, i0, bw, alphaScale) {
  if (!smc) return;
  const { L, T, pr, pB } = g, sw = smc.sw.latest, it = smc.it.latest;
  ctx.save(); ctx.globalAlpha = alphaScale;
  const zone = (x0, y0, w, h, color, a0, dashed) => {
    const hh = Math.max(2, h);
    const gr = ctx.createLinearGradient(x0, 0, x0 + w, 0);
    gr.addColorStop(0, withAlpha(color, a0)); gr.addColorStop(1, withAlpha(color, 0.03));
    ctx.fillStyle = gr; rrect(x0, y0, w, hh, 3); ctx.fill();
    ctx.fillStyle = withAlpha(color, 0.72);
    if (dashed) {
      ctx.save(); ctx.setLineDash([4, 3]); ctx.strokeStyle = withAlpha(color, 0.8); ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(x0 + 1, y0 + 1); ctx.lineTo(x0 + 1, y0 + hh - 1); ctx.stroke(); ctx.restore();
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
    ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
    const tw = ctx.measureText(label).width + 12, th = 16;
    const tx = Math.max(L + 3, pr - tw - 5);
    let ty = clamp(mid - th / 2, T + 2, pB - th - 2);
    const hit = y => tagBoxes.some(b => !(y + th + 2 <= b.y || y >= b.y + b.h + 2));
    if (hit(ty)) {
      let placed = false;
      for (let d = 1; d <= 24 && !placed; d++) {
        const up = ty - d * (th + 2), down = ty + d * (th + 2);
        if (up >= T + 2 && !hit(up)) { ty = up; placed = true; }
        else if (down <= pB - th - 2 && !hit(down)) { ty = down; placed = true; }
      }
    }
    tagBoxes.push({ y: ty, h: th });
    ctx.globalAlpha = 0.94; ctx.fillStyle = color; rrect(tx, ty, tw, th, 5); ctx.fill();
    ctx.globalAlpha = 1; ctx.fillStyle = inkOn(color); ctx.fillText(label, tx + 6, ty + th / 2 + 0.5);
    ctx.restore();
  };
  if (S.smcLayers.fvg) {
    for (const f of smc.fvg.latest.slice(-7)) {
      const color = f.dir === 1 ? C.up : C.dn;
      const x0 = clamp(X(f.idx) - bw / 2, L, pr - 8);
      const yT = Y(f.top), yB = Y(f.bot);
      zone(x0, yT, pr - x0, yB - yT, color, 0.10, true);
      zoneTag(f.dir === 1 ? 'Bull FVG' : 'Bear FVG', yT, yB, color);
    }
  }
  if (S.smcLayers.ob) {
    const obs = [
      ...it.obs.slice(-5).map(o => ({ ...o, lbl: 'OB' })),
      ...sw.obs.slice(-2).map(o => ({ ...o, lbl: 'SW OB' })),
    ];
    for (const o of obs) {
      const color = o.dir === 1 ? C.up : C.dn;
      const x0 = clamp(X(o.idx) - bw / 2, L, pr - 8);
      const yT = Y(o.hi), yB = Y(o.lo);
      zone(x0, yT, pr - x0, yB - yT, color, 0.16, false);
      zoneTag(`${o.dir === 1 ? 'Bull' : 'Bear'} ${o.lbl}`, yT, yB, color);
    }
  }
  if (alphaScale > 0.5) {
    const drawEv = (list, solid) => {
      for (const e of list) {
        if (e.x1 < i0 - 20) continue;
        const x0 = Math.max(L, X(e.x0)), x1 = Math.min(pr, X(e.x1)), y = Y(e.level);
        if (y < T || y > pB || x1 < L || x0 > pr) continue;
        ctx.strokeStyle = e.dir === 1 ? C.up : C.dn; ctx.fillStyle = ctx.strokeStyle;
        ctx.lineWidth = solid ? 1.5 : 1; ctx.setLineDash(solid ? [] : [4, 3]);
        ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke(); ctx.setLineDash([]);
        ctx.font = solid ? '700 11px Inter, sans-serif' : '600 11px Inter, sans-serif'; ctx.textAlign = 'center';
        ctx.fillText(e.kind, clamp((x0 + x1) / 2, L + 22, pr - 22), y + (e.dir === 1 ? -7 : 8));
      }
    };
    if (S.smcLayers.it) drawEv(smc.it.events.slice(-12), false);
    if (S.smcLayers.sw) drawEv(smc.sw.events.slice(-6), true);
    if (S.smcLayers.eq) drawEv(smc.eq.history.slice(-6), false);
    if (S.smcLayers.hl) {
      ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'right';
      if (sw.top != null) { ctx.strokeStyle = ctx.fillStyle = C.dn; ctx.beginPath(); ctx.moveTo(Math.max(L, X(sw.topI)), Y(sw.top)); ctx.lineTo(pr, Y(sw.top)); ctx.stroke(); ctx.fillText(sw.trend === -1 ? 'Strong High' : 'Weak High', pr - 5, Y(sw.top) - 7); }
      if (sw.bot != null) { ctx.strokeStyle = ctx.fillStyle = C.up; ctx.beginPath(); ctx.moveTo(Math.max(L, X(sw.botI)), Y(sw.bot)); ctx.lineTo(pr, Y(sw.bot)); ctx.stroke(); ctx.fillText(sw.trend === 1 ? 'Strong Low' : 'Weak Low', pr - 5, Y(sw.bot) + 8); }
    }
  }
  ctx.restore();
}
function drawCandlesticks(g) {
  if (!candles.length) return;
  const dpr = chartDpr();
  const px = v => Math.round(v * dpr) / dpr;
  const { W, H, L, R, T, B, pr, pB, fullB, sub } = g;
  drawWatermark(g);
  const len = candles.length, bw = S.bw, I = indData(), smc = S.showCenter ? smcData() : null;
  const X = i => pr - (len - 1 - i + V.off) * bw - bw / 2;
  const i0 = Math.max(0, Math.floor(len - 1 + V.off - (pr - L) / bw) - 1), i1 = Math.min(len - 1, Math.ceil(len - 1 + V.off) + 1);
  if (i0 < 12) more();
  let lo, hi;
  if (V.yman) { lo = V.yLo; hi = V.yHi; }
  else {
    hi = -Infinity; lo = Infinity;
    for (let i = i0; i <= i1; i++) { hi = Math.max(hi, candles[i].h); lo = Math.min(lo, candles[i].l); if (S.boll && I.bb && I.bb.up[i] != null) { hi = Math.max(hi, I.bb.up[i]); lo = Math.min(lo, I.bb.lo[i]); } }
    if (meta.last > 0 && isFinite(meta.last)) { hi = Math.max(hi, meta.last); lo = Math.min(lo, meta.last); }
    const sp = (hi - lo) || hi * 0.01; hi += sp * 0.1; lo -= sp * 0.09;
  }
  RNG = { lo, hi }; const Y = p => T + (hi - p) / (hi - lo) * (pB - T);
  const step = nice(hi - lo, Math.max(2, Math.floor((pB - T) / 52)));
  ctx.lineWidth = 1; ctx.strokeStyle = C.grid; ctx.fillStyle = C.mut; ctx.font = '500 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  const liveTickY = px(Y(clamp(+meta.last || candles[len - 1].c, lo, hi)));
  for (let p = Math.ceil(lo / step) * step, k = 0; p <= hi && k < 32; p += step, k++) {
    const y = px(Y(p)) + 0.5 / dpr; if (y < T || y > pB) continue;
    ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(pr, y); ctx.stroke();
    // Skip tick labels that would collide with the live price pill (±14px).
    if (Math.abs(y - (liveTickY + 0.5 / dpr)) > 14) ctx.fillText(fp(p), pr + 5, y);
  }
  ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(pr + 0.5, 0); ctx.lineTo(pr + 0.5, fullB); ctx.moveTo(L, fullB + 0.5); ctx.lineTo(W, fullB + 0.5); ctx.stroke();

  const bodyW = Math.max(1, Math.round(bw * 0.72));
  ctx.save(); ctx.beginPath(); ctx.rect(L, T, pr - L, pB - T); ctx.clip();
  drawSmcOverlay(g, smc, X, Y, i0, bw, 1.0);
  if (S.boll && I.bb) {
    const pts = k => { const a = []; for (let i = i0; i <= i1; i++) if (I.bb[k][i] != null) a.push([X(i), Y(I.bb[k][i])]); return a; };
    const u = pts('up'), l = pts('lo');
    if (u.length) { ctx.beginPath(); u.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); l.slice().reverse().forEach(([x, y]) => ctx.lineTo(x, y)); ctx.closePath(); ctx.fillStyle = withAlpha(C.bol, 0.086); ctx.fill(); }
    for (const k of ['up', 'mid', 'lo']) { const a = pts(k); ctx.beginPath(); a.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.strokeStyle = C.bol; ctx.lineWidth = k === 'mid' ? 1.1 : 0.8; ctx.stroke(); }
  }
  if (S.type === 'candle' || S.type === 'hollow') {
    for (let i = i0; i <= i1; i++) {
      const c = candles[i], up = c.c >= c.o, xw = px(X(i));
      const yo = px(Y(c.o)), yc = px(Y(c.c)), yh = px(Y(c.h)), yl = px(Y(c.l));
      ctx.fillStyle = ctx.strokeStyle = up ? C.up : C.dn;
      ctx.fillRect(xw, yh, Math.max(1 / dpr, 1), Math.max(1 / dpr, yl - yh));
      const top = Math.min(yo, yc), h = Math.max(1 / dpr, Math.abs(yo - yc));
      const x = Math.round(X(i));
      if (S.type === 'hollow' && up && bodyW > 2) ctx.strokeRect(x - (bodyW >> 1) + 0.5, top + 0.5, bodyW - 1, Math.max(1, h - 1));
      else ctx.fillRect(x - (bodyW >> 1), top, bodyW, h);
    }
  } else {
    ctx.beginPath(); for (let i = i0; i <= i1; i++) i === i0 ? ctx.moveTo(X(i), Y(candles[i].c)) : ctx.lineTo(X(i), Y(candles[i].c));
    ctx.strokeStyle = C.acc; ctx.lineWidth = 1.8; ctx.stroke();
    if (S.type === 'area') { ctx.lineTo(X(i1), pB); ctx.lineTo(X(i0), pB); ctx.closePath(); ctx.fillStyle = withAlpha(C.acc, 0.133); ctx.fill(); }
  }
  if (S.vwap && I.vwap) { ctx.beginPath(); for (let i = i0; i <= i1; i++) i === i0 ? ctx.moveTo(X(i), Y(I.vwap[i])) : ctx.lineTo(X(i), Y(I.vwap[i])); ctx.strokeStyle = C.vwap; ctx.lineWidth = 1.3; ctx.setLineDash([4, 3]); ctx.stroke(); ctx.setLineDash([]); }
  for (const em of S.emas) {
    if (!em.on || !I.emaMap[em.p]) continue;
    ctx.beginPath(); let pen = false;
    for (let i = i0; i <= i1; i++) { const v = I.emaMap[em.p][i]; if (v == null) { pen = false; continue; } pen ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v)); pen = true; }
    ctx.strokeStyle = dispCol(em.c); ctx.lineWidth = 1.4; ctx.stroke();
  }
  const lc = candles[len - 1], lcol = lc.c >= lc.o ? C.up : C.dn;
  ctx.setLineDash([2, 3]); ctx.strokeStyle = lcol; ctx.beginPath(); ctx.moveTo(L, Y(lc.c)); ctx.lineTo(pr, Y(lc.c)); ctx.stroke(); ctx.setLineDash([]);
  ctx.restore();

  ctx.fillStyle = C.mut; ctx.textAlign = 'center';
  const every = Math.max(1, Math.ceil(78 / bw));
  let prevTickTs = null;
  for (let i = i0; i <= i1; i++) {
    if (i % every) continue;
    const x = X(i); if (x < L + 22 || x > pr - 22) continue;
    const lbl = formatAxisTick(candles[i].t, prevTickTs, IV[S.tf], S.tzMode === 'utc');
    ctx.font = /[A-Za-z]/.test(lbl) ? '600 11px Inter, sans-serif' : '500 11px Inter, sans-serif';
    ctx.fillText(lbl, x, H - B / 2);
    prevTickTs = candles[i].t;
  }
  ctx.font = '500 11px Inter, sans-serif';

  const ly = clamp(Y(lc.c), 12, pB - 12);
  ctx.fillStyle = lcol; rrect(pr + 2, ly - 10, R - 5, 20, 8); ctx.fill();
  ctx.fillStyle = inkOn(lcol); ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'center';
  ctx.fillText(fp(lc.c), pr + R * 0.5, ly + 0.5);

  if (S.vol && sub.vol) {
    const { t: vt, b: vb } = sub.vol; ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, vt - 3); ctx.lineTo(W, vt - 3); ctx.stroke();
    let mv = 1; for (let i = i0; i <= i1; i++) mv = Math.max(mv, candles[i].v);
    const Yv = v => vb - 2 - (v / mv) * Math.max(10, vb - vt - 14);
    for (let i = i0; i <= i1; i++) { ctx.fillStyle = withAlpha(candles[i].c >= candles[i].o ? C.up : C.dn, 0.533); ctx.fillRect(Math.round(X(i) - bodyW / 2), Yv(candles[i].v), bodyW, Math.max(1, vb - Yv(candles[i].v))); }
    ctx.fillStyle = C.mut; ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.fillText(`VOL ${fv(lc.v)}`, L + 6, vt + 8);
  }
  if (S.macd && sub.macd) {
    const { t: mt, b: mb } = sub.macd; ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, mt - 3); ctx.lineTo(W, mt - 3); ctx.stroke();
    let mLo = 0, mHi = 0; for (let i = i0; i <= i1; i++) for (const v of [I.macd.macd[i], I.macd.signal[i], I.macd.hist[i]]) if (v != null) { mLo = Math.min(mLo, v); mHi = Math.max(mHi, v); }
    const pad = (mHi - mLo) * 0.14 || 1e-6; mLo -= pad; mHi += pad;
    const Ym = v => mt + 12 + (mHi - v) / (mHi - mLo) * Math.max(10, mb - mt - 16), y0 = Ym(0);
    for (let i = i0; i <= i1; i++) { const h = I.macd.hist[i]; if (h == null) continue; ctx.fillStyle = withAlpha(h >= 0 ? C.up : C.dn, 0.667); const yh = Ym(h); ctx.fillRect(Math.round(X(i) - bodyW / 2), Math.min(yh, y0), bodyW, Math.max(1, Math.abs(yh - y0))); }
    const drawL = (arr, col) => { ctx.beginPath(); let p = false; for (let i = i0; i <= i1; i++) { if (arr[i] == null) { p = false; continue; } p ? ctx.lineTo(X(i), Ym(arr[i])) : ctx.moveTo(X(i), Ym(arr[i])); p = true; } ctx.strokeStyle = col; ctx.lineWidth = 1.2; ctx.stroke(); };
    drawL(I.macd.signal, C.msig); drawL(I.macd.macd, C.macd);
    ctx.fillStyle = C.mut; ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.fillText(`MACD(${S.macdCfg.join(',')})`, L + 6, mt + 8);
  }
  if (S.rsi && sub.rsi) {
    const { t: rt, b: rb } = sub.rsi, Yr = v => rt + 10 + (100 - v) / 100 * Math.max(10, rb - rt - 14);
    ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, rt - 3); ctx.lineTo(W, rt - 3); ctx.stroke();
    ctx.beginPath(); let p = false; for (let i = i0; i <= i1; i++) { if (I.rsi[i] == null) { p = false; continue; } p ? ctx.lineTo(X(i), Yr(I.rsi[i])) : ctx.moveTo(X(i), Yr(I.rsi[i])); p = true; }
    ctx.strokeStyle = C.pur; ctx.lineWidth = 1.3; ctx.stroke();
    ctx.fillStyle = C.mut; ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.fillText(`RSI(14) ${I.rsi[len - 1] != null ? intlNum(I.rsi[len - 1], 1) : '-'}`, L + 6, rt + 8);
  }

  const chg = lc.o > 0 ? ((lc.c - lc.o) / lc.o) * 100 : 0;
  const livePx = +meta.last || lc.c;
  const pxChg = lc.o > 0 ? ((livePx - lc.o) / lc.o) * 100 : chg;
  const figArrow = v => v > 0 ? '▲' : v < 0 ? '▼' : '•';
  const fmtFig = v => {
    if (v == null || !isFinite(v)) return '--';
    const a = Math.abs(v), d = a >= 100 ? 1 : a >= 1 ? 2 : a >= 0.01 ? 3 : a >= 0.0001 ? 5 : 8;
    return (v > 0 ? '+' : '') + intlNum(v, d);
  };
  const rsiNow = I.rsi && I.rsi[len - 1] != null ? I.rsi[len - 1] : null;
  const rsiPrev = I.rsi && len > 1 && I.rsi[len - 2] != null ? I.rsi[len - 2] : null;
  const rsiDir = (rsiNow != null && rsiPrev != null) ? rsiNow - rsiPrev : 0;
  const volNow = lc.v || 0;
  const volPrev = len > 1 ? (candles[len - 2].v || 0) : volNow;
  const volDir = volNow - volPrev;
  const rvol = I.rvol && len ? I.rvol[len - 1] : null;
  const histNow = I.macd && I.macd.hist ? I.macd.hist[len - 1] : null;
  const histPrev = I.macd && I.macd.hist && len > 1 ? I.macd.hist[len - 2] : null;
  const macdLineNow = I.macd && I.macd.macd ? I.macd.macd[len - 1] : null;
  const macdSigNow = I.macd && I.macd.signal ? I.macd.signal[len - 1] : null;
  const macdDir = (histNow != null && histPrev != null) ? histNow - histPrev : 0;
  const figs = `<span class="ind-fig" title="Live price vs candle open"><span class="fig-k">PX</span> <b>${fp(livePx)}</b> <b class="${pxChg >= 0 ? 'up' : 'dn'}">${figArrow(pxChg)} ${intlNum(Math.abs(pxChg), 2)}%</b></span>`
    + `<span class="ind-fig" title="RSI(14) ${rsiDir >= 0 ? 'rising' : 'falling'} vs previous bar"><span class="fig-k">RSI</span> <b>${rsiNow != null ? intlNum(rsiNow, 1) : '--'}</b> <b class="${rsiDir >= 0 ? 'up' : 'dn'}">${figArrow(rsiDir)}</b></span>`
    + `<span class="ind-fig" title="Bar volume vs previous bar${rvol != null ? ' · ' + intlNum(rvol, 2) + 'x 20-bar average' : ''}"><span class="fig-k">VOL</span> <b>${fv(volNow)}</b> <b class="${volDir >= 0 ? 'up' : 'dn'}">${figArrow(volDir)}</b>${rvol != null ? `<span class="fig-k">×${intlNum(rvol, 1)}</span>` : ''}</span>`
    + `<span class="ind-fig" title="MACD histogram ${fmtFig(histNow)} · line ${fmtFig(macdLineNow)} · signal ${fmtFig(macdSigNow)}"><span class="fig-k">MACD</span> <b>${fmtFig(histNow)}</b> <b class="${macdDir >= 0 ? 'up' : 'dn'}">${figArrow(macdDir)}</b></span>`;
  const lg = `<span>O <b>${fp(lc.o)}</b> H <b>${fp(lc.h)}</b> L <b>${fp(lc.l)}</b> C <b>${fp(lc.c)}</b> <b class="${chg >= 0 ? 'up' : 'dn'}">${(chg >= 0 ? '+' : '') + intlNum(chg, 2)}%</b></span>` + figs;
  if (!isInteracting() && lg !== lastLg) { const el = $('#lg'); if (el) el.innerHTML = lg; lastLg = lg; }
}
function fpCenterX(i, g) {
  const rightX = g.pr - (S.fpLayers.vp && g.vm.vpW > 0 ? g.vm.vpW + 6 : 6);
  return rightX - ((fpBars.length - 1 - i) + V.fpOff) * S.fpBarW - S.fpBarW * 0.5;
}
function drawFootprint(g) {
  if (!fpBars.length) return;
  const dpr = chartDpr();
  const px = v => Math.round(v * dpr) / dpr;
  const { W, H, L, R, T, pr, pB, statsTop, cvdTop, vm } = g;
  const n = fpBars.length, barW = S.fpBarW, sp = stepPrice(), sd = stepDec();
  let animMore = false;
  const now = performance.now();
  const lastBar = fpBars[n - 1];
  if (lastBar && lastBar.t !== V.fpLastBarT) {
    const hadLast = V.fpLastBarT;
    V.fpLastBarT = lastBar.t;
    if (hadLast) {
      // Keep old bars visually in place; a new bar enters from the right and glides in.
      V.fpOff = clamp(V.fpOff - 1, -3, Math.max(10, n));
      V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
      if (!V.fpFollow && V.fpUserAt && Date.now() - V.fpUserAt > 6000) {
        V.fpFollow = true; V.fpUserAt = 0;
      }
    }
  }
  if (V.fpFollow) {
    const targetOff = vm.defaultOff;
    const d = targetOff - V.fpOff;
    if (Math.abs(d) > 0.002) { V.fpOff += d * 0.18; animMore = true; }
    else V.fpOff = targetOff;
  }
  syncFpLiveUI();
  const X = i => fpCenterX(i, g);
  const vis = [];
  for (let i = 0; i < n; i++) {
    const cx = X(i); if (cx + barW * 0.6 < L || cx - barW * 0.6 > pr) continue;
    vis.push(i);
  }
  let lo, hi;
  if (V.yman) {
    lo = V.yLo; hi = V.yHi;
    V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
  } else {
    // Fit every visible footprint bar (never clip older bars to a short focus window).
    const liveVis = vis.length && vis[vis.length - 1] === n - 1;
    lo = Infinity; hi = -Infinity;
    for (const i of vis) {
      const b = fpBars[i];
      if (b.l > 0 && b.l < lo) lo = b.l;
      if (b.h > hi) hi = b.h;
    }
    if (!isFinite(lo) || !isFinite(hi)) { lo = fpBars[n - 1].l; hi = fpBars[n - 1].h; }
    if (liveVis && meta.last > 0 && isFinite(meta.last)) { lo = Math.min(lo, meta.last); hi = Math.max(hi, meta.last); }
    if (hi - lo < sp * 10) { const m = (hi + lo) * 0.5; lo = m - sp * 5; hi = m + sp * 5; }
    const pad = (hi - lo) * 0.14; lo -= pad; hi += pad;
    if (V.fpLo == null || V.fpHi == null) {
      V.fpLo = lo; V.fpHi = hi; V.fpRangeAt = now;
    } else {
      const dt = Math.max(16, Math.min(400, now - (V.fpRangeAt || now - 16)));
      V.fpRangeAt = now;
      const k = 1 - Math.exp(-dt / 110);
      const curSpan = Math.max(1e-12, V.fpHi - V.fpLo);
      const bigMove = Math.abs((lo + hi) / 2 - (V.fpLo + V.fpHi) / 2) > curSpan * 0.9
        || Math.abs((hi - lo) - curSpan) > curSpan * 1.2;
      const kk = bigMove ? Math.max(k, 0.55) : k;
      V.fpLo += (lo - V.fpLo) * kk;
      V.fpHi += (hi - V.fpHi) * kk;
      const tol = Math.max(sp * 0.15, (hi - lo) * 0.002);
      if (Math.abs(lo - V.fpLo) > tol || Math.abs(hi - V.fpHi) > tol) animMore = true;
      lo = V.fpLo; hi = V.fpHi;
    }
  }
  RNG = { lo, hi };
  const Y = p => T + (1 - (p - lo) / (hi - lo || 1)) * (pB - T);
  drawWatermark(g);
  // One vertical divider marks the transition from OHLC-seeded history to live order-flow bars.
  let flowDivider = null;
  if (n > 1) {
    let firstFp = -1;
    for (let i = 0; i < n; i++) { const fb = fpBars[i]; if (fb.fp && fb.levels && fb.levels.size) { firstFp = i; break; } }
    const hasHistory = firstFp > 0 && fpBars.slice(0, firstFp).some(fb => !fb.fp || !fb.levels || !fb.levels.size);
    if (hasHistory) {
      const xDiv = Math.round(X(firstFp) - barW * 0.5) + 0.5;
      if (xDiv > L + 6 && xDiv < pr - 6) {
        const td = new Date(fpBars[firstFp].t), utc = S.tzMode === 'utc';
        const hhmm = `${pad(utc ? td.getUTCHours() : td.getHours())}:${pad(utc ? td.getUTCMinutes() : td.getMinutes())}`;
        ctx.save();
        ctx.strokeStyle = C.line; ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
        ctx.beginPath(); ctx.moveTo(xDiv, T); ctx.lineTo(xDiv, pB); ctx.stroke(); ctx.setLineDash([]);
        // Vertical divider label: top-left, rotated along the divider on a solid
        // HUD plate so it never merges with the horizontal "Order flow since HH:MM" pill.
        ctx.globalAlpha = 1;
        ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
        const vtxt = `Order flow from ${hhmm}`;
        const tw = ctx.measureText(vtxt).width;
        ctx.translate(xDiv + 8, T + 4);
        ctx.rotate(Math.PI / 2);
        ctx.fillStyle = C.hud; ctx.fillRect(-4, -9, tw + 8, 18);
        ctx.fillStyle = C.mut; ctx.fillText(vtxt, 0, 0);
        ctx.restore();
        // Keep the horizontal partial-bar pill clear of this rotated divider label.
        flowDivider = { left: xDiv - 2, right: xDiv + 18, top: T, bottom: T + tw + 10 };
      }
    }
  }
  const yTicks = []; const st = nice(hi - lo, Math.max(4, Math.floor((pB - T) / 48)));
  for (let p = Math.ceil(lo / st) * st, k = 0; p <= hi && k < 30; p += st, k++) yTicks.push(p);
  ctx.strokeStyle = C.grid; ctx.lineWidth = 1; ctx.beginPath();
  for (const p of yTicks) { const y = px(Y(p)) + 0.5 / dpr; if (y >= T && y <= pB) { ctx.moveTo(L, y); ctx.lineTo(pr, y); } }
  ctx.stroke();

  ctx.save(); ctx.beginPath(); ctx.rect(L, T, pr - L, pB - T); ctx.clip();
  const rowH = Math.abs(Y(0) - Y(sp));
  const showFull = barW >= 80 && rowH >= 11;
  const showCompact = barW >= 42 && rowH >= 9.5;
  const fontSz = Math.max(8, Math.min(11, Math.floor(rowH * 0.7), Math.floor(barW / 9.2)));
  const vpMap = new Map(); let maxVp = 0;
  for (const i of vis) {
    const b = fpBars[i];
    if (S.fpLayers.vp && vm.vpW > 0 && b.fp) {
      for (const [ti, pair] of b.levels.entries()) {
        const ri = Math.floor(ti / fpStepMult) * fpStepMult;
        const v = (vpMap.get(ri) || 0) + FP.lotsToNum(pair[0] + pair[1], Number.isFinite(b.ld) ? b.ld : meta.lotDecimals);
        vpMap.set(ri, v); if (v > maxVp) maxVp = v;
      }
    }
  }
  if (S.fpLayers.smcUnderlay && candles.length) {
    drawSmcOverlay(g, smcData(), i => pr - ((candles.length - 1 - i) + V.fpOff) * barW - barW * 0.5, Y, 0, barW, 0.28);
  }
  if (S.fpLayers.zones || S.fpLayers.ua) {
    const edgeR = pr - (S.fpLayers.vp && vm.vpW > 0 ? vm.vpW + 4 : 0);
    for (const i of vis) {
      const b = fpBars[i]; if (!b.fp) continue;
      const an = analyzeBar(b, i < n - 1), sx = X(i) + barW * 0.43;
      if (S.fpLayers.zones) {
        for (const z of an.stacked) {
          let ex = edgeR;
          for (let j = i + 1; j < n; j++) if (fpBars[j].l <= z.hiP && fpBars[j].h >= z.loP) { ex = X(j); break; }
          if (ex > sx) {
            const yt = Y(z.hiP), yb = Y(z.loP);
            ctx.fillStyle = z.side === 'buy' ? C.zoneBuy : C.zoneSell; rrect(sx, yt, ex - sx, Math.max(2, yb - yt), 2); ctx.fill();
            ctx.fillStyle = z.side === 'buy' ? C.up : C.dn; ctx.fillRect(sx, yt + 1, 2, Math.max(1, yb - yt - 2));
          }
        }
      }
      if (S.fpLayers.ua) {
        ctx.save(); ctx.strokeStyle = C.pink; ctx.globalAlpha = 0.5; ctx.setLineDash([4, 4]);
        for (const u of [an.uaHigh, an.uaLow]) {
          if (u === null) continue; let ex = edgeR;
          for (let j = i + 1; j < n; j++) if (fpBars[j].h >= u && fpBars[j].l <= u) { ex = X(j); break; }
          if (ex > sx) { ctx.beginPath(); ctx.moveTo(sx, Math.round(Y(u)) + 0.5); ctx.lineTo(ex, Math.round(Y(u)) + 0.5); ctx.stroke(); }
        }
        ctx.restore();
      }
    }
  }
  ctx.textBaseline = 'middle';
  const [br, bg, bb] = C.buyRGB, [sr, sg, sb] = C.sellRGB;
  for (const i of vis) {
    const b = fpBars[i], cx = X(i), isUp = b.c >= b.o;
    const hiY = Y(b.h), loY = Y(b.l), bt = Y(Math.max(b.o, b.c)), bbY = Y(Math.min(b.o, b.c));
    const colW = Math.max(4, barW - 7), colL = cx - colW * 0.5;
    ctx.strokeStyle = C.grid; ctx.beginPath(); ctx.moveTo(Math.round(cx + barW * 0.5) + 0.5, T); ctx.lineTo(Math.round(cx + barW * 0.5) + 0.5, pB); ctx.stroke();
    if (!b.fp || !b.levels.size) {
      // Historical bars seeded from OHLC klines: quiet normal candles, no repeated OHLC tags.
      const cw = Math.max(3, Math.min(colW * 0.42, 16));
      ctx.strokeStyle = isUp ? C.up : C.dn; ctx.globalAlpha = 0.5; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(Math.round(cx) + 0.5, Math.round(hiY)); ctx.lineTo(Math.round(cx) + 0.5, Math.round(loY)); ctx.stroke();
      ctx.fillStyle = isUp ? C.up : C.dn; ctx.globalAlpha = 0.34;
      ctx.fillRect(Math.round(cx - cw * 0.5), Math.round(bt), Math.max(1, Math.round(cw)), Math.max(2, Math.round(bbY - bt)));
      ctx.globalAlpha = 1;
      continue;
    }
    const an = analyzeBar(b, i < n - 1);
    const spineW = showFull ? 4 : 3, spineX = colL - 2;
    ctx.fillStyle = isUp ? C.up : C.dn; ctx.globalAlpha = 0.78;
    ctx.fillRect(spineX + spineW * 0.5 - 0.75, hiY, 1.5, Math.max(1, loY - hiY));
    rrect(spineX, bt, spineW, Math.max(2, bbY - bt), 1.5); ctx.fill();
    ctx.globalAlpha = 1;
    const boxL = showFull ? colL + 4 : colL;
    const liqAgg = new Map();
    if (S.fpLayers.liqs && b.liqs && b.liqs.length) {
      for (const lq of b.liqs) {
        if (!(lq.p > 0) || !(lq.n > 0)) continue;
        const ri = Math.floor(Math.round(lq.p / meta.tickSpec.rawNum) / fpStepMult) * fpStepMult;
        let a = liqAgg.get(ri);
        if (!a) { a = { ri, n: 0, usd: 0, sell: 0, buy: 0 }; liqAgg.set(ri, a); }
        a.n++; a.usd += +lq.n || 0;
        if (lq.s === 'SELL') a.sell++; else a.buy++;
      }
    }
    const gutterW = (S.fpLayers.liqs && liqAgg.size && barW >= 62) ? 7 : 0;
    const boxW = (showFull ? colW - 4 : colW) - gutterW;
    const midX = boxL + boxW * 0.5;
    for (const r of an.rows) {
      const yB = Y(r.price), yT = Y(r.price + sp), cellH = Math.max(1, yB - yT);
      if (yB < T - 4 || yT > pB + 4) continue;
      const cy = (yT + yB) * 0.5;
      const dim = (S.fpLayers.vaShade && !r.inVA && !r.isPOC) ? 0.42 : 1.0;
      const vr = an.maxRowVol > 0 ? r.tot / an.maxRowVol : 0;
      const dr = an.maxDeltaAbs > 0 ? Math.abs(r.delta) / an.maxDeltaAbs : 0;
      if (S.fpMode === 'ba') {
        const shareB = an.maxRowVol > 0 ? r.bid / an.maxRowVol : 0;
        const shareA = an.maxRowVol > 0 ? r.ask / an.maxRowVol : 0;
        const bA = Math.min(1, 0.07 + shareB * 0.35) * dim;
        const aA = Math.min(1, 0.07 + shareA * 0.35) * dim;
        ctx.fillStyle = `rgba(${sr},${sg},${sb},${bA.toFixed(3)})`;
        ctx.fillRect(boxL, yT + 0.5, boxW * 0.5 - 0.5, Math.max(1, cellH - 1));
        ctx.fillStyle = `rgba(${br},${bg},${bb},${aA.toFixed(3)})`;
        ctx.fillRect(midX + 0.5, yT + 0.5, boxW * 0.5 - 0.5, Math.max(1, cellH - 1));
      } else if (S.fpMode === 'bah') {
        const alpha = (0.07 + vr * 0.35) * dim, hb = boxW * 0.5 - 1;
        const bw = an.maxRowVol > 0 ? (r.bid / an.maxRowVol) * hb : 0;
        const aw = an.maxRowVol > 0 ? (r.ask / an.maxRowVol) * hb : 0;
        ctx.fillStyle = `rgba(${sr},${sg},${sb},0.07)`; ctx.fillRect(boxL, yT + 0.5, hb, Math.max(1, cellH - 1));
        ctx.fillStyle = `rgba(${br},${bg},${bb},0.07)`; ctx.fillRect(midX + 0.5, yT + 0.5, hb, Math.max(1, cellH - 1));
        if (bw > 0.5) { ctx.fillStyle = `rgba(${sr},${sg},${sb},${alpha.toFixed(3)})`; ctx.fillRect(midX - 0.5 - bw, yT + 1, bw, Math.max(1, cellH - 2)); }
        if (aw > 0.5) { ctx.fillStyle = `rgba(${br},${bg},${bb},${alpha.toFixed(3)})`; ctx.fillRect(midX + 0.5, yT + 1, aw, Math.max(1, cellH - 2)); }
      } else if (S.fpMode === 'delta') {
        const [rr, rg, rb] = r.delta >= 0 ? C.buyRGB : C.sellRGB;
        ctx.fillStyle = withAlpha(r.delta >= 0 ? C.up : C.dn, (0.10 + dr * 0.32) * dim);
        ctx.fillRect(boxL, yT + 0.5, boxW, Math.max(1, cellH - 1));
      } else {
        const [rr, rg, rb] = r.delta >= 0 ? C.buyRGB : C.sellRGB;
        ctx.fillStyle = withAlpha(r.delta >= 0 ? C.up : C.dn, (0.10 + vr * 0.32) * dim);
        ctx.fillRect(boxL, yT + 0.5, vr * boxW, Math.max(1, cellH - 1));
      }
      if (S.fpLayers.poc && r.isPOC) {
        ctx.fillStyle = C.pocFill; ctx.fillRect(boxL, yT + 0.5, boxW, Math.max(1, cellH - 1));
        ctx.strokeStyle = C.gold; ctx.lineWidth = 1.4;
        rrect(boxL + 0.5, yT + 0.5, boxW - 1, Math.max(1, cellH - 1), 2); ctx.stroke();
      }
      if ((showFull || showCompact) && cellH >= 9.2) {
        const sImb = S.fpLayers.imb && r.sellImb;
        const bImb = S.fpLayers.imb && r.buyImb;
        if (sImb) { ctx.fillStyle = C.dn; ctx.fillRect(boxL, yT + 0.5, 2 / dpr, Math.max(1, cellH - 1)); }
        if (bImb) { ctx.fillStyle = C.up; ctx.fillRect(boxL + boxW - 2 / dpr, yT + 0.5, 2 / dpr, Math.max(1, cellH - 1)); }
        if ((S.fpMode === 'ba' || S.fpMode === 'bah') && (showFull || barW >= 58)) {
          ctx.textAlign = 'right';
          ctx.fillStyle = sImb ? C.sellImb : C.sellText;
          ctx.font = `${sImb || r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
          ctx.fillText(fv(r.bid), midX - 3, cy + 0.5);
          ctx.textAlign = 'left';
          ctx.fillStyle = bImb ? C.buyImb : C.buyText;
          ctx.font = `${bImb || r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
          ctx.fillText(fv(r.ask), midX + 3, cy + 0.5);
        } else if (S.fpMode === 'vol') {
          ctx.textAlign = 'center'; ctx.fillStyle = dim < 1 ? C.fg : C.fgHi;
          ctx.font = `${r.isPOC ? 700 : 500} ${fontSz}px Inter, ui-monospace, monospace`;
          ctx.fillText(fv(r.tot), midX, cy + 0.5);
        } else {
          ctx.textAlign = 'center'; ctx.fillStyle = dim < 1 ? C.fg : C.sellText;
          ctx.font = `${r.isPOC ? 700 : 600} ${fontSz}px Inter, ui-monospace, monospace`;
          ctx.fillText((r.delta >= 0 ? '+' : '') + fv(r.delta), midX, cy + 0.5);
        }
      }
    }
    if (b.pt) {
      const since = +(b.ptSince || b.t) || b.t;
      const sd0 = new Date(since), su = S.tzMode === 'utc';
      const hhmm = `${pad(su ? sd0.getUTCHours() : sd0.getHours())}:${pad(su ? sd0.getUTCMinutes() : sd0.getMinutes())}`;
      const plbl = `● Order flow since ${hhmm}`;
      if (barW >= 24 || b.pt) {
        ctx.font = '700 11px Inter, sans-serif';
        const pw = ctx.measureText(plbl).width + 10;
        let px0 = clamp(cx - pw / 2, L + 2, Math.max(L + 2, pr - pw - 2));
        let py0 = Math.max(T + 4, Math.min(pB - 20, hiY - 22));
        if (flowDivider && px0 < flowDivider.right && px0 + pw > flowDivider.left && py0 < flowDivider.bottom && py0 + 17 > flowDivider.top) {
          const rx = flowDivider.right + 4, lx = flowDivider.left - pw - 4;
          if (rx + pw <= pr - 2) px0 = rx;
          else if (lx >= L + 2) px0 = lx;
          else py0 = Math.min(pB - 20, flowDivider.bottom + 4);
        }
        ctx.fillStyle = C.hud; rrect(px0, py0, pw, 17, 5); ctx.fill();
        ctx.fillStyle = C.gold; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
        ctx.fillText(plbl, px0 + 5, py0 + 9);
      }
    }
    if (!b.pt && S.fpLayers.badges && barW >= 36) {
      ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'center';
      if (an.div === 'bear') { ctx.fillStyle = C.dn; ctx.fillText('DIV▼', cx, Math.max(T + 9, hiY - 9)); }
      else if (an.div === 'bull') { ctx.fillStyle = C.up; ctx.fillText('DIV▲', cx, Math.min(pB - 8, loY + 10)); }
      if (an.abs === 'sell') { ctx.fillStyle = C.gold; ctx.fillText('ABS', cx, Math.max(T + 9, hiY - (an.div === 'bear' ? 19 : 9))); }
      else if (an.abs === 'buy') { ctx.fillStyle = C.gold; ctx.fillText('ABS', cx, Math.min(pB - 8, loY + (an.div === 'bull' ? 20 : 10))); }
    }
    if (gutterW) {
      const gx = boxL + boxW + gutterW * 0.5;
      for (const a of liqAgg.values()) {
        const y = Y(FP.tickIdxToPrice(a.ri, meta.tickSpec) + sp * 0.5);
        if (y < T - 4 || y > pB + 4) continue;
        const col = a.sell >= a.buy ? C.acc : C.cyan;
        const rad = Math.min(4.5, 2.5 + Math.log2(a.n + 1) * 0.8);
        ctx.save(); ctx.translate(gx, y); ctx.rotate(Math.PI / 4);
        ctx.fillStyle = col; ctx.globalAlpha = Math.min(1, 0.55 + a.n * 0.12);
        ctx.fillRect(-rad, -rad, rad * 2, rad * 2);
        ctx.globalAlpha = 1; ctx.strokeStyle = C.bg; ctx.lineWidth = 0.8; ctx.strokeRect(-rad, -rad, rad * 2, rad * 2);
        ctx.restore();
      }
    }
  }
  if (S.fpLayers.vp && vm.vpW > 0 && vpMap.size > 0 && maxVp > 0) {
    const vpR = pr - 2, vpMaxW = vm.vpW - 8;
    let vpocR = null, vpocV = 0, vpTot = 0;
    const entries = [];
    for (const [ri, v] of vpMap.entries()) { vpTot += v; if (v > vpocV) { vpocV = v; vpocR = ri; } entries.push({ ri, v }); }
    entries.sort((a, b) => a.ri - b.ri);
    const vi = entries.findIndex(e => e.ri === vpocR), vaSet = new Set();
    if (vi >= 0) {
      vaSet.add(entries[vi].ri);
      let acc = entries[vi].v, vLo = vi, vHi = vi, targ = vpTot * (S.fpVaPct / 100);
      while (acc < targ && (vLo > 0 || vHi < entries.length - 1)) {
        const uv = vHi + 1 < entries.length ? entries[vHi + 1].v : -1;
        const dv = vLo - 1 >= 0 ? entries[vLo - 1].v : -1;
        if (uv >= dv) { vHi++; vaSet.add(entries[vHi].ri); acc += entries[vHi].v; }
        else { vLo--; vaSet.add(entries[vLo].ri); acc += entries[vLo].v; }
      }
      ctx.save(); ctx.setLineDash([2, 4]); ctx.strokeStyle = C.cyan; ctx.globalAlpha = 0.42;
      const yh = Y(FP.tickIdxToPrice(entries[vHi].ri + fpStepMult, meta.tickSpec));
      const yl = Y(FP.tickIdxToPrice(entries[vLo].ri, meta.tickSpec));
      ctx.beginPath(); ctx.moveTo(L, yh); ctx.lineTo(pr, yh); ctx.moveTo(L, yl); ctx.lineTo(pr, yl); ctx.stroke();
      ctx.restore();
    }
    for (const e of entries) {
      const p = FP.tickIdxToPrice(e.ri, meta.tickSpec);
      const yB = Y(p), yT = Y(p + sp), w = (e.v / maxVp) * vpMaxW;
      ctx.fillStyle = e.ri === vpocR ? C.gold : (vaSet.has(e.ri) ? C.vpVa : C.vpFill);
      ctx.globalAlpha = e.ri === vpocR ? 0.65 : 1;
      rrect(vpR - w, yT + 0.5, w, Math.max(1, yB - yT - 1), 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (vpocR !== null) {
      const py = Math.round(Y(FP.tickIdxToPrice(vpocR, meta.tickSpec) + sp * 0.5)) + 0.5;
      ctx.save(); ctx.setLineDash([5, 4]); ctx.strokeStyle = C.gold; ctx.globalAlpha = 0.5;
      ctx.beginPath(); ctx.moveTo(L, py); ctx.lineTo(pr, py); ctx.stroke(); ctx.restore();
    }
  }
  const lastB = fpBars[n - 1], lPrice = meta.last || lastB.c;
  if (lPrice > 0) {
    const ly = Math.round(Y(lPrice)) + 0.5;
    if (ly >= T && ly <= pB) {
      ctx.save(); ctx.setLineDash([3, 3]); ctx.strokeStyle = lastB.c >= lastB.o ? C.up : C.dn;
      ctx.beginPath(); ctx.moveTo(L, ly); ctx.lineTo(pr, ly); ctx.stroke(); ctx.restore();
    }
  }
  if (hx !== null && hy !== null && hx < pr && hy < pB) {
    ctx.save(); ctx.strokeStyle = C.mut; ctx.globalAlpha = 0.5; ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(L, Math.round(hy) + 0.5); ctx.lineTo(pr, Math.round(hy) + 0.5);
    ctx.moveTo(Math.round(hx) + 0.5, T); ctx.lineTo(Math.round(hx) + 0.5, H);
    ctx.stroke(); ctx.restore();
  }
  ctx.restore();

  ctx.strokeStyle = C.line;
  ctx.beginPath(); ctx.moveTo(pr + 0.5, 0); ctx.lineTo(pr + 0.5, H); ctx.stroke();
  ctx.font = '500 11px Inter, sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillStyle = C.mut;
  const axisDec = Math.max(meta.pricePrec, sd);
  const liveAxisY = lPrice > 0 ? clamp(Y(lPrice), T + 10, pB - 10) : -1e9;
  for (const p of yTicks) {
    const y = Y(p); if (y < T + 4 || y > pB - 8) continue;
    // Keep the axis clear of the live price pill (±14px).
    if (Math.abs(y - liveAxisY) <= 14) continue;
    ctx.fillText(fp(p, axisDec), pr + 5, y);
  }
  if (lPrice > 0) {
    const ly = clamp(Y(lPrice), T + 10, pB - 10), col = lastB.c >= lastB.o ? C.up : C.dn;
    ctx.save(); ctx.fillStyle = col; if (!C.isLight && window.innerWidth > 680 && !isInteracting()) { ctx.shadowColor = col; ctx.shadowBlur = 7; }
    rrect(pr + 2, ly - 10, R - 5, 20, 8); ctx.fill(); ctx.restore();
    ctx.fillStyle = inkOn(col); ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(fp(lPrice), pr + (R - 1) * 0.5, ly + 0.5);
  }
  if (hx !== null && hy !== null && hy >= T && hy < pB) {
    const hp = lo + (1 - (hy - T) / (pB - T)) * (hi - lo);
    const cy = clamp(hy, T + 9, pB - 9);
    ctx.fillStyle = C.tag; rrect(pr + 2, cy - 8.5, R - 5, 17, 6); ctx.fill();
    ctx.fillStyle = C.tagFg; ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(fp(hp), pr + (R - 1) * 0.5, cy + 0.5);
  }

  ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, statsTop + 0.5); ctx.lineTo(W, statsTop + 0.5); ctx.stroke();
  const labels = vm.statsLabels, sRowH = vm.statsH / labels.length;
  let maxD = 1e-9; for (const i of vis) { const dv = fpBars[i].d; if (dv != null && isFinite(dv)) maxD = Math.max(maxD, Math.abs(dv)); }
  ctx.save(); ctx.beginPath(); ctx.rect(L, statsTop, pr - L, vm.statsH); ctx.clip();
  ctx.strokeStyle = C.grid; ctx.beginPath();
  for (let r = 1; r < labels.length; r++) { const ry = statsTop + r * sRowH; ctx.moveTo(L, ry + 0.5); ctx.lineTo(pr, ry + 0.5); }
  ctx.stroke();
  ctx.font = '600 11px Inter, sans-serif';
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  for (const i of vis) {
    const b = fpBars[i], cx = X(i);
    if (cx < L + 10 || cx > pr - 10) continue;
    if (barW < 34) {
      if (i % Math.ceil(60 / barW) === 0) { ctx.fillStyle = C.mut; ctx.fillText(formatAxisTick(b.t, i > 0 ? fpBars[i - 1].t : null, IV[S.tf], S.tzMode === 'utc'), cx, statsTop + (labels.length - 0.5) * sRowH); }
      continue;
    }
    const dIdx = labels.indexOf('Δ');
    const dVal = (b.d != null && isFinite(b.d)) ? b.d : null;
    if (dIdx >= 0 && dVal != null) {
      const dRat = Math.min(1, Math.abs(dVal) / maxD);
      const [rr, rg, rb] = dVal >= 0 ? C.buyRGB : C.sellRGB;
      ctx.fillStyle = `rgba(${rr},${rg},${rb},${(0.10 + dRat * 0.34).toFixed(2)})`;
      rrect(cx - barW * 0.5 + 2, statsTop + dIdx * sRowH + 1.5, barW - 4, sRowH - 3, 3); ctx.fill();
    }
    const dPct = (dVal != null && b.v > 0) ? (dVal / b.v) * 100 : null;
    const liqTot = (b.liqL || 0) + (b.liqS || 0);
    labels.forEach((lbl, ri) => {
      const cy = statsTop + (ri + 0.5) * sRowH;
      if (lbl === 'Vol') { ctx.fillStyle = C.fgHi; ctx.fillText(fv(b.v), cx, cy); }
      else if (lbl === 'Δ') { ctx.fillStyle = dVal == null ? C.mut : (dVal >= 0 ? C.buyText : C.sellText); ctx.fillText(dVal == null ? '—' : (dVal >= 0 ? '+' : '') + fv(dVal), cx, cy); }
      else if (lbl === 'Δ%') { ctx.fillStyle = dPct == null ? C.mut : (dPct >= 0 ? C.up : C.dn); ctx.fillText(dPct == null ? '—' : (dPct >= 0 ? '+' : '') + intlNum(dPct, 1) + '%', cx, cy); }
      else if (lbl === 'MaxΔ') { ctx.fillStyle = b.maxD == null ? C.mut : C.up; ctx.fillText(b.maxD == null ? '—' : (b.maxD > 0 ? '+' + fv(b.maxD) : '0'), cx, cy); }
      else if (lbl === 'MinΔ') { ctx.fillStyle = b.minD == null ? C.mut : C.dn; ctx.fillText(b.minD == null ? '—' : (b.minD < 0 ? fv(b.minD) : '0'), cx, cy); }
      else if (lbl === 'Liq') { ctx.fillStyle = liqTot > 0 ? C.gold : C.mut; ctx.fillText(liqTot > 0 ? fv(liqTot) : '—', cx, cy); }
      else if (lbl === 'Time') { ctx.fillStyle = C.mut; ctx.fillText(formatAxisTick(b.t, i > 0 ? fpBars[i - 1].t : null, IV[S.tf], S.tzMode === 'utc'), cx, cy); }
    });
  }
  ctx.restore();
  ctx.fillStyle = C.mut; ctx.font = '600 11px Inter, sans-serif'; ctx.textAlign = 'left';
  labels.forEach((lbl, ri) => ctx.fillText(lbl === 'Liq' ? `Liq (${baseAsset()})` : lbl, pr + 6, statsTop + (ri + 0.5) * sRowH));

  ctx.strokeStyle = C.line; ctx.beginPath(); ctx.moveTo(L, cvdTop + 0.5); ctx.lineTo(W, cvdTop + 0.5); ctx.stroke();
  if (vis.length) {
    let cLo = Infinity, cHi = -Infinity;
    for (const i of vis) { cLo = Math.min(cLo, fpBars[i].cvdOpen, fpBars[i].cvdClose); cHi = Math.max(cHi, fpBars[i].cvdOpen, fpBars[i].cvdClose); }
    if (cHi - cLo < 1e-6) { cHi += 1; cLo -= 1; }
    const cPad = (cHi - cLo) * 0.16; cLo -= cPad; cHi += cPad;
    const cvdY = v => cvdTop + 5 + (1 - (v - cLo) / (cHi - cLo)) * (vm.cvdH - 10);
    ctx.save(); ctx.beginPath(); ctx.rect(L, cvdTop, pr - L, vm.cvdH); ctx.clip();
    if (cLo <= 0 && cHi >= 0) {
      const zy = Math.round(cvdY(0)) + 0.5;
      ctx.setLineDash([3, 3]); ctx.strokeStyle = C.line;
      ctx.beginPath(); ctx.moveTo(L, zy); ctx.lineTo(pr, zy); ctx.stroke(); ctx.setLineDash([]);
    }
    const cw = Math.max(2, Math.min(barW * 0.25, 12));
    for (const i of vis) {
      const b = fpBars[i], cx = X(i), yo = cvdY(b.cvdOpen), yc = cvdY(b.cvdClose);
      const dNum = (b.d != null && isFinite(b.d)) ? b.d : null;
      ctx.fillStyle = dNum == null ? C.mut : (dNum >= 0 ? C.up : C.dn); ctx.globalAlpha = 0.72;
      ctx.fillRect(cx - cw * 0.5, Math.min(yo, yc), cw, Math.max(1.5, Math.abs(yc - yo)));
    }
    ctx.globalAlpha = 1; ctx.strokeStyle = C.acc; ctx.lineWidth = 1.4; ctx.beginPath();
    vis.forEach((idx, k) => { const cx = X(idx), cy = cvdY(fpBars[idx].cvdClose); if (k === 0) ctx.moveTo(cx, cy); else ctx.lineTo(cx, cy); });
    ctx.stroke(); ctx.restore();
    ctx.fillStyle = C.mut; ctx.font = '700 11px Inter, sans-serif'; ctx.textAlign = 'left';
    ctx.fillText('CVD', pr + 6, cvdTop + 12);
    ctx.fillStyle = cvdTotal >= 0 ? C.up : C.dn;
    ctx.fillText((cvdTotal >= 0 ? '+' : '') + fv(cvdTotal), pr + 6, cvdTop + 26);
  }
  const hb = (hx !== null && hx < pr) ? (fpBars[findFpBarAtX(hx, g)] || lastB) : lastB;
  const hbD = (hb.d != null && isFinite(hb.d)) ? hb.d : null;
  const dp = (hbD != null && hb.v > 0) ? (hbD / hb.v) * 100 : null;
  const lg = `<span>O <b>${fp(hb.o)}</b> H <b>${fp(hb.h)}</b> L <b>${fp(hb.l)}</b> C <b>${fp(hb.c)}</b></span>`
    + `<span>V <b>${fv(hb.v)}</b> · Δ <b class="${hbD == null ? '' : hbD >= 0 ? 'up' : 'dn'}">${hbD == null ? '—' : (hbD >= 0 ? '+' : '') + fv(hbD)}</b> (${dp == null ? '—' : (dp >= 0 ? '+' : '') + intlNum(dp, 1) + '%'})</span>`;
  if (!isInteracting() && lg !== lastLg) { const el = $('#lg'); if (el) el.innerHTML = lg; lastLg = lg; }
  if (animMore) requestPaint(false);
}
function findFpBarAtX(x, g) {
  let best = -1, bestD = S.fpBarW * 0.55;
  for (let i = 0; i < fpBars.length; i++) {
    const d = Math.abs(fpCenterX(i, g) - x);
    if (d <= bestD) { bestD = d; best = i; }
  }
  return best;
}
function renderInspectHud(x, y, isTouchPin) {
  const g = layout();
  if (!S.fp || !fpBars.length || x >= g.pr || y < g.T || y >= g.pB) {
    if (!isTouchPin && tooltip) tooltip.style.display = 'none';
    return;
  }
  const idx = findFpBarAtX(x, g);
  if (idx < 0) { if (tooltip) tooltip.style.display = 'none'; return; }
  const b = fpBars[idx], sp = stepPrice(), sd = stepDec();
  const dB = (b.d != null && isFinite(b.d)) ? b.d : null;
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
      if (ri === rIdx) { n++; usd += +lq.n || 0; }
    }
    if (n) liqRow = { n, usd };
  }
  if (isTouchPin) {
    const hud = $('#fpTapHud'); if (!hud) return;
    if (row) {
      hud.innerHTML = `<span>${ft(b.t)} · ${fp(row.price, sd)}</span><span><b class="dn">${fv(row.bid)}</b>×<b class="up">${fv(row.ask)}</b></span><span class="${row.delta >= 0 ? 'up' : 'dn'}">Δ ${(row.delta >= 0 ? '+' : '') + fv(row.delta)}</span>${liqRow ? `<b class="gold">LIQ ${liqRow.n} · ${fUsd(liqRow.usd)}</b>` : ''}${row.isPOC ? '<b class="gold">POC</b>' : ''}`;
    } else {
      hud.innerHTML = `<span>${ft(b.t)} ${b.fp ? '' : '(OHLC)'}</span><span>V ${fv(b.v)}</span><span class="${dB == null ? '' : dB >= 0 ? 'up' : 'dn'}">Δ ${dB == null ? '—' : (dB >= 0 ? '+' : '') + fv(dB)}</span>`;
    }
    hud.classList.add('on');
    if (tooltip) tooltip.style.display = 'none';
    return;
  }
  let html = `<div class="tt-hdr"><span>${ft(b.t, true)} ${b.fp ? '' : '(OHLC)'}</span><span class="${dB == null ? '' : dB >= 0 ? 'up' : 'dn'}">Δ ${dB == null ? '—' : (dB >= 0 ? '+' : '') + fv(dB)}</span></div>`;
  html += `<div class="tt-row"><span class="k">OHLC</span><span>${fp(b.o)} / ${fp(b.h)} / ${fp(b.l)} / ${fp(b.c)}</span></div>`;
  html += `<div class="tt-row"><span class="k">Vol</span><span>${fv(b.v)} (${b.v > 0 && dB != null ? intlNum((dB / b.v) * 100, 1) : '—'}%)</span></div>`;
  if (row) {
    html += `<div style="border-top:1px solid var(--line);margin:3px 0;padding-top:3px"></div>`;
    html += `<div class="tt-row"><span class="k">Row</span><span>${fp(row.price, sd)}–${fp(row.price + sp, sd)}</span></div>`;
    html += `<div class="tt-row"><span class="k">Bid × Ask</span><span><b class="dn">${fv(row.bid)}</b> × <b class="up">${fv(row.ask)}</b></span></div>`;
    html += `<div class="tt-row"><span class="k">Row Δ / V</span><span>${(row.delta >= 0 ? '+' : '') + fv(row.delta)} / ${fv(row.tot)}</span></div>`;
    if (liqRow) html += `<div class="tt-row"><span class="k">Liq</span><span>${liqRow.n} · ${fUsd(liqRow.usd)}</span></div>`;
    const fl = [];
    if (row.isPOC) fl.push('<b class="gold">POC</b>');
    if (row.inVA) fl.push('VA');
    if (row.buyImb) fl.push('<b class="up">BUY IMB</b>');
    if (row.sellImb) fl.push('<b class="dn">SELL IMB</b>');
    if (fl.length) html += `<div class="tt-row"><span class="k">Flags</span><span>${fl.join(' · ')}</span></div>`;
  }
  if (!tooltip) return;
  tooltip.innerHTML = html;
  tooltip.style.display = 'block';
  tooltip.style.left = (x + 224 > g.pr ? Math.max(8, x - 216) : x + 16) + 'px';
  tooltip.style.top = clamp(y - 18, g.T + 4, Math.max(g.T + 4, g.pB - 140)) + 'px';
}

// ---------------- Unified pointer + 2-finger pinch ----------------
const ptr = new Map();
let drag = null, pinch = null, down = null, lastTap = null, taOwnsDrag = false, panAnim = 0;
let cvRect = null;
function measureCvRect() { try { cvRect = cv.getBoundingClientRect(); } catch { cvRect = null; } }
const posOf = e => { const r = cvRect || cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
function panBounds() {
  return S.fp
    ? { min: -3, max: Math.max(10, fpBars.length), barW: Math.max(18, S.fpBarW) }
    : { min: -candles.length + 3, max: 60, barW: Math.max(1.5, S.bw) };
}
function rubberClamp(v, min, max) {
  if (v < min) return min - Math.min(2.2, Math.sqrt(min - v) * 0.6);
  if (v > max) return max + Math.min(2.2, Math.sqrt(v - max) * 0.6);
  return v;
}
function setPanOffset(v) {
  if (S.fp) { if (V.fpFollow) pauseFpFollow(); V.fpOff = v; }
  else V.off = v;
}
function stopPanInertia() { if (panAnim) { cancelAnimationFrame(panAnim); panAnim = 0; } }
function snapPanBack() {
  const b = panBounds(), cur = S.fp ? V.fpOff : V.off, tgt = clamp(cur, b.min, b.max);
  if (Math.abs(tgt - cur) < 0.002) return;
  stopPanInertia();
  const start = cur, t0 = performance.now();
  const tick = (t) => {
    panAnim = 0;
    const k = Math.min(1, (t - t0) / 190), e = 1 - Math.pow(1 - k, 3);
    setPanOffset(start + (tgt - start) * e);
    requestPaint(false);
    if (k < 1) panAnim = requestAnimationFrame(tick);
    else { save(); requestPaint(true); }
  };
  panAnim = requestAnimationFrame(tick);
}
function startPanInertia(vpx) {
  stopPanInertia();
  const b = panBounds(), cur = S.fp ? V.fpOff : V.off;
  if (!isFinite(vpx) || Math.abs(vpx) < 0.09 || cur < b.min || cur > b.max) { snapPanBack(); return; }
  let last = performance.now(), v = clamp(vpx, -8, 8);
  const tick = (t) => {
    panAnim = 0;
    const dt = Math.min(48, Math.max(1, t - last)); last = t;
    const bb = panBounds(), c = S.fp ? V.fpOff : V.off;
    let next = panOffset(c, v * dt, bb.barW);
    if (next < bb.min || next > bb.max) { next = clamp(next, bb.min, bb.max); v = 0; }
    else v *= Math.exp(-dt / 260);
    setPanOffset(next);
    requestPaint(false);
    if (Math.abs(v) > 0.02 && !TA?.isDragging?.()) panAnim = requestAnimationFrame(tick);
    else { save(); requestPaint(true); }
  };
  panAnim = requestAnimationFrame(tick);
}
cv.addEventListener('pointerdown', e => {
  stopPanInertia();
  measureCvRect();
  cv.setPointerCapture(e.pointerId);
  const p = posOf(e), g = layout();
  if (S.fp) V.fpUserAt = Date.now();
  ptr.set(e.pointerId, p);
  if (ptr.size === 2) {
    if (taOwnsDrag) { TA?.cancelTransient?.(); taOwnsDrag = false; }
    const [a, b] = [...ptr.values()];
    pinch = { dx: Math.max(24, Math.abs(a.x - b.x)), dy: Math.max(24, Math.abs(a.y - b.y)), barW: S.fp ? S.fpBarW : S.bw, lo: RNG.lo, hi: RNG.hi };
    drag = null; down = null; return;
  }
  if (e.button !== 2 && TA && TA.handlePointerDown(e, p.x, p.y, g)) {
    taOwnsDrag = true; drag = null; down = null; return;
  }
  taOwnsDrag = false;
  drag = { mode: p.x >= g.pr ? 'y' : 'pan', x: p.x, y: p.y, off: S.fp ? V.fpOff : V.off, yLo: RNG.lo, yHi: RNG.hi, lastX: p.x, lastT: performance.now(), vpx: 0 };
  down = { t: Date.now(), x: p.x, y: p.y, moved: 0 };
});
cv.addEventListener('pointermove', e => {
  const p = posOf(e), g = layout();
  if (ptr.has(e.pointerId)) ptr.set(e.pointerId, p);
  if (taOwnsDrag) { if (TA) TA.handlePointerMove(e, p.x, p.y, g); return; }
  if (!drag && !pinch && TA && TA.handlePointerMove(e, p.x, p.y, g)) return;
  if (e.pointerType === 'mouse') { hx = p.x; hy = p.y; cv.style.cursor = p.x >= g.pr ? 'ns-resize' : 'crosshair'; }
  if (pinch && ptr.size === 2) {
    const [a, b] = [...ptr.values()];
    const dx = Math.max(24, Math.abs(a.x - b.x)), dy = Math.max(24, Math.abs(a.y - b.y));
    if (S.fp) S.fpBarW = clamp(pinch.barW * (dx / pinch.dx), 18, 220);
    else S.bw = clamp(pinch.barW * (dx / pinch.dx), 1.5, 60);
    V.yman = true; $('#bAuto').classList.remove('on');
    const mid = (pinch.lo + pinch.hi) * 0.5, half = (pinch.hi - pinch.lo) * 0.5 * (pinch.dy / dy);
    V.yLo = mid - half; V.yHi = mid + half;
    requestPaint(false); return;
  }
  if (drag) {
    const dx = p.x - drag.x, dy = p.y - drag.y;
    if (down) down.moved += Math.abs(dx) + Math.abs(dy);
    if (down && down.moved > 6) { if (tooltip) tooltip.style.display = 'none'; $('#fpTapHud').classList.remove('on'); }
    if (drag.mode === 'y') {
      V.yman = true; $('#bAuto').classList.remove('on');
      const mid = (drag.yLo + drag.yHi) * 0.5, h = (drag.yHi - drag.yLo) * 0.5 * Math.pow(1.006, dy);
      V.yLo = mid - h; V.yHi = mid + h;
    } else {
      const b = panBounds();
      const nx = rubberClamp(panOffset(drag.off, dx, b.barW), b.min, b.max);
      if (S.fp) { V.fpOff = nx; if (Math.abs(dx) > 3) pauseFpFollow(); }
      else V.off = nx;
      const nowT = performance.now(), dt = Math.max(1, nowT - drag.lastT);
      drag.vpx = drag.vpx * 0.7 + ((p.x - drag.lastX) / dt) * 0.3;
      drag.lastX = p.x; drag.lastT = nowT;
      if (Math.abs(dy) > 3) {
        V.yman = true; $('#bAuto').classList.remove('on');
        const shift = (dy / Math.max(100, g.pB - g.T)) * (drag.yHi - drag.yLo);
        V.yLo = drag.yLo + shift; V.yHi = drag.yHi + shift;
      }
    }
    requestPaint(false); return;
  }
  if (e.pointerType === 'mouse') { renderInspectHud(p.x, p.y, false); requestPaint(true); }
});
function endPtr(e) {
  if (taOwnsDrag) {
    const p = posOf(e), g = layout();
    if (TA) TA.handlePointerUp(e, p.x, p.y, g);
    taOwnsDrag = false;
    ptr.delete(e.pointerId); if (ptr.size < 2) pinch = null;
    drag = null; down = null;
    return;
  }
  const was = ptr.size; ptr.delete(e.pointerId);
  if (ptr.size < 2) pinch = null;
  if (was === 1 && down && down.moved < 9 && (Date.now() - down.t) < 350) {
    const p = { x: down.x, y: down.y }, g = layout();
    if (lastTap && Date.now() - lastTap.t < 320 && Math.hypot(p.x - lastTap.x, p.y - lastTap.y) < 32) {
      if (TA && TA.handleDblClick()) {
        lastTap = null;
        if (ptr.size === 0) { if (S.fp) V.fpUserAt = Date.now(); drag = null; down = null; save(); }
        requestPaint(true); return;
      }
      if (p.x >= g.pr) { V.yman = false; $('#bAuto').classList.add('on'); }
      else { V.yman = false; $('#bAuto').classList.add('on'); if (S.fp) applyResponsiveFpDefaults(); else { S.bw = 8.5; V.off = 8; } }
      V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0;
      if (S.fp) { V.fpFollow = true; V.fpUserAt = 0; syncFpLiveUI(); }
      lastTap = null; $('#fpTapHud').classList.remove('on');
    } else {
      lastTap = { t: Date.now(), x: p.x, y: p.y };
      if (e.pointerType !== 'mouse' && S.fp) { hx = p.x; hy = p.y; renderInspectHud(p.x, p.y, true); }
    }
  }
  if (ptr.size === 0) {
    if (S.fp) V.fpUserAt = Date.now();
    const inertia = drag && drag.mode === 'pan' && !taOwnsDrag ? drag.vpx : 0;
    drag = null; down = null; save();
    if (Math.abs(inertia) > 0.09) startPanInertia(inertia); else snapPanBack();
  }
  requestPaint(true);
}
cv.addEventListener('pointerup', endPtr);
cv.addEventListener('pointercancel', endPtr);
cv.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') { hx = hy = null; if (tooltip) tooltip.style.display = 'none'; requestPaint(true); } });
cv.addEventListener('contextmenu', e => { if (TA?.handleContextMenu()) e.preventDefault(); });
cv.addEventListener('wheel', e => {
  e.preventDefault();
  stopPanInertia();
  wheelBoostUntil = performance.now() + 220;
  const p = posOf(e), g = layout();
  if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
    const b = panBounds();
    const next = panOffset(S.fp ? V.fpOff : V.off, e.deltaX, b.barW);
    if (S.fp) { V.fpOff = clamp(next, b.min, b.max); pauseFpFollow(); }
    else V.off = clamp(next, b.min, b.max);
    save(); requestPaint(true); return;
  }
  if (p.x >= g.pr || e.shiftKey) {
    V.yman = true; $('#bAuto').classList.remove('on');
    const mid = (RNG.lo + RNG.hi) * 0.5, h = (RNG.hi - RNG.lo) * 0.5 * (e.deltaY > 0 ? 1.12 : 0.89);
    V.yLo = mid - h; V.yHi = mid + h;
  } else if (S.fp) S.fpBarW = clamp(S.fpBarW * (e.deltaY > 0 ? 0.88 : 1.14), 18, 220);
  else S.bw = clamp(S.bw * (e.deltaY > 0 ? 0.88 : 1.14), 1.5, 60);
  save(); requestPaint(true);
}, { passive: false });
const chartWrapEl = $('#chartWrap') || cv;
const stageRO = new ResizeObserver(() => {
  lastLg = ''; lastFcBottom = '';
  measureStage();
  measureCvRect();
  requestPaint(true);
});
stageRO.observe(chartWrapEl);
const lgElRO = $('#lg');
if (lgElRO) stageRO.observe(lgElRO);

// ---------------- Market spec / depth stream / demand ----------------
function guessTick(px) {
  const a = Math.abs(px || 0);
  return a >= 100 ? '0.01' : a >= 1 ? '0.001' : a >= 0.1 ? '0.0001' : a >= 0.01 ? '0.00001' : '0.000001';
}
async function loadSpec(g = gen) {
  try {
    const sp = await apiGet(`/market/spec?symbol=${encodeURIComponent(S.sym)}`);
    if (g !== gen) return;
    if (sp && sp.tickSize) meta.tickSpec = FP.parseUnit(sp.tickSize, guessTick(meta.last));
    if (sp && Number.isFinite(+sp.lotDecimals)) meta.lotDecimals = +sp.lotDecimals;
    if (sp && Number.isFinite(+sp.pricePrec)) meta.pricePrec = +sp.pricePrec;
    if (S.fp && fpStepAuto) computeAutoStep(true);
    updateStepLabel(); requestPaint(true);
  } catch {
    if (g !== gen) return;
    meta.tickSpec = FP.parseUnit(guessTick(meta.last));
    meta.pricePrec = meta.tickSpec.decimals;
    updateStepLabel();
  }
}
function connectDepth(g) {
  if (!loadOk) return;
  const domPane = $('#paneDom');
  if (domPane && !depth.b.length && !depth.a.length) setPanelState(domPane, navigator.onLine === false ? 'offline' : 'loading', navigator.onLine === false ? 'Offline — reconnecting…' : 'Waiting for order book…');
  if (dws) { try { dws.onclose = null; dws.close(); } catch {} dws = null; }
  try { dws = new WebSocket(`wss://fstream.binance.com/public/stream?streams=${S.sym.toLowerCase()}@depth20@100ms`); } catch { dws = null; return; }
  dws.onmessage = ev => {
    if (g !== gen) return;
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    const d = m.data; if (!d) return;
    const b = d.b || d.bids || [], a = d.a || d.asks || [];
    depth = { b: b.map(x => [+x[0], +x[1]]), a: a.map(x => [+x[0], +x[1]]) };
    if (!lowNet) renderDepthUI();
  };
  dws.onclose = () => {
    if (domPane && !depth.b.length && !depth.a.length) setPanelState(domPane, navigator.onLine === false ? 'offline' : 'loading', navigator.onLine === false ? 'Offline — reconnecting…' : 'Reconnecting order book…');
    if (g === gen) setTimeout(() => { if (g === gen && loadOk) connectDepth(g); }, 3500);
  };
}
function sendDemand() {
  if (!loadOk) return;
  const need = S.showPulse || S.fp || (DOCK_OPEN && DOCK_TAB === 'book');
  if (need) { if (!dws || dws.readyState > 1) connectDepth(gen); }
  else if (dws) { try { dws.onclose = null; dws.close(); } catch {} dws = null; }
}
function flashLiqRail() {
  for (const id of ['#pulseCard', '#smcBar']) {
    const el = $(id); if (!el) continue;
    el.classList.remove('fp-liq-flash');
    requestAnimationFrame(() => { try { el.classList.add('fp-liq-flash'); } catch {} });
    setTimeout(() => { try { el.classList.remove('fp-liq-flash'); } catch {} }, 1150);
  }
}

// ---------------- Drawer / controls ----------------
function setDrawer(open, tab) {
  if (!open) { closeDock(); return; }
  const map = { movers: 'markets', dom: 'book', tape: 'tape', markets: 'markets', book: 'book', copilot: 'copilot', videos: 'videos', music: 'music' };
  const target = normDockTab(map[tab] || tab || 'markets');
  dTab = target === 'book' ? 'dom' : target === 'tape' ? 'tape' : target === 'markets' ? 'movers' : target;
  if (target === 'copilot') openChat(); else setDockTab(target);
  sendDemand(); setTimeout(() => requestPaint(true), 30);
}
function setMasterFootprint(on) {
  S.fp = !!on;
  if (S.fp) {
    S.centerTab = 'fp'; S.showCenter = true; S.smc = true;
    applyResponsiveFpDefaults();
    if (!fpBars.length) rebuildFpBars();
    computeAutoStep(true);
  } else {
    S.centerTab = S.taOn ? 'ta' : 'smc';
    const hud = $('#fpTapHud'); if (hud) hud.classList.remove('on');
    if (tooltip) tooltip.style.display = 'none';
  }
  V.yman = false; $('#bAuto').classList.add('on');
  if (S.fp) { V.fpLo = null; V.fpHi = null; V.fpRangeAt = 0; }
  syncFpLiveUI();
  applyTheme(); updateCardsUI(); requestPaint(true); sendDemand();
  toast(S.fp ? 'Footprint ON (P to toggle)' : (S.centerTab === 'ta' ? 'Candlestick + TA Studio' : 'Candlestick + SMC mode'));
}
$('#bDock') && ($('#bDock').onclick = () => {
  if (DOCK_OPEN) closeDock();
  else { const t = normDockTab(DOCK_TAB || 'copilot'); if (t === 'copilot') openChat(); else setDockTab(t); }
});
$('#bMovers') && ($('#bMovers').onclick = () => {
  if (DOCK_OPEN && DOCK_TAB === 'markets') closeDock(); else setDockTab('markets');
});
$('#bOpenDom') && ($('#bOpenDom').onclick = () => setDockTab('book'));
$('#bCloseDrawer') && ($('#bCloseDrawer').onclick = () => closeDock());
$('#drawerBg') && ($('#drawerBg').onclick = () => closeDock());
$('#mvSearch') && $('#mvSearch').addEventListener('input', renderMoversUI);
$('#mvList') && $('#mvList').addEventListener('click', e => {
  const r = e.target.closest('.mv-row');
  if (r) { switchSymbol(r.dataset.sym); if (window.innerWidth <= 1099) setDrawer(false); }
});
$('#centerSeg') && $('#centerSeg').addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.ctab === 'fp') { if (!S.fp) setMasterFootprint(true); return; }
  if (b.dataset.ctab === 'candle') { if (S.fp) setMasterFootprint(false); return; }
});
$('#tPulse') && ($('#tPulse').onclick = () => {
  if (compactDeckPortrait()) {
    const deck = $('#panelDeck');
    const open = document.documentElement.classList.contains('deck-sheet-open') && deck && deck.dataset.mobileTab === 'pulse';
    if (!open) { S.hidePanels = false; S.showPulse = true; applyTheme(); setDeckSheet(true, 'pulse'); }
    else setDeckSheet(false);
    sendDemand();
    return;
  }
  if (S.hidePanels) { S.hidePanels = false; S.showPulse = true; }
  else S.showPulse = !S.showPulse;
  applyTheme(); sendDemand();
});
$('#tSmc') && ($('#tSmc').onclick = () => {
  S.taOn = false;
  if (compactDeckPortrait()) {
    const deck = $('#panelDeck');
    const open = document.documentElement.classList.contains('deck-sheet-open') && deck && deck.dataset.mobileTab === 'smc';
    if (!open) { S.hidePanels = false; S.showCenter = true; S.centerTab = 'smc'; S.smc = true; applyTheme(); setDeckSheet(true, 'smc'); }
    else setDeckSheet(false);
    updateCardsUI(); requestPaint(true);
    return;
  }
  if (S.hidePanels) { S.hidePanels = false; S.showCenter = true; S.centerTab = 'smc'; }
  else if (S.showCenter && S.centerTab === 'smc' && !S.fp) S.showCenter = false;
  else { S.showCenter = true; S.centerTab = 'smc'; }
  S.smc = S.showCenter;
  applyTheme(); updateCardsUI(); requestPaint(true);
});
$('#tFp') && ($('#tFp').onclick = () => setMasterFootprint(!S.fp));
$('#tTa') && ($('#tTa').onclick = () => {
  if (S.fp) return; // TA dock toggle lives on candlestick charts only
  const on = !(S.taOn && S.centerTab === 'ta' && S.showCenter !== false);
  S.taOn = on;
  if (on) { S.hidePanels = false; S.showCenter = true; S.centerTab = 'ta'; }
  else if (S.centerTab === 'ta') S.centerTab = 'smc';
  save(); applyTheme(); updateCardsUI(); requestPaint(true);
  toast(on ? 'TA Studio ON — candlestick chart' : 'TA Studio OFF');
});
$('#bPanels') && ($('#bPanels').onclick = () => { S.hidePanels = !S.hidePanels; applyTheme(); toast(S.hidePanels ? 'Focus mode ON (F)' : 'Cards restored'); });
$('#bFocusChart') && ($('#bFocusChart').onclick = () => { S.hidePanels = !S.hidePanels; applyTheme(); toast(S.hidePanels ? 'Chart expanded (F to restore)' : 'Cards restored'); });
$('#fpModeRow') && $('#fpModeRow').addEventListener('click', e => {
  const b = e.target.closest('[data-fpmode]'); if (!b) return;
  S.fpMode = b.dataset.fpmode; applyTheme(); requestPaint(true);
});
function stepAdj(dir) {
  fpStepAuto = false;
  let i = NICE_MULTS.findIndex(m => m >= fpStepMult); if (i < 0) i = NICE_MULTS.length - 1;
  fpStepMult = NICE_MULTS[clamp(i + dir, 0, NICE_MULTS.length - 1)];
  updateStepLabel(); updateCardsUI(); requestPaint(true);
}
$('#stepDown') && ($('#stepDown').onclick = () => stepAdj(-1));
$('#stepUp') && ($('#stepUp').onclick = () => stepAdj(1));
$('#stepAutoBtn') && ($('#stepAutoBtn').onclick = () => { fpStepAuto = true; computeAutoStep(true); updateCardsUI(); requestPaint(true); });
$('#bReAutoStep') && ($('#bReAutoStep').onclick = () => { fpStepAuto = true; computeAutoStep(true); updateCardsUI(); requestPaint(true); toast('Auto step recalculated'); });
$('#bDetail') && ($('#bDetail').onclick = () => {
  smcDetailOpen = !smcDetailOpen;
  $('#bDetail').classList.toggle('smc-on', smcDetailOpen);
  const cd = $('#cDetail'); if (cd) cd.classList.toggle('on', smcDetailOpen);
  updateCardsUI(); setTimeout(() => requestPaint(true), 20);
});
$('#cLayers') && $('#cLayers').addEventListener('click', e => {
  const b = e.target.closest('.smc-lbtn'); if (!b) return;
  if (b.dataset.layer) S.smcLayers[b.dataset.layer] = !S.smcLayers[b.dataset.layer];
  else if (b.dataset.fplayer) S.fpLayers[b.dataset.fplayer] = !S.fpLayers[b.dataset.fplayer];
  renderLayerChips(); save(); updateCardsUI(); requestPaint(true);
});
$('#bRetry') && ($('#bRetry').onclick = () => load());

// ---------------- Scroll ergonomics helpers ----------------
function enableHorizontalWheel(el) {
  if (!el || el.dataset.hscroll === '1') return;
  el.dataset.hscroll = '1';
  el.addEventListener('wheel', e => {
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return; // native horizontal already
    if (el.scrollWidth <= el.clientWidth + 1) return;
    e.preventDefault();
    el.scrollLeft += e.deltaY;
  }, { passive: false });
}
function syncAppScrollable() {
  const app = document.querySelector('.app');
  if (!app) return;
  const scrollable = app.scrollHeight > app.clientHeight + 2;
  document.documentElement.classList.toggle('app-scrollable', scrollable);
}
[
  '#tfbar', '#cLayers', '#riskTabs', '#drawerTabs', '.sika-suggest',
  '.sika-ctxbar', '.dock'
].forEach(sel => document.querySelectorAll(sel).forEach(enableHorizontalWheel));
const appScrollEl = document.querySelector('.app');
if (appScrollEl && 'ResizeObserver' in window) {
  const ro = new ResizeObserver(() => syncAppScrollable());
  ro.observe(appScrollEl);
  const deckEl = document.querySelector('#panelDeck');
  if (deckEl) ro.observe(deckEl);
  const wsEl = document.querySelector('.workspace');
  if (wsEl) ro.observe(wsEl);
}
window.addEventListener('resize', syncAppScrollable, { passive: true });
setTimeout(syncAppScrollable, 0);
setTimeout(syncAppScrollable, 500);
setTimeout(syncAppScrollable, 1500);

// Skeleton
{
  const sk = $('#skBars');
  if (sk) sk.innerHTML = Array.from({ length: 26 }, (_, i) => `<i style="--h:${28 + Math.abs(Math.sin(i * 1.7)) * 56 | 0}%;--d:${i * 42}ms"></i>`).join('');
}

TA?.init({
  getBars: () => S.fp ? fpBars : candles,
  getTfSec: () => meta.tfSec,
  getTickSize: () => (meta.tickSpec && meta.tickSpec.rawNum) || 0.1,
  getBounds: () => RNG,
  getLayout: () => layout(),
  idxToX, xToIdx, priceToY, yToPrice,
  formatPrice: fp,
  requestPaint, toast,
  switchFeed,
  focusTimeRange,
  resetView,
  isFootprint: () => S.fp,
});
$('#sym').value = S.sym;
markTf(); renderEmaChips(); applyTheme();
if (S.risk) riskIntelActivate(false);
if (getApiKey()) { load(); fetchMovers(); loadRiskStatus(); } else showKeyModal('Enter the session access key to load data');
setTimeout(updateSrSummary, 800);
if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { try { render(); } catch (e) {} });
})();
