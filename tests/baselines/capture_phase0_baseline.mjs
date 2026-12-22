// Phase 0.0 baseline screenshots for sika_x7 (dark + light, 9 viewports).
// Requires a running app and a Chrome instance with remote debugging (default :9223).
// Env overrides: SIKA_BASE_URL, SIKA_CDP_URL, SIKA_ENV_FILE, SIKA_BASELINE_OUT.
// Never commit .env or the API key.
import fs from 'node:fs';

const REPO = new URL('../../', import.meta.url).pathname.replace(/\/$/, '');
const BASE_URL = process.env.SIKA_BASE_URL || 'http://127.0.0.1:8060';
const CDP_URL = process.env.SIKA_CDP_URL || 'http://127.0.0.1:9223';
const ENV_FILE = process.env.SIKA_ENV_FILE || REPO + '/.env';
const KEY = (() => {
  const txt = fs.readFileSync(ENV_FILE, 'utf8');
  for (const line of txt.split(/\r?\n/)) {
    const m = /^\s*(?:export\s+)?SIKA_API_KEY\s*=\s*(.+?)\s*$/.exec(line);
    if (m) return m[1].replace(/^['"]|['"]$/g, '');
  }
  return '';
})();

const OUT = process.env.SIKA_BASELINE_OUT || (REPO + '/tests/baselines');
fs.mkdirSync(OUT, { recursive: true });

const list = await (await fetch(CDP_URL + '/json/list')).json();
const page = list.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
let seq = 0;
const pending = new Map();
const events = [];
ws.onmessage = (e) => {
  const msg = JSON.parse(e.data);
  if (msg.id) {
    const p = pending.get(msg.id);
    if (!p) return;
    pending.delete(msg.id);
    if (msg.error) p.reject(new Error(msg.error.message)); else p.resolve(msg.result);
  } else events.push(msg);
};
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++seq; pending.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ev = async (expression, awaitPromise = true) => {
  const r = await send('Runtime.evaluate', { expression, awaitPromise, returnByValue: true, userGesture: true });
  if (r.exceptionDetails) throw new Error('EVAL: ' + JSON.stringify(r.exceptionDetails.exception?.description || r.exceptionDetails.text));
  return r.result.value;
};
const shot = async (name) => {
  const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.writeFileSync(OUT + '/' + name, Buffer.from(r.data, 'base64'));
};
const setView = async (w, h) => {
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: (w < 600) || (h < 500 && w < 950) });
  await sleep(700);
};

await send('Page.enable');
await send('Runtime.enable');
await send('Log.enable');
await send('Page.addScriptToEvaluateOnNewDocument', { source: `try { sessionStorage.setItem('sika_x7_api_key', ${JSON.stringify(KEY)}); } catch (e) {}` });
await setView(1440, 900);
await send('Page.navigate', { url: BASE_URL + '/?baseline=' + Date.now() });
for (let i = 0; i < 80; i++) {
  await sleep(250);
  try {
    const ok = await ev(`(()=>{const p=document.querySelector('#px'); const cv=document.querySelector('#cv'); return !!(p && p.textContent && p.textContent !== '--' && cv && cv.width > 10 && window.SikaBenCard);})()`);
    if (ok) break;
  } catch {}
}
await sleep(1500);

const out = { capturedAt: new Date().toISOString(), viewports: {}, consoleProblems: [] };
const sizes = [[360, 740], [390, 844], [844, 390], [768, 1024], [1024, 768], [1366, 768], [1440, 900], [1920, 1080], [2560, 1440]];

const setTheme = async (theme) => {
  const cur = await ev(`document.documentElement.dataset.theme || 'dark'`);
  if (cur !== theme) {
    await ev(`document.getElementById('bTheme').click()`);
    await sleep(650);
  }
  return await ev(`document.documentElement.dataset.theme || 'dark'`);
};

for (const [w, h] of sizes) {
  await setView(w, h);
  await setTheme('dark');
  await sleep(900);
  const tag = w + 'x' + h;
  await shot(`${tag}-dark.png`);
  const dark = await ev(`(()=>{const b=document.querySelector('#benBar').getBoundingClientRect(), c=document.querySelector('#cv').getBoundingClientRect(), p=document.querySelector('.pulse-card').getBoundingClientRect(); return {scrollW:document.documentElement.scrollWidth, innerW:innerWidth, chart:[Math.round(c.width),Math.round(c.height)], bar:[Math.round(b.width),Math.round(b.height)], pulse:[Math.round(p.width),Math.round(p.height)], theme:document.documentElement.dataset.theme};})()`);
  await setTheme('light');
  await sleep(900);
  await shot(`${tag}-light.png`);
  const light = await ev(`(()=>{const b=document.querySelector('#benBar').getBoundingClientRect(), c=document.querySelector('#cv').getBoundingClientRect(), p=document.querySelector('.pulse-card').getBoundingClientRect(); return {scrollW:document.documentElement.scrollWidth, innerW:innerWidth, chart:[Math.round(c.width),Math.round(c.height)], bar:[Math.round(b.width),Math.round(b.height)], pulse:[Math.round(p.width),Math.round(p.height)], theme:document.documentElement.dataset.theme};})()`);
  out.viewports[tag] = { dark, light };
  await setTheme('dark');
  await sleep(300);
}

for (const e of events) {
  if (e.method === 'Runtime.exceptionThrown') out.consoleProblems.push('EXC: ' + (e.params.exceptionDetails.exception?.description || e.params.exceptionDetails.text || '').slice(0, 200));
  else if (e.method === 'Runtime.consoleAPICalled' && e.params.type === 'error') out.consoleProblems.push('CONSOLE: ' + (e.params.args || []).map((a) => a.value ?? a.description ?? '').join(' ').slice(0, 200));
}
out.problemCount = out.consoleProblems.length;
fs.writeFileSync(OUT + '/phase0-baseline.json', JSON.stringify(out, null, 2));
console.log(JSON.stringify(out, null, 2));
ws.close();
