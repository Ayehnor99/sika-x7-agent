# sika-x7-agent

Self-improving BTC-correlation 4H radar agent built around the **JEV loop**:
**Judge (LLM) → Verify (Python risk gate) → Execute (Python) → Verify-post / reconcile → Memory**.

Paper-first. Live trading is never enabled by default and requires explicit L0→L2→L3
promotion with a human `confirmed=true` call.

## Safety model (the three laws)

1. **The LLM never sees raw data.** It receives frozen `PatternDigest` objects
   (< 2 KB each: regime, residual z, correlations, beta, ≤ 6 structure tags, funding,
   stop distance, optional memory edge, plus closed-4H change/ATR%/volume/range
   summaries) and compact read tools. Candles and numeric series are blocked by
   `raw_data_guard` before any model call.
2. **The LLM never touches the exchange.** It only returns a `Verdict`
   (`ENTER_LONG`, `ENTER_SHORT`, `SKIP`, `WAIT`). Python sizes the trade deterministically
   from the digest's ATR stop, builds the `TradeIntent`, runs the risk gate, and talks
   to the exchange through the Executor. The LLM cannot supply quantity, stop, or notional.
3. **Memory cannot alter risk limits.** Pattern stats and lessons are keyed by
   fingerprint. `Limits` is a frozen contract read-only to strategy/memory/LLM; the
   learner may only touch `StrategyParams` (and even lesson promotion is review-gated).

## Project layout

```
src/sika_x7_agent/
  contracts.py            strict, frozen Pydantic contracts + raw_data_guard
  config.py               Limits, StrategyParams, AppSettings (.env)
  perception/
    kernel.py             stdlib 4H radar math, parity-matched to Radar v1.2
    smc.py                BOS/CHoCH, OB, FVG, EQH/EQL, premium/discount tags,
                          closed-bar chart SMC snapshot (SikaCore UI parity)
    digest.py             compact PatternDigest + stable fingerprint
    service.py            universe scan (40d/300-bar fetch, open-position extras),
                          live quote refresh, staleness
  clients/
    binance_public.py     whitelisted read-only public client
    binance_trade.py      signed testnet/live trade client (trade-only key)
    exchange.py           Exchange protocol + PaperExchange (fees/slippage/idempotency)
  verify/
    sizing.py             deterministic TradeIntent from digest + equity + Limits
    risk_gate.py          confidence, regime, beta exposure, daily loss, staleness,
                          funding, stop bounds, leverage, kill switch, evidence
  judge/
    agent.py              Pydantic AI Judge + read-only chat agent, shared tools,
                          model resolver (default deepseek/deepseek-v4.1-flash-1214)
    chat.py               bounded in-memory ChatSession (history + clear)
    replay.py             offline replay over recorded digests
  execute/
    executor.py           idempotent entry, immediate stop, post-fill checks,
                          entry-time-aware exits, kill flatten, reconciliation
  memory/
    ledger.py             SQLite WAL ledger + hash-chained decisions & audit log
    stats.py              shrinkage + lower-confidence-bound edge
    reflector.py          proven stats → candidate lessons (sample-gated)
  autonomy/ladder.py      L0–L4 promotion gates + auto-demotion
  tools/read_tools.py     role-scoped read tools (digest/regime/ranks/lessons/exposure,
                          chart indicators, indicator memory, positioning proxy,
                          chart SMC structure, compact fundamental news brief)
  fundamentals.py         read-only catalyst/news analyzer (SSRF-safe fetcher, RSS/
                          Google News/Binance feeds, quarantined enum-only reader,
                          code-built source tiers, compact CopilotBrief)
  voice.py                read-only voice I/O: Gemini, Kaggle GPU speech, or Groq
                          STT; Gemini, Kaggle, or Modal TTS; speech normalizer
                          and Pidgin voice script fallback
  api/app.py              FastAPI control plane (API-key auth, rate limit, no CORS)
    static/sika_x7_ui.html  self-contained SNIPER×SMC terminal UI shell (no data)
    static/avatar.png       Kente robot avatar for Judge/verdict/copilot UI
  ui_state.py             read-only perception/ledger → terminal UI adapter
  indicators.py           closed-bar RSI/MACD/Bollinger/VWAP/ATR/EMA engine + memory rows
  market_data.py          cached whitelisted public market-data, positioning proxy and
                          closed-bar SMC structure views
  telegram_bot.py         long-polling read-only Telegram copilot (allowlisted chat ids)
  orchestrator.py         scan → Judge → Verify → Execute → Memory wiring
  cli.py                  `sika-x7` CLI
modal_sika_voice.py       deploy-ready Modal GPU TTS app (sema-sauti-v1/Chatterbox,
                          scale-to-zero, shared-key auth, in-memory cache, warm-up)
tests/                    212 offline tests (no network, TestModel + FakeMarketClient)
```

## Quickstart

Requires Python ≥ 3.12 and `uv`.

```bash
cd ~/sika-x7-agent
uv sync
uv run pytest                      # 212 tests, offline
uv run ruff check src tests

cp .env.example .env               # never commit .env
export SIKA_DB=./sika_x7.db
uv run sika-x7 init                # creates SQLite WAL ledger
uv run sika-x7 status
uv run sika-x7 scan                # 4H public-data scan only (no LLM, no orders)
```

The default Judge/copilot model is `openrouter:deepseek/deepseek-v4.1-flash-1214`
(a bare `deepseek/deepseek-v4.1-flash-1214` is normalized to the OpenRouter spec).
To run live Judge/chat calls, set `OPENROUTER_API_KEY`:

```bash
export OPENROUTER_API_KEY=...
export SIKA_JUDGE_MODEL=openrouter:deepseek/deepseek-v4.1-flash-1214
uv run sika-x7 cycle               # observe only unless promoted to L2 + --auto-execute
uv run sika-x7 cycle --auto-execute
```

Without a provider key, scan/status/chart routes still work; `/api/judge` and
`/api/chat` return `503 llm_unavailable` without leaking provider details.

Control plane (loopback only by default):

```bash
export SIKA_API_KEY=...            # if unset, a key is written to ~/.sika-x7/api_key (mode 600)
uv run sika-x7 serve               # http://127.0.0.1:8060
```

Open `http://127.0.0.1:8060/` and paste the API key into the **Key** dialog (kept in
`sessionStorage` for that tab only, never `localStorage`). The shell itself contains no
market data, positions, config or secrets; every data/action call sends `X-API-Key`.
The chart’s public Binance WebSocket feed is browser-direct public data; all other
market reads go through the authenticated, whitelisted `/api/market/*` routes.

## Telegram copilot

The same read-only SIKA copilot can chat through Telegram long polling. Set
`SIKA_TELEGRAM_BOT_TOKEN` and a numeric allowlist in `SIKA_TELEGRAM_CHAT_ID`
(comma-separated chat ids; groups use negative ids). The bot **ignores every other
chat**, refuses bot senders and non-text messages, and never logs or audits the
message text or token.

```bash
uv run sika-x7 telegram            # standalone bot (long polling)
uv run sika-x7 serve               # also starts polling when Telegram is configured
```

Run only one poller per bot token (`serve` with Telegram enabled, or standalone
`telegram`); a second poller gets a sanitized Telegram 409 warning and backs off.

Telegram has its own per-chat in-memory history (separate from the web copilot),
and a per-chat active chart defaulting to `BTCUSDT 4h`:

