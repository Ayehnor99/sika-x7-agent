# sika_x7 v1.5 Next — Full Frontend, Backend & Open-Source Hardening Guide

Executor: **DeepSeek in OpenCode**
Scope: **Frontend hardening + Backend API/security hardening + Automated tests + GitHub Open-Source contribution standards**
Mode: **Surgical hardening — NOT a redesign, NOT a rewrite.**

> **Important engineering truth:** No prompt alone guarantees zero bugs. Bug-free behavior is
> enforced by (1) small atomic diffs, (2) typed API contracts, (3) automated unit/contract/E2E
> tests, (4) explicit error/loading/offline states, and (5) stopping after every phase for review.

---

## Execution Protocol (Read First)

At the start of every OpenCode session:
1. Run `git status` and inspect the repository tree (`ls`, `find` excluding `.git`, `node_modules`, `.venv`, `__pycache__`).
2. Read `docs/HARDENING_STATUS.md` (create it in Phase 0 with a markdown checklist of Phases 0–7).
3. Work ONLY on the requested phase/sub-phase.
4. Keep edits tightly scoped. If a change touches both frontend and backend, keep the API
   contract backward-compatible or update both + contract tests in the same PR.
5. After editing, run ALL verification commands for that phase. Fix every failure before reporting.
6. Record exact commands run, pass/fail output, and screenshot paths in `docs/HARDENING_STATUS.md`.
7. Stop and summarize: files changed, what was verified, any blockers/decisions needed from owner.

---

## Canonical Design & Color System (Single Source of Truth)

### 1. Dark Theme — Anchored on `#0b0b0b` (Neutral Obsidian Ladder)
Replaces `#090c12`, `#0e1013`, `#0f1113`, `#16181b`, `#17191e` everywhere.

```css
:root[data-theme="dark"] {
  color-scheme: dark;

  /* 5-step pure neutral obsidian ladder anchored on #0b0b0b */
  --well: #0b0b0b;          /* chart well, inputs, pressed/selected, btc_lord bubble */
  --bg: #121212;            /* app shell background, header, dock */
  --bg1: #121212;
  --bg2: #0e0e0e;
  --bg3: #282828;
  --raised-bg: #191919;     /* deck cards, btc_lord flag card */
  --key-bg: #212121;        /* buttons, chips, user (human) chat bubble base */
  --btn-bg: #212121;
  --overlay-bg: #282828;    /* ALL floating surfaces: drawer, sheets, menus, tooltips, toasts, popovers */
  --tag: #282828;
  --hud: rgba(11, 11, 11, 0.94);

  /* Text (WCAG 2.2 AA+ verified on #191919 card / #282828 overlay) */
  --fg-hi: #ededed;         /* 15.0:1 card | 12.6:1 overlay */
  --fg: #c6c6c6;            /* 10.3:1 card |  8.6:1 overlay */
  --mut: #9e9e9e;           /*  6.6:1 card |  5.5:1 overlay */

  /* Borders & grid */
  --line: rgba(255, 255, 255, 0.07);
  --line-hi: rgba(255, 255, 255, 0.13);
  --line-control: #737373;  /* >= 3.1:1 non-text UI contrast on ALL 5 surfaces */
  --grid: rgba(255, 255, 255, 0.04);

  /* Semantic roles (strict 6-digit hex for canvas compatibility!) */
  --acc: #ee4b14;           /* brand, focus ring, LED, active underline, primary button fill */
  --acc-text: #ff7a45;      /* small orange text (5.7:1+ on all 5 surfaces) */
  --gold: #f0b54a;          /* warnings + POC (single merged amber) */
  --smc: #a99cf0;           /* SMC identity (single merged violet) */
  --cyan: #38c6e0;          /* VWAP / single merged cyan */
  --blue: #6aa5ff;          /* MACD / single merged blue */
  --orchid: #e48ad0;        /* EMA 60 */

  /* Scheme-aware washes */
  --up-w: color-mix(in srgb, var(--up) 12%, transparent);
  --dn-w: color-mix(in srgb, var(--dn) 12%, transparent);

  /* Depth: surface step first, restrained shadow second */
  --raise:    inset 0 1px 0 rgba(255,255,255,.055), 4px 5px 12px rgba(0,0,0,.55), -2px -2px 8px rgba(255,255,255,.018);
  --raise-sm: inset 0 1px 0 rgba(255,255,255,.06),  2px 3px 6px  rgba(0,0,0,.50), -1px -1px 4px rgba(255,255,255,.015);
  --inset-sm: inset 2px 2px 5px rgba(0,0,0,.62), inset -1px -1px 2px rgba(255,255,255,.035);
  --inset:    inset 3px 3px 8px rgba(0,0,0,.60), inset -1px -1px 2px rgba(255,255,255,.03);
  --float:    0 0 0 1px rgba(255,255,255,.09), 0 18px 48px rgba(0,0,0,.68);
}

:root[data-theme="dark"][data-scheme="tv"] { --up: #2fbb88; --dn: #e8585f; --up-text: #2fbb88; --dn-text: #f26d72; }
:root[data-theme="dark"][data-scheme="bn"] { --up: #2ec58d; --dn: #ee5a6c; --up-text: #2ec58d; --dn-text: #f56f80; }
:root[data-theme="dark"][data-scheme="bo"] { --up: #4c8ff5; --dn: #eda63a; --up-text: #70a6ff; --dn-text: #eda63a; }

/* Warm mode ladder (surfaces only; note blue/cyan lines in UI tooltip) */
:root[data-comfort="1"][data-theme="dark"] {
  --well: #12100e; --bg: #191715; --bg1: #191715; --bg2: #141210; --bg3: #302c28;
  --raised-bg: #211e1b; --key-bg: #292623; --btn-bg: #292623; --overlay-bg: #302c28;
  --fg-hi: #f0ece5; --fg: #cbc5ba; --mut: #a9a297;
}

/* Light theme fallbacks + WCAG AA contrast fixes only */
:root[data-theme="light"] {
  --key-bg: var(--raised-bg);
  --overlay-bg: var(--bg1);
  --line-control: #6f768f;
  --mut: #5a6178;           /* 5.1:1 on chart well */
  --acc-text: #a84f00;      /* 4.6:1 text; keep --acc #dc6a00 for fills/LEDs */
  --up-text: var(--up);
  --dn-text: var(--dn);
  --up-w: color-mix(in srgb, var(--up) 9%, transparent);
  --dn-w: color-mix(in srgb, var(--dn) 8%, transparent);
}
```

