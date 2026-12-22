# `sika_x7` — `btc_lord` Chart Master & Speech System Blueprint

> **Redraft v2 (2026-12-21).** This document is the single source of truth for the
> current shipped system plus the clean next increments. Items tagged **`[LIVE]`**
> are implemented and verified in this repository; items tagged **`[NEXT]`** are
> the agreed design to build next.

---

## 0. Naming Rule (Important)

| Concept | Name | Status |
| --- | --- | --- |
| Terminal / app | **`sika_x7`** | `[LIVE]` |
| Backend routes / files | keep `sika_x7_agent`, `/api/sika/*`, `/api/voice/*`, `/api/chat`, `/api/ta/*` | `[LIVE]` |
| Bot / copilot persona | **`btc_lord`** | `[LIVE]` in Telegram + web UI labels |
| TTS pronunciation | `r"\bbtc[_ ]?lord\b"` → **`B-T-C Lord`** | `[LIVE]` in `voice.py` |

**Web UI migration note:** Current static UI tests assert `Ask SIKA`, `sikaChatPanel`,
`sikaCtxChart`, etc. Rename visible copy (`SIKA → btc_lord`, `Ask SIKA → Ask btc_lord`,
`SIKA AI COPILOT → btc_lord AI COPILOT`) only in a dedicated phase with the static
tests updated; never rename element IDs or `/api/sika/*` routes.

---

## 1. Current Architecture `[LIVE]`

```text
Browser (sika_x7 static UI — Moon-Tracker neumorphic skin, light/dark/warm)
  │  X-API-Key (session only)
  ▼
FastAPI CPU backend (127.0.0.1:8060, uvicorn)
  ├─ AgentService / Orchestrator (chat, Judge, perception, risk)
  ├─ OpenRouter LLM: deepseek/deepseek-v4.1-flash-1214 (thinking off)
  ├─ Speech STT: OpenRouter google/chirp-3 (default)
  │    fallbacks: Gemini / Groq Whisper / remote worker /listen
  ├─ Speech TTS: Kaggle GPU worker (sika_speech_worker.py)
  │    reference clips: sika_speech/refs/*.wav
  ├─ 3rd Eye: independent 5m surge/dump scanner (third_eye.py)
  ├─ TA Studio: SikaDrawings + TABookingStore (/api/ta/*)
  ├─ Risk Intel: 4h Market Weather / News Gate / X-Ray (unchanged)
  └─ Ledger + audit chain + SQLite (sika_x7.db, ta_bookings.db)
  │
  ├─ Telegram bot btc_lord (long polling, same AgentService)
  │    text + voice notes in/out + /coins + /spike
  ▼
External: Binance public futures views (via server whitelisted MarketData),
OpenRouter, Kaggle/cloudflared speech worker, Telegram Bot API.
```

---

## 2. Speech System

### 2.1 Speech-to-Text `[LIVE]`
- **Default:** OpenRouter dedicated endpoint `POST https://openrouter.ai/api/v1/audio/transcriptions` with model `google/chirp-3` (`SIKA_VOICE_STT_PROVIDER=openrouter`, `SIKA_OPENROUTER_STT_MODEL=google/chirp-3`).
- Accepts browser MediaRecorder formats (`webm/opus`, `ogg/opus`, `mp4`, `wav`, `mp3`) through `ALLOWED_AUDIO_TYPES` → OpenRouter format map.
- Output validation: control-character strip, whitespace normalisation, length cap.
- **Hallucination loop guard:** repeated phrase loops (e.g. “Hello everyone. Hi everyone.”) are rejected as `empty_transcript` before reaching the prompt; UI shows “I didn’t catch that…”.
- Optional fallbacks remain: Gemini, Groq Whisper, remote Kaggle worker `/listen` (16 kHz mono ffmpeg pipe → Whisper large-v3-turbo).
- **Improvement still open `[NEXT]`:** remote-worker streaming/long-form transcription if moving fully to `STT_PROVIDER=remote`.

