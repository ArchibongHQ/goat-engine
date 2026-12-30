// Backend prepared-heads caller: local server health mechanics with
// no injected build identity, isolated auth and persistence probes,
// and board pipeline missing by name without bound artefacts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  backendPreparedHeads, observeBackendSource,
} from '../public-app/prepared-heads-backend-caller.mjs';
import { backendEvidence } from '../public-app/prepared-heads.mjs';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const now = () => Date.parse('2026-12-29T10:00:00Z');

test('health mechanics prove; no expectation, binding stays missing', async () => {
  const r = await backendPreparedHeads({ now });
  assert.deepEqual(r.checks, {
    health_local_mechanics: true,
    health_build_bound: false,
    auth_session_revoked: true,
    persistence_reloaded: true,
  });
  // The caller injects no build identity and supplies no expected
  // commit, so the server reports its artefact identity and
  // binding stays missing by name: nothing independent to bind to.
  assert.equal(r.build_id, r.checkout_head);
  assert.ok(['checkout-clean', 'checkout-dirty'].includes(r.build_source));
  assert.equal(r.expected_build_id, null);
  assert.equal(r.build_binding, 'missing');
  assert.match(r.checkout_head, /^[0-9a-f]{40}$/);
  assert.deepEqual(r.evidence, {
    api_health: false,
    auth_session: true,
    persistence: true,
    board_pipeline: false,
  });
  assert.deepEqual(r.backend.missing, ['api_health', 'board_pipeline']);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.frontend.missing.length > 0);
});

test('asserted summary pipeline record never proves pipeline', async () => {
  const { source } = await observeBackendSource({
    now,
    pipelineRecord: {
      board_date: '2026-12-29', generation_id: 'gen-1',
      status: 'published', codes_booked: 51, booking_reload_exact: true,
    },
  });
  assert.equal(backendEvidence(source).board_pipeline, false);
  assert.equal(backendEvidence(source).auth_session, true);
});

const artefacts = (overrides = {}) => ({
  expected_generation_id: 'gen-2026-12-29-main',
  board: {
    board_date: '2026-12-29', generation_id: 'gen-2026-12-29-main',
    status: 'published',
  },
  receipts: [
    {
      category: 'core-3-odds', code: 'CODE1',
      generation_id: 'gen-2026-12-29-main', booking_reload_exact: true,
    },
    {
      category: 'oracle-native-1', code: 'CODE2',
      generation_id: 'gen-2026-12-29-main', booking_reload_exact: true,
    },
  ],
  ...overrides,
});

test('withheld, stale, mismatched or unreconciled artefacts never prove pipeline', async () => {
  for (const pipelineArtefacts of [
    artefacts({ board: { board_date: '2026-12-29', generation_id: 'gen-2026-12-29-main', status: 'withheld' } }),
    artefacts({ board: { board_date: '2026-12-28', generation_id: 'gen-2026-12-29-main', status: 'published' } }),
    artefacts({ expected_generation_id: 'gen-other' }),
    artefacts({ receipts: [] }),
    artefacts({
      receipts: [{
        category: 'core-3-odds', code: 'CODE1',
        generation_id: 'gen-other', booking_reload_exact: true,
      }],
    }),
    artefacts({
      receipts: [{
        category: 'core-3-odds', code: 'CODE1',
        generation_id: 'gen-2026-12-29-main', booking_reload_exact: false,
      }],
    }),
    artefacts({
      receipts: [
        {
          category: 'core-3-odds', code: 'CODE1',
          generation_id: 'gen-2026-12-29-main', booking_reload_exact: true,
        },
        {
          category: 'core-3-odds', code: 'CODE2',
          generation_id: 'gen-2026-12-29-main', booking_reload_exact: true,
        },
      ],
    }),
  ]) {
    const r = await backendPreparedHeads({ pipelineArtefacts, now });
    assert.equal(r.evidence.board_pipeline, false);
    assert.ok(r.backend.missing.includes('board_pipeline'));
  }
});

test('bound board and receipt artefacts prove pipeline only', async () => {
  const r = await backendPreparedHeads({
    pipelineArtefacts: artefacts(), now,
  });
  assert.equal(r.evidence.board_pipeline, true);
  assert.equal(r.generation_id, 'gen-2026-12-29-main');
  // Build binding still missing, so backend and overall stay not
  // ready and spend stays false.
  assert.deepEqual(r.backend.missing, ['api_health']);
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
});

test('producer rejects unbound health and unreconciled pipeline shapes', () => { // rule-map: D36 effect=gate
  const e = backendEvidence({
    health: {
      status: 'ok', build_id: 'head-test-1',
      expected_build_id: 'head-test-1', checkout_head: 'head-test-1',
      database_mode: 'local-file', money: false,
    },
    auth: { session_verified: true },
    persistence: { round_trip: true },
    pipeline: {
      board_produced: true, booking_reload_exact: true,
      generation_id: 'gen-1', codes_booked: 51, receipts_verified: 50,
    },
  });
  assert.deepEqual(e, {
    api_health: false, auth_session: false,
    persistence: false, board_pipeline: false,
  });
});

test('fabricated seam manifest never binds, even when expected matches', async (t) => {
  const commit = 'c'.repeat(40);
  const dir = mkdtempSync(join(tmpdir(), 'build-identity-caller-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, 'build-identity.json'),
    JSON.stringify({ commit, built_at: '2026-12-29T18:00:00Z' }));
  // The caller chose this folder, so its manifest is asserted, not
  // artefact-derived. Matching the expectation cannot bind it.
  const seam = await backendPreparedHeads({
    now, expectedBuildId: commit, buildIdentityRoot: dir,
  });
  assert.equal(seam.build_id, commit);
  assert.equal(seam.build_source, 'artefact-manifest-seam');
  assert.equal(seam.build_binding, 'missing');
  assert.equal(seam.checks.health_build_bound, false);
  assert.equal(seam.evidence.api_health, false);
  assert.deepEqual(seam.backend.missing, ['api_health', 'board_pipeline']);
  assert.equal(seam.ready, false);
  assert.equal(seam.spend_allowed, false);

  const wrong = await backendPreparedHeads({
    now, expectedBuildId: 'd'.repeat(40), buildIdentityRoot: dir,
  });
  assert.equal(wrong.build_binding, 'missing');
  assert.equal(wrong.evidence.api_health, false);
});
