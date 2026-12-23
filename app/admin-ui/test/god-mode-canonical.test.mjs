import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, utimesSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import {
  buildOperations, buildRunRecord, demoOperations, defaultRestrictions,
  applyRestrictionToggle, requestExport, suppressSmallGroups, STAGES,
} from '../god-mode.mjs';
import { SECTIONS, PERMISSION_CATALOGUE, ROLE_PERMISSIONS } from '../notification-rbac.mjs';

const write = (dir, name, value, mtime) => {
  const path = join(dir, name);
  writeFileSync(path, JSON.stringify(value));
  if (mtime) utimesSync(path, mtime, mtime);
  return path;
};

test('canonical wall has identity and release stages and honest states', () => {
  assert.deepEqual(STAGES, ['acquisition', 'identity_matching', 'enrichment',
    'goat', 'oracle', 'arbiter', 'slips', 'release_gate', 'booking',
    'delivery', 'scoring']);
  const now = Date.parse('2026-12-23T15:00:00+01:00');
  const run = buildRunRecord({ runDir: null, date: '2026-12-23', now,
    injected: {
      verdicts: { verdicts: [{ verdict: 'SELECTION', confidence_pct: 70 }] },
      coverage: { listed_fixtures: 1, odds_present_share: 1 },
      coverageManifest: { fixtures_total: 1, dead_sources: ['dead-feed'],
        stale_sources: [], sources: [{ name: 'feed', status: 'ok',
          coverage_percent: 100, fixtures_covered: 1 }] },
      enrichment: { partial: true, missing_steps: ['weather'], steps: [
        { name: 'weather', status: 'failed', duration_ms: 12 }] },
      arbiter: { summary: { fixtures: 1, chosen: 1, chosen_goat: 1,
        chosen_oracle: 0, disagreements: 0, producer_faults: 0,
        reject_both: 0, factcheck_failed: 0 },
      final_picks: [{ chosen_engine: 'goat', source: 'goat' }],
      engine_picks: [{ source: 'goat' }, { source: 'oracle' }] },
      slipsDoc: { slips: [{ name: 'Steady', legs: [{}], combined_odds: 2,
        empty_reason: null }, { name: 'Long', legs: [], combined_odds: null,
        empty_reason: 'No clean legs.' }] },
      codes: { slips: [{ name: 'Steady', code: 'SECRET', legs: 1,
        status: 'booked', achieved_odds: 2 }] },
      releaseGate: { passed: false, withheld: true,
        checks: { board_content: { passed: false } } },
      checklist: { summary: { PASS: 1, FAIL: 1, WARN: 0, PENDING: 0 },
        final_gate: { blocked: true } },
      booking: { slips: { Steady: { code: 'SECRET', booked: 1,
        requested: 1, verified: true } }, drops: [{ reason: 'kickoff' }] },
      deliveryLedger: { entries: {
        a: { run_date: '2026-12-23', channel_kind: 'telegram',
          status: 'SENT', codes: ['SECRET'], chat_id: 'private' },
        b: { run_date: '2026-12-23', channel_kind: 'whatsapp',
          status: 'FAILED_TERMINAL', codes: ['SECRET'] },
      }, notices: [{ run_date: '2026-12-23', kind: 'withheld',
        channel: 'telegram', event: 'sent' }] },
      withheld: { fixed: false, failing_checks: [{ id: 'gate' }] },
    } });
  const byName = Object.fromEntries(run.stages.map((s) => [s.name, s]));
  assert.equal(byName.identity_matching.state, 'failed');
  assert.equal(byName.enrichment.state, 'failed');
  assert.equal(byName.arbiter.detail.boundaryProof, 'passed');
  assert.equal(byName.release_gate.state, 'failed');
  assert.equal(byName.booking.detail.droppedLegs, 1);
  assert.equal(byName.delivery.state, 'failed');
  assert.equal(byName.delivery.detail.channels.telegram.sent, 1);
  assert.equal(byName.scoring.state, 'unknown');
  assert.equal(JSON.stringify(run).includes('SECRET'), false);
  assert.equal(JSON.stringify(run).includes('private'), false);
  for (const stage of run.stages) {
    assert.ok('lastSuccessAtWAT' in stage);
    assert.ok('durationMs' in stage);
    assert.ok('errorCount' in stage);
    assert.ok('affectedFixtures' in stage);
    assert.ok(stage.nextAction);
  }
});

test('fresh suffix run is discovered and stale evidence is not green', () => {
  const root = mkdtempSync(join(tmpdir(), 'god-mode-'));
  const fresh = join(root, '2026-12-23-fresh');
  mkdirSync(fresh);
  const old = new Date('2026-12-20T00:00:00Z');
  write(fresh, 'verdicts.json', { verdicts: [{ verdict: 'SELECTION' }] }, old);
  write(fresh, 'booking_2026-12-23-fresh_journal.json',
    { slips: { Steady: { booked: 1, verified: true } }, drops: [] }, old);
  const ops = buildOperations({ dailyRunsDir: root,
    now: Date.parse('2026-12-23T15:00:00+01:00') });
  assert.equal(ops.runs[0].runId, '2026-12-23-fresh');
  assert.equal(ops.runs[0].date, '2026-12-23');
  assert.equal(ops.runs[0].stages[0].state, 'stale');
  assert.equal(ops.runs[0].stages.find((s) => s.name === 'booking').state,
    'stale');
});