### 2. Scales & Named Z-Index Tokens
- Spacing: `4 / 8 / 12 / 16 / 20 / 24px`
- Radius: `8 / 12 / 16 / 20px` (pills: `999px`)
- Type: `11 / 12 / 13 / 15 / 20 / 24px` (**no text smaller than `11px`**)
- Motion: `120 / 200 / 320ms` (`transform` & `opacity` only)
- Z-index: `--z-chart-fx: 1; --z-legend: 4; --z-hud: 10; --z-dock: 20; --z-popover: 40; --z-modal: 60; --z-toast: 80;`

### 3. Canvas Color Safety Rule
The canvas currently appends hex alpha strings (`C.up + '88'`, `C.bol + '16'`) and parses 6-digit hex in `inkOn()`.
- Keep `--up`, `--dn`, `--acc`, `--mut`, `--bol`, `--gold`, `--smc`, `--cyan`, `--blue`, `--orchid` as **strict 6-digit hex** (never `oklch()`, `color-mix()`, or `rgba()`).
- Add one helper `withAlpha(color, alpha)` handling `#rgb`, `#rrggbb`, and `rgb(...)`, and replace every `C.* + 'xx'` concatenation.

---

## PHASE 0 — Baseline, Security Leaks, Wrong Data & Source Bugs

### 0.0 Baseline Snapshot (Do First)
- Save baseline screenshots (before any edit) into `tests/baselines/` for `360×740`, `390×844`, `844×390`, `768×1024`, `1024×768`, `1366×768`, `1440×900`, `1920×1080`, `2560×1440` (dark + light; note if automated Playwright is not installed yet, capture core sizes `360×800`, `844×390`, `1366×768`, `1920×1080` first).
- Create `docs/HARDENING_STATUS.md`.

