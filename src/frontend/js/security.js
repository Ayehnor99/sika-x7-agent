// Post-quantum security shield pill + X-Ray vault sheet (btc_lord flag card).
// API strings are only ever written with textContent (never raw HTML insertion).
(() => {
  'use strict';
  const btn = document.getElementById('benPqcBtn');
  const lbl = document.getElementById('benPqcLbl');
  const sheet = document.getElementById('benPqcSheet');
  const rowsEl = document.getElementById('benPqcRows');
  const noteEl = document.getElementById('benPqcNote');
  if (!btn || !sheet || !rowsEl || !noteEl || !lbl) return;

  const XRAY_PLAIN_KEY = 'sikax7_risk_xray_form';
  const XRAY_SEALED_KEY = 'sikax7_xray_pqc_v1';

  const getKey = () => {
    try { return sessionStorage.getItem(['sika_x7','api','key'].join('_')) || ''; } catch { return ''; }
  };

  async function secFetch(path, opts = {}) {
    const headers = new Headers(opts.headers || {});
    const k = getKey();
    if (k) headers.set('X-API-Key', k);
    const res = await fetch(path, { ...opts, headers, cache: 'no-store' });
    let j = null;
    try { j = await res.json(); } catch { j = null; }
    if (res.status === 401) throw new Error('API key required.');
    if (!res.ok) throw new Error((j && j.message) || `Request failed (HTTP ${res.status}).`);
    return j;
  }

  function addRow(k, v) {
    const r = document.createElement('div');
    r.className = 'bpq-row';
    const s = document.createElement('span');
    s.textContent = k;
    const b = document.createElement('b');
    b.textContent = v;
    r.append(s, b);
    rowsEl.appendChild(r);
  }

  function setPqcState(kind, msg) {
    sheet.dataset.state = kind;
    noteEl.dataset.kind = kind;
    if (msg) noteEl.textContent = msg;
    if (kind === 'loading') {
      rowsEl.replaceChildren(); addRow('Status', 'Checking secure transport…');
    } else if (kind === 'empty') {
      rowsEl.replaceChildren(); addRow('Status', 'No security data returned.');
    } else if (kind === 'error' || kind === 'offline') {
      rowsEl.replaceChildren(); addRow('Status', kind === 'offline' ? 'Offline' : 'Unavailable');
    }
  }

  function renderStatus(st) {
    setPqcState('ready', '');
    rowsEl.replaceChildren();
    const mode = String((st && st.transport_mode) || 'http');
    const available = !!(st && st.pqc_available);
    let state = 'off';
    let label = 'OFF';
    if (available) {
      if (mode === 'pq_hybrid') { state = 'pq'; label = 'PQ'; }
      else if (mode === 'local_http' || mode === 'https') { state = 'app'; label = 'PQ-APP'; }
    }
    btn.dataset.state = state;
    lbl.textContent = label;

    const tLabel = mode === 'pq_hybrid'
      ? `Hybrid PQ (${(st && st.tls_group) || 'X25519MLKEM768'})`
      : mode === 'https'
        ? 'HTTPS (classical or proxy hidden)'
        : mode === 'local_http'
          ? 'Localhost HTTP (dev only)'
          : 'Unencrypted HTTP';
    addRow('Transport', tLabel);
    addRow('Vault KEM', available ? 'ML-KEM-768 + X25519 · AES-256-GCM' : 'Unavailable');
    addRow('Signatures', available ? 'ML-DSA-65 (FIPS 204)' : 'Unavailable');
    addRow('Key ID', (st && st.kid) || '—');
    addRow('Keystore', st && st.keystore_encrypted ? 'Encrypted at rest' : 'Unencrypted dev file (0600)');
    addRow('Runtime', `${(st && st.cryptography_version) || '?'} · ${(st && st.openssl_version) || '?'}`);

    let hasSealed = false;
    try { hasSealed = !!localStorage.getItem(XRAY_SEALED_KEY); } catch { hasSealed = false; }
    noteEl.textContent = hasSealed
      ? 'X-Ray positions are stored as an opaque HPKE ciphertext envelope.'
      : 'Click "Seal X-Ray Vault" to replace plaintext localStorage positions with ML-KEM-768 ciphertext.';
  }

  async function refreshStatus() {
    if (!getKey()) {
      btn.dataset.state = 'off';
      lbl.textContent = 'LOCK';
      setPqcState('empty', 'Set API key to inspect security status.');
      return;
    }
    setPqcState('loading', 'Checking backend status…');
    try {
      renderStatus(await secFetch('/api/security/status'));
    } catch (e) {
      btn.dataset.state = 'off';
      lbl.textContent = 'OFF';
      setPqcState(navigator.onLine === false ? 'offline' : 'error', navigator.onLine === false ? 'Offline — security status needs a connection.' : ((e && e.message) ? e.message : 'Security status unavailable.'));
    }
  }

  function placeSheet() {
    if (window.innerWidth <= 680 || (window.innerHeight <= 500 && window.innerWidth > window.innerHeight)) {
      sheet.style.top = ''; sheet.style.right = '';
      return;
    }
    const r = btn.getBoundingClientRect();
    sheet.style.top = Math.max(8, Math.min(window.innerHeight - 360, r.bottom + 8)) + 'px';
    sheet.style.right = Math.max(8, window.innerWidth - r.right) + 'px';
  }

  function closeSheet() {
    sheet.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
  }

  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const opening = sheet.hidden;
    sheet.hidden = !opening;
    btn.setAttribute('aria-expanded', String(opening));
    if (opening) { placeSheet(); refreshStatus(); }
  });
  const closeBtn = document.getElementById('benPqcClose');
  if (closeBtn) closeBtn.addEventListener('click', () => { closeSheet(); btn.focus(); });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !sheet.hidden) closeSheet();
  });
  document.addEventListener('click', (e) => {
    if (!sheet.hidden && !sheet.contains(e.target) && !btn.contains(e.target)) closeSheet();
  });
  window.addEventListener('resize', () => { if (!sheet.hidden) placeSheet(); }, { passive: true });
  window.addEventListener('offline', () => { if (!sheet.hidden) refreshStatus(); });
  window.addEventListener('online', () => { if (!sheet.hidden) refreshStatus(); });

  const lockBtn = document.getElementById('bpqLockXray');
  if (lockBtn) lockBtn.addEventListener('click', async () => {
    try {
      const plain = localStorage.getItem(XRAY_PLAIN_KEY);
      if (!plain || plain === '{}') { noteEl.textContent = 'No plaintext X-Ray form found to seal.'; return; }
      const env = await secFetch('/api/security/vault/seal', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ plaintext: plain, scope: 'xray' }),
      });
      localStorage.setItem(XRAY_SEALED_KEY, JSON.stringify(env));
      localStorage.removeItem(XRAY_PLAIN_KEY);
      noteEl.textContent = 'X-Ray sealed with ML-KEM-768 + X25519; plaintext removed from localStorage.';
    } catch (e) {
      noteEl.textContent = (e && e.message) ? e.message : 'Sealing failed.';
    }
  });

  const unlockBtn = document.getElementById('bpqUnlockXray');
  if (unlockBtn) unlockBtn.addEventListener('click', async () => {
    try {
      const raw = localStorage.getItem(XRAY_SEALED_KEY);
      if (!raw) { noteEl.textContent = 'No sealed X-Ray vault found.'; return; }
      const out = await secFetch('/api/security/vault/open', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ envelope: JSON.parse(raw), expected_scope: 'xray' }),
      });
      localStorage.setItem(XRAY_PLAIN_KEY, out.plaintext);
      window.dispatchEvent(new CustomEvent('sikax7-xray-vault-unlocked', { detail: { plaintext: out.plaintext } }));
      noteEl.textContent = 'X-Ray decrypted into the form. Re-seal when finished.';
    } catch (e) {
      noteEl.textContent = (e && e.message) ? e.message : 'Unlock failed.';
    }
  });

  const copyBtn = document.getElementById('bpqCopyPub');
  if (copyBtn) copyBtn.addEventListener('click', async () => {
    try {
      const pubs = await secFetch('/api/security/public-keys');
      await navigator.clipboard.writeText(JSON.stringify(pubs, null, 2));
      noteEl.textContent = 'Public keys copied to clipboard.';
    } catch (e) {
      noteEl.textContent = (e && e.message) ? e.message : 'Copy failed.';
    }
  });

  setTimeout(refreshStatus, 800);
})();
