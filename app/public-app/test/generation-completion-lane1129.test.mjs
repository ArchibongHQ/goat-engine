// Lane1129 generation completion. Synthetic boards only. The
// synthetic code values are asserted absent by boolean from every
// identity the publish step receives.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { completeGeneration } from '../publish-board-identity.mjs';

const legs = () => [
  { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5',
    outcome: 'Over 1.5' },
  { eventId: 'sr:match:2', market: 'Both Teams To Score',
    specifier: '', outcome: 'Yes' },
];
const coded = (date, code, gen = `gen-${date}`) => ({
  status: 'published', date, generationId: gen,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: legs(), combinedOdds: 3.1 },
  slips: [],
});
const okPublish = (events, seen) => async (identity) => {
  events.push(`publish:${identity.boardDate}`);
  seen.push(identity);
  return { ok: true, recorded: true, status: identity.status,
    reason: null, boardDate: identity.boardDate, mismatch: false };
};

test('sign, publish, pointer in date order, exact duplicate once',
  async () => {
    const events = [];
    const seen = [];
    const day2 = coded('2026-12-27', 'SYNTHETIC-DAY-TWO');
    const day1 = coded('2026-12-26', 'SYNTHETIC-DAY-ONE');
    const withheld = { status: 'withheld', date: '2026-12-25',
      generationId: 'gen-2026-12-25', slips: [] };
    const result = await completeGeneration({
      boards: [day2, day1, withheld, structuredClone(day1)],
      signBundle: async (board) => {
        events.push(`sign:${board.date}`);
        return { signedFor: board.date };
      },
      publishIdentity: okPublish(events, seen),
      moveServingPointer: async (board) => {
        events.push(`pointer:${board.date}`);
      },
    });
    assert.equal(result.ok, true);
    assert.equal(result.revealBlockedByRecordFailure, false);
    assert.deepEqual(events, [
      'sign:2026-12-25', 'publish:2026-12-25', 'pointer:2026-12-25',
      'sign:2026-12-26', 'publish:2026-12-26', 'pointer:2026-12-26',
      'sign:2026-12-27', 'publish:2026-12-27', 'pointer:2026-12-27',
    ]);
    assert.equal(seen.length, 3);
    assert.equal(JSON.stringify(seen).includes('SYNTHETIC-DAY'), false);
    for (const identity of seen) {
      assert.equal('code' in identity, false);
      assert.equal('shareCode' in identity, false);
      assert.equal('loadUrl' in identity, false);
    }
    assert.deepEqual(result.results.map((r) => r.boardDate),
      ['2026-12-25', '2026-12-26', '2026-12-27']);
  });

test('record failure moves pointer, blocks reveal only, stops later',
  async () => {
    const events = [];
    const result = await completeGeneration({
      boards: [coded('2026-12-26', 'SYNTHETIC-A'),
        coded('2026-12-27', 'SYNTHETIC-B')],
      signBundle: async (board) => {
        events.push(`sign:${board.date}`);
        return { signedFor: board.date };
      },
      publishIdentity: async (identity) => {
        events.push(`publish:${identity.boardDate}`);
        return { ok: false, recorded: false,
          reason: 'board_record_failed',
          boardDate: identity.boardDate };
      },
      moveServingPointer: async (board) => {
        events.push(`pointer:${board.date}`);
      },
    });
    assert.equal(result.ok, false);
    assert.equal(result.revealBlockedByRecordFailure, true);
    assert.deepEqual(events, ['sign:2026-12-26',
      'publish:2026-12-26', 'pointer:2026-12-26']);
    assert.equal(result.results[0].pointerMoved, true);
    assert.equal(result.results[0].recorded, false);
    assert.equal(result.results[0].reason, 'board_record_failed');
  });

test('signing failure publishes nothing and moves no pointer',
  async () => {
    const events = [];
    const result = await completeGeneration({
      boards: [coded('2026-12-26', 'SYNTHETIC-A')],
      signBundle: async () => { throw new Error('synthetic'); },
      publishIdentity: async () => { events.push('publish'); },
      moveServingPointer: async () => { events.push('pointer'); },
    });
    assert.equal(result.ok, false);
    assert.equal(result.revealBlockedByRecordFailure, true);
    assert.deepEqual(events, []);
    assert.equal(result.results[0].reason,
      'board_bundle_signing_failed');
    assert.equal(result.results[0].pointerMoved, false);
  });

test('malformed board refuses the batch before any signing',
  async () => {
    const events = [];
    const result = await completeGeneration({
      boards: [coded('2026-12-26', 'SYNTHETIC-A'), { status: 'x' }],
      signBundle: async () => { events.push('sign'); return {}; },
      publishIdentity: async () => { events.push('publish'); },
      moveServingPointer: async () => { events.push('pointer'); },
    });
    assert.equal(result.ok, false);
    assert.equal(result.reason, 'generation_completion_malformed');
    assert.deepEqual(events, []);
    assert.deepEqual(result.results, []);
  });
