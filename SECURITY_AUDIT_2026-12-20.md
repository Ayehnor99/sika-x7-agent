# SIKA-X7 — Security Audit & GitHub Release Readiness Review

> **Remediation update (2026-12-20):** The release-blocking and high-priority findings
> in this report have been remediated in the working tree. See
> `SECURITY_REMEDIATION_2026-12-20.md` for the fix status, verification results and
> remaining operator actions (provider-key rotation, TLS deployment, license choice).

**Document ID:** SIKA-SEC-2026-12-20  
**Classification:** Confidential — internal engineering and release management  
**Audit date:** 20 December 2026 (local) / 21 December 2026 UTC tooling run  
**Target:** `sika-x7-agent` working tree, FastAPI control plane + browser terminal  
**State reviewed:** Uncommitted working tree (no `.git` repository present yet)  
**Audit type:** Source-assisted application security review, dependency audit, secret scan, live loopback black-box validation  
**Target standard:** OWASP ASVS 5.0 Level 2, OWASP Top 10 2021, NIST SSDF, ISO/IEC 27001-aligned engineering controls

---

## 1. Executive Summary

The application has a solid security foundation for a single-user, loopback-first trading terminal: a random API key compared in constant time, strict Pydantic validation, disabled OpenAPI/docs, no CORS, no generic exchange proxy, server-side close pricing, read-only LLM tools, and bounded voice uploads. The current locked Python dependency set returned **no known vulnerabilities** in `pip-audit`.

However, **the repository is not safe to publish or to run with live trading enabled yet**.

### Release-blocking findings

1. **A populated secret backup exists at `.env.save` and is not ignored by Git.** It contains the names and likely live values for multiple provider credentials, including OpenRouter, Gemini, and Telegram bot credentials. A normal `git add .` would publish them.
2. **`POST /api/autonomy/promote` trusts metrics supplied by the caller.** A caller who already has the API key can fabricate paper/live performance evidence and promote the system to **L4 live scaled**, then call `/api/cycle` with `auto_execute=true`.
3. **One static API key grants every capability** — read data, spend LLM/voice money, kill the system, approve/close positions, switch models, and promote autonomy — with no scopes, rotation, expiry, or second factor.
4. **The global rate limiter is unauthenticated and process-wide.** An attacker who sends 120 requests to the public UI or `/health` per minute can lock out all legitimate users and risk controls.
5. **Public binding is plaintext HTTP.** `--allow-public` only confirms intent; it does not require TLS. API keys, chat, positions, and trading actions would cross the network in clear text.

### Verdict

> **DO NOT PUSH TO GITHUB AND DO NOT ENABLE `SIKA_MODE=live` UNTIL SEC-001 AND SEC-002 ARE REMEDIATED.**  
> Rotate every credential in `.env` and `.env.save` **before** creating the first commit. Treat all values in those files as compromised.

---

## 2. Scope and Method

### In scope
- Python application: `src/sika_x7_agent/**` (~16,217 LOC Python)
- Browser terminal: `src/sika_x7_agent/api/static/sika_x7_ui.html` (~5,409 lines)
- Tests: `tests/**` (~9,932 LOC)
- Configuration and packaging: `pyproject.toml`, `uv.lock`, `.env`, `.env.example`, `.gitignore`, `README.md`
- Deployment entry points: `sika-x7 serve`, Uvicorn bind/host handling
- Outbound integrations: Binance public/trade REST, OpenRouter/LLM, Gemini, Groq, Tavily, Telegram, Discord, optional Kaggle/Modal speech

### Out of scope
- Full external penetration test
- Live-money order execution tests
- Binance/OpenRouter/Gemini provider-side security
- Mobile OS compromise, malicious browser extensions, or physical access
- Social engineering and insider threats
- Availability testing against the production ISP/edge

### Method
- Manual data-flow and trust-boundary review
- Route/auth matrix review (45 routes)
- Frontend sink review (`innerHTML`, `textContent`, `sessionStorage`, WebSocket origins)
- Secret-pattern scan across the working tree
- `bandit 1.9.4` static analysis
- `pip-audit 2.10.1` against `uv.lock`
- Headless Chromium black-box validation against loopback only
- Passed full project test suite during review

### Important assumptions
This report assumes the intended deployment is a **single-user localhost desktop/Termux terminal**. If the service is ever exposed to a LAN, the internet, or multiple users, several Medium findings become High.

---

## 3. Risk Register

CVSS scores are indicative v3.1 values for the default deployment and are shown to support prioritisation, not as a substitute for context.

