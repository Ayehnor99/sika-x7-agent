## Summary

<!-- What changed, why, and which user-facing surface it touches. -->

## Linked issue

<!-- Fixes #123 / Refs #456. Use "none" for release chores. -->

## UI evidence

<!-- Required for any visual change. Screenshots must not contain API keys, balances, or local paths. -->

| Dark `#0b0b0b` | Light |
| :---: | :---: |
| <!-- drag dark screenshot here --> | <!-- drag light screenshot here --> |

- [ ] Obsidian dark anchor remains `#0b0b0b` (`--well: #0b0b0b`)
- [ ] Warm comfort (`data-theme="dark"` + `data-comfort="1"`) checked when relevant
- [ ] Tested at 360×740, 390×844, 844×390, 1366×768 and 1920×1080 (or state the subset used)

## Tests run

- [ ] `uv run pytest -q`
- [ ] `node --test tests-js/*.test.mjs`
- [ ] `node scripts/check_frontend_globals.mjs`
- [ ] `uv run ruff check …`
- [ ] `uv run bandit -r src -ll -q`
- [ ] `gitleaks detect --source . --config .gitleaks.toml --no-banner`
- [ ] Frontend rebuilt (`node scripts/build_frontend.mjs`) and CSP hash still valid
- [ ] Browser smoke (`SIKA_BROWSER_TESTS=1 uv run pytest tests/test_browser_matrix.py`) when UI changed

## Security / OSS checklist

- [ ] No `.env`, API keys, tokens, session logs, or real portfolio data committed or shown
- [ ] No `str(exception)`, filesystem path, or secret value in API errors/logs
- [ ] No vendor/secret names in user-visible UI (`/tavily|openrouter|deepseek|gemini|groq|\.env|API_KEY/i`)
- [ ] No new dependency without owner approval (npm, Python, or vendored asset)
- [ ] Identity preserved: `sika_x7` wordmark, `#ee4b14` accent, Ghana flag + `btc_lord`, element IDs/JS hooks
- [ ] `"v1.5 · FP"`, `"WEB 3.0"`, and `"AI BLOCKCHAIN"` still present unless explicitly approved
