// Closeout artefact producer tests: each artefact derives only
// from observed board, capture or reload records, refusals write
// nothing, and the registered loaders read produced files back.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  CLOSEOUT_ARTEFACT_FILES, closeoutArtefactLoaders,
} from '../closeout-artefact-loaders.mjs';
import {
  produceBookingReceipts, produceChatsBundle,
  produceMobileProofArtefact, writeCloseoutArtefacts,
} from '../closeout-artefact-producers.mjs';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const board = {
  status: 'published',
  date: '2026-12-29',
  generationId: 'g1',
  source: 'run-folder',
  fixtures: [
    {
      decision: 'selection', home: 'Arsenal', away: 'Chelsea',
      pick: 'Over 1.5 Yes', odds: 1.8, confidencePct: 70, lbEv: 0.05,
    },
    {
      decision: 'no_bet', home: 'Liverpool', away: 'Everton',
      odds: 2.1, confidencePct: 40, lbEv: null,
    },
    {
      decision: 'selection', home: 'Broken', away: 'Odds',
      odds: null, confidencePct: 60, lbEv: 0.01,
    },
  ],
  slips: [{ category: 'steady_2', code: 'RETNXD' }],
  board51: [{ category: 'steady_2', code: 'RETNXD' }],
};
const capture = {
  head: 'abc1234',
  captured_at: new Date(NOW).toISOString(),
  source_id: 'local-device-proof',
  viewport: { width: 390, height: 844, touch: true },
  reduced_motion: { media_matches: true, sampled_animation_names: ['none'] },
  pause: {
    before: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
    after: {
      aria_pressed: 'true', label: 'Play motion',
      body_motion_paused: true,
    },
    restored: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
  },
};
const reload = [{
  category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
  booking_reload_exact: true,
}];
const folder = () => mkdtempSync(join(tmpdir(), 'closeout-producers-'));

test('chats bundle derives selection picks from the bound board', () => {
  const produced = produceChatsBundle(board);
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.date, '2026-12-29');
  assert.equal(produced.artefact.generation_id, 'g1');
  assert.equal(produced.artefact.source_id, 'closeout-chats-bundle-producer');
  assert.deepEqual(produced.artefact.picks, [{
    fixture: 'Arsenal vs Chelsea', pick: 'Over 1.5 Yes', odds: 1.8,
    probability: 70, ev: 0.05,
  }]);
  assert.equal(
    produceChatsBundle({ ...board, status: 'withheld' }).reason,
    'chats_bundle_board_unbound');
  assert.equal(
    produceChatsBundle({ ...board, generationId: null }).reason,
    'chats_bundle_board_unbound');
  assert.equal(
    produceChatsBundle({ ...board, fixtures: [] }).reason,
    'chats_bundle_no_usable_picks');
});

test('mobile proof refusal writes nothing, acceptance binds', () => {
  const refused = produceMobileProofArtefact(
    { head: 'abc1234', reduced_motion_respected: true },
    { expectedHead: 'abc1234', nowMs: NOW });
  assert.equal(refused.ok, false);
  const dir = folder();
  const outcome = writeCloseoutArtefacts(dir, { mobileProof: refused });
  assert.deepEqual(outcome.written, {});
  assert.equal(outcome.refused.mobileProof, refused.reason);
  assert.equal(
    existsSync(join(dir, CLOSEOUT_ARTEFACT_FILES.mobileProof)), false);

  const produced = produceMobileProofArtefact(capture, {
    expectedHead: 'abc1234', nowMs: NOW,
  });
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.producer_id, 'mobile-motion-proof-producer');
  assert.equal(produced.artefact.source_id, 'local-device-proof');
});

test('booking receipts cross-check board codes and generation', () => {
  const produced = produceBookingReceipts(board, reload);
  assert.equal(produced.ok, true);
  assert.deepEqual(produced.artefact.receipts, [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
  }]);
  for (const bad of [
    [],
    [{ ...reload[0], code: 'WRONG1' }],
    [{ ...reload[0], generation_id: 'other' }],
    [{ ...reload[0], booking_reload_exact: false }],
    [reload[0], reload[0]],
    [{ ...reload[0], category: 'unknown_cat' }],
  ]) {
    assert.equal(produceBookingReceipts(board, bad).ok, false);
  }
  assert.equal(
    produceBookingReceipts(
      { ...board, board51: [{ category: 'steady_2', code: 'OTHER1' }] },
      reload).reason,
    'booking_receipts_board_code_conflict');
});

test('written artefacts read back through the registered loaders', () => {
  const dir = folder();
  const outcome = writeCloseoutArtefacts(dir, {
    chatsBundle: produceChatsBundle(board),
    mobileProof: produceMobileProofArtefact(capture, {
      expectedHead: 'abc1234', nowMs: NOW,
    }),
    bookingReceipts: produceBookingReceipts(board, reload),
  });
  assert.deepEqual(outcome.refused, {});
  assert.equal(Object.keys(outcome.written).length, 3);
  // Atomic writes leave no temporary file behind.
  assert.equal(readdirSync(dir).some((name) => name.includes('.tmp-')), false);

  const loaders = closeoutArtefactLoaders(() => dir);
  assert.equal(loaders.loadChatsBundle().picks[0].odds, 1.8);
  assert.equal(loaders.loadMobileProof().head, 'abc1234');
  const receipts = loaders.loadBookingReceipts();
  assert.equal(receipts.length, 1);
  // The loader drops the envelope, so the receipt itself must
  // carry the generation binding the backend caller checks.
  assert.equal(receipts[0].generation_id, 'g1');
  assert.equal(receipts[0].booking_reload_exact, true);
});
