# sika_x7 QUANTx Engine with Dashboard

> **Web 3.0 trading tools, order-flow protocol, and quantitative research platform.**
> Built around a chart-first terminal (`#0b0b0b` obsidian dark theme), causal market-structure analytics, exact-lot Footprint order flow, 4H statistical risk intelligence, shareable TA booking codes, a read-only AI research copilot (`btc_lord`), and post-quantum-ready backend security.

[![License: MIT](https://img.shields.io/badge/License-MIT-ee4b14.svg)](./LICENSE)
[![Release](https://img.shields.io/badge/release-v1.5.0-ee4b14.svg)](https://github.com/Ayehnor99/sika-x7-agent/releases/tag/v1.5.0)
[![Status](https://img.shields.io/badge/version-v1.5-191919.svg)](#roadmap--status)
[![Theme](https://img.shields.io/badge/dark_theme-%230b0b0b-0b0b0b.svg)](#design-system)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-2fbb88.svg)](./CONTRIBUTING.md)

> **Research Disclaimer:** `sika_x7 QUANTx Engine with Dashboard` is an analytical, educational, and research platform. It **cannot place orders**, does not custody funds, and **never generates automated financial advice or buy/sell signals**.

---

## Preview

| Candlestick + SMC (`#0b0b0b` Dark) | Footprint Order Flow | Risk Intel & `btc_lord` Copilot |
| :---: | :---: | :---: |
| ![Candlestick and SMC](docs/screenshots/candles-dark.png) | ![Footprint Chart](docs/screenshots/footprint-dark.png) | ![Risk Intel and Copilot](docs/screenshots/risk-copilot.png) |

---

## Core Capabilities

### 1. Real-Time Terminal & Multi-Timeframe Charting
* Live **Binance USD-M Perpetual Futures** WebSocket streams (`@aggTrade`, `@kline`, `@ticker`, `@markPrice@1s`, `@forceOrder`, `@depth20@100ms`) with REST snapshot backfill, stale-while-revalidate chart caching, reconnect backoff, and a low-network saver indicator.
* **13 timeframes:** `1m`, `3m`, `5m`, `15m`, `30m`, `1H`, `2H`, `4H`, `6H`, `12H`, `1D`, `1W`, `1M`.
* Chart styles: **Candles**, **Hollow**, **Line**, and **Area**.
* Indicators: customizable multi-period **EMAs**, **Volume EMA / RVOL**, configurable **MACD**, **RSI(14)**, **Bollinger Bands**, and session-anchored **VWAP**.
* Integrated **Market & Flow Drawer**: live **Movers**, **DOM** order book with cumulative depth, and **Whale / Liquidation Tape**.

### 2. Causal Smart Money Concepts (`SMC`) Engine
Computes non-repainting structure context directly on OHLC candles:
* **Swing & Internal** `BOS` / `CHoCH` breaks (configurable lookbacks).
* Active **Order Blocks (`OB`)** and **Fair Value Gaps (`FVG`)**.
* **Equal Highs / Lows (`EQH` / `EQL`)** liquidity pools and sweep detection.
* **Strong / Weak Highs & Lows** and **Premium / Equilibrium / Discount** range mapping.

### 3. Exact-Lot Footprint & Order Flow Protocol
* **BigInt-backed exact-lot arithmetic** (`SikaFootprintCore`) with runtime invariant checks (`total == bid + ask`, `delta == ask - bid`, `delta ∈ [minΔ, maxΔ]`).
* Display modes: **`Bid × Ask`**, **`BA + Hist`**, **`Delta`**, and **`Volume`**.
* Dynamic **`Auto`** or manual tick grouping.
* Analytical overlays: **Point of Control (`POC`)**, **Value Area (`VA Shade`)**, **Buy/Sell Imbalances**, **Stacked Zones**, **Unfinished Auctions**, **Divergence / Absorption (`DIV` / `ABS`)**, **Session Volume Profile**, **Liquidations**, and **SMC Underlay**.
* Dedicated **Cumulative Volume Delta (`CVD`)** pane, bar stats matrix, and **Order Flow Pulse** card (Bar Vol, Max/Min Δ, Bar Liqs, Book Ratio, Ask Lift / Bid Hit aggressor bar, live whale prints).

### 4. Risk Intel Suite *(Context Only — Never Trade Signals)*
* **Market Weather (4H closed bars):** Regime classification (`CALM_DISPERSED`, `NORMAL`, `HIGH_FRAGILITY`), top-3 **Absorption Ratio (`AR3`)** 6-month percentile, `PC1` variance share, average pairwise correlation (`ρ`), effective independent bets, beta **spike gate**, and decoupled catalyst watch.
* **News Gate:** Read-only `24h` cooldown preview (`consume=false`) for fresh high-volume decoupling, plus cached single-turn **`Why?`** catalyst cards.
* **Portfolio X-Ray:** 4H covariance decomposition (shrinkage / RMT), Euler capital vs. risk shares, true independent bets, hidden BTC exposure, `±1σ` daily & crash swings, `99% VaR`, **exact minimum-variance BTC hedge**, optional drawdown limit check, and **Hide `$`** privacy masking for screen sharing.
* **3rd Eye:** Independent live `5m` intra-bar surge/dump scanner catching sharp moves before the `4H` bar closes.

### 5. TA Studio & Shareable Booking Codes
* Full interactive drawing toolkit (`SikaDrawings`): trendlines, rays, parallel channels, Fibonacci retracements/extensions/Golden Pocket, harmonic & wave patterns (`XABCD`, `ABCD`, `H&S`, `Elliott`), Long/Short `R:R` position tools, OB/FVG zones, measure/zoom tools, brush/shapes, crypto markers, text/callouts/price pins, magnet modes, undo/redo, and **Auto TA**.
* **Shareable Booking Codes:** Server-backed `SX7-XXXXXX` codes, deep links (`?ta=SX7-XXXXXX`), and portable offline `SX71.…` payloads with SHA hash integrity verification.

### 6. `btc_lord` Desk Copilot & Shared Media Card
* **Read-only AI Copilot:** Reads live chart symbol/timeframe, indicators, SMC structure, watchlist context, and Risk Intel state. Cannot place orders or modify risk limits.
* **Voice-ready interface:** Browser microphone input (STT) and spoken replies (TTS) supporting **`GH English`** / **`GH Pidgin`** modes, **`Beginner`** / **`Pro`** explanation depth, voice selection, and optional Auto-Speak.
* **Shared Media Card (`#benBar`):** GPU-accelerated **WebGL Ghana flag cloth shader** with the `btc_lord` mascot (drag-and-drop custom art, live market mood sync), **Videos** desk feed/search/briefs, and **Music** focus stations (`Lofi`, `Highlife`, `Afrobeats`, `Amapiano`, `Gospel`, `Jazz`).

### 7. Security & Post-Quantum Readiness
* **Session-only API key:** `X-API-Key` is stored in `sessionStorage` for the active browser tab only—never written to `localStorage` or disk.
* **Post-Quantum Cryptography (`src/sika_x7_agent/security/pqc_service.py`):**
  * Hybrid **HPKE** (RFC 9180: **`ML-KEM-768` + `X25519` + `HKDF-SHA256` + `AES-256-GCM`**) via `pyca/cryptography >= 48.0.0` to seal sensitive payloads (such as Portfolio X-Ray positions) as opaque ciphertext envelopes instead of plaintext `localStorage`.
  * **ML-DSA-65** (NIST FIPS 204) server-side digital signatures for canonical records with public-key fingerprint verification.
  * Designed for **hybrid TLS 1.3 (`X25519MLKEM768`)** behind OpenSSL 3.5+ LTS or Cloudflare Tunnel.
  * Honest status indicator directly on the `#benBar` Flag card (`PQ` / `PQ-APP` / `DEV` / `OFF`).
* See [`docs/SECURITY_CRYPTO.md`](./docs/SECURITY_CRYPTO.md) for the full CBOM, key management and transport rules.

---

## Design System

* **Original Obsidian Dark Theme:** Built around a neutral 5-step surface ladder anchored on **`#0b0b0b`** (`#0b0b0b` well → `#121212` canvas → `#191919` card → `#212121` key → `#282828` overlay), paired with raised/inset neumorphic depth and semantic LEDs.
* **Themes & Schemes:** Dark (`#0b0b0b`), **Warm** comfort mode, and **Light** theme; 3 candle color schemes (**TradingView**, **Binance**, **Blue/Orange**).
* **Responsive:** Desktop terminal layout, tablet breakpoints, portrait/landscape phone compaction, and native bottom-sheet drawer.

---

## Architecture Overview

```text
Browser Dashboard (modular ES modules + CSS bundle, self-hosted fonts, strict CSP)
 ├── chart.js / footprint.js / ta.js / tokens.js / strings.js / errors.js
 ├── chat.js / risk.js / media.js / security.js / ui.js + app.js orchestrator
 ├── SikaCore           (EMA, MACD, RSI, BB, VWAP, causal SMC)
 ├── SikaFootprintCore  (exact BigInt lot math & invariant checks)
 ├── SikaDrawings       (30+ chart tools & booking code sync)
 ├── SikaBenCard        (WebGL Ghana flag, Videos, Music)
 └── Live Streams       (wss://fstream.binance.com market + depth20)
        │
        ▼ HTTPS / X-API-Key (target: TLS 1.3 X25519MLKEM768)
Backend API Server (Python / FastAPI, src/sika_x7_agent/api/app.py)
 ├── /api/market/*       (snapshot, klines, movers, spec, OI, indicators, agg-trades)
 ├── /api/risk-intel/*   (weather, news-gate, why, xray) & /api/third-eye
 ├── /api/ta/*           (bookings create/lookup/recent, offline unpack)
 ├── /api/chat/*         (read-only copilot history, send, clear)
 ├── /api/voice/*, /tts  (STT/TTS speech pipeline & /api/sika/config)
 ├── /api/video/*        (desk feed, refresh, search, music, status)
 └── /api/security/*     (PQC status, public-keys, seal/open, sign/verify)
```

Frontend source lives in `src/frontend/` (`js/`, `styles/`, `fonts/`) and is bundled with esbuild into `src/sika_x7_agent/api/static/built/` (`/assets/app.js`, `/assets/app.css`, `/assets/fonts/*`).

> **Note:** The legacy `SNIPER v7 · 4H` / radar engine and its dead UI hooks were removed in Phase 1A.

---

## Quick Start

> **Android / Termux:** to run the terminal locally on a phone with `proot-distro` Ubuntu, follow
> [`docs/TERMUX_INSTALL.md`](./docs/TERMUX_INSTALL.md).

### Prerequisites
* **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
* Modern Chromium / Firefox / Safari browser (WebGL recommended for the flag shader)
* Optional: Node + esbuild only if you edit `src/frontend/` (built assets are committed)
* Optional: OpenSSL 3.5+ LTS or Cloudflare Tunnel for hybrid post-quantum TLS 1.3 in production

### 1. Clone & Configure
```bash
git clone https://github.com/Ayehnor99/sika-x7-agent.git
cd sika-x7-agent

uv sync

cp .env.example .env
```

Edit `.env` with your local keys (never commit `.env`):
```env
# Server auth (required for /api/* requests; entered per tab in the UI "Key" modal)
SIKA_API_KEY=replace-with-random-secret
SIKA_ADMIN_API_KEY=replace-with-random-admin-secret

# Optional integrations (server-side only; never exposed to browser clients)
# OPENROUTER_API_KEY=
# YOUTUBE_API_KEY=
# TAVILY_API_KEY=
# GEMINI_API_KEY=
# GROQ_API_KEY=
# SIKA_SPEECH_URL=

# Optional Post-Quantum Security module
SIKA_PQC_KEY_PATH=data/pqc/keyring.pqc.json
SIKA_PQC_KEY_PASSPHRASE=replace-with-strong-passphrase
SIKA_TRUST_PROXY_HEADERS=0  # Set to 1 ONLY behind a proxy that strips client headers
```

### 2. Run the Server
```bash
uv run sika-x7 serve
```

Open **`http://127.0.0.1:8060`**, click **Key**, and paste your session `SIKA_API_KEY` (stored in `sessionStorage` for that tab only).

Optional frontend rebuild after editing `src/frontend/` (built assets are committed):
```bash
ESBUILD_BIN=/path/to/esbuild node scripts/build_frontend.mjs
# or once npm is available: npm install && npm run build
```

> **Lockfile note:** this repository does not commit `package-lock.json` because the owner
> environment has Node but no npm. Do not hand-write a lockfile — when npm is available run
> `npm install --package-lock-only` and commit the generated file. CI uses the Python Playwright
> dev dependencies from `uv.lock` and a preinstalled esbuild binary, so the frontend build and
> browser smoke jobs do not depend on npm.


Optional voice workers live in the repository root: `modal_sika_voice.py` (Modal GPU TTS) and `sika_speech_worker.py` + `sika_speech/` (Kaggle/GPU speech).

---

## Keyboard Shortcuts

| Key | Action |
| --- | --- |
| `P` | Toggle Footprint order-flow mode |
| `W` | Toggle Warm comfort mode |
| `F` | Toggle Focus mode (hide/restore deck cards) |
| `[` / `]` | Previous / Next timeframe |
| `Esc` | Cancel active drawing or close menu/modal |
| `Alt + T` / `H` / `V` | Trendline / Horizontal Line / Vertical Line |
| `Alt + F` / `R` / `M` | Fib Retracement / Rectangle / Measure |
| `Alt + L` / `S` | Long / Short `R:R` position tool |
| `Alt + B` / `K` | Share / Load TA Booking Code |
| `Alt + 0` | Reset chart view |
| `Ctrl/⌘ + Z` · `Y` | Undo / Redo drawing (`Del`/`Backspace` deletes selected) |

---

## API Surface

All `/api/*` endpoints accept `X-API-Key` when configured.

| Group | Endpoints |
| --- | --- |
| **Health** | `GET /health`, `/healthz` (liveness) · `/readyz` (wiring booleans; `503` when degraded) |
| **Market Data** | `GET /api/market/snapshot`, `/klines`, `/movers`, `/spec`, `/open-interest`, `/indicators`, `/agg-trades` |
| **Risk Intel** | `GET /api/risk-intel/weather`, `/news-gate`, `/api/third-eye` · `POST /api/risk-intel/why`, `/xray` |
| **TA Bookings** | `GET /api/ta/bookings`, `/api/ta/bookings/{code}` · `POST /api/ta/bookings`, `/api/ta/unpack` |
| **Copilot & Voice** | `POST /api/chat`, `/chat/clear`, `/api/voice/warm`, `/api/voice/chat`, `/api/tts` · `GET /api/chat/history`, `/api/voice/status`, `/api/sika/status` · `POST /api/sika/config` |
| **Media** | `GET /api/video/feed`, `/status` · `POST /api/video/refresh`, `/search`, `/music` |
| **Security (PQC)** | `GET /api/security/status`, `/public-keys` · `POST /api/security/vault/seal`, `/vault/open`, `/sign`, `/verify` |

---

## Roadmap & Status

Active engineering milestones tracked in [`docs/SIKA_X7_NEXT_GUIDE.md`](./docs/SIKA_X7_NEXT_GUIDE.md) and [`docs/HARDENING_STATUS.md`](./docs/HARDENING_STATUS.md):

- [x] **Phase 0:** Partial footprint bar backfill/labeling, strict `—` for missing OHLC delta fields, structured `{code, message}` error sanitization & key redaction, calendar-aware time axis + UTC/Local toggle, liquidation gutter, rolling 5s trade flow rate.
- [x] **Phase 1A:** Consolidated the 24 CSS modules into `@layer tokens, base, layout, components, themes` (canonical tokens/themes, no unlayered rules), removed dead Sniper/radar/Benjamin code, and reduced `!important` from 60 to 9 (reduced-motion safety + mobile TA flyout inline override only).
- [x] **Phase 1B:** Split frontend JS/CSS into ES/CSS modules under `src/frontend/`, esbuild bundle step (`scripts/build_frontend.mjs`), self-hosted tabular Inter + Playfair Display WOFF2, strict CSP with hashed pre-paint script.
- [x] **Phase 2:** CSS Grid app shell with unified resizable Right Dock (`Copilot | Videos | Music | Markets | Book | Tape`), container-query cards, 125px compact deck, 48px toolbar, media panes/players and zero-empty-space chart/queue layouts.
- [x] **Phase 3:** Full `#0b0b0b` obsidian token ladder, scheme-aware SMC zones & high-contrast footprint cells, uniform chat/overlay surfaces, matte WebGL flag shader (`uExposure`), structured Sika brief cards, vendor-clean copy, single audio arbitration bus and chat UX polish.
- [x] **Phase 4–5:** Mobile `viewport-fit=cover` / landscape rules, WCAG 2.2 AA polish, `prefers-contrast` / `forced-colors`, full keyboard accessibility, `Intl.NumberFormat`, 56px collapsed phone deck, bottom-sheet cards, Copilot keyboard inset, and zero forced layout reads while panning.
- [x] **Phase 6–7:** `/healthz` + `/readyz`, `X-Request-ID` + sanitized log tags, bounded upstream retries/timeouts, frontend↔OpenAPI contract tests, CodeQL fix, `gitleaks` + `ruff` + `pytest` + Node checks, Playwright core matrix + pinned `axe-core` AA + throttled CWV CI, PR/issue templates, `.editorconfig`, and [`CHANGELOG.md`](./CHANGELOG.md).
- [x] **Post-Quantum Security Module:** HPKE vault, ML-DSA-65 signing, encrypted keystore, `/api/security/*`, `#benBar` shield status sheet, CBOM in [`docs/SECURITY_CRYPTO.md`](./docs/SECURITY_CRYPTO.md).

---

## Contributing

Contributions are welcome! Please read [`CONTRIBUTING.md`](./CONTRIBUTING.md), [`CODE_OF_CONDUCT.md`](./CODE_OF_CONDUCT.md), and [`CHANGELOG.md`](./CHANGELOG.md) before opening a pull request.

* Fork the repo and create a branch (`git checkout -b fix/short-description`).
* Follow **Conventional Commits** (`fix:`, `feat:`, `refactor:`, `test:`, `docs:`, `ci:`).
* Never commit `.env` files, API keys, private PQC keystores, or screenshots containing secrets.
* Include screenshots (Dark `#0b0b0b` + Light) for any UI change and run all checks before submitting a PR.

---

## Security

Please **do not open public issues** for security vulnerabilities or leaked credentials.
Report issues privately following [`SECURITY.md`](./SECURITY.md).

---

## License

Released under the **MIT License** — see [`LICENSE`](./LICENSE) for details.

---

## Disclaimer

This software is provided **"as is"** for research, education, and visualization purposes only. Cryptocurrency perpetual futures carry high risk of loss. Nothing in `sika_x7 QUANTx Engine with Dashboard` constitutes financial, investment, legal, or tax advice.