### 0.1 Partial Footprint Bar (`frontend` + `backend`)
- **Bug:** `fpNewBar()` sets `pt: false` and never sets `pt: true`. `rebuildFpBars()` replaces kline volume with only trades received since page load (e.g., `Bar Vol 1.49K` vs chart `VOL 46.82K`).
- **Backend:** Locate market/footprint routes and add optional open-bar `aggTrades` backfill starting at bar open (with rate-limit budget & timeout caps so short TFs backfill cleanly without hitting Binance 429). Return `{ trades, complete: bool, from_ts }`.
- **Frontend:**
  - If backfill is unavailable, incomplete, page loaded mid-bar, WS reconnected, or `meta.health.gapEvents > 0`, set `pt = true`.
  - On `pt === true`: render label `"Order flow since HH:MM"`, suppress `DIV` / `ABS` / `POC` / imbalance badges on that bar, and use kline volume + taker delta for Pulse **Bar Vol** and **CVD**.
- **Done when:** Bar Vol matches kline volume within `0.5%`, or bar is clearly marked partial (unit test verifies both paths).

### 0.2 Invented Values on OHLC Bars (`frontend`)
- **Bug:** `rebuildFpBars()` sets `tbv = k.v / 2` when `k.tbv == null`, and `minD: Math.min(0, dv), maxD: Math.max(0, dv)`.
- **Fix:**
  - If `k.tbv == null || !isFinite(k.tbv)`: set `d = null, bv = null, av = null` and display `"—"`.
  - If `!b.fp`: set `minD = null, maxD = null` and display `"—"` in both footprint stats table (`drawFootprint`) and `#pkMinMax` (`updateCardsUI`).
  - Guard all arithmetic/division/formatting against `null` (`fv(null)` returns `"—"`).

### 0.3 Raw Upstream Error Leaks & Key Redaction (`backend` + `frontend` — CRITICAL)
- **Bug:** `/api/video/search` can leak raw `403 Client Error: Forbidden for url: https://www.googleapis.com/...` (which often carries `?key=...`) into `#benVidStatus` (`j.yt_error`) and `#benVidTavilyMeta` / `#benVidTavilyAnswer` (`tv.error`).
- **Backend:**
  1. Immediately inspect `/api/video/search` response body and server logs. If any API key appears, **STOP and tell the owner to rotate and restrict the key immediately**.
  2. Add a central error sanitizer + structured JSON error schema: `{ "code": "UPPER_SNAKE_CODE", "message": "Plain user-safe message" }`.
  3. Add a logging filter that redacts `key=`, `api_key=`, `token=`, `Bearer `, `X-API-Key`, `X-Admin-Key`, and env secret values.
  4. Audit EVERY endpoint handler:
     - `/api/video/feed`, `/api/video/refresh`, `/api/video/search`, `/api/video/music`, `/api/video/status`
     - `/api/chat`, `/api/chat/history`, `/api/chat/clear`
     - `/api/voice/status`, `/api/voice/warm`, `/api/voice/chat`, `/api/tts`
     - `/api/sika/status`, `/api/sika/config`
     - `/api/risk-intel/weather`, `/api/risk-intel/news-gate`, `/api/risk-intel/why`, `/api/risk-intel/xray`, `/api/third-eye`, legacy `/api/risk/*`
     - `/api/market/snapshot`, `/api/market/klines`, `/api/market/movers`, `/api/market/spec`, `/api/market/open-interest`, `/api/market/indicators`
     - `/api/ta/bookings`, `/api/ta/bookings/{code}`, `/api/ta/unpack`
  5. Never return `str(exc)`, URLs with query strings, stack traces, or env var names to clients.
- **Frontend:**
  - Add one `mapErrorCode(code, fallback)` table translating codes to plain English (e.g., `VIDEO_PROVIDER_UNAVAILABLE` → `"Video search is unavailable. Showing web results instead."`).
  - Update `apiJson`, `readErrMsg`, `benApi`, `runVideoSearch`, `renderTavily`, `musicSearch`, `sendChat`, `sendVoice`, `fetchSpokenReply`.

### 0.4 Calendar-Aware Time Axis + UTC/Local Toggle (`frontend`)
- Replace `every = Math.max(1, Math.ceil(78 / bw))` + `HH:mm`-only formatting (`ft()`), which prints `"07:00"` seven times on 6H.
- Build `formatAxisTick(ts, prevTs, tfMs, useUtc)`:
  - Stronger weight/label at day boundaries (`"21 Dec"`) and month/year boundaries (`"Jan"`, `"2027"`).
  - Full date + time on crosshair/tooltip and footprint `Time` row.
  - Add a visible **UTC / Local** toggle persisted in `sikax7_v1.tzMode`.