```text
/chart SOLUSDT 1h   switch active chart (also /chart SOL, /chart SOL/USDT 1h)
/chart              show active chart + timeframes
/tf 4h              change timeframe on the active chart
/smc                OB / FVG / EQH-EQL / BOS-CHoCH / premium-discount read
/rsi                RSI / MACD / Bollinger / VWAP / EMA / ATR / volume read
/flow               funding / OI / taker flow / long-short / depth proxy
/news [SYMBOL]      fundamental news / catalyst brief for the chart or a named coin
/status             active chart, model, mode, history turns
/clear              clear this chat's history (chart unchanged)
/reset              reset chart to BTCUSDT 4h and clear history
/help               command list
```

Any other text is sent to `AgentService.chat` with that chat’s chart symbol and
interval, so plain questions like “is price in discount?” or “what does RSI say?”
use the same closed-bar indicator/SMC snapshot, indicator memory and read-only
tools as the web copilot. Replies are HTML-escaped, split to Telegram size limits,
and retried as plain text if Telegram rejects formatting. Telegram 429
`retry_after` is respected; poll/API errors are logged sanitized (never the bot
URL/token). Chat/indicator memory writes and audit metadata (`channel: telegram`)
go through the same SQLite ledger as web chat.

## Fundamental news / why-is-it-moving

`fundamental_news` (copilot tool), `GET /api/market/fundamentals`, and Telegram
`/news [SYMBOL]` share one read-only analyzer. Ask SIKA e.g. *“What is driving SOL
right now?”* or *“Check fundamental news for BTC.”* The answer reports a compact
`CopilotBrief`: catalyst status (`official_confirmed`, `corroborated`, `single_source`,
`speculative`, `no_catalyst_found`, `degraded`), `trade_gate`
(`proceed`/`caution`/`avoid`), direction hint, speculation risk, hard risks, funding/OI
reading, source links with code-assigned tiers, and at most three truncated untrusted
headlines.

Safety properties preserved from the standalone analyzer:

- **SSRF-safe fetching:** HTTPS-only, port 443 only, no credentials, public-IP DNS
  validation per redirect hop, manual redirects, bounded response size/timeouts,
  HTML/XML content-type allowlist and XML DTD/ENTITY refusal.
- **Sanitization & injection drop:** control/bidi characters and HTML are stripped;
  prompt-injection/AI-targeting/order-command headlines are dropped from scoring and
  never enter the brief.
- **Quarantined reader:** the optional LLM reader has no tools, sees only sanitized
  truncated titles/snippets with delimiters, and must answer with an enum-only
  `Reading` schema. Code-built tiering and asymmetric merge rules keep code-detected
  hard risks and tier certainty caps authoritative.
- **Honest absence/degradation:** `no_catalyst_found` is reported only after the
  official Binance feed and at least one news provider answered; otherwise the brief
  is `degraded`. The main SIKA LLM never sees raw article text or raw provider errors.
- **Read-only:** no order placement or risk-limit mutation; audit entries record only
  metadata (`symbol`, `available`, `status`, `trade_gate`, `reason`).

## Voice (optional, read-only)

The Ask SIKA panel can take a microphone question and speak the answer back. The
simplest setup is **one Google AI Studio key** for both listening (Gemini Transcribe 1)
and talking (Gemini 3.8 Flash-Lite TTS); no GPU deployment is required. An optional
Kaggle GPU service (Whisper + Sema Sauti), Groq Whisper, and the Modal Chatterbox
endpoint remain available as alternatives.

```text
Browser mic -> POST /api/voice/chat (raw audio, X-API-Key)
  -> Gemini Transcribe 1, Kaggle Whisper, or Groq Whisper (server-side; audio transient)
  -> AgentService.chat (same tools/context/ledger as text chat; browser cannot inject chart JSON)
  -> optional Pidgin voice script -> Gemini TTS, Kaggle Sema Sauti, or Modal fallback
  -> markdown reply + inline WAV audio

Typed reply -> Speak button -> POST /api/tts {"text": "..."}
  -> short Pidgin voice script + mood -> Gemini/Kaggle/Modal TTS
  -> inline WAV audio only (no tools, no chat-history change)
```

Every assistant reply in the Ask SIKA panel has a **Speak** button; voice-note replies
get **Play** (and can be re-spoken). Speak reuses the same voice-script normalizer and
TTS provider server-side, so failed synthesis never hides the text reply.

