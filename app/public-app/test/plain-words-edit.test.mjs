// PROD-015: plain words edit, ambiguity refusal, verified rebook.
import test from 'node:test';
import assert from 'node:assert/strict';
import { applyPlainWordsEdit, rebookEditedSlip }
  from '../plain-words-edit.mjs';

const legs = [
  { match: 'Arsenal v Chelsea', market: '1X2', specifier: '',
    outcome: 'Home', odds: 2.1 },
  { match: 'Liverpool v Arsenal', market: 'Over/Under',
    specifier: '2.5', outcome: 'Over', odds: 1.8 },
];

test('remove and change list their changes', () => {
  const removed = applyPlainWordsEdit(legs, 'remove Chelsea');
  assert.equal(removed.status, 'edited');
  assert.equal(removed.legs.length, 1);
  assert.match(removed.changes[0], /Removed Arsenal v Chelsea/);
  const changed = applyPlainWordsEdit(legs, 'change Liverpool to Under');
  assert.equal(changed.status, 'edited');
  assert.equal(changed.legs[1].outcome, 'Under');
  assert.equal(changed.legs[1].odds, null);
});

test('ambiguous, unknown, and unclear instructions refuse', () => {
  const ambiguous = applyPlainWordsEdit(legs, 'remove Arsenal');
  assert.equal(ambiguous.status, 'refused');
  assert.match(ambiguous.reason, /more than one leg/);
  assert.equal(applyPlainWordsEdit(legs, 'remove Madrid').status, 'refused');
  assert.equal(applyPlainWordsEdit(legs, 'make it better').status, 'refused');
  assert.equal(applyPlainWordsEdit([legs[0]], 'remove Chelsea').status,
    'refused');
});

test('rebook needs booker and verifier, mismatch withholds code', async () => {
  const unwired = await rebookEditedSlip({ legs });
  assert.equal(unwired.status, 'unavailable');
  assert.equal(unwired.code, null);
  const mismatch = await rebookEditedSlip({ legs,
    booker: async () => ({ code: 'NEW1' }),
    verifier: async () => [legs[0]] });
  assert.equal(mismatch.status, 'refused');
  assert.equal(mismatch.code, null);
  const ok = await rebookEditedSlip({ legs,
    booker: async () => ({ code: 'NEW1' }),
    verifier: async () => [...legs].reverse() });
  assert.equal(ok.status, 'verified');
  assert.equal(ok.code, 'NEW1');
});
