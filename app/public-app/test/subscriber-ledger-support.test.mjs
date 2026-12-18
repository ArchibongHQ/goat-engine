// Subscriber slice B, 17 Dec 2026: CP-12 bankroll ledger and
// CP-18 support thread, offline on the localhost app. Localhost
// proof only, stays BUILT. The ledger records what the user says
// they placed and how it settled. It never holds money and never
// invents a result.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const register = async () => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: `ledger${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  return r.body.token;
};

test('bankroll: log, settle, summary maths, idempotent add and settle', async () => {
  const token = await register();
  assert.equal((await call('/api/dashboard/bankroll')).status, 401);
  const add = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: 1000,
      combinedOdds: 2.5, idempotencyKey: 'k1' } });
  assert.equal(add.status, 201, JSON.stringify(add.body));
  assert.equal(add.body.entry.status, 'open');
  assert.equal(add.body.entry.potentialReturnNaira, 2500);
  const replay = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: 1000,
      combinedOdds: 2.5, idempotencyKey: 'k1' } });
  assert.equal(replay.body.entry.id, add.body.entry.id);
  const second = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code: 'TEST-TWO', bookmaker: 'Bet9ja', stakeNaira: 500, combinedOdds: 3 } });
  assert.equal(second.status, 201);
  const won = await call('/api/dashboard/bankroll/settle', { method: 'POST', token,
    body: { id: add.body.entry.id, result: 'won' } });
  assert.equal(won.body.entry.returnedNaira, 2500);
  assert.equal(won.body.entry.profitNaira, 1500);
  const wonAgain = await call('/api/dashboard/bankroll/settle', { method: 'POST', token,
    body: { id: add.body.entry.id, result: 'won' } });
  assert.equal(wonAgain.status, 200);
  const flip = await call('/api/dashboard/bankroll/settle', { method: 'POST', token,
    body: { id: add.body.entry.id, result: 'lost' } });
  assert.equal(flip.status, 422);
  assert.equal(flip.body.reason, 'already_settled');
  await call('/api/dashboard/bankroll/settle', { method: 'POST', token,
    body: { id: second.body.entry.id, result: 'lost' } });
  const list = await call('/api/dashboard/bankroll', { token });
  assert.equal(list.body.entries.length, 2);
  assert.deepEqual(list.body.summary, {
    entries: 2, open: 0, openStakeNaira: 0, settled: 2, won: 1, lost: 1, void: 0,
    stakedNaira: 1500, returnedNaira: 2500, profitNaira: 1000,
    roiPct: 66.67, winRatePct: 50,
  });
  assert.match(list.body.note, /never holds money/);
});

test('bankroll: bad input refused, other user cannot see or settle, void refunds stake', async () => {
  const a = await register();
  const b = await register();
  for (const body of [
    { code: '', bookmaker: 'SportyBet', stakeNaira: 100, combinedOdds: 2 },
    { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: 0, combinedOdds: 2 },
    { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: -5, combinedOdds: 2 },
    { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: 100, combinedOdds: 1 },
    { code: 'TEST-ONE', bookmaker: '', stakeNaira: 100, combinedOdds: 2 },
    { code: 'TEST-ONE', bookmaker: 'SportyBet', stakeNaira: 100, combinedOdds: 2, userId: 'x' },
  ]) {
    const r = await call('/api/dashboard/bankroll', { method: 'POST', token: a, body });
    assert.equal(r.status, 422, JSON.stringify(body));
  }
  const add = await call('/api/dashboard/bankroll', { method: 'POST', token: a,
    body: { code: 'TEST-VOID', bookmaker: 'Betway', stakeNaira: 200, combinedOdds: 4 } });
  assert.equal((await call('/api/dashboard/bankroll', { token: b })).body.entries.length, 0);
  const steal = await call('/api/dashboard/bankroll/settle', { method: 'POST', token: b,
    body: { id: add.body.entry.id, result: 'won' } });
  assert.equal(steal.status, 404);
  const voided = await call('/api/dashboard/bankroll/settle', { method: 'POST', token: a,
    body: { id: add.body.entry.id, result: 'void' } });
  assert.equal(voided.body.entry.returnedNaira, 200);
  assert.equal(voided.body.entry.profitNaira, 0);
  const dash = await call('/api/dashboard', { token: a });
  assert.equal(dash.body.bankroll.summary.entries, 1);
  const exported = await call('/api/dashboard/export', { token: a });
  assert.equal(exported.body.bankrollEntries.length, 1);
  const del = await call('/api/dashboard/bankroll/delete', { method: 'POST', token: a,
    body: { id: add.body.entry.id } });
  assert.equal(del.body.deleted, true);
  assert.equal((await call('/api/dashboard/bankroll', { token: a })).body.entries.length, 0);
});

