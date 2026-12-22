// Phase 0 frontend unit tests — dependency-free via node:test + vm.
// Run: node --test tests-js/phase0.test.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const html = fs.readFileSync(
  new URL('../src/sika_x7_agent/api/static/sika_x7_ui.html', import.meta.url),
  'utf8',
);
const match = /<script id="phase0-math">([\s\S]*?)<\/script>/.exec(html);
assert.ok(match, 'phase0-math inline script must exist');
const ctx = vm.createContext({});
vm.runInContext(match[1], ctx);
const P = ctx.SikaPhase0;

test('withAlpha supports #rgb, #rrggbb, rgb()/rgba() and clamps alpha', () => {
  assert.equal(P.withAlpha('#fff', 0.5), 'rgba(255,255,255,0.5)');
  assert.equal(P.withAlpha('#10b981', 0x88 / 255), 'rgba(16,185,129,0.533)');
  assert.equal(P.withAlpha('rgb(1, 2, 3)', 0.25), 'rgba(1,2,3,0.25)');
  assert.equal(P.withAlpha('rgba(10,20,30,0.4)', 2), 'rgba(10,20,30,1)');
  assert.equal(P.withAlpha('#10b981', -1), 'rgba(16,185,129,0)');
  assert.equal(P.withAlpha('not-a-color', 0.5), 'not-a-color');
});

test('fv renders null/NaN as em dash and formats magnitudes', () => {
  assert.equal(P.fv(null), '—');
  assert.equal(P.fv(undefined), '—');
  assert.equal(P.fv(NaN), '—');
  assert.equal(P.fv(1500), '1.50K');
  assert.equal(P.fv(-2e6), '-2.00M');
  assert.equal(P.fv(12.345), '12.35');
});

test('formatAxisTick handles intraday, midnight, month and year rollover (UTC)', () => {
  const t = (y, m, d, h = 0, mi = 0) => Date.UTC(y, m, d, h, mi);
  assert.equal(P.formatAxisTick(null, null, 3600e3, true), '');
  assert.equal(P.formatAxisTick(t(2026, 11, 22, 7), t(2026, 11, 22, 6), 3600e3, true), '07:00');
  assert.equal(P.formatAxisTick(t(2026, 11, 22, 0), t(2026, 11, 21, 23), 3600e3, true), '22 Dec');
  assert.equal(P.formatAxisTick(t(2026, 11, 1, 0), t(2026, 10, 30, 23), 86400e3, true), 'Dec');
  assert.equal(P.formatAxisTick(t(2027, 0, 1, 0), t(2026, 11, 31, 23), 86400e3, true), '2027');
  assert.equal(P.formatFullTime(t(2026, 11, 22, 7, 5), true), '22 Dec 2026 07:05');
});

test('mapErrorCode maps known codes and falls back safely', () => {
  assert.equal(P.mapErrorCode('market_data_failed'), 'Market data request failed. Try again shortly.');
  assert.equal(P.mapErrorCode('unknown_new_code', 'Fallback message'), 'Fallback message');
  assert.equal(P.mapErrorCode('', null), 'Request failed. Try again.');
  assert.equal(P.ERROR_TEXT['video_search_failed'], 'Video search failed. Try again shortly.');
});

test('fpResolveBarTotals marks partial bars and sources Pulse volume/delta from kline', () => {
  const lotsToNum = (v, ld) => Number(v) / 10 ** ld;
  const partialBar = {
    fp: true, pt: true, ld: 0,
    bL: 10n, aL: 30n, tL: 40n, dL: 20n, mnL: 0n, mxL: 20n, llL: 2n, lsL: 3n,
  };
  // Footprint saw only 40 (delta +20); kline says 100 volume, taker buy 70 => delta +40.
  const withKline = P.fpResolveBarTotals(partialBar, { v: 100, tbv: 70 }, 0, lotsToNum);
  assert.equal(withKline.v, 100);
  assert.equal(withKline.d, 40);
  assert.equal(withKline.bv, 30);
  assert.equal(withKline.av, 70);
  assert.equal(withKline.minD, 0);
  assert.equal(withKline.maxD, 20);
  assert.equal(withKline.liqL, 2);

  // Partial without taker-buy volume must show unknown delta/aggressor split, never invent it.
  const noTbv = P.fpResolveBarTotals(partialBar, { v: 100, tbv: null }, 0, lotsToNum);
  assert.equal(noTbv.v, 100);
  assert.equal(noTbv.d, null);
  assert.equal(noTbv.bv, null);
  assert.equal(noTbv.av, null);

  // Complete footprint bar keeps its own trade totals.
  const complete = P.fpResolveBarTotals({ ...partialBar, pt: false }, { v: 100, tbv: 70 }, 0, lotsToNum);
  assert.equal(complete.v, 40);
  assert.equal(complete.d, 20);

  // Plain OHLC kline bar derives delta from taker-buy volume.
  const ohlc = P.fpResolveBarTotals(null, { v: 100, tbv: 30 }, 0, lotsToNum);
  assert.equal(ohlc.v, 100);
  assert.equal(ohlc.d, -40);
  assert.equal(ohlc.bv, 70);
  assert.equal(ohlc.av, 30);
  assert.equal(ohlc.minD, -40);
  assert.equal(ohlc.maxD, 0);
});

test('rollTps computes a rolling 5-second trade rate and prunes old samples', () => {
  const q = [1000, 4000];
  assert.equal(P.rollTps(q, 6000, 5000), 0.4);
  assert.deepEqual([...q], [1000, 4000]);
  assert.equal(P.rollTps(q, 6001, 5000), 0.2);
  assert.deepEqual([...q], [4000]);
  assert.equal(P.rollTps([], 9000, 5000), 0);
});
