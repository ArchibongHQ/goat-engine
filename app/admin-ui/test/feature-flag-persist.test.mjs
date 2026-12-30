// Feature flags persist: admin toggle writes the shared file before
// the audit entry, state survives an admin restart, turning on needs
// a real owner and a future expiry, turning off always works, and a
// write failure refuses 503 without flipping the screen state.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(env, seed) {
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, ...env },
    ...(seed ? { seed } : {}),
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}
const call = async (base, path, { method = 'GET', token, body } = {}) => {
  const res = await fetch(base + path, {
    method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
};
async function login(base, role) {
  const r = await call(base, '/api/auth/login',
    { method: 'POST', body: { username: role, password: PASSWORD } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
}
async function steppedUpAdmin(base) {
  const token = await login(base, 'admin');
  const r = await call(base, '/api/auth/step-up',
    { method: 'POST', token, body: { password: PASSWORD } });
  assert.equal(r.status, 200);
  return token;
}
const flagOf = async (base, token, name) => {
  const r = await call(base, '/api/feature-flags', { token });
  assert.equal(r.status, 200);
  return { flag: r.body.flags.find((f) => f.name === name), alerts: r.body.alerts };
};

test('toggle persists across admin restart; built flags default on', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'flag-admin-'));
  const path = join(dir, 'flags.json');
  const env = { GOAT_FEATURE_FLAGS_PATH: path };
  const one = await start(env);
  try {
    const token = await steppedUpAdmin(one.base);
    const list = await call(one.base, '/api/feature-flags', { token });
    assert.equal(list.body.flags.length, 9);
    const byName = Object.fromEntries(list.body.flags.map((f) => [f.name, f]));
    for (const name of ['conversion', 'llm-chat', 'challenge', 'code-hub', 'loyalty', 'payments']) {
      assert.equal(byName[name].enabled, true, `${name} built and live`);
      assert.equal(byName[name].cohort, 'all', name);
      assert.equal(byName[name].rolloutPercent, 100, name);
    }
    for (const name of ['telegram-parity', 'corners-shadow', 'feeling-lucky']) {
      assert.equal(byName[name].enabled, false, name);
    }
    const r = await call(one.base, '/api/feature-flags/payments',
      { method: 'POST', token, body: { enabled: false, reason: 'rollback drill' } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    const onDisk = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal(onDisk.version, 1);
    assert.equal(onDisk.flags.payments.enabled, false);
  } finally { one.server.close(); }
  const two = await start(env);
  try {
    const token = await login(two.base, 'operator');
    assert.equal((await flagOf(two.base, token, 'payments')).flag.enabled, false);
    assert.equal((await flagOf(two.base, token, 'conversion')).flag.enabled, true);
  } finally { two.server.close(); }
});

test('turning on needs real owner and future expiry; turning off always works', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'flag-admin-'));
  const path = join(dir, 'flags.json');
  const { server, base } = await start({ GOAT_FEATURE_FLAGS_PATH: path });
  try {
    const token = await steppedUpAdmin(base);
    // Default owner is unassigned-local, so turning on is refused.
    const noOwner = await call(base, '/api/feature-flags/corners-shadow',
      { method: 'POST', token, body: { enabled: true, reason: 'try on' } });
    assert.equal(noOwner.status, 422, JSON.stringify(noOwner.body));
    const past = await call(base, '/api/feature-flags/corners-shadow',
      { method: 'POST', token, body: { enabled: true, owner: 'ops-owner',
        expiresAt: '2020-01-01T00:00:00.000Z', reason: 'try on' } });
    assert.equal(past.status, 409, JSON.stringify(past.body));
    assert.equal(past.body.error, 'flag_expired');
    assert.equal(existsSync(path), false, 'refused toggles never write');
    const on = await call(base, '/api/feature-flags/corners-shadow',
      { method: 'POST', token, body: { enabled: true, owner: 'ops-owner',
        expiresAt: '2027-06-01T00:00:00.000Z', cohort: 'dark', rolloutPercent: 0,
        reason: 'owned now' } });
    assert.equal(on.status, 200, JSON.stringify(on.body));
    const off = await call(base, '/api/feature-flags/corners-shadow',
      { method: 'POST', token, body: { enabled: false, owner: 'unassigned-local',
        expiresAt: '2020-01-01T00:00:00.000Z', reason: 'rollback never waits' } });
    assert.equal(off.status, 200, JSON.stringify(off.body));
  } finally { server.close(); }
});

test('write failure returns 503 and listed state does not flip', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'flag-admin-'));
  const blocker = join(dir, 'blocker');
  writeFileSync(blocker, 'a file, not a folder');
  const path = join(blocker, 'flags.json');
  const { server, base } = await start({ GOAT_FEATURE_FLAGS_PATH: path });
  try {
    const token = await steppedUpAdmin(base);
    const r = await call(base, '/api/feature-flags/payments',
      { method: 'POST', token, body: { enabled: false, reason: 'rollback drill' } });
    assert.equal(r.status, 503, JSON.stringify(r.body));
    assert.equal(r.body.error, 'feature_flag_write_failed');
    assert.equal((await flagOf(base, token, 'payments')).flag.enabled, true);
  } finally { server.close(); }
});

test('expired, expiring soon, owner unassigned and store corrupt alerts show', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'flag-admin-'));
  const path = join(dir, 'flags.json');
  const soon = new Date(Date.now() + 3 * 24 * 3600e3).toISOString();
  const { server, base } = await start({ GOAT_FEATURE_FLAGS_PATH: path }, {
    featureFlags: [
      { name: 'conversion', enabled: false, owner: 'ops-owner', expiresAt: '2020-01-01T00:00:00.000Z', cohort: 'dark', rolloutPercent: 0 },
      { name: 'challenge', enabled: false, owner: 'ops-owner', expiresAt: soon, cohort: 'dark', rolloutPercent: 0 },
    ],
  });
  try {
    const token = await login(base, 'operator');
    const { alerts } = await flagOf(base, token, 'conversion');
    assert.ok(alerts.some((a) => a.flag === 'conversion' && a.kind === 'expired'));
    assert.ok(alerts.some((a) => a.flag === 'challenge' && a.kind === 'expiring_soon'));
    assert.ok(alerts.some((a) => a.kind === 'owner_unassigned'));
    writeFileSync(path, '{not json');
    const after = await flagOf(base, token, 'conversion');
    assert.ok(after.alerts.some((a) => a.kind === 'store_corrupt'),
      JSON.stringify(after.alerts));
  } finally { server.close(); }
});