### 0.5 Liquidation Diamonds Gutter (`frontend`)
- In `drawFootprint()`, aggregate liquidations per `(bar, priceRowIdx)` and render diamonds in a narrow `6–8px` gutter beside cells (never on top of bid×ask digits). Show exact count/USD total on hover/tap HUD.

### 0.6 Dead & Low-Precision Metrics (`frontend`)
- `tick.tps` is never assigned (`Flow 0/s` forever). Compute rolling 5s trade count/sec from a timestamp queue inside `fpAddTrade()` (pruned every second, handles idle = `0.0/s`).
- `Spread` displays `0.0bp` on BTC; format with 2 decimals (`bps.toFixed(2)`) and/or tick count (`1t · 0.02bp`).

### 0.7 Verified Source Bugs (`frontend`)
1. `saveSpeechSettings()`: switch `apiFetch('/api/sika/config', ...)` → `apiJson('/api/sika/config', ...)` (currently reads properties off a raw `Response`).
2. Declare `let cvdTotal = 0;` at module scope before `rebuildFpBars()` (fixes strict-mode `ReferenceError`).
3. `playMusicIndex()`: update `#benMusStatus` to `"Now playing · <title>"` (currently stays stuck on `"Stopped..."`).
4. Lower `.chart-stage::after` from `z-index: 6` to `z-index: 1` (`var(--z-chart-fx)`) so `#lg` (`z-index: 4`) is never dimmed under the shadow.

### Phase 0 Verification Gate
- Backend tests assert no endpoint returns `str(exception)` or `key=`.
- Frontend unit tests verify `pt` partial-bar math, `null` → `"—"` formatting, `formatAxisTick` across midnight/month rollover, rolling 5s `tps`, and `withAlpha()`.
- Manual/automated check: no `"07:00"` repeat on 6H, no liq diamonds covering digits, `Bar Vol` matches kline volume or shows `"Order flow since HH:MM"`.

---

## PHASE 1A — CSS Layer Consolidation & Dead Code Removal (No Visual Change)

1. Merge ALL **21 `<style>` blocks** (`<style>`, `#neu`, `#neu2`, `#sika-assistant`, `#sx7-super`, `#sx7-final`, `#sx7-v8`, `#sx7-risk`, `#smc-deck`, `#sx7-v15`, `#sx7-sika-dock`, `#sx7-tf-picker`, `#sx7-tablet`, `#sx7-fp-follow`, `#sx7-ta-addon`, `#sx7-ind-figs`, `#sx7-third-eye`, `#sx7-ta-palette`, `#sx7-ta-font`, `#sx7-deck-fit`, `#sx7-ben-media`) into:
   ```css
   @layer tokens, base, layout, components, themes;
   ```
   One definition per token and per component. Strip `!important` wherever layers solve specificity (especially `.ben-bar` overrides and `html.app-scrollable`).
2. Add the tiny pre-paint `<head>` script setting `data-theme`, `data-scheme`, `data-comfort` from `sikax7_v1` (fallback `sikax_v7`) BEFORE first paint.
3. Verify coverage, then remove dead code:
   - CSS: `.radar-bar`, `.radar-head`, `.regime-pill`, `.r-meta`, `.r-bench`, `.radar-tabs-row`, `.r-tabs`, `.r-tab`, `.r-cnt`, `.r-err`, `.r-warn`, `.r-cards`, `.r-card`, `.rc-*`, `.r-table*`, `#snpToast`, `.st-*`.
   - DOM/JS: `#legacySniperV7`, `SIKA_LEGACY_SNIPER_V7`, `renderSmcUI`, `renderSmcLayerChips`, `drawSmcLayer`, `zoneBox`, `evalBenjamin`.
4. **Stop & compare screenshots** against Phase 0 baselines (must match visually).

## PHASE 1B — Module Split, Self-Hosted Fonts & Strict CSP

1. Split frontend JS & CSS into clean modules (`tokens`, `chart`, `footprint`, `chat`, `media`, `ta`, `risk`, `strings`, `icons`, `errors`) with a minimal build step (ask owner before choosing bundler, e.g. Vite vs esbuild, and ensure backend serves built assets cleanly from `dist/` or `static/`).
2. Self-host **Inter** (with **built-in tabular figures** for canvas stability!) and **Playfair Display** as subset WOFF2 with `font-display: swap`.
3. Add strict **Content-Security-Policy** header in backend middleware (with SHA-256 hash for the pre-paint `<head>` script, explicit `frame-src https://www.youtube-nocookie.com`, `connect-src 'self' wss://fstream.binance.com`).
4. **Stop & verify:** zero console errors, zero CSP violations, zero `ReferenceError` in strict ES modules, screenshots match Phase 1A apart from crisp self-hosted fonts.

