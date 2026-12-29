// Closeout artefact loader tests: the owner route artefacts come
// only from named files in the board run folder, absent or broken
// artefacts stay missing by name, and spend stays false.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  CLOSEOUT_ARTEFACT_FILES, closeoutArtefactLoaders,
} from '../closeout-artefact-loaders.mjs';
import { runOwnerCloseout } from '../prepared-heads-closeout-route.mjs';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const owner = { account: { id: 'o', role: 'owner' }, steppedUpAt: NOW };
const body = {
  expected_bundle: {
    bundle_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
  },
  expected_board: {
    board_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
  },
  expected_mobile: { head: 'abc1234', producer_id: 'p1', source_id: 's1' },
};

function folder(files) {
  const dir = mkdtempSync(join(tmpdir(), 'closeout-loaders-'));
  for (const [name, doc] of Object.entries(files)) {
    writeFileSync(join(dir, name),
      typeof doc === 'string' ? doc : JSON.stringify(doc));
  }
  return dir;
}

test('absent folder and absent files load as missing', () => {
  const none = closeoutArtefactLoaders(() => null);
  assert.equal(none.loadChatsBundle(), null);
  assert.equal(none.loadMobileProof(), null);
  assert.equal(none.loadBookingReceipts(), null);
  const empty = closeoutArtefactLoaders(() => folder({}));
  assert.equal(empty.loadChatsBundle(), null);
  assert.equal(empty.loadMobileProof(), null);
  assert.equal(empty.loadBookingReceipts(), null);
  const throwing = closeoutArtefactLoaders(() => { throw new Error('x'); });
  assert.equal(throwing.loadChatsBundle(), null);
});

test('named artefact files load, wrong shapes refuse', () => {
  const dir = folder({
    [CLOSEOUT_ARTEFACT_FILES.chatsBundle]: { date: '2026-12-29', picks: [] },
    [CLOSEOUT_ARTEFACT_FILES.mobileProof]: { head: 'abc1234' },
    [CLOSEOUT_ARTEFACT_FILES.bookingReceipts]: {
      generation_id: 'g1', receipts: [{ category: 'c', code: 'X1' }],
    },
  });
  const loaders = closeoutArtefactLoaders(() => dir);
  assert.equal(loaders.loadChatsBundle().date, '2026-12-29');
  assert.equal(loaders.loadMobileProof().head, 'abc1234');
  assert.deepEqual(loaders.loadBookingReceipts(),
    [{ category: 'c', code: 'X1' }]);
  const broken = folder({
    [CLOSEOUT_ARTEFACT_FILES.chatsBundle]: 'not json',
    [CLOSEOUT_ARTEFACT_FILES.mobileProof]: [1, 2],
    [CLOSEOUT_ARTEFACT_FILES.bookingReceipts]: { receipts: 'no' },
  });
  const bad = closeoutArtefactLoaders(() => broken);
  assert.equal(bad.loadChatsBundle(), null);
  assert.equal(bad.loadMobileProof(), null);
  assert.equal(bad.loadBookingReceipts(), null);
  const bare = folder({
    [CLOSEOUT_ARTEFACT_FILES.bookingReceipts]: [{ category: 'c' }],
  });
  assert.equal(
    closeoutArtefactLoaders(() => bare).loadBookingReceipts().length, 1);
});

test('owner route reports loaded artefacts, still not ready or spend', async () => {
  const dir = folder({
    [CLOSEOUT_ARTEFACT_FILES.chatsBundle]: {
      date: '2026-12-29', generation_id: 'g1', source_id: 's1',
      picks: [{ fixture: 'A vs B', odds: 1.9 }],
    },
    [CLOSEOUT_ARTEFACT_FILES.mobileProof]: { head: 'abc1234' },
    [CLOSEOUT_ARTEFACT_FILES.bookingReceipts]: [{ category: 'c' }],
  });
  const result = await runOwnerCloseout({
    session: owner, nowMs: NOW, body,
    ...closeoutArtefactLoaders(() => dir),
  });
  assert.equal(result.status, 200);
  assert.equal(result.body.loaders.chats_bundle, 'loaded');
  assert.equal(result.body.loaders.mobile_proof, 'loaded');
  assert.equal(result.body.loaders.booking_receipts, 'loaded');
  assert.equal(result.body.loaders.board, 'missing');
  assert.equal(result.body.ready, false);
  assert.equal(result.body.spend_allowed, false);
});

test('owner route names absent artefacts missing', async () => {
  const result = await runOwnerCloseout({
    session: owner, nowMs: NOW, body,
    ...closeoutArtefactLoaders(() => folder({})),
  });
  assert.equal(result.status, 200);
  assert.deepEqual(result.body.loaders, {
    chats_bundle: 'missing', board: 'missing', dashboard_board: 'missing',
    mobile_proof: 'missing', booking_receipts: 'missing',
  });
  assert.equal(result.body.ready, false);
  assert.equal(result.body.spend_allowed, false);
});
