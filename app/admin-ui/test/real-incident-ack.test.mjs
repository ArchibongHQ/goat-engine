import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

function makeRunsFolder() {
  const root = mkdtempSync(join(tmpdir(), 'goat-admin-real-incident-'));
  const open = join(root, '2026-12-19');
  const fixed = join(root, '2026-12-18');
  mkdirSync(open);
  mkdirSync(fixed);
  writeFileSync(join(open, 'withheld_2026-12-19.json'), JSON.stringify({
    date: '2026-12-19',
    run_id: 'withheld-run-open',
    status: 'open',
    fixed: false,
    failing_checks: ['validator failed'],
    fix_attempts: [],
    timestamp_utc: '2026-12-19T05:30:00.000Z',
  }));
  writeFileSync(join(fixed, 'withheld_2026-12-18.json'), JSON.stringify({
    date: '2026-12-18',
    run_id: 'withheld-run-fixed',
    status: 'fixed',
    fixed: true,
    failing_checks: ['snapshot was stale'],
    fix_attempts: [{ at_utc: '2026-12-18T06:00:00.000Z', note: 'Fix agent dispatched.' }],
    timestamp_utc: '2026-12-18T05:30:00.000Z',
    fixed_at_utc: '2026-12-18T07:00:00.000Z',
  }));
  return root;
}

async function start(recordsPath, runsDir) {
  const server = createApp({
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      ADMIN_RECORDS_PATH: recordsPath,
      GOAT_DAILY_RUNS_DIR: runsDir,
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

async function call(base, path, { method = 'GET', token, body } = {}) {
  const res = await fetch(base + path, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}

async function operator(base) {
  const login = await call(base, '/api/auth/login', {
    method: 'POST', body: { username: 'operator', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  return login.body.token;
}

test('a real withheld incident can be acknowledged and the acknowledgement survives restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-real-incident-records-'));
  const recordsPath = join(dir, 'records.json');
  const runsDir = makeRunsFolder();
  const first = await start(recordsPath, runsDir);
  try {
    const token = await operator(first.base);
    const before = await call(first.base, '/api/board-runs', { token });
    assert.equal(before.status, 200, JSON.stringify(before.body));
    const openIncident = before.body.incidents.find((x) => x.id === 'withheld-run-open');
    assert.equal(openIncident?.status, 'open');
    assert.equal(openIncident?.placeholder, undefined);

    const acknowledged = await call(
      first.base,
      '/api/board-runs/incidents/withheld-run-open/acknowledge',
      { method: 'POST', token, body: { reason: 'the withheld board is being fixed' } },
    );
    assert.equal(acknowledged.status, 200, JSON.stringify(acknowledged.body));
    assert.equal(acknowledged.body.incident.status, 'acknowledged');
    assert.equal(acknowledged.body.incident.title, 'Withheld board for 2026-12-19');
    assert.ok(acknowledged.body.incident.acknowledgedBy);
    assert.ok(acknowledged.body.incident.acknowledgedAt);

    const again = await call(
      first.base,
      '/api/board-runs/incidents/withheld-run-open/acknowledge',
      { method: 'POST', token, body: { reason: 'acknowledging the same incident twice' } },
    );
    assert.equal(again.status, 409, JSON.stringify(again.body));

    const fixedAck = await call(
      first.base,
      '/api/board-runs/incidents/withheld-run-fixed/acknowledge',
      { method: 'POST', token, body: { reason: 'acknowledging an incident already fixed' } },
    );
    assert.equal(fixedAck.status, 409, JSON.stringify(fixedAck.body));

    const health = await call(first.base, '/health');
    assert.equal(health.body.counts.openIncidents, 0);
  } finally {
    await new Promise((resolve) => first.server.close(resolve));
  }
  const second = await start(recordsPath, runsDir);
  try {
    const token = await operator(second.base);
    const after = await call(second.base, '/api/board-runs', { token });
    const incident = after.body.incidents.find((x) => x.id === 'withheld-run-open');
    assert.equal(incident?.status, 'acknowledged');
    assert.ok(incident?.acknowledgedBy);
    assert.equal(after.body.incidents.filter((x) => x.id === 'withheld-run-open').length, 1);
    const health = await call(second.base, '/health');
    assert.equal(health.body.counts.openIncidents, 0);
  } finally {
    await new Promise((resolve) => second.server.close(resolve));
  }
});