---

## PHASE 2 — App Shell Grid, Unified Right Dock & Zero Empty Space

1. **CSS Grid Shell:** Rows `header / deck / workspace / toolbar`. Workspace columns: `minmax(0, 1fr) var(--dock-w, 0px)`. Price axis and latest candle/footprint bar must NEVER be covered.
   - Remove `margin-right` push (`sx7-sika-dock`) and `position: fixed` right overlay (`ben-expanded`).
2. **One Unified Right Dock:**
   - Tabs: **`Copilot | Videos | Music | Markets | Book | Tape`**.
   - Width: `clamp(340px, 28vw, 480px)`, drag-to-resize (`320px–560px`), persisted in `sikax7_v1`.
   - Below `1100px`: bottom sheet with **peek / half / full** snap states.
   - **Never reparent a live YouTube `<iframe>`** (reloads playback). Both video & music iframes live permanently inside the dock. `#benBar` stays in the deck and displays a compact `"Now playing"` bar when audio/video runs.
3. **Container Queries:** Put `container-type: inline-size` on `.pulse-card`, `.center-card`, and `.ben-bar`. Remove the `sx7-deck-fit` rule that hides `#pulseCard` when chat opens below `1800px`.
4. **Fill Empty Space (Data or Chart Height — Never Decoration):**
   - **Deck (`~175px → ~125px`):** At `≥1440px`, timeframes + indicators share one row; `Last Break` sits beside layer chips; Pulse prints collapse to 1 line; `#benBar` matches exact row height (`align-items: stretch`).
   - **Videos pane:** Full-width `16:9` player pinned at top → title & channel → scrollable `"Up next"` list filling 100% remaining height. Collapse **Sika brief** to headline while playing.
   - **Music pane:** Full-width `16:9` player → title + transport controls → queue with **thumbnails and durations** filling remaining height (zero blank void).
   - **Chart right gap:** Default `8–12` bars right of latest candle; show `"Latest"` pill after panning away.
   - **Footprint history:** Quiet normal candles for `!b.fp` bars + **one** vertical `"Order flow from HH:MM"` divider (delete repeated `"OHLC"` tags per bar).
   - **Footprint price range:** Fit **all visible bars** (delete `const focusN = ... ? 3 : 5;` clipping).
   - **Bottom toolbar:** Reduce `.dock-wrap` height to **`48px`**.
5. **Controls Match Active Chart Mode:**
   - One chart-type switch: **`Candles | Footprint`**. SMC and TA are overlays.
   - In Footprint mode, hide `VOL`, `MACD`, `RSI`, and `Candles`.
   - Delete filler `"Footprint active (tap SMC tab or dock FP to switch)."` and `"Candlestick + SMC active."`.

---

## PHASE 3 — `#0b0b0b` Dark Theme, Canvas Contrast, Uniform Panels, Sika Brief & Flag Shader

1. **Apply Canonical `#0b0b0b` Token Block** (above) + migrate saved `localStorage` EMA defaults ONLY when matching old values:
   - EMA 20: `#fbbf24 → #f0b54a` (light: `#b45f0a`)
   - EMA 60: `#fb7185 → #e48ad0` (light: `#a8327f`)
   - EMA 200: `#a78bfa → #cfd3da` (light: `#475569`)
   - VWAP (keep dashed): `#22c7dd → #38c6e0`
   - Bollinger: `#a78bfa → #a99cf0`
   - MACD / Signal: `#6aa5ff`, `#f0b54a`
   - Update `EMA_PALETTE` and `LIGHT_COLOR_MAP`.
2. **Color Discipline:**
   - Remove color washes on `.pulse-card`, `.center-card`, `.fp-mode`, `.ta-mode`, `.ben-bar` (2px top rail stays).
   - Keep 4px glow ONLY for live feed dot, alert dots, and toggle LEDs (remove from `.brand-orb`, `.web3-pill`, `.tf-badge`, `.pri-btn`).
   - Selected controls = `--well` inset + orange LED + `--fg-hi` label. Direction colors always pair with `▲ / ▼ / + / −`. Amber `#f0b54a` + icon = warnings. Violet `#a99cf0` = SMC.
