# sika_x7 v1.5 Hardening Status

Executor: DeepSeek in OpenCode
Started: 2026-12-22
Repo state: Git initialized locally (baseline commit `99b23ae`, branch `hardening/frontend-upgrade`).
Source of truth: `docs/SIKA_X7_NEXT_GUIDE.md` + `AGENTS.md` (both saved in-repo on 2026-12-22).

## Phase 0 — Baseline, security leaks, wrong data, source bugs

- [x] 0.0 Baseline snapshot (`tests/baselines/`, 9 viewports × dark/light) + this file
- [x] 0.1 Partial footprint bar (backend aggTrades backfill + frontend `pt`)
- [x] 0.2 Invented values on OHLC bars (`tbv`, `minD`, `maxD`, `null` → `—`)
- [x] 0.3 Raw upstream error leaks + key redaction (backend + frontend)
- [x] 0.4 Calendar-aware time axis + UTC/Local toggle
- [x] 0.5 Liquidation diamonds gutter
- [x] 0.6 Dead / low-precision metrics (`tps`, spread)
- [x] 0.7 Verified source bugs (`saveSpeechSettings`, `cvdTotal`, music status, chart z-index)
- [x] Phase 0 gate: `withAlpha()` canvas helper, backend/frontend error-code parity, JS unit tests

## Phase 1A — CSS layer consolidation & dead code removal
- [x] CSS consolidated into `src/frontend/styles/` 5-layer architecture (`tokens`, `base`, `layout`, `components`, `themes` + `index.css`); built `app.css` starts with `@layer tokens, base, layout, components, themes;` and has zero unlayered top-level rules
- [x] Canonical token layer (59 tokens: base `:root` + `themes` overrides for light / schemes / comfort) with responsive `--gutter` preserved
- [x] Dead selector removal: `.radar-bar*`, `.regime-pill`, `.r-meta/.r-bench/.r-tabs/.r-tab/.r-cnt/.r-err/.r-warn/.r-cards/.r-card`, `.rc-*`, `.r-table*`, `#snpToast`, `.st-*` (162 dead selector occurrences removed)
- [x] Dead JS/HTML removed: `SIKA_LEGACY_SNIPER_V7`, `renderSmcLayerChips`, `renderSmcUI`, `zoneBox`, `drawSmcLayer`, `evalBenjamin`, `#legacySniperV7`; `tests/test_benjamin.py` reduced to the two UI regression tests (7 engine-specific evalBenjamin tests removed with the dead engine)
- [x] `!important` reduced from 60 to 9 (only prefers-reduced-motion safety rules + mobile `.ta-flyout` left/right/top that must beat desktop inline JS positioning); verified `.ben-bar` and `html.app-scrollable` conflicts no longer need `!important`

## Phase 1B — Module split, self-hosted fonts, strict CSP
- [x] Frontend JS split into ES modules under `src/frontend/js/` (`tokens`, `strings`, `errors`, `chart`, `footprint`, `ta`, `icons`, `chat`, `risk`, `media`, `ui`, plus `app` orchestrator)
- [x] CSS split into cascade-ordered modules under `src/frontend/styles/` (`index.css` imports `tokens`, `base`, `theme-neu`, `theme-neu2`, `chat`, `shell-*`, `v8`, `risk`, `smc`, `v15`, `dock`, `tf-picker`, `tablet`, `footprint`, `ta`, `indicators`, `third-eye`, `ta-*`, `deck-fit`, `media`)
- [x] Minimal build step with **esbuild** (owner-approved): `scripts/build_frontend.mjs` -> `src/sika_x7_agent/api/static/built/` (`app.js`, `app.css`, `fonts/*.woff2`), served by FastAPI at `/assets/*`
- [x] Self-hosted **Inter** (variable 400–800, latin + latin-ext subset WOFF2, tabular figures feature available via `font-variant-numeric`) and **Playfair Display** (700–800, latin + latin-ext subset WOFF2), `font-display: swap`; OFL license files saved in `src/frontend/fonts/`
- [x] Strict CSP: shell now has one hashed pre-paint `<head>` script (theme/scheme/comfort before first paint); app JS/CSS is external `/assets/*`; CSP `script-src 'self' 'sha256-…'; script-src-attr 'none'`, `font-src 'self'`, `frame-src` YouTube-nocookie/YouTube, `connect-src 'self' wss://fstream.binance.com`

## Phase 2 — App shell grid, unified right dock, zero empty space
- [x] CSS Grid shell: `.app` rows `header / deck / workspace / toolbar`; workspace columns `minmax(0, 1fr) var(--dock-w, 0px)`; dock is a real grid column so the price axis and latest candle/footprint bar are never covered; removed the `sika-chat-open` margin-right chat push and `ben-expanded` fixed desktop overlay; deduplicated the replaced deck/drawer/chat/media CSS blocks in `components.css`
- [x] Unified resizable right dock: **Copilot | Videos | Music | Markets | Book | Tape**; preserved all existing IDs/hooks (`#sikaChatPanel`, `#benVidPane`, `#benMusPane`, `#paneMovers`, `#paneDom`, `#paneTape`, `#benPqcBtn`, `#benPqcSheet`, `SikaBenCard`); desktop width `clamp(340px, 28vw, 480px)` with drag handle 320–560px persisted in `sikax7_v1.dockW`; below 1100px bottom sheet with peek / half / full snap states; `#benVidFrame` and `#benMusFrame` permanently inside the dock (never reparented or replaced on tab switch/close); `#benBar` stays permanently in the deck with Flag card, `#benPqcBtn`, and compact “Now playing” strip while media is playing
- [x] Container queries: `container-type: inline-size` on `.pulse-card`, `.center-card`, and `.ben-bar`; card internals respond to their own inline width; removed the old rule that hid `#pulseCard` when chat opened below 1800px
- [x] Zero empty space: desktop deck measured **125px** (5px padding + 120px stretch-matched cards); at ≥1440px timeframes + indicators share one row, `Last Break` sits beside layer chips, and Pulse prints collapse to 1 line; Videos pane pins full-width 16:9 player → title/channel → scrollable Up next list filling remaining height with brief collapsed to headline; Music pane full-width 16:9 player → title + transport controls → queue with thumbnails and durations filling remaining height; candle chart defaults to 8 bars right of latest candle with `Latest` pill working in Candles and Footprint; Footprint history draws quiet normal candles plus one vertical `Order flow from HH:MM` divider (no repeated per-bar `OHLC` labels); Footprint price range fits all visible bars (`focusN` removed); bottom toolbar `.dock-wrap` is **48px**
- [x] Controls match active chart mode: one `Candles | Footprint` switch (SMC and TA remain overlays); Footprint mode hides VOL, MACD, RSI and the legacy Candles style button; deleted the two filler status sentences