### 2.2 Text-to-Speech `[LIVE]`
- Local backend builds speech text → `synthesize_personal` → remote GPU worker `/speak` → WAV.
- **Full-reply guarantee:** personal normalizer keeps up to 6 sentences / 420 chars per request; web replies are split client-side into unlimited sentence-safe chunks (≤ ~360 chars raw) and played in order; server can also split long direct API requests.
- **Long internal pauses** (>0.34s from worker chunk stitching) are compressed to ~0.16s.
- **Audio queue / barge-in:** persistent unlocked `<audio>`, chunk queue, Auto-Speak off by default, mic/send/new audio stops current speech. Mobile autoplay block falls back to a visible **Replay** button.
- **Worker Acoustic Presets** (`sika_speech_worker.py` / `modal_sika_voice.py`):
  - locked personal preset: `exaggeration=0.75`, `cfg_weight=0.40`, `temperature=0.85`
  - reference voice selection: `english_male.wav`, `english_male_alt.wav`, `pidgin_male.wav`, `pidgin_male_alt.wav`
- **Chunker rules:** split only real sentence boundaries `(?<=[.!?])(?<!\.\.)\s+`; merge short trailing sentences (<7 words) into previous; stitch with 60 ms silence; no pitch shift/heavy EQ; never `copy.deepcopy(tts.conds)`; use `torch.inference_mode()`.
- **Telegram voice reply:** Kaggle WAV → `to_ogg_opus` via `imageio-ffmpeg` (bundled static ffmpeg) → Telegram `sendVoice`.
- **Pronunciation normalizer** (`voice.py`): `btc_lord → B-T-C Lord`, `CHoCH/BOS/FVG/OB/EQH/EQL/VWAP/EMA/RSI/MACD/RVOL/OI/ATR`, `A+ ▲/▼`, GH English/Pidgin guards (`Chale→Charley`, `don + verb → just + verb`, trailing `o`, no `abeg/wahala/na/don`).

### 2.3 Speech ↔ Speech `[LIVE]` + `[NEXT]`
- **LIVE:** `POST /api/sika/converse` accepts multipart audio/text, JSON, or raw audio. Returns `transcript`, `screen_markdown`, `voice_script`, `mood`, `tone`, `audio_b64`/`audio_mime`. Web voice chat uses `/api/voice/chat` + `/api/tts`; both now synthesize the full reply.
- **NEXT:** `POST /api/sika/converse-stream` (SSE): emit `transcript` immediately after STT, `text` immediately after LLM (screen markdown + tone + voice script), then sentence-by-sentence `audio` chunks so sentence 1 plays while sentence 2 synthesizes. AbortController aborts on mic/send/stop. Include `reasoning:{enabled:false}` and dual-output JSON schema.

### 2.4 Remote Worker Contract `[LIVE]`
- Base URL: `SIKA_SPEECH_URL` / `SIKA_KAGGLE_SPEECH_URL`, runtime override via `POST /api/sika/config` stored in `SIKA_SPEECH_RUNTIME_FILE`.
- `GET /health` → `{"status":"ok","voices":[...]}`
- `POST /listen` `{audio_b64}` → `{text}` (ffmpeg 16k mono → Whisper)
- `POST /speak` `{text, mood, language_mode, level, voice, tone, audio_prompt_name, audio_prompt_b64}` → `audio/wav`
- `POST /sika/warmup` best-effort warm ping.
- Quick-tunnel caveat: a `trycloudflare.com` URL changes when the Kaggle/cloudflared cell restarts — update via **Settings → Speech Server** (admin key) or `.env`.

---

## 3. Chart Master — Top-Down MTF + Deterministic Pre-Reasoning `[NEXT]`

Goal: `btc_lord` must never be a single-timeframe tool parrot.