3. **SMC Zones (`drawSmcOverlay`):** Follow active scheme via `C.up` / `C.dn`:
   - Order Blocks: `0.16` fill + `2px` solid edge.
   - FVGs: `0.10` fill + dashed edge.
   - Labels: same token + `inkOn()`.
4. **Footprint Cells (`drawFootprint`):**
   - `ba`/`bah` alpha: `(0.07 + share * 0.35) * dim`. `delta`/`vol`: `0.10 + share * 0.32`. (Max `0.42`.)
   - Both sides use `#eef0f3`. Imbalances use **bold `#ffffff` + `2px` `--up`/`--dn` outer edge bar**.
   - POC row: gold outline, fill alpha **`0.14`**. Outside VA: use `--fg`, not `--mut`.
   - Unit test computes contrast on `#0b0b0b` across all 3 schemes (assert `>= 4.5:1`; expected `>= 6.9:1` non-POC / `>= 5.4:1` POC).
5. **Chart Sharpness:** Raise DPR cap to **`2.5`** (benchmark mid-range Android; only lower if frame time > `16ms`). Snap grid lines, wicks, and body edges to whole device pixels.
6. **Uniform Panel Shell, Overlays & Chat Cards:**
   - Every floating surface (`#toast`, `.risk-bar.on`, `.drawer`, `.sheet`, `#tooltip`, `.ta-flyout`, `.ben-pop`, `.tf-menu`) uses `--overlay-bg`, `--float`, **`44px` header**, one tab style, one icon-button style.
   - `.ben-bar` matches `.pulse-card` / `.center-card` radius, hairline, and elevation. Dark glass tabs ONLY over flag artwork; Videos/Music use theme tokens.
   - **Uniform Dark Chat Bubbles (no mismatched gradient/shadow):**
     - `btc_lord` (assistant): `background: var(--well); border: 1px solid var(--line); box-shadow: none; border-radius: 16px 16px 16px 4px;`
     - Human (user): `background: color-mix(in srgb, var(--acc) 10%, var(--key-bg)); border: 1px solid color-mix(in srgb, var(--acc) 26%, var(--line)); box-shadow: none; border-radius: 16px 16px 4px 16px;`
   - Chat UX: stream replies with Stop button (add backend SSE/streaming endpoint or clean graceful fallback), 4 context-aware suggestions + `"More"`, move `Talk / Depth / Voice / Auto-Speak` into header popover, source chips, Retry, `"Jump to latest"`, `aria-live="polite"`, `visualViewport` keyboard offset.
7. **Single Audio Bus (`SikaAudioBus`):** Video pauses music; TTS pauses/ducks music; mic pauses all playback.
8. **Product Naming Hygiene:**
   - `"+Tavily"` + `"YouTube"` → One **`"Search"`** button + opt-in **`"Sika brief"`** toggle.
   - `"Tavily Web Intel"` → **`"Sika brief"`**; `"YouTube (Tavily)"` → **`"YouTube"`**; `"Tavily used 3/25"` → **`"3 of 25 web lookups used today"`**; `"· tavily ·"` / `"TAVILY"` badge → remove or `"Web"`.
   - Model slug & per-message model → `"btc_lord"` (model name admin-only).
   - `.env`, key names, `"restart the server"`, `"Kaggle / Vast / Modal"` → admin-only screen or logs.
   - Keep `"YouTube"` (video attribution) and `"Binance"` (market data source).
   - **Automated grep test:** UI bundle & templates must have ZERO matches for `/tavily|openrouter|deepseek|gemini|groq|\.env|API_KEY/i`.
9. **Sika Brief (`backend` + `frontend`):**
   - Backend returns structured JSON:
     ```json
     {
       "headline": "One-sentence answer",
       "points": ["Key point 1", "Key point 2"],
       "caveat": "What is disputed or unconfirmed",
       "sources": [{ "title": "...", "url": "https://...", "domain": "publisher.com", "published": "ISO-8601" }],
       "as_of": "HH:MM"
     }
     ```
   - Frontend renders `13px / 1.55`, `max-width: 70ch`, clamped with `"Read more"` (NO nested scrollbar), skeleton loader, failure copy `"Sika couldn't build a brief. Videos are still below."` + Retry.
   - Search row: input + `"Search"`, active coin as removable chip (replaces `#benVidCoin`), refresh icon button (replaces `#benVidFresh`).
