// Phase 4–5 frontend contracts: pan direction, mobile ergonomics, a11y and state coverage.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { panOffset, UI, intlNum } from '../src/frontend/js/strings.js';
import { ICONS, setIcon } from '../src/frontend/js/icons.js';

const ROOT = new URL('../', import.meta.url);
const read = (p) => fs.readFileSync(new URL(p, ROOT), 'utf8');
const html = read('src/sika_x7_agent/api/static/sika_x7_ui.html');
const css = ['base.css', 'layout.css', 'components.css', 'themes.css', 'tokens.css']
  .map((f) => read('src/frontend/styles/' + f)).join('\n');
const appJs = read('src/frontend/js/app.js');
const mediaJs = read('src/frontend/js/media.js');
const built = read('src/sika_x7_agent/api/static/built/app.js');

test('panOffset: dragging right moves chart content right (X increases)', () => {
  const len = 50, pr = 400, bw = 8;
  const X = (i, off) => pr - (len - 1 - i + off) * bw - bw / 2;
  const off0 = 8;
  const i = len - 1;
  const offRight = panOffset(off0, 40, bw);
  const offLeft = panOffset(off0, -40, bw);
  assert.ok(offRight < off0, 'positive dx decreases offset');
  assert.ok(X(i, offRight) > X(i, off0), 'positive dx moves candles right');
  assert.ok(offLeft > off0, 'negative dx increases offset');
  assert.ok(X(i, offLeft) < X(i, off0), 'negative dx moves candles left');
  assert.equal(panOffset(off0, 0, bw), off0);
  assert.equal(panOffset(off0, 40, 0), off0 - 40);
});

