import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanServedRow } from '../board-product/src/index.js';

const leg = (i) => ({ event_id: `e${i}`, market: 'Over/Under',
  specifier: 'total=2.5', outcome: 'Over' });
const sub = (i, code, legs = [leg(i)], id = `singles_basket:0${i}`) => ({
  subentry_id: id, subentry_index: i, state: 'bookable', code, legs });
const row = (subentries) => cleanServedRow(
  { category: 'singles_basket', status: 'booked', subentries },
  { category: 'singles_basket', name: 'Singles Basket' });

test('served basket status follows final deduped subentries', () => {
  const dup = row([sub(1, 'AAA111'), sub(2, 'AAA111')]);
  assert.equal(dup.status, 'empty');
  assert.deepEqual(dup.subentries.map((x) => x.code), [null, null]);
  const ok = row([sub(1, 'AAA111'), sub(2, 'BBB222')]);
  assert.equal(ok.status, 'booked');
  assert.deepEqual(ok.subentries.map((x) => x.code), ['AAA111', 'BBB222']);
});

test('served basket refuses duplicate, missing, no-leg and multi-leg', () => {
  for (const subs of [
    [sub(1, 'AAA111'), sub(2, 'BBB222', [leg(1)])],
    [sub(1, 'AAA111', [leg(1)], null), sub(2, 'BBB222')],
    [sub(1, 'AAA111', []), sub(2, 'BBB222')],
    [sub(1, 'AAA111', [leg(1), leg(2)]), sub(2, 'BBB222')],
    [sub(1, 'AAA111', [{ event_id: 'e1', market: 'M', selection: 'Over' }]),
      sub(2, 'BBB222', [{ eventId: 'e1', market_name: 'M', outcome: 'Over' }])],
  ]) {
    const got = row(subs);
    assert.equal(got.status, 'empty');
    assert.deepEqual(got.subentries.map((x) => x.code), [null, null]);
    assert.ok(got.subentries.every((x) => x.state === 'named_exception'));
  }
});
