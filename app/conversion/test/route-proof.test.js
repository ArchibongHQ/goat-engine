// PROD-013: only proven conversion routes are offered or claimed.
import test from 'node:test';
import assert from 'node:assert/strict';
import { assessConversionRoute, publicRouteClaim }
  from '../src/route-proof.js';

const today = '2026-12-23';
const proof = {
  fixtureId: 'saved-code-001', loadVerified: true, legsChecked: 5,
  skippedReasons: [], checkedAt: '2026-12-20',
};

test('route with fresh load-verified proof is proven', () => {
  const r = assessConversionRoute(
    { pair: 'sportybet to betking', proof }, { today });
  assert.equal(r.proven, true);
});

test('missing, stale, and unverified proof are refused with reasons', () => {
  assert.equal(assessConversionRoute({ pair: 'a to b' }, { today }).proven,
    false);
  const stale = assessConversionRoute(
    { pair: 'a to b', proof: { ...proof, checkedAt: '2026-10-01' } },
    { today });
  assert.equal(stale.proven, false);
  assert.ok(stale.reasons.some((x) => /older than 30 days/.test(x)));
  const unverified = assessConversionRoute(
    { pair: 'a to b', proof: { ...proof, loadVerified: false } }, { today });
  assert.equal(unverified.proven, false);
  const silentSkip = assessConversionRoute(
    { pair: 'a to b', proof: { ...proof, skippedReasons: undefined } },
    { today });
  assert.equal(silentSkip.proven, false);
});

test('public claim counts only proven routes, zero said plainly', () => {
  const none = publicRouteClaim([{ pair: 'a to b' }], { today });
  assert.equal(none.provenCount, 0);
  assert.match(none.wording, /Zero live conversion routes/);
  const one = publicRouteClaim(
    [{ pair: 'a to b', proof }, { pair: 'c to d' }], { today });
  assert.equal(one.provenCount, 1);
  assert.deepEqual(one.provenPairs, ['a to b']);
  assert.equal(one.refused.length, 1);
});