test('plain labels and Intl formatting helpers are centralized', () => {
  assert.equal(UI.highFragility, 'High fragility');
  assert.equal(UI.longLiq, 'Long liq');
  assert.equal(UI.shortLiq, 'Short liq');
  assert.equal(UI.colorsBlueOrange, 'Colors: Blue/Orange');
  assert.equal(UI.apiKey, 'API key');
  assert.equal(intlNum(47000, 1), '47,000.0');
  assert.equal(intlNum(1234.5, 2), '1,234.50');
  assert.equal(intlNum(null), '—');
  assert.match(read('src/frontend/js/strings.js'), /new Intl\.NumberFormat/);
  assert.match(appJs, /intlNum\(/);
  assert.match(appJs, /UI\.highFragility/);
});

test('phase 4–5 mobile viewport, sheet, chart and Copilot contracts', () => {
  assert.match(html, /name="viewport"[^>]*viewport-fit=cover/);
  assert.doesNotMatch(html, /maximum-scale=1\.0|user-scalable=no/);
  assert.match(css, /touch-action:\s*none/);
  assert.match(css, /\.right-dock\[data-snap="full"\][^}]*min\(82dvh/);
  assert.match(css, /grid-template-rows:\s*auto minmax\(55dvh, 1fr\) auto auto/);
  assert.match(css, /\.chart-area\s*\{[^}]*min-height:\s*55dvh/);
  assert.match(css, /min-height:\s*360px/);
  assert.match(css, /\.sika-msgs\s*\{[^}]*flex:\s*1 1 0[^}]*min-height:\s*0/);
  assert.match(css, /\.sika-form\s*\{[^}]*flex-shrink:\s*0/);
  assert.match(css, /height:\s*56px/);
  assert.match(css, /\.app\s*\{[^}]*grid-template-areas:\s*"header" "workspace" "deck" "toolbar"/);
  assert.match(css, /\.panel-deck\[data-mobile-tab="media"\] > #benBar/);
  assert.match(css, /html\.deck-sheet-open \.panel-deck/);
  assert.match(appJs, /function setDeckSheet/);
  assert.match(appJs, /function compactDeckPortrait/);
  assert.match(html, /id="benMusBack"/);
  assert.match(mediaJs, /benMusBack.*stopMusic/);
  assert.match(html, /id="sikaInfoBtn"/);
  assert.match(html, /id="sikaPanelNote"/);
  assert.match(appJs, /setDockSnap\('full'\)/);
  assert.match(appJs, /Risk Intel · <b>/);
});

test('Phase 4–5 interaction, state and accessibility contracts', () => {
  // Pointer drag uses the shared pan math and inertia helpers exist.
  assert.match(appJs, /panOffset\(/);
  assert.match(appJs, /startPanInertia/);
  assert.match(appJs, /stopPanInertia/);
  assert.match(appJs, /pointerdown/);
  // Latest pill merged; fpLiveBtn stays in the DOM hidden for compatibility.
  assert.match(html, /id="fpLiveBtn"[^>]*style="display:none"/);
  assert.match(appJs, /syncFpLiveUI/);
  // Panel states and offline/stale/contrast/forced-colors.
  assert.match(appJs, /function setPanelState/);
  assert.match(appJs, /syncOnlineState/);
  assert.match(css, /\.panel-state/);
  assert.match(css, /panel-state\[data-kind="stale"\]/);
  assert.match(css, /panel-state\[data-kind="empty"\]/);
  assert.match(css, /html\.is-offline/);
  assert.match(css, /prefers-contrast:\s*more/);
  assert.match(css, /forced-colors:\s*active/);
  assert.match(css, /\.sr-only/);
  assert.match(css, /\.sika-stop\[hidden\][^{]*\{[^}]*display:\s*none/);
  assert.doesNotMatch(css, /\.sika-panel\s*\{\s*position:\s*relative/);
  assert.match(read('src/frontend/styles/themes.css'), /@media \(prefers-contrast:\s*more\)[\s\S]*--mut:\s*var\(--fg\)/);
  assert.match(appJs, /baseAsset\(\)/);
  assert.match(appJs, /fv\(meta\.oi\) \+ ' ' \+ baseAsset\(\)/);
  assert.match(appJs, /fv\(lq\) \+ ' ' \+ baseAsset\(\)/);
  assert.match(html, /id="toast"[^>]*role="status"/);
  assert.match(html, /id="srChart"[^>]*class="sr-only"/);
  assert.match(html, /id="shortcutsModal"[^>]*role="dialog"/);
  assert.match(appJs, /function openShortcuts/);
  assert.match(appJs, /role="tablist"/);
  assert.match(appJs, /setAttribute\('aria-selected'/);
  assert.match(appJs, /setAttribute\('aria-pressed'/);
  assert.match(css, /user-select:\s*text/);
  // Offloading telemetry while interacting.
  assert.match(appJs, /function isInteracting/);
  assert.match(appJs, /lastDomPaint/);
  // Light legend swatch uses text token.
  const light = read('src/frontend/styles/themes.css').split(':root[data-theme="light"]')[1] || read('src/frontend/styles/themes.css');
  assert.match(light, /--chip-swatch:\s*var\(--fg\)/);
  assert.match(mediaJs, /setVidState/);
  assert.match(mediaJs, /data-kind="loading"/);
  // Single icon set and no leaked provider names in built assets.
  assert.ok(Object.keys(ICONS).length > 10);
  assert.equal(typeof setIcon, 'function');
  assert.doesNotMatch(appJs + mediaJs + html + built, /YouTube \(Tavily\)|TAVILY|tavily/i);
});

test('P2.5 collision fixes and Phase 5 contrast/copy contracts', () => {
  assert.match(appJs, /Order flow from \$\{hhmm\}/);
  assert.match(appJs, /● Order flow since \$\{hhmm\}/);
  assert.match(appJs, /fillStyle = C\.hud/);
  assert.match(appJs, /Math\.abs\(y - \(liveTickY \+ 0\.5 \/ dpr\)\) > 14/);
  assert.match(css, /#benPqcBtn\s*\{\s*position:\s*static/);
  assert.match(appJs, /ctx\.font = '700 11px Inter, sans-serif'; ctx\.textAlign = 'left'; ctx\.textBaseline = 'middle';/);
  // No >30% indicator sub-pane budget: candles keep >=70% of the canvas.
  assert.match(appJs, /const budget = Math\.floor\(totalH \* 0\.30\)/);
});
