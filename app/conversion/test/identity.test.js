// CP-32 identity matching: exact market, specifier and outcome only.
// Ambiguous or near matches drop with a reason, never a guess, and
// every drop is logged with source and target names.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { matchIdentity, matchLegs, createDropLog } from '../src/identity.js';

const source = {
  bookmaker: 'SportyBet', eventId: 'sr:match:100', eventName: 'Arsenal v Chelsea',
  market: 'Over/Under', specifier: '2.5', outcome: 'Over',
};
const exact = {
  bookmaker: 'Bet9ja', eventId: 'sr:match:100', eventName: 'Arsenal v Chelsea',
  market: 'Over/Under', specifier: '2.5', outcome: 'Over', odds: 1.9,
};

test('one exact candidate matches on event, market, specifier, outcome', () => {
  const out = matchIdentity({ source, candidates: [exact] });
  assert.equal(out.ok, true);
  assert.equal(out.match.bookmaker, 'Bet9ja');
  assert.deepEqual(out.flags, ['exact-identity']);
});

test('specifier given as a number still matches its exact string form', () => {
  const out = matchIdentity({ source: { ...source, specifier: 2.5 }, candidates: [exact] });
  assert.equal(out.ok, true);
});

test('two exact candidates are ambiguous and drop, never a guess', () => {
  const log = createDropLog();
  const out = matchIdentity({ source, candidates: [exact, { ...exact, odds: 1.95 }], dropLog: log });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'ambiguous-identity');
  assert.equal(log.entries().length, 1);
  assert.equal(log.entries()[0].source.eventName, 'Arsenal v Chelsea');
  assert.deepEqual(log.entries()[0].targetNames, ['Arsenal v Chelsea', 'Arsenal v Chelsea']);
});

test('same event, different specifier drops as specifier mismatch', () => {
  const out = matchIdentity({ source, candidates: [{ ...exact, specifier: '3.5' }] });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'specifier-mismatch');
  assert.equal(out.drop.targetNames[0], 'Arsenal v Chelsea');
});

test('same event and specifier, different outcome drops as outcome mismatch', () => {
  const out = matchIdentity({ source, candidates: [{ ...exact, outcome: 'Under' }] });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'outcome-mismatch');
});

test('same event, different market drops as market mismatch', () => {
  const out = matchIdentity({ source, candidates: [{ ...exact, market: 'Both Teams To Score' }] });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'market-mismatch');
});

test('no candidate for the event drops and names the source', () => {
  const out = matchIdentity({ source, candidates: [{ ...exact, eventId: 'sr:match:999', eventName: 'Liverpool v City' }] });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'no-candidate-for-event');
  assert.equal(out.drop.source.eventName, 'Arsenal v Chelsea');
  assert.deepEqual(out.drop.targetNames, []);
});

test('candidate without the event id never matches on name alone', () => {
  const { eventId, ...nameless } = exact;
  const out = matchIdentity({ source, candidates: [nameless] });
  assert.equal(out.ok, false);
  assert.equal(out.reason, 'event-id-missing');
});

test('missing identity fields refuse instead of matching loosely', () => {
  assert.throws(() => matchIdentity({ source: { ...source, outcome: '' }, candidates: [exact] }), /outcome/);
  assert.throws(() => matchIdentity({ source, candidates: 'nope' }), /candidates/);
});

test('batch match keeps matched and dropped apart and logs every drop', () => {
  const log = createDropLog();
  const legs = [
    { source, candidates: [exact] },
    { source: { ...source, outcome: 'Under' }, candidates: [exact] },
  ];
  const out = matchLegs(legs, { dropLog: log });
  assert.equal(out.matched.length, 1);
  assert.equal(out.dropped.length, 1);
  assert.equal(out.dropped[0].reason, 'outcome-mismatch');
  assert.equal(log.entries().length, 1);
  assert.match(out.label, /exact identity only/i);
});