### 3.1 `mtf_builder.py`
Build `mtf_context` automatically for the active chart:
- `symbol`, `user_viewing_tf`
- `btc_regime` (1D/4H)
- `radar_4h`
- `timeframes`: `1d`, `4h`, `1h`, `15m`, `5m` with trend/swing/internal/zone_pct/OB/FVG/pools/VWAP/RVOL/RSI/OI delta/funding/book imbalance/trigger-ready
- `news_catalyst`, `judge_verdict`, and live `price` / `live_price`.

### 3.2 Deterministic Pre-Reasoning
`compute_chart_master_signals(mtf_context)` runs in Python before the LLM:
- `htf_ltf_alignment`: `ALIGNED_BULL`, `ALIGNED_BEAR`, `HTF_PULLBACK_OPPORTUNITY`, `COUNTER_TREND_TRAP`.
- `liquidity_traps`: crowded positioning squeeze/flush, thin pump/distribution (big move + RVOL <0.8 or book imbalance < -15%), unbacked leverage surge (OI Δ > +20% with no catalyst).
- `active_delta`: diff since previous turn/snapshot.

### 3.3 Reasoning Rules
- Top-Down trace: BTC/1D/4H bias → 1H bridge → 15m/5m trigger.
- Causal synthesis, no tool dumps; explain stop hunts/trapped buyers/fading demand.
- Calm capital protection: challenge impulsive FOMO with chart evidence.
- Scenarios: “If X → Then Y; invalidated if Z.”

---

## 4. Perfect Memory — 3 Layers `[NEXT]`

SQLite `sika_memory.db`:
- **Layer A — per-symbol thesis** (`symbol_memory`, keyed `session_id, symbol`): `htf_bias`, `watched_levels`, `user_state`, `open_conditions`.
- **Layer B — live delta tracker** (`last_snapshot`): compare turn N-1 vs N; detect chart switch, TF switch, price move %, new CHoCH/BOS, RVOL jump, new benjaminS, changed Judge verdict.
- **Layer C — conversation window** (`messages`): last 8–10 turns for smooth follow-ups.
- Integration: `/api/sika/converse*`, `/api/chat`, Telegram session, LLM context `memory` + `active_delta`.

---

## 5. Persona & Ghanaian Language Calibration `[LIVE]`

- **Default language:** `gh_english` — clean everyday Ghanaian-accented English.
- **Toggle:** `gh_pidgin` — Ghanaian Student Pidgin / GhaPE register.
- **Default depth:** `beginner` — plain language; hides raw keys (`bb_pos`, `zone_pct`, `avg20`, `(0.46)`).
- **`pro` depth:** full SMC/quant numbers on screen; spoken script remains concise.
- **Human desk partner:** warm, steady, collaborative (“we”, “let’s watch”, “I’m seeing…”), strictly chart-focused, no jokes, no lecturing. Greetings get 1–2 warm sentences + one short chart mood line; never an indicator dump.
- **Grammar guards:** forbid Nigerian Pidgin `don` (completive), `na` (copula), `abeg`, `wahala`; use `already/just/finish`, `be`, `dey`, `wey`, `make we`, `koraa`, `paa`, trailing `o`.
- **Tones:** `steady` (default), `focused`, `caution`.

---

## 6. 3rd Eye — Pre-4h Surge/Dump Scanner `[LIVE]`

**Independent of Risk Intel** (does not modify Market Weather / News Gate / X-Ray 4h calculations).

- Module: `src/sika_x7_agent/third_eye.py`; route: `GET /api/third-eye?symbol=...&limit=...`; UI: Risk Intel sheet → **3rd Eye** tab (15s auto-refresh; click coin to jump chart).
- Scans live **5m** bars (96 bars = 8h window) across:
  - top liquid USDT-M perps (pool 45)
  - top 24h gainers/losers (12 each)
  - the active/focused chart symbol
- Metrics per symbol: live price, `move5m`, `move15m`, `move1h`, `move4h`, `max5m4h`, `range4h`, `z5`, `volRatio`, `volZ`, `reasons`, `score`, `direction` (`SURGE`/`DUMP`).
- Thresholds: 5m ≥1.5%, 15m ≥3%, 1h ≥5%, max 5m in 4h ≥3%, 4h range ≥8%, |Z|≥4 with vol×≥1.5.
- Result is cached ~10s; live scan took ~6s for ~62 candidates; HOMEUSDT was flagged with +95.8% 4h move before its 4h candle closed.
- Telegram command: `/spike [SYMBOL]`.

