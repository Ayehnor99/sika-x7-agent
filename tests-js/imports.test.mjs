// Frontend ES-module integrity: every sibling export used must be imported.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { checkFrontendGlobals } from '../scripts/check_frontend_globals.mjs';

test('frontend modules import every sibling-module helper they reference', () => {
  const res = checkFrontendGlobals();
  assert.equal(res.ok, true, JSON.stringify(res, null, 2));
  assert.deepEqual(res.missing, []);
  assert.deepEqual(res.badImports, []);
});

test('globals check catches a missing sibling import like mapErrorCode', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'sika-globals-'));
  try {
    fs.writeFileSync(path.join(dir, 'errors.js'), 'export function mapErrorCode(code) { return String(code); }\n');
    fs.writeFileSync(path.join(dir, 'media.js'), "export function run(){ return mapErrorCode('x'); }\n");
    const res = checkFrontendGlobals(dir);
    assert.equal(res.ok, false);
    assert.equal(res.missing.length, 1);
    assert.equal(res.missing[0].name, 'mapErrorCode');
    assert.equal(res.missing[0].file, 'media.js');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
