import test from 'node:test';
import assert from 'node:assert/strict';
import * as preparedHeadsModule from '../prepared-heads.mjs';
import {
  preparedHeadsFromSources, collectEvidence,
  ADMIN_STEP_UP_MINUTES, PREPARED_SURFACES,
} from '../prepared-heads.mjs';

const REQ = {
  admin_god_mode: ['owner_audit', 'step_up_5min', 'board_runs', 'incident_ack'],
  frontend: ['featured12_first', 'adopted51_rows', 'mobile_motion', 'unavailable_verbatim'],
  backend: ['api_health', 'auth_session', 'persistence', 'board_pipeline'],
  user_dashboard: ['tier_fence', 'feeling_lucky_whatsapp_only', 'history_rows', 'settings', 'featured12_tier_fence'],
  user_chats: ['billing_before_model', 'grounded_numbers', 'personal_data_stripped_fallback', 'quota'],
};
const fullSources = () => ({
  admin_god_mode: {
    audit_entries: [{ actor: 'owner', action: 'step_up' }],
    step_up_minutes: 5,
    board_runs: [{ status: 'withheld' }],
    incidents: [{ acknowledged: true }],
  },
  frontend: {
    sections: ['featured12', 'adopted51'],
    adopted_rows: 51,
    adopted_categories: Array.from({ length: 51 },
      (_, i) => `adopted_${i + 1}`),
    mobile_motion: {
      mobile_proven: true, reduced_motion_respected: true,
      head: 'abc1234', captured_at: '2026-12-29T12:00:00.000Z',
      viewport_width: 390,
    },
    unavailable_text: 'Not publicly available: story.',
    unavailable_missing_fields: ['story'],
  },
  backend: {
    health: { status: 'ok' },
    auth: { session_verified: true },
    persistence: { round_trip: true },
    pipeline: { board_produced: true, booking_reload_exact: true },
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
    quota: { limit: 100, used: 3 },
  },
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
  s.frontend.mobile_motion.mobile_proven = 'yes';
  assert.equal(preparedHeadsFromSources(s).surfaces.frontend.ready, false);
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
  s.admin_god_mode.step_up_minutes = 30;
  const e = collectEvidence(s);
  assert.equal(e.frontend.featured12_first, false);
  assert.equal(e.frontend.adopted51_rows, false);
  assert.equal(e.user_chats.billing_before_model, false);
  assert.equal(e.backend.board_pipeline, false);
  assert.equal(e.admin_god_mode.step_up_5min, false);
  assert.equal(preparedHeadsFromSources(s).ready, false);
});

test('dashboard featured evidence needs board and service fences', () => {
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
      .includes('featured12_tier_fence'));
  }
});

test('missing source surface is all-false, never ready', () => {
  const e = collectEvidence({});
  for (const name of PREPARED_SURFACES) {
    assert.ok(Object.values(e[name]).every((v) => v === false), name);
  }
});