---

## 7. Live Price in SIKA Analysis `[LIVE]`

- `MarketData.chart_brief` pulls live `_ticker(symbol)` and passes:
  - `live_price`, `live_price_source`
  - `live_chg_1bar_pct`, `live_chg_24h_pct`
  - `live_bar_open`, `live_bar_high`, `live_bar_low`, `live_bar_chg_pct`
  - `live_quote_volume_24h`
- Web `/api/chat` also accepts `live_price` (`meta.last`) and merges it into context.
- `_compact_brief` + system prompts instruct: **`live_price` = CURRENT price; `last_close` = last CLOSED candle only.**
- Verified: HOMEUSDT reply quoted 0.005972 (live ticker) rather than stale 0.003047.

---

## 8. TA Studio, Themes & Booking Codes `[LIVE]`

- Hidden-by-default TA tab + dock **TA** button next to **PULSE**; candlestick-only dock toggle (hidden in Footprint; drawings remain over both candles and footprint overlays).
- Desktop/tablet: 48px left rail + quick actions in center card; phone: horizontal ribbon below chart.
- **Theme-aware palette:** palette picker in TA rail with 7 swatches + custom color + Auto theme reset; Light palette uses dark ink, Dark palette uses light ink. Text annotations default to dark ink on Light theme / light ink on Dark theme; inline input text is explicitly dark on white in Light theme.
- Drawing tools: trend/ray/hline/hray/vline/channel, Fib retrace/ext, range EQ, XABCD/ABCD/H&S/Elliott, long/short position, price/date ranges, payoff, OB/FVG/date range, brush/highlighter/path/arrow/rect/circle, text/callout/price note, crypto markers, Auto TA, measure, zoom, magnet/stay/lock/hide, undo/redo.
- Booking codes: `POST /api/ta/bookings` (auth), recent list, fetch by code, offline `SX71.` portable codec via `POST /api/ta/unpack`; stored in `ta_bookings.db`; validation/checksum/tamper/size caps.
- Per-symbol persistence in localStorage.

---

## 9. Telegram Bot — `btc_lord` `[LIVE]`

- Display name set to **`btc_lord`** via `setMyName` on startup (username stays BotFather-managed, currently `@signalx_sniperbot`).
- Same `AgentService.chat` safety model, per-chat session/chart/language state, long polling.
- **All coins:** `/chart SYMBOL [TF]` resolves any Binance USD-M perpetual, including `PEPE → 1000PEPEUSDT`-style aliases; `/coins [search]` lists/searches the full directory; `/spike [SYMBOL]` runs 3rd Eye.
- **Voice in/out:** Telegram OGG/Opus voice note → `getFile`/`download_file` → STT (OpenRouter Chirp 3) → chat → text reply + synthesized OGG/Opus voice reply (`imageio-ffmpeg`); friendly error mapping for download/transcription/empty/unsupported/size.
- Commands: `/start /help /chart /coins /spike /tf /language /pidgin /english /smc /rsi /flow /news /status /clear /reset`.

---

## 10. Frontend UX `[LIVE]`

- Default boot: candlestick + SMC (Footprint opt-in), TA hidden until tapped, Auto-Speak OFF.
- Responsive: tablet two-row header; phone dock fits 8 buttons inside 360px; chat docks beside chart on desktop ≥1100px.
- Laptop deck fit (≥1100px): three-column deck (Order Flow Pulse + wide chart-controls card + `btc_lord` shared media card, `flex: 0 0 clamp(232px, 21%, 400px)`); the old `:empty` collapse rule remains only as a fallback; cards stretch to equal height, use `overflow: visible` (never clip rows) and a 14px bottom inset that clears the rounded corners; compact chip/header sizing at 1100–1499px keeps rows single-line; while the btc_lord chat dock is open below 1800px the PULSE card yields the deck to the controls card (dock hint explains, PULSE returns on close).

