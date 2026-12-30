// Chats prepared-heads caller: observed local fake-provider proof.
// No real provider call, no personal data, no spend.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  chatsPreparedHeads, observeChatsSource,
} from '../chat-agent/src/prepared-heads-chats-caller.mjs';
import { chatsEvidence } from '../public-app/prepared-heads.mjs';

const bundle = {
  date: '2026-12-29',
  generation_id: 'gen-2026-12-29-main',
  source_id: 'loaded-board-bundle',
  picks: [
    {
      id: 'p1', fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals',
      odds: 1.85, probability: 0.61, ev: 0.128, story: 'goals',
      rationale: 'Both sides score freely.',
      coverage: { form: 'full' }, altMarkets: [],
    },
  ],
};
const now = () => Date.parse('2026-12-29T10:00:00Z');
const expected_bundle = {
  bundle_date: '2026-12-29',
  generation_id: 'gen-2026-12-29-main',
  source_id: 'loaded-board-bundle',
};
const options = { bundle, expected_bundle, now };

test('local fake runs derive ready chats evidence, spend blocked', async () => {
  const r = await chatsPreparedHeads(options);
  assert.deepEqual(r.checks, {
    billing_before_model: true,
    unpaid_zero_provider_calls: true,
    grounded_passes: true,
    ungrounded_refused: true,
    fallback_stripped: true,
    quota_sequence: true,
  });
  assert.equal(r.user_chats.ready, true);
  assert.deepEqual(r.user_chats.missing, []);
  assert.equal(r.bundle_date, '2026-12-29');
  assert.equal(r.quota_tier, 'jjc'); // rule-map: D36 effect=gate
  // Other surfaces have no caller in this verdict: named, not ready.
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.frontend.missing.length > 0);
});

test('observed source binds quota to the tier policy limit', async () => { // rule-map: D36 effect=gate
  const { source } = await observeChatsSource(options);
  assert.deepEqual(source.call_order, ['billing', 'model']);
  assert.deepEqual(source.grounded_numbers, [{
    value: 1.85,
    source: 'bundle:2026-12-29:gen-2026-12-29-main:loaded-board-bundle',
  }]);
  assert.deepEqual(source.quota, { limit: 10, used: 10 }); // rule-map: D36 effect=gate
  assert.equal(chatsEvidence(source).quota, true); // rule-map: D36 effect=gate
});

test('missing or malformed bundle fails closed by name', async () => {
  for (const bad of [undefined, {}, { picks: [] },
    { picks: [{ fixture: 'A vs B', odds: 'x' }] }]) {
    const r = await chatsPreparedHeads({ bundle: bad, expected_bundle, now });
    assert.equal(r.user_chats.ready, false);
    assert.deepEqual(r.user_chats.missing, [
      'billing_before_model', 'grounded_numbers',
      'personal_data_stripped_fallback', 'quota', // rule-map: D36 effect=gate
    ]);
    assert.equal(r.spend_allowed, false);
  }
});

test('producer rejects negative or fractional quota use', () => { // rule-map: D36 effect=gate
  const base = {
    call_order: ['billing', 'model'],
    grounded_numbers: [{ value: 1.85, source: 'bundle' }],
    personal_data: { stripped: true, fallback_used: true },
  };
  assert.equal(chatsEvidence(
    { ...base, quota: { limit: 10, used: -1 } }).quota, false); // rule-map: D36 effect=gate
  assert.equal(chatsEvidence(
    { ...base, quota: { limit: 10, used: 1.5 } }).quota, false); // rule-map: D36 effect=gate
  assert.equal(chatsEvidence(
    { ...base, quota: { limit: 10, used: 11 } }).quota, false); // rule-map: D36 effect=gate
  assert.equal(chatsEvidence(
    { ...base, grounded_numbers: [{ source: 'bundle' }] })
    .grounded_numbers, false);
});

test('stale or mismatched bundle binding fails closed by name', async () => {
  const stale = await chatsPreparedHeads({
    bundle: { ...bundle, date: '2026-12-28' }, expected_bundle, now,
  });
  assert.equal(stale.user_chats.ready, false);
  assert.equal(stale.bundle_binding.reason, 'bundle_date_stale');
  const mismatch = await chatsPreparedHeads({
    bundle,
    expected_bundle: { ...expected_bundle, generation_id: 'other-gen' },
    now,
  });
  assert.equal(mismatch.user_chats.ready, false);
  assert.equal(mismatch.bundle_binding.reason, 'bundle_binding_mismatch');
  const unbound = await chatsPreparedHeads({ bundle, now });
  assert.equal(unbound.user_chats.ready, false);
  assert.equal(unbound.bundle_binding.bound, false);
});