| ID | Severity | CVSS | Finding | Primary evidence |
|---|---|---:|---|---|
| SEC-001 | **Critical** | 9.1 | Client-supplied metrics can promote the system to live L3/L4 | `api/app.py` `promote()`, `autonomy/ladder.py` |
| SEC-002 | **Critical** | 9.1 | Live secrets in unignored `.env.save`; push would leak them | `.env.save`, `.gitignore` |
| SEC-003 | High | 8.8 | One shared bearer key owns every privileged action; stored in `sessionStorage` | `api/app.py` `auth()`, UI key modal |
| SEC-004 | High | 7.5 | Global rate limit can be exhausted by unauthenticated requests | `api/app.py` rate-limit middleware |
| SEC-005 | High | 8.1 | Plaintext HTTP when publicly bound; no TLS/HSTS enforcement | `cli.py`, Uvicorn startup |
| SEC-006 | High | 6.1 | Missing CSP/security headers; inline scripts increase XSS blast radius | `api/app.py`, UI `<head>` |
| SEC-007 | High | 7.1 | Chat/voice/TTS cost abuse and no per-principal budget | `/api/chat`, `/api/voice/*`, `/api/tts` |
| SEC-008 | Medium | 6.5 | Audit/decision chains are unkeyed SHA-256; local DB write can rewrite history | `memory/ledger.py` |
| SEC-009 | Medium | 5.5 | Operational SQLite/logs/notebooks are not ignored and some are world-readable | `data/`, `.run/`, `.gitignore` |
| SEC-010 | Medium | 5.3 | Untrusted RSS/XML parsed with `xml.etree.ElementTree` | `fundamentals.py`, `news_catalyst_tool.py` |
| SEC-011 | Medium | 6.5 | No global request-body limit; only voice has an explicit cap | `api/app.py` |
| SEC-012 | Medium | 4.3 | External Google Fonts request; no SRI; privacy and CSP complexity | UI lines 506–507 |
| SEC-013 | Medium | 5.5 | Generated API key is printed to stderr and may be captured in logs | `cli.py` |
| SEC-014 | Medium | 5.0 | No CI security gates, secret scanning, SBOM, or dependency automation | `.github/` absent |
| SEC-015 | Low | 4.9 | Any key holder can switch the LLM to any accepted model | `/api/llm`, `switch_model()` |
| SEC-016 | Low | 3.7 | Trade-client errors include up to 300 chars of raw exchange response | `clients/binance_trade.py` |
| SEC-017 | Low | 7.5 if exposed | Standalone v1.5 server has no authentication if bound publicly | `Projects/sika_x7_can_talk/sika_x7_v1_5.py` |
| SEC-018 | Low/Info | 2.0 | Bandit SHA-1 and SQL warnings are non-exploitable false positives | `news_catalyst_tool.py`, `risk_intel.py` |
| SEC-019 | Low | 0.0 | No `LICENSE`, `SECURITY.md`, SBOM, or incident runbook | repository metadata |
| SEC-020 | Low | 3.5 | Provider URLs are configuration-controlled; scheme/host hardening is partial | `voice.py`, `api/notify.py` |

### Pre-remediation risk posture

| Category | Assessment |
|---|---|
| Confidentiality | **Critical** while `.env.save` is in the tree; otherwise Medium |
| Integrity of trading controls | **Critical** because promotion evidence is caller-controlled |
| Availability | High due to global limiter and unauthenticated static/health requests |
| Money / provider billing | High through live promotion and unmetered LLM/voice usage |
| Supply chain | Medium; locked dependencies clean today, but no CI gates |

---

## 4. Critical Findings

### SEC-001 — Client-controlled autonomy promotion can unlock live trading

**Severity:** Critical  
**CWE:** CWE-602 Client-Side Enforcement of Server-Side Security; CWE-863 Incorrect Authorization  
**Affected:** `src/sika_x7_agent/api/app.py` (`PromoteBody`, `POST /api/autonomy/promote`), `src/sika_x7_agent/autonomy/ladder.py`

`PromoteBody` accepts a complete `PromotionMetrics` object from the caller:

```python
class PromoteBody(Strict):
    to_level: int = Field(ge=0, le=4)
    confirmed: bool = False
    metrics: PromotionMetrics = Field(default_factory=PromotionMetrics)
```

The route passes those metrics directly into the ladder:

```python
ok, reasons = service.autonomy.promote(
    body.to_level, body.metrics, confirmed=body.confirmed
)
```

The ladder correctly checks thresholds, but every value is attacker-supplied:

- `paper_trades`
- `samples`
- `edge_lcb`
- `max_drawdown_pct`
- `recon_failures`
- `testnet_signed_off`
- `separate_trade_key`
- `live_trades`
- `live_days`

**Attack chain**

1. Obtain the control-plane key (stolen `sessionStorage`, log capture, shared paste, or XSS).
2. Send one authenticated request with fabricated metrics and `confirmed: true`.
3. Promote from L0/L1 to L2, then L3, then L4 with three requests.
4. If `SIKA_MODE=live` and trade credentials are configured, call `/api/cycle` with `auto_execute=true`.
5. The system can now place real orders at full risk with no genuine evidence, no second factor, and no server-side verification.

**Impact**

- Unauthorized live orders and capital loss.
- Complete bypass of the autonomy safety ladder.
- Misleading audit trail: the promoted metrics are stored in `_meta`, but they are not independently verified.
- Reputational and regulatory damage if presented as “risk-controlled autonomy.”

**Required remediation**

1. **Never trust promotion metrics from HTTP.** Derive them from the ledger, execution records, audit chain, and exchange/account reconciliation:
   ```python
   metrics = service.autonomy.derive_metrics_from_ledger()
   ```
