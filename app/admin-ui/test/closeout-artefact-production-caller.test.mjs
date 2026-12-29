// Production caller tests: artefacts are produced into the real
// board run folder paths from observed inputs in that folder,
// and every missing input fails closed by name with ready and
// spend false.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  CLOSEOUT_ARTEFACT_FILES, closeoutArtefactLoaders,
} from '../closeout-artefact-loaders.mjs';
import {
  CLOSEOUT_ARTEFACT_INPUT_FILES, closeoutArtefactPaths,
  produceCloseoutArtefactsFromRunFolder,
} from '../closeout-artefact-production-caller.mjs';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const board = {
  status: 'published',
  date: '2026-12-29',
  generationId: 'g1',
  fixtures: [{
    decision: 'selection', home: 'Arsenal', away: 'Chelsea',
    pick: 'Over 1.5 Yes', odds: 1.8, confidencePct: 70, lbEv: 0.05,
  }],
  slips: [{ category: 'steady_2', code: 'RETNXD' }],
  board51: [{ category: 'steady_2', code: 'RETNXD' }],
  featured12: { slips: [] },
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
const runFolder = () => mkdtempSync(join(tmpdir(), 'closeout-run-'));

test('missing run folder names every artefact missing, no throw', () => {
  for (const dir of [null, join(tmpdir(), 'no-such-run-folder-xyz')]) {
    const result = produceCloseoutArtefactsFromRunFolder({ dir, board });
    assert.equal(result.ok, false);
    assert.deepEqual(result.missing,
      ['chatsBundle', 'mobileProof', 'bookingReceipts']);
    assert.equal(result.ready, false);
    assert.equal(result.spend_allowed, false);
    assert.equal(result.refused.chatsBundle, 'board_run_folder_missing');
  }
  assert.deepEqual(closeoutArtefactPaths(null), {
    chatsBundle: null, mobileProof: null, bookingReceipts: null,
  });
});

test('absent observed inputs fail closed and clear stale artefacts', () => {
  const dir = runFolder();
  for (const file of Object.values(CLOSEOUT_ARTEFACT_FILES)) {
    writeFileSync(join(dir, file), '{"stale":true}\n');
  }
  const result = produceCloseoutArtefactsFromRunFolder({
    dir, board: null, expectedMobileHead: 'abc1234', nowMs: NOW,
  });
  assert.equal(result.ok, false);
  assert.deepEqual(result.missing,
    ['chatsBundle', 'mobileProof', 'bookingReceipts']);
  assert.equal(result.paths.chatsBundle,
    join(dir, CLOSEOUT_ARTEFACT_FILES.chatsBundle));
  for (const file of Object.values(CLOSEOUT_ARTEFACT_FILES)) {
    assert.equal(existsSync(join(dir, file)), false, file);
  }
  const loaders = closeoutArtefactLoaders(() => dir);
  assert.equal(loaders.loadChatsBundle(), null);
  assert.equal(loaders.loadMobileProof(), null);
  assert.equal(loaders.loadBookingReceipts(), null);
});

test('observed inputs in the run folder produce loadable artefacts', () => {
  const dir = runFolder();
  writeFileSync(join(dir, CLOSEOUT_ARTEFACT_INPUT_FILES.mobileCapture),
    JSON.stringify(capture));
  writeFileSync(
    join(dir, CLOSEOUT_ARTEFACT_INPUT_FILES.bookingReloadRecords),
    JSON.stringify(reload));
  const result = produceCloseoutArtefactsFromRunFolder({
    dir, board, expectedMobileHead: 'abc1234', nowMs: NOW,
  });
  assert.equal(result.ok, true, JSON.stringify(result.refused));
  assert.deepEqual(result.missing, []);
  assert.equal(result.ready, false);
  assert.equal(result.spend_allowed, false);
  for (const key of Object.keys(CLOSEOUT_ARTEFACT_FILES)) {
    assert.equal(result.written[key],
      join(dir, CLOSEOUT_ARTEFACT_FILES[key]));
    assert.equal(existsSync(result.written[key]), true);
  }
  const loaders = closeoutArtefactLoaders(() => dir);
  assert.equal(loaders.loadChatsBundle().generation_id, 'g1');
  assert.ok(loaders.loadMobileProof());
  assert.equal(loaders.loadBookingReceipts()[0].code, 'RETNXD');
});

test('one missing input leaves only its artefact missing by name', () => {
  const dir = runFolder();
  writeFileSync(
    join(dir, CLOSEOUT_ARTEFACT_INPUT_FILES.bookingReloadRecords),
    JSON.stringify({ records: reload }));
  const result = produceCloseoutArtefactsFromRunFolder({
    dir, board, expectedMobileHead: 'abc1234', nowMs: NOW,
  });
  assert.equal(result.ok, false);
  assert.deepEqual(result.missing, ['mobileProof']);
  assert.ok(result.refused.mobileProof);
  assert.ok(result.written.chatsBundle);
  assert.ok(result.written.bookingReceipts);
});