10. **Ghana Flag WebGL Shader (`createFlagShader`):**
    - Add `uniform float uExposure;` (`0.84` dark, `0.80` warm, `1.0` light).
    - Pin pole in `waveH()`: scale by `mix(0.2, 1.0, smoothstep(0.05, 0.8, uv.x))`; 2 broad wave layers (~6s cycle).
    - Displacement `h0 * 0.070` → `h0 * 0.035`.
    - Replace `float sheen` → `gl_FragColor` with:
      ```glsl
      float shade = 0.80 + 0.24 * diff + 0.05 * h0;
      vec3  col   = base * shade * uExposure;
      gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
      ```
    - Default `starX: 50`, `botX: 78`. Remove white sheen sweep on `.ben-chip::after`.
    - Cap at 30 fps, pause off-screen (`IntersectionObserver`), handle `webglcontextlost`/`webglcontextrestored`, static frame for `prefers-reduced-motion: reduce`.

---

## PHASE 4 — Phone, Tablet & Landscape

1. Viewport meta: add `viewport-fit=cover`; **remove** `maximum-scale=1.0, user-scalable=no`.
2. Portrait phone layout order: compact header → chart (`>= 55dvh`) → `Pulse | SMC | Media` sheet → `48px` toolbar. `#benBar` becomes a `56px` now-playing bar.
3. Keep `touch-action: none` on `canvas#cv` ALWAYS (delete `html.app-scrollable canvas#cv { touch-action: pan-y; }`).
4. Landscape phones (`844×390`): tablet rules + height media query (`max-height: 500px`): one-row header, full-height chart (`>= 360px` min), deck behind a toggle button.
5. Touch targets: `>= 44px` under `@media (pointer: coarse)`, `>= 24px` with mouse (expand hit padding without bloating icons).
6. Popovers/flyouts/menus render as scrollable bottom sheets on phones.

---

## PHASE 5 — WCAG 2.2 AA, Accessibility, Copy & Panel States

1. Light `Swing BOS` & `Session VP` legend dots use `var(--fg)` (replace `#d5d9e2`).
2. Add `@media (prefers-contrast: more)` (`--line-control` borders + `--mut` → `--fg`) and `@media (forced-colors: active)` (real borders + border-based selected state).
3. Semantics & keyboard: `tablist` / `aria-selected` on tabs, `aria-pressed` on toggles, `aria-label` on icon buttons; dialogs get `role="dialog"`, `aria-modal="true"`, focus trap, Escape, restore focus; `#toast` gets `role="status"`; chart gets a text summary for screen readers; allow selecting/copying prices and text; `?` opens shortcut modal.
4. Formatting & language: `Intl.NumberFormat` everywhere (tabular digits), explicit units on OI & liquidations; plain labels (`"High fragility"`, `"Short liq"`, `"Colors: Blue/Orange"`, `"API key"`); centralize UI strings in one module; one inline SVG icon set replacing emoji/Unicode icons.
5. Every panel implements **loading, empty, error, stale, and offline** states.
6. *Post-hardening enhancements (separate PRs only after Phases 0–7 pass):* `Ctrl/⌘+K` command palette, fuzzy symbol search + favourites, URL state (`?symbol=&tf=&mode=`), saved layouts, installable PWA shell.

---

## PHASE 6 — Backend Hardening & Contract Reliability