2. Remove `metrics` from the public request model entirely, or ignore it and log a warning.
3. Require a **separate admin credential** (distinct from the read/chat key) for promotion and live actions.
4. Gate L3/L4 behind all of:
   - `SIKA_ALLOW_LIVE_PROMOTION=1` set on the host,
   - a second explicit confirmation from a local CLI or OS prompt,
   - a short-lived one-time promotion nonce,
   - a successful reconciliation with no failures.
5. Restrict `SIKA_MODE=live` to a dedicated trade-only key with IP allowlisting and no withdrawal permissions.
6. Add automatic demotion and a kill switch that cannot be disabled through the same bearer token.

**Verification test**

Add a regression test proving that `/api/autonomy/promote` rejects or ignores fabricated metrics and cannot reach L3/L4 unless server-derived evidence exists and the admin gate is satisfied.

---

### SEC-002 — Live secrets in `.env.save` are not ignored by Git

**Severity:** Critical (if pushed or shared)  
**CWE:** CWE-798 Use of Hard-coded Credentials; CWE-540 Information Exposure Through Source Code  
**Affected:** `.env`, `.env.save`, `.gitignore`

The working tree contains:

- `.env` (mode `0600`, ignored by `.gitignore`)
- `.env.save` (mode `0600`, **not ignored**)
- `.env.example` (placeholder documentation, acceptable)

A pattern scan confirmed live-format credential material in both `.env` and `.env.save`. The scan did not reproduce values. `.env.save` contains populated slots for provider credentials including:

- `SIKA_API_KEY`
- `OPENROUTER_API_KEY`
- `GEMINI_API_KEY`
- `SIKA_TELEGRAM_BOT_TOKEN`
- `TAVILY_API_KEY`
- `YOUTUBE_API_KEY`
- `SIKA_DISCORD_WEBHOOK_URL`
- `SIKA_TRADE_API_KEY` / `SIKA_TRADE_API_SECRET` (verify whether populated)

At least three matched known credential formats for OpenRouter, Gemini, and Telegram. The current `.gitignore` excludes `.env` but **not** `.env.save`, `.env.*`, `.run/`, `data/*.sqlite`, notebooks, or `.ipynb_checkpoints`.

**Impact**

A public GitHub push would expose:

- Paid LLM/provider accounts to billing theft.
- The Telegram bot token to hijacking and impersonation.
- Tavily/YouTube quotas to abuse.
- Binance trade credentials if populated, enabling unauthorized orders if key permissions/IP rules are weak.
- The control-plane API key, allowing immediate access to promote/kill/cycle endpoints.

**Immediate actions — before `git init`**

1. Move `.env` and `.env.save` outside the repository, e.g. to a password manager or system credential store.
2. **Rotate every populated secret**, not only the three formats detected:
   - OpenRouter key
   - Gemini key
   - Telegram bot token — revoke via BotFather
   - Tavily key
   - YouTube key
   - Discord webhook URL — regenerate
   - Any Binance trade API key/secret — delete and recreate with IP allowlist
   - `SIKA_API_KEY` — generate a new random value
3. Replace `.gitignore` with the block in Appendix B.
4. Run secret scanning before the first commit:
   ```bash
   uvx gitleaks detect --no-git --source . --redact
   uvx detect-secrets scan --all-files --exclude-files '^\.venv/' --exclude-files '^\.git/'
   git check-ignore -v .env .env.save .run data
   ```
5. Verify the first commit contains no `.env*` except `.env.example`, no `*.db`, no `*.sqlite*`, no logs, no notebooks.
6. Enable GitHub **push protection** and secret scanning after the repository exists.

There is currently no Git history, which is good news: if no other copy has been pushed, a clean first commit prevents historical exposure. If a backup or archive of this tree already exists publicly, treat the secrets as already leaked and rotate immediately.

---

## 5. High Findings

### SEC-003 — One shared bearer key grants every capability

**Severity:** High  
**CWE:** CWE-269 Improper Privilege Management; CWE-522 Insufficiently Protected Credentials

Every `/api/*` route uses the same `auth()` dependency and the same `X-API-Key`. That key can:

- spend LLM and voice credits,
- read positions, chat history, risk, and market data,
- approve and close positions,
- kill the system,
- switch models,
- promote autonomy to live trading,
- trigger scans and cycles.

The key lives in browser `sessionStorage`, which is readable by any same-origin script and browser extensions. The UI has no CSP and relies heavily on inline scripts and `innerHTML`. A single XSS regression therefore becomes full control-plane compromise.

**Remediation**

- Split credentials into at least:
  - `read` key: market/risk/status,
  - `chat` key: LLM/voice with quotas,
  - `trade` key: approve/close/cycle,
  - `admin` key: promote/kill/model switch.
- Add key IDs and per-key hashes, expiry, revocation, and last-used metadata.
- Prefer short-lived device tokens or WebAuthn/passkey for admin actions.
- Never store the admin key in the same browser session as the chart UI.
- Add re-authentication for L3/L4 promotion and live order controls.