test('canonical access count, export controls and widening separation', () => {
  assert.equal(SECTIONS.length, 22);
  assert.equal(PERMISSION_CATALOGUE.length, 88);
  assert.equal(ROLE_PERMISSIONS.operator.includes('payments:view'), false);
  assert.equal(ROLE_PERMISSIONS.admin.includes('payments:view'), false);
  assert.equal(ROLE_PERMISSIONS.admin.includes('access:view'), true);
  const restrictions = defaultRestrictions();
  restrictions.export.enabled = true;
  restrictions.external_sharing.enabled = true;
  const base = { purpose: 'support_case', caseReference: 'case-1',
    actor: 'admin-a', secondApprover: 'admin-b', restrictions,
    now: Date.parse('2026-12-23T15:00:00+01:00') };
  assert.equal(requestExport(base).error, 'export_recipient_required');
  assert.equal(requestExport({ ...base, recipient: 'finance desk' }).error,
    'export_expiry_required');
  assert.equal(requestExport({ ...base, recipient: 'finance desk',
    expiresAt: '2026-12-24T15:00:00+01:00' }).error,
  'export_retention_required');
  assert.equal(requestExport({ ...base, recipient: 'finance desk',
    expiresAt: '2026-12-24T15:00:00+01:00',
    retention: 'delete after case closes' }).ok, true);
  assert.equal(applyRestrictionToggle(restrictions, { name: 'export',
    enabled: true, actor: 'admin-a', actorRole: 'admin',
    reason: 'case work', now: base.now }).error,
  'second_approver_required');
  assert.equal(applyRestrictionToggle(restrictions, { name: 'export',
    enabled: true, actor: 'admin-a', actorRole: 'admin',
    secondApprover: 'admin-b', reason: 'case work', now: base.now }).ok, true);
});

test('small groups are suppressed and demonstration panels are marked', () => {
  assert.deepEqual(suppressSmallGroups({ free: 3, paid: 9 }),
    { free: { count: null, suppressed: true },
      paid: { count: 9, suppressed: false } });
  const demo = demoOperations();
  assert.equal(demo.demonstration, true);
  assert.ok(demo.runs[0].stages.length >= 11);
  assert.ok(demo.runs[0].stages.every((s) => s.demonstration === true));
  assert.equal(demo.internal.demonstration, true);
  assert.equal(demo.external.demonstration, true);
});

test('latest suffixed withheld record wins over touched plain folder', () => {
  const root = mkdtempSync(join(tmpdir(), 'god-mode-withheld-'));
  const plain = join(root, '2026-12-23');
  const revised = join(root, '2026-12-23-revised');
  const invalid = join(root, '2026-13-40-revised');
  mkdirSync(plain); mkdirSync(revised); mkdirSync(invalid);
  const earlier = new Date('2026-12-23T10:00:00Z');
  const withheldAt = new Date('2026-12-23T16:00:00Z');
  const touchedLater = new Date('2026-12-23T17:00:00Z');
  write(plain, 'verdicts.json', { verdicts: [] }, earlier);
  utimesSync(plain, touchedLater, touchedLater);
  write(revised, 'withheld_2026-12-23-revised.json', {
    fixed: false, status: 'withheld',
    failing_checks: [{ id: 'slip-build' }],
  }, withheldAt);
  write(invalid, 'withheld_2026-13-40.json', { fixed: false }, touchedLater);
  const ops = buildOperations({ dailyRunsDir: root,
    now: Date.parse('2026-12-23T17:30:00+01:00') });
  assert.equal(ops.runs[0].runId, '2026-12-23-revised');
  assert.equal(ops.runs[0].date, '2026-12-23');
  assert.equal(ops.runs[0].withheld.open, true);
  assert.equal(ops.runs[0].withheld.source,
    'withheld_2026-12-23-revised.json');
  assert.equal(ops.runs.some((run) => run.runId.includes('2026-13-40')),
    false);
  assert.notEqual(ops.runs[0].stages
    .find((stage) => stage.name === 'release_gate').state, 'passed');
});

test('unreadable withheld record in suffixed folder reads open, never green', () => {
  const root = mkdtempSync(join(tmpdir(), 'god-mode-withheld-corrupt-'));
  const fresh = join(root, '2026-12-23-fresh');
  mkdirSync(fresh);
  writeFileSync(join(fresh, 'withheld_2026-12-23.json'), '{broken');
  const ops = buildOperations({ dailyRunsDir: root,
    now: Date.parse('2026-12-23T17:30:00+01:00') });
  assert.equal(ops.runs[0].withheld.open, true);
  assert.deepEqual(ops.runs[0].withheld.causes,
    ['withheld_record_unreadable']);
});
