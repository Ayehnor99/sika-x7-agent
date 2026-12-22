# Contributing to sika_x7 QUANTx Engine

Thanks for helping improve sika_x7. This is a research/visualization terminal — never add order-placement, custody, or automated buy/sell signal features.

## Development setup

```bash
git clone https://github.com/Ayehnor99/sika-x7-agent.git
cd sika-x7-agent
uv sync
cp .env.example .env   # never commit .env
```

Run the checks before every PR:

```bash
uv run pytest -q
uv run ruff check src tests
node --test tests-js/*.test.mjs
```

If you edit `src/frontend/`, rebuild the committed bundle:

```bash
# with esbuild available on PATH or ESBUILD_BIN=/path/to/esbuild
node scripts/build_frontend.mjs
# or: npm install && npm run build
```

## Workflow

1. Fork the repository and create a topic branch: `git checkout -b feat/short-description`.
2. Keep changes surgical and scoped; preserve existing element IDs, feature flags, themes and `#0b0b0b` identity.
3. Use **Conventional Commits** (`fix:`, `feat:`, `refactor:`, `test:`, `docs:`, `ci:`, `chore:`).
4. Never commit `.env`, API keys, session logs, private PQC keyrings (`data/pqc/`, `*.pqc.json`), or personal portfolio data.
5. Do not return raw exception text from backend handlers; use the safe `{code, message}` error contract.
6. For UI changes include Dark and Light screenshots without secrets, and verify zero console/CSP violations.
7. Run the test, lint and frontend checks above and include the results in your PR description.

## Security reports

Do not open public issues for vulnerabilities; follow [`SECURITY.md`](./SECURITY.md).

By contributing you agree that your contributions are licensed under the MIT License (see [`LICENSE`](./LICENSE)).
