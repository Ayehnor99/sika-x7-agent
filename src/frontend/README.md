# Frontend source (Phase 1B)

`src/frontend/` is the editable source; `src/sika_x7_agent/api/static/built/` is the
served bundle (`/assets/app.js`, `/assets/app.css`, `/assets/fonts/*`).

```
src/frontend/
  js/        ES modules: app orchestrator + tokens, strings, errors, chart, footprint,
             ta, icons, chat, risk, media, security, ui
  styles/    5-layer CSS (tokens, base, layout, components, themes) + index.css
  fonts/     Self-hosted Inter + Playfair Display subset WOFF2 (OFL) and licenses
```

Build (needs Node + esbuild; either `npm install` once or set `ESBUILD_BIN`):

```
npm run build        # or: ESBUILD_BIN=/path/to/esbuild node scripts/build_frontend.mjs
npm run test:unit    # node --test tests-js/*.test.mjs (no extra dependencies)
```

Do not edit `api/static/built/*` by hand. Fonts are OFL-licensed; see
`fonts/LICENSE-Inter.txt` and `fonts/LICENSE-PlayfairDisplay.txt`.
