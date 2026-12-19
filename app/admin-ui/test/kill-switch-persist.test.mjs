// Kill switches persist: admin toggle writes the shared file before
// the audit entry, state survives an admin restart, and a write
// failure refuses 503 without flipping the screen state.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(env) {
  const server = createApp({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_CONFIRMATION_KEY: 'test-only-fake-confirmation-key', ...env } });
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
const engaged = async (base, token, name) => {
  const r = await call(base, '/api/kill-switches', { token });
  assert.equal(r.status, 200);
  return r.body.switches.find((s) => s.name === name)?.engaged;
};

test('toggle persists across admin restart; built surfaces default open', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'kill-admin-'));
  const path = join(dir, 'switches.json');
  const env = { GOAT_KILL_SWITCH_PATH: path };
  const one = await start(env);
  try {
    const token = await steppedUpAdmin(one.base);
    const list = await call(one.base, '/api/kill-switches', { token });
    assert.equal(list.body.switches.length, 9);
    assert.ok(list.body.switches.every((s) => s.engaged === false),
      'screen matches the running app: all nine open by default');
    // Test-change-reason: Q48 toggle needs an issued confirmation token.
    const issued = await call(one.base, '/api/kill-switches/feature%3Apayments/confirm',
      { method: 'POST', token, body: { engaged: true, reason: 'incident drill' } });
    const r = await call(one.base, '/api/kill-switches/feature%3Apayments',
      { method: 'POST', token, body: { engaged: true, reason: 'incident drill', confirmationToken: issued.body.confirmationToken } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    const onDisk = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal(onDisk.switches['feature:payments'].engaged, true);
    assert.equal(onDisk.switches['feature:payments'].reason, 'incident drill');
  } finally { one.server.close(); }
  const two = await start(env);
  try {
    const token = await login(two.base, 'operator');
    assert.equal(await engaged(two.base, token, 'feature:payments'), true);
    assert.equal(await engaged(two.base, token, 'feature:llm-chat'), false);
  } finally { two.server.close(); }
});

test('refused toggles never touch the file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'kill-admin-'));
  const path = join(dir, 'switches.json');
  const { server, base } = await start({ GOAT_KILL_SWITCH_PATH: path });
  try {
    const operator = await login(base, 'operator');
    assert.equal((await call(base, '/api/kill-switches/feature%3Apayments',
      { method: 'POST', token: operator, body: { engaged: true, reason: 'x' } })).status, 403);
    const adminNoStep = await login(base, 'admin');
    assert.equal((await call(base, '/api/kill-switches/feature%3Apayments',
      { method: 'POST', token: adminNoStep, body: { engaged: true, reason: 'x' } })).status, 403);
    const token = await steppedUpAdmin(base);
    assert.equal((await call(base, '/api/kill-switches/feature%3Apayments',
      { method: 'POST', token, body: { engaged: true } })).status, 422);
    assert.equal(existsSync(path), false, 'no refused toggle wrote the file');
    assert.equal(await engaged(base, token, 'feature:payments'), false);
  } finally { server.close(); }
});

test('write failure returns 503 and listed state does not flip', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'kill-admin-'));
  const blocker = join(dir, 'blocker');
  writeFileSync(blocker, 'a file, not a folder');
  const path = join(blocker, 'switches.json');
  const { server, base } = await start({ GOAT_KILL_SWITCH_PATH: path });
  try {
    const token = await steppedUpAdmin(base);
    // Test-change-reason: Q48 redeem runs before the switch write and
    // its used-id store sits beside the switch file, so the same
    // unwritable path now refuses at confirmation, still 503 and
    // still unmoved.
    const issued = await call(base, '/api/kill-switches/feature%3Apayments/confirm',
      { method: 'POST', token, body: { engaged: true, reason: 'incident drill' } });
    const r = await call(base, '/api/kill-switches/feature%3Apayments',
      { method: 'POST', token, body: { engaged: true, reason: 'incident drill', confirmationToken: issued.body?.confirmationToken } });
    assert.equal(r.status, 503, JSON.stringify(r.body));
    assert.ok(['kill_switch_write_failed', 'confirmation_unavailable'].includes(r.body.error));
    assert.equal(await engaged(base, token, 'feature:payments'), false);
  } finally { server.close(); }
});
