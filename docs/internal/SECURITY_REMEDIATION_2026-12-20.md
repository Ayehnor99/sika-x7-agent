# SIKA-X7 — Security Remediation Status

**Date:** 2026-12-20  
**Follow-up to:** `docs/internal/SECURITY_AUDIT_2026-12-20.md`  
**Scope:** Working tree remediation before the first GitHub push

---

## 1. Release-blocking findings

| ID | Status | What changed |
|---|---|---|
| SEC-001 Client-controlled autonomy promotion | **Fixed** | Promotion metrics are now derived server-side from the ledger, pattern stats, executor reconciliation, perception freshness and configuration. Caller-supplied `metrics` are ignored. Promotion requires a separate `X-Admin-Key`, is one level at a time, is throttled to 3 attempts/hour, and requires `SIKA_ALLOW_LIVE_PROMOTION=1` plus `SIKA_MODE=live` for L3/L4. |
| SEC-002 Secrets in `.env.save` | **Fixed in tree / operator rotation required** | `.env.save` was moved outside the repository to a private secret store outside the repository (mode 600); the old backup should be deleted after rotation. `.gitignore` now excludes `.env*`, `.run/`, `data/`, databases, logs, notebooks and checkpoints. The local `SIKA_API_KEY` was rotated. External provider keys must still be rotated by the account owner. |
| SEC-003 Single shared key / no authorization tiers | **Fixed** | `SIKA_ADMIN_API_KEY` gates autonomy evidence/promotion and (when configured) model switching. `SIKA_TRADE_CONTROL_KEY` gates cycle, approve, close, kill and reconcile via `X-Trade-Key`. The read/chat key can no longer trade or promote. |
| SEC-004 Global rate-limit lockout | **Fixed** | Static shell, health and avatar traffic are exempt. Limits are per principal (IP + key fingerprint) and per route scope. 429 responses include `Retry-After`. |
| SEC-005 Plaintext public binding | **Mitigated** | Non-loopback binds require `--allow-public`, and now also `SIKA_TLS_TERMINATED=1` unless the operator explicitly passes `--insecure-public`. HSTS is emitted on HTTPS/proxy-forwarded HTTPS. |
| SEC-006 Missing headers/CSP | **Fixed** | CSP with SHA-256 hashes for the five inline scripts, `frame-ancestors 'none'`, XFO, nosniff, Referrer-Policy, Permissions-Policy, COOP/CORP and no-store on API/shell. Third-party Google Fonts were removed. |
| SEC-007 LLM/voice cost abuse | **Fixed** | Daily chat-token, voice-request and TTS-character ceilings; per-route principal rate limits; no unlimited concurrent chat lock (removed after it could wedge on provider latency); 75s provider timeout. |
| SEC-008 Unkeyed audit chain | **Mitigated** | Optional HMAC-SHA256 audit/decision chain via `SIKA_AUDIT_HMAC_KEY`. Set it before the first production database, or re-seal an existing dev database. |
| SEC-009 Operational data exposure | **Fixed for repository** | `.gitignore` expanded; `data/*.sqlite` and `.run/*.log` set to 600; CLI sets `umask(077)` for new files. |
| SEC-010 Untrusted XML | **Fixed** | Replaced `xml.etree.ElementTree` with `defusedxml.ElementTree` in both feed parsers; dependency locked. |
| SEC-011 Request body limits | **Fixed** | ASGI body-limit middleware: 256 KiB JSON default, voice upload keeps its configured cap; oversized requests return 413 before parsing. |
| SEC-012 Google Fonts | **Fixed** | External font links and inline `onload` removed; system fonts are used. The terminal is now zero-font-CDN. |
| SEC-013 Generated key printed to stderr | **Fixed** | Generated keys are written to `~/.sika-x7/api_key` (mode 600, directory 700); only a fingerprint is printed. |
| SEC-014 Missing CI/supply-chain gates | **Fixed** | Added `.github/workflows/security.yml` (pytest, bandit medium+, pip-audit, gitleaks), CodeQL workflow, Dependabot, and dev dependencies for bandit/pip-audit. |
| SEC-015 Unrestricted model switch | **Mitigated** | When `SIKA_ADMIN_API_KEY` is configured, `/api/llm` requires `X-Admin-Key`. |
| SEC-016 Trade error leakage | **Fixed** | Raw exchange response bodies are no longer included in `RuntimeError`. |
| SEC-017 Standalone v1.5 public bind | **Mitigated** | Both standalone scripts refuse non-loopback binds without a new `--allow-public` flag. They remain unauthenticated by design; use an authenticated proxy. |
| SEC-018 Bandit findings | **Fixed/triaged** | SHA-1 cache key replaced with SHA-256; `urlopen` and SQL findings annotated after validation. Bandit medium+ is clean. |
| SEC-019 Governance | **Partially fixed** | Added `SECURITY.md`; CI, Dependabot and security policy exist. A project `LICENSE` still needs an owner decision. |
| SEC-020 Provider URL validation | **Fixed** | Discord webhooks must be HTTPS on `discord.com`/`discordapp.com`; Telegram endpoint is fixed; voice URL checks remain. |