Turn it on with a Google AI Studio API key (https://aistudio.google.com/apikey):

```bash
# .env
GEMINI_API_KEY=...
# Optional tuning
SIKA_GEMINI_STT_MODEL=gemini-transcribe-1
SIKA_GEMINI_TTS_MODEL=gemini-3.8-flash-lite-tts
SIKA_GEMINI_TTS_VOICE=Kore
SIKA_VOICE_STT_PROVIDER=auto        # auto | gemini | groq | kaggle | off
SIKA_VOICE_TTS_PROVIDER=auto        # auto | gemini | modal | kaggle | off
```

Provider selection:

- `auto` prefers Gemini when `GEMINI_API_KEY` is set, otherwise Groq for STT and
  Modal for TTS, falling back to `kaggle` when `SIKA_KAGGLE_SPEECH_URL` is set.
  Explicit `gemini` / `groq` / `modal` / `kaggle` forces one provider; `off`
  disables that side.
- Without any STT provider the mic returns `503 stt_unavailable`; without any TTS
  provider voice chat still works but returns no audio.
- Gemini Transcribe receives a compact SMC/Pidgin vocabulary hint by default
  (`CHoCH`, `BOS`, `FVG`, `VWAP`, `AKE`, etc.); override with
  `SIKA_GEMINI_STT_VOCABULARY` and optional `SIKA_GEMINI_STT_LANGUAGE_CODES`.
- Gemini TTS uses the mood presets (`hype`, `warn`, `chill`) via structured
  `speech_metadata.style`; set `SIKA_GEMINI_TTS_STYLE` to override all moods.
- AI Studio's free tier covers both models today; check current quotas and pricing
  on the Gemini API pricing page before relying on it in production.

### Kaggle GPU speech (optional)

A Kaggle notebook can expose Whisper large-v3-turbo (`/listen`) and
`travis-moore/sema-sauti-v1` (`/speak`) through an HTTPS tunnel such as a
Cloudflare Quick Tunnel. SIKA calls that service **server-side as an STT/TTS
provider only**; the existing `/api/voice/chat` and `/api/tts` routes stay the
sole entry points and `AgentService.chat` remains the brain.

```bash
# .env — explicit override because GEMINI_API_KEY may also be set
SIKA_KAGGLE_SPEECH_URL=https://<your-tunnel>.trycloudflare.com
SIKA_KAGGLE_SPEECH_KEY=            # optional; sent as X-Sika-Voice-Key
SIKA_VOICE_STT_PROVIDER=kaggle
SIKA_VOICE_TTS_PROVIDER=kaggle
SIKA_VOICE_STT_TIMEOUT_S=45        # optional; slow tunnels/GPU queues
SIKA_VOICE_TTS_TIMEOUT_S=120       # optional; max 120
```

- Endpoint contract: `GET /health`, `POST /listen` with JSON
  `{"audio_b64": "..."}` returning `{"text": "..."}`, and `POST /speak` with JSON
  `{"text": "...", "mood": "hype|warn|chill"}` returning `audio/wav`. The optional
  warm-up ping sends `{"text": "", "mood": "chill", "warmup": true}`.
- The URL/key stay in server env; `/api/voice/status` reports only provider/model
  metadata. The browser sends only audio (voice chat) or displayed reply text
  (`/api/tts`) plus the `X-API-Key`; it never sends arbitrary chart context.
- A Cloudflare Quick Tunnel URL is temporary and unauthenticated unless you add a
  shared-key check to the notebook. If the Kaggle session resets, update
  `SIKA_KAGGLE_SPEECH_URL` and restart SIKA; if the tunnel is down, STT/TTS return
  stable `stt_failed` / `tts_failed` errors and text chat still works.

### Alternatives (Groq + Modal)

```bash
export GROQ_API_KEY=...                # Groq Whisper STT
# Modal GPU TTS (optional; requires a Modal account):
modal secret create sika-voice SIKA_TTS_KEY=<shared-secret> [HF_TOKEN=<token>]
modal volume create sika-voice-refs    # optional: upload hype.wav / warn.wav / chill.wav
modal deploy modal_sika_voice.py
export SIKA_TTS_URL=https://<workspace>--sika-voice-speak.modal.run
export SIKA_TTS_KEY=<same-shared-secret>
# Force the non-Gemini path if you also have GEMINI_API_KEY set:
export SIKA_VOICE_STT_PROVIDER=groq
export SIKA_VOICE_TTS_PROVIDER=modal
```

The Modal app scales to zero, requires the shared `X-Sika-Voice-Key` header, caches
short phrases in memory, and supports a `warmup` ping that the UI sends on the first
mic click. Kaggle uses the same best-effort warm-up ping to check tunnel
reachability; Gemini needs no warm-up. Reference clips are optional; without them the
Modal model's built-in voice is used.

Safety and privacy:

- STT/TTS errors are reduced to stable codes (`stt_unavailable`, `stt_failed`,
  `empty_transcript`, `unsupported_audio_type`, `audio_too_large`,
  `tts_unavailable`, `tts_failed`, `empty_tts_text`); provider bodies,
  URLs and keys never reach the browser or logs (`httpx` request-URL INFO logs are
  suppressed by `VoiceService`).
- Audio is processed transiently: it is not written to SQLite, disk, audit payloads or
  chat history. Audit records only metadata (sizes, counts, provider, model, voice,
  mood, symbol). `/api/tts` writes a metadata-only `voice_tts` event and never stores
  the reply text or audio.
- Uploads are capped (10 MB default), voice and TTS requests each have their own
  per-minute counter (`SIKA_VOICE_RATE_LIMIT_PER_MIN`, 6/min default), and accepted
  types are limited to browser audio MIME types.
- The UI sends only the server-validated chart `symbol`/`interval`; it never sends
  arbitrary chart context. The speak request sends only the displayed reply text
  (`<=4000` chars) for synthesis; it never touches trading tools or chat history.
  The same `AgentService.chat` safety model applies.
- The voice script is best-effort: if the extra LLM call fails, a deterministic
  markdown-to-speech normalizer is used. The screen reply is never strict JSON.
- Spoken style is a Ghanaian co-trader at the desk, not a teacher: short Pidgin
  lines using "we / make we / chale / bossman", no Nigerian Pidgin, spoken
  check-ins at the end, no long decimals (`0.0006260` -> `six-two-six`,
  `VWAP` -> `V-wap`, `CHoCH` -> `choch`), trailing `o` kept attached (`No rush o!`),
  and `...` pauses kept inside one sentence. Scripts are compacted to at most
  3 sentences / 220 characters so the spoken reply stays punchy and low-latency.

**License note (Modal and Kaggle paths):** `travis-moore/sema-sauti-v1` is published as
`sema-internal` on Hugging Face. Confirm production rights before using it;
`modal_sika_voice.py` reads `SIKA_TTS_MODEL` so you can switch to an MIT-licensed
Chatterbox checkpoint. The Kaggle notebook loads the same `sema-sauti-v1` model. The
Google AI Studio path does not use this model.

## Security and safe deployment

- **Never commit `.env`, `.env.save`, databases, logs or notebooks.** The repository
  `.gitignore` covers them; run a secret scan before every push.
- Keep the control plane on **loopback**. For remote access, put it behind a TLS reverse
  proxy (Caddy/Nginx/Tailscale/WireGuard), set `SIKA_TLS_TERMINATED=1` and
  `SIKA_ALLOWED_HOSTS` explicitly. Non-loopback plaintext binds are refused unless the
  operator passes `--insecure-public`; that flag is not recommended.
- `SIKA_ADMIN_API_KEY` is separate from the normal `X-API-Key`. Autonomy evidence and
  promotion require `X-Admin-Key`; the server derives promotion metrics from the ledger
  and **ignores caller-supplied metrics**. Trade-control routes require a third
  `X-Trade-Key` (`SIKA_TRADE_CONTROL_KEY`); the read/chat key alone cannot close or
  flatten positions.
- Live trading is disabled unless `SIKA_MODE=live`, `SIKA_ALLOW_LIVE_TRADING=1`,
  `SIKA_ALLOW_LIVE_PROMOTION=1`, `SIKA_TESTNET_SIGNED_OFF=1`, and the autonomy ladder has
  individually reached L3/L4. Promotion is one level at a time.
- Chat/voice/TTS have daily budgets plus per-principal rate limits; JSON bodies are
  capped; voice uploads keep their existing byte cap.
- Responses include CSP, X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy,
  COOP/CORP and HSTS (when HTTPS). The terminal is zero-font-CDN.
- Report vulnerabilities privately using `SECURITY.md`, not a public issue.

## Configuration

| Env var | Default | Notes |
| --- | --- | --- |
| `SIKA_MODE` | `paper` | `paper`, `testnet`, or `live`. Live also requires `SIKA_ALLOW_LIVE_TRADING=1` and the L3/L4 gates. |
| `SIKA_DB` | `./sika_x7.db` | SQLite WAL database path |
| `SIKA_HOST` / `SIKA_PORT` | `127.0.0.1` / `8060` | Non-loopback bind needs `--allow-public` and TLS (`SIKA_TLS_TERMINATED=1`) or explicit `--insecure-public` |
| `SIKA_KEY_FILE` | `~/.sika-x7/api_key` | Generated key file (mode 600) when `SIKA_API_KEY` is unset |
| `SIKA_TLS_TERMINATED` | unset | Set `1` when a trusted reverse proxy terminates HTTPS |
| `SIKA_API_KEY` | random per session | Control-plane `X-API-Key`; compared with `secrets.compare_digest` |
| `SIKA_JUDGE_MODEL` | `openrouter:deepseek/deepseek-v4.1-flash-1214` | Judge + copilot model; bare slugs normalize to `openrouter:<slug>` |
| `SIKA_JUDGE_MAX_TOKENS` | `320` | Output token cap per Judge call (temperature 0) |
| `SIKA_CHAT_MAX_TOKENS` | `720` | Output token cap per copilot reply |
| `SIKA_CHAT_HISTORY_TURNS` | `6` | Copilot turns kept in memory (not persisted to SQLite) |
| `SIKA_CHAT_MAX_MESSAGE_CHARS` | `1200` | Max copilot user message length |
| `SIKA_FALLBACKS` | empty | Comma-separated `provider:model` list |
| `SIKA_RATE_LIMIT_PER_MIN` | `120` | Per-principal, per-process limit (static shell/health exempt) |
| `SIKA_ADMIN_API_KEY` | unset | Separate admin key for promotion evidence and admin-gated actions; unset disables promotion |
| `SIKA_TRADE_CONTROL_KEY` | unset | Separate `X-Trade-Key` required for cycle/approve/close/kill/reconcile; unset disables those routes |
| `SIKA_ALLOW_LIVE_TRADING` | `0` | Explicit live-mode startup gate |
| `SIKA_ALLOW_LIVE_PROMOTION` | `0` | Explicit L3/L4 promotion gate |
| `SIKA_TESTNET_SIGNED_OFF` | `0` | Operator attestation required for L3 evidence |
| `SIKA_AUDIT_HMAC_KEY` | unset | HMAC key for audit/decision chains (set before the first production DB) |
| `SIKA_ALLOWED_HOSTS` | loopback + testserver | Host allowlist for TrustedHostMiddleware |
| `SIKA_MAX_JSON_BODY_BYTES` | `262144` | JSON request-body ceiling (voice has its own cap) |
| `SIKA_LLM_DAILY_TOKEN_BUDGET` | `250000` | Daily chat token ceiling |
| `SIKA_VOICE_DAILY_REQUEST_BUDGET` | `100` | Daily STT request ceiling |
| `SIKA_TTS_DAILY_CHAR_BUDGET` | `20000` | Daily TTS character ceiling |
| `SIKA_PUBLIC_BASE_URL` | `https://fapi.binance.com` | Public data only, https required |
| `SIKA_FA_MODEL` | falls back to `SIKA_JUDGE_MODEL` | Optional quarantined enum-only news reader model; `off`/`heuristic` disables LLM reading (code/heuristic classifier still runs) |
| `SIKA_SEARXNG_URL` | unset | Optional trusted SearxNG instance URL; `ddgs` stays optional |
| `SIKA_FA_PROJECT_DOMAINS` | `{}` | JSON map `{asset: [official domains]}` for tier-0 project sources |
| `SIKA_TRADE_BASE_URL` | `https://testnet.binancefuture.com` | Trade-only key client; set `https://fapi.binance.com` only for live |
| `SIKA_TRADE_API_KEY` / `SIKA_TRADE_API_SECRET` | unset | Required only for testnet/live |
| `SIKA_TELEGRAM_BOT_TOKEN` / `SIKA_TELEGRAM_CHAT_ID` | unset | Interactive Telegram copilot (token + comma-separated numeric chat-id allowlist); also used by notifier |
| `SIKA_DISCORD_WEBHOOK_URL` | unset | Optional notifier |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY` / `GOOGLE_AI_STUDIO_API_KEY`) | unset | Google AI Studio key for Gemini voice STT + TTS; never sent to the browser |
| `SIKA_GEMINI_STT_MODEL` | `gemini-transcribe-1` | Gemini transcription model |
| `SIKA_GEMINI_TTS_MODEL` | `gemini-3.8-flash-lite-tts` | Gemini speech model |
| `SIKA_GEMINI_TTS_VOICE` / `SIKA_GEMINI_TTS_STYLE` | `Kore` / unset | Prebuilt voice and optional style override (otherwise mood presets) |
| `SIKA_GEMINI_STT_VOCABULARY` / `SIKA_GEMINI_STT_LANGUAGE_CODES` | built-in SMC/Pidgin terms / auto | Optional comma-separated transcription hints |
| `SIKA_GEMINI_API_BASE` | `https://generativelanguage.googleapis.com/v1beta` | Gemini Interactions API base (v1beta required for TTS) |
| `SIKA_VOICE_STT_PROVIDER` | `auto` | `auto`, `gemini`, `groq`, `kaggle`, or `off`; `auto` prefers Gemini, then Groq, then Kaggle |
| `SIKA_VOICE_TTS_PROVIDER` | `auto` | `auto`, `gemini`, `modal`, `kaggle`, or `off`; `auto` prefers Gemini, then Modal, then Kaggle |
| `GROQ_API_KEY` (or `SIKA_GROQ_API_KEY`) | unset | Alternative server-side Groq Whisper key for voice STT |
| `SIKA_GROQ_STT_MODEL` | `whisper-large-v3-turbo` | Groq transcription model |
| `SIKA_KAGGLE_SPEECH_URL` (or `KAGGLE_SPEECH_URL`) | unset | Optional HTTPS base URL for a Kaggle speech service exposing `/listen` (Whisper) and `/speak` (Sema Sauti); server-side only |
| `SIKA_KAGGLE_SPEECH_KEY` (or `KAGGLE_SPEECH_KEY`) | unset | Optional shared secret sent as `X-Sika-Voice-Key` to the Kaggle speech service (the Kaggle app must also enforce it) |
| `SIKA_TTS_URL` (or `MODAL_TTS_URL`) | unset | Alternative Modal TTS endpoint from `modal_sika_voice.py` |
| `SIKA_TTS_KEY` (or `TTS_SHARED_SECRET`) | unset | Shared secret sent as `X-Sika-Voice-Key` to the Modal endpoint |
| `SIKA_VOICE_SCRIPT_MODE` | `llm` | `llm` writes a short Pidgin voice script; `heuristic` summarizes the markdown reply |
| `SIKA_VOICE_STT_TIMEOUT_S` / `SIKA_VOICE_TTS_TIMEOUT_S` / `SIKA_VOICE_WARM_TIMEOUT_S` | `30` / `45` / `180` | Provider request timeouts (seconds; raise STT/TTS for slow Kaggle tunnels/GPU queues, max 120s for STT/TTS) |
| `SIKA_VOICE_MAX_UPLOAD_BYTES` / `SIKA_VOICE_MAX_TTS_BYTES` | `10000000` / `5000000` | Voice upload and TTS response caps |
| `SIKA_VOICE_RATE_LIMIT_PER_MIN` | `6` | Separate voice route rate limit |
| `SIKA_PAPER_EQUITY` | `10000` | Starting paper equity |

LLM credentials (`OPENROUTER_API_KEY`, etc.) are read by Pydantic AI's provider
adapter and never stored in the DB, logs, digests, or API responses.

## Control-plane API

All `/api/*` routes require `X-API-Key`. Docs/OpenAPI are disabled; there is no CORS
middleware and no `/api/fapi/*` proxy.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Static terminal UI shell (unauthenticated; no data/config/secrets) |
| GET | `/assets/avatar.png` | Static SIKA avatar asset (unauthenticated art only) |
| GET | `/health` | Unauthenticated liveness only |
| GET | `/api/status` | Mode, model, autonomy, ledger chain checks, open count |
| GET | `/api/radar/state` | Compact perception state, candidates, open positions |
| POST | `/api/scan` | Run a 4H scan (no LLM, no orders) |
| POST | `/api/judge` | Observe-only Judge for one symbol (`{"symbol":"SOLUSDT"}`) |
| POST | `/api/cycle` | Full cycle; `{"auto_execute":true}` respects autonomy level |
| POST | `/api/decisions/{id}/approve` | Approve an L1 pending decision |
| GET | `/api/positions` | Open positions |
| GET | `/api/lessons` | Candidate/active/expired lessons |
| GET | `/api/audit/verify` | Verify audit + decision hash chains |
| POST | `/api/kill` | Set kill switch, flatten all positions, demote one level |
| POST | `/api/reconcile` | Compare ledger vs exchange positions; mismatch flattens |
| POST | `/api/llm` | Validated model switch; demotes live to shadow paper on change |
| POST | `/api/chat` | Read-only LLM copilot reply (`{"message":"...","symbol":"SOLUSDT"}`) |
| GET | `/api/chat/history` | Bounded in-memory copilot transcript + current model |
| POST | `/api/chat/clear` | Clear the in-memory copilot transcript |
| GET | `/api/voice/status` | Whether STT/TTS are configured, provider/model/voice names, and upload/TTS size caps |
| POST | `/api/voice/warm` | Best-effort Kaggle/Modal TTS reachability or cold-start ping (shared voice rate limit) |
| POST | `/api/tts` | Speak a displayed reply (`{"text":"..."}`) -> short Pidgin script + mood -> inline WAV; separate TTS rate limit, no tools/chat mutation |
| POST | `/api/voice/chat` | Raw audio body (`audio/*`) -> Gemini/Kaggle/Groq STT -> same copilot -> optional TTS; `symbol`/`interval` query params only |
| POST | `/api/autonomy/promote` | Explicit confirmed promotion with metrics |
| GET | `/api/terminal/state` | Read-only terminal-UI state adapter (perception + ledger) |
| POST | `/api/terminal/scan` | Force a 4H scan and return terminal state |
| POST | `/api/terminal/close` | Close an open ledger position at server live price (`{"coin":"SOLUSDT"}`) |
| GET | `/api/market/klines` | Whitelisted klines view (`symbol`, `interval`, `limit`, `endTime`) |
| GET | `/api/market/snapshot` | Klines + ticker + premium + open interest for the chart |
| GET | `/api/market/open-interest` | Whitelisted open interest for one symbol |
| GET | `/api/market/indicators` | Closed-bar RSI/MACD/Bollinger/VWAP/EMA/ATR snapshot (`symbol`, `interval`); also records indicator memory |
| GET | `/api/market/structure` | Closed-bar SMC snapshot matching chart UI defaults: OBs, FVGs, EQH/EQL pools, last BOS/CHoCH, premium/discount zone (`symbol`, `interval`) |
| GET | `/api/market/positioning` | Public futures positioning/flow proxy (`symbol`, `period` ≤ 9 options) |
| GET | `/api/market/fundamentals` | Read-only fundamental catalyst/news brief (`symbol`, optional `move_pct`, `deep`); compact sources/headlines only, never raw article text |
| GET | `/api/memory/indicators` | Persisted closed-bar RSI/momentum memory + summary (`symbol`, `interval`, `limit`) |
| GET | `/api/market/movers` | Liquid USDT perpetual movers (>= $10M 24h volume) |

The terminal layer is deliberately narrower than the reference UI:

- No `/api/fapi/*`, generic market proxy, `/api/radar/config`,
  `/api/radar/positions/add`, or `/api/radar/positions/close` route exists.
- “Track” was replaced by **Judge** (observe-only `/api/judge`, `auto_execute=False`);
  positions can only be opened by the verified pipeline.
- Close sends only the coin; price, quantity and PnL are server-derived through
  `Executor.close_position` (client-supplied fields are rejected by the strict schema).
- The Config sheet is read-only: it displays immutable `Limits`/strategy state and never
  exposes or accepts Telegram/Discord tokens or risk-limit edits.
- The hardcoded 365d benchmark badge is removed; all radar/positions/journal values come
  from perception + ledger (unrealized PnL is labelled gross mark-to-market ex fees).
- The UI key is session-scoped (`sessionStorage`) and sent as `X-API-Key` on every own-API
  request; chart market polling is consolidated into one `/api/market/snapshot` call with
  short server-side TTL caches (`MarketData`) to stay inside the rate limit.
- The **Ask SIKA** copilot panel and Judge verdict modal use the avatar asset and the same
  model as the Judge. The copilot is read-only: it receives only compact `PatternDigest`
  facts (each digest guarded at `< 2 KB`) and read tools (chat prompt ~2.4 KB), cannot place/flatten orders, cannot change
  risk limits or the model, and does not see API keys. Chat history lives only in process
  memory; each exchange is audit-logged without the message text or secrets.
- The optional **Benjamin$ A+** chart overlay is client-side only (no order placement, no
  Python strategy hook) and requires six checks on a **closed** candle: VWAP side, VWAP
  pullback hold/rejection, strict taker-buy imbalance (`>55%` / `<45%`), strict MACD
  momentum turn (MACD beyond signal, rising/falling, histogram expanding), SMC location
  (long: discount plus demand OB/FVG or liquidity sweep with no active supply; short:
  premium plus supply OB/FVG or sweep with no active demand) and SMC structure (swing
  trend aligned with internal not opposite, or an internal reversal from discount demand
  / premium supply). Markers use closed bars only with an 8-bar cooldown per side; the
  checks row and `5/6` / `6/6` MTF pills preview the forming bar and A+ confirms only on
  close. Missing taker-buy data displays `Buy N/A` and fails the buy check rather than
  fabricating a percentage. It is a read-only confluence heuristic, not a guaranteed
  trade edge.
- Copilot-only tools now include `technical_indicators(symbol?, interval?)`,
  `indicator_memory(symbol?, interval?, limit?)`,
  `derivatives_positioning(symbol?, period?)` and `smc_structure(symbol?, interval?)`.
  The indicator engine mirrors the chart UI's
  `SikaCore` formulas (`emaTV`, `calcMACD`, Wilder `rsi`, `boll`, `calcATR`, `calcVWAP`)
  over **closed klines only**: the forming bar is dropped, duplicate open times keep the
  first row, MACD is withheld until its 34-bar warmup is complete, and every snapshot
  reports `as_of_ms`, `closed_at_ms`, `bars` and `source`. No raw candle/series is ever
  returned to the model; snapshots are scalar facts only.
- `derivatives_positioning` aggregates public Binance USD-M futures endpoints
  (`openInterestHist`, top-trader account/position ratios, global account ratio, taker
  buy/sell flow, `/fapi/v1/depth`) with 30s caching. It is explicitly a **cohort/flow
  positioning proxy**, not individual whale identification, on-chain flow or liquidation
  data; partial upstream failures are reported in `missing` instead of fabricated values.
- `smc_structure` is a direct port of the chart UI's `SikaCore.buildSmcContext`
  defaults (`sw=50`, `it=5`, `eq=3`, `eq_thr=0.12`, ATR RMA 200) and returns compact
  closed-bar structure: open order blocks (latest internal 6 + swing 3, with stream/dir/
  price zone/age), active FVGs (last 8), active EQH/EQL pools (last 4) + recent actual
  sweeps (reclaimed/rejected/broken), last BOS/CHoCH, swing high/low labels, premium/
  discount zone percentage and the UI reaction line. The preloaded chart snapshot is
  served without refetching; other symbols/timeframes load on demand. **Accuracy caveat:**
  the UI computes SMC over loaded candles including the live forming candle (and with
  optional user-customized lengths/layers), while SIKA parses 1000 klines and drops the
  forming bar, so levels can differ intrabar until the candle closes; snapshots label
  this (`closed_bars_only`, `source`, `note`).
- The UI auto-attaches the current chart symbol (`chart_symbol`), a compact BTC
  regime/trend/range summary and the scan state (age, counts, warnings); it is labelled as
  generated context so the model never claims the user "pasted" it. A cold radar is
  scanned once on the first chat request so replies do not start with empty regime data.
- `PatternDigest` carries closed-4H analytics for volume and range reasoning without raw
  candles: 24h/7d change, ATR%, 24h dollar volume (millions), relative volume vs 7d
  average and prior day, and 7d range position/width. These fields are excluded from the
  fingerprint, so memory keys stay stable across analytics upgrades.
- Assistant replies are rendered with a small escaped markdown formatter (bold, italic,
  inline code, lists, headings; raw HTML is escaped), with context chips, per-message
  copy buttons, a typing/long-first-scan status, and distinct error bubbles.
- Voice notes use the same `AgentService.chat` pipeline and in-memory history: the
  microphone captures 60s max, sends only `symbol`/`interval`, displays the transcript,
  and plays the optional spoken reply with a Play button fallback for autoplay blocks.

```bash
curl -s -H "X-API-Key: $SIKA_API_KEY" http://127.0.0.1:8060/api/status | jq
curl -s -X POST -H "X-API-Key: $SIKA_API_KEY" -H 'Content-Type: application/json' \
  -d '{"reason":"manual"}' http://127.0.0.1:8060/api/kill | jq
```

## Autonomy ladder

| Level | Meaning | Orders |
| --- | --- | --- |
| L0 | Observe | Judged/observed only; nothing executed |
| L1 | Paper manual | Entries become `PENDING_APPROVAL`; approve via API |
| L2 | Paper autonomous | Paper entries auto-execute after the risk gate |
| L3 | Live tiny | Live at 0.25× risk; requires testnet sign-off + separate trade key |
| L4 | Live scaled | Full risk; requires ≥ 50 live trades over ≥ 30 live days |

Promotion to L2+ requires `confirmed=true` plus: ≥ 50 paper trades, ≥ 30 samples,
`edge_lcb > 0`, zero reconciliation failures, non-stale data, drawdown within limit,
and no pending model change. Any model switch demotes live levels to L2 (shadow paper).
Reconciliation mismatch, kill, or manual demotion lowers the level automatically.

## Memory

- Every closed position updates `pattern_stats` atomically with the close.
- `edge_lcb = sum_r / (n + prior_n) − 1·SE` shrinks small samples toward zero.
- SKIP/WAIT decisions are logged with counterfactual slots for future evaluation.
- `Reflector` only creates lessons at `n ≥ 30` and `|edge_lcb| ≥ 0.05`; active lessons
  expire when their edge decays. Lessons are guidance text keyed by fingerprint, never
  risk-limit changes.
- **Indicator (RSI/MACD) memory** lives in SQLite table `indicator_memory`, uniquely keyed
  by `(symbol, interval, bar_ts)`. It is populated from closed bars whenever the UI asks
  for `/api/market/indicators` (chart load + 30s while open), when `/api/chat` runs for the
  chart symbol/timeframe, and when the copilot calls `technical_indicators` for another
  symbol/timeframe. Existing bar rows are never overwritten, so memory advances as each
  new bar closes and grows across every symbol/timeframe the trader explores; repeats are
  deduplicated. `indicator_memory` returns stored RSI/momentum stats (last/prev/1-bar and
  5-bar change, min/max/avg, recent compact bars, EMA trend) for the model, and
  `/api/memory/indicators` exposes the raw compact rows for inspection.

## Radar v1.2 reference parity (engine math)

The engine computations match the pasted BTC-Correlation 4H Live Radar v1.2
(ccxt/pandas) reference, `~/Music/sniper_v7/live_radar.py`:

- **Features:** EMA20/60 BTC regime; log-return 60-bar beta (clamped 0.3–2.5)
  and 10d/30d correlations; residual Z (6-bar residual sum divided by its
  42-bar rolling std, ddof=1); 7d residual return; ATR-14; 24h dollar volume;
  `last_5_resid` used by live Z. Parity is tested against the pasted pandas
  formulas and against `sika_x7.py` (all fields including `std_42`,
  `last_5_resid`, `c_7d`) to `rel=1e-12`.
- **Universe:** active USDT perpetual swaps minus the trad-fi blacklist, top 80
  by 24h quote volume, BTC always inserted, and open-position symbols appended
  via `extra_symbols` so they stay monitored outside the top N.
- **Data window:** closed 4H bars only; klines fetched with
  `startTime = current_4h_open − 40d` and `limit = 300`, sorted and
  deduplicated by bar open time (first wins).
- **Entries:** closed 4H residual Z only — BULL and `Z <= -1.5` → LONG; BEAR
  and `Z >= +1.5` → SHORT; CHOP produces no entries. Live/intrabar Z is shown
  for information only and can never create a candidate or close a trade.
- **Sizing:** `min((equity * risk_per_trade) / max(stop_dist, 0.015),
  equity * max_pos_leverage)` with `stop_dist = 3.5 * ATR / live_px`; the
  autonomy ladder applies `risk_scale` (1.0 paper L2, 0.25 live-tiny L3) and
  equity is the live paper/live account equity (default 10,000 USDT, same as
  the reference constant).
- **Positions:** PnL is `notional * ((live_px / entry_px - 1) * direction)`;
  stop/T.P./72h order and reason strings match the reference monitor.
- **Exits:** stop from the latest closed bar hi/lo and live price, closed 4H Z
  revert TP (`z_exit_thresh`), then the 72h time stop
  (`EXIT_72H_TIME_STOP`).
- **Terminal tables:** watchlist (`head(8)`) and uncorrelated radar (`head(6)`)
  use the same gates, sort keys and field rounding as the reference
  (`Limit_Px`/`Stop_Px` 5dp, `Notional$` whole dollars, `Qty` 3dp,
  watchlist `Live_Px` 4dp, uncorr `Vol($M)` whole millions, Z/corr/beta 2dp,
  7d/RS 1dp). The UI adds Live Z and funding context as display-only columns;
  signals are not truncated below the 200-symbol universe bound. The signal
  `Check` field carries the reference funding warnings plus pre-trade
  `STOP_BOUNDS`/`NO_SLOTS` safety hints.

Safety/execution hardening layered on top (deliberately not in the pasted
script): finite-value and duplicate-tag digest validation, 512-byte digest
budget, risk-gate stop/funding/leverage/confidence checks, entry-time-aware
exits, exchange reconciliation, WAL ledger hash chains, and API-key auth.
The executor's stop scan checks every post-entry bar (a missed monitor tick
cannot skip a stop) and ignores bars opened before entry; the terminal mirrors
the latest-bar reference rule with the same pre-entry guard.

