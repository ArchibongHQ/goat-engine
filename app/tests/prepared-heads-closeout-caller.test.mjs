// Combined closeout caller tests: three real surfaces gather in one
// verdict, frontend and backend stay missing by name without their
// observers, one broken surface shows not ready, and readiness alone
// never allows spend. No merge, deploy, payment or real provider.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import {
  combinedCloseoutPreparedHeads,
} from '../public-app/prepared-heads-closeout-caller.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'closeout-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generated_at_utc: new Date().toISOString(),
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', status: 'booked', legs: 2, combined_odds: 2.4 },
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

function closeoutInputs(nowMs, adminOverrides = {}) {
  const date = lagosToday(nowMs);
  const board = loadedBoard(date);
  return {
    admin: {
      auditEntries: [{
        actor: 'owner', role: 'owner', action: 'incident.acknowledge',
      }],
      auditChainVerified: true,
      boardRuns: [{ status: 'published' }],
      incidents: [],
      incidentAckMechanism: {
        method: 'POST',
        path: '/api/board-runs/incidents/:id/acknowledge',
        minRole: 'operator', permission: 'board:operate',
      },
      stepUpWindowMs: 5 * 60000,
      ...adminOverrides,
    },
    chats: {
      bundle: {
        date, generation_id: 'gen-closeout', source_id: 'loaded-board',
        picks: [{
          id: 'p1', fixture: 'Arsenal vs Chelsea',
          market: 'Over 2.5 Goals', odds: 1.85, probability: 0.61,
          ev: 0.128, story: 'goals', rationale: 'Both sides score.',
          coverage: { form: 'full' }, altMarkets: [],
        }],
      },
      expected_bundle: {
        bundle_date: date, generation_id: 'gen-closeout',
        source_id: 'loaded-board',
      },
      now: () => nowMs,
    },
    dashboard: {
      board,
      expectedBoard: { board_date: board.date, source_id: board.source },
      nowMs,
    },
  };
}

test('three surfaces ready, frontend and backend missing by name', async () => {
  const r = await combinedCloseoutPreparedHeads(
    closeoutInputs(Date.now()));
  assert.equal(r.surfaces.admin_god_mode.ready, true);
  assert.equal(r.surfaces.user_chats.ready, true);
  assert.equal(r.surfaces.user_dashboard.ready, true);
  assert.deepEqual(r.missing.frontend, [
    'featured12_first', 'adopted51_rows', 'mobile_motion',
    'unavailable_verbatim',
  ]);
  assert.deepEqual(r.missing.backend, [
    'api_health', 'auth_session', 'persistence', 'board_pipeline',
  ]);
  assert.deepEqual(r.observers, { frontend: 'missing', backend: 'missing' });
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('one deliberately broken surface shows not ready', async () => {
  const r = await combinedCloseoutPreparedHeads(closeoutInputs(
    Date.now(), { incidents: [{ status: 'open' }] }));
  assert.equal(r.surfaces.admin_god_mode.ready, false);
  assert.deepEqual(r.missing.admin_god_mode, ['incident_ack']);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('unknown and unproven incidents block admin beside mechanism', async () => {
  // Allowlist restack regression: a status nobody has named, and an
  // acknowledged row with no acknowledgement record, must not report
  // admin ready even with the exact acknowledgement mechanism present.
  for (const incidents of [
    [{ status: 'investigating' }],
    [{ status: 'acknowledged' }],
    [{ status: 'acknowledged', acknowledgedBy: '  ' }],
  ]) {
    const r = await combinedCloseoutPreparedHeads(closeoutInputs(
      Date.now(), { incidents }));
    assert.equal(r.surfaces.admin_god_mode.ready, false);
    assert.deepEqual(r.missing.admin_god_mode, ['incident_ack']);
    assert.equal(r.ready, false);
    assert.equal(r.spend_allowed, false);
  }
  const proven = await combinedCloseoutPreparedHeads(closeoutInputs(
    Date.now(), {
      incidents: [{
        status: 'acknowledged', acknowledgedBy: 'operator-1',
        acknowledgedAt: new Date().toISOString(),
      }],
    }));
  assert.equal(proven.surfaces.admin_god_mode.ready, true);
});

test('injected observers complete readiness, spend still gated', async () => {
  const r = await combinedCloseoutPreparedHeads({
    ...closeoutInputs(Date.now()),
    observeFrontend: async () => ({
      source: {
        sections: ['featured12', 'adopted51'], adopted_rows: 51,
        mobile_motion: {
          mobile_proven: true, reduced_motion_respected: true,
        },
        unavailable_text: 'Not publicly available',
      },
      checks: { observer_fixture: true },
    }),
    observeBackend: async () => ({
      source: {
        health: { status: 'ok' }, auth: { session_verified: true },
        persistence: { round_trip: true },
        pipeline: { board_produced: true, booking_reload_exact: true },
      },
      checks: { observer_fixture: true },
    }),
  });
  assert.equal(r.ready, true);
  assert.equal(r.spend_allowed, false);
  assert.deepEqual(r.observers, { frontend: 'ran', backend: 'ran' });
});
