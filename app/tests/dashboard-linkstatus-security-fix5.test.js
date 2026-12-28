// Lane 4904: lane 4899 security blocker. A revoked proxy as
// recordedLinks must name rebuilt_mismatch, never throw out of
// a served row, and the same guard holds direct in linkStatusFor.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  cleanServedRow, linkStatusFor, recordedLinkSources,
} from '../board-product/src/index.js';

const CANON = 'https://www.sportybet.com/ng/?shareCode=STEADY5';

const revoked = () => {
  const { proxy, revoke } = Proxy.revocable([CANON], {});
  revoke();
  return proxy;
};

test('revoked recordedLinks names mismatch on a served row', () => {
  const row = cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, recordedLinks: revoked() },
    { category: 'steady_5' });
  assert.equal(row.linkStatus, 'rebuilt_mismatch');
  assert.equal(row.loadUrl, CANON);
  assert.equal(row.code, 'STEADY5');
});

test('revoked recordedLinks names mismatch through the helper', () => {
  const sources = recordedLinkSources(
    { loadUrl: CANON, recordedLinks: revoked() });
  assert.equal(linkStatusFor('STEADY5', sources), 'rebuilt_mismatch');
});

test('revoked proxy direct to linkStatusFor names mismatch', () => {
  assert.equal(linkStatusFor('STEADY5', revoked()), 'rebuilt_mismatch');
});

test('honest paths unchanged beside the guard', () => {
  assert.equal(linkStatusFor('STEADY5', [CANON]), 'canonical');
  assert.equal(linkStatusFor('STEADY5', CANON), 'canonical');
  assert.equal(linkStatusFor(null, revoked()), 'no_code');
  const row = cleanServedRow(
    { code: 'STEADY5', loadUrl: CANON, recordedLinks: [CANON] },
    { category: 'steady_5' });
  assert.equal(row.linkStatus, 'canonical');
  assert.equal(row.loadUrl, CANON);
});