## Fixes vs. the reference scripts

- **Entry-time lookahead fixed:** only bars whose open time is ≥ `entry_ts_ms` can
  trigger stop or Z-revert exits (`execute/executor.py::check_exit`).
- **Atomic storage:** SQLite WAL replaces `positions.json` / `radar_journal.csv`;
  multi-step writes (close + stat update) are transactional.
- **No hardcoded benchmark:** the `BENCHMARK_STATS` constant is dropped entirely.
- **No open surface:** `sika_x7.py`'s unauthenticated POST routes and `/api/fapi/*`
  proxy are not ported; the control plane binds loopback, requires an API key, rate
  limits requests, and disables docs.
- **Model resolver fixed:** `FallbackModel` receives resolved `Model` objects, not
  provider strings.
- **Immediate stop lifecycle:** entry → verify fill/slippage → reduce-only
  `STOP_MARKET (closePosition=true, workingType=MARK_PRICE)` → verify stop active;
  any failure flattens immediately. Reconciliation compares ledger vs exchange.
- **Judge cannot size trades:** sizing is Python-only from digest ATR stop and frozen limits.

## Verification & efficiency

**Computation accuracy.** The radar kernel is parity-tested at three levels:
(1) an embedded transcription of the pasted ccxt/pandas Radar v1.2 feature math
runs under a system Python with pandas+numpy (skipped if unavailable) and all
published features match to `rel=1e-12`; (2) primitive functions (`calc_ema`,
`calc_log_returns`, `window_pair_stats`, `calc_atr_14`) match
`~/Music/sniper_v7/sika_x7.py`; (3) the full `compute_coin_feature` output
through the reference `RadarEngine.full_scan()` matches on a synthetic market
(all 13 fields plus `last_5_resid`, `rel=1e-12`). Live Z is verified
algebraically against the stored residual window. Service-level tests cover the
40d/300-bar fetch window, closed-only Z candidates, open-position extras, and
sizing formula parity.