## Phase 3 — `#0b0b0b` dark theme, canvas contrast, flag shader polish
- [x] Canonical `#0b0b0b` obsidian ladder in `tokens.css` / `themes.css`: `--well #0b0b0b`, `--bg/--bg1 #121212`, `--bg2 #0e0e0e`, `--bg3 #282828`, `--raised-bg #191919`, `--key-bg/--btn-bg #212121`, `--overlay-bg/--tag #282828`, `--hud rgba(11,11,11,.94)`, `--fg-hi #ededed`, `--fg #c6c6c6`, `--mut #9e9e9e`, `--line rgba(255,255,255,.07)`, `--line-hi rgba(255,255,255,.13)`, `--line-control #737373`; scheme up/down + up-text/dn-text tokens for `tv` / `bn` / `bo`; warm overrides and light AA fallbacks
- [x] Elevation + low-glow discipline: canonical `--raise` / `--raise-sm` / `--inset-sm` / `--inset` / `--float`; 4px glow removed from brand orb, WEB 3.0 pill, TF badge and primary button; selected controls use well inset + orange LED + near-white label; card colour washes removed from Pulse / SMC / FP / TA / Flag cards (2px top rail kept); chart tokens remain strict 6-digit hex
- [x] Chart series migration (only saved colours equal to old defaults): EMA 20 `#fbbf24→#f0b54a`, EMA 60 `#fb7185→#e48ad0`, EMA 200 `#a78bfa→#cfd3da`, VWAP `#22c7dd→#38c6e0`, Bollinger `#a78bfa→#a99cf0`, MACD/signal `#6aa5ff`/`#f0b54a`; `EMA_PALETTE` + `LIGHT_COLOR_MAP` updated
- [x] Canvas contrast & sharpness: SMC Order Blocks use scheme `C.up`/`C.dn` at 0.16 fill + 2px solid edge, FVGs at 0.10 fill + dashed edge, labels `inkOn()`; footprint BA/BAH alpha `(0.07 + share*0.35)*dim`, DELTA/VOL `0.10 + share*0.32`, both sides `#eef0f3`, imbalance text bold `#ffffff` + 2px scheme outer bar, POC gold outline with 0.14 fill, outside-VA text uses `--fg`; DPR cap raised to 2.5 with device-pixel snapping for grid/wicks/body edges; `#lg` sits above `.chart-stage::after` (z-index 4 vs 1)
- [x] Uniform surfaces: one `--overlay-bg` + `--float` + 44px header style for toast, risk overlay, sheets, tooltip, TA flyout, flag popover, TF menu and PQC sheet; one tab + icon-button style; chat bubbles unified (assistant `--well` + hairline, human 10% accent on `--key-bg`, both shadowless with the prescribed radii); Flag card matches deck-card radius/hairline/elevation while Videos/Music use theme tokens
- [x] Vendor naming cleanup: one **Search** button + opt-in **Sika brief**; **Sika brief** replaces web-provider labels; **X of Y web lookups used today**; channel/status/tag strings cleaned; model slug/per-message model shown only as **btc_lord**; admin-only speech config copy; no vendor/env names remain in HTML, JS or built bundle
- [x] Structured Sika brief: `/api/video/search` returns `brief {headline, points[], caveat, sources[{title,url,domain,published}], as_of}` (legacy payload kept); UI renders 13px/1.55 max 70ch, clamped with Read more (no nested scrollbar), skeleton lines, exact error copy + Retry
- [x] Flag shader: `uExposure` 0.84 dark / 0.80 warm / 1.0 light; pole-pinned 2-layer ~6s wave field; displacement `h0*0.035`; diffuse shade replaces sheen/spec; default `starX 50`, `botX 78`; white chip sheen removed; 30 fps cap, IntersectionObserver pause, context-loss/restore handling and static reduced-motion frame
- [x] Single audio bus (`SikaAudioBus`): video/music/TTS/mic claim arbitration via YouTube postMessage; video iframe now includes `enablejsapi=1&origin=…`; chat adds Stop (AbortController), 4 suggestions + More, voice-settings popover, source chips, Retry, Jump to latest, `aria-live="polite"` and `visualViewport` keyboard inset

## Phase 4 — Phone, tablet & landscape
- [x] Viewport meta `viewport-fit=cover`, removed `maximum-scale`/`user-scalable`; `touch-action: none` kept on `canvas#cv` at all widths (removed `pan-y` override)
- [x] Portrait phone grid: compact header → chart (`min-height: 55dvh`, measured 58–59% of viewport) → Pulse | SMC | Media deck tabs → 48px toolbar; `#benBar` is a 56px now-playing bar; deck cards scroll inside a bounded sheet
- [x] Landscape phones (`max-height: 500px`): one-row header, `min-height: 360px` chart (measured 92% of 844×390), deck hidden behind `#bDeckToggle` overlay; popovers/flyouts/menus (`tf-menu`, `ta-flyout`, `ben-pop`, PQC, voice settings) become scrollable bottom sheets on phones
- [x] Touch targets: 44px minimum under `pointer: coarse` (dock, tabs, buttons, icon buttons, tf badge) and 24px with `pointer: fine`; hit padding expanded without growing compact icons
- [x] Android pan/scroll performance: `panOffset()` direction fix (drag right moves candles right), rubber-band clamping + snap back, inertial fling (`startPanInertia`/`stopPanInertia`), directional wheel pan, cached stage geometry (no layout reads per frame), adaptive DPR (2.5/2), DOM telemetry throttled/offloaded while interacting, depth/tape DOM only built for the active dock tab, price flash capped at 3 Hz without forced reflow, chart indicator panes capped at 30% height (candles ≥70%)
- [x] Mobile Copilot pane fill fix (removed layer override that collapsed `.sika-panel` height), form pinned to sheet bottom, hidden Stop control fixed (`.sika-stop[hidden]`)

## Phase 5 — WCAG 2.2 AA, accessibility, copy & panel states
- [x] Light theme legend swatch (`--chip-swatch`) uses `var(--fg)`; `prefers-contrast: more` token override lives in the themes layer so it actually wins in light/warm/dark (`--mut` → `--fg`, `--line-control` strengthened); `forced-colors: active` borders/selected states added
- [x] Semantics & keyboard: `tablist`/`tab` + `aria-selected` and roving tabindex (arrow/Home/End), `aria-pressed` on toggles, `aria-label` on icon buttons, dialogs have `role="dialog"`, `aria-modal="true"`, focus trap, Escape close and focus restore on Escape/close/backdrop; `#toast` is a status region; `#srChart` chart summary for screen readers; selectable/copyable prices and text; `?` opens the shortcuts dialog
- [x] Formatting & language: `Intl.NumberFormat` helpers (`intlNum`, `riFmt`) used for user-visible numbers; explicit base-asset units on OI and liquidation quantities (`115.70K BTC`, `Liq (BTC)`), plain labels (`High fragility`, `Long liq`, `Short liq`, `Colors: Blue/Orange`, `API key`); UI strings centralized in `strings.js` (`UI`) and inline SVG `UI_ICONS` replace chrome emoji/Unicode icons
- [x] Panel states: shared `setPanelState()` loading/empty/error/offline/ready + stale cache class; offline banner via `online`/`offline` events; video feed/search/brief loading-empty-error-offline states
- [x] Copy hygiene: backend video payloads sanitized at API boundary (cached channels/tags/brief text), oEmbed-verified music fallback; zero vendor/env names in HTML, JS modules and built bundle

## Phase 6 — Backend hardening & contract reliability
- [ ] Partially complete on `main` (pre-existing post-audit hardening):
  - [x] Structured error handlers + log redaction, CSP/security headers, X-API-Key constant-time auth, admin/trade key tiers, rate limits, request body limits, whitelisted read-only market client, SSRF-safe fetch paths, `/health`
  - [ ] `/healthz` + `/readyz`, `X-Request-ID` correlation headers, OpenAPI contract export/parity tests, full upstream timeout/circuit-breaker audit

## Phase 7 — GitHub open-source contribution standards
- [ ] Mostly complete on `main`:
  - [x] `README.md`, MIT `LICENSE` (Copyright 2026 Ayehnor99), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `.env.example`, `.gitignore`, Dependabot, CodeQL, CI (`test-and-scan`: pytest/bandit/pip-audit; `secret-scan`: Gitleaks), green security run `51086331980`, branch protection on `main` requiring PRs + `test-and-scan` + `secret-scan`
  - [ ] `.github/PULL_REQUEST_TEMPLATE.md`, issue templates (`bug_report.yml`, `feature_request.yml`, `config.yml`), `CHANGELOG.md`, `.editorconfig`, `package-lock.json`, Playwright/axe/canvas-contrast/vendor-string CI job

---

## Phase 0 implementation notes

