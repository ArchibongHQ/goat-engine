// Backend prepared-heads caller: real local server health bound to
// the expected build, isolated auth and persistence probes, and board
// pipeline missing by name without a bound published record.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  backendPreparedHeads, observeBackendSource,
} from '../public-app/prepared-heads-backend-caller.mjs';
import { backendEvidence } from '../public-app/prepared-heads.mjs';

const now = () => Date.parse('2026-12-29T10:00:00Z');

test('health, auth and persistence prove; pipeline missing by name', async () => {
  const r = await backendPreparedHeads({ expectedBuildId: 'head-test-1', now });
  assert.deepEqual(r.checks, {
    health_build_bound: true,
    auth_session_revoked: true,
    persistence_reloaded: true,
  });
  assert.deepEqual(r.evidence, {
    api_health: true,
    auth_session: true,
    persistence: true,
    board_pipeline: false,
  });
  assert.deepEqual(r.backend.missing, ['board_pipeline']);
  assert.equal(r.build_id, 'head-test-1');
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.frontend.missing.length > 0);
});

test('missing expected build identity fails health closed', async () => {
  const { source } = await observeBackendSource({ now });
  assert.equal(backendEvidence(source).api_health, false);
  assert.equal(backendEvidence(source).auth_session, true);
});

test('withheld or stale pipeline record never proves pipeline', async () => {
  for (const pipelineRecord of [
    { board_date: '2026-12-29', generation_id: 'gen-1', status: 'withheld', codes_booked: 0, booking_reload_exact: false },
    { board_date: '2026-12-28', generation_id: 'gen-1', status: 'published', codes_booked: 51, booking_reload_exact: true },
    { board_date: '2026-12-29', status: 'published', codes_booked: 51, booking_reload_exact: true },
  ]) {
    const r = await backendPreparedHeads({
      expectedBuildId: 'head-test-1', pipelineRecord, now,
    });
    assert.equal(r.evidence.board_pipeline, false);
    assert.deepEqual(r.backend.missing, ['board_pipeline']);
  }
});

test('bound published pipeline record completes backend surface only', async () => {
  const r = await backendPreparedHeads({
    expectedBuildId: 'head-test-1',
    pipelineRecord: {
      board_date: '2026-12-29', generation_id: 'gen-2026-12-29-main',
      status: 'published', codes_booked: 51, booking_reload_exact: true,
    },
    now,
  });
  assert.equal(r.backend.ready, true);
  assert.equal(r.generation_id, 'gen-2026-12-29-main');
  // Other surfaces still missing: overall ready and spend stay false.
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('producer rejects unbound health and unrevoked session shapes', () => {
  const e = backendEvidence({
    health: { status: 'ok' },
    auth: { session_verified: true },
    persistence: { round_trip: true },
    pipeline: { board_produced: true, booking_reload_exact: true },
  });
  assert.deepEqual(e, {
    api_health: false, auth_session: false,
    persistence: false, board_pipeline: false,
  });
});