**Noise-free signal validation (before the LLM).**
- `PatternDigest` validators reject NaN/inf, correlations outside `[-1, 1]`, beta
  outside `[0.3, 2.5]`, stop distance outside `(0, 50]`, funding outside `[-2, 2]`,
  malformed symbols, lowercase/injected structure tags, and duplicate tags.
- `build_digest` rounds first, deduplicates tags, then derives the fingerprint from
  those exact rounded fields. `validate_digest` recomputes the fingerprint and
  rejects any mismatch at both the source and the Judge boundary (fail closed).
- Absurd residual z (`|z| > 8`) is rejected; candidate selection requires finite
  values, positive ATR/price, volume >= 30M, corr10/corr30 >= 0.65, beta >= 1.15, and
  `|z| >= 1.5` in the BTC regime direction. `candidate_funnel` exposes counts for
  every rejection reason in radar state (`low_volume`, `low_corr10`, `low_beta`,
  `non_finite`, `z_inside_band`, `chop_regime`, `symbol_already_open`).
- Judge rejects any `evidence` field that is not a digest field, and the risk gate
  re-checks everything in Python before any order.

**Token efficiency.**
- Digests are capped at 512 bytes; fixture digests are ~406 bytes (~101 tokens) including the compact volume/range analytics fields.
- Judge prompt including instructions is 586 bytes (~146 tokens) on the fixture.
- Output is capped at `SIKA_JUDGE_MAX_TOKENS` (default 320) with temperature 0,
  evidence <= 3 fields, reason <= 160 chars, structure tags <= 6, lessons <= 5,
  candidates <= 5 compact rows.