### 10.1 `btc_lord` Shared Media Card (`#benBar`) `[LIVE]`
One card, three surfaces behind chrome tabs **Flag · Videos · Music**; IDs/API/Telegram/naming untouched.

| Surface | What it does | Key implementation |
| --- | --- | --- |
| **Flag (idle)** | Animated Ghana flag + `btc_lord` mascot + `sika_x7` / `btc_lord` / WEB 3.0 / AI BLOCKCHAIN brand stack, sparkles, tap-to-hop + quote bubble, live mood (bull/bear/groove rune glow) | GPU WebGL fragment shader: 5-pointed star as signed-distance field `sdStar5`, anti-aliased stripe masks, 4-layer diagonal wind heightfield, 3D normal lighting, sheen/spec and weave; 2D vector fallback only when WebGL is unavailable |
| **Videos** | YouTube Video Pulse desk feed (Desk/Live/Briefs), hybrid YouTube search, optional **⚡ +Tavily** web intel box, inline `youtube-nocookie` player, thumbnail grid | `/api/video/status | feed | refresh | search`; `video_pulse_tool.py`; chat intent (`is_video_request`) attaches `videos` to `/api/chat` |
| **Music** | Trading music player: 6 stations (Lofi, Highlife, Afrobeats, Amapiano, Gospel, Jazz), free-text search, queue/prev/next/pause/stop, autoplay via `youtube-nocookie` embed | `/api/video/music` (YouTube category 10 + 12h cache + Tavily fallback); chat intent (`detect_music_intent`) attaches `music`; `btc_lord` can start music/music videos from chat |

- **Chat → card bridge:** `sendChat` calls `benMediaFromChat(j)` after `/api/chat` (and `/api/voice/chat`): `j.music` auto-opens Music and plays track 0; `j.videos` auto-opens Videos with the result grid. Media hook failures are swallowed and can never break chat.
- **Expanded dock:** Videos/Music open the same `#benBar` as a right-side dock (`html.ben-expanded`, `clamp(360px, 36vw, 580px)`, yields beside the chat dock) or bottom sheet below 1100px; the expand button `⤢` toggles it, switching back to Flag returns the card to the deck.
- **Manual image control (gear ⚙ popover):** bot size / bot X / Black Star X / wave speed / cutout tolerance sliders, brand toggle, moods (Groove/Hype/Calm/Live=auto), **btc_lord image**, **Card image** (full-card background override), **Reset images**. Any image dropped on the card replaces the mascot; white backgrounds are auto-cut out by a border BFS with a soft fringe (already-transparent PNGs are used as-is). Persisted per browser in `localStorage`: `sika_ben_cfg_v1`, `sika_ben_bot_v1`, `sika_ben_bg_v1`.
- **Default mascot:** owner art shipped at `src/sika_x7_agent/api/static/btc_lord.png` and served at `GET /assets/btc_lord.png` (public, PNG, 1-day cache); if missing the UI falls back to `/assets/avatar.png` then a built-in SVG placeholder. The card never stores secrets.
- **Flag quality upgrade (Option A, shipped):** the pasted WebGL cloth shader replaces the old raster/GIF idea — the star is an exact SDF (infinitely sharp at any DPR, canvas buffer scales with `devicePixelRatio` up to 2.25×), stripes are `smoothstep` anti-aliased, lighting is computed from the wave normal. Documented alternative **Option B**: a licensed 4K video loop of a waving Ghana flag (needs a permissive-licence source and a `<video>` layer; not shipped to avoid licence ambiguity).
- **Degrades gracefully:** without `YOUTUBE_API_KEY`/`TAVILY_API_KEY` the panes show a readable hint (`Add YOUTUBE_API_KEY to .env, restart…`) and chat/media routes return `ok:false` with `error` instead of failing.
- Indicator figures in chart legend: **PX, RSI, VOL, MACD** with ▲/▼ direction + colors; VOL includes `×` vs 20-bar average.
- Compact panes: VOL 0.085, MACD 0.105, RSI 0.085; total sub-pane cap 30% → candlesticks get ≥70%.
- Footprint: smart recent-bar Y focus, smoothed range, LIVE/FOLLOW pill, new-bar glide, frozen history when paused, auto-resume after idle, step hysteresis.
- Timeframe badge opens picker; desktop panel dock; prediction of `live_price` in chat.
- **NEXT:** dictate-to-input (STT only), latency bridge ack WAVs, SSE streaming audio, `Ask btc_lord` rename with test updates.

