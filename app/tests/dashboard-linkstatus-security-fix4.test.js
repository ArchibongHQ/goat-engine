// Lane 4890: lane 4881 security blocker. A recordedLinks proxy
// whose length lies low must not hide a forged source inside
// the bound, on any served path sharing the helper.
import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanServedRow, recordedLinkSources } from '../board-product/src/index.js';

const CANON = 'https://www.sportybet.com/ng/?shareCode=STEADY5';
const FORGED = 'javascript:alert(1)';

const lyingLength = (entries, claimed) => new Proxy(entries, {
  get(t, k, r) {
    if (k === 'length') return typeof claimed === 'function' ? claimed() : claimed;
    return Reflect.get(t, k, r);
  },
});

const status = (recordedLinks) => cleanServedRow(
  { code: 'STEADY5', loadUrl: CANON, recordedLinks },
  { category: 'steady_5' });

test('low length lie cannot hide a forged source inside the bound', () => {
  for (const [entries, claimed] of [
    [[FORGED], 0],
    [[CANON, FORGED], 1],
    [[CANON, CANON, CANON, CANON, CANON, FORGED], 0],
    [[FORGED], -1],
    [[CANON], 0],
  ]) {
    const row = status(lyingLength(entries, claimed));
    assert.equal(row.linkStatus, 'rebuilt_mismatch');
    assert.equal(row.loadUrl, CANON);
    assert.ok(!JSON.stringify(row).includes('javascript'));
  }
});

test('length shrinking inside the snapshot cannot hide a forged source', () => {
  let reads = 0;
  const px = lyingLength([CANON, FORGED], () => {
    reads += 1;
    return reads === 1 ? 2 : 1;
  });
  assert.equal(status(px).linkStatus, 'rebuilt_mismatch');
});

test('honest canonical and sparse recorded links stay canonical', () => {
  assert.equal(status([CANON, CANON]).linkStatus, 'canonical');
  const sparse = [];
  sparse[5] = CANON;
  assert.equal(status(sparse).linkStatus, 'canonical');
  assert.equal(status(Array(2000).fill(CANON)).linkStatus, 'canonical');
  assert.ok(recordedLinkSources({ loadUrl: CANON, recordedLinks: [CANON] })
    .includes(CANON));
});