### SEC-004 — Global unauthenticated rate limit can lock out risk controls

**Severity:** High  
**CWE:** CWE-770 Allocation of Resources Without Limits or Throttling; CWE-799 Improper Control of Interaction Frequency  
**Affected:** `api/app.py` rate-limit middleware

The middleware is a single in-memory deque, applies to every request, including `/`, `/health`, and `/assets/avatar.png`, and is not keyed by IP or API key:

```python
if len(hits) >= limit:
    return JSONResponse(status_code=429, ...)
```

Consequences:

- An unauthenticated attacker can send slightly more than `SIKA_RATE_LIMIT_PER_MIN` requests per minute to the public shell and block all legitimate users.
- During an incident, the operator may be unable to reach `/api/kill` or `/api/terminal/close`.
- The limiter is per process; multiple Uvicorn workers each maintain independent buckets.
- There is no `Retry-After`, no distinction between expensive routes, and no per-key budget.

**Remediation**

- Rate-limit by `(scope, client_ip, key_id)` and exclude static assets and `/health`.
- Add separate buckets for `/api/chat` (e.g. 10/min), `/api/voice/*` (3/min), `/api/tts` (3/min), `/api/cycle` and `/api/scan` (1–2/min), `/api/autonomy/promote` (1/hour).
- Use Redis or a shared store for multi-worker deployments.
- Return `429` with `Retry-After`.
- Reserve a localhost or signed admin bypass for emergency kill/close operations.

### SEC-005 — Public binding is plaintext HTTP

**Severity:** High when bound beyond loopback  
**CWE:** CWE-319 Cleartext Transmission of Sensitive Information  
**Affected:** `cli.py`, Uvicorn startup, README deployment guidance

The service starts Uvicorn over HTTP. The `--allow-public` flag prevents accidental non-loopback binds, which is a good guard, but it does not enforce TLS. If an operator uses `--allow-public` without a reverse proxy:

- API keys travel in clear text.
- Chat, positions, risk, audio, and trade actions are exposed to network interception.
- There is no HSTS to prevent downgrade.

**Remediation**

- Bind Uvicorn only to `127.0.0.1` and publish through Caddy/Nginx/Traefik with TLS.
- Reject or warn on non-loopback binds unless `SIKA_TLS_TERMINATED=1`.
- Add HSTS only on HTTPS responses.
- Document that live trading must never be enabled over plaintext HTTP.
- Consider mTLS or WireGuard/Tailscale for remote single-user access instead of exposing the port.

### SEC-006 — Missing security headers and CSP; inline-script blast radius

**Severity:** High (defence-in-depth failure)  
**CWE:** CWE-693 Protection Mechanism Failure; CWE-1021 Improper Restriction of Rendered UI Layers

