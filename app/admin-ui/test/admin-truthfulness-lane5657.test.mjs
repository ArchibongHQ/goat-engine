// Lane 5657 admin truthfulness: delivery partial send, run directory
// default and missing reason, stale failed stage, corrupt JSON marker,
// and the JSON plus Origin guard on mutating admin posts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  mkdtempSync, mkdirSync, readFileSync, truncateSync, writeFileSync,
  utimesSync,
} from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildOperations, buildRunRecord } from '../god-mode.mjs';
import { defaultDailyRunsDir, loadBoardRunHistory } from '../board-runs.mjs';
import { createApp } from '../server.mjs';

const NOW = Date.parse('2026-12-28T15:00:00+01:00');
const stageOf = (run, name) => run.stages.find((s) => s.name === name);
const deliveryRun = (entries) => buildRunRecord({
  runDir: null, date: '2026-12-28', now: NOW,
  injected: { deliveryLedger: { entries, notices: [] } },
});

test('F7 partial delivery never reads passed and names the missing channel', () => {
  const partial = deliveryRun({
    a: { run_date: '2026-12-28', channel_kind: 'dashboard', status: 'SENT' },
    b: { run_date: '2026-12-28', channel_kind: 'email', status: 'INTENDED' },
  });
  const delivery = stageOf(partial, 'delivery');
  assert.equal(delivery.state, 'failed');
  assert.deepEqual(delivery.detail.missingChannels, ['email']);
  assert.match(delivery.nextAction, /email/);

  const complete = deliveryRun({
    a: { run_date: '2026-12-28', channel_kind: 'dashboard', status: 'SENT' },
    b: { run_date: '2026-12-28', channel_kind: 'email', status: 'SENT' },
  });
  assert.equal(stageOf(complete, 'delivery').state, 'passed');
  assert.deepEqual(stageOf(complete, 'delivery').detail.missingChannels, []);

  const replaced = deliveryRun({
    a: { run_date: '2026-12-28', channel_kind: 'dashboard', status: 'SENT' },
    b: { run_date: '2026-12-28', channel_kind: 'email', status: 'SUPERSEDED' },
  });
  assert.equal(stageOf(replaced, 'delivery').state, 'passed');

  const noLedger = buildRunRecord({ runDir: null, date: '2026-12-28', now: NOW });
  assert.equal(stageOf(noLedger, 'delivery').state, 'unknown');
});

test('F8 default run directory matches the pipeline and missing dir is named', () => {
  assert.equal(defaultDailyRunsDir({}),
    join(homedir(), 'workspace', 'daily-runs'));
  assert.equal(defaultDailyRunsDir({ GOAT_DAILY_RUNS_DIR: '/tmp/runs-x' }),
    '/tmp/runs-x');
  assert.equal(defaultDailyRunsDir({ GOAT_BOARD_DIR: '/tmp/runs-y/2026-12-28' }),
    '/tmp/runs-y');

  const missing = join(tmpdir(), 'lane5657-no-such-runs-dir');
  const history = loadBoardRunHistory({ dir: missing });
  assert.equal(history.reason, 'runs_dir_missing');
  assert.equal(history.runsDir, undefined);
  assert.match(history.note, /runs_dir_missing/);
  assert.equal(history.note.includes(missing), false);

  const ops = buildOperations({ dailyRunsDir: missing, now: NOW });
  assert.equal(ops.runsDir.state, 'runs_dir_missing');
  assert.equal(ops.runsDir.path, missing);
  assert.deepEqual(ops.runs, []);
});

test('N3 old failed stage reads stale with its original state and age', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5657-stale-'));
  const runDir = join(root, '2026-12-25');
  mkdirSync(runDir);
  const manifestPath = join(runDir, 'coverage_manifest.json');
  writeFileSync(manifestPath, JSON.stringify({
    fixtures_total: 10, dead_sources: ['dead-feed'], stale_sources: [],
    sources: [],
  }));
  const old = new Date(NOW - 3 * 24 * 3600000);
  utimesSync(manifestPath, old, old);
  const run = buildRunRecord({ runDir, date: '2026-12-25', now: NOW });
  const identity = stageOf(run, 'identity_matching');
  assert.equal(identity.state, 'stale');
  assert.equal(identity.detail.originalState, 'failed');
  assert.ok(identity.detail.evidenceAgeMinutes > 26 * 60);
  assert.equal(identity.lastSuccessAtWAT, null);

  const freshDir = join(root, '2026-12-28');
  mkdirSync(freshDir);
  writeFileSync(join(freshDir, 'coverage_manifest.json'), JSON.stringify({
    fixtures_total: 10, dead_sources: ['dead-feed'], stale_sources: [],
    sources: [],
  }));
  const freshRun = buildRunRecord({ runDir: freshDir, date: '2026-12-28', now: NOW });
  assert.equal(stageOf(freshRun, 'identity_matching').state, 'failed');
});

