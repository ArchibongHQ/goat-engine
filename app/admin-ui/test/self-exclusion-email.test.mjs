// Account email self exclusion sender, lane 4647: the registry
// self_exclusion_confirmed template fires only when a self-exclusion
// really persists in the admin harm route. Denials, invalid dates and
// unknown users send nothing. Transport is the injected
// selfExclusionEmail seam; wired is not delivered.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start({ users = [], seam } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'self-exclusion-email-'));
  const sent = [];
  const server = createApp({
    seed: { users },
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: join(dir, 'empty-runs') },
    selfExclusionEmail: seam === undefined
      ? async (mail) => { sent.push(mail); return { queued: true }; }
      : seam,
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const r = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  const login = await call('/api/auth/login',
    { method: 'POST', body: { username: 'operator', password: PASSWORD } });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  return { server, call, token: login.body.token, sent,
    close: () => server.close() };
}

const future = () => new Date(Date.now() + 30 * 864e5).toISOString();

test('setting a self-exclusion mails self_exclusion_confirmed once', async () => {
  const app = await start({
    users: [{ id: 'user-1', email: 'reader@example.com', tier: 'jjc', status: 'active', role: 'viewer' }],
  });
  try {
    const endsAt = future();
    const made = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'user-1', endsAt, reason: 'user asked',
        email: 'attacker@example.com' } });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(app.sent.length, 1);
    const mail = app.sent[0];
    assert.equal(mail.to, 'reader@example.com');
    assert.match(mail.subject, /self-exclusion is set/);
    assert.match(mail.text, new RegExp(endsAt.slice(0, 10)));
    assert.match(mail.text, /cannot be lifted early/);
    assert.match(mail.idempotencyKey,
      /^self_exclusion_confirmed:user-1:\d{4}-\d{2}-\d{2}$/);
    // Second exclusion is denied; no second mail.
    const again = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'user-1', endsAt: future(), reason: 'again' } });
    assert.equal(again.status, 409);
    assert.equal(app.sent.length, 1);
  } finally { app.close(); }
});

test('invalid date and unknown user send nothing', async () => {
  const app = await start({
    users: [{ id: 'user-1', email: 'reader@example.com', tier: 'jjc', status: 'active', role: 'viewer' }],
  });
  try {
    const bad = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'user-1', endsAt: '2020-01-01T00:00:00.000Z', reason: 'past' } });
    assert.equal(bad.status, 422);
    const ghost = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'nobody', endsAt: future(), reason: 'ghost' } });
    assert.equal(ghost.status, 404);
    assert.equal(app.sent.length, 0);
  } finally { app.close(); }
});

test('no email on the row and absent seam send nothing, exclusion stands', async () => {
  const noMail = await start({
    users: [{ id: 'user-2', tier: 'jjc', status: 'active', role: 'viewer' }],
  });
  try {
    const made = await noMail.call('/api/harm/self-exclusions', {
      method: 'POST', token: noMail.token,
      body: { userId: 'user-2', endsAt: future(), reason: 'user asked' } });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(noMail.sent.length, 0);
  } finally { noMail.close(); }
  const gated = await start({
    users: [{ id: 'user-3', email: 'reader@example.com', tier: 'jjc', status: 'active', role: 'viewer' }],
    seam: null,
  });
  try {
    const made = await gated.call('/api/harm/self-exclusions', {
      method: 'POST', token: gated.token,
      body: { userId: 'user-3', endsAt: future(), reason: 'user asked' } });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(gated.sent.length, 0);
  } finally { gated.close(); }
});

test('seam failure never blocks the exclusion', async () => {
  const app = await start({
    users: [{ id: 'user-4', email: 'reader@example.com', tier: 'jjc', status: 'active', role: 'viewer' }],
    seam: async () => { throw new Error('transport down'); },
  });
  try {
    const made = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'user-4', endsAt: future(), reason: 'user asked' } });
    assert.equal(made.status, 201, JSON.stringify(made.body));
    assert.equal(made.body.exclusion.status, 'active');
  } finally { app.close(); }
});