test('support: report opens a persisted thread with reference, reply and close in thread', async () => {
  const a = await register();
  const b = await register();
  const sent = await call('/api/support/report-problem', { method: 'POST', token: a,
    body: { tag: 'conversion', summary: 'Code converted wrong. Two games missing.' } });
  assert.equal(sent.status, 201, JSON.stringify(sent.body));
  assert.equal(sent.body.item.status, 'pending');
  assert.match(sent.body.item.reference, /^SUP-[A-Z0-9]{6}$/);
  const mine = await call('/api/support/threads', { token: a });
  assert.equal(mine.body.threads.length, 1);
  assert.equal(mine.body.threads[0].messages.length, 1);
  assert.equal(mine.body.threads[0].messages[0].from, 'user');
  assert.equal((await call('/api/support/threads', { token: b })).body.threads.length, 0);
  const ref = sent.body.item.reference;
  const steal = await call('/api/support/threads/reply', { method: 'POST', token: b,
    body: { reference: ref, message: 'not mine' } });
  assert.equal(steal.status, 404);
  const reply = await call('/api/support/threads/reply', { method: 'POST', token: a,
    body: { reference: ref, message: 'The missing games were the two evening ones.' } });
  assert.equal(reply.status, 201);
  assert.equal(reply.body.thread.messages.length, 2);
  assert.equal(reply.body.thread.status, 'pending');
  const close = await call('/api/support/threads/satisfaction', { method: 'POST', token: a,
    body: { reference: ref, satisfied: true } });
  assert.equal(close.body.thread.status, 'closed');
  const late = await call('/api/support/threads/reply', { method: 'POST', token: a,
    body: { reference: ref, message: 'one more thing' } });
  assert.equal(late.status, 201);
  assert.equal(late.body.thread.status, 'pending');
  const exported = await call('/api/dashboard/export', { token: a });
  assert.equal(exported.body.supportThreads.length, 1);
});

test('page carries bankroll and support thread controls', async () => {
  const page = await (await fetch(base + '/')).text();
  for (const s of ['id="bankroll"', 'loadBankroll', 'addBankroll', 'loadSupportThreads']) {
    assert.ok(page.includes(s), s);
  }
});

test('support cap: 11th open thread refused 429, cancellation thread still opens once and is reused (B33)', async () => {
  const token = await register();
  for (let i = 0; i < 10; i += 1) {
    const r = await call('/api/support/report-problem', { method: 'POST', token,
      body: { tag: 'account', summary: `Open issue ${i}` } });
    assert.equal(r.status, 201, JSON.stringify(r.body));
  }
  const over = await call('/api/support/report-problem', { method: 'POST', token,
    body: { tag: 'account', summary: 'One too many' } });
  assert.equal(over.status, 429, JSON.stringify(over.body));
  assert.equal(over.body.ok, false);
  assert.equal(over.body.reason, 'too_many_open_threads');
  assert.equal(over.body.limit, 10);
  assert.equal(over.body.openThreads, 10);
  assert.equal((await call('/api/support/threads', { token })).body.threads.length, 10);
  // The cancellation hard wall is not blocked by the cap, and a
  // repeat tap reuses the one cancellation thread.
  const cancel = await call('/api/billing/cancel', { method: 'POST', token, body: {} });
  assert.equal(cancel.status, 403);
  assert.equal(cancel.body.hardWall, true);
  assert.match(cancel.body.thread.reference, /^SUP-[0-9A-F]{6}$/);
  const again = await call('/api/billing/cancel', { method: 'POST', token, body: {} });
  assert.equal(again.body.thread.reference, cancel.body.thread.reference);
  assert.equal((await call('/api/support/threads', { token })).body.threads.length, 11);
});
