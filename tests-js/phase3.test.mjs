import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

const ROOT = new URL('../', import.meta.url);
const read = (p) => fs.readFileSync(new URL(p, ROOT), 'utf8');

function varBlock(css, selector) {
  const i = css.indexOf(selector);
  assert.ok(i >= 0, selector);
  const start = css.indexOf('{', i);
  let depth = 0;
  for (let j = start; j < css.length; j++) {
    if (css[j] === '{') depth++;
    else if (css[j] === '}') {
      depth--;
      if (depth === 0) return css.slice(start + 1, j);
    }
  }
  throw new Error('unclosed ' + selector);
}
function vars(css, selector) {
  const out = {};
  for (const m of varBlock(css, selector).matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)) {
    out[m[1]] = m[2].trim();
  }
  return out;
}
function rgb(hex) {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  assert.ok(m, 'strict 6-digit hex token: ' + hex);
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function lum([r, g, b]) {
  const f = (v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function ratio(a, b) {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
function blend(fg, bg, alpha) {
  return [0, 1, 2].map((i) => Math.round(fg[i] * alpha + bg[i] * (1 - alpha)));
}

test('obsidian canvas text/fill pairs meet WCAG AA on #0b0b0b', () => {
  const tokens = read('src/frontend/styles/tokens.css');
  const themes = read('src/frontend/styles/themes.css');
  const base = vars(tokens, ':root {');
  assert.equal(base.well.toLowerCase(), '#0b0b0b');
  const bg = rgb(base.well);
  const schemes = {
    tv: vars(themes, ':root[data-theme="dark"][data-scheme="tv"]'),
    bn: vars(themes, ':root[data-theme="dark"][data-scheme="bn"]'),
    bo: vars(themes, ':root[data-theme="dark"][data-scheme="bo"]'),
  };
  for (const [scheme, over] of Object.entries(schemes)) {
    const merged = { ...base, ...over };
    const text = ['fg', 'fg-hi', 'mut', 'up-text', 'dn-text', 'fp-text', 'gold', 'white'];
    for (const key of text) {
      const c = ratio(rgb(merged[key]), bg);
      assert.ok(c >= 4.5, `${scheme} --${key} on well: ${c.toFixed(2)}`);
    }
    // POC row: gold fill at 14% over the well; text must stay readable.
    const pocBg = blend(rgb(merged.gold), bg, 0.14);
    for (const key of ['fp-text', 'fg-hi', 'white', 'gold']) {
      const c = ratio(rgb(merged[key]), pocBg);
      assert.ok(c >= 4.5, `${scheme} POC --${key}: ${c.toFixed(2)}`);
    }
    // Imbalance text over the strongest row tint.
    for (const side of ['up', 'dn']) {
      const tint = blend(rgb(merged[side]), bg, 0.42);
      const c = ratio(rgb(merged.white), tint);
      assert.ok(c >= 4.5, `${scheme} imbalance white on ${side}: ${c.toFixed(2)}`);
    }
  }
});

test('CSS colour literals live only in token and theme layers', () => {
  const literal = /#[0-9a-f]{3,8}\b|\brgba?\(|\bhsla?\(/i;
  for (const name of ['base.css', 'layout.css', 'components.css']) {
    const css = read('src/frontend/styles/' + name);
    const hit = literal.exec(css);
    assert.equal(hit, null, `${name}: ${hit && css.slice(Math.max(0, hit.index - 40), hit.index + 60)}`);
  }
});

test('user-visible UI and built bundle contain no vendor or env strings', () => {
  const banned = /tavily|openrouter|deepseek|gemini|groq|\.env|api_key/i;
  const html = read('src/sika_x7_agent/api/static/sika_x7_ui.html');
  const jsDir = new URL('src/frontend/js/', ROOT);
  const js = fs.readdirSync(jsDir).filter((f) => f.endsWith('.js')).map((f) => fs.readFileSync(new URL(f, jsDir), 'utf8')).join('\n');
  const built = read('src/sika_x7_agent/api/static/built/app.js');
  for (const [name, text] of [['html', html], ['js', js], ['built', built]]) {
    const m = banned.exec(text);
    assert.equal(m, null, `${name}: ${m && text.slice(Math.max(0, m.index - 60), m.index + 80)}`);
  }
  assert.match(html, /Sika brief/);
  assert.match(html, /id="benVidSearch"[^>]*>Search</);
  assert.match(html, /Access key \(session only\)/);
});
