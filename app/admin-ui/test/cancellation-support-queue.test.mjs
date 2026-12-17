// Cancellation records in the support queue, 17 Dec 2026 WAT.
// Cancellation stays support-chat only (Decision 48): the request
// opens a real referenced thread the admin queue can answer, it
// never cancels the pass itself. Bare records written before this
// slice (no reference, no message) join the queue too and gain a
// thread shape on the first staff action. Localhost proof only,
// strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp as createAdmin } from '../server.mjs';
import { createApp as createPublic } from '../../public-app/server.mjs';

const PASSWORD = 'local-admin-placeholder';
const dir = mkdtempSync(join(tmpdir(), 'cancel-queue-'));
const dbPath = join(dir, 'local-db.json');

let pub, adm, pubBase, admBase;
const listen = async (s) => {
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${s.address().port}`;
};
before(async () => {
  pub = createPublic({ env: {}, dbPath });
  pubBase = await listen(pub);
  adm = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: dbPath } });
  admBase = await listen(adm);
});
after(() => { pub.close(); adm.close(); });

const call = (base) => async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch((typeof base === 'function' ? base() : base) + path, {
    method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
const pubCall = call(() => pubBase);
const admCall = call(() => admBase);
const admLogin = async (role, stepUp = false) => {
  const r = await admCall('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  if (stepUp) {
    const s = await admCall('/api/auth/step-up', { method: 'POST', token: r.body.token, body: { password: PASSWORD } });
    assert.equal(s.status, 200);
  }
  return r.body.token;
};
const staffSend = async (id, text) => {
  const operator = await admLogin('operator');
  const prepared = await admCall(`/api/support/${id}/draft-prepare`, {
    method: 'POST', token: operator,
    body: { reason: 'answer the cancellation request', editedDraft: text } });
  assert.equal(prepared.status, 200, JSON.stringify(prepared.body));
  const admin = await admLogin('admin', true);
  const approved = await admCall(`/api/support/${id}/draft-approve`, {
    method: 'POST', token: admin, body: { reason: 'owner checked the reply' } });
  assert.equal(approved.status, 200, JSON.stringify(approved.body));
  const send = await admCall(`/api/support/${id}/send`, {
    method: 'POST', token: admin, body: { reason: 'deliver into the user thread' } });
  assert.equal(send.status, 200, JSON.stringify(send.body));
  assert.equal(send.body.sent, true);
  return send.body;
};

test('cancel request opens a referenced thread the queue can answer', async () => {
  const reg = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'cancel@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  const user = reg.body.token;

  const r = await pubCall('/api/billing/cancel', { method: 'POST', token: user, body: {} });
  assert.equal(r.status, 403);
  assert.equal(r.body.hardWall, true);
  assert.equal(r.body.entitlementChanged, false);
  assert.match(r.body.thread.reference, /^SUP-[0-9A-F]{6}$/);
  assert.equal(r.body.thread.kind, 'cancellation');
  assert.equal(r.body.thread.status, 'pending');
  assert.equal(r.body.thread.messages.length, 1);
  assert.match(r.body.thread.messages[0].text, /cancel/i);

  // A repeat tap reuses the open request instead of flooding the queue.
  const again = await pubCall('/api/billing/cancel', { method: 'POST', token: user, body: {} });
  assert.equal(again.body.thread.id, r.body.thread.id);
  assert.equal(again.body.thread.reference, r.body.thread.reference);

  const operator = await admLogin('operator');
  const queue = await admCall('/api/support', { token: operator });
  const items = queue.body.queue.filter((q) => q.id === r.body.thread.id);
  assert.equal(items.length, 1, 'one queue item for the cancellation');
  assert.equal(items[0].kind, 'cancellation');
  assert.equal(items[0].status, 'pending');
  assert.equal(items[0].reference, r.body.thread.reference);

  await staffSend(r.body.thread.id,
    'Your cancellation is confirmed here. Your pass runs to the end of the days you paid for. No refund is due.');
  const mine = await pubCall('/api/support/threads', { token: user });
  const thread = mine.body.threads.find((t) => t.reference === r.body.thread.reference);
  assert.ok(thread, 'user sees the cancellation thread');
  assert.equal(thread.status, 'answered');
  assert.equal(thread.messages.length, 2);
  assert.equal(thread.messages[1].from, 'support');
  assert.match(thread.messages[1].text, /cancellation is confirmed/);
});

test('legacy bare cancellation record joins the queue and gains a thread', async () => {
  const legacyPath = join(dir, 'legacy-db.json');
  writeFileSync(legacyPath, JSON.stringify({ supportThreads: [
    { id: 'cancel-legacy1', userId: 'legacy-user', kind: 'cancellation',
      status: 'pending_support', createdAt: 1766000000000 },
    { id: 'bare-other', userId: 'someone', status: 'pending' },
  ] }));
  const legacyAdm = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: legacyPath } });
  const base = await listen(legacyAdm);
  try {
    const legacyCall = call(base);
    const login = await legacyCall('/api/auth/login', { method: 'POST',
      body: { username: 'operator', password: PASSWORD } });
    const queue = await legacyCall('/api/support', { token: login.body.token });
    const item = queue.body.queue.find((q) => q.id === 'cancel-legacy1');
    assert.ok(item, 'legacy cancellation is in the queue');
    assert.equal(item.kind, 'cancellation');
    assert.equal(item.status, 'pending');
    assert.match(item.title, /[Cc]ancellation/);
    assert.ok(!queue.body.queue.some((q) => q.id === 'bare-other'),
      'unreferenced non-cancellation records stay out');

    const operator = login.body.token;
    const prepared = await legacyCall('/api/support/cancel-legacy1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the legacy cancellation', editedDraft: 'Your cancellation is confirmed here.' } });
    assert.equal(prepared.status, 200, JSON.stringify(prepared.body));
    const adminLogin = await legacyCall('/api/auth/login', { method: 'POST',
      body: { username: 'admin', password: PASSWORD } });
    await legacyCall('/api/auth/step-up', { method: 'POST',
      token: adminLogin.body.token, body: { password: PASSWORD } });
    const admin = adminLogin.body.token;
    const approved = await legacyCall('/api/support/cancel-legacy1/draft-approve', {
      method: 'POST', token: admin, body: { reason: 'owner checked the reply' } });
    assert.equal(approved.status, 200, JSON.stringify(approved.body));
    const send = await legacyCall('/api/support/cancel-legacy1/send', {
      method: 'POST', token: admin, body: { reason: 'deliver into the user thread' } });
    assert.equal(send.status, 200, JSON.stringify(send.body));
    assert.equal(send.body.sent, true);

    const stored = JSON.parse(readFileSync(legacyPath, 'utf8'))
      .supportThreads.find((t) => t.id === 'cancel-legacy1');
    assert.match(stored.reference, /^SUP-[0-9A-F]{6}$/);
    assert.equal(stored.status, 'answered');
    assert.equal(stored.messages.length, 2);
    assert.equal(stored.messages[1].from, 'support');
  } finally { legacyAdm.close(); }
});
