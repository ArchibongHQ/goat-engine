// PROD-014: guest code resolution is live-verified or honest.
import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveGuestCode, suppliedLegsLabel }
  from '../live-code-resolution.mjs';

const leg = { match: 'Arsenal v Chelsea', market: '1X2',
  specifier: '', outcome: 'Home', odds: 2.1 };

test('no resolver wired means unavailable, no invented legs', async () => {
  const r = await resolveGuestCode({ code: 'ABC123' });
  assert.equal(r.status, 'unavailable');
  assert.equal(r.legs, null);
  assert.equal(r.verified, false);
  assert.match(r.reason, /not wired yet/);
  assert.match(suppliedLegsLabel(), /not been verified/);
});

test('resolver failure and malformed legs are named', async () => {
  const down = await resolveGuestCode({ code: 'ABC123',
    resolver: async () => { throw new Error('down'); } });
  assert.equal(down.status, 'unavailable');
  assert.equal(down.legs, null);
  const bad = await resolveGuestCode({ code: 'ABC123',
    resolver: async () => [{ ...leg, odds: 0.9 }, { match: 'x' }] });
  assert.equal(bad.status, 'refused');
  assert.match(bad.reason, /leg 1/);
  assert.match(bad.reason, /leg 2/);
});

test('well formed live legs resolve as verified', async () => {
  const r = await resolveGuestCode({ code: 'ABC123',
    resolver: async () => [leg] });
  assert.equal(r.status, 'resolved');
  assert.equal(r.verified, true);
  assert.equal(r.legs.length, 1);
  const empty = await resolveGuestCode({ code: '  ',
    resolver: async () => [leg] });
  assert.equal(empty.status, 'refused');
});
