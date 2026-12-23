// CP-18 staff reply join, 17 Dec 2026 WAT. The admin support queue
// and the public app share one local store file (GOAT_LOCAL_DB, the
// supervisor already exports it to both). A user report opened in
// the public app must show in the admin queue under its reference,
// and an owner-approved staff reply must land in that same user
// thread. Placeholder queue items stay queued-not-sent. Localhost
// proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp as createAdmin } from '../server.mjs';
import { createApp as createPublic } from '../../public-app/server.mjs';

const PASSWORD = 'local-admin-placeholder';
const dir = mkdtempSync(join(tmpdir(), 'support-join-'));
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

test('staff reply lands in the user thread under the same reference', async () => {
  const reg = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'join@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  const user = reg.body.token;
  const sent = await pubCall('/api/support/report-problem', { method: 'POST', token: user,
    body: { tag: 'conversion', summary: 'Code converted wrong. Two games missing.' } });
  assert.equal(sent.status, 201, JSON.stringify(sent.body));
  const ref = sent.body.item.reference;
  const threadId = sent.body.item.id;

  const operator = await admLogin('operator');
  const queue = await admCall('/api/support', { token: operator });
  assert.equal(queue.status, 200);
  assert.equal(queue.body.joined, true);
  const item = queue.body.queue.find((q) => q.id === threadId);
  assert.ok(item, 'real thread is in the admin queue');
  assert.equal(item.reference, ref);
  assert.equal(item.status, 'pending');
  assert.equal(item.source, 'user_thread');
  assert.equal(item.messages.length, 1);

  // Operator prepares, cannot approve. Owner approves, then sends.
  const prepared = await admCall(`/api/support/${threadId}/draft-prepare`, {
    method: 'POST', token: operator,
    body: { reason: 'answer the conversion report', editedDraft: 'We found the two missing games and fixed the code. Try loading it again.' } });
  assert.equal(prepared.status, 200, JSON.stringify(prepared.body));
  assert.equal(prepared.body.sent, false);
  const operatorApprove = await admCall(`/api/support/${threadId}/draft-approve`, {
    method: 'POST', token: operator, body: { reason: 'try to self approve' } });
  assert.equal(operatorApprove.status, 403);

  const admin = await admLogin('owner', true);
  const approved = await admCall(`/api/support/${threadId}/draft-approve`, {
    method: 'POST', token: admin, body: { reason: 'owner checked the reply' } });
  assert.equal(approved.status, 200, JSON.stringify(approved.body));
  assert.equal(approved.body.sent, false);

  // Not in the user thread until send.
  let mine = await pubCall('/api/support/threads', { token: user });
  assert.equal(mine.body.threads[0].messages.length, 1);
  assert.equal(mine.body.threads[0].status, 'pending');

  const send = await admCall(`/api/support/${threadId}/send`, {
    method: 'POST', token: admin, body: { reason: 'deliver into the user thread' } });
  assert.equal(send.status, 200, JSON.stringify(send.body));
  assert.equal(send.body.sent, true);
  assert.equal(send.body.delivered, 'in_app_thread');

  mine = await pubCall('/api/support/threads', { token: user });
  const thread = mine.body.threads.find((t) => t.reference === ref);
  assert.equal(thread.status, 'answered');
  assert.equal(thread.messages.length, 2);
  assert.equal(thread.messages[1].from, 'support');
  assert.match(thread.messages[1].text, /two missing games/);

  // A second send has nothing approved to deliver.
  const resend = await admCall(`/api/support/${threadId}/send`, {
    method: 'POST', token: admin, body: { reason: 'send again' } });
  assert.equal(resend.status, 409);

  // User replies again: back to pending in both surfaces, staff
  // message survives the public app save.
  const reply = await pubCall('/api/support/threads/reply', { method: 'POST', token: user,
    body: { reference: ref, message: 'Loaded now, thanks. One odds line still looks off.' } });
  assert.equal(reply.status, 201);
  assert.equal(reply.body.thread.messages.length, 3);
  const queue2 = await admCall('/api/support', { token: operator });
  const item2 = queue2.body.queue.find((q) => q.id === threadId);
  assert.equal(item2.status, 'pending');
  assert.equal(item2.messages.length, 3);
  assert.equal(item2.messages[1].from, 'support');
});

test('placeholder items stay queued-not-sent and unjoined admin says so', async () => {
  const operator = await admLogin('operator');
  const admin = await admLogin('owner', true);
  const seed = await admCall('/api/local-placeholder/queue-item', {
    method: 'POST', token: operator, body: { kind: 'support', reason: 'rehearsal' } });
  const id = seed.body.item.id;
  await admCall(`/api/support/${id}/draft-prepare`, { method: 'POST', token: operator, body: { reason: 'rehearsal' } });
  await admCall(`/api/support/${id}/draft-approve`, { method: 'POST', token: admin, body: { reason: 'rehearsal' } });
  const send = await admCall(`/api/support/${id}/send`, { method: 'POST', token: admin, body: { reason: 'rehearsal' } });
  assert.equal(send.body.sent, false);
  assert.equal(send.body.item.status, 'queued_not_sent');

  const solo = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD } });
  const soloBase = await listen(solo);
  try {
    const soloCall = call(soloBase);
    const login = await soloCall('/api/auth/login', { method: 'POST', body: { username: 'support', password: PASSWORD } });
    const q = await soloCall('/api/support', { token: login.body.token });
    assert.equal(q.body.joined, false);
    assert.match(q.body.rule, /Not joined/);
  } finally { solo.close(); }
});

test('corrupt shared store fails closed, never an empty queue claim', async () => {
  const badPath = join(dir, 'bad-db.json');
  writeFileSync(badPath, '{not json');
  const bad = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: badPath } });
  const badBase = await listen(bad);
  try {
    const badCall = call(badBase);
    const login = await badCall('/api/auth/login', { method: 'POST', body: { username: 'operator', password: PASSWORD } });
    const q = await badCall('/api/support', { token: login.body.token });
    assert.equal(q.status, 503);
    assert.equal(q.body.error, 'support_store_corrupt');
  } finally { bad.close(); }
});

test('account delete removes the thread and the save merge cannot resurrect it', async () => {
  const reg = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'gone@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  const sent = await pubCall('/api/support/report-problem', { method: 'POST', token: reg.body.token,
    body: { tag: 'account', summary: 'Delete my account please.' } });
  assert.equal(sent.status, 201);
  const del = await pubCall('/api/dashboard/account', { method: 'DELETE', token: reg.body.token });
  assert.equal(del.status, 200, JSON.stringify(del.body));
  assert.equal(del.body.deleted, true);
  // A later public save (another user reporting) must not bring it back.
  const reg2 = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'stay@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  await pubCall('/api/support/report-problem', { method: 'POST', token: reg2.body.token,
    body: { tag: 'account', summary: 'Still here.' } });
  const operator = await admLogin('operator');
  const queue = await admCall('/api/support', { token: operator });
  assert.ok(!queue.body.queue.some((q) => q.id === sent.body.item.id),
    'deleted user thread stays out of the admin queue');
});
