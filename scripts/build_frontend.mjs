// Phase 1B frontend build: bundle modular JS + CSS with esbuild and copy self-hosted fonts.
// Output is served by FastAPI from src/sika_x7_agent/api/static/built at /assets/*.
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const OUT = path.join(ROOT, 'src/sika_x7_agent/api/static/built');
const ENTRY_JS = path.join(ROOT, 'src/frontend/js/app.js');
const ENTRY_CSS = path.join(ROOT, 'src/frontend/styles/index.css');
const FONT_DIR = path.join(ROOT, 'src/frontend/fonts');

function findEsbuild() {
  const candidates = [
    process.env.ESBUILD_BIN,
    path.join(ROOT, 'node_modules/.bin/esbuild'),
    path.join(ROOT, 'node_modules/esbuild/bin/esbuild'),
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  const probe = spawnSync('esbuild', ['--version'], { encoding: 'utf8' });
  if (probe.status === 0) return 'esbuild';
  throw new Error(
    'esbuild not found. Run `npm install` (or set ESBUILD_BIN to an esbuild binary).',
  );
}

function run(bin, args, label) {
  const res = spawnSync(bin, args, { encoding: 'utf8' });
  if (res.status !== 0) {
    process.stderr.write(res.stdout || '');
    process.stderr.write(res.stderr || '');
    throw new Error(`${label} failed (exit ${res.status})`);
  }
  return res;
}

const esbuild = findEsbuild();
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(path.join(OUT, 'fonts'), { recursive: true });

run(
  esbuild,
  [
    ENTRY_JS,
    '--bundle',
    '--format=esm',
    '--target=es2022',
    '--charset=utf8',
    '--legal-comments=none',
    `--outfile=${path.join(OUT, 'app.js')}`,
  ],
  'JS bundle',
);
run(
  esbuild,
  [
    ENTRY_CSS,
    '--bundle',
    '--target=es2022',
    '--charset=utf8',
    '--legal-comments=none',
    '--external:/assets/*',
    `--outfile=${path.join(OUT, 'app.css')}`,
  ],
  'CSS bundle',
);
// esbuild emits per-source comments; keep built app.css starting directly with the layer order.
const cssPath = path.join(OUT, 'app.css');
let bundledCss = fs.readFileSync(cssPath, 'utf8');
bundledCss = bundledCss.replace(/\/\* src\/frontend\/styles\/[^*]+ \*\/\n?/g, '');
fs.writeFileSync(cssPath, bundledCss);

let fontCount = 0;
for (const name of fs.readdirSync(FONT_DIR)) {
  if (!name.endsWith('.woff2')) continue;
  fs.copyFileSync(path.join(FONT_DIR, name), path.join(OUT, 'fonts', name));
  fontCount++;
}

const jsSize = fs.statSync(path.join(OUT, 'app.js')).size;
const cssSize = fs.statSync(path.join(OUT, 'app.css')).size;
console.log(
  `[build] app.js ${(jsSize / 1024).toFixed(1)} KB · app.css ${(cssSize / 1024).toFixed(1)} KB · ${fontCount} woff2`,
);