---

## 11. API & Environment Reference

### Core routes
| Route | Purpose |
| --- | --- |
| `GET /health` | liveness |
| `POST /api/chat` | text chat (accepts `live_price`) |
| `POST /api/voice/chat` | audio/text chat |
| `GET /api/voice/status` | legacy voice status |
| `POST /api/tts`, `/api/voice/warm` | legacy TTS/warm |
| `GET /api/sika/status`, `POST /api/sika/config`, `/api/sika/warmup`, `/api/sika/stt`, `/api/sika/tts`, `/api/sika/converse` | personal speech layer |
| `GET /api/risk-intel/weather`, `/api/risk-intel/news-gate`, `/api/risk-intel/xray`, `/api/risk-intel/inspect/{symbol}`, `/api/risk-intel/catalyst/{symbol}`, `/api/risk-intel/why` | Risk Intel (unchanged 4h engine) |
| `GET /api/third-eye` | independent 3rd Eye surge/dump scanner |
| `POST /api/ta/bookings`, `GET /api/ta/bookings`, `GET /api/ta/bookings/{code}`, `POST /api/ta/unpack` | TA Booking Codes |
| `GET /api/video/status`, `GET /api/video/feed?mode=all\|live\|brief&limit=`, `POST /api/video/refresh`, `POST /api/video/search`, `POST /api/video/music` | btc_lord media card: YouTube Video Pulse desk feed, hybrid search + Tavily, trading music (rate-limit bucket `video`) |
| `GET /assets/btc_lord.png` | public default `btc_lord` mascot art (404 → UI fallback) |

All `/api/*` routes require `X-API-Key`; admin/trade routes require `X-Admin-Key` / `X-Trade-Key` when configured.

### Key env vars
- LLM: `OPENROUTER_API_KEY`, `SIKA_JUDGE_MODEL=openrouter:deepseek/deepseek-v4.1-flash-1214`, `SIKA_CHAT_MAX_TOKENS`
- STT: `SIKA_VOICE_STT_PROVIDER=openrouter`, `SIKA_OPENROUTER_STT_MODEL=google/chirp-3`, optional `GROQ_API_KEY`, `GEMINI_API_KEY`
- TTS/speech: `SIKA_SPEECH_URL` / `SIKA_KAGGLE_SPEECH_URL`, `SIKA_SPEECH_RUNTIME_FILE`, `SIKA_SPEECH_DIR=sika_speech`, `SIKA_VOICE_TTS_PROVIDER=kaggle`, `SIKA_VOICE_LANGUAGE_MODE=gh_english`, `SIKA_VOICE_LEVEL=beginner`, `SIKA_VOICE_NAME=male`
- Telegram: `SIKA_TELEGRAM_BOT_TOKEN`, `SIKA_TELEGRAM_CHAT_ID`
- DB/security: `SIKA_API_KEY`, `SIKA_ADMIN_API_KEY`, `SIKA_TRADE_CONTROL_KEY`, `SIKA_DB`, `SIKA_TA_BOOKING_DB`, `SIKA_ALLOW_LIVE_TRADING=0`, `SIKA_ALLOW_LIVE_PROMOTION=0`
- Media card / Video Pulse: optional `YOUTUBE_API_KEY` (or `SIKA_YOUTUBE_API_KEY`), `YT_MAX_DAILY_SEARCH=40`, `SIKA_VIDEO_DB` (default `video_pulse.db` beside `SIKA_DB`), `SIKA_VIDEO_WARMUP=1`, plus `TAVILY_API_KEY` for `+Tavily` search
- Runtime: `imageio-ffmpeg` bundled binary for Telegram OGG/Opus.

