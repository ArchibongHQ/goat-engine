// Lane 5657 admin truthfulness: delivery partial send, run directory
// default and missing reason, stale failed stage, corrupt JSON marker,
// and the JSON plus Origin guard on mutating admin posts.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, utimesSync } from 'node:fs';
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
  assert.equal(history.runsDir, missing);
  assert.match(history.note, /runs_dir_missing/);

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