test('N3 corrupt run JSON reads unreadable by name, never missing or passed', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5657-corrupt-'));
  const runDir = join(root, '2026-12-28');
  mkdirSync(runDir);
  writeFileSync(join(runDir, 'verdicts.json'), '{not json');
  const run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  const acquisition = stageOf(run, 'acquisition');
  assert.equal(acquisition.state, 'failed');
  assert.equal(acquisition.detail.unreadable, 'verdicts.json');

  const ledgerPath = join(root, 'delivery_ledger.json');
  writeFileSync(ledgerPath, '{also not json');
  const ops = buildOperations({
    dailyRunsDir: root, now: NOW, deliveryLedgerPath: ledgerPath,
  });
  const delivery = stageOf(ops.runs[0], 'delivery');
  assert.equal(delivery.state, 'failed');
  assert.equal(delivery.detail.unreadable, 'delivery_ledger.json');
});

async function withServer(env, fn) {
  const server = createApp({ env });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try { return await fn(`http://127.0.0.1:${server.address().port}`); }
  finally { server.close(); }
}

test('N7 mutating posts require JSON and a same origin Origin header', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane5657-origin-'));
  await withServer({ GOAT_ADMIN_STATE_DIR: dir }, async (base) => {
    const plainSetup = await fetch(`${base}/api/auth/setup`, {
      method: 'POST', headers: { 'content-type': 'text/plain' },
      body: 'password=x',
    });
    assert.equal(plainSetup.status, 415);
    assert.equal((await plainSetup.json()).error, 'json_content_type_required');

    const plainLogin = await fetch(`${base}/api/auth/login`, {
      method: 'POST', headers: { 'content-type': 'text/plain' },
      body: 'username=owner',
    });
    assert.equal(plainLogin.status, 415);

    const crossOrigin = await fetch(`${base}/api/auth/setup`, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        origin: 'https://hostile.example',
      },
      body: JSON.stringify({ password: 'test-only-passphrase-1',
        confirm: 'test-only-passphrase-1' }),
    });
    assert.equal(crossOrigin.status, 403);
    assert.equal((await crossOrigin.json()).error, 'origin_refused');

    const sameOrigin = await fetch(`${base}/api/auth/setup`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', origin: base },
      body: JSON.stringify({ password: 'test-only-passphrase-1',
        confirm: 'test-only-passphrase-1' }),
    });
    assert.equal(sameOrigin.status, 201);

    const jsonLogin = await fetch(`${base}/api/auth/login`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', origin: base },
      body: JSON.stringify({ username: 'owner',
        password: 'test-only-passphrase-1' }),
    });
    assert.equal(jsonLogin.status, 200);
  });
});

// Lane 5759 fix shapes from fresh review lane 5747 and security
// review lane 5748. Each test below fails on head 02ebd9ab.
test('corrupt primary beside valid fallback still names unreadable', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5759-fallback-'));
  const runDir = join(root, '2026-12-28');
  mkdirSync(runDir);
  writeFileSync(join(runDir, 'coverage.json'), '{broken');
  writeFileSync(join(runDir, 'coverage_v2.json'), JSON.stringify({
    listed_fixtures: 3, odds_present_share: 1,
  }));
  writeFileSync(join(runDir, 'verdicts.json'), JSON.stringify({
    verdicts: [{ verdict: 'SELECTION' }],
  }));
  writeFileSync(join(runDir, 'coverage_manifest.json'), '{broken');
  writeFileSync(join(runDir, 'producer_health.json'), JSON.stringify({
    fixtures_total: 3, dead_sources: [], sources: [],
  }));
  writeFileSync(join(runDir, 'enrichment_summary.json'), '{broken');
  writeFileSync(join(runDir, 'restored_endpoint_coverage.json'),
    JSON.stringify({ consumption_ledger: [] }));
  writeFileSync(join(runDir, 'slips.json'), '{broken');
  writeFileSync(join(runDir, 'codes.json'), JSON.stringify({
    slips: [{ name: 'Core', legs: [{}], code: 'ABC123' }],
  }));
  writeFileSync(join(runDir, 'release_gate.json'), '{broken');
  writeFileSync(join(runDir, 'checklist.json'), JSON.stringify({
    summary: { PASS: 1, FAIL: 0 },
  }));
  const run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  const acquisition = stageOf(run, 'acquisition');
  assert.equal(acquisition.detail.unreadable, 'coverage.json');
  assert.equal(acquisition.state, 'failed');
  const identity = stageOf(run, 'identity_matching');
  assert.equal(identity.detail.unreadable, 'coverage_manifest.json');
  assert.equal(identity.state, 'failed');
  const enrichment = stageOf(run, 'enrichment');
  assert.equal(enrichment.detail.unreadable, 'enrichment_summary.json');
  assert.equal(enrichment.state, 'failed');
  const slips = stageOf(run, 'slips');
  assert.equal(slips.detail.unreadable, 'slips.json');
  assert.equal(slips.state, 'failed');
  const release = stageOf(run, 'release_gate');
  assert.equal(release.detail.unreadable, 'release_gate.json');
  assert.equal(release.state, 'failed');
});