---

## 12. Security & Operations `[LIVE]`

- Secrets never in UI/logs; `.env` 600; `.env.save` quarantined outside repo; `.gitignore` covers DBs, `.run/`, speech samples.
- CSP with dynamic inline-script SHA-256 hashes (recomputed from `<script>` bodies at startup); `frame-src https://www.youtube-nocookie.com https://www.youtube.com` and `img-src 'self' data: https://i.ytimg.com https://img.youtube.com` for the media card; TrustedHost; body limits; per-principal rate limits; daily LLM/voice budgets; 75s provider timeout; HMAC audit option. Video/music request bodies are validated, IDs are checked against `^[A-Za-z0-9_-]{11}$` before embedding, and video titles are treated as untrusted data in LLM prompts.
- TA bookmarks: validated payloads, 128KB cap, 200 drawings, 450-point stroke downsample, checksum/tamper checks, zip-bomb cap, auth on all routes.
- 3rd Eye: read-only context only; independent audit event `third_eye_scan`.
- CI: pytest, ruff, bandit (`-ll`), pip-audit, CodeQL, Dependabot.
- Operational rule: rotating speech quick-tunnel URL via Settings → Speech Server or `.env`; server does not need restart when runtime file is used.

---

## 13. Acceptance Checklist

- [x] UI + backend stable; all tests green; node checks / bandit / pip-audit clean.
- [x] Candlestick + SMC landing; Footprint opt-in; TA hidden by default, dock TA hidden in Footprint.
- [x] TA Light-theme text contrast + theme-aware palette + custom color + Auto reset.
- [x] 3rd Eye detects pre-4h surge/dump (HOMEUSDT verified) without touching Risk Intel.
- [x] Live price in web chat and Telegram (`live_price` fields + prompt rule).
- [x] `btc_lord` Telegram display name + voice notes in/out + `/coins` + `/spike`.
- [x] `btc_lord` shared media card `#benBar`: WebGL 4K flag + mascot cutout, YouTube Video Pulse + Tavily pane, trading music player, manual image replace (picker/drop/persisted), chat auto-play bridge.
- [x] TTS `btc_lord → B-T-C Lord`.
- [x] Full-reply TTS chunking / silence tightening / Auto-Speak / barge-in / mobile.
- [x] Telegram all-coin resolution (`1000…` aliases).
- [ ] `[NEXT]` MTF builder + deterministic pre-reasoning + 3-layer SQLite memory.
- [ ] `[NEXT]` `/api/sika/converse-stream` SSE + sentence audio chunks + latency bridge WAVs.
- [x] Web UI copy migrated to `btc_lord` (Ask btc_lord, panel header, placeholder, voice/status strings; IDs/routes unchanged).
- [ ] `[NEXT]` Dictate-to-input (STT only).

---

## 14. Next Implementation Phases

1. **Chart Master context:** add `mtf_builder.py`, inject `mtf_context` into `/api/chat` & `/api/sika/converse*`; add deterministic alignment/trap/delta signals and prompt rules.
2. **Memory:** add `sika_memory.py` (3 tables), wire session_id in web + Telegram; add delta output to chat context; tests for chart switch/TF switch/level memory.
3. **Streaming speech:** `POST /api/sika/converse-stream` SSE with dual JSON, sentence chunking; front-end AudioQueue + AbortController + optional ack WAVs; OpenAI-compatible retry/backoff.
4. **Voice UX polish:** dictate button into composer; waveform/Listening→Thinking→Speaking state; fallback badges.
5. **Naming migration:** update web copy to `btc_lord` with static test updates; keep IDs/routes stable.
