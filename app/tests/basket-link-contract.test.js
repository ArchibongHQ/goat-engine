import test from 'node:test';
import assert from 'node:assert/strict';
import { cleanFeatured12, cleanServedRow } from '../board-product/src/index.js';

const leg = (i) => ({ event_id: `e${i}`, market: 'Over/Under',
  specifier: 'total=2.5', outcome: 'Over' });
const sub = (i, code, legs = [leg(i)], id = `singles_basket:0${i}`) => ({
  subentry_id: id, subentry_index: i, state: 'bookable', code, legs });
const row = (subentries) => cleanServedRow(
  { category: 'singles_basket', status: 'booked', subentries },
  { category: 'singles_basket', name: 'Singles Basket' });

test('served basket status follows final deduped subentries', () => {
  const dup = row([sub(1, 'TEST01'), sub(2, 'TEST01')]);
  assert.equal(dup.status, 'empty');
  assert.deepEqual(dup.subentries.map((x) => x.code), [null, null]);
  const ok = row([sub(1, 'TEST01'), sub(2, 'TEST02')]);
  assert.equal(ok.status, 'booked');
  assert.deepEqual(ok.subentries.map((x) => x.code), ['TEST01', 'TEST02']);
});

test('served basket refuses duplicate, missing, no-leg and multi-leg', () => {
  for (const subs of [
    [sub(1, 'TEST01'), sub(2, 'TEST02', [leg(1)])],
    [sub(1, 'TEST01', [leg(1)], null), sub(2, 'TEST02')],
    [sub(1, 'TEST01', []), sub(2, 'TEST02')],
    [sub(1, 'TEST01', [leg(1), leg(2)]), sub(2, 'TEST02')],
    [sub(1, 'TEST01', [{ event_id: 'e1', market: 'M', selection: 'Over' }]),
      sub(2, 'TEST02', [{ eventId: 'e1', market_name: 'M', outcome: 'Over' }])],
  ]) {
    const got = row(subs);
    assert.equal(got.status, 'empty');
    assert.deepEqual(got.subentries.map((x) => x.code), [null, null]);
    assert.ok(got.subentries.every((x) => x.state === 'named_exception'));
  }
});

test('served basket short status and blank or swapped ids fail closed', () => {
  const short = cleanServedRow({ category: 'singles_basket', status: 'short',
    subentries: [sub(1, 'TEST01'), sub(2, 'TEST01', [leg(2)])] },
  { category: 'singles_basket' });
  assert.equal(short.status, 'empty');
  for (const subs of [
    [sub(1, 'TEST01', [leg(1)], ' '), sub(2, 'TEST02', [leg(2)], '  ')],
    [sub(1, 'TEST01', [leg(1)], 'singles_basket:02'),
      sub(2, 'TEST02', [leg(2)], 'singles_basket:01')],
    [sub(1, 'TEST01', [{ event_id: 'e1', market: 'M', specifier: 's',
        outcome: 'Over', selection: 'Under' }]),
      sub(2, 'TEST02', [{ event_id: 'e1', market: 'M', specifier: 's',
        outcome: 'Under' }])],
  ]) {
    const got = row(subs);
    assert.equal(got.status, 'empty');
    assert.deepEqual(got.subentries.map((x) => x.code), [null, null]);
  }
});

test('served basket alias coherence fails closed', () => {
  for (const subs of [
    [{ ...sub(1, 'TEST01'), state: 'alias' }, sub(2, 'TEST02')],
    [{ ...sub(1, 'TEST01'), aliasTarget: 'singles_basket:02' }, sub(2, 'TEST02')],
  ]) {
    const got = row(subs);
    assert.equal(got.status, 'empty');
    assert.deepEqual(got.subentries.map((x) => x.code), [null, null]);
  }
});


test('served duplicate leg whitespace and specifier formats refuse', () => {
  for (const subs of [
    [sub(1, 'TEST01', [{ event_id: 'e1', market: 'm', outcome: 'over  2.5' }]),
      sub(2, 'TEST02', [{ event_id: 'e1', market: 'm', outcome: 'over 2.5' }])],
    [sub(1, 'TEST01', [{ event_id: 'e1', market: 'm', specifier: 'total=2.50', outcome: 'over' }]),
      sub(2, 'TEST02', [{ event_id: 'e1', market: 'm', specifier: 2.5, outcome: 'over' }])],
  ]) {
    const got = row(subs);
    assert.deepEqual(got.subentries.map((x) => x.code), [null, null]);
  }
});

test('empty plain rows serve no code', () => {
  const adopted = cleanServedRow(
    { category: 'steady_5', status: 'booked', code: 'TEST01', legs: 0 },
    { category: 'steady_5', name: 'Steady 5' });
  assert.equal(adopted.code, null);
  assert.equal(adopted.loadUrl, null);
  const featured = cleanFeatured12({ slips: [{
    key: 'single_pick', status: 'BOOKED', code: 'TEST01', legs: [],
  }] }).slips[0];
  assert.equal(featured.code, null);
  assert.equal(featured.loadUrl, null);
  assert.equal(featured.legsCount, 0);
});