test('corrupt evidence shapes read unreadable, never missing', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5759-shapes-'));
  const runDir = join(root, '2026-12-28');
  mkdirSync(runDir);
  writeFileSync(join(runDir, 'verdicts.json'), 'null');
  let run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  assert.equal(stageOf(run, 'acquisition').state, 'failed');
  assert.equal(stageOf(run, 'acquisition').detail.unreadable, 'verdicts.json');

  mkdirSync(join(runDir, 'coverage.json'));
  run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  assert.equal(stageOf(run, 'acquisition').detail.unreadable, 'verdicts.json');
  assert.ok(stageOf(run, 'acquisition').detail.unreadableFiles
    .includes('coverage.json'));

  const ledgerPath = join(root, 'delivery_ledger.json');
  writeFileSync(ledgerPath, '[]');
  const ops = buildOperations({
    dailyRunsDir: root, now: NOW, deliveryLedgerPath: ledgerPath,
  });
  assert.equal(stageOf(ops.runs[0], 'delivery').state, 'failed');
  assert.equal(stageOf(ops.runs[0], 'delivery').detail.unreadable,
    'delivery_ledger.json');

  const bigDir = join(root, '2026-12-27');
  mkdirSync(bigDir);
  const bigPath = join(bigDir, 'verdicts.json');
  writeFileSync(bigPath, '{}');
  truncateSync(bigPath, 32 * 1024 * 1024 + 1);
  run = buildRunRecord({ runDir: bigDir, date: '2026-12-27', now: NOW });
  assert.equal(stageOf(run, 'acquisition').state, 'failed');
  assert.equal(stageOf(run, 'acquisition').detail.unreadable, 'verdicts.json');
});

test('future evidence beyond clock skew never reads fresh passed', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5759-future-'));
  const runDir = join(root, '2026-12-28');
  mkdirSync(runDir);
  const path = join(runDir, 'verdicts.json');
  writeFileSync(path, JSON.stringify({
    verdicts: [{ verdict: 'SELECTION', confidence: 50 }],
  }));
  const future = new Date(NOW + 7 * 24 * 3600000);
  utimesSync(path, future, future);
  let run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  const acquisition = stageOf(run, 'acquisition');
  assert.equal(acquisition.state, 'stale');
  assert.equal(acquisition.detail.originalState, 'passed');
  assert.equal(acquisition.detail.futureEvidence, true);
  assert.equal(acquisition.lastSuccessAtWAT, null);

  const skew = new Date(NOW + 4 * 60000);
  utimesSync(path, skew, skew);
  run = buildRunRecord({ runDir, date: '2026-12-28', now: NOW });
  assert.equal(stageOf(run, 'acquisition').state, 'passed');
});

test('hostile channel kinds cannot pollute or echo without bound', () => {
  const proto = deliveryRun({
    a: { run_date: '2026-12-28', channel_kind: '__proto__', status: 'INTENDED' },
    b: { run_date: '2026-12-28', channel_kind: 'constructor', status: 'INTENDED' },
    c: { run_date: '2026-12-28', channel_kind: 'dashboard', status: 'SENT' },
  });
  const delivery = stageOf(proto, 'delivery');
  assert.equal({}.attempts, undefined);
  assert.equal(delivery.state, 'failed');
  assert.ok(delivery.detail.missingChannels.includes('__proto__'));
  assert.ok(delivery.detail.missingChannels.includes('constructor'));
  assert.equal(Object.hasOwn(delivery.detail.channels, '__proto__'), true);

  const huge = deliveryRun({
    a: { run_date: '2026-12-28', channel_kind: 'x'.repeat(5000), status: 'INTENDED' },
  });
  const hugeDelivery = stageOf(huge, 'delivery');
  assert.ok(hugeDelivery.detail.missingChannels[0].length <= 80);
  assert.ok(hugeDelivery.nextAction.length <= 400);

  const manyEntries = {};
  for (let i = 0; i < 30; i += 1) {
    manyEntries[`k${i}`] = {
      run_date: '2026-12-28', channel_kind: `channel-${i}`, status: 'INTENDED',
    };
  }
  const many = stageOf(deliveryRun(manyEntries), 'delivery');
  assert.ok(many.detail.missingChannels.length <= 20);
  assert.equal(many.detail.missingChannelCount, 30);
  assert.ok(many.nextAction.length <= 400);
});

