import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoardRunHistory } from '../board-runs.mjs';
import { createApp } from '../server.mjs';

function writeJson(path, value) {
  writeFileSync(path, JSON.stringify(value));
}

function makeRunsFolder() {
  const root = mkdtempSync(join(tmpdir(), 'goat-admin-board-runs-'));
  const published = join(root, '2026-12-20');
  const withheld = join(root, '2026-12-19');
  mkdirSync(published);
  mkdirSync(withheld);
  writeJson(join(published, 'codes.json'), {
    date: '2026-12-20',
    generated_at_utc: '2026-12-20T05:00:00.000Z',
    slips: [{ code: 'SECRET1' }, { code: null }, { code: 'SECRET2' }],
  });
  writeJson(join(published, 'verdicts.json'), {
    date: '2026-12-20',
    verdicts: [
      { verdict: 'SELECTION', market: 'Private pick one' },
      { verdict: 'SELECTION', market: 'Private pick two' },
      { verdict: 'NO_BET', market: 'Private no bet' },
    ],
  });
  writeJson(join(published, 'checklist.json'), {
    summary: { PASS: 8, FAIL: 0, WARN: 2, PENDING: 0 },
    final_gate: { blocked: false },
  });
  writeJson(join(withheld, 'withheld_2026-12-19.json'), {
    date: '2026-12-19',
    run_id: 'withheld-run-one',
    status: 'open',
    fixed: false,
    failing_checks: ['validator failed', 'snapshot was stale'],
    fix_attempts: [{ at_utc: '2026-12-19T06:00:00.000Z', note: 'Fix agent dispatched.' }],
    timestamp_utc: '2026-12-19T05:30:00.000Z',
  });
  return root;
}

test('board history reads real run summaries without codes or picks', () => {
  const history = loadBoardRunHistory({ dir: makeRunsFolder() });
  assert.equal(history.status, 'loaded');
  assert.equal(history.runs.length, 2);
  assert.deepEqual(history.runs[0], {
    id: 'daily-run-2026-12-20',
    runId: '2026-12-20',
    date: '2026-12-20',
    status: 'published',
    fixtures: 3,
    selections: 2,
    noBets: 1,
    bookedSlips: 2,
    generatedAt: '2026-12-20T05:00:00.000Z',
    checklist: { pass: 8, fail: 0, warn: 2, pending: 0, finalGateBlocked: false },
    source: 'local daily run record',
  });
  assert.equal(history.runs[1].status, 'withheld');
  assert.equal(history.incidents.length, 1);
  assert.equal(history.incidents[0].status, 'open');
  assert.deepEqual(history.incidents[0].cause, ['validator failed', 'snapshot was stale']);
  assert.equal(history.incidents[0].fixAgentStatus, '1 fix attempt recorded');
  const shown = JSON.stringify(history);
  assert.equal(shown.includes('SECRET1'), false);
  assert.equal(shown.includes('Private pick'), false);
});

test('board history stays honest when the folder is missing', () => {
  const history = loadBoardRunHistory({ dir: join(tmpdir(), 'goat-admin-board-runs-missing-folder') });
  assert.equal(history.status, 'not_configured');
  assert.deepEqual(history.runs, []);
  assert.deepEqual(history.incidents, []);
  assert.match(history.note, /honest empty board history/);
});

test('admin overview and board runs routes serve the real history', async () => {
  const password = 'local-admin-placeholder';
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: password, GOAT_DAILY_RUNS_DIR: makeRunsFolder() },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const login = await fetch(`${base}/api/auth/login`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'viewer', password }),
    });
    const loginBody = await login.json();
    assert.equal(login.status, 200);
    const headers = { authorization: `Bearer ${loginBody.token}` };
    const overview = await fetch(`${base}/api/overview`, { headers }).then((res) => res.json());
    assert.equal(overview.counts.boardRuns, 2);
    assert.equal(overview.counts.openIncidents, 1);
    assert.equal(overview.boardHistory.latestRun.date, '2026-12-20');
    assert.equal(overview.boardHistory.latestRun.bookedSlips, 2);
    const boardRuns = await fetch(`${base}/api/board-runs`, { headers }).then((res) => res.json());
    assert.equal(boardRuns.status, 'loaded');
    assert.equal(boardRuns.runs.length, 2);
    assert.equal(boardRuns.incidents[0].cause[0], 'validator failed');
    assert.equal(JSON.stringify(boardRuns).includes('SECRET1'), false);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});


test('board history includes latest suffixed withheld run by calendar date', () => {
  const root = mkdtempSync(join(tmpdir(), 'goat-admin-board-runs-suffix-'));
  const plain = join(root, '2026-12-23');
  const revised = join(root, '2026-12-23-revised');
  mkdirSync(plain); mkdirSync(revised);
  writeJson(join(plain, 'verdicts.json'), { date: '2026-12-23', verdicts: [] });
  writeJson(join(revised, 'withheld_2026-12-23-revised.json'), {
    date: '2026-12-23', status: 'withheld', fixed: false,
    failing_checks: ['slip-build'],
  });
  const history = loadBoardRunHistory({ dir: root });
  assert.equal(history.runs[0].runId, '2026-12-23-revised');
  assert.equal(history.runs[0].date, '2026-12-23');
  assert.equal(history.runs[0].status, 'withheld');
  assert.equal(history.incidents[0].status, 'open');
  assert.deepEqual(history.incidents[0].cause, ['slip-build']);
});
