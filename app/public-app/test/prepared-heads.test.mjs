import test from 'node:test';
import assert from 'node:assert/strict';
import * as preparedHeadsModule from '../prepared-heads.mjs';
import {
  preparedHeadsFromSources, collectEvidence,
  ADMIN_STEP_UP_MINUTES, ADOPTED_51_CATEGORIES, PREPARED_SURFACES,
} from '../prepared-heads.mjs';

const REQ = {
  admin_god_mode: ['owner_audit', 'step_up_5min', 'board_runs', 'incident_ack'],
  frontend: ['featured12_first', 'adopted51_rows', 'mobile_motion', 'unavailable_verbatim'],
  backend: ['api_health', 'auth_session', 'persistence', 'board_pipeline'],
  user_dashboard: ['tier_fence', 'feeling_lucky_whatsapp_only', 'history_rows', 'settings', 'featured12_tier_fence'], // rule-map: D36 effect=gate
  user_chats: ['billing_before_model', 'grounded_numbers', 'personal_data_stripped_fallback', 'quota'], // rule-map: D36 effect=gate
};
const fullSources = () => ({
  admin_god_mode: {
    audit_entries: [{ actor: 'owner', role: 'owner', action: 'incident.acknowledge' }],
    audit_chain_verified: true,
    step_up_minutes: 5, // rule-map: D36 effect=gate
    board_runs: [{ status: 'published' }],
    incidents: [{ status: 'acknowledged', acknowledged: true }],
  },
  frontend: {
    sections: ['featured12', 'adopted51'],
    featured_renderer_bound: true,
    adopted_rows: 51,
    adopted_categories: [...ADOPTED_51_CATEGORIES],
    adopted_statuses: ADOPTED_51_CATEGORIES.map(
      (_, i) => (i === 0 ? 'booked' : 'empty')),
    adopted_renderer_bound: true,
    board_date: new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
      day: '2-digit',
    }).format(new Date()),
    generation_id: 'gen-test',
    mobile_motion: {
      mobile_proven: true, reduced_motion_respected: true,
      motion_pause_exercised: true,
      head: 'abc1234', producer_id: 'producer-1',
      source_id: 'source-1', record_id: 'record-1',
      artefact_sha256: 'c'.repeat(64),
      captured_at: new Date().toISOString(),
      viewport_width: 390,
    },
    unavailable_text:
      "Not publicly available in today's bundle: story. "
      + 'Nothing is estimated to fill the gap.',
    unavailable_missing_fields: ['story'],
  },
  backend: {
    health: {
      status: 'ok', build_id: 'head-abc', expected_build_id: 'head-abc',
      expected_build_source: 'operator-record',
      checkout_head: 'head-abc', build_binding: 'bound',
      build_source: 'checkout-clean',
      database_mode: 'local-file', money: false,
    },
    auth: {
      session_verified: true, revoked_after_logout: true, isolated_store: true,
    },
    persistence: { round_trip: true, reloaded_from_disk: true },
    pipeline: {
      board_produced: true, booking_reload_exact: true,
      generation_id: 'gen-2026-12-29-main',
      codes_booked: 51, receipts_verified: 51,
    },
  },
  user_dashboard: {
    tier_fence: { enforced: true },
    featured12: {
      tier_fence_enforced: true,
      service_fence_enforced: true,
    },
    feeling_lucky_channel: 'whatsapp',
    history_rows: [{ kind: 'board' }],
    settings: { persisted: true },
  },
  user_chats: {
    call_order: ['billing', 'model'],
    grounded_numbers: [{ value: 51, source: 'board' }],
    personal_data: { stripped: true, fallback_used: true },
    quota: { limit: 100, used: 3 }, // rule-map: D36 effect=gate
  },
});

test('bare-boolean judge is not exported for production callers', () => {
  assert.equal('preparedHeads' in preparedHeadsModule, false);
});

test('missing evidence fails closed, spend blocked, backend named', () => {
  const r = preparedHeadsFromSources({});
  assert.equal(r.ready, false); assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.admin_god_mode.missing.includes('step_up_5min'));
  assert.deepEqual(r.surfaces.backend.missing, REQ.backend);
  assert.equal(ADMIN_STEP_UP_MINUTES, 5);
});

test('bare boolean judge is not exported for production callers', () => {
  assert.equal('preparedHeads' in preparedHeadsModule, false);
  assert.equal(typeof preparedHeadsModule.preparedHeadsFromSources,
    'function');
});

test('ready local alone never allows spend; owner approval required', () => {
  const r = preparedHeadsFromSources(fullSources());
  assert.equal(r.ready, true);
  assert.equal(r.spend_allowed, false);
  assert.match(r.note, /owner approval/);
  assert.equal(preparedHeadsFromSources(fullSources(),
    { owner_spend_approval: 'yes' }).spend_allowed, false);
  assert.equal(preparedHeadsFromSources(fullSources(),
    { owner_spend_approval: true }).spend_allowed, true);
});

