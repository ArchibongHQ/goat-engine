import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();

async function start(controlsPath) {
  const server = createApp({
    now: () => new Date(NOW),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      ADMIN_CONTROLS_PATH: controlsPath,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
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

async function steppedUpAdmin(base) {
  const login = await call(base, '/api/auth/login', {
    method: 'POST', body: { username: 'admin', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call(base, '/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return login.body.token;
}

test('admin controls survive restart through the durable controls file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-controls-'));
  const controlsPath = join(dir, 'controls.json');
  const first = await start(controlsPath);
  try {
    const token = await steppedUpAdmin(first.base);
    const kill = await call(first.base, '/api/kill-switches/feature%3Apayments', {
      method: 'POST', token,
      body: { engaged: false, reason: 'proving the saved kill switch survives restart' },
    });
    assert.equal(kill.status, 200, JSON.stringify(kill.body));
    const flag = await call(first.base, '/api/feature-flags/conversion', {
      method: 'POST', token,
      body: {
        enabled: true, owner: 'beta-operator', cohort: 'beta', rolloutPercent: 25,
        expiresAt: relative(42 * DAY),
        reason: 'proving the saved feature flag survives restart',
      },
    });
    assert.equal(flag.status, 200, JSON.stringify(flag.body));
    const costs = await call(first.base, '/api/costs/feed', {
      method: 'POST', token,
      body: {
        lines: [{ vendor: 'Gemini', spent: 4, cap: 10, currency: 'USD', period: '2026-12', source: 'local-test', asOf: '2026-12-20' }],
        reason: 'proving the saved cost feed survives restart',
      },
    });
    assert.equal(costs.status, 200, JSON.stringify(costs.body));
    const abuse = await call(first.base, '/api/abuse-rules/scrapers', {
      method: 'POST', token,
      body: { threshold: 42, reason: 'proving the saved abuse rule survives restart' },
    });
    assert.equal(abuse.status, 200, JSON.stringify(abuse.body));
    const harm = await call(first.base, '/api/harm/controls', {
      method: 'POST', token,
      body: { coolingOffHours: 48, reason: 'proving the saved harm controls survive restart' },
    });
    assert.equal(harm.status, 200, JSON.stringify(harm.body));
    const saved = JSON.parse(readFileSync(controlsPath, 'utf8'));
    assert.equal(saved.version, 1);
    assert.equal(saved.killSwitches['feature:payments'], false);
  } finally {
    first.server.close();
  }

  const second = await start(controlsPath);
  try {
    const health = await call(second.base, '/health');
    assert.equal(health.body.controlsStore, 'durable');
    const token = await steppedUpAdmin(second.base);
    const switches = await call(second.base, '/api/kill-switches', { token });
    assert.equal(switches.body.controlsStore, 'durable');
    assert.equal(
      switches.body.switches.find((item) => item.name === 'feature:payments').engaged,
      false,
    );
    const flags = await call(second.base, '/api/feature-flags', { token });
    const conversion = flags.body.flags.find((item) => item.name === 'conversion');
    assert.equal(conversion.enabled, true);
    assert.equal(conversion.owner, 'beta-operator');
    assert.equal(conversion.rolloutPercent, 25);
    const costs = await call(second.base, '/api/costs', { token });
    assert.equal(costs.body.rows.find((row) => row.vendor === 'Gemini').spent, 4);
    const abuse = await call(second.base, '/api/abuse-rules', { token });
    assert.equal(abuse.body.rules.find((rule) => rule.id === 'scrapers').threshold, 42);
    const harm = await call(second.base, '/api/harm', { token });
    assert.equal(harm.body.controls.coolingOffHours, 48);
  } finally {
    second.server.close();
  }
});

test('a corrupt controls file blocks changes instead of resetting safety settings', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-controls-corrupt-'));
  const controlsPath = join(dir, 'controls.json');
  writeFileSync(controlsPath, '{"version":1,"killSwitches":{"feature:payments":"yes"}}');
  const app = await start(controlsPath);
  try {
    const health = await call(app.base, '/health');
    assert.equal(health.body.controlsStore, 'corrupt');
    const token = await steppedUpAdmin(app.base);
    const before = await call(app.base, '/api/kill-switches', { token });
    assert.equal(before.body.controlsStore, 'corrupt');
    const was = before.body.switches.find((item) => item.name === 'feature:payments').engaged;
    const blocked = await call(app.base, '/api/kill-switches/feature%3Apayments', {
      method: 'POST', token,
      body: { engaged: !was, reason: 'this change must be refused while the file is corrupt' },
    });
    assert.equal(blocked.status, 503);
    assert.equal(blocked.body.error, 'controls_store_unavailable');
    const after = await call(app.base, '/api/kill-switches', { token });
    assert.equal(
      after.body.switches.find((item) => item.name === 'feature:payments').engaged,
      was,
    );
  } finally {
    app.server.close();
  }
});