- `JudgeOutcome` records `input_tokens`, `output_tokens`, `requests`, `digest_bytes`
  and `prompt_bytes` for auditing actual spend.

**Scalability.**
- Radar scans are cached for `scan_cache_s` (default 60s; `force=True` bypasses) so
  repeated cycles do not refetch candles; kline fetches use a bounded
  `max_workers` pool with per-symbol failure isolation.
- SQLite WAL + `busy_timeout=5000` + indexes on decisions `(symbol, ts_ms)`,
  positions `(fingerprint, status)`, and audit `ts_ms`.
- Perception talks to a `MarketClient` protocol, so venues/fixtures are pluggable;
  symbols are universe-ranked dynamically with a configurable `top_n_coins` and
  `symbol_limit`.

## Tests

```bash
uv run pytest -v
```

Offline test suite covers kernel parity with the pandas reference and
`sika_x7.py`, service scan parity (fetch window, extras, closed-only Z), sizing
formula parity, digest guard, SMC tags, closed-bar indicator formula parity with the
UI `SikaCore` JS (RSI/MACD/Bollinger/EMA/ATR/VWAP), SIGNALS confluence-edge
regression (persisted all-features state renders candles without `rvol` ReferenceErrors),
chart SMC structure parity against
the UI `SikaCore.buildSmcContext` JS (including a Node parity test when Node is
installed; closed-bar causality, OB/FVG/EQH/EQL/sweep output, bounded payload, tool/API
wiring), indicator-memory persistence/dedupe/growth, positioning proxy partial-failure
handling, Benjamin$ A+ closed-bar-only markers/forming preview, SMC location and
structure gating (counter-trend, premium long, discount short and opposing-zone blocks),
strict MACD equality, null taker-buy safety, 8-bar cooldown and UI copy/static wiring,
fundamental-news security/SSRF/XML/sanitization/injection-drop, source
tiering and asymmetric reader-merge rules, catalyst statuses and compact brief
redaction, copilot tool/API/Telegram `/news` wiring, voice STT/TTS adapter validation,
speech normalization, voice-script fallback/typed output, Gemini and Kaggle
`/listen`/`/speak` adapter payloads/error mapping/timeouts, Kaggle provider selection
and env config, authenticated voice/TTS route roundtrips with metadata-only audit and
no URL/secret leakage, no unauthenticated browser-chart-context bypass route, and
voice UI/Modal scaffold checks,
sizing/risk gate, ledger hash chains and tamper detection, memory math, reflector,
autonomy gates, executor happy paths and failure injection (stop reject, slippage,
kill flatten, reconciliation mismatch), Judge validation with Pydantic AI `TestModel`,
FastAPI auth/rate limit/cycle/kill, an end-to-end paper pipeline, and the terminal UI
layer (static-shell hard-rule checks, terminal adapter finite/secret-free output,
market-data whitelist/validation/cache, observe-only Judge, and server-priced manual
close rejecting client-supplied price fields).

