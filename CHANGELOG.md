# Changelog

All notable changes to **sika_x7 QUANTx Engine with Dashboard** are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Generate new key** in the Access key sheet (`POST /api/key/rotate`): the old key stops working
  at once; only the new key's SHA-256 is stored beside `SIKA_DB`. Setting a different
  `SIKA_API_KEY` discards it (lost-key recovery).
- v1.5.1 mobile polish — draggable `btc_lord` FAB: 46×46 circular avatar with live dot, Pointer
  Events drag (6px tap-vs-reposition guard), viewport clamping clear of header/toolbar/price axis,
  edge snap with `{edge, yPct}` persisted in `sikax7_v1`, 4s idle dimming, auto-hide while Copilot
  is open, tap opens the Dock at full snap.

- True mobile Focus mode (≤680px): one sleek 44px ticker strip (symbol · TF · price/% · ⛶ restore)
  with brand/extra chrome hidden — chart occupies 78.9% (360×740) to 81.5% (390×844) of the
  viewport in dark and light. Normal mode keeps compact 32–34px visual buttons with ≥44×44
  coarse-pointer hit expanders; `.fl-ctrl` controls stay crisp 30px circles.

- v1.5.1 browser gate `tests/test_v151_mobile_polish.py`: focus-strip geometry, FAB drag/snap/
  persistence/tap, Footprint 2-row split, single-sheet rule, flag-card/deck-×/Latest-pill collision
  checks at 360×740 and 390×844 (dark + light), and static bundle guards.

- Deployment packaging: minimal production `Dockerfile` (`python:3.12-slim` matching
  `requires-python >=3.12`, pinned `uv 0.13.9`, `uv sync --frozen --no-dev --no-editable` —
  no Playwright/pytest/ruff/bandit in the image, non-root `app` user, all state defaults under
  `/data` for a mounted volume, `/healthz` healthcheck, CMD
  `sika-x7 serve --host 0.0.0.0 --port ${PORT:-8060} --allow-public` with
  `SIKA_TLS_TERMINATED=1`), `.dockerignore`, `railway.toml`, and `docs/DEPLOY.md` (Railway +
  Render notes for 512 MB containers, required `SIKA_API_KEY` + `SIKA_ALLOWED_HOSTS` including
  Railway's `healthcheck.railway.app` probe host, and `RAILWAY_RUN_UID=0` for root-owned
  Railway `/data` volumes).

### Fixed

- Footprint Studio on phones: `#fpModeRow` splits into two unclipped rows (4 equal mode buttons,
  then `Auto | − | A-step | +`) and FP layer toggles form a balanced 3-column grid with the ratio
  pill spanning the full width — no orphaned "SMC Underlay" row.

- Single-sheet rule: the Unified Dock and the Deck sheet can never stack — opening one closes the
  other.

- Screenshot-caught collisions at 360–390px: flag-card PQ-APP chrome top-right with the brand stack
  bottom-left (`max-width: 54%`) and mascot hard-right (no overlap with sika_x7/btc_lord/black
  star), deck `×` clear of the Media tab, and the `Latest` pill clear of the `VOL` legend and price
  axis.
### Changed

- Performance: bring throttled mobile LCP from 3208ms toward <2500ms (preload WOFF2 fonts, defer
  non-critical dock scripts).
- Lint: clear the 69 pre-existing `ruff` warnings in files untouched by v1.5.0
  (`ta_booking_plugin`, `news_catalyst_tool`, `third_eye`, `telegram_bot`, `risk_intel`).

## [1.5.0] - 2026-12-23


### Added

- Phone layout and Android performance pass: 56px collapsed media deck with bottom sheets, chart
  space recovery, Copilot full-height phone sheet with keyboard inset, safe-area/touch targets,
  music back button, PQC phone sheet, 9-viewport browser baselines.

- Post-quantum security module: HPKE vault, ML-DSA-65 signing, Scrypt + AES-256-GCM keystore,
  `/api/security/*`, shield status sheet, and CBOM.

- Read-only `btc_lord` copilot, Voice Pulse media card (YouTube + web fallback + music), Risk Intel,
  TA booking codes, and the `#0b0b0b` obsidian terminal.

- Accessibility: WCAG 2.2 AA contrast fixes, `prefers-contrast`/`forced-colors` states, keyboard
  shortcuts/dialogs, 11px type floor, 44px coarse-pointer targets.

- CI hardening: gitleaks secret scan, bandit, pip-audit, pytest, CodeQL, frontend globals/unit tests,
  and the new browser/axe matrix.

- `/healthz` (fast liveness) and `/readyz` (wiring booleans only) probes; legacy `/health` stays.

- `X-Request-ID` middleware that reuses a sane inbound id or generates UUIDv4, echoes it on every
  response, and tags sanitized logs with `[rid=...]`.

- OpenAPI/frontend contract test: every `/api/*` path used by the frontend must exist in the backend
  schema, key response fields are asserted, and error bodies must keep `{code, message}` without
  leaking exceptions, paths, credentials, or provider keys.

- CI browser smoke job: Playwright core matrix (360×740, 844×390, 1366×768, 1920×1080; dark/light),
  chart-height thresholds, zero overflow/CSP/JS errors, pinned `axe-core` AA scan, and a throttled
  mobile CWV snapshot.

- Contributor scaffolding: pull-request template, bug/feature issue forms, `.editorconfig`, and this
  changelog.


### Changed

- Unified CSS layers (`tokens, base, layout, components, themes`), ES-module frontend bundled with
  esbuild, self-hosted fonts, strict CSP with hashed pre-paint script.

- Warm comfort mode is `data-theme="dark"` + `data-comfort="1"`; dark stays exactly `#0b0b0b`.

- Bounded upstream retries with exponential backoff: Binance public reads (3 attempts, 429/5xx aware,
  `Retry-After` clamped) and idempotent GETs in the video/news `requests` sessions. Trade POSTs stay
  single-shot by design.

- Explicit LLM timeouts for judge (`60s`) and voice-script (`30s`) runs; chat/why already had bounds.

- Light-theme contrast: `--up`, `--dn`, and `--fp-cyan` darkened to meet WCAG AA on light surfaces.

- Termux guide renamed to [`docs/TERMUX_INSTALL.md`](./docs/TERMUX_INSTALL.md).


### Fixed

- Pan direction/inertia, zero forced layout reads while dragging, mobile 60fps regressions, clipped
  SMC pills, partial-flow/time-axis/live-price labels, PQC/mascot overlap, and single `Latest` pill.

- Raw credential URLs (`postgres://user:pass@host`) are now redacted in logs and rejected by
  `error_payload`, so they cannot leak through `detail`/`message`.

- `scripts/check_frontend_globals.mjs` escapes every regex metacharacter (CodeQL alert).


### Security

- Session API key stays in `sessionStorage`; generated keys are mode `600`, directory `700`, and only
  a fingerprint is printed. Errors are normalized to `{code, message}` and logs are redacted.

- No endpoint returns `str(exception)`; the 500 handler logs the sanitized exception with the request
  id and responds with the generic `ERROR` code.

- `/readyz` exposes booleans only (market-data wiring, ledger, PQC availability) — never paths, key
  ids, or secret values.

[Unreleased]: https://github.com/Ayehnor99/sika-x7-agent/compare/v1.5.0...HEAD
[1.5.0]: https://github.com/Ayehnor99/sika-x7-agent/releases/tag/v1.5.0