Audit the actual backend codebase (do not guess stack — confirm FastAPI/Flask/etc. first):
1. **Strict input validation** on every endpoint (symbol regex `^[A-Z0-9]{3,20}$`, allowlisted intervals, bounded `limit`, `max_length` on text queries/prompts, audio MIME + byte limit check).
2. **Timeouts, retries with backoff, and circuit-breakers** on all upstream HTTP calls (Binance, YouTube, web search, LLM, speech/TTS). Never hang worker threads.
3. **Structured `{ code, message }` error handlers** globally (400, 401, 403, 404, 422, 429, 502, 504, 500) + request correlation ID header (`X-Request-ID`).
4. **Security headers middleware:** `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, `X-Frame-Options: DENY`, tight CORS allowlist (no `*` with credentials).
5. **Auth & rate limiting:** Constant-time comparison (`hmac.compare_digest`) for `X-API-Key` and `X-Admin-Key`; per-route rate limits on expensive endpoints (`/api/chat`, `/api/voice/chat`, `/api/tts`, `/api/video/search`, `/api/risk-intel/*`).
6. **Health endpoints:** `/healthz` (liveness) and `/readyz` (config sanity check returning booleans only — NEVER key values).
7. **OpenAPI contract:** Export/verify schemas match what frontend calls; add `pytest` tests mocking upstream providers (happy path, 401, 429, timeout, malformed JSON, error redaction).

---

## PHASE 7 — GitHub Open-Source Contribution Standards

Prepare the repository so outside contributors can clone, run, test, and open clean PRs immediately:

1. **Standard Repo Files:**
   - `README.md`: concise overview, architecture diagram, screenshot(s) with no secrets, prerequisites, 3-command local dev setup, test commands, env config link, roadmap, disclaimer (research context, not financial advice).
   - `CONTRIBUTING.md`: fork/branch workflow, Conventional Commits, coding style, how to run tests locally, frontend/backend module map, PR checklist.
   - `CODE_OF_CONDUCT.md`: Contributor Covenant v2.1.
   - `SECURITY.md`: how to privately report vulnerabilities, supported versions, secret-rotation guidance.
   - `CHANGELOG.md`: Keep a Changelog format starting with `v1.5.x`.
   - `LICENSE`: **Ask owner first** (MIT vs Apache-2.0 vs GPL-3.0). Do NOT guess.
   - `.env.example`: every env var documented with placeholder values ONLY (no real keys!).
   - `.gitignore`: `.env`, `.env.*` (`!.env.example`), `__pycache__/`, `.venv/`, `node_modules/`, `dist/`, `*.sqlite*`, `logs/`, `.DS_Store`, `coverage/`, `playwright-report/`.
2. **GitHub Templates & Automation:**
   - `.github/PULL_REQUEST_TEMPLATE.md` (summary, linked issue, screenshots for UI changes, test output, security/vendor-string checklist).
   - `.github/ISSUE_TEMPLATE/bug_report.yml`, `feature_request.yml`, `config.yml`.
   - `.github/dependabot.yml` (pip, npm, github-actions).
   - `.github/workflows/ci.yml`:
     - **Secret scan:** `gitleaks` (fail on any leaked key).
     - **Backend job:** `ruff check`, `ruff format --check`, `pytest -q` (with mocked upstreams + error-redaction test).
     - **Frontend job:** vendor/secret regex check (`/tavily|openrouter|deepseek|gemini|groq|\.env|API_KEY/i`), CSS no-literal-color-outside-tokens check, canvas WCAG contrast unit test, build check, lint/typecheck if configured.
     - **E2E job:** Playwright core matrix (`360×740`, `844×390`, `1366×768`, `1920×1080` dark `#0b0b0b` + light) + `axe-core` (0 serious/critical issues) + console error check.
3. **Tooling Config:**
   - `pyproject.toml` (Python version pin, `ruff`, `pytest` config, pinned/locked dependencies).
   - `package.json` (scripts: `dev`, `build`, `lint`, `test:unit`, `test:e2e`, `check:hygiene`).
   - `.editorconfig` (UTF-8, LF endings, 2-space JS/CSS/HTML, 4-space Python).

---

## Final Test Matrix & Definition of Done
- **Core CI matrix (every phase):** `360×740`, `844×390`, `1366×768`, `1920×1080` in Dark (`#0b0b0b`) and Light.
- **Full release matrix (end of Phases 5–7):** Add `390×844`, `768×1024`, `1024×768`, `1440×900`, `2560×1440`; Dark (`#0b0b0b`), Warm, Light; spot-check `tv`, `bn`, `bo`; desktop with Right Dock open & closed.
- **Must pass:**
  - Zero horizontal scroll, zero clipped/overlapping controls; price axis & newest candle always visible.
  - Chart `>= 65%` viewport height on desktop (`1366×768+`), `>= 55%` on portrait phones.
  - Zero console/CSP errors; zero serious/critical axe issues; all DOM & canvas contrast pairs `>= 4.5:1`.
  - Zero matches for `/tavily|openrouter|deepseek|gemini|groq|\.env|API_KEY/i` in user-visible UI.
  - Zero color literals outside token block (except flag shader & mascot art).
  - No theme flash on load; even wicks on Android; legend at full brightness.
  - Throttled mid-range phone: `LCP < 2.5s`, `INP < 200ms`, `CLS < 0.1`.
  - Designed states tested for offline, slow network, dropped WS, `401`, `429`, and empty results.
  - CI passes green on GitHub; clean clone runs from `README.md` with `.env.example` alone.