## Personal-trader speech layer

SIKA can speak like a calm Ghanaian desk partner instead of a generic newsreader:

- **Language**: `gh_english` (default) or `gh_pidgin`
- **Depth**: `beginner` (default, plain-language) or `pro`
- **Voice**: reference clips from `sika_speech/refs` (`male`, optional `male_alt`/`female`)
- **Tone**: `steady`, `focused`, or `caution`
- **Auto-Speak**: optional read-aloud of every text reply
- **Barge-in**: starting the mic or sending a message immediately stops current audio
- **Transcription**: `google/chirp-3` via OpenRouter's `/api/v1/audio/transcriptions`
  endpoint (`SIKA_VOICE_STT_PROVIDER=openrouter`, `OPENROUTER_API_KEY`). Set
  `SIKA_OPENROUTER_STT_MODEL=google/chirp-3` to override. Repeating hallucination
  loops such as “Hello everyone…” are rejected before they reach the chat box.

Reference clips are trimmed to 10-second best-energy windows from the owner-provided
samples in `sika_speech/` and are not committed to Git. The backend sends the selected
reference with each personal TTS call as `audio_prompt_b64`; deploy `sika_speech_worker.py`
to consume it (older workers ignore the extra field and fall back to their built-in voice). The GPU worker
`sika_speech_worker.py` uses the locked preset (`exaggeration=0.75`, `cfg_weight=0.40`,
`temperature=0.85`), the sentence-chunk anti-cutoff logic, and both `/listen` and
`/speak`. Point `SIKA_SPEECH_URL` at it, or change it live from **Settings → Speech
Server** (`POST /api/sika/config`, admin key required).

