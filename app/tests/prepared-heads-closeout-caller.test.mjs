// Combined closeout caller tests: all five real surfaces gather in
// one verdict through their real observers, injected fixture
// observers cannot complete readiness, one broken surface shows
// not ready, and readiness alone never allows spend. No merge,
// deploy, payment or real provider.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard } from '../public-app/board-feed.mjs';
import {
  combinedCloseoutPreparedHeads,
} from '../public-app/prepared-heads-closeout-caller.mjs';
import {
  produceMobileMotionProof,
} from '../public-app/mobile-motion-proof-producer.mjs';

const lagosToday = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

function loadedBoard(date) {
  const dir = mkdtempSync(join(tmpdir(), 'closeout-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date, generation_id: 'gen-closeout',
    generated_at_utc: new Date().toISOString(),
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
      expectedBoard: {
        board_date: board.date, source_id: board.source,
        generation_id: board.generationId,
      },
      nowMs,
    },
  };
}

test('real observers run, unproven proof stays missing by name', async () => {
  const r = await combinedCloseoutPreparedHeads(
    closeoutInputs(Date.now()));
  assert.equal(r.surfaces.admin_god_mode.ready, true);
  assert.equal(r.surfaces.user_chats.ready, true);
  assert.equal(r.surfaces.user_dashboard.ready, true);
  // Real frontend observer: the board binds from the artefact;
  // renderer proof stays missing under the 30 Dec 2026
  // analysis bound on the real bundle, and no mobile proof
  // was loaded.
  assert.equal(r.checks.frontend.board_bound, true);
  assert.equal(r.checks.frontend.featured12_first, false);
  assert.ok(r.missing.frontend.includes('featured12_first'));
  assert.ok(r.missing.frontend.includes('mobile_motion'));
  // Real backend observer: isolated auth and persistence prove,
  // build binding and pipeline stay missing by name.
  assert.deepEqual(r.missing.backend, ['api_health', 'board_pipeline']);
  assert.deepEqual(r.observers, {
    admin: 'ran', chats: 'ran', dashboard: 'ran',
    frontend: 'ran', backend: 'ran',
  });
  assert.equal(r.ok, false);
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

test('injected fixture observers cannot complete readiness', async () => {
  const perfect = async () => ({
    source: {
      sections: ['featured12', 'adopted51'], adopted_rows: 51,
      mobile_motion: {
        mobile_proven: true, reduced_motion_respected: true,
      },
      unavailable_text: 'Not publicly available',
      health: { status: 'ok' }, auth: { session_verified: true },
      persistence: { round_trip: true },
      pipeline: { board_produced: true, booking_reload_exact: true },
    },
    checks: { observer_fixture: true },
  });
  const r = await combinedCloseoutPreparedHeads({
    ...closeoutInputs(Date.now()),
    observeFrontend: perfect,
    observeBackend: perfect,
    ownerSpendApproval: true,
  });
  // The real observers ran instead: mobile, build binding and
  // pipeline proof are still missing, so even exact spend approval
  // cannot allow spend on an unready verdict.
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
  assert.ok(r.missing.frontend.includes('mobile_motion'));
  assert.deepEqual(r.missing.backend, ['api_health', 'board_pipeline']);
});

test('loaded mobile proof and receipts reach the real observers', async () => {
  const nowMs = Date.now();
  const produced = produceMobileMotionProof({
    head: 'abc1234',
    captured_at: new Date(nowMs).toISOString(),
    source_id: 'local-device-proof',
    viewport: { width: 390, height: 844, touch: true },
    reduced_motion: {
      media_matches: true, sampled_animation_names: ['none'],
    },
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
  }, { expectedHead: 'abc1234', nowMs });
  assert.equal(produced.ok, true);
  const inputs = closeoutInputs(nowMs);
  const r = await combinedCloseoutPreparedHeads({
    ...inputs,
    frontend: {
      mobileProof: produced.artefact,
      expectedHead: 'abc1234',
      expectedMobileProducer: 'mobile-motion-proof-producer',
      expectedMobileSource: 'local-device-proof',
      nowMs,
    },
    backend: {
      receipts: [{
        category: 'steady_2', code: 'RETNXD',
        generation_id: 'gen-closeout', booking_reload_exact: true,
      }],
    },
  });
  assert.equal(r.checks.frontend.mobile_motion, true);
  assert.ok(!r.missing.frontend.includes('mobile_motion'));
  // Pipeline artefacts prove; build binding alone keeps backend
  // not ready, so overall ready and spend stay false.
  assert.deepEqual(r.missing.backend, ['api_health']);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('caller pipeline artefacts cannot prove a different board', async () => {
  const nowMs = Date.now();
  const date = lagosToday(nowMs);
  const r = await combinedCloseoutPreparedHeads({
    ...closeoutInputs(nowMs),
    backend: {
      // A complete, self-consistent bundle for another board and
      // generation. The combined caller must ignore it and judge
      // the loaded board with the loaded receipts, of which there
      // are none, so the pipeline stays missing by name.
      pipelineArtefacts: {
        board: {
          date, status: 'published', generation_id: 'gen-other',
        },
        receipts: [{
          category: 'steady_2', code: 'TEST07',
          generation_id: 'gen-other', booking_reload_exact: true,
        }],
        expected_generation_id: 'gen-other',
      },
    },
  });
  assert.deepEqual(r.missing.backend, ['api_health', 'board_pipeline']);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('throwing admin artefacts fail closed by name', async () => {
  const inputs = closeoutInputs(Date.now());
  const r = await combinedCloseoutPreparedHeads({
    ...inputs,
    admin: {
      get auditEntries() { throw new Error('store unavailable'); },
    },
  });
  // No rejection: admin is named missing with its observer failed, // rule-map: D36 effect=gate
  // so the owner route returns this verdict and audits the run.
  assert.equal(r.observers.admin, 'failed');
  assert.equal(r.surfaces.admin_god_mode.ready, false);
  assert.ok(r.missing.admin_god_mode.length > 0);
  assert.equal(r.ok, false);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});