### 0.1 Partial footprint bar
- Backend: `/fapi/v1/aggTrades` whitelisted; `MarketData.agg_trades_backfill()` paginates from the bar open with:
  - max 4 pages × 1000 trades per call (`_AGG_TRADES_MAX_PAGES`)
  - 2.0s wall-clock budget (`_AGG_TRADES_BUDGET_S`)
  - rolling per-process page budget: 60 pages/min (`_AGG_BUDGET_MAX_PAGES`; half of Binance's 2400/min weight quota)
  - 1s page cache; returns `{trades, complete, from_ts, bar_open, to_ts, count}`
  - New authenticated route: `GET /api/market/agg-trades?symbol=&interval=&barOpen=`
- Frontend (`sika_x7_ui.html`):
  - `fpStartBackfill()` runs on load/reconnect; WS aggTrades are buffered while backfill is in flight, then replayed with normal id dedup.
  - `pt=true` set when backfill fails/incomplete, WS disconnects/reconnects, or `gapEvents` increments; backfill resets the bar from raw trades (preserving liquidation totals) and clears `pt` when complete.
  - Partial bars render `Order flow since HH:MM` (timezone-aware) and suppress DIV / ABS / POC / imbalance / stacked / UA analytics.
  - Pulse Bar Vol and CVD use kline volume + taker delta (`fpResolveBarTotals`) for `pt` bars.
- Tests: `tests/test_market_backfill.py` (complete multi-page, page cap, rate budget, validation, route auth/error safety), `tests-js/phase0.test.mjs` (partial-vs-kline totals), `tests/test_phase0_ui.py`.

### 0.2 Invented values on OHLC bars
- `tbv` null guard and `null` → `—` retained; `fpResolveBarTotals()` centralizes the null-safe totals for footprint and OHLC bars; `#pkMinMax` and footprint stats table show `—` when unknown.

### 0.3 Raw upstream error leaks + key redaction
- `src/sika_x7_agent/error_safety.py`: `ERROR_MESSAGES`, `error_payload`, `redact_text`, `SecretRedactingFilter`, `install_redacting_filter`.
- `error_payload` now refuses to echo arbitrary/unsafe detail text into either `detail` or `message` (URLs with queries, env-var names, paths, tracebacks, raw secrets, raw exceptions are replaced with safe code/message).
- FastAPI HTTPException + RequestValidationError handlers return `{detail, code, message}`; log redaction filter installed on app/server handlers.
- Frontend `ERROR_TEXT`/`mapErrorCode` now lives in the testable `phase0-math` module and covers every backend `ERROR_MESSAGES` key (parity test in `tests/test_error_safety.py`).
- `/api/video/search`, `/api/video/feed`, `/api/video/refresh`, `/api/video/music`, fundamentals, and risk routes return safe codes, never provider exception strings.

### 0.4–0.7
- `formatAxisTick()` day/month/year boundary labels + `formatFullTime()`; `#bTz` UTC/LOCAL toggle persisted in the existing `sika_x7` store (`S.tzMode`).
- Liquidation diamonds aggregate per `(bar, priceRow)` in a 7px gutter (when `barW >= 62`) with count/USD in hover/tap HUD.
- `rollTps()` computes rolling 5s tps; spread shows 2-decimal bps plus tick count.
- `saveSpeechSettings()` uses `apiJson`; `cvdTotal` declared at module scope; `playMusicIndex()` updates `benMusStatus` to “Now playing”; `.chart-stage::after` z-index lowered to `1`.
- `withAlpha(color, alpha)` added to `tokens.js` and all 6 raw hex-alpha canvas concatenations replaced.
- Phase 1B moved the testable helpers into ES modules: `tokens.js` (`withAlpha`), `strings.js` (`formatAxisTick`/`fv`/`ERROR_TEXT`), `errors.js` (`mapErrorCode`), `footprint.js` (`fpResolveBarTotals`/`rollTps`).

---

## Evidence log

### Git baseline
```
git init -b main && git add -A && git commit -m "chore: import sika_x7 baseline"
99b23ae chore: import sika_x7 baseline
git checkout -b hardening/frontend-upgrade
```
No `.env`, database, log or `.run/` files are tracked (`.gitignore` verified).

### Backend + Python tests
```
uv run pytest -o addopts='' -q --disable-warnings
309 passed, 264 warnings in 25.54s
```
```
uv run ruff check src/sika_x7_agent/error_safety.py src/sika_x7_agent/market_data.py \
  src/sika_x7_agent/api/app.py src/sika_x7_agent/clients/binance_public.py \
  tests/test_market_backfill.py tests/test_error_safety.py tests/test_phase0_ui.py
All checks passed!
```
Repo-wide `uv run ruff check src tests` still reports **70 pre-existing errors** (62 auto-fixable) — outside Phase 0 scope; clean before Phase 7 CI gate.

### Frontend unit tests (Node built-in test runner, no new dependencies)
```
node --test tests-js/phase0.test.mjs
tests 6, pass 6, fail 0
```
Covers `withAlpha`, `fv(null)→—`, `formatAxisTick` midnight/month/year rollover, `mapErrorCode`, `fpResolveBarTotals` partial/complete/OHLC paths, `rollTps` 5s window.

### Inline JS syntax check
All 8 inline `<script>` blocks extracted and checked with `node --check`: **8 OK, 0 failed**.

### Baseline capture (Phase 0.0, pre-edit references)
```
node /tmp/opencode/phase0_baseline.mjs   (script copied to tests/baselines/capture_phase0_baseline.mjs)
tests/baselines/phase0-baseline.json
9 viewports × dark/light PNGs; problemCount: 0; scrollW == innerW everywhere.
```
Known baseline quirks:
- `844×390`: deck (`#benBar`, `.pulse-card`) rendered `0×0` (Phase 4 owns landscape layout).
- `1366×768`: light deck was `208px` tall in the first capture; re-capture after Phase 0 shows `176px` dark + light (no console problems). Keep an eye on this in Phase 3/5.

### Post-Phase-0 live smoke (after restarting server)
```
curl -s http://127.0.0.1:8060/health  -> 200 {"status":"ok"}
SIKA_BASELINE_OUT=/tmp/opencode/phase0_after node tests/baselines/capture_phase0_baseline.mjs
capturedAt 2026-12-22T12:58:32.087Z problemCount 0 consoleProblems []
```
Post-change screenshots: `/tmp/opencode/phase0_after/*.png` (9 viewports × dark/light; not committed).
Live footprint-mode smoke (`node /tmp/opencode/smoke_fp.mjs`):
```
fpOn: true, pkVol: "10.04K", pkMinMax: "+1.4/-178.0",
agg: "Ask Lift 45% (4.50K)", flow: "Flow 37.4/s",
legend: "V 10.03K · Δ -1.03K (-10.2%)", probs: []
```
Screenshot saved to `/tmp/opencode/phase0_after/fp-mode-dark.png`.

### Live backfill endpoint check
```
GET /api/market/agg-trades?symbol=BTCUSDT&interval=1m&barOpen=<current 1m open>
200 {"count":482,"complete":true,"from_ts":1797944280000,"bar_open":1797944280000}
```
### Server restart
Running process restarted at 2026-12-22 07:58 local: PID `290205`, `127.0.0.1:8060`, `.run/server.pid` refreshed (previous stale pidfile pointed at dead PID `164233`; old process from 05:15 was running pre-Phase-0 backend code).

## Files touched in Phase 0 completion
- `AGENTS.md`, `docs/SIKA_X7_NEXT_GUIDE.md` (new; saved owner rules + guide)
- `src/sika_x7_agent/clients/binance_public.py` (aggTrades whitelist)
- `src/sika_x7_agent/market_data.py` (bounded aggTrades backfill)
- `src/sika_x7_agent/api/app.py` (`/api/market/agg-trades`)
- `src/sika_x7_agent/error_safety.py` (sanitised error payloads)
- `src/sika_x7_agent/api/static/sika_x7_ui.html` (phase0-math helpers, withAlpha, partial bar/backfill, error map parity)
- `tests/test_market_backfill.py`, `tests/test_error_safety.py`, `tests/test_phase0_ui.py`
- `tests-js/phase0.test.mjs`
- `tests/baselines/capture_phase0_baseline.mjs`
- `docs/HARDENING_STATUS.md`

## Phase 1B implementation notes & evidence

- HTML shell (`api/static/sika_x7_ui.html`) is now ~600 lines of markup with:
  - one `<link rel="stylesheet" href="/assets/app.css" />`
  - one pre-paint inline theme script (hashed in CSP)
  - one `<script type="module" src="/assets/app.js"></script>` at end of body
  - zero embedded `<style>`/app `<script>` blocks.
- CSS bundle matches the original style-block cascade (normalized rule comparison: same rule order/count, 1,760 blocks) — only esbuild formatting/comment differences.
- JS modules are real strict ES modules (no `globalThis` app namespace dependency except the existing `globalThis.SikaBenCard` media bridge); `app.js` imports `chart/footprint/ta/tokens/strings/errors/chat/risk` and side-effect-imports `media.js` + `ui.js`.
- Build (no new runtime dependency; Node + esbuild dev dependency in `package.json`):
```
ESBUILD_BIN=/path/to/esbuild node scripts/build_frontend.mjs
[build] app.js 396.9 KB · app.css 188.0 KB · 4 woff2
```
  `npm install && npm run build` also works once npm is available; assets are committed at `api/static/built/` so `uv run sika-x7 serve` works without a pre-step.
- Tests:
```
uv run pytest -o addopts='' -q --disable-warnings   -> 313 passed, 276 warnings in 26.04s
node --test tests-js/*.test.mjs                     -> 8 passed, 0 failed
node --check src/frontend/js/*.js built/app.js      -> all OK
uv run ruff check <changed Python/test files>       -> All checks passed!
```
- Live HTTP/CSP/font/browser smoke (after server restart, `http://127.0.0.1:8060`):
  - `/assets/app.js` 200 (406 KB), `/assets/app.css` 200 (192 KB), 4 font WOFF2 200
  - `index.html` has exactly one inline script; CSP contains its `'sha256-…'`, `script-src-attr 'none'`, `font-src 'self'`, explicit `frame-src` + `connect-src`
  - CDP run: `document.fonts.status === "loaded"`, Inter/Playfair checks `true`, only local `/assets/fonts/*.woff2` resources requested, `window.__cspViolations === []`, console/problem list empty, app canvas/price/ben card/chat live, footprint toggle works.
  - Post-change baseline capture (`SIKA_BASELINE_OUT=/tmp/opencode/phase1b_after`): 9 viewports × dark/light, `problemCount: 0`, no horizontal overflow. Screenshots differ only by self-hosted font metrics and live market/tape values (old 0.0 captures predate Phase 0.4 calendar labels and live tape rows); no clipping/overlap regressions.

## Files touched in Phase 1B
- `package.json`, `scripts/build_frontend.mjs`, `src/frontend/` (js, styles, fonts, README)
- `src/sika_x7_agent/api/app.py` (StaticFiles `/assets`, CSP `script-src-attr 'none'`, asset paths exempt from API rate limit)
- `src/sika_x7_agent/api/static/sika_x7_ui.html` (external CSS/module JS + pre-paint theme script)
- `src/sika_x7_agent/api/static/built/` (built app.js/app.css/fonts)
- tests updated for modular source + new `tests/ui_source.py`, `tests/test_phase1b_assets.py`, `tests-js/modules.test.mjs`
- `docs/HARDENING_STATUS.md`, `.gitignore`

## Phase 1A implementation notes & evidence

- Files: `src/frontend/styles/` now contains only `tokens.css`, `base.css`, `layout.css`, `components.css`, `themes.css`, `index.css` (old 23 module files removed).
- Token canonicalization: 57 custom properties resolved per theme/scheme/comfort state; verified across all 12 `theme × scheme × comfort` combinations with zero computed-token diffs vs pre-edit baseline.
- Cascade preservation: non-token rules stay together in `components` in original order (moving higher-specificity early rules to earlier layers would let later lower-specificity rules win because layers beat specificity); `layout` holds the chat panel layout module, `base` holds foundational resets.
- Dead-code grep across `src/`, `tests/`, `tests-js/`, `scripts/` and HTML preceded removal.
- Build output: `src/sika_x7_agent/api/static/built/app.css` starts with `@layer tokens, base, layout, components, themes;`; top-level blocks are only the five `@layer` blocks (no unlayered rules).
- `!important` count: 60 pre-edit → **9** post-edit.
- Verification:
  - `uv run pytest -o addopts='' -q --disable-warnings` → 320 passed (2 UI-only tests remain in test_benjamin; 7 engine tests removed with dead evalBenjamin code)
  - `node --test tests-js/*.test.mjs` → 8 passed
  - `gitleaks detect --source . --config .gitleaks.toml` → no leaks
  - built CSS: `@layer` header ✅; dead selector regex = 0 matches; JS dead-symbol grep = 0 matches in source & built bundle
  - CSP: pre-paint script SHA-256 hash matches header; browser smoke zero console/CSP errors (see final PR evidence)
  - visual: computed styles (65 selectors × dark/light + all 12 token states) zero diffs vs baseline; fresh screenshots after refactor captured for comparison (live market/tape values differ as expected; layout/metrics verified)

## Phase 2 implementation notes & evidence

- Files: `src/frontend/styles/layout.css` (grid shell, workspace columns, unified dock, mobile bottom sheet, chat pane), `src/frontend/styles/components.css` (compressed deck, card container queries, media/video/music panes, 48px toolbar; old deck/drawer/chat/media blocks removed), `src/frontend/js/app.js` (dock state/tabs/resize/snap/persistence, chart-type switch controls, Latest pill, footprint history/range), `src/frontend/js/media.js` (same-node iframe playback, Now playing strip, thumbnails/durations queue), `src/sika_x7_agent/api/static/sika_x7_ui.html` (dock markup + panes, permanent `#benBar`, Latest pill, switch), built assets, tests/docs.
- Build: `ESBUILD_BIN=… node scripts/build_frontend.mjs` → `app.js 399.7 KB · app.css 173.8 KB · 4 woff2`; built `app.css` starts with `@layer tokens, base, layout, components, themes;` and has no unlayered top-level rules.
- Tests:
  - `uv run pytest -o addopts='' -q --disable-warnings` → **323 passed**
  - `node --test tests-js/*.test.mjs` → **8 passed**
  - `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → **no leaks found**
  - `uv run bandit -r src -ll -q` → exit 0
  - `node --check` all frontend JS modules + built `app.js` → OK
  - `tests/test_phase2_layout.py` covers dock markup/IDs/tab order, grid rows/columns, container queries, removed push/overlay rules, 48px toolbar, media-pane contracts, Latest pill/history/range logic
- Browser verification (`/tmp/opencode/phase2/final`, CDP at 1366×768 / 1440×900 / 1920×1080 / 844×390 / 360×740, dark + light, desktop dock closed and open on Copilot, Videos and Music):
  - **36 states**, 0 horizontal overflow, 0 dock/chart overlap, 0 clipped controls, 0 console errors, 0 CSP violations
  - chart height: **525px = 68%** at 1366×768, **657px = 73%** at 1440×900, **837px = 78%** at 1920×1080 (all ≥65%)
  - deck height: **125px** at every desktop state; toolbar `.dock-wrap`: **48px** everywhere
  - iframe preservation check: `#benVidFrame` / `#benMusFrame` remained the same connected nodes inside the dock across Videos → Music → Copilot → closed → reopened; `iframesInDeck=false`
  - synthetic video/music player check: full-width 16:9 frames (362×204 at 1366), title/channel, Up-next scroll, queue thumbnails durations, Now playing strip title
  - PQC: `#benPqcBtn` opens `#benPqcSheet` in-viewport (`330×398`)
  - resize: dock width 382px → 472px persisted as `sikax7_v1.dockW`; clamp 320–560px
  - mobile bottom sheet: peek/half/full fit inside workspace with chart remaining visible (no overflow/overlap)
- Screenshots: `/tmp/opencode/phase2/final/*.png` (not committed); pre-edit baseline at `/tmp/opencode/phase2/baseline/`.

## Phase 3 implementation notes & evidence

- Files: `src/frontend/styles/tokens.css`, `themes.css`, `components.css`, `layout.css`; `src/frontend/js/tokens.js`, `app.js`, `media.js`, `ta.js`; `src/sika_x7_agent/api/static/sika_x7_ui.html`; `src/sika_x7_agent/video_pulse_tool.py`, `api/app.py`, `error_safety.py`; built assets; tests/docs.
- Build: `ESBUILD_BIN=… node scripts/build_frontend.mjs` → `app.js 409.1 KB · app.css 184.3 KB · 4 woff2`; built `app.css` still starts with `@layer tokens, base, layout, components, themes;`.
- Tests:
  - `uv run pytest -o addopts='' -q --disable-warnings` → **323 passed**
  - `node --test tests-js/*.test.mjs` → **11 passed** (adds WCAG pair checks for all three schemes on `#0b0b0b`, colour-literal scan and vendor/env string hygiene across HTML/JS/built bundle)
  - `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → **no leaks**
  - `bandit -r src -ll -q` → exit 0
  - `node --check` all frontend modules + built `app.js` → OK
- Browser matrix (`/tmp/opencode/phase3/final`, CDP): 5 viewports × dark/warm/light, dock closed + Copilot/Videos/Music (**50 states**) plus scheme spot-checks `tv`/`bn`/`bo`, Flag + PQC sheet, EMA 60/200 on:
  - 0 console errors, 0 CSP violations, 0 horizontal overflow, 0 dock/chart overlap; chart ≥65% at 1366×768+ (68–78%)
  - dark tokens verified: `--well #0b0b0b`, `--bg #121212`, `--raised-bg #191919`, `--key-bg #212121`, `--overlay-bg #282828`, `--line rgba(255,255,255,.07)`
  - card backgrounds are flat `rgb(25,25,25)` in dark with `background-image: none` (washes removed); selected SMC label `rgb(237,237,237)`
  - scheme up/down/text values verified for tv/bn/bo; Bull OB / Bear OB / FVG labels follow scheme
  - chat bubble computed: assistant `rgb(11,11,11)` + `rgba(255,255,255,.07)` + no shadow; user accent-tinted `--key-bg` + no shadow, prescribed radii
  - PQC sheet opens in-viewport (330×398); Flag shader reports `webgl`; EMA saved values migrated to `#f0b54a` / `#e48ad0` / `#cfd3da`; `SikaAudioBus` present
- Screenshots: `/tmp/opencode/phase3/baseline/` (before) and `/tmp/opencode/phase3/final/` (after; not committed).

## Phase 4–5 implementation notes & evidence

- Files: `src/frontend/js/app.js`, `icons.js`, `media.js`, `risk.js`, `strings.js`, `ta.js`, `tokens.js`; `src/frontend/styles/components.css`, `layout.css`, `themes.css`; `src/sika_x7_agent/api/static/sika_x7_ui.html`; `src/sika_x7_agent/api/app.py`, `video_pulse_tool.py`, `tests/test_video_pulse.py`; `tests-js/phase4.test.mjs`; built `api/static/built/app.js` + `app.css`; docs.
- Build (`ESBUILD_BIN=/usr/lib/code-oss/resources/app/extensions/node_modules/esbuild/bin/esbuild node scripts/build_frontend.mjs`): `app.js 434.1 KB · app.css 198.2 KB · 4 woff2`; built CSS keeps `@layer tokens, base, layout, components, themes;`.
- Tests:
  - `uv run pytest -o addopts='' -q --disable-warnings` → **325 passed**
  - `node --test tests-js/*.test.mjs` → **16 passed** (adds `phase4.test.mjs` contracts for pan math, labels/Intl, mobile/Copilot layout, a11y/state/palette rules, phase 5 contrast/copy)
  - `node --check src/frontend/js/*.js src/sika_x7_agent/api/static/built/app.js` → OK
  - `uv run ruff check src/sika_x7_agent/api/app.py src/sika_x7_agent/video_pulse_tool.py tests/test_video_pulse.py` → All checks passed
  - `uv run bandit -r src -ll -q` → exit 0
  - `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → no leaks found
- Headless Chromium CDP verification (`/tmp/opencode/phase4-5/verify.mjs`, JSON `/tmp/opencode/phase4-5/verify3.json`; screenshots `verify-*.png`):
  - 1366×768 dark/light, 390×844 dark/light, 360×740 dark, 844×390 dark, 1920×1080 dark: 0 console errors, 0 CSP violations, 0 horizontal overflow, 0 visible `[hidden]` elements
  - Chart height ratios: 1366×768 67%, 1920×1080 78%, phone 57–59%, 844×390 92%; toolbar 48px; desktop dock open overlap false
  - Mobile Copilot: sheet fills viewport (`692px` at 390×844), messages flex to `421px`, form bottom `10px` inside sheet, input/send hit tests true, header/sheet no overflow, note toggles via `#sikaInfoBtn`, media tab `#benBar` 56px
  - Offline event toggles banner + `is-offline`; `?` opens shortcuts dialog with focus on close; Escape closes; status/aria hooks present
  - `prefers-contrast: more` computed: light `--mut #283056` = `--fg`, dark `--mut #c6c6c6` = `--fg`, buttons get 1px borders
  - Footprint screenshots `/tmp/opencode/phase4-5/fp-1366.png`, `fp-390.png` show `Liq (BTC)` label; live OI renders `115.70K BTC`; mobile pulse card shows updated units.

## Video/Music search recovery & LLM query planner (2026-12-23)

- **Crash fix:** `media.js` now imports `mapErrorCode` + `errTextFromBody` from `errors.js`; `ta.js` imports `errTextFromBody`; added zero-dependency `scripts/check_frontend_globals.mjs` (`npm run check:globals`) + `tests-js/imports.test.mjs` so missing sibling imports fail `node --test` (verified it catches a synthetic missing `mapErrorCode`).
- **Chat/voice → media dock bridge:** `media.js` `setMode` opens the Right dock for Videos/Music (re-entrancy guarded, iframes never reparented); `/api/voice/chat` now includes `videos`/`music` payloads; orchestrator sanitizes media payloads before returning chat/voice results. Both web chat and voice routes keep `benMediaFromChat(j)` → `SikaBenCard.attachChatPayload(j)` wiring.
- **LLM query planner:** `video_pulse_tool.plan_search_query(user_query, mode, active_coin)` with strict JSON, `temperature=0.1`, `max_tokens=180`, `timeout=4.5s`, reasoning disabled, 1h cache, and deterministic keyword fallback. Expands tickers (`BTC → Bitcoin BTC`), ignores unrelated `active_coin` topics, maps latest/trending/breaking → `order="date"` + `publishedAfter`, enforces `videoCategoryId="10"` for music, appends natural music query terms (`Ghana gospel worship songs mix`), sanitizes/normalizes planner output.
- **Clean web fallback:** strict 11-char YouTube ID validation for `youtube.com/watch?v=` and `youtu.be/` only; embeddability/channel via cached no-key oEmbed (4s timeout, parallelized); music excludes conference/symposium/sermon/lecture/webinar/keynote/interview/panel/summit/congress etc unless explicitly asked; provider keys/names stripped/renamed at API boundary (`tavily → web`, `tavily_configured → web_configured`, nested strings cleaned) and stale cached DB rows purged; independent failure handling keeps brief and videos decoupled.
- **Deck width polish:** desktop `.panel-deck.no-pulse` / `:has()` switches to `minmax(0,1fr) + minmax(240px, clamp(320px, 28vw, 440px))`; `#benBar` capped at `clamp(320px, 28vw, 440px)`, `#smcBar` gets `flex:1 1 auto`. Live 1366×768 check: smc 940×120, ben 382×120, all pills unclipped (`SWING ▼`, `INT ▲`, `PREM 64%`, `OB 14 · FVG 8`).
- **Tests:** `uv run pytest -o addopts='' -q --disable-warnings` → **335 passed**; `node --test tests-js/*.test.mjs` → **18 passed**; `uv run ruff check ...` passed; `uv run bandit -r src -ll -q` exit 0; `gitleaks ...` no leaks; frontend rebuilt (`app.js 434.4 KB · app.css 198.7 KB`).
- **Live checks on 127.0.0.1:8060 (after restart, key redacted):**
  - `/api/video/status` 200, payload has no `tavily/openrouter/deepseek/gemini/groq/key=`; `yt_configured=true`, `web_configured=true`.
  - YouTube Data API v3 `search.list` direct check: **403 PERMISSION_DENIED / reason=forbidden** ("Permission denied on the service") — external Cloud Console/API key restriction or YouTube Data API not enabled for the key; OpenRouter planner direct check **200**.
  - Video search 1 `"gimme the latest trending news about AI break through in Math"` → 200, `src=web`, `q=latest AI breakthrough mathematics news` (LLM-planned), 8 clean oEmbed-verified videos with real channels, structured Sika brief, zero provider/env strings.
  - Video search 2 `"latest video news about btc"` (Sika brief ON) → 200, `src=web`, `q=Bitcoin BTC latest news` (LLM-planned), 8 clean videos + brief, zero provider/env strings.
  - Music search `"Ghana gospel worship"` → 200, `query=Ghana gospel worship songs mix`, 8 `tag=MUSIC` web results with real channels, no conference/sermon/interview junk, zero provider/env strings.
  - Live chat `/api/chat`: `"play some lofi music"` → 200 with `music` payload (8 tracks, dock bridge opens Music); `"find BTC news videos"` → 200 with `videos` payload (3 clips, dock bridge opens Videos); media fields clean.
  - Live UI CDP: Videos search renders 8 cards + brief, Music opens/plays queue, chat bridge `attachChatPayload` opens `videos` tab with 3 cards; 0 JS/CSP errors; 0 horizontal overflow; deck screenshot at `/tmp/opencode/phase4-5/live-deck-no-pulse.png`; video/music screenshots `live-videos-ai.png`, `live-music-gospel.png`.
- **Blocking external issue reported:** YouTube Data API returns 403 PERMISSION_DENIED on the configured key; searches continue correctly through the verified web fallback. Owner should check Google Cloud Console: enable YouTube Data API v3 for the project and key restrictions (or rotate/allow the server IP/referrer), and confirm billing/credit status.

## Android hotfix + Phase 4–5 follow-up (2026-12-23)

- **Git base note:** at branch creation `origin/main` was `5a75ef5` (Phase 3 merge #7) and GitHub PR #8 was still **OPEN**, not merged. To avoid redoing PR #8's planner/brief backend work, this branch is based on PR #8 head `ac1e022` (which contains the prior Phase 4–5 commit `2ba3489`). Merge #8 first, then this branch should be rebased/reviewed against the updated `main`.
- **Back button:** added `#benMusBack` (`← Back`) to the music player with the same behavior/visual placement as `#benVidBack`; it stops playback, hides the player and returns to the station/queue view. Verified at 44px touch target.
- **Mobile deck ergonomics:** portrait/tablet `<=999px` now collapses the deck to a **56px** flag/now-playing bar. `Pulse`/`SMC`/full `Flag` cards are out of the vertical chart stack; `PULSE`/`SMC` toolbar buttons open a scrollable bottom sheet (`html.deck-sheet-open`), and tapping the collapsed flag bar opens the full Flag card sheet. Removed the old `max-height: 500px` chart cap so portrait charts fill available height. Desktop `>=1000px` keeps the 3-card row; the deck is fixed at 125px (116px for 1000–1099px so the 1024×768 chart stays >=65%).
- **Android pan/perf:** confirmed negative pan math for both Candles and Footprint, inertial fling with cancellation/edge clamping and one `Latest` pill; cached canvas rect and layout geometry so pointer moves perform **zero JS forced layout reads**; skipped legend DOM updates while interacting; removed price-flash forced reflow (3 Hz class flash); decoupled canvas paints from DOM telemetry while dragging/pinching/scrolling; 250ms telemetry throttle; Book/Tape rows only built for the active dock tab; incremental last footprint bar; `emaVersion` cache key; adaptive DPR; no shadow blur on phones/during pan; broad small-screen `backdrop-filter: none`.
- **Copilot phone:** full 82dvh snap, 44px single-line header (`BRODAMAN` no wrap), collapsible `(i)` note, flex-filling message area, bottom-pinned form; simulated 300px keyboard inset keeps input/send above the keyboard line. Context label now renders `Risk Intel · High fragility` (no jammed enum).
- **Collision fixes:** partial pill `● Order flow since HH:MM` with HUD plate; separate vertical `Order flow from HH:MM` divider label; ±14px live-price tick exclusion; `.fl-ctrl` positioned above sub-panes; `#benPqcBtn` moved left/top away from `btc_lord`'s head; PQC sheet becomes a phone bottom sheet (inline desktop position cleared on mobile).
- **Accessibility/state polish:** `#sym`/inputs/tf badge touch targets padded to >=44px under coarse pointer (fine >=24px); no visible font under 11px; all 5 panel-state kinds have styling (`panel-state[data-kind=stale/empty/error/offline/loading]`); PQC has loading/empty/error/offline data states; chart/Copilot/music/risk/offline hooks added; icon set extended (`copy`, `fit`) and remaining chrome emoji/Unicode removed where JS icons apply.
- **CI guard:** `.github/workflows/security.yml` now installs Node 24, runs `node scripts/check_frontend_globals.mjs` and `node --test tests-js/*.test.mjs` in `test-and-scan`, so missing module imports and the new contract tests run in CI.
- **CodeQL fix:** `scripts/check_frontend_globals.mjs` now escapes every regex metacharacter (including backslash) via `escapeRegExp` when building the usage pattern; `tests-js/globals.test.mjs` covers missing vs imported exports plus `$`/metacharacter escaping.
- **Android install docs:** added `docs/TERMUX_INSTALL.md` (Termux + `proot-distro` Ubuntu, Python 3.12 via `uv`, `~/.sika-x7/api_key`, `.env` from the working directory) and linked it from the README Quick Start. The guide records real CLI behavior: non-loopback binds are refused without `--allow-public` plus `SIKA_TLS_TERMINATED=1`/`--insecure-public`, generated keys rotate on every restart unless `SIKA_API_KEY` is set, and the runbook uses `SIKA_SEARXNG_URL` (with `SEARXNG_URL` accepted).

### Evidence

- Baselines (before this batch): `/tmp/opencode/phase45_new/baseline/` — 14 PNGs (7 viewports × dark/light), `metrics.json` problemCount 0.
- Final browser matrix: `/tmp/opencode/phase45_new/final/matrix-*.png` + `matrix.json` — **21 states** (7 viewports × dark/warm/light), 0 problems; dark `--well #0b0b0b` / `--bg #121212`, warm `#12100e` / `#191715`, light `#e6e9f1` / `#eff1f6`; zero horizontal overflow; zero visible fonts <11px; zero coarse targets <44px; no clipped SMC pills; no PQC/bot overlap.
  - chart ratios: 360×740 **58%**, 390×844 **63%**, 844×390 **92% (360px)**, 768×1024 **76%**, 1024×768 **65–66%**, 1366×768 **68%**, 1920×1080 **78%**.
- Performance (`/tmp/opencode/phase45_new/perf_final.out`, fresh Chromium, 390×844 touch + 4× CPU throttle + 150 synthetic aggTrades/s + 2.5s pan): 181 frames, avg **18.23ms**, p50 **16.7ms**, p95 **33.3ms**, p99 **33.4ms**, max **33.4ms**, **54.9fps**, 0 frames >50ms, **forcedLayoutReads 0**; browser internal layout count 36, layout duration 0.044s.
- Copilot/phone check (`/tmp/opencode/phase45_new/final_interactions.out`, screenshots `interaction-360-copilot.png`, `interaction-360-flag-sheet.png`, `interaction-360-music-back.png`, `interaction-360-pqc-sheet.png`): Copilot snap `full`, 44px header without wrap, form/input/send inside sheet/toolbar with simulated keyboard inset; music back stops player; PQC bottom sheet `310–682px`; shortcuts dialog opens with focus on close; 0 JS/CSP errors.
- Commands:
  - `uv run pytest -o addopts='' -q --disable-warnings` → **336 passed**
  - `node --test tests-js/*.test.mjs` → **18 passed**
  - `node scripts/check_frontend_globals.mjs` → frontend globals/imports OK
  - `node --check src/frontend/js/*.js src/sika_x7_agent/api/static/built/app.js` → OK
  - `uv run ruff check ...` → All checks passed
  - `uv run bandit -r src -ll -q` → exit 0
  - `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → no leaks
  - Build: `app.js 440.5 KB · app.css 205.6 KB · 4 woff2`; CSP hash stays valid (single pre-paint inline script unchanged).
- Known external issue inherited from PR #8: YouTube Data API `search.list` still returns **403 PERMISSION_DENIED** for the configured key; verified web fallback remains healthy. No planner/brief backend changes were made in this batch.

## Phase 6–7 release prep (2026-12-23)

- **Git base note (carried forward):** `origin/main` was still `5a75ef5` and GitHub PRs **#8 and #9 remained OPEN** at the time this branch was prepared, so `chore/phase-6-7-release-prep` is stacked on PR #9 head `c8fe2d3` (which itself contains #8). Merge #8 → #9 → this PR in order; if `main` has moved, rebase before merging. This branch does not revert anything from #8/#9.
- **Observability backend:** `RequestIDMiddleware` (outermost) reuses a sane inbound `X-Request-ID` or generates UUIDv4, echoes it on every response, and tags uvicorn/sanitized logs with `[rid=...]` (contextvar + filters in `error_safety.py`). Added `GET /healthz` → `{"status":"ok"}` and `GET /readyz` → booleans only (`market_data`, `ledger`, `pqc`; `503` when degraded — never paths, key ids, or secret values); legacy `/health` kept. Global `Exception` handler returns generic `{code, message}` `ERROR` with the request id — no `str(exception)` anywhere.
- **Secret hygiene:** `_CREDENTIAL_URL_RE` redacts `scheme://user:pass@host` URLs and `_UNSAFE_DETAIL_RE` now rejects any `scheme://` in `detail`/`message`; `PqcService.available` exposed for `/readyz`.
- **Upstream resilience:** new `http_resilience.py` `retrying_adapter` (GET-only, total=3, exponential backoff) mounted on `video_pulse_tool._get_session()` and `news_catalyst_tool.SESSION`; `BinancePublicClient` bounded retries (2 attempts, backoff, `Retry-After` clamped ≤2s, 429/5xx aware) for public GETs only — **trade POSTs stay single-shot by design**; `Judge.voice_script` timeout 30s, `judge`/`judge_detailed` 60s.
- **Contract tests:** `tests/test_openapi_contract.py` asserts every frontend `/api/*` path exists in the OpenAPI schema, key response fields, and `{code,message}` error shape without exception/secret leakage; `tests/test_observability.py` covers healthz/readyz/request-id; `tests/test_upstream_resilience.py` covers retry/backoff/timeout behavior.
- **CI:** `browser-smoke` job in `.github/workflows/security.yml` — `uv sync --frozen`, `playwright install --with-deps chromium`, axe-core **4.10.2** fetched from jsDelivr and SHA256-pinned (`b511cd9dec01c76f4b2ad1723b66b6db37d4c2eb4ed199076e1829d9ee7b75e3`), then `SIKA_BROWSER_TESTS=1 AXE_PATH=… uv run pytest -q tests/test_browser_matrix.py` (core matrix 360×740 / 844×390 / 1366×768 / 1920×1080 × dark/light, chart-height thresholds, 0 JS/CSP errors, 0 `/api/` failures, axe critical+serious = 0, throttled mobile CWV snapshot). Smoke server uses `build_service(rate_limit=10_000)` + a deterministic `BrowserClient` so tests never hit 429/502/422.
- **Light-theme AA fixes (axe):** `--up #047857`, `--dn #b91c1c`, `--fp-cyan #155e75` in `themes.css` (≥4.5:1 on `#eff1f6`); dark/Warm untouched.
- **Phase 7 OSS files:** `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/{bug_report,feature_request}.yml` + `config.yml`, `CHANGELOG.md` (Keep a Changelog; `1.5.0` section + Unreleased), `.editorconfig` (UTF-8/LF, 2-space JS/CSS/HTML, 4-space Python), `docs/TERMUX_INSTALL.md` (renamed from `ANDROID_TERMUX_INSTALL.md`, references updated).
- **README:** `release-v1.5.0` badge, Health row (`/healthz`, `/readyz`), Phase 4–5 and 6–7 roadmap `[x]`, `CHANGELOG.md` link, and a lockfile note — **`package-lock.json` is intentionally absent** (owner environment has Node but no npm; do not hand-write it — run `npm install --package-lock-only` when npm exists).
- **New dev dependencies (approved option):** `playwright` + `pytest-playwright` added via `uv add --dev` (uv.lock updated cleanly). No npm dependencies added.
- **Screenshots:** replaced `docs/screenshots/{candles-dark,footprint-dark,risk-copilot}.png` with fresh 1440×900 captures — runtime-asserted `--well #0b0b0b` before and after capture, live snapshot stats, no toast, no API keys/balances/local paths (verified visually + by pixel probe: chart well `(11–17,11–17,11–17)`, dock panel `(25,25,25)` open in risk-copilot).

### Evidence

- **9-viewport × 3-theme matrix** (`/tmp/opencode/phase67/matrix9.mjs`, shots in `/tmp/opencode/phase67/final/`): **27 states, 0 problems** — 360×740, 390×844, 844×390, 768×1024, 1024×768, 1366×768, 1440×900, 1920×1080, 2560×1440 × dark/warm/light; 0 horizontal overflow, 0 fonts <11px, 0 coarse targets <44px, no clipped SMC pills, no PQC/bot overlap, 0 CSP violations; dark `--well #0b0b0b` / warm `#12100e` / light `#e6e9f1`; chart ratios 58% (360) → 83% (2560); `#benMusBack` present everywhere.
- **Scheme + dock spot-check** (`/tmp/opencode/phase67/spotcheck.mjs`, shots `spot-*.png`): `tv` → `bn` → `bo` cycle verified via `data-scheme` + `#bCol` label (`TV` / `Binance` / `Colors: Blue/Orange`), Right Dock `openTab('copilot')`/`openTab('videos')`/`close()` — 0 overflow, 0 CSP/JS errors.
- **Browser pytest:** `SIKA_BROWSER_TESTS=1 AXE_PATH=/tmp/opencode/axe.min.js uv run pytest -o addopts='' -q tests/test_browser_matrix.py` → **10 passed** (8 matrix + axe + CWV). CWV under 4× CPU + 150ms latency: LCP **3208ms**, CLS **0.079**, maxEvent **144ms**. axe 4.10.2: **0 critical/serious** violations in light 1366×768 (after the AA color fixes).
- **Commands:**
  - `uv run pytest -o addopts='' -q` → **359 passed, 10 skipped**
  - `node --test tests-js/*.test.mjs` → **22 passed**
  - `node scripts/check_frontend_globals.mjs` → frontend globals/imports OK
  - `uv run ruff check tests/test_browser_matrix.py` → All checks passed (repo-wide: 69 pre-existing errors in files untouched by this branch — `ta_booking_plugin` 34, `news_catalyst_tool` 26, `third_eye` 4, `telegram_bot` 3, `risk_intel` 2 — verified identical on HEAD)
  - `uv run bandit -r src -ll -q` → exit 0
  - `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → no leaks
  - Build: `app.js 440.5 KB · app.css 205.6 KB · 4 woff2`; CSP inline-script SHA-256 `'sha256-M2yRxA9WNqEGF26qVyftsgBt2y3x8VM8QuzOMw91FAo='` matches the served `Content-Security-Policy` header.
  - Live server (restart, `SIKA_RATE_LIMIT_PER_MIN=10000` for capture runs only): `/healthz` 200 `{"status":"ok"}`, `/readyz` `{"status":"ready","checks":{"market_data":true,"ledger":true,"pqc":false}}`, inbound `X-Request-ID: inbound-rid-123456` echoed, `[rid=…]` in access logs, 401 body `{"detail":"bad key","code":"bad key","message":"Invalid API key."}` (no exception text).
- Known external issues unchanged: YouTube Data API key still 403 PERMISSION_DENIED (web fallback healthy); no `package-lock.json` (no npm locally).

## v1.5.1 mobile UX polish (2026-12-23)

Branch `fix/v1.5.1-mobile-fab-focus-fp` (from `main` @ `57dd0a3`, tag `v1.5.0`).

- **FAB (`#sikaChatFab`):** restyled to a 46×46 circular btc_lord avatar (`--raised-bg` ring,
  `1px --line-hi` border, `.sika-fab-dot` live dot, text pill hidden); the old `display:none`
  rules in `components.css` ≤680 and `layout.css` ≤760 were removed. New Pointer Events module in
  `app.js` (`initFab`): `setPointerCapture` drag with a 6px tap-vs-reposition guard (drag suppresses
  the click via `suppressClick`), clamped between the topbar bottom +8 and the dock-wrap top −8,
  right-edge placement reserves the live price-axis band (`axisReserve` derives from `#cv` rect per
  tier), edge snap left/right on release with `{fabEdge, fabYPct}` persisted in `sikax7_v1`
  (normalized at boot, re-placed on resize), 4s idle `.dim` → wake on pointer/key activity, and
  `html.dock-open[data-dock-tab="copilot"] .sika-fab { display:none }` while Copilot is open.
  Base CSS defaults (`right:104px` / ≤680 `right:74px`) keep the axis clear before JS boots.
- **Focus mode (≤680px, `html.hide-panels`):** ONE 44px ticker strip — `.sym-box` (LED + symbol),
  TF badge, price/%, and only `#bPanels` (⛶ restore) in the chrome; brand, `.stats-inline`, spacer,
  `#bTz`, Dock/Deck/Movers/API-key/Setup buttons and the risk bar are hidden. Normal mode keeps a
  compact 3-row header (32–34px visual buttons) with invisible `::after { inset:-7px }` hit
  expanders on the coarse-pointer compact group (32px visual + 14px = ≥44px hit), and
  `.fl-ctrl button` stays a crisp 30px circle with its own expander.
- **Footprint Studio (≤680px):** `#smcBar #fpModeRow` gets `flex-wrap: wrap` (out-specifying the
  container-query `#smcBar .ind-row { flex-wrap: nowrap }`) — row 1 is 4 equal
  `Bid×Ask|BA+Hist|Delta|Volume` buttons (`nowrap`, zero text clipping), row 2 is
  `Auto|−|A-step|+` (`.step-cluster { order:9; flex:1 1 100% }`). FP layer toggles render into
  `#cLayers`; with `[data-fplayer]` present it becomes a 3-column grid (9 toggles = 3 full rows)
  and the ratio/VA pill spans `1 / -1` full width (`width:100%` beats the inline
  `margin-left:auto`, `max-width:none` beats `#smcBar .smc-pill` 42vw cap).
- **Single-sheet rule:** `setDockTab()` closes the Deck sheet (`setDeckSheet(false)`) and
  `setDeckSheet(true)` closes the Unified Dock (`closeDock()` when `DOCK_OPEN`) — the two sheets
  can never stack.
- **Collisions:** deck-sheet brand stack forced to `left:12px; bottom:8px; transform:none;
  max-width:min(54%,170px)` (bottom-left, clear of the hard-right mascot
  `right:8px; bottom:-2px; height:calc(var(--bot-s,.92)*78%)` and the top-right static
  `#benPqcBtn` chrome), `html.deck-sheet-open .deck-mobile-tabs` padding-right 44→58px (deck `×`
  clear of the Media tab), latest-pill ≤680 → `bottom:58px; right:68px` (clear of the `#lg` VOL
  legend and left of the price axis).

### Evidence

- **New gate `tests/test_v151_mobile_polish.py`** (opt-in `SIKA_BROWSER_TESTS=1`, imports
  `_context`/`browser`/`live_server` fixtures from the Phase 7 matrix): 11 tests × 360×740 &
  390×844 × dark/light — focus strip ≤48px with brand/TZ/Dock/API-key/Setup hidden and
  `#cv` ratio ≥0.78; FAB 46×46 axis/toolbar/header-clear with 8px live dot, idle dim + wake,
  coarse 30px `.fl-ctrl` + `::after` expander; drag ≥6px → edge snap + `sikax7_v1` persistence
  across reload (re-injected after the matrix fixture's per-navigation init-script seed) + tap →
  Dock copilot full-snap with send form visible and FAB hidden; `#fpModeRow` 4-on-a-row + cluster
  row 2 with `scrollWidth ≤ clientWidth` (expanders neutralised during measurement), `#cLayers`
  `display:grid` 3×3 + full-width pill; single-sheet transitions (pulse→book, book→pulse);
  flag-card pairwise non-overlap (PQ-APP/sika_x7/mascot), placements, deck `×` vs Media tab,
  Latest vs `#lg`; static guards (no `.sika-fab` `display:none` outside Copilot-open, expander +
  focus-strip + fp-row rules present in the built bundle). **All 11 pass** (dark + light).
- **Exact focus-mode chart ratio** (state-asserted captures): **78.92%** of viewport at 360×740
  (topbar **44px**), **81.52%** at 390×844 (topbar **44px**) — identical in dark and light.
- **Screenshots** (16, capture-time DOM-state asserted + PIL pixel-verified):
  `/tmp/opencode/v151b/{normal,focus,fp-rows,flag}-{360x740,390x844}-{dark,light}.png`.
- **Commands:**
  - `uv run pytest -o addopts='' -q --disable-warnings` → **359 passed, 21 skipped** (11 new
    browser-gate tests skip without `SIKA_BROWSER_TESTS=1`)
  - `SIKA_BROWSER_TESTS=1 uv run pytest -o addopts='' -q tests/test_browser_matrix.py tests/test_v151_mobile_polish.py` → **20 passed, 1 skipped** (axe needs `AXE_PATH`)
  - `node --test` → **22 passed**; `node scripts/check_frontend_globals.mjs` → OK
  - `uv run ruff check tests/test_v151_mobile_polish.py` → All checks passed (repo-wide 71
    pre-existing errors only in untouched files: `ta_booking_plugin` 34, `news_catalyst_tool` 26,
    `third_eye` 4, `telegram_bot` 3, `risk_intel` 2, `sika_speech_worker` 2)
  - `uv run bandit -r src -ll -q` → exit 0; `gitleaks detect --source . --config .gitleaks.toml --no-banner --redact` → no leaks
  - Build: `ESBUILD_BIN=… node scripts/build_frontend.mjs` → `app.js 444.9 KB · app.css 209.9 KB · 4 woff2`;
    built CSS starts with `@layer tokens, base, layout, components, themes;` (Phase 1A layer tests
    green); pre-paint inline script untouched by this branch (`sika_x7_ui.html` diff = the FAB dot
    span only) so the CSP `sha256` header is unchanged.
- Known follow-ups logged in `CHANGELOG [Unreleased]`: mobile LCP 3208→<2500ms and the 71
  pre-existing ruff errors (both out of scope for this pass). Owner note for review: a true
  2-row normal-mode header at 360px would require hiding `.brand` or icon-only top-acts — rejected
  here per the identity rule; the measurable 1×44px gate is the focus-mode strip.

## Deploy packaging — Dockerfile, railway.toml, .dockerignore (2026-12-23)

Branch `chore/docker-railway-deploy` (from `main` @ `57dd0a3`). No Python/JS runtime code changed;
adds `Dockerfile`, `.dockerignore`, `railway.toml`, `docs/DEPLOY.md` and the CHANGELOG entry.

- **Dockerfile:** `python:3.12-slim` (matches `requires-python >=3.12`) + pinned
  `ghcr.io/astral-sh/uv:0.13.9`; dependency layer `uv sync --frozen --no-dev --no-install-project`
  then source layer with static-asset guards (`sika_x7_ui.html`, `built/app.js`, `built/app.css`)
  and `uv sync --frozen --no-dev --no-editable` — no Playwright/pytest/ruff/bandit in the image;
  package data carries `api/static/**`. Bytecode compilation was dropped after measuring
  ~97 MB of `__pycache__` in the 440 MB venv; remaining big pieces are `imageio-ffmpeg` 165 MB
  (bundled ffmpeg), pandas 82 MB, numpy 66 MB. Runtime stage: non-root `app` uid 10001, `/data`
  owned by app, all state paths defaulted into `/data` and env-overridable, Docker `HEALTHCHECK`
  via python-urllib against `/healthz`.
- **CLI flags verified with `sika-x7 serve --help`:** `serve` accepts `--host`, `--port`,
  `--allow-public`, `--insecure-public`. Non-loopback bind requires `--allow-public` (verified:
  `sika-x7: error: refusing non-loopback bind without --allow-public`); plaintext non-loopback
  additionally requires `SIKA_TLS_TERMINATED=1` (or `--insecure-public`). Image CMD:
  `sh -c "exec sika-x7 serve --host 0.0.0.0 --port ${PORT:-8060} --allow-public"` with
  `SIKA_TLS_TERMINATED=1` in ENV (Railway/Render terminate TLS at the edge).
- **Deployment gotchas documented in `docs/DEPLOY.md`:** `TrustedHostMiddleware` defaults to
  loopback hosts only — set `SIKA_API_KEY` and
  `SIKA_ALLOWED_HOSTS=<app-domain>,healthcheck.railway.app,127.0.0.1,localhost` or public
  traffic and health probes get 400 (Railway's healthcheck sends `Host:
  healthcheck.railway.app`; omitting it makes Railway roll the deploy back). Railway volumes
  mount `root:root`, so set `RAILWAY_RUN_UID=0` when mounting `/data` — otherwise the non-root
  `app` user (uid 10001) hits `PermissionError` on SQLite DBs and the PQC keyring. Railway
  volume mounts at `/data`; Render Free has no persistent disks (paid disk + blueprint snippet
  documented). The 440 MB venv is disk footprint, not RAM.
- **`.dockerignore`:** excludes `.env*`, `.git`, `tests/`, `docs/`, `scripts/`, `data/`, `.run/`,
  `sika_speech/`, DBs, PQC keys, caches; verified all 88 required tracked build inputs
  (`pyproject.toml`, `uv.lock`, `README.md`, `src/**`) survive the ignore list.

### Evidence

- **Simulated builder stage** in `/tmp/opencode/imgsim` (no usable Docker daemon here:
  `docker ps` → permission denied on `/var/run/docker.sock`):
  `UV_PROJECT_ENVIRONMENT=… uv sync --frozen --no-dev --no-install-project` then `--no-editable`
  → installed package includes `sika_x7_agent/api/static/sika_x7_ui.html`,
  `api/static/built/app.js`, `app.css`, `fonts/`; venv 440 MB with bytecode compile before drop.
- **Boot smoke** with the Dockerfile env + fresh data dir on port 8099 using the exact CMD:
  `/healthz` → `{"status":"ok"}`, `/` → HTTP 200, HEALTHCHECK python one-liner exit 0;
  `sika_x7.db`, `catalyst_cache.sqlite`, `ta_bookings.db`, `video_pulse.db` (+ `-wal`/`-shm`)
  created inside the data dir; cwd stayed empty (0 files).
- **`railway.toml`** parses (tomllib): `builder=DOCKERFILE`, `dockerfilePath=Dockerfile`,
  `healthcheckPath=/healthz`, `healthcheckTimeout=30`, `ON_FAILURE`, max 3 retries.
- `uv run pytest -o addopts='' -q --disable-warnings` → **359 passed, 10 skipped**
- `node --test` → 22 passed; `node scripts/check_frontend_globals.mjs` → OK
- `uv run ruff check .` → 71 pre-existing errors in untouched files (no Python changed);
  `uv run bandit -r src -ll -q` → exit 0;
  `gitleaks detect --source . --config .gitleaks.toml` → no leaks.
- Not run: `docker build` / `docker run` (daemon socket permission denied in this environment);
  builder steps + CMD were emulated locally — re-run on a Docker-enabled host before production.

## Next gate
**PR #11 (v1.5.1) and the deploy-packaging PR are merged to `main`; next gate: deploy on Railway/Render and verify `/healthz` on the public URL.**

## Rotatable access key (2026-12-25)

Branch `feat/rotate-api-key`. `POST /api/key/rotate` (current key required) plus a **Generate new key**
button in the Access key sheet. Only the SHA-256 is stored (`api_key.rotated.json` beside `SIKA_DB`,
mode 600); changing `SIKA_API_KEY` discards it.

- `uv run pytest -o addopts='' -q` → 363 passed, 23 skipped
- `node --test tests-js/*.test.mjs` → 22 passed; `check_frontend_globals.mjs` OK
- `ruff check` on the changed Python files → passed
- Local browser run: after rotating, old key → 401, new key → 200, 0 console errors
- `app.css` not rebuilt (no style change). `bandit -r src -ll` → exit 0. Not run: browser-gate tests, gitleaks.
