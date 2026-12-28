// Lane 4864: lane 4860 security blocker. A proxy recordedLinks
// whose length shrinks between reads must not hide a forged
// source past the bound, on any served path.
import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanServedRow, recordedLinkSources } from '../board-product/src/index.js';

const CANON = 'https://www.sportybet.com/ng/?shareCode=STEADY5';
const FORGED = 'javascript:alert(1)';

const shrinking = () => {
  let reads = 0;
  const arr = [...Array(2000).fill(CANON), FORGED];
  return new Proxy(arr, {
    get(t, k, r) {
      if (k === 'length') { reads += 1; return reads === 1 ? 2001 : 2000; }
      return Reflect.get(t, k, r);
    },
  });
};

test('shrinking-length proxy recordedLinks names mismatch', () => {
  const row = cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, recordedLinks: shrinking() },
    { category: 'steady_5' });
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.ok(!JSON.stringify(row).includes('javascript'));
});

test('shared helper reads recordedLinks field once', () => {
  let calls = 0;
  const row = { loadUrl: CANON };
  Object.defineProperty(row, 'recordedLinks', {
    get() { calls += 1; return calls === 1 ? [FORGED] : [CANON]; },
  });
  const sources = recordedLinkSources(row);
  assert.equal(calls, 1);
  assert.ok(sources.includes(FORGED));
});

test('throwing length proxy names mismatch, honest bound stays canonical', () => {
  const arr = [...Array(2000).fill(CANON), FORGED];
  const px = new Proxy(arr, {
    get(t, k, r) {
      if (k === 'length') throw new Error('x');
      return Reflect.get(t, k, r);
    },
  });
  assert.equal(cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, recordedLinks: px },
    { category: 'steady_5' }).linkStatus, 'rebuilt_mismatch');
  assert.equal(cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON,
      recordedLinks: Array(2000).fill(CANON) },
    { category: 'steady_5' }).linkStatus, 'canonical');
});