test('run directory state is truthful and path stays bounded', () => {
  const root = mkdtempSync(join(tmpdir(), 'lane5759-runsdir-'));
  const present = buildOperations({ dailyRunsDir: root, now: NOW });
  assert.equal(present.runsDir.state, 'present');
  assert.equal(present.runsDir.path, undefined);

  const filePath = join(root, 'not-a-directory');
  writeFileSync(filePath, 'x');
  const fileOps = buildOperations({ dailyRunsDir: filePath, now: NOW });
  assert.equal(fileOps.runsDir.state, 'runs_dir_unreadable');
  assert.equal(fileOps.runsDir.path, filePath);
  assert.deepEqual(fileOps.runs, []);
  const fileHistory = loadBoardRunHistory({ dir: filePath });
  assert.equal(fileHistory.status, 'unreadable');
  assert.equal(fileHistory.reason, 'runs_dir_unreadable');
  assert.equal(fileHistory.note.includes(filePath), false);

  const hugeMissing = join(root, `missing-${'y'.repeat(5000)}`);
  const history = loadBoardRunHistory({ dir: hugeMissing });
  assert.equal(history.reason, 'runs_dir_missing');
  assert.equal(history.runsDir, undefined);
  assert.ok(history.note.length <= 400);
  assert.equal(history.note.includes(hugeMissing), false);
  const missingOps = buildOperations({ dailyRunsDir: hugeMissing, now: NOW });
  assert.equal(missingOps.runsDir.state, 'runs_dir_missing');
  assert.ok(missingOps.runsDir.path.length <= 512);
});

test('origin compares full scheme and host from trusted config', async () => {
  const post = (base, headers) => fetch(`${base}/api/auth/setup`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...headers },
    body: JSON.stringify({
      password: 'test-only-passphrase-1', confirm: 'test-only-passphrase-1',
    }),
  });
  const dir1 = mkdtempSync(join(tmpdir(), 'lane5759-origin1-'));
  await withServer({ GOAT_ADMIN_STATE_DIR: dir1 }, async (base) => {
    assert.equal((await post(base,
      { origin: base.replace('http://', 'https://') })).status, 403);
    assert.equal((await post(base, { origin: `${base}/path` })).status, 403);
    assert.equal((await post(base,
      { origin: base.replace('http://', 'http://user@') })).status, 403);
    assert.equal((await post(base, { origin: `${base}?x=1` })).status, 403);
    assert.equal((await post(base, {
      origin: base.replace('http://', 'https://'),
      'x-forwarded-proto': 'https',
    })).status, 403);
    assert.equal((await post(base, { origin: base })).status, 201);
  });
  const dir2 = mkdtempSync(join(tmpdir(), 'lane5759-origin2-'));
  await withServer({
    GOAT_ADMIN_STATE_DIR: dir2, ADMIN_UI_SCHEME: 'https',
  }, async (base) => {
    assert.equal((await post(base, { origin: base })).status, 403);
    assert.equal((await post(base,
      { origin: base.replace('http://', 'https://') })).status, 201);
  });
  const dir3 = mkdtempSync(join(tmpdir(), 'lane5759-origin3-'));
  await withServer({
    GOAT_ADMIN_STATE_DIR: dir3, ADMIN_UI_TRUST_PROXY: '1',
  }, async (base) => {
    assert.equal((await post(base, {
      origin: base.replace('http://', 'https://'),
      'x-forwarded-proto': 'https',
    })).status, 201);
  });
  const dir4 = mkdtempSync(join(tmpdir(), 'lane5759-origin4-'));
  await withServer({
    GOAT_ADMIN_STATE_DIR: dir4, ADMIN_UI_ORIGIN: 'https://admin.example',
  }, async (base) => {
    assert.equal((await post(base,
      { origin: 'https://admin.example/path' })).status, 403);
    assert.equal((await post(base,
      { origin: 'https://admin.example' })).status, 201);
  });
  const restart = readFileSync(
    new URL('../scripts/restart-local-admin.mjs', import.meta.url), 'utf8');
  assert.match(restart,
    /auth\/logout`[\s\S]{0,240}content-type': 'application\/json'/);
});
