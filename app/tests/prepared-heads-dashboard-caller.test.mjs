// Dashboard prepared-heads caller tests. The board is built by the
// real loader from a temporary run folder dated today in Nigerian
// time, so the tier fence proof fences a real loaded board shape,
// never a hand-asserted view. History and settings run in the
// caller isolated store. No merge, deploy, payment or real account.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import {
  dashboardPreparedHeads, observeDashboardSource,
} from '../public-app/prepared-heads-dashboard-caller.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'prepared-heads-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generation_id: 'gen-dashboard',
    generated_at_utc: new Date().toISOString(),
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4 },
      { category: 'three_odds', display_name: '3 odds', code: 'TEST03', status: 'booked', legs: 3, combined_odds: 3.1 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date,
    verdicts: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05 },
    ],
  }));
  return loadBoard({ dir });
}

test('dashboard surface proves from bound board and isolated store', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  assert.equal(board.status, 'published');
  const result = dashboardPreparedHeads({
    board,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    nowMs,
  });
  assert.equal(result.user_dashboard.ready, true);
  assert.deepEqual(result.user_dashboard.missing, []);
  // Evidence must come from both boardForTier views and a direct
  // createDashboard raw-provider service fence probe.
  assert.equal(result.checks.featured12_tier_fence, true); // rule-map: D36 effect=gate
  assert.equal(result.checks.featured12_service_fence, true); // rule-map: D36 effect=gate
  const observed = observeDashboardSource({
    board,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    nowMs,
  });
  assert.deepEqual(observed.source.featured12, {
    tier_fence_enforced: true,
    service_fence_enforced: true,
  });
  assert.deepEqual(result.evidence, {
    tier_fence: true,
    feeling_lucky_whatsapp_only: true,
    history_rows: true,
    settings: true,
    featured12_tier_fence: true,
  });
  // Other surfaces stay missing by name and spend stays blocked.
  assert.equal(result.ready, false);
  assert.equal(result.spend_allowed, false);
  assert.equal(result.surfaces.frontend.ready, false);
  assert.equal(result.surfaces.backend.ready, false);
});

test('stale, withheld and mismatched boards fail closed by name', () => {
  const nowMs = Date.now();
  const stale = loadedBoard('2026-12-15');
  const staleResult = dashboardPreparedHeads({
    board: stale,
    expectedBoard: {
      board_date: stale.date, source_id: stale.source,
      generation_id: stale.generationId,
    },
    nowMs,
  });
  assert.equal(staleResult.board_binding.reason, 'board_date_stale');
  assert.equal(staleResult.user_dashboard.ready, false);
  assert.equal(staleResult.evidence.tier_fence, false); // rule-map: D36 effect=gate

  const board = loadedBoard(lagosToday(nowMs));
  const withheld = { ...board, status: 'withheld' };
  const withheldResult = observeDashboardSource({
    board: withheld,
    expectedBoard: {
      board_date: board.date, source_id: board.source,
      generation_id: board.generationId,
    },
    nowMs,
  });
  assert.equal(withheldResult.board_binding.reason, 'board_not_published');
  assert.deepEqual(withheldResult.source.history_rows, []);

  const mismatch = observeDashboardSource({
    board,
    expectedBoard: {
      board_date: board.date, source_id: 'somewhere-else',
      generation_id: board.generationId,
    },
    nowMs,
  });
  assert.equal(mismatch.board_binding.reason, 'board_binding_mismatch');
  assert.equal(mismatch.checks.tier_fence, false); // rule-map: D36 effect=gate
});

test('unbound board earns no dashboard proof at all', () => {
  const nowMs = Date.now();
  const board = loadedBoard(lagosToday(nowMs));
  const result = dashboardPreparedHeads({ board, nowMs });
  assert.equal(result.board_binding.bound, false);
  assert.equal(result.user_dashboard.ready, false);
  assert.deepEqual(result.user_dashboard.missing, [
    'tier_fence', 'feeling_lucky_whatsapp_only', // rule-map: D36 effect=gate
    'history_rows', 'settings', 'featured12_tier_fence', // rule-map: D36 effect=gate
  ]);
});
