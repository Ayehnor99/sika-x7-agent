# AGENTS.md — sika_x7 Engineering Rules

Read `docs/SIKA_X7_NEXT_GUIDE.md` and `docs/HARDENING_STATUS.md` (create it if missing)
before making edits.

## Hard Rules
1. **No blind rewrites.** Make minimal, surgical edits. Never overwrite an entire large file
   when a targeted patch works.
2. **One sub-phase at a time.** Finish the current sub-phase, run its verification checks,
   update `docs/HARDENING_STATUS.md` with evidence, commit on a feature branch, and STOP
   for owner approval before starting the next phase.
3. **Inspect before editing.** Never guess backend file paths, route handlers, or schemas—
   search and read the actual files first.
4. **Preserve identity & hooks:**
   - Dark theme anchor is pure obsidian **`#0b0b0b`** (`--well: #0b0b0b`). Never revert to
     blue-slate (`#090c12`, `#16181b`, `#17191e`).
   - Keep the raised/inset/LED neumorphic identity, `sika_x7` wordmark, `#ee4b14` orange
     brand accent, Ghana flag + `btc_lord`, all features, existing element IDs, and JS hooks.
   - Light theme stays visually identical except WCAG AA contrast fixes.
   - **Do NOT remove** `"v1.5 · FP"`, `"WEB 3.0"`, or `"AI BLOCKCHAIN"` without explicit owner yes.
5. **Security & OSS hygiene:**
   - Never commit `.env`, API keys, tokens, session logs, or real portfolio data.
   - Never return `str(exception)` from any backend endpoint.
   - Never expose vendor/secret names in user-visible UI (`/tavily|openrouter|deepseek|gemini|groq|\.env|API_KEY/i`).
   - Ask before adding new dependencies, frameworks, or choosing a LICENSE.
6. **Evidence required:** Never claim a fix works without running a check (test, lint,
   curl/response check, grep, or screenshot) and recording the output.
7. **Commits:** Conventional Commits (`fix:`, `feat:`, `refactor:`, `test:`, `docs:`, `ci:`, `chore:`).