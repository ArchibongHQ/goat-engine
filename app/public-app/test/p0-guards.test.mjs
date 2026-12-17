import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let server, base, token, userId;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const r = await fetch(base + '/api/auth/register', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'guard@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }) });
  const b = await r.json(); token = b.token; userId = b.user.id;
});
after(() => server.close());
const post = async (path, body, auth) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(auth ? { authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('P0 write routes reject unauthenticated identity from body', async () => {
  for (const [path, body] of [
    ['/api/challenge/submit', { userId, tier: 'jjc', legs: [] }],
    ['/api/code-hub', { submitterId: userId, bookmaker: 'SportyBet', category: '3-odds', code: 'X1' }],
    ['/api/code-hub/report', { id: 'x', reporterId: userId }],
    ['/api/rewards/earn', { userId, action: 'daily_checkin', idempotencyKey: 'g1' }],
  ]) assert.equal((await post(path, body, false)).status, 401, path);
});

test('P0 spoofed body identity rejects, session identity wins', async () => {
  const spoof = await post('/api/rewards/earn', { userId: 'someone-else', action: 'daily_checkin', idempotencyKey: 'g2' }, true);
  assert.equal(spoof.status, 403);
  const ok = await post('/api/rewards/earn', { action: 'daily_checkin', idempotencyKey: 'g3' }, true);
  assert.equal(ok.status, 201);
});

test('P0 production env fails closed at startup', () => {
  assert.throws(() => createApp({ env: { NODE_ENV: 'production' } }), /env_fail_closed/);
});
