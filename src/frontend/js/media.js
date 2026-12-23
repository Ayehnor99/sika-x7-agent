// btc_lord shared media card module (flag canvas, YouTube Pulse, music).
import { setIcon } from './icons.js';
import { mapErrorCode, errTextFromBody } from './errors.js';

/* btc_lord shared media card — Flag (WebGL 4K cloth) · Videos (YouTube Pulse) · Music
   Self-contained: reads the session API key from sessionStorage, never stores secrets. */
(() => {
  'use strict';
  const bar = document.getElementById('benBar');
  if (!bar) return;
  const $ = (id) => document.getElementById(id);

  const CFG_KEY = 'sika_ben_cfg_v1';
  const BOT_KEY = 'sika_ben_bot_v1';
  const BG_KEY = 'sika_ben_bg_v1';
  const DEF = { botS: 0.92, botX: 78, starX: 50, speed: 0.8, vibe: 'groove', showBrand: true, cutTol: 224 };
  const QUOTES = ['sika_x7 × btc_lord', 'WEB 3.0 READY ⚡', 'AI BLOCKCHAIN 🧠', 'Akwaaba! 🇬🇭', 'Risk First, Chale!'];
  const PLACEHOLDER_SVG =
    'data:image/svg+xml;charset=utf-8,' +
    encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 240">' +
        '<defs><linearGradient id="gK" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fcd116"/>' +
        '<stop offset=".5" stop-color="#ce1126"/><stop offset="1" stop-color="#006b3f"/></linearGradient></defs>' +
        '<rect x="28" y="66" width="24" height="50" rx="12" fill="#1e293b" stroke="#38bdf8" stroke-width="4"/>' +
        '<rect x="168" y="66" width="24" height="50" rx="12" fill="#1e293b" stroke="#38bdf8" stroke-width="4"/>' +
        '<ellipse cx="110" cy="88" rx="64" ry="52" fill="#f8fafc" stroke="#0f172a" stroke-width="5"/>' +
        '<path d="M52 60 Q110 20 168 60 L162 42 Q110 8 58 42 Z" fill="url(#gK)" stroke="#0f172a" stroke-width="4"/>' +
        '<rect x="64" y="64" width="92" height="50" rx="22" fill="#0b0f19" stroke="#38bdf8" stroke-width="2.5"/>' +
        '<path d="M80 88 Q92 72 104 88" fill="none" stroke="#38bdf8" stroke-width="6" stroke-linecap="round"/>' +
        '<path d="M116 88 Q128 72 140 88" fill="none" stroke="#38bdf8" stroke-width="6" stroke-linecap="round"/>' +
        '<path d="M62 142 L158 142 L172 204 L48 204 Z" fill="url(#gK)" stroke="#0f172a" stroke-width="5"/>' +
        '<rect x="60" y="202" width="44" height="24" rx="10" fill="#f8fafc" stroke="#0f172a" stroke-width="4"/>' +
        '<rect x="116" y="202" width="44" height="24" rx="10" fill="#f8fafc" stroke="#0f172a" stroke-width="4"/>' +
      '</svg>'
    );

  let cfg = { ...DEF };
  try { Object.assign(cfg, JSON.parse(localStorage.getItem(CFG_KEY) || '{}')); } catch (e) { /* ignore */ }
  const saveCfg = () => { try { localStorage.setItem(CFG_KEY, JSON.stringify(cfg)); } catch (e) { /* ignore */ } };

  const cv = $('benFlagCv');
  const imgEl = $('benBotImg');
  const bubble = $('benBubble');
  const anchor = $('benBotAnchor');
  const pop = $('benPop');
  const gear = $('benGear');

  const state = {
    mode: 'flag',
    feedMode: 'all',
    feedLoaded: false,
    videos: [],
    brief: null,
    coinDismissed: false,
    coinSymbol: '',
    currentVideo: null,
    usage: null,
    busy: false,
    music: { queue: [], index: -1, playing: false, query: '', loading: false },
    stationsLoaded: false,
    stations: [
      { id: 'lofi', label: 'Lofi', query: 'lofi hip hop beats to relax and study' },
      { id: 'highlife', label: 'Highlife', query: 'Ghana highlife music mix' },
      { id: 'afrobeats', label: 'Afrobeats', query: 'afrobeats hits playlist' },
      { id: 'amapiano', label: 'Amapiano', query: 'amapiano mix' },
      { id: 'gospel', label: 'Gospel', query: 'Ghana gospel worship songs' },
      { id: 'jazz', label: 'Jazz', query: 'smooth jazz cafe music' },
    ],
  };

  // Single audio arbitration: only one of video / music / voice should play at once.
  function ytPause(frameId) {
    const f = $(frameId);
    if (!f || !f.contentWindow) return;
    try { f.contentWindow.postMessage(JSON.stringify({ event: 'command', func: 'pauseVideo', args: [] }), '*'); } catch (e) { /* ignore */ }
  }
  const AudioBus = {
    current: '',
    pauseAll(reason) {
      if (reason !== 'video') ytPause('benVidFrame');
      if (reason !== 'music') ytPause('benMusFrame');
    },
    claim(kind) {
      this.pauseAll(kind);
      this.current = kind || '';
    },
  };
  globalThis.SikaAudioBus = {
    pauseAll(reason) { AudioBus.pauseAll(reason); },
    claim(kind) { AudioBus.claim(kind); },
    current() { return AudioBus.current; },
  };

  const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  const toastLocal = (msg) => {
    const t = document.getElementById('toast');
    if (!t) return;
    t.textContent = String(msg || '');
    t.classList.add('on');
    clearTimeout(toastLocal._t);
    toastLocal._t = setTimeout(() => t.classList.remove('on'), 3200);
  };
  const reduceMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const flagExposure = () => (document.documentElement.dataset.comfort === '1' ? 0.80 : document.documentElement.dataset.theme === 'light' ? 1.0 : 0.84);

  // ══════════════════════════════════════════════════════════════════════
  // 1) FLAG — GPU WebGL 4K cloth shader (crisp anti-aliased star + stripes)
  // ══════════════════════════════════════════════════════════════════════
  function createFlagShader(canvas) {
    let gl = null;
    try {
      gl = canvas.getContext('webgl', { alpha: false, antialias: true, powerPreference: 'low-power' }) ||
           canvas.getContext('experimental-webgl');
    } catch (e) { gl = null; }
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
        try { console.warn('[btc_lord flag WebGL]', gl.getShaderInfoLog(sh)); } catch (e) { /* ignore */ }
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
    const aPos = gl.getAttribLocation(prog, 'aPos');
    gl.enableVertexAttribArray(aPos);
    gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

    const uTime = gl.getUniformLocation(prog, 'uTime');
    const uStarX = gl.getUniformLocation(prog, 'uStarX');
    const uExposure = gl.getUniformLocation(prog, 'uExposure');
    const uAspect = gl.getUniformLocation(prog, 'uAspect');
    const uRes = gl.getUniformLocation(prog, 'uRes');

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
        gl.uniform1f(uStarX, starXPct / 100.0);
        gl.uniform1f(uExposure, exposure == null ? 0.84 : exposure);
        gl.uniform1f(uAspect, canvas.width / Math.max(1, canvas.height));
        gl.uniform2f(uRes, canvas.width, canvas.height);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      },
    };
  }

  let flagGL = null;
  try { flagGL = createFlagShader(cv); } catch (e) { flagGL = null; }
  let ctx2d = flagGL ? null : cv.getContext('2d');
  let flagVisible = true;
  cv.addEventListener('webglcontextlost', (e) => { e.preventDefault(); flagGL = null; }, false);
  cv.addEventListener('webglcontextrestored', () => {
    try { flagGL = createFlagShader(cv); } catch (e) { flagGL = null; }
    ctx2d = flagGL ? null : cv.getContext('2d');
    requestAnimationFrame(resizeFlag);
  }, false);
  if (typeof IntersectionObserver === 'function') {
    try {
      new IntersectionObserver((entries) => { flagVisible = !!(entries[0] && entries[0].isIntersecting); }, { threshold: 0.01 }).observe(bar);
    } catch (e) { /* ignore */ }
  }

  // Crisp vector 2D fallback (only if WebGL is unavailable)
  function paintFallbackFlag() {
    if (!ctx2d) return;
    const r = bar.getBoundingClientRect();
    if (r.width < 10 || r.height < 10) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const cw = Math.round(r.width * dpr), ch = Math.round(r.height * dpr);
    if (cv.width !== cw || cv.height !== ch) { cv.width = cw; cv.height = ch; }
    const W = r.width, H = r.height;
    ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx2d.fillStyle = '#CE1126'; ctx2d.fillRect(0, 0, W, H / 3 + 1);
    ctx2d.fillStyle = '#FCD116'; ctx2d.fillRect(0, H / 3, W, H / 3 + 1);
    ctx2d.fillStyle = '#006B3F'; ctx2d.fillRect(0, (H * 2) / 3, W, H / 3 + 1);
    const cx = W * (cfg.starX / 100), cy = H / 2, R = Math.min(H / 2.35, H * 0.21), ri = R * 0.381966;
    ctx2d.fillStyle = '#08090B';
    ctx2d.beginPath();
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + i * (Math.PI / 5);
      const rad = i % 2 === 0 ? R : ri;
      const x = cx + Math.cos(a) * rad, y = cy + Math.sin(a) * rad;
      if (i === 0) ctx2d.moveTo(x, y); else ctx2d.lineTo(x, y);
    }
    ctx2d.closePath(); ctx2d.fill();
    const g = ctx2d.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, 'rgba(255,255,255,.10)');
    g.addColorStop(0.5, 'rgba(0,0,0,0)');
    g.addColorStop(1, 'rgba(0,0,0,.18)');
    ctx2d.fillStyle = g; ctx2d.fillRect(0, 0, W, H);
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
    if (bar.classList.contains('has-bg')) return;
    if (!bar.getClientRects().length) return;
    if (now - lastRender < 33) return;
    lastRender = now;
    const dt = Math.min(0.08, (now - lastFrame) / 1000 || 0.016);
    lastFrame = now;
    const moodSpd = (bar.dataset.mood === 'hype' || bar.dataset.mood === 'liq') ? 1.5 : (bar.dataset.mood === 'calm' ? 0.6 : 1.0);
    t += dt * cfg.speed * moodSpd;
    if (flagGL && !reduceMotion) flagGL.render(t, cfg.starX, flagExposure());
  }

  if (typeof ResizeObserver === 'function') {
    try { new ResizeObserver(resizeFlag).observe(bar); } catch (e) { /* ignore */ }
  }
  window.addEventListener('resize', () => requestAnimationFrame(resizeFlag), { passive: true });

  // Ambient sparkles
  const sparkWrap = $('benSparks');
  if (sparkWrap) {
    const spCols = ['#38bdf8', '#fcd116', '#2fbb88', '#ffffff'];
    for (let i = 0; i < 9; i++) {
      const sp = document.createElement('i');
      const sz = 3 + (i % 3) * 1.6;
      sp.style.cssText = `width:${sz}px;height:${sz}px;left:${10 + i * 10}%;bottom:${8 + (i % 4) * 16}%;background:${spCols[i % spCols.length]};box-shadow:0 0 8px ${spCols[i % spCols.length]};--d:${3.2 + (i % 4) * 0.7}s;--dl:${i * 0.42}s;--dx:${(i % 2 ? 1 : -1) * (10 + i * 2)}px;`;
      sparkWrap.appendChild(sp);
    }
  }

  // ══════════════════════════════════════════════════════════════════════
  // 2) btc_lord mascot image (manual replace + white-BG auto cutout)
  // ══════════════════════════════════════════════════════════════════════
  let lastRawImg = null;

  function applyCutout(raw) {
    try {
      const maxH = 520;
      const sc = raw.naturalHeight > maxH ? maxH / raw.naturalHeight : 1;
      const w = Math.max(1, Math.round(raw.naturalWidth * sc));
      const h = Math.max(1, Math.round(raw.naturalHeight * sc));
      const c = document.createElement('canvas');
      c.width = w; c.height = h;
      const x = c.getContext('2d', { willReadFrequently: true });
      x.drawImage(raw, 0, 0, w, h);
      const id = x.getImageData(0, 0, w, h), d = id.data;
      // Already transparent PNG? Use it directly.
      if (d[3] < 200 || d[(w - 1) * 4 + 3] < 200 || d[((h - 1) * w) * 4 + 3] < 200) {
        return c.toDataURL('image/png');
      }
      const tol = Number(cfg.cutTol) || 224;
      const isBg = (i) => {
        const r = d[i], g = d[i + 1], b = d[i + 2];
        return r >= tol && g >= tol && b >= tol && (Math.max(r, g, b) - Math.min(r, g, b)) <= 28;
      };
      const vis = new Uint8Array(w * h);
      const q = new Int32Array(w * h);
      let head = 0, tail = 0;
      const push = (px, py) => { const p = py * w + px; if (!vis[p] && isBg(p * 4)) { vis[p] = 1; q[tail++] = p; } };
      for (let i = 0; i < w; i++) { push(i, 0); push(i, h - 1); }
      for (let j = 0; j < h; j++) { push(0, j); push(w - 1, j); }
      while (head < tail) {
        const p = q[head++], px = p % w, py = (p / w) | 0;
        d[p * 4 + 3] = 0;
        if (px > 0) push(px - 1, py);
        if (px + 1 < w) push(px + 1, py);
        if (py > 0) push(px, py - 1);
        if (py + 1 < h) push(px, py + 1);
      }
      // Soften the 1px fringe so white halo never shows over the flag
      for (let py = 1; py < h - 1; py++) {
        for (let px = 1; px < w - 1; px++) {
          const p = py * w + px, i = p * 4;
          if (d[i + 3] === 0) continue;
          if (vis[p - 1] || vis[p + 1] || vis[p - w] || vis[p + w]) {
            const r = d[i], g = d[i + 1], b = d[i + 2];
            if (r > tol - 32 && g > tol - 32 && b > tol - 32 && (Math.max(r, g, b) - Math.min(r, g, b)) <= 30) {
              d[i + 3] = 72;
            }
          }
        }
      }
      x.putImageData(id, 0, 0);
      return c.toDataURL('image/png');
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
          if (dataUrl.length <= 1500000) {
            try { localStorage.setItem(BOT_KEY, dataUrl); } catch (e) { toastLocal('Image saved for this session only (storage full)'); }
          } else {
            toastLocal('Image is large — applied for this session only');
          }
        }
      } else {
        imgEl.src = raw.src; // e.g. tainted canvas fallback; still shows the image
      }
      if (opts.onDone) opts.onDone(true);
    };
    raw.onerror = () => { if (opts.onErr) opts.onErr(); else imgEl.src = PLACEHOLDER_SVG; };
    raw.src = src;
  }

  function loadBotFile(file) {
    if (!file || !/^image\//.test(file.type || '')) { toastLocal('Drop an image file (png/jpg/webp)'); return; }
    if (file.size > 6 * 1024 * 1024) { toastLocal('Image too large (max 6MB)'); return; }
    const reader = new FileReader();
    reader.onload = () => loadBotFromSrc(String(reader.result || ''), {
      persist: true,
      onErr: () => toastLocal('Could not read that image'),
      onDone: () => toastLocal('btc_lord image updated'),
    });
    reader.readAsDataURL(file);
  }

  function initBotImage() {
    let saved = '';
    try { saved = localStorage.getItem(BOT_KEY) || ''; } catch (e) { saved = ''; }
    if (saved && /^data:image\//.test(saved)) {
      imgEl.src = saved;
      const raw = new Image();
      raw.onload = () => { lastRawImg = raw; };
      raw.src = saved;
      return;
    }
    loadBotFromSrc('/assets/btc_lord.png', {
      onErr: () => loadBotFromSrc('/assets/avatar.png', {
        onErr: () => { imgEl.src = PLACEHOLDER_SVG; },
      }),
    });
  }

  // ── Optional full-card background image ("Card image" button) ──
  function setBg(url) {
    const bg = $('benBgImg');
    if (!bg) return;
    if (url) {
      bg.src = url;
      bar.classList.add('has-bg');
    } else {
      bg.removeAttribute('src');
      bar.classList.remove('has-bg');
      requestAnimationFrame(resizeFlag);
    }
  }

  function loadBgFile(file) {
    if (!file || !/^image\//.test(file.type || '')) { toastLocal('Pick an image file (png/jpg/webp)'); return; }
    if (file.size > 12 * 1024 * 1024) { toastLocal('Card image too large (max 12MB)'); return; }
    const reader = new FileReader();
    reader.onload = () => {
      const raw = new Image();
      raw.onload = () => {
        try {
          const maxW = 1400;
          const sc = Math.min(1, maxW / raw.naturalWidth);
          const c = document.createElement('canvas');
          c.width = Math.max(1, Math.round(raw.naturalWidth * sc));
          c.height = Math.max(1, Math.round(raw.naturalHeight * sc));
          c.getContext('2d').drawImage(raw, 0, 0, c.width, c.height);
          const url = c.toDataURL('image/jpeg', 0.86);
          if (url.length > 2200000) { toastLocal('Card image is too large — pick a smaller one'); return; }
          try { localStorage.setItem(BG_KEY, url); } catch (e) { toastLocal('Card image applied (not saved: storage full)'); }
          setBg(url);
          toastLocal('Card image updated');
        } catch (e) { toastLocal('Could not process that image'); }
      };
      raw.onerror = () => toastLocal('Could not read that image');
      raw.src = String(reader.result || '');
    };
    reader.readAsDataURL(file);
  }

  function resetImages() {
    try { localStorage.removeItem(BOT_KEY); localStorage.removeItem(BG_KEY); } catch (e) { /* ignore */ }
    setBg('');
    lastRawImg = null;
    imgEl.src = PLACEHOLDER_SVG;
    loadBotFromSrc('/assets/btc_lord.png', {
      onErr: () => loadBotFromSrc('/assets/avatar.png', { onErr: () => { imgEl.src = PLACEHOLDER_SVG; } }),
    });
    toastLocal('Images reset to default flag + btc_lord');
  }

  // Drag & drop an image onto the card → replace btc_lord
  bar.addEventListener('dragover', (e) => { e.preventDefault(); bar.classList.add('drag-over'); });
  bar.addEventListener('dragleave', () => bar.classList.remove('drag-over'));
  bar.addEventListener('drop', (e) => {
    e.preventDefault();
    bar.classList.remove('drag-over');
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadBotFile(f);
  });

  // ══════════════════════════════════════════════════════════════════════
  // 3) Config + adjuster popover + moods
  // ══════════════════════════════════════════════════════════════════════
  function liveMood() {
    const pc = document.getElementById('pc');
    const txt = pc ? String(pc.textContent || '').replace(/[^\d.+-]/g, '') : '';
    const n = parseFloat(txt);
    if (Number.isFinite(n)) return n > 0.05 ? 'bull' : n < -0.05 ? 'bear' : 'groove';
    return 'groove';
  }

  function applyCfg() {
    bar.style.setProperty('--bot-s', String(cfg.botS));
    bar.style.setProperty('--bot-x', cfg.botX + '%');
    bar.dataset.mood = cfg.vibe === 'auto' ? liveMood() : cfg.vibe;
    bar.classList.toggle('no-brand', !cfg.showBrand);
    const setV = (id, txt) => { const el = $(id); if (el) el.textContent = txt; };
    const setI = (id, val) => { const el = $(id); if (el) el.value = String(val); };
    setI('benBrSize', cfg.botS); setV('benBvSize', Math.round(cfg.botS * 100) + '%');
    setI('benBrX', cfg.botX); setV('benBvX', cfg.botX + '%');
    setI('benBrStar', cfg.starX); setV('benBvStar', cfg.starX + '%');
    setI('benBrSpd', cfg.speed); setV('benBvSpd', Number(cfg.speed).toFixed(1) + '×');
    setI('benBrTol', cfg.cutTol); setV('benBvTol', String(cfg.cutTol));
    const bb = $('benBrBrand'); if (bb) bb.checked = !!cfg.showBrand;
    document.querySelectorAll('#benMoods button').forEach((b) => b.classList.toggle('on', b.dataset.m === cfg.vibe));
    saveCfg();
  }

  const bindRange = (id, key, isNum) => {
    const el = $(id);
    if (el) el.addEventListener('input', () => { cfg[key] = isNum ? Number(el.value) : el.value; applyCfg(); });
  };
  bindRange('benBrSize', 'botS', true);
  bindRange('benBrX', 'botX', true);
  bindRange('benBrStar', 'starX', true);
  bindRange('benBrSpd', 'speed', true);
  bindRange('benBrTol', 'cutTol', true);
  const tolEl = $('benBrTol');
  if (tolEl) tolEl.addEventListener('change', () => { if (lastRawImg) loadBotFromSrc(lastRawImg.src, {}); });
  const brandEl = $('benBrBrand');
  if (brandEl) brandEl.addEventListener('change', () => { cfg.showBrand = !!brandEl.checked; applyCfg(); });
  document.querySelectorAll('#benMoods button').forEach((b) => {
    b.addEventListener('click', () => { cfg.vibe = b.dataset.m; applyCfg(); });
  });
  if ($('benResetCfg')) $('benResetCfg').addEventListener('click', () => { cfg = { ...DEF }; applyCfg(); if (lastRawImg) loadBotFromSrc(lastRawImg.src, {}); toastLocal('Flag settings reset'); });
  if ($('benPickBot')) $('benPickBot').addEventListener('click', () => $('benBotFile').click());
  if ($('benPickBg')) $('benPickBg').addEventListener('click', () => $('benBgFile').click());
  if ($('benResetImg')) $('benResetImg').addEventListener('click', resetImages);
  if ($('benBotFile')) $('benBotFile').addEventListener('change', (e) => { const f = e.target.files && e.target.files[0]; if (f) loadBotFile(f); e.target.value = ''; });
  if ($('benBgFile')) $('benBgFile').addEventListener('change', (e) => { const f = e.target.files && e.target.files[0]; if (f) loadBgFile(f); e.target.value = ''; });

  // Tap btc_lord → hop + quote
  let quoteIdx = 0, bubTimer = null;
  if (anchor) {
    anchor.addEventListener('click', () => {
      anchor.classList.remove('hop'); void anchor.offsetWidth; anchor.classList.add('hop');
      bubble.textContent = QUOTES[quoteIdx++ % QUOTES.length];
      bubble.classList.add('show');
      clearTimeout(bubTimer);
      bubTimer = setTimeout(() => bubble.classList.remove('show'), 2200);
    });
  }

  // Gear popover
  function positionPop() {
    if (!pop || !gear) return;
    if (window.innerWidth <= 680 || (window.innerHeight <= 500 && window.innerWidth > window.innerHeight)) {
      pop.style.top = ''; pop.style.right = '';
      return;
    }
    const gr = gear.getBoundingClientRect();
    pop.style.top = Math.max(8, Math.min(window.innerHeight - 430, gr.bottom + 8)) + 'px';
    pop.style.right = Math.max(8, window.innerWidth - gr.right) + 'px';
  }
  if (gear && pop) {
    gear.addEventListener('click', (e) => {
      e.stopPropagation();
      const open = pop.classList.toggle('open');
      gear.classList.toggle('open', open);
      if (open) positionPop();
    });
    document.addEventListener('click', (e) => {
      if (!pop.classList.contains('open')) return;
      if (!pop.contains(e.target) && e.target !== gear) { pop.classList.remove('open'); gear.classList.remove('open'); }
    });
    window.addEventListener('resize', () => { if (pop.classList.contains('open')) positionPop(); }, { passive: true });
  }

  setInterval(() => { if (cfg.vibe === 'auto') bar.dataset.mood = liveMood(); }, 2500);

  // ══════════════════════════════════════════════════════════════════════
  // 4) API helper + modes
  // ══════════════════════════════════════════════════════════════════════
  async function benApi(path, opts) {
    opts = opts || {};
    const headers = new Headers(opts.headers || {});
    let key = '';
    try { key = sessionStorage.getItem(['sika_x7','api','key'].join('_')) || ''; } catch (e) { key = ''; }
    if (key) headers.set('X-API-Key', key);
    const res = await fetch(path, Object.assign({}, opts, { headers, cache: 'no-store' }));
    let j = null;
    try { j = await res.json(); } catch (e) { j = null; }
    if (res.status === 401) {
      try { const km = document.getElementById('keyModal'); if (km) km.classList.add('on'); } catch (e) { /* ignore */ }
      throw new Error('API key required');
    }
    if (res.status === 429) throw new Error('Rate limited (429)');
    if (!res.ok) throw new Error(errTextFromBody(j, res.status));
    return j;
  }

  function updateExpandBtn() {
    const eb = $('benExpandBtn');
    if (!eb) return;
    const tab = (globalThis.SikaDock && globalThis.SikaDock.getTab) ? globalThis.SikaDock.getTab() : '';
    eb.classList.toggle('on', tab === 'videos' || tab === 'music');
    eb.title = 'Open media dock';
    eb.setAttribute('aria-label', 'Open media dock');
  }
  function openDockMedia(tab) {
    try {
      if (globalThis.SikaDock && globalThis.SikaDock.openTab && globalThis.SikaDock.getTab() !== tab) globalThis.SikaDock.openTab(tab);
    } catch (e) { /* ignore */ }
  }

  let modeSyncing = false;
  function setMode(mode) {
    if (mode !== 'flag' && mode !== 'videos' && mode !== 'music') mode = 'flag';
    if (modeSyncing) return;
    modeSyncing = true;
    try {
      state.mode = mode;
      bar.dataset.mediaMode = mode;
      updateExpandBtn();
      if (mode === 'videos') { syncCoinChip(); openDockMedia('videos'); if (!state.feedLoaded) loadFeed(state.feedMode); }
      if (mode === 'music') { openDockMedia('music'); if (!state.stationsLoaded) loadStations(); renderStations(); updateMusicStatus(); }
      syncMusicTab();
      syncNowPlaying();
      requestAnimationFrame(resizeFlag);
    } finally {
      modeSyncing = false;
    }
  }

  function toggleExpand() {
    const tab = state.mode === 'music' ? 'music' : 'videos';
    if (globalThis.SikaDock && globalThis.SikaDock.openTab) globalThis.SikaDock.openTab(tab);
    else setMode(tab);
  }

  function syncNowPlaying() {
    const strip = $('benPlayingStrip');
    if (!strip) return;
    let show = false, title = '', tab = '';
    const mq = state.music.queue;
    if (state.music.playing && state.music.index >= 0 && mq[state.music.index]) {
      show = true; title = mq[state.music.index].title || '—'; tab = 'music';
    } else if (state.currentVideo) {
      show = true; title = state.currentVideo.title || '—'; tab = 'videos';
    }
    strip.hidden = !show;
    strip.classList.toggle('on', show);
    strip.dataset.tab = tab;
    const tt = $('benPlayingTitle');
    if (tt) tt.textContent = title || '—';
  }

  // ══════════════════════════════════════════════════════════════════════
  // 5) VIDEOS pane — YouTube desk + structured Sika brief
  // ══════════════════════════════════════════════════════════════════════
  const setVidStatus = (txt) => { const el = $('benVidStatus'); if (el) el.textContent = String(txt || ''); };
  const setVidBusy = (busy) => {
    ['benVidSearch', 'benVidRefresh', 'benVidFeedRefresh'].forEach((id) => { const el = $(id); if (el) el.disabled = !!busy; });
  };
  const updateUsage = (u) => { if (u) state.usage = u; };
  const chartCoin = () => String((globalThis.SikaChartContext && globalThis.SikaChartContext.symbol) || '').toUpperCase();

  function syncCoinChip() {
    const chip = $('benVidCoinChip'), label = $('benVidCoinLabel');
    if (!chip || !label) return;
    const sym = chartCoin();
    if (sym !== state.coinSymbol) { state.coinSymbol = sym; state.coinDismissed = false; }
    label.textContent = sym || 'All pairs';
    chip.hidden = !sym || state.coinDismissed;
  }
  syncCoinChip();
  if ($('benVidCoinClear')) $('benVidCoinClear').addEventListener('click', () => {
    state.coinDismissed = true;
    syncCoinChip();
  });

  function vidBadgeClass(v) {
    if (v.live) return 'is-live';
    if (v.tag === 'MUSIC') return 'is-music';
    if (v.tag === 'WEB') return 'is-web';
    if (v.tag === 'BRIEF') return 'is-brief';
    return '';
  }
  const VALID_VID = /^[A-Za-z0-9_-]{11}$/;

  function setVidState(state, message) {
    const pane = $('benVidPane'), grid = $('benVidGrid');
    if (pane) {
      if (state === 'ready') delete pane.dataset.state; else pane.dataset.state = state;
      if (state === 'loading') pane.setAttribute('aria-busy', 'true'); else pane.removeAttribute('aria-busy');
    }
    if (!grid || state === 'ready') return;
    const kind = state === 'empty' ? 'empty' : state;
    const label = message || (state === 'loading' ? 'Loading videos…' : state === 'offline' ? 'Offline — reconnecting…' : state === 'error' ? 'Videos unavailable right now.' : 'No embeddable videos found yet.');
    if (state === 'loading') {
      grid.innerHTML = '<div class="bv-empty" role="status" data-kind="loading"><span class="panel-spinner" aria-hidden="true"></span>' + esc(label) + '</div>';
    } else {
      grid.innerHTML = '<div class="bv-empty" role="' + (state === 'error' ? 'alert' : 'status') + '" data-kind="' + kind + '">' + esc(label) + '</div>';
    }
  }

  function renderVideos(videos, emptyMsg) {
    const grid = $('benVidGrid');
    if (!grid) return;
    const list = (videos || []).filter((v) => v && VALID_VID.test(v.id || ''));
    if (!list.length) {
      setVidState('empty', emptyMsg || 'No embeddable videos found yet.');
      return;
    }
    const pane = $('benVidPane'); if (pane) delete pane.dataset.state;
    grid.innerHTML = list.map((v, i) => {
      const badge = v.live ? 'LIVE' : (v.tag === 'WEB' ? 'WEB' : (v.dur || v.tag || 'CLIP'));
      const sub = [v.ch || 'YouTube', v.age || ''].filter(Boolean).join(' · ');
      return '<div class="ben-vid" role="button" tabindex="0" data-vidx="' + i + '">' +
        '<div class="ben-vid-th"><img loading="lazy" src="' + esc(v.thumb || '') + '" alt="" referrerpolicy="no-referrer" />' +
        '<span class="ben-vid-badge ' + vidBadgeClass(v) + '">' + esc(badge) + '</span></div>' +
        '<div class="ben-vid-t"><div class="ben-vid-title">' + esc(v.title || 'Untitled') + '</div>' +
        '<div class="ben-vid-sub">' + esc(sub) + '</div></div></div>';
    }).join('');
  }

  function briefSourceChips(links, sources) {
    links.replaceChildren();
    (sources || []).slice(0, 5).forEach((r) => {
      if (!r || !/^https?:\/\//i.test(String(r.url || ''))) return;
      const a = document.createElement('a');
      a.href = r.url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = (r.title || r.domain || r.url) + (r.domain ? ' · ' + r.domain : '');
      links.appendChild(a);
    });
    if (!links.children.length) {
      const p = document.createElement('div');
      p.className = 'ben-note';
      p.textContent = 'No web sources returned.';
      links.appendChild(p);
    }
  }

  function renderBriefLoading() {
    const box = $('benVidBriefBox'); if (!box) return;
    box.hidden = false;
    box.classList.remove('expanded');
    const meta = $('benVidBriefMeta'), ans = $('benVidBriefAnswer'), links = $('benVidBriefLinks');
    if (meta) meta.textContent = 'Building…';
    if (ans) {
      ans.innerHTML = '<div class="bv-brief-skeleton" aria-hidden="true"><i></i><i></i><i></i><i></i></div>';
    }
    if (links) links.replaceChildren();
  }

  function renderBriefError() {
    const box = $('benVidBriefBox'); if (!box) return;
    box.hidden = false;
    box.classList.remove('expanded');
    const meta = $('benVidBriefMeta'), ans = $('benVidBriefAnswer'), links = $('benVidBriefLinks');
    if (meta) meta.textContent = 'Unavailable';
    if (ans) {
      ans.textContent = "Sika couldn't build a brief. Videos are still below.";
    }
    if (links) {
      links.replaceChildren();
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'ben-btn';
      retry.id = 'benVidBriefRetry';
      retry.textContent = 'Retry';
      retry.addEventListener('click', () => runVideoSearch({ fresh: false }));
      links.appendChild(retry);
    }
  }

  function renderBrief(brief) {
    const box = $('benVidBriefBox'); if (!box) return;
    if (!brief || (!brief.headline && !(brief.points || []).length)) { box.hidden = true; return; }
    box.hidden = false;
    box.classList.remove('expanded');
    const meta = $('benVidBriefMeta'), ans = $('benVidBriefAnswer'), links = $('benVidBriefLinks');
    if (meta) meta.textContent = brief.as_of ? ('as of ' + String(brief.as_of).replace('T', ' ').slice(0, 16) + ' UTC') : '';
    if (ans) {
      ans.replaceChildren();
      const h = document.createElement('div');
      h.className = 'bv-brief-headline';
      h.textContent = brief.headline || 'Sika brief';
      ans.appendChild(h);
      if ((brief.points || []).length) {
        const ul = document.createElement('ul');
        ul.className = 'bv-brief-points';
        (brief.points || []).slice(0, 5).forEach((pt) => {
          const li = document.createElement('li');
          li.textContent = String(pt || '');
          ul.appendChild(li);
        });
        ans.appendChild(ul);
      }
      if (brief.caveat) {
        const c = document.createElement('div');
        c.className = 'bv-brief-caveat';
        c.textContent = brief.caveat;
        ans.appendChild(c);
      }
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'bv-brief-more';
      more.textContent = 'Read more';
      more.addEventListener('click', () => {
        const open = box.classList.toggle('expanded');
        more.textContent = open ? 'Show less' : 'Read more';
      });
      ans.appendChild(more);
    }
    if (links) briefSourceChips(links, brief.sources || []);
  }

  function playVideo(v) {
    if (!v || !VALID_VID.test(v.id || '')) return;
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim('video');
    state.currentVideo = v;
    const f = $('benVidFrame');
    if (f) f.src = 'https://www.youtube-nocookie.com/embed/' + v.id + '?autoplay=1&rel=0&modestbranding=1&playsinline=1&enablejsapi=1&origin=' + encodeURIComponent(location.origin);
    const ttl = $('benVidTitle'); if (ttl) ttl.textContent = v.title || '';
    const ch = $('benVidChannel'); if (ch) ch.textContent = v.ch || 'YouTube';
    const pane = $('benVidPane'); if (pane) pane.classList.add('playing');
    syncNowPlaying();
    openDockMedia('videos');
  }
  function stopVideo() {
    // Keep the same iframe node permanently inside the dock; never reparent or replace it.
    const f = $('benVidFrame');
    if (f) { try { f.removeAttribute('src'); } catch (e) { /* ignore */ } }
    const pane = $('benVidPane'); if (pane) pane.classList.remove('playing');
    state.currentVideo = null;
    syncNowPlaying();
  }

  async function loadFeed(mode) {
    state.feedMode = mode;
    document.querySelectorAll('.bv-tabs [data-feed]').forEach((b) => { const on = b.dataset.feed === mode; b.classList.toggle('on', on); b.setAttribute('aria-selected', String(on)); });
    setVidStatus('Loading desk feed…');
    setVidState('loading', 'Loading desk feed…');
    try {
      const j = await benApi('/api/video/feed?mode=' + encodeURIComponent(mode) + '&limit=16');
      state.feedLoaded = true;
      state.videos = Array.isArray(j.videos) ? j.videos : [];
      updateUsage(j.usage);
      stopVideo();
      const hint = (j.usage && !j.usage.yt_configured)
        ? 'Media search is not configured on the server yet.'
        : 'No ' + (mode === 'all' ? 'desk' : mode) + ' videos yet — press ↻ Refresh or search above.';
      renderVideos(state.videos, hint);
      setVidStatus(state.videos.length ? (state.videos.length + ' clip' + (state.videos.length === 1 ? '' : 's') + ' · ' + mode) : 'Empty desk feed');
    } catch (e) {
      state.feedLoaded = true;
      setVidState(navigator.onLine === false ? 'offline' : 'error', navigator.onLine === false ? 'Offline — reconnecting…' : 'Feed unavailable: ' + e.message);
      setVidStatus(navigator.onLine === false ? 'Offline' : 'Feed failed');
    }
  }

  async function refreshFeed() {
    if (state.busy) return;
    state.busy = true; setVidBusy(true);
    setVidStatus('Refreshing desk feed…');
    try {
      const j = await benApi('/api/video/refresh', { method: 'POST' });
      if (j && j.ok) toastLocal('Desk feed refreshed: ' + (j.added || 0) + ' videos');
      else if (j && j.reason) toastLocal('Desk refresh: ' + mapErrorCode(j.reason, 'failed. Try again shortly.'));
    } catch (e) {
      toastLocal('Desk refresh failed: ' + e.message);
    } finally {
      state.busy = false; setVidBusy(false);
    }
    state.feedLoaded = false;
    loadFeed(state.feedMode);
  }

  function srcLabel(src) {
    const s = String(src || '');
    if (!s || s === 'none') return 'none';
    return s.replace(/\+/g, ' + ');
  }

  async function runVideoSearch(opts = {}) {
    if (state.busy) return;
    const qEl = $('benVidQuery');
    const q = (qEl && qEl.value || '').trim();
    syncCoinChip();
    const coin = state.coinDismissed ? '' : chartCoin();
    if (!q && !coin) { setVidStatus('Type a topic first'); if (qEl) qEl.focus(); return; }
    const wantBrief = !!($('benVidBrief') && $('benVidBrief').checked);
    state.busy = true; setVidBusy(true);
    setVidStatus(opts.fresh ? 'Refreshing search…' : 'Searching…');
    if (wantBrief) renderBriefLoading();
    try {
      const j = await benApi('/api/video/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: q, coin: coin || null, with_brief: wantBrief, force_youtube: !!opts.fresh, max_results: 8 }),
      });
      stopVideo();
      state.videos = Array.isArray(j.videos) ? j.videos : [];
      renderVideos(state.videos, 'No embeddable videos found for this query.');
      if (wantBrief) {
        if (j.brief && !j.brief.error) renderBrief(j.brief); else renderBriefError();
      } else {
        const box = $('benVidBriefBox'); if (box) box.hidden = true;
      }
      updateUsage(j.usage);
      if (!state.videos.length && j.yt_error === 'youtube_not_configured') {
        setVidStatus('Media search is not configured on the server.');
      } else {
        const note = j.yt_error ? (' · search: ' + mapErrorCode(j.yt_error, 'temporarily unavailable')) : '';
        setVidStatus((state.videos.length + ' clip' + (state.videos.length === 1 ? '' : 's') + ' · ' + srcLabel(j.src)) + (j.cached ? ' (cached)' : '') + note);
      }
    } catch (e) {
      setVidStatus('Search failed: ' + e.message);
      setVidState(navigator.onLine === false ? 'offline' : 'error', navigator.onLine === false ? 'Offline — reconnecting…' : 'Search failed: ' + e.message);
      if (wantBrief) renderBriefError();
    } finally {
      state.busy = false; setVidBusy(false);
    }
  }

  // ══════════════════════════════════════════════════════════════════════
  // 6) MUSIC pane — trading music player (chat can start it)
  // ══════════════════════════════════════════════════════════════════════
  function renderStations() {
    const wrap = $('benMusStations');
    if (!wrap) return;
    wrap.replaceChildren();
    state.stations.forEach((st) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'ben-btn';
      b.textContent = st.label || st.id || 'Station';
      b.title = st.query || '';
      b.addEventListener('click', () => {
        const qi = $('benMusQuery');
        if (qi) qi.value = st.query || '';
        musicSearch(st.query || '');
      });
      wrap.appendChild(b);
    });
  }

  function updateMusicStatus(j) {
    const st = $('benMusStatus');
    if (!st || state.music.queue.length) return;
    st.classList.remove('err');
    if (j && j.yt_configured === false && j.web_configured === false) {
      st.textContent = 'Music search is not configured on the server.';
    } else if (!st.textContent || /^Finding music/.test(st.textContent)) {
      st.textContent = 'Pick a station or search a song.';
    }
  }

  async function loadStations() {
    state.stationsLoaded = true;
    try {
      const j = await benApi('/api/video/status');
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
    if (tab) tab.classList.toggle('playing', !!state.music.playing && state.mode !== 'music');
  }

  function markQueue() {
    document.querySelectorAll('#benMusQueue .bm-q').forEach((el) => el.classList.toggle('on', Number(el.dataset.mi) === state.music.index));
  }

  function renderQueue() {
    const wrap = $('benMusQueue');
    if (!wrap) return;
    wrap.replaceChildren();
    state.music.queue.forEach((v, i) => {
      const row = document.createElement('div');
      row.className = 'bm-q';
      row.dataset.mi = String(i);
      row.setAttribute('role', 'button');
      row.tabIndex = 0;
      const th = document.createElement('img');
      th.className = 'bm-q-th';
      th.loading = 'lazy';
      th.referrerPolicy = 'no-referrer';
      th.alt = '';
      if (v.thumb) th.src = v.thumb;
      const meta = document.createElement('div');
      meta.className = 'bm-q-meta';
      const tt = document.createElement('span');
      tt.className = 'bm-q-t';
      tt.textContent = v.title || '—';
      const ch = document.createElement('span');
      ch.className = 'bm-q-ch';
      ch.textContent = v.ch || '';
      meta.append(tt, ch);
      const dur = document.createElement('span');
      dur.className = 'bm-q-s';
      dur.textContent = v.dur || '';
      row.append(th, meta, dur);
      row.addEventListener('click', () => playMusicIndex(i));
      row.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); playMusicIndex(i); } });
      wrap.appendChild(row);
    });
    markQueue();
  }

  function playMusicIndex(i) {
    const q = state.music.queue;
    if (!q.length) return;
    const n = ((i % q.length) + q.length) % q.length;
    const v = q[n];
    if (!v || !VALID_VID.test(v.id || '')) return;
    state.music.index = n;
    state.music.playing = true;
    if (globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim('music');
    const f = $('benMusFrame');
    if (f) {
      f.src = 'https://www.youtube-nocookie.com/embed/' + v.id +
        '?autoplay=1&rel=0&modestbranding=1&playsinline=1&enablejsapi=1&origin=' + encodeURIComponent(location.origin);
    }
    const ttl = $('benMusTitle'); if (ttl) ttl.textContent = v.title || '—';
    const ch = $('benMusChannel'); if (ch) ch.textContent = v.ch || '';
    const mst = $('benMusStatus'); if (mst) mst.textContent = 'Now playing · ' + (v.title || '—');
    const pl = $('benMusPlayer'); if (pl) pl.hidden = false;
    const pane = $('benMusPane'); if (pane) pane.classList.add('playing');
    const tg = $('benMusToggle'); setIcon(tg, 'pause', 'Play / Pause');
    markQueue();
    syncMusicTab();
    syncNowPlaying();
  }

  function ytMusicCmd(func) {
    const f = $('benMusFrame');
    if (!f || !f.contentWindow || !f.getAttribute('src')) return;
    try { f.contentWindow.postMessage(JSON.stringify({ event: 'command', func: func, args: [] }), '*'); } catch (e) { /* ignore */ }
  }

  function toggleMusic() {
    if (!state.music.queue.length) return;
    if (state.music.index < 0) { playMusicIndex(0); return; }
    state.music.playing = !state.music.playing;
    if (state.music.playing && globalThis.SikaAudioBus) globalThis.SikaAudioBus.claim('music');
    ytMusicCmd(state.music.playing ? 'playVideo' : 'pauseVideo');
    const tg = $('benMusToggle'); setIcon(tg, state.music.playing ? 'pause' : 'play', 'Play / Pause');
    syncMusicTab();
    syncNowPlaying();
  }

  function stopMusic() {
    // Keep the same iframe node permanently inside the dock; never reparent or replace it.
    const f = $('benMusFrame');
    if (f) { try { f.removeAttribute('src'); } catch (e) { /* ignore */ } }
    state.music.playing = false;
    state.music.index = -1;
    const pl = $('benMusPlayer'); if (pl) pl.hidden = true;
    const pane = $('benMusPane'); if (pane) pane.classList.remove('playing');
    const ttl = $('benMusTitle'); if (ttl) ttl.textContent = '—';
    const ch = $('benMusChannel'); if (ch) ch.textContent = '';
    markQueue();
    syncMusicTab();
    syncNowPlaying();
    const st = $('benMusStatus');
    if (st) { st.classList.remove('err'); st.textContent = 'Stopped. Pick a station or search a song.'; }
    if (state.mode === 'music') setMode('flag');
  }

  async function musicSearch(query) {
    if (state.music.loading) return;
    const qi = $('benMusQuery');
    const q = String(query == null ? (qi && qi.value || '') : query).trim();
    state.music.loading = true;
    const st = $('benMusStatus');
    if (st) { st.classList.remove('err'); st.textContent = 'Finding music…'; }
    try {
      const j = await benApi('/api/video/music', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: q, max_results: 8 }),
      });
      if (j && Array.isArray(j.videos) && j.videos.length) {
        playMusicResult(j, q);
      } else if (st) {
        st.classList.add('err');
        st.textContent = 'Music: ' + ((j && j.error) ? mapErrorCode(j.error, 'search temporarily unavailable') : 'no tracks found');
      }
    } catch (e) {
      if (st) { st.classList.add('err'); st.textContent = navigator.onLine === false ? 'Offline — reconnecting…' : ('Music failed: ' + e.message); }
      const pane = $('benMusPane'); if (pane) pane.dataset.state = navigator.onLine === false ? 'offline' : 'error';
    } finally {
      state.music.loading = false;
    }
  }

  function playMusicResult(result, q) {
    const st = $('benMusStatus');
    if (!result || !Array.isArray(result.videos) || !result.videos.length) {
      setMode('music');
      if (st) {
        st.classList.add('err');
        st.textContent = 'Music: ' + ((result && result.error) ? mapErrorCode(result.error, 'search temporarily unavailable') : 'no tracks found');
      }
      return false;
    }
    const vids = result.videos.filter((v) => v && VALID_VID.test(v.id || ''));
    if (!vids.length) {
      setMode('music');
      if (st) { st.classList.add('err'); st.textContent = 'Music: no playable tracks found'; }
      return false;
    }
    state.music.queue = vids;
    state.music.query = result.query || q || '';
    if (st) {
      st.classList.remove('err');
      st.textContent = vids.length + ' track' + (vids.length === 1 ? '' : 's') + ' · ' + (result.src || 'youtube');
    }
    renderQueue();
    setMode('music');
    playMusicIndex(0);
    openDockMedia('music');
    return true;
  }

  // ══════════════════════════════════════════════════════════════════════
  // 7) Wiring
  // ══════════════════════════════════════════════════════════════════════
  if ($('benPlayingStrip')) $('benPlayingStrip').addEventListener('click', () => {
    const strip = $('benPlayingStrip');
    openDockMedia(strip && strip.dataset.tab === 'music' ? 'music' : 'videos');
  });
  if ($('benExpandBtn')) $('benExpandBtn').addEventListener('click', toggleExpand);

  if ($('benVidSearch')) $('benVidSearch').addEventListener('click', () => runVideoSearch({ fresh: false }));
  if ($('benVidRefresh')) $('benVidRefresh').addEventListener('click', () => runVideoSearch({ fresh: true }));
  if ($('benVidFeedRefresh')) $('benVidFeedRefresh').addEventListener('click', refreshFeed);
  if ($('benVidBack')) $('benVidBack').addEventListener('click', stopVideo);
  if ($('benMusBack')) $('benMusBack').addEventListener('click', stopMusic);
  document.querySelectorAll('.bv-tabs [data-feed]').forEach((b) => b.addEventListener('click', () => { state.feedLoaded = false; loadFeed(b.dataset.feed); }));
  if ($('benVidGrid')) {
    $('benVidGrid').addEventListener('click', (e) => {
      const card = e.target.closest('.ben-vid');
      if (!card) return;
      const v = state.videos[Number(card.dataset.vidx)];
      if (v) playVideo(v);
    });
    $('benVidGrid').addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const card = e.target.closest('.ben-vid');
      if (!card) return;
      e.preventDefault();
      const v = state.videos[Number(card.dataset.vidx)];
      if (v) playVideo(v);
    });
  }
  if ($('benVidQuery')) $('benVidQuery').addEventListener('keydown', (e) => { if (e.key === 'Enter') runVideoSearch(false); });

  if ($('benMusGo')) $('benMusGo').addEventListener('click', () => musicSearch());
  if ($('benMusQuery')) $('benMusQuery').addEventListener('keydown', (e) => { if (e.key === 'Enter') musicSearch(); });
  if ($('benMusPrev')) $('benMusPrev').addEventListener('click', () => playMusicIndex(state.music.index - 1));
  if ($('benMusNext')) $('benMusNext').addEventListener('click', () => playMusicIndex(state.music.index + 1));
  if ($('benMusToggle')) $('benMusToggle').addEventListener('click', toggleMusic);
  if ($('benMusStop')) $('benMusStop').addEventListener('click', stopMusic);

  // Boot
  let savedBg = '';
  try { savedBg = localStorage.getItem(BG_KEY) || ''; } catch (e) { savedBg = ''; }
  if (savedBg && /^data:image\//.test(savedBg)) setBg(savedBg);
  initBotImage();
  applyCfg();
  renderStations();
  renderVideos([], 'Open the desk feed with the tabs above, or search a topic.');
  setMode('flag');
  requestAnimationFrame(frame);
  requestAnimationFrame(resizeFlag);

  globalThis.SikaBenCard = {
    setMode,
    toggleExpand,
    openVideos() { setMode('videos'); },
    openMusic() { setMode('music'); },
    loadBotFile,
    flagEngine() { return flagGL ? 'webgl' : '2d'; },
    playMusicResult(result) { return playMusicResult(result); },
    attachChatPayload(j) {
      if (!j) return false;
      if (j.music && Array.isArray(j.music.videos) && j.music.videos.length) { playMusicResult(j.music); return true; }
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
      renderVideos(state.videos, 'No embeddable videos found.');
      renderBrief(null);
      const q = String(result.q || '').trim();
      const qi = $('benVidQuery');
      if (qi && q) qi.value = q.replace(/\bUSDT\b/i, '').trim();
      setMode('videos');
      openDockMedia('videos');
      setVidStatus('Found ' + state.videos.length + ' clip' + (state.videos.length === 1 ? '' : 's') + ' · ' + (result.src || 'chat'));
    },
  };
})();