New personal speech endpoints (all authenticated):

| Route | Purpose |
| --- | --- |
| `GET /api/sika/status` | voices, languages, depths, providers, configured state |
| `POST /api/sika/config` | change the Kaggle/Vast/Modal speech URL at runtime |
| `POST /api/sika/warmup` | best-effort worker warm-up |
| `POST /api/sika/stt` | audio upload → transcript |
| `POST /api/sika/tts` | text → personal-trader voice audio |
| `POST /api/sika/converse` | audio or text → screen markdown + voice script + audio |

The legacy `/api/voice/*`, `/api/tts`, and `/api/chat` routes remain backward-compatible.

## `btc_lord` shared media card (`#benBar`)

One card in the deck hosts three surfaces behind the **Flag · Videos · Music** tabs:

- **Flag (idle):** GPU WebGL Ghana-flag cloth shader (SDF 5-pointed star, anti-aliased stripes, 4-layer wave heightfield + 3D lighting; vector 2D fallback if WebGL is unavailable) with the `btc_lord` mascot, `sika_x7` brand stack, live mood glow and tap-to-hop quotes.
- **Videos:** YouTube Video Pulse desk feed (Desk / Live / Briefs), hybrid YouTube search, optional **⚡ +Tavily** web-intel box, inline `youtube-nocookie` player and thumbnail grid.
- **Music:** trading music player with Lofi / Highlife / Afrobeats / Amapiano / Gospel / Jazz stations, free-text search, queue + prev/next/pause/stop.

`btc_lord` starts media from chat: a music request attaches `music` to the `/api/chat` (or `/api/voice/chat`) response and auto-opens Music on the first track; a video request attaches `videos` and auto-opens the video grid. Media hooks are intent-gated and never break chat.

Manual image control (gear ⚙): drag-and-drop or pick a `btc_lord` image (white backgrounds are auto-cut out; transparent PNGs kept as-is), or replace the whole card background. Persisted per browser in `localStorage`; reset buttons restore defaults. Default mascot art ships at `GET /assets/btc_lord.png` (404 → avatar → built-in SVG).

| Route | Purpose |
| --- | --- |
| `GET /api/video/status` | provider configured flags, daily YouTube quota usage, stations |
| `GET /api/video/feed?mode=all\|live\|brief&limit=12` | cached desk feed |
| `POST /api/video/refresh` | refresh the desk feed (rate-limited) |
| `POST /api/video/search` | YouTube search + optional Tavily (`fire_tavily`) |
| `POST /api/video/music` | trading music search (YouTube category 10, 12h cache, Tavily fallback) |

Optional env: `YOUTUBE_API_KEY` (or `SIKA_YOUTUBE_API_KEY`), `YT_MAX_DAILY_SEARCH=40`, `SIKA_VIDEO_DB` (default `video_pulse.db` beside `SIKA_DB`), `SIKA_VIDEO_WARMUP=1`, `TAVILY_API_KEY`. Without keys the panes show a readable setup hint and return `ok:false` instead of failing. CSP allows `frame-src` for `youtube-nocookie.com` / `youtube.com` and `img-src` for `i.ytimg.com` / `img.youtube.com`; inline scripts stay hash-pinned.

## TA Studio + Booking Codes

A hidden-by-default **TA** tab now sits beside **SMC** and **FOOTPRINT** in the center card.

- Desktop/tablet (`>680px`): opens a 48px vertical drawing rail beside the chart plus quick actions in the center card.
- Phone (`<=680px`): the rail becomes a horizontal tool strip below the chart.
- Drawings persist per symbol in `localStorage` and stay visible over both candles and footprint bars.
- Booking Codes (`Code` button / `Alt+B`): create shareable `SX7-XXXXXX` codes, copy share links, copy offline `SX71.` portable codes, or load codes by **Replace** / **Merge**.
- Server routes (all require `X-API-Key`):
  - `POST /api/ta/bookings` — create booking code
  - `GET /api/ta/bookings` — recent bookings
  - `GET /api/ta/bookings/{code}` — fetch booking (integrity checked)
  - `POST /api/ta/unpack` — decode offline `SX71.` portable code
- Bookings are stored in `ta_bookings.db` beside `SIKA_DB` (override with `SIKA_TA_BOOKING_DB`); payloads are size-capped, validated, checksummed and rendered with `textContent` to prevent XSS.

## 3rd Eye pre-4h surge/dump scanner

An independent intra-bar scanner lives beside Risk Intel as the **3rd Eye** tab (`GET /api/third-eye`). It scans live 5m bars across liquid perps + top 24h movers + the active chart symbol to catch surges/dumps before the 4h candle closes (e.g. HOMEUSDT +97% inside a forming 4h bar). It does **not** change the 4h Market Weather / News Gate / X-Ray calculations.

## Live price in SIKA analysis

Every SIKA analysis (web chat, voice, Telegram) now receives `chart_brief.live_price` from the live ticker plus `live_chg_1bar_pct`, `live_chg_24h_pct`, and forming-bar OHLC. The web client also sends its live `meta.last` price with `/api/chat`. The model is instructed to treat `live_price` as current price and `last_close` only as the last closed candle.

## Telegram bot — btc_lord

- Display name set to **`btc_lord`** via Telegram `setMyName` on startup (username itself remains BotFather-managed).
- **Voice notes in/out**: OGG/Opus voice notes are downloaded, transcribed with the configured STT (OpenRouter `google/chirp-3`), answered by btc_lord, and replied to with a synthesized OGG/Opus voice note (ffmpeg via `imageio-ffmpeg`).
- **All coins**: `/chart SYMBOL [TF]` resolves across all Binance USD-M perpetuals (including `PEPE → 1000PEPEUSDT`-style aliases), `/coins [search]` searches the full directory, and `/spike [SYMBOL]` runs the 3rd Eye scanner from Telegram.

## Not yet built (next increments)

- Walk-forward benchmark job with fees/funding/slippage (the constant is gone, no
  replacement metric job yet).
- Testnet/live integration run against real Binance endpoints (client exists; offline
  tests use `PaperExchange`), plus symbol step/tick rounding from `exchangeInfo`.
- Parameter challenger/shadow evaluation (lessons/reflection and autonomy exist;
  strategy parameter promotion needs an evaluator).
- Background 24/7 scheduler loop (the terminal UI refreshes via polling; no autonomous
  cron/worker loop runs cycles yet).
- Live voice deployment: the local workspace can use the optional Kaggle GPU speech
  service via a temporary `trycloudflare.com` tunnel (`SIKA_KAGGLE_SPEECH_URL` stays in
  server `.env` and is never sent to the browser). If the Kaggle session resets, update
  that URL and restart SIKA; if the tunnel is down, STT/TTS fail cleanly and text chat
  still works. Gemini remains one env switch away; Groq/Modal credentials are optional.
- Ghanaian Pidgin Whisper fine-tune on Kaggle: ship with Groq first, collect consented
  real voice notes + SMC terminology, then train/evaluate with speaker-disjoint splits
  and WER on `CHoCH`, `BOS`, `FVG`, `EQH/EQL`, `VWAP`, `AKE`, etc.
