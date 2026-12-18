// CP-33 saved pair fixture pack: strict validation, exact replay.
// Synthetic only. A saved real code is refused until live route
// proof is ungated, so this pack can never dress a local stub up
// as a proven bookmaker route.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadPairFixturePack, validatePairFixturePack,
  replayPairFixturePack } from '../src/pair-fixtures.js';
import { SPIKE_TARGETS, createSpikeService } from '../src/spike.js';

const clone = (v) => JSON.parse(JSON.stringify(v));

test('saved pack loads, covers every spike direction once, replays exact', async () => {
  const pack = loadPairFixturePack();
  assert.equal(pack.provenance, 'synthetic');
  assert.deepEqual(pack.pairs.map((p) => p.targetBookmaker).sort(),
    [...SPIKE_TARGETS].sort());
  const report = await replayPairFixturePack(pack, createSpikeService());
  assert.equal(report.ok, true, JSON.stringify(report.pairs));
  assert.equal(report.liveCalls, false);
  for (const pair of report.pairs) {
    assert.equal(pair.status, 'partial');
    assert.equal(pair.converted, 2);
    assert.equal(pair.skipped.length, 2);
    assert.equal(pair.code, null);
  }
});

test('validator refuses a saved real code claim while live proof is gated', () => {
  const pack = clone(loadPairFixturePack());
  pack.provenance = 'saved-real';
  assert.throws(() => validatePairFixturePack(pack), /synthetic/);
});

test('validator refuses duplicates, credential keys and bad expectations', () => {
  const base = loadPairFixturePack();
  const dup = clone(base);
  dup.pairs.push(clone(dup.pairs[0]));
  assert.throws(() => validatePairFixturePack(dup), /duplicate/);

  const cred = clone(base);
  cred.pairs[0].credentials = { user: 'x' };
  assert.throws(() => validatePairFixturePack(cred), /never carry/);

  const counts = clone(base);
  counts.pairs[0].expect.converted = 3;
  assert.throws(() => validatePairFixturePack(counts), /expect/);

  const flag = clone(base);
  flag.pairs[0].expect.skipped[0].flag = 'made-up-reason';
  assert.throws(() => validatePairFixturePack(flag), /flag/);

  const status = clone(base);
  status.pairs[0].expect.status = 'complete';
  assert.throws(() => validatePairFixturePack(status), /status/);
});

test('replay reports a wrong expectation per pair instead of hiding it', async () => {
  const pack = clone(loadPairFixturePack());
  pack.pairs[0].expect.skipped[0].flag = 'market-unavailable';
  const report = await replayPairFixturePack(pack, createSpikeService());
  assert.equal(report.ok, false);
  assert.equal(report.pairs[0].ok, false);
  assert.equal(report.pairs[1].ok, true);
});