No `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, COOP, CORP, or HSTS headers are set. The terminal also uses:

- inline `<script>` blocks,
- an inline `onload` attribute on the Google Fonts link,
- many `innerHTML` sinks,
- `sessionStorage` for the API key.

The frontend does escape markdown and most external fields, and no direct exploitable XSS was identified in this review. But the current posture makes any future escaping regression immediately credential-theft-level. There is also no clickjacking protection.

**Remediation**

- Add a security-headers middleware with the headers in Appendix C.
- Move inline scripts to a static JS asset and apply a nonce/hash CSP.
- Remove the inline `onload` attribute.
- Keep `frame-ancestors 'none'` and `X-Frame-Options: DENY`.
- Add `Permissions-Policy: microphone=(self), camera=(), geolocation=()`.
- Add regression tests for headers and CSP on `/` and `/api/*`.
- Do not introduce `Access-Control-Allow-Origin: *`. Same-origin-only is correct.

### SEC-007 — LLM/voice/TTS cost abuse and missing per-principal budgets

**Severity:** High  
**CWE:** CWE-770; CWE-799; CWE-400 Uncontrolled Resource Consumption

The UI authenticates with one key, but there is no per-principal daily token or cost budget. `/api/chat` is only bounded by the global 120/min limiter; each request can generate up to `chat_max_tokens=2000`. Voice accepts up to 10 MB per upload at 6 requests/min and calls paid STT; TTS calls paid synthesis.

A stolen key or a malicious browser session can:

- generate large provider bills,
- exhaust Tavily/Gemini/Groq quotas,
- keep CPU/GPU and upstream requests busy,
- degrade availability for the legitimate operator.

**Remediation**

- Add per-key daily token/cost budgets and alert thresholds.
- Add per-route concurrency limits (one in-flight chat/voice request per key).
- Enforce `chat_max_tokens` and model-specific price caps.
- Add a model allowlist; reject arbitrary provider/model switches.
- Add audio duration limits and content-type/magic-byte validation in addition to byte limits.
- Log usage by key ID without logging message/audio content.

---

## 6. Medium and Low Findings

### SEC-008 — Unkeyed audit and decision chains

`memory/ledger.py` uses `hashlib.sha256(prev_hash|ts|payload)` with no secret key. The chain detects accidental edits but not an attacker with database write access: they can recompute the entire chain. Restrict DB permissions, store an HMAC key outside the DB (env/keyring), and periodically anchor the head hash to an external append-only store or SIEM. This matters more once SEC-001 is fixed and the chain is used as promotion evidence.

### SEC-009 — Operational data, logs, and notebooks are not ignored

- `.run/server.log` and `.run/server.prev.log` are mode `0664` and not ignored.
- `data/catalyst_cache.sqlite` and `data/wake_journal.sqlite` are mode `0644` and not ignored.
- `.ipynb_checkpoints/`, `.virtual_documents/`, and `Untitled*.ipynb` are not ignored.
- `sika_x7.db` is correctly mode `0600` and ignored by `*.db`, but backups can bypass that.

These files can disclose strategy, watchlists, news queries, wake cooldowns, server topology, and user activity. Add the ignore block in Appendix B, `chmod 600` operational files, encrypt disk/backups, and define a retention policy.

### SEC-010 — XML parsing of untrusted feeds

`fundamentals.py` and `news_catalyst_tool.py` parse remote RSS/Atom with `xml.etree.ElementTree.fromstring`. External entity/expansion behaviour depends on the Python/expat build and is a known DoS class. Use `defusedxml.ElementTree`, cap feed size (e.g. 1 MB), require HTTPS, and reject parse errors without retry storms.

Bandit flags this as B314 Medium. It is not known to be exploitable in the current Python 3.12 runtime, but it should be removed as a class.

### SEC-011 — No global request-body limit

Only `/api/voice/chat` checks `Content-Length` and actual audio size. JSON endpoints rely on Pydantic to validate after Starlette/FastAPI has read and parsed the body. An authenticated attacker can send an arbitrarily large JSON body and exhaust memory/CPU. Add proxy limits and an ASGI middleware cap (e.g. 256 KB JSON; 10 MB only on voice). Also set Uvicorn concurrency and timeout limits behind the proxy.

### SEC-012 — External Google Fonts dependency

The UI loads fonts from `fonts.googleapis.com`/`fonts.gstatic.com` (UI lines 506–507). This leaks user IP/Referer to Google, contradicts a strict “zero-CDN” posture, complicates CSP, and has no integrity control. Self-host the fonts or remove the link and rely on system fonts.

### SEC-013 — Generated API key printed to stderr

`cli.py` prints a newly generated key to stderr if `SIKA_API_KEY` is unset. Service managers, terminal scrollback, `.run` logs, or support bundles may capture it. Require the key via environment/credential file, or write it to a `0600` file and print only a fingerprint.

### SEC-014 — Missing CI and supply-chain gates

There is no `.github/`, no Dockerfile, no SBOM, and no automated security gate. `pyproject.toml` uses lower-bound ranges (`>=`) rather than exact pins, although `uv.lock` provides a lock. `pip-audit` found no known vulnerabilities today, but dependencies can drift.

Add CI with:

- `ruff`, `pytest`, `node --check` for inline scripts
- `bandit` (with reviewed exceptions)
- `pip-audit` / OSV scanner
- `gitleaks` working-tree and history scans
- CodeQL for Python and JavaScript
- dependency review and Dependabot/Renovate
- CycloneDX SBOM and signed release artifacts

### SEC-015 — Model switch is a full-user capability

`/api/llm` lets any authenticated key switch to any accepted model spec. This can cause cost surprises, provider trust changes, and behaviour drift. Restrict model switching to admin, use an allowlist, and require a shadow/paper period after any change.

### SEC-016 — Trade-client error messages include raw exchange text

`clients/binance_trade.py` includes up to 300 characters of the Binance error body in a `RuntimeError`. Binance messages are usually validation text, but they can include symbol/account context and can end up in logs or operator UI. Map exchange errors to stable local codes and log structured, redacted fields only.

### SEC-017 — Standalone v1.5 server has no authentication

`/home/btclord/Projects/sika_x7_can_talk/sika_x7_v1_5.py` and `binance_footprint_pro.py` are read-only public-data tools, but they have no API auth or rate limiting. The default bind is loopback, which is correct. If anyone runs them with a public host or a LAN tunnel, they can be abused for bandwidth, upstream rate-limit exhaustion, and UI scraping. Add a reverse-proxy auth layer or a shared secret before remote use.

### SEC-018 — Bandit false positives that should be annotated

Bandit’s single High finding is `hashlib.sha1` in `news_catalyst_tool.py`, used for a cache key, not authentication. Replace with SHA-256 or set `usedforsecurity=False` and add a reviewed `# nosec B324` with rationale. The B608 SQL warnings in `risk_intel.py` use constant column names with `?` placeholders and are not injectable; annotate them.

### SEC-019 — Project governance metadata

Add `LICENSE`, `SECURITY.md` (private disclosure contact and SLA), `CONTRIBUTING.md`, a release checklist, an incident-response runbook, and an SBOM. These are expected for international open-source distribution and enterprise review.

### SEC-020 — Provider URL validation is partial

`voice.py::_safe_http_url` allows HTTPS generally and HTTP only for localhost; this is reasonable. `notify.py` passes configured Discord/Telegram URLs to `urllib.request.urlopen` without an explicit scheme/host allowlist. Validate `https://api.telegram.org` and `https://discord.com/api/webhooks/...` specifically, reject credentials in URLs, and never allow `file:`, `ftp:`, or custom schemes in operator configuration.

---

## 7. Attack Narratives

### Attack A — “Three requests to live trading”

1. The attacker obtains the control key through a browser extension, a future XSS, or a captured log.
2. `POST /api/autonomy/promote` with `to_level=2`, `confirmed=true`, and fabricated metrics → accepted.
3. Repeat for L3 and L4 with `testnet_signed_off=true`, `separate_trade_key=true`, `live_trades=50`, `live_days=30`.
4. `POST /api/cycle` with `auto_execute=true`.
5. If the host is configured for live and trade keys are present, real orders are placed at full risk.

This is the highest-impact issue because it subverts the very safety mechanism that is supposed to protect capital.

### Attack B — Secret leak through the first commit

1. Developer runs `git init && git add .`.
2. `.env.save` is added because it is not ignored.
3. Commit is pushed to a public repository.
4. Bots scrape OpenRouter/Gemini/Telegram/Tavily keys within minutes.
5. Attacker uses the LLM keys for billing fraud, hijacks the Telegram bot, and, if trade keys are populated, attempts exchange actions subject to key permissions.

### Attack C — Availability lockout

1. Attacker sends 121 unauthenticated `GET /` requests in one minute.
2. The process-wide limiter rejects every subsequent request, including `/api/kill` and `/api/terminal/close`.
3. The operator loses access to risk controls during a market event.

### Attack D — Prompt-injection via news/headlines

The copilot consumes untrusted headlines and article snippets. The application labels them untrusted, and the toolset is read-only, so the model cannot place orders. Residual risks remain:

- misleading the operator with fabricated instructions or numbers,
- exfiltrating portfolio/watchlist context into a chat reply,
- driving cost/DoS through long or repeated tool loops.

Keep the read-only tool boundary, label untrusted content in the prompt, strip control characters, cap headline sizes, and add a policy that model output is never treated as an execution instruction.

### Attack E — Voice/TTS bill bomb

A stolen key or malicious same-origin script uploads 10 MB audio repeatedly (subject to 6/min) and calls TTS with 4,000 characters per request, exhausting paid provider quotas and generating charges. Add budgets and one-in-flight limits before exposing the service beyond localhost.

### Attack F — Audit rewrite after local compromise

If an attacker gains local filesystem access, they can rewrite `audit_log` and `decisions` and recompute the unkeyed SHA-256 chain. Use HMAC with an external key and anchor hashes outside the DB.

---

## 8. Pre-Push Release Gate

Complete every item before the first commit is pushed.

- [ ] Stop the server. Move `.env` and `.env.save` outside the repository.
- [ ] Rotate every credential listed in both files.
- [ ] Add the `.gitignore` block in Appendix B.
- [ ] Remove `.run/`, `data/`, notebooks, checkpoints, and generated DBs from the repository tree.
- [ ] `chmod 600` the remaining `.env` and any operational SQLite files.
- [ ] Run `gitleaks`, `detect-secrets`, and `git check-ignore` successfully.
- [ ] Run `pip-audit` against the lock file and archive the result.
- [ ] Add `SECURITY.md`, `LICENSE`, and CI workflows.
- [ ] Fix SEC-001 before enabling any live mode.
- [ ] Fix SEC-004 and SEC-005 before any non-loopback deployment.
- [ ] Add security headers (SEC-006).
- [ ] Add per-key quotas (SEC-007).
- [ ] Verify no secrets in Git history before the first push.

Suggested verification sequence:

```bash
cd /home/btclord/sika-x7-agent
mv .env.save ~/secure-backup/sika-x7.env.save   # outside the repo
# rotate all credentials first, then update .env in place
uvx gitleaks detect --no-git --source . --redact
uvx detect-secrets scan --all-files --exclude-files '^\.venv/'
uvx pip-audit -r /tmp/opencode/req-audit2.txt
git init
git add -A
git status --short
git check-ignore -v .env .run data sika_x7.db
```

**Do not use `git add -f` for `.env` or data files.**

---

## 9. Hardening Roadmap

### P0 — Before publishing or enabling live (0–2 days)

1. Rotate and remove all secrets; repair `.gitignore`; enable push protection.
2. Derive autonomy metrics server-side; add admin separation and live-mode gates.
3. Disable public binding without TLS; default `SIKA_MODE=paper`.
4. Add a global JSON body cap and fix the rate limiter.
5. Add a `SECURITY.md` and emergency contact.

### P1 — First production-ready week

1. Add security headers and CSP; remove inline scripts/Google Fonts or document an interim CSP.
2. Add per-key scopes, expiry, revocation, and admin re-authentication.
3. Add daily token/cost budgets and per-route concurrency limits.
4. Add HMAC audit chaining and external hash anchoring.
5. Add CI: gitleaks, bandit, pip-audit, CodeQL, tests, SBOM.
6. Add `defusedxml` and response-size caps for RSS/Atom.
7. Harden file permissions and retention.

### P2 — 30-day maturity

1. WebAuthn/passkey for admin and live promotion.
2. Two-person approval for L3/L4.
3. Dependency policy with automated updates and signed releases.
4. External penetration test and threat-model refresh.
5. Incident-response tabletop and backup/restore drill.
6. Optional OS-level sandbox for the service (systemd hardening, container non-root, read-only root filesystem).

---

## 10. Standards Mapping

| Control area | Current state | Target |
|---|---|---|
| ASVS V2 Authentication | One shared static key; compare_digest; no MFA | Scoped credentials, rotation, admin MFA |
| ASVS V3 Session | No cookies; sessionStorage key | Short-lived tokens, revocation |
| ASVS V4 Access Control | All keys are superusers; client metrics accepted | Separate read/chat/trade/admin roles; server-derived metrics |
| ASVS V5 Validation | Strong Pydantic, regex, finite checks | Add body limits and XML harden |
| ASVS V6 Cryptography | TLS absent; audit chain unkeyed | TLS 1.2+, HMAC audit chain |
| ASVS V7 Errors/Logging | Generic API errors; no auth-failure telemetry | Structured, redacted security logs and SIEM |
| ASVS V8 Data Protection | `.env.save`, 0664/0644 data files | Secrets manager, 0600, encryption at rest |
| ASVS V9 Communications | Cleartext possible | TLS-only deployment |
| ASVS V11 Business Logic | Promotion metrics client-controlled | Server-side evidence and dual control |
| ASVS V13 API | Docs disabled, no CORS, no proxy | Keep; add rate/body limits and scopes |
| ASVS V14 Configuration | Loopback guard; `.env.save` leak | Secure defaults, secret scanning, headers |
| OWASP A01 Broken Access Control | Single key, live promotion | Roles and admin gates |
| OWASP A02 Cryptographic Failures | HTTP, unkeyed audit | TLS, HMAC |
| OWASP A04 Insecure Design | Fabricatable autonomy metrics | Dual-control design |
| OWASP A05 Security Misconfiguration | Headers, `.env.save`, file modes | Hardened baseline |
| OWASP A07 Auth Failures | Global key, no rotation | Scoped auth |
| OWASP A08 Data Integrity | Client metrics, unkeyed chain | Server evidence, HMAC |
| OWASP A09 Logging | Missing auth/security telemetry | Security event logging |
| NIST SSDF PS.1 | Secret material in `.env.save` | Secrets management |
| NIST SSDF PW.4/PW.7 | Strong tests, no CI security gates | CI gating |
| NIST SSDF RV.1 | Ad-hoc auditing | Continuous vulnerability monitoring |
| ISO 27001 A.8/A.9/A.10/A.12/A.16 | Partial | Asset, access, crypto, ops, incident controls |

---

## 11. Positive Controls Verified

The following controls are genuinely good and should be preserved:

- `secrets.compare_digest` for API-key comparison.
- OpenAPI, Swagger, and ReDoc disabled.
- No CORS middleware and no wildcard origin.
- No generic exchange proxy; path whitelist in the public client.
- Strict Pydantic request models; symbol/interval regex; finite-number checks.
- Server-side live pricing for manual close; client cannot supply `close_px`.
- Copilot tool registry is read-only; no order tools exposed to the LLM.
- API keys and provider secrets never sent to the browser.
- Voice upload byte cap and audio MIME allowlist.
- Provider URL scheme checks and no redirect-following for voice.
- Tavily daily call cap.
- Telegram chat allowlist; unauthorized chats ignored.
- Markdown rendering escapes raw HTML before insertion; no direct XSS found in current chat/risk rendering.
- Risk data HTML is built with escaping/textContent for external strings.
- `SecretStr` used for secrets; no provider keys in logs by default.
- `0600` permissions on `.env` and `sika_x7.db`.
- Loopback bind default and `--allow-public` guard.
- Locked dependencies: `pip-audit` against `uv.lock` reported **no known vulnerabilities** on the audit date.
- Full test suite green; UI black-box smoke testing showed no JavaScript exceptions.

These positives reduce residual risk substantially, but they do not offset SEC-001 or SEC-002.

---

## 12. Appendix A — High-Risk Route Matrix

| Route | Auth | Impact if abused |
|---|---|---|
| `GET /` | Public | Shell disclosure; rate-limit exhaustion |
| `GET /health` | Public | Rate-limit exhaustion |
| `GET /api/status` | Key | Mode/model/autonomy disclosure |
| `POST /api/scan` | Key | CPU and upstream load |
| `POST /api/cycle` | Key | Paper/live order execution when autonomy permits |
| `POST /api/decisions/{id}/approve` | Key | Approve pending trade |
| `POST /api/kill` | Key | Halt system, demote, flatten |
| `POST /api/autonomy/promote` | Key | **Live trading privilege escalation** |
| `POST /api/llm` | Key | Model/cost/behaviour change |
| `POST /api/chat` | Key | LLM cost, context exposure |
| `POST /api/voice/chat` | Key | STT/TTS cost, audio upload |
| `POST /api/tts` | Key | TTS cost |
| `POST /api/terminal/close` | Key | Close a ledger position |
| `POST /api/risk/xray` and `/risk-intel/xray` | Key | Heavy covariance compute |
| `GET /api/market/*` | Key | Upstream quota and bandwidth |

All privileged actions currently share one credential. Split the matrix into read/chat/trade/admin scopes.

---

## 13. Appendix B — Recommended `.gitignore`

```gitignore
# Python
.venv/
__pycache__/
*.py[cod]
.pytest_cache/
.ruff_cache/
.mypy_cache/
.coverage
htmlcov/

# Secrets and local environment
.env
.env.*
!.env.example
.env.save
secrets/
*.pem
*.key

# Runtime / operational state
.run/
*.log
data/
*.db
*.db-shm
*.db-wal
*.sqlite
*.sqlite3
*.sqlite-shm
*.sqlite-wal

# Notebooks and editor state
.ipynb_checkpoints/
.virtual_documents/
*.ipynb
.DS_Store

# Build artifacts
dist/
build/
*.egg-info/
```

If any notebook is intentionally published, force-add only that reviewed file after a secret scan.

---

## 14. Appendix C — Security Headers and CSP Draft

Add a middleware that applies these to HTML and API responses:

```http
Content-Security-Policy: default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; font-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self' wss://fstream.binance.com; media-src 'self' blob: data:; worker-src 'none'; upgrade-insecure-requests
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
Referrer-Policy: no-referrer
Permissions-Policy: microphone=(self), camera=(), geolocation=()
Cross-Origin-Opener-Policy: same-origin
Cross-Origin-Resource-Policy: same-origin
Strict-Transport-Security: max-age=63072000; includeSubDomains; preload   # HTTPS only
Cache-Control: no-store                                                   # API and shell
```

The interim `script-src 'unsafe-inline'` is a **CSP bypass for XSS** and should be temporary. The durable solution is to move inline scripts to `/assets/app.js` and apply a per-response nonce or static SHA-256 hashes. Remove the Google Fonts `onload` attribute and self-host fonts.

---

## 15. Appendix D — Secure Promotion Design

```python
class PromoteBody(Strict):
    to_level: int = Field(ge=0, le=4)
    confirmed: bool = False
    # metrics removed entirely: never accept caller evidence
```

```python
# server-side evidence only
metrics = service.autonomy.derive_metrics_from_ledger()
if body.to_level >= 3:
    require_admin_key()
    require_env("SIKA_ALLOW_LIVE_PROMOTION")
    require_one_time_confirmation_nonce()
    require_clean_reconciliation()
ok, reasons = service.autonomy.promote(
    body.to_level,
    metrics,
    confirmed=body.confirmed,
)
```

Additional controls:

- Use a separate `SIKA_ADMIN_KEY` with a distinct storage location and short lifetime.
- Require an on-host CLI or OS biometric confirmation for live promotion.
- Store an HMAC audit record with the evidence hash, operator identity, host, and time.
- Fail closed if the mode is `live` but trade keys, reconciliation, or the allow-live flag are missing.
- Add a regression test that attempts promotion with fabricated metrics and asserts rejection.

---

## 16. Appendix E — Tool Results and Limitations

### Tooling results

| Tool | Result |
|---|---|
| `pytest` | Full suite green during review |
| `node --check` | All inline scripts valid |
| `pip-audit 2.10.1` | **No known vulnerabilities** against the exported `uv.lock` dependency set on the audit date |
| `bandit 1.9.4` | 1 High, 8 Medium, 43 Low; manually triaged. High is SHA-1 cache-key usage, not authentication. Mediums are XML parsing, `urlopen`, and SQL-format false positives |
| Secret pattern scan | Live-format credentials in `.env` and `.env.save`; no credential patterns in source/tests/README |
| Chromium smoke test | Desktop and mobile UI loaded; risk/chat/drawer/setup/themes worked; no JS exceptions |

### Limitations

- No external network penetration test was performed.
- No live trading was executed or simulated against Binance.
- No formal browser XSS fuzzing or mobile OS testing.
- No Git history existed to review; this report covers the working tree only.
- CVSS scores are indicative and assume the documented single-user deployment.

### Re-audit triggers

Re-run this review after any of the following:

- enabling `SIKA_MODE=testnet` or `live`,
- adding multi-user support,
- exposing the port beyond loopback,
- adding new file upload, URL fetch, or shell/process features,
- switching LLM providers,
- adding Docker/Kubernetes/CI deployment,
- changing the autonomy ladder or promotion logic.

---

## 17. Sign-off

**Release recommendation:** **BLOCKED** until SEC-001 and SEC-002 are closed and the pre-push gate in Section 8 is complete.

**Minimum acceptable release condition for a public GitHub repository:**

1. No secrets in the tree or history.
2. No client-controlled promotion evidence.
3. Live mode disabled by default and gated by a separate admin control.
4. Security headers and TLS guidance present.
5. CI secret and dependency scanning enabled.
6. `SECURITY.md` and a private disclosure channel published.

Prepared for engineering and release management. Do not publish this report with live credentials or internal host details attached.
