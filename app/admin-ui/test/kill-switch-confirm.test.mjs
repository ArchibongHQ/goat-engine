// Q48 confirmation integrity caller: the kill-switch toggle needs a
// single-use token bound to switch, desired state, reason and actor.
// Replay, payload swap, actor swap and expiry each refuse and the
// switch does not move. No key injected means fail closed.
// Fake key in tests only; the real key is injected at runtime.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const FAKE_KEY = 'test-only-fake-confirmation-key';
const NAME = 'feature%3Apayments';

async function start(env = {}, now) {
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, ...env },
    ...(now ? { now } : {}),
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
const engaged = async (base, token) => {
  const r = await call(base, '/api/kill-switches', { token });
  assert.equal(r.status, 200);
  return r.body.switches.find((s) => s.name === 'feature:payments').engaged;
};
const issue = (base, token, body = { engaged: true, reason: 'incident drill' }) =>
  call(base, `/api/kill-switches/${NAME}/confirm`, { method: 'POST', token, body });
const toggle = (base, token, body) =>
  call(base, `/api/kill-switches/${NAME}`, { method: 'POST', token, body });

test('no key injected: issue and toggle fail closed, switch unmoved', async () => {
  const { server, base } = await start();
  try {
    const token = await steppedUpAdmin(base);
    const i = await issue(base, token);
    assert.equal(i.status, 503, JSON.stringify(i.body));
    assert.equal(i.body.error, 'confirmation_not_configured');
    const t = await toggle(base, token,
      { engaged: true, reason: 'incident drill', confirmationToken: 'x.y' });
    assert.equal(t.status, 503, JSON.stringify(t.body));
    assert.equal(t.body.error, 'confirmation_not_configured');
    assert.equal(await engaged(base, token), false);
  } finally { server.close(); }
});

test('correct token moves the switch once; replay and missing token refuse', async () => {
  const { server, base } = await start({ GOAT_CONFIRMATION_KEY: FAKE_KEY });
  try {
    const token = await steppedUpAdmin(base);
    const noToken = await toggle(base, token, { engaged: true, reason: 'incident drill' });
    assert.equal(noToken.status, 403, JSON.stringify(noToken.body));
    assert.equal(noToken.body.error, 'confirmation_refused');
    assert.equal(await engaged(base, token), false);

    const i = await issue(base, token);
    assert.equal(i.status, 200, JSON.stringify(i.body));
    assert.ok(i.body.confirmationToken);
    const body = { engaged: true, reason: 'incident drill',
      confirmationToken: i.body.confirmationToken };
    const t = await toggle(base, token, body);
    assert.equal(t.status, 200, JSON.stringify(t.body));
    assert.equal(await engaged(base, token), true);

    const replay = await toggle(base, token, body);
    assert.equal(replay.status, 403, JSON.stringify(replay.body));
    assert.equal(replay.body.error, 'confirmation_refused');
    assert.equal(replay.body.reason, 'already-used');
    assert.equal(await engaged(base, token), true, 'replay did not move it again');
  } finally { server.close(); }
});

test('payload swap and actor swap refuse; switch unmoved; token survives actor refusal', async () => {
  const { server, base } = await start({ GOAT_CONFIRMATION_KEY: FAKE_KEY });
  try {
    const token = await steppedUpAdmin(base);
    const i = await issue(base, token, { engaged: true, reason: 'incident drill' });
    assert.equal(i.status, 200, JSON.stringify(i.body));
    const confirmationToken = i.body.confirmationToken;

    const swapped = await toggle(base, token,
      { engaged: false, reason: 'incident drill', confirmationToken });
    assert.equal(swapped.status, 403, JSON.stringify(swapped.body));
    assert.equal(swapped.body.reason, 'payload-mismatch');
    assert.equal(await engaged(base, token), false);

    const operator = await login(base, 'operator');
    const actorSwap = await toggle(base, operator,
      { engaged: true, reason: 'incident drill', confirmationToken });
    assert.equal(actorSwap.status, 403, JSON.stringify(actorSwap.body));
    assert.equal(await engaged(base, token), false);

    const t = await toggle(base, token,
      { engaged: true, reason: 'incident drill', confirmationToken });
    assert.equal(t.status, 200, JSON.stringify(t.body));
    assert.equal(await engaged(base, token), true);
  } finally { server.close(); }
});

test('expired token refuses and the switch does not move', async () => {
  let clock = new Date('2026-12-19T12:00:00Z').getTime();
  const { server, base } = await start(
    { GOAT_CONFIRMATION_KEY: FAKE_KEY, GOAT_CONFIRMATION_TTL_MS: '60000' },
    () => new Date(clock));
  try {
    const token = await steppedUpAdmin(base);
    const i = await issue(base, token);
    assert.equal(i.status, 200, JSON.stringify(i.body));
    clock += 61_000;
    const t = await toggle(base, token, { engaged: true, reason: 'incident drill',
      confirmationToken: i.body.confirmationToken });
    assert.equal(t.status, 403, JSON.stringify(t.body));
    assert.equal(t.body.reason, 'expired');
    assert.equal(await engaged(base, token), false);
  } finally { server.close(); }
});
