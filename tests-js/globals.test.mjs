// Regression tests for scripts/check_frontend_globals.mjs (CI import/global guard).
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkFrontendGlobals, escapeRegExp } from '../scripts/check_frontend_globals.mjs';

const dir = () => fs.mkdtempSync(path.join(os.tmpdir(), 'sika-globals-'));

test('flags an export used without an import', () => {
  const d = dir();
  fs.writeFileSync(path.join(d, 'a.js'), 'export function fooBar() {}\n');
  fs.writeFileSync(path.join(d, 'b.js'), 'fooBar();\n');
  const res = checkFrontendGlobals(d);
  assert.equal(res.ok, false);
  assert.deepEqual(res.missing.map((m) => m.name), ['fooBar']);
});

test('accepts the same export when imported', () => {
  const d = dir();
  fs.writeFileSync(path.join(d, 'a.js'), 'export function fooBar() {}\n');
  fs.writeFileSync(path.join(d, 'b.js'), "import { fooBar } from './a.js';\nfooBar();\n");
  assert.equal(checkFrontendGlobals(d).ok, true);
});

test('export names with $ are matched literally', () => {
  const d = dir();
  fs.writeFileSync(path.join(d, 'a.js'), 'export const $x = 1;\n');
  fs.writeFileSync(path.join(d, 'b.js'), '$x;\n');
  const res = checkFrontendGlobals(d);
  assert.equal(res.ok, false);
  assert.deepEqual(res.missing.map((m) => m.name), ['$x']);
});

test('escapeRegExp escapes backslashes and every metacharacter', () => {
  assert.equal(escapeRegExp('a\\b$'), 'a\\\\b\\$');
  assert.equal(escapeRegExp('x.y*(z)?[1]{2}|^+'), 'x\\.y\\*\\(z\\)\\?\\[1\\]\\{2\\}\\|\\^\\+');
});
