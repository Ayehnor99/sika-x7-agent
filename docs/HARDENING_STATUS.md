# sika_x7 v1.5 Hardening Status

Executor: DeepSeek in OpenCode
Started: 2026-12-22
Repo state: **not a git repository** (`git status` → fatal). No `docs/` directory existed.
`docs/SIKA_X7_NEXT_GUIDE.md` did not exist; the guide supplied in the session is the source of truth.
`.gitignore` already excludes `.env`, `.run/`, databases, logs and caches.

## Phase 0 — Baseline, security leaks, wrong data, source bugs

- [x] 0.0 Baseline snapshot (`tests/baselines/`, 9 viewports × dark/light) + this file
- [ ] 0.1 Partial footprint bar (backend aggTrades backfill + frontend `pt`)
- [ ] 0.2 Invented values on OHLC bars (`tbv`, `minD`, `maxD`, `null` → `—`)
- [ ] 0.3 Raw upstream error leaks + key redaction (backend + frontend)
- [ ] 0.4 Calendar-aware time axis + UTC/Local toggle
- [ ] 0.5 Liquidation diamonds gutter
- [ ] 0.6 Dead / low-precision metrics (`tps`, spread)
- [ ] 0.7 Verified source bugs (`saveSpeechSettings`, `cvdTotal`, music status, chart z-index)

## Phase 1A — CSS layer consolidation & dead code removal
- [ ] Pending owner approval after Phase 0

## Phase 1B — Module split, self-hosted fonts, strict CSP
- [ ] Pending

## Phase 2 — App shell grid, unified right dock, zero empty space
- [ ] Pending

## Phase 3 — `#0b0b0b` dark theme, canvas contrast, flag shader polish
- [ ] Pending

## Phase 4 — Phone, tablet & landscape
- [ ] Pending

## Phase 5 — WCAG 2.2 AA, accessibility, copy & panel states
- [ ] Pending

## Phase 6 — Backend hardening & contract reliability
- [ ] Pending

## Phase 7 — GitHub open-source contribution standards
- [ ] Pending

---

## Evidence log

### 0.0 Baseline (before any edit)
Command: `node /tmp/opencode/phase0_baseline.mjs`
Output: `tests/baselines/phase0-baseline.json`
- 9 viewports captured in dark + light: `360×740`, `390×844`, `844×390`, `768×1024`, `1024×768`, `1366×768`, `1440×900`, `1920×1080`, `2560×1440`.
- `problemCount: 0` (no console errors or uncaught exceptions on load).
- No horizontal overflow at any viewport (`scrollW == innerW`).
- Known baseline quirk: `844×390` landscape hides the deck (`#benBar` and `.pulse-card` rect `0×0`); Phase 4 owns that layout.
- Known baseline quirk: at `1366×768` the deck grows from `176px` (dark) to `208px` (light); investigate during Phase 3/5 if it persists.
