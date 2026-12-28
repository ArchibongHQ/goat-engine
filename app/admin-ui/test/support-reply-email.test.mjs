// Account email support reply sender, lane 4635: the registry
// support_reply template fires only when a staff reply really lands
// in a joined user thread. Placeholder queued-not-sent items, draft
// steps and refusals send nothing. Transport is the injected
// supportReplyEmail seam; wired is not delivered.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start({ threads = [], users = [], seed = {}, seam } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'support-reply-email-'));
  const dbPath = join(dir, 'local-db.json');
  writeFileSync(dbPath, JSON.stringify({ users, supportThreads: threads }));
  const sent = [];
  const server = createApp({
    seed,
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: dbPath,
      GOAT_DAILY_RUNS_DIR: join(dir, 'empty-runs') },
    supportReplyEmail: seam === undefined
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
    { method: 'POST', body: { username: 'owner', password: PASSWORD } });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const step = await call('/api/auth/step-up',
    { method: 'POST', token: login.body.token, body: { password: PASSWORD } });
  assert.equal(step.status, 200);
  return { server, call, token: login.body.token, sent, dbPath,
    close: () => server.close() };
}

const thread = (over = {}) => ({
  id: 'thread-1', reference: 'SUP-20261228-0001', userId: 'user-1',
  summary: 'Code converted wrong', tag: 'conversion', status: 'pending',
  queueStatus: 'draft_approved', staffDraft: 'We fixed the code. Try again.',
  approvedBy: 'local-owner', approvedByRole: 'owner',
  messages: [{ from: 'user', text: 'Code converted wrong', at: '2026-12-28T04:00:00.000Z' }],
  createdAt: '2026-12-28T04:00:00.000Z', updatedAt: '2026-12-28T04:00:00.000Z',
  ...over,
});

test('staff reply in a real thread mails support_reply once', async () => {
  const app = await start({
    threads: [thread()],
    users: [{ id: 'user-1', email: 'reader@example.com' }],
  });
  try {
    const send = await app.call('/api/support/thread-1/send', {
      method: 'POST', token: app.token,
      body: { reason: 'deliver reply', email: 'attacker@example.com' } });
    assert.equal(send.status, 200, JSON.stringify(send.body));
    assert.equal(send.body.sent, true);
    assert.equal(app.sent.length, 1);
    const mail = app.sent[0];
    assert.equal(mail.to, 'reader@example.com');
    assert.match(mail.subject, /reply is waiting/);
    assert.match(mail.text, /SUP-20261228-0001/);
    assert(!mail.text.includes('We fixed the code'),
      'reply text itself never rides the mail');
    assert.equal(mail.idempotencyKey, 'support_reply:SUP-20261228-0001:1');
    const store = JSON.parse(readFileSync(app.dbPath, 'utf8'));
    assert.equal(store.supportThreads[0].messages.length, 2);
    // Second send has nothing approved; no second mail.
    const again = await app.call('/api/support/thread-1/send', {
      method: 'POST', token: app.token, body: { reason: 'send again' } });
    assert.equal(again.status, 409);
    assert.equal(app.sent.length, 1);
  } finally { app.close(); }
});

test('placeholder queued-not-sent sends no mail', async () => {
  const app = await start({
    seed: { supportQueue: [{ id: 'seed-support', title: 'Seeded',
      status: 'draft_approved', draft: 'Seeded draft.',
      approvedBy: 'local-owner', approvedByRole: 'owner' }] },
  });
  try {
    const send = await app.call('/api/support/seed-support/send', {
      method: 'POST', token: app.token, body: { reason: 'deliver reply' } });
    assert.equal(send.status, 200, JSON.stringify(send.body));
    assert.equal(send.body.sent, false);
    assert.equal(app.sent.length, 0);
  } finally { app.close(); }
});

test('no email row and failing seam never block the reply', async () => {
  const noRow = await start({ threads: [thread()], users: [] });
  try {
    const send = await noRow.call('/api/support/thread-1/send', {
      method: 'POST', token: noRow.token, body: { reason: 'deliver reply' } });
    assert.equal(send.status, 200);
    assert.equal(noRow.sent.length, 0);
  } finally { noRow.close(); }

  const failing = await start({
    threads: [thread()],
    users: [{ id: 'user-1', email: 'reader@example.com' }],
    seam: async () => { throw new Error('transport down'); },
  });
  try {
    const send = await failing.call('/api/support/thread-1/send', {
      method: 'POST', token: failing.token, body: { reason: 'deliver reply' } });
    assert.equal(send.status, 200, JSON.stringify(send.body));
    assert.equal(send.body.sent, true);
    assert.match(send.body.note, /email/i);
    const store = JSON.parse(readFileSync(failing.dbPath, 'utf8'));
    assert.equal(store.supportThreads[0].messages.length, 2);
  } finally { failing.close(); }
});

test('one sender renders support_reply in the admin server only', () => {
  const admin = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.equal(admin.match(/renderTemplate\('support_reply'/g)?.length, 1);
  assert.match(admin, /idempotencyKey: `support_reply:/);
  const pub = readFileSync(new URL('../../public-app/server.mjs', import.meta.url), 'utf8');
  assert(!pub.includes("renderTemplate('support_reply'"),
    'user reply route never mails the user about their own message');
});