test('truthy non-boolean source proof does not pass', () => {
  const s = fullSources();
  s.frontend.sections = 'featured12';
  assert.equal(preparedHeadsFromSources(s).surfaces.frontend.ready, false);
  s.frontend.mobile_motion.mobile_proven = 'yes';
  assert.equal(preparedHeadsFromSources(s).surfaces.frontend.ready, false);
});

test('admin producer rejects login-only audit and withheld board', () => { // rule-map: D36 effect=gate
  const s = fullSources();
  s.admin_god_mode.audit_entries = [
    { actor: 'owner', role: 'owner', action: 'auth.login' },
    { actor: 'owner', role: 'owner', action: 'route.view' },
  ];
  s.admin_god_mode.board_runs = [{ status: 'withheld' }];
  const e = collectEvidence(s).admin_god_mode;
  assert.equal(e.owner_audit, false);
  assert.equal(e.board_runs, false);
  s.admin_god_mode.audit_entries = [
    { actor: 'owner', role: 'owner', action: 'incident.acknowledge' },
  ];
  s.admin_god_mode.audit_chain_verified = false;
  assert.equal(collectEvidence(s).admin_god_mode.owner_audit, false);
});

test('clean incident queue passes only with ack mechanism proof', () => {
  const s = fullSources();
  s.admin_god_mode.incidents = [{ status: 'fixed', acknowledged: false }];
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, false);
  s.admin_god_mode.incident_ack_mechanism = {
    method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge',
    min_role: 'operator', permission: 'board:operate', // rule-map: D36 effect=gate
  };
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, true);
  s.admin_god_mode.incidents = [{ status: 'open', acknowledged: false }];
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, false);
});

test('unknown or malformed incident status blocks beside ack mechanism', () => {
  const s = fullSources();
  s.admin_god_mode.incident_ack_mechanism = {
    method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge',
    min_role: 'operator', permission: 'board:operate', // rule-map: D36 effect=gate
  };
  const blocking = [
    { status: 'investigating', acknowledged: true },
    { status: 'OPEN', acknowledged: false },
    { status: '', acknowledged: false },
    { acknowledged: true },
    { status: null, acknowledged: false },
    { status: 'acknowledged', acknowledged: false },
    'not-an-incident',
    null,
  ];
  for (const incident of blocking) {
    s.admin_god_mode.incidents = [incident];
    assert.equal(collectEvidence(s).admin_god_mode.incident_ack, false,
      JSON.stringify(incident));
  }
  // The allowlisted shapes still pass beside the mechanism proof.
  s.admin_god_mode.incidents = [];
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, true);
  s.admin_god_mode.incidents = [{ status: 'fixed', acknowledged: false }];
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, true);
  s.admin_god_mode.incidents = [{ status: 'acknowledged', acknowledged: true }];
  assert.equal(collectEvidence(s).admin_god_mode.incident_ack, true);
});

test('producers derive ready evidence from observed artefacts', () => {
  const r = preparedHeadsFromSources(fullSources());
  assert.equal(r.ready, true);
  assert.equal(r.spend_allowed, false);
});

test('producers fail closed on malformed or reordered artefacts', () => {
  const s = fullSources();
  s.frontend.sections = ['adopted51', 'featured12'];
  s.frontend.adopted_rows = 26;
  s.user_chats.call_order = ['model', 'billing'];
  s.backend.pipeline.booking_reload_exact = false;
  s.admin_god_mode.step_up_minutes = 30; // rule-map: D36 effect=gate
  const e = collectEvidence(s);
  assert.equal(e.frontend.featured12_first, false);
  assert.equal(e.frontend.adopted51_rows, false);
  assert.equal(e.user_chats.billing_before_model, false);
  assert.equal(e.backend.board_pipeline, false);
  assert.equal(e.admin_god_mode.step_up_5min, false);
  assert.equal(preparedHeadsFromSources(s).ready, false);
});

test('dashboard featured evidence needs board and service fences', () => { // rule-map: D36 effect=gate
  for (const featured12 of [
    { tier_fence_enforced: true },
    { service_fence_enforced: true },
    { tier_fence_enforced: true, service_fence_enforced: false },
    { tier_fence_enforced: false, service_fence_enforced: true },
  ]) {
    const s = fullSources();
    s.user_dashboard.featured12 = featured12;
    const r = preparedHeadsFromSources(s);
    assert.equal(r.surfaces.user_dashboard.ready, false);
    assert.ok(r.surfaces.user_dashboard.missing
      .includes('featured12_tier_fence')); // rule-map: D36 effect=gate
  }
});

test('missing source surface is all-false, never ready', () => {
  const e = collectEvidence({});
  for (const name of PREPARED_SURFACES) {
    assert.ok(Object.values(e[name]).every((v) => v === false), name);
  }
});
