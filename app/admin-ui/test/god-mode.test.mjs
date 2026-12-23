import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  buildOperations, buildRunRecord, demoOperations, defaultRestrictions,
  effectiveRestrictions, applyRestrictionToggle, openPersonalRecord,
  requestExport, injectedFailureProof, STAGES, AUDIENCE_VIEWS,
  canViewAudience, isOwner,
} from '../god-mode.mjs';

test('run record joins all eleven canonical stages with honest missing states', () => {
  const run = buildRunRecord({ runDir: null, date: '2026-12-21', injected: {
    verdicts: { verdicts: [{ verdict: 'SELECTION' }, { verdict: 'NO_BET' }] },
    codes: { slips: [{ name: 'Steady', code: 'SECRET', legs: [{}], total_odds: 2.5 }] },
  } });
  assert.deepEqual(run.stages.map((s) => s.name), STAGES);
  assert.equal(run.identityHiddenByDefault, true);
  assert.equal(JSON.stringify(run).includes('SECRET'), false);
  assert.equal(run.stages.find((s) => s.name === 'arbiter').state, 'unknown');
});

test('operations cover internal and external monitoring areas', () => {
  const ops = buildOperations({ dailyRunsDir: null, injected: {
    modelReceipts: [{ model: 'glm', tokens: 100, fallback: true }],
  } });
  assert.equal(ops.internal.modelRouting.byModel.glm.fallbacks, 1);
  assert.equal(ops.internal.tokenPass.state, 'not_purchased');
  assert.ok('failureLoop' in ops.internal && 'backups' in ops.internal);
  assert.ok('publicSurface' in ops.external && 'vendorHealth' in ops.external);
  assert.equal(demoOperations().demonstration, true);
});

test('restriction toggles default safe, expire, and need a reason', () => {
  const defaults = defaultRestrictions();
  assert.equal(defaults.identity_visibility.enabled, false);
  assert.equal(defaults.export.enabled, false);
  const now = Date.parse('2026-12-21T07:00:00Z');
  assert.equal(applyRestrictionToggle(defaults, { name: 'export',
    enabled: true, actor: 'admin', reason: '', now }).ok, false);
  const changed = applyRestrictionToggle(defaults, { name: 'export',
    enabled: true, actor: 'admin', reason: 'case work', secondApprover: 'admin-2', now,
    expiresAt: '2026-12-21T08:00:00Z' });
  assert.equal(changed.ok, true);
  assert.equal(effectiveRestrictions(changed.state, now).export.enabled, true);
  assert.equal(effectiveRestrictions(changed.state, now + 2 * 3600000)
    .export.enabled, false);
});

test('personal opening needs purpose and case, export needs second approver', () => {
  const restrictions = defaultRestrictions();
  assert.equal(openPersonalRecord({ purpose: 'browsing',
    caseReference: 'case-1', restrictions }).ok, false);
  assert.equal(openPersonalRecord({ purpose: 'support_case',
    restrictions }).ok, false);
  const opened = openPersonalRecord({ purpose: 'support_case',
    caseReference: 'case-1', restrictions });
  assert.equal(opened.ok, true);
  assert.equal(opened.identityVisible, false);
  assert.equal(requestExport({ purpose: 'support_case',
    caseReference: 'case-1', actor: 'admin', secondApprover: 'other',
    restrictions }).error, 'export_toggle_off');
});

test('injected failures are named by the console proof', () => {
  const proof = injectedFailureProof();
  assert.equal(proof.ok, true);
  assert.equal(proof.named.length, 6);
});

test('dashboard page carries animated operations wall with pause control', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(page, /Operations console/);
  assert.match(page, /motionPause/);
  assert.match(page, /prefers-reduced-motion/);
  assert.match(page, /ops-wall/);
  assert.equal(page.includes('\u2014'), false);
});

test('owner has unfettered view and edit in every audience view', () => {
  assert.equal(isOwner('owner'), true);
  for (const audience of AUDIENCE_VIEWS) {
    assert.equal(canViewAudience({ role: 'owner', audience }).ok, true, audience);
  }
  assert.equal(canViewAudience({ role: 'viewer', audience: 'owner' }).ok, false);
  assert.equal(canViewAudience({ role: 'admin', audience: 'owner' }).ok, false);
  assert.equal(canViewAudience({ role: 'admin', audience: 'viewer' }).ok, true);
  const restrictions = defaultRestrictions();
  const opened = openPersonalRecord({ actorRole: 'owner',
    audience: 'masked_support', restrictions });
  assert.equal(opened.ok, true);
  assert.equal(opened.masked, false);
  assert.equal(opened.identityVisible, true);
  assert.equal(requestExport({ actorRole: 'owner', actor: 'local-owner',
    restrictions }).ok, true);
  assert.equal(openPersonalRecord({ actorRole: 'admin',
    restrictions }).ok, false);
  assert.equal(requestExport({ actorRole: 'admin', actor: 'local-admin',
    restrictions }).ok, false);
});

test('owner assigns what an admin sees, admin cannot widen assignment', () => {
  const defaults = defaultRestrictions();
  const now = Date.parse('2026-12-21T07:00:00Z');
  const assigned = applyRestrictionToggle(defaults, { name: 'export',
    enabled: true, actor: 'local-owner', actorRole: 'owner',
    assignedRoles: ['operator'], now });
  assert.equal(assigned.ok, true);
  assert.deepEqual(assigned.state.export.roles, ['owner', 'operator']);
  assert.equal(assigned.state.export.expiresAt, null);
  assert.equal(applyRestrictionToggle(defaults, { name: 'export',
    enabled: true, actor: 'local-admin', actorRole: 'admin',
    reason: 'case work', assignedRoles: ['admin'], now }).error,
  'owner_assignment_only');
});
