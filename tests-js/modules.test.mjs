// Phase 1B module checks: chat markdown + risk pure helpers as ES modules.
import assert from 'node:assert/strict';
import test from 'node:test';

import { chatTime, mdToHtml } from '../src/frontend/js/chat.js';
import { riDispUsd, riNum, riParsePositions, riSigned, riTrickClass, riUsd, setRiskHideUsd } from '../src/frontend/js/risk.js';

test('chat markdown renders headings, emphasis, lists and escapes HTML', () => {
  const html = mdToHtml('# Hello **world**\n\n- one\n- two\n\n`x<y`');
  assert.match(html, /<div class="md-h">Hello <strong>world<\/strong><\/div>/);
  assert.match(html, /<ul><li>one<\/li><li>two<\/li><\/ul>/);
  assert.match(html, /<code>x&lt;y<\/code>/);
  assert.ok(chatTime(0) === '');
});

test('risk helpers parse positions and format numbers safely', () => {
  assert.equal(riNum(75.4, 0, 'th'), '75th');
  assert.equal(riNum(null), '–');
  assert.equal(riSigned(1.234, 2), '+1.23%');
  assert.equal(riUsd(-1234.5, 0), '-$1,235');
  assert.equal(riTrickClass('Fake diversification'), 'warn');
  assert.deepEqual(riParsePositions('BTC: 5000, ETH: -3000'), {
    ok: true,
    positions: { BTC: 5000, ETH: -3000 },
  });
  assert.equal(riParsePositions('BTC: 0').ok, false);
  setRiskHideUsd(true);
  assert.equal(riDispUsd(1234), '•••');
  setRiskHideUsd(false);
  assert.equal(riDispUsd(1234), '$1,234');
});
