// PROD-027 and PROD-028 injected failure proof for the God Mode
// home record. Every scenario is fake and named fake: records are
// written to a temporary folder by this harness, read back through
// the real buildHomeRecord module, and checked with the freshness
// detector. Nothing here touches a live board, a deployed surface,
// booking, or any subscriber. Deployed proof stays blocked on a
// deployed surface, which this lane does not create.
import { mkdtempSync, mkdirSync, writeFileSync, utimesSync, rmSync }
  from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildHomeRecord } from '../admin-ui/home-record.mjs';
import { detectFreshnessProblems } from './freshness-detector.mjs';

const NOW = Date.parse('2026-12-23T12:00:00+01:00'); // Nigerian time.
const FAKE_CODE = 'FAKECODE-WAVE1B-0001';
const FAKE_EMAIL = 'fake-subscriber@example.invalid';

function fakeRunDir({ verdictsAgeHours = 0, withheld = false } = {}) {
  const root = mkdtempSync(join(tmpdir(), 'fake-wave1b-runs-'));
  const runDir = join(root, '2026-12-23');
  mkdirSync(runDir);
  const verdictsPath = join(runDir, 'verdicts.json');
  writeFileSync(verdictsPath, JSON.stringify({ verdicts: [
    { eventId: 'fake-fixture-1', verdict: 'SELECTION', home: 'Northgate',
      away: 'Southport', league: 'Test League',
      kickoff_wat: '2026-12-23 18:00', ownerEmail: FAKE_EMAIL },
    { eventId: 'fake-fixture-2', verdict: 'NO_BET', home: 'Eastvale',
      away: 'Westfield', no_bet_reason: 'Reason recorded in the test record.' },
  ] }));
  writeFileSync(join(runDir, 'slips.json'), JSON.stringify({ slips: [
    { name: '3 odds', legs: [{ eventId: 'fake-fixture-1' }] },
    { name: 'Steady 5', legs: [], empty_reason: 'Empty reason recorded in the test record.' },
  ] }));
  writeFileSync(join(runDir, 'codes.json'), JSON.stringify({
    slips: [{ name: '3 odds', code: FAKE_CODE, achieved_odds: 3.1 }],
    drops: [],
  }));
  if (withheld) {
    writeFileSync(join(runDir, 'withheld_2026-12-23.json'),
      JSON.stringify({ status: 'withheld', fixed: false,
        failing_checks: [{ id: 'fake_gate_check' }] }));
  }
  if (verdictsAgeHours > 0) {
    const old = new Date(NOW - verdictsAgeHours * 3600000);
    utimesSync(verdictsPath, old, old);
  }
  return root;
}

const deliveryPassed = { runs: [{ stages: [
  { name: 'delivery', state: 'passed',
    lastSuccessAtWAT: '2026-12-23 06:00 WAT', durationMs: 1000,
    source: 'delivery ledger',
    freshness: { state: 'fresh', ageMinutes: 5 },
    detail: { receipts: 1 } },
] }], wall: { openIncidents: 0 },
  internal: { paymentsOps: { state: 'unknown' } } };

export function runGodModeProof() {
  const scenarios = [];
  const roots = [];
  const scenario = (name, record, extra = {}) => {
    const detection = detectFreshnessProblems(record);
    const text = JSON.stringify(record);
    scenarios.push({ name, fake: true,
      headlineState: record.headline?.state ?? null,
      verdict: detection.verdict, findings: detection.findings,
      leaksFakeCode: text.includes(FAKE_CODE),
      leaksFakeEmail: text.includes(FAKE_EMAIL), ...extra });
    return record;
  };
  try {
    // Injected failure 1: no record at all. Must read unknown.
    scenario('fake_missing_record',
      buildHomeRecord({ dailyRunsDir: join(tmpdir(), 'fake-no-such-dir-wave1b'),
        now: NOW, role: 'owner' }));
    // Injected failure 2: withheld board. Must read failed.
    let root = fakeRunDir({ withheld: true }); roots.push(root);
    scenario('fake_withheld_board',
      buildHomeRecord({ dailyRunsDir: root, now: NOW, role: 'owner' }));
    // Injected failure 3: a pipeline stage failed. Must read failed.
    root = fakeRunDir(); roots.push(root);
    scenario('fake_failed_stage', buildHomeRecord({
      dailyRunsDir: root, now: NOW, role: 'owner',
      operations: { runs: [{ stages: [
        { name: 'booking', state: 'failed', source: 'stage record',
          freshness: { state: 'fresh', ageMinutes: 2 },
          nextAction: 'Next step recorded in the test record.' },
      ] }] },
    }));
    // Injected failure 4: verdicts three days old, delivery passed.
    // The detector must name any healthy wording resting on the
    // stale record. A finding here is a product defect for the
    // owning lane, reported plainly, never hidden by this harness.
    root = fakeRunDir({ verdictsAgeHours: 72 }); roots.push(root);
    scenario('fake_stale_verdicts_delivery_passed', buildHomeRecord({
      dailyRunsDir: root, now: NOW, role: 'owner',
      operations: deliveryPassed,
    }));
    // Injected failure 5: placeholder wording dressed as passed.
    scenario('fake_placeholder_panel', { panel: {
      state: 'passed', source: 'mock feed',
      freshness: { state: 'fresh', ageMinutes: 1 } } });
    // Access shape on the money panel: anonymous, non-owner, owner.
    root = fakeRunDir(); roots.push(root);
    const moneyByRole = {};
    for (const [label, role, permissions] of [
      ['anonymous', null, []], ['viewer', 'viewer', []],
      ['payments_grant', 'viewer', ['payments:view']],
      ['owner', 'owner', []],
    ]) {
      const record = buildHomeRecord({ dailyRunsDir: root, now: NOW,
        role, permissions, operations: deliveryPassed });
      moneyByRole[label] = { state: record.money.state,
        paymentsShown: record.money.payments !== null };
    }
    const byName = Object.fromEntries(scenarios.map((s) => [s.name, s]));
    const checks = {
      missingReadsUnknownNotGreen:
        byName.fake_missing_record.headlineState === 'unknown'
        && byName.fake_missing_record.verdict === 'not_green',
      withheldReadsFailed:
        byName.fake_withheld_board.headlineState === 'failed',
      failedStageReadsFailed:
        byName.fake_failed_stage.headlineState === 'failed',
      staleEvidenceNeverGreen:
        byName.fake_stale_verdicts_delivery_passed.verdict === 'not_green'
        && byName.fake_stale_verdicts_delivery_passed.findings.length > 0,
      placeholderCaught:
        byName.fake_placeholder_panel.findings
          .some((f) => f.problem === 'placeholder_reads_healthy'),
      noCodeOrIdentityLeak: scenarios.every(
        (s) => !s.leaksFakeCode && !s.leaksFakeEmail),
      moneyHiddenFromAnonymousAndViewer:
        !moneyByRole.anonymous.paymentsShown
        && !moneyByRole.viewer.paymentsShown,
      moneyShownToGrantAndOwner:
        moneyByRole.payments_grant.paymentsShown
        && moneyByRole.owner.paymentsShown,
    };
    return { fake: true, scenarios, moneyByRole, checks,
      harnessOk: Object.values(checks).every(Boolean),
      // Product findings the owning lane must fix. Named, not hidden.
      productFindings: scenarios.flatMap((s) => s.findings
        .filter((f) => s.name !== 'fake_placeholder_panel')
        .map((f) => ({ scenario: s.name, ...f }))),
      deployedProof: 'blocked: no deployed surface in this lane' };
  } finally {
    for (const root of roots) rmSync(root, { recursive: true, force: true });
  }
}
