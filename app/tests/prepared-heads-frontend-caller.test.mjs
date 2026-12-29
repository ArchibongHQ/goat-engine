// Frontend prepared-heads caller tests. The board is built by the
// real loader from a temporary run folder dated today in Nigerian
// time. Adopted 51 identity and unavailable verbatim prove from
// that board. Featured 12 first proves from the subscriber
// renderer container order and app.js renderer. Mobile motion
// stays missing by name today: no device proof artefact producer
// exists yet, and this caller must not invent one. No merge,
// deploy, payment or real account.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import {
  frontendPreparedHeads, observeFrontendSource,
  parseRenderedSections,
} from '../public-app/prepared-heads-frontend-caller.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'prepared-heads-frontend-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generated_at_utc: new Date().toISOString(),
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4 },
      { category: 'three_odds', display_name: '3 odds', code: 'TEST03', status: 'booked', legs: 3, combined_odds: 3.1 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date,
    verdicts: [
      // No rationale: the explanation must name story as not
      // publicly available, never fill it.
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05 },
    ],
  }));
  return loadBoard({ dir });
}

test('featured, adopted 51 and unavailable prove, mobile named missing', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  assert.equal(board.status, 'published');
  const result = frontendPreparedHeads({
    board,
    expectedBoard: { board_date: board.date, source_id: board.source },
    nowMs,
  });
  assert.equal(result.evidence.adopted51_rows, true);
  assert.equal(result.evidence.unavailable_verbatim, true);
  assert.equal(result.evidence.featured12_first, true);
  assert.equal(result.checks.featured_renderer_present, true);
  assert.deepEqual(result.sections, ['featured12', 'adopted51']);
  // Honest blocker: no mobile proof artefact supplied.
  assert.equal(result.evidence.mobile_motion, false);
  assert.equal(result.mobile_binding.reason,
    'mobile_proof_artefact_missing');
  assert.deepEqual(result.frontend.missing, ['mobile_motion']);
  assert.equal(result.frontend.ready, false);
  assert.equal(result.ready, false);
  assert.equal(result.spend_allowed, false);
});

test('bound mobile artefact proves motion, stale or wrong head refuses', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  const base = {
    board,
    expectedBoard: { board_date: board.date, source_id: board.source },
    expectedHead: 'abc1234',
    nowMs,
  };
  const proof = {
    head: 'abc1234',
    captured_at: new Date(nowMs).toISOString(),
    viewport_width: 390,
    reduced_motion_respected: true,
    motion_pause_exercised: true,
    source_id: 'local-device-proof',
  };
  const ok = frontendPreparedHeads({ ...base, mobileProof: proof });
  assert.equal(ok.evidence.mobile_motion, true);
  assert.deepEqual(ok.frontend.missing, []);
  assert.equal(ok.frontend.ready, true);
  // Frontend ready alone never allows spend.
  assert.equal(ok.ready, false);
  assert.equal(ok.spend_allowed, false);

  const wrongHead = observeFrontendSource({
    ...base, mobileProof: { ...proof, head: 'other999' },
  });
  assert.equal(wrongHead.mobile_binding.reason,
    'mobile_proof_head_mismatch');
  assert.equal(wrongHead.checks.mobile_motion, false);

  const desktop = observeFrontendSource({
    ...base, mobileProof: { ...proof, viewport_width: 1440 },
  });
  assert.equal(desktop.mobile_binding.reason,
    'mobile_proof_viewport_invalid');
});

test('stale, withheld and mismatched boards fail closed by name', () => {
  const nowMs = Date.now();
  const stale = loadedBoard('2026-12-15');
  const staleResult = frontendPreparedHeads({
    board: stale,
    expectedBoard: { board_date: stale.date, source_id: stale.source },
    nowMs,
  });
  assert.equal(staleResult.board_binding.reason, 'board_date_stale');
  assert.deepEqual(staleResult.frontend.missing, [
    'featured12_first', 'adopted51_rows', 'mobile_motion',
    'unavailable_verbatim',
  ]);

  const board = loadedBoard(lagosToday(nowMs));
  const mismatch = observeFrontendSource({
    board,
    expectedBoard: { board_date: board.date, source_id: 'elsewhere' },
    nowMs,
  });
  assert.equal(mismatch.board_binding.reason, 'board_binding_mismatch');
  assert.equal(mismatch.checks.adopted51_rows, false);
});

test('rendered section order rule is exact', () => {
  assert.deepEqual(
    parseRenderedSections(
      '<div id="featured12"></div><div id="boardSlips"></div>'),
    ['featured12', 'adopted51']);
  assert.deepEqual(
    parseRenderedSections(
      '<div id="boardSlips"></div><div id="featured12"></div>'),
    ['adopted51', 'featured12']);
  assert.deepEqual(
    parseRenderedSections('<div id="boardSlips"></div>'),
    ['adopted51']);
  assert.deepEqual(parseRenderedSections(''), []);
});