---

## 2. Verification performed

- Full `pytest` suite: green.
- `node --check` for all inline scripts: green.
- `bandit -r src -ll`: no Medium/High findings.
- `pip-audit` against the frozen runtime export: **No known vulnerabilities found**.
- Live Chromium smoke:
  - CSP allows all five inline scripts (SHA-256 hashes) with no console/CSP violations.
  - Risk Intel, Ask SIKA chat, drawer, setup, themes, timeframe and symbol switching all work.
  - Chat completed through the new budget/timeout path.
- Header check on `/`: CSP, XFO, nosniff, Referrer-Policy, Permissions-Policy, COOP/CORP, no-store.
- `POST /api/autonomy/promote` without admin key: **403**.
- `POST /api/cycle` without trade key: **403**.
- Unauthenticated static/health traffic no longer consumes the control-plane rate bucket.

---

## 3. Operator actions still required

These cannot be completed by code changes alone.

1. **Rotate every provider credential** that was present in `.env` or `.env.save`:
   - OpenRouter
   - Google Gemini
   - Telegram bot token (revoke/recreate via BotFather)
   - Tavily
   - YouTube
   - Discord webhook
   - Binance trade key/secret, if populated — recreate with futures-trade-only permissions, no withdrawals, and an IP allowlist
2. Delete the old `.env.save` backup outside the repository after the rotated values are stored safely.
3. Set a **separate** `SIKA_ADMIN_API_KEY` and `SIKA_TRADE_CONTROL_KEY` in `.env` (set separately in your local `.env`; never print or commit them):
   ```bash
   grep -E '^(SIKA_API_KEY|SIKA_ADMIN_API_KEY|SIKA_TRADE_CONTROL_KEY)=' .env
   ```
4. Keep `SIKA_MODE=paper`, `SIKA_ALLOW_LIVE_TRADING=0`, `SIKA_ALLOW_LIVE_PROMOTION=0` until a real testnet/live review is signed off.
5. Set `SIKA_AUDIT_HMAC_KEY` before the first production database, or re-seal the existing dev database.
6. License is now MIT (see `LICENSE`).
7. If exposing beyond loopback, terminate TLS at a reverse proxy and set `SIKA_TLS_TERMINATED=1` and the correct `SIKA_ALLOWED_HOSTS`.
8. Run one final `gitleaks` scan before `git init`/`git add`/`git push`.

---

## 4. Residual risk

- Rate limits and daily budgets are **per process**. A future multi-worker deployment needs Redis or a shared limiter/store.
- `defusedxml` removes the XML-expansion class, but feed responses are still third-party and should be size-limited at the proxy.
- The audit HMAC is optional for backwards compatibility; without it, a local database writer can still rewrite the chain.
- The control plane is still single-tenant. Separate keys reduce privilege but do not provide per-user identity or audit attribution.
- TLS enforcement depends on correct reverse-proxy configuration; the app can only refuse obviously unsafe public binds.

These are documented residual risks, not unaddressed release blockers.
