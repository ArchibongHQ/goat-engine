// Lane 54 referral residual limits proof, 24 Dec 2026. Synthetic
// local records and signed synthetic provider events only. No live
// email, payment, credential, deployment, booking or delivery.
// Covers the four limits lane 46 named: admin record merge must be
// field level or an explicit conflict refusal, admin lock refusal
// must be a plain client error that fails closed, signed reversal
// events must carry the original currency, and the snapshot store
// seam must prove single writer plus restart behaviour.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHmac } from 'node:crypto';
import {
  existsSync, mkdtempSync, readFileSync, unlinkSync, writeFileSync,
} from 'node:fs';
import { hostname, tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';
import { createPayments } from '../../payments/payments.mjs';
import { createFileStore, createMemoryStore } from '../../payments/store.mjs';
import { createLocalDb, createLocalPayments } from '../local-services.mjs';

const PASSWORD = 'local-admin-placeholder';
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function seedDb(dir, extra = {}) {
  const dbPath = join(dir, 'local-db.json');
  writeFileSync(dbPath, JSON.stringify({
    supportThreads: [{
      id: 'thread-1', reference: 'SUP-TEST1', tag: 'conversion',
      summary: 'Code converted wrong.', status: 'pending',
      userId: 'user-1',
      messages: [{ from: 'user', text: 'Code converted wrong.', at: '2026-12-24T10:00:00.000Z' }],
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
    }],
    codeHubEntries: [{
      id: 'hub-1', code: 'ABC123', bookmaker: 'seeded', status: 'pending',
      legs: 3, totalOdds: 4.2, submitterId: 'user-1', reports: [],
      activeReportCount: 0, moderationHistory: [],
    }],
    challengeEntries: [],
    referrals: [{ userId: 'referrer-1', code: 'REF-1', pendingBy: [] }],
    ...extra,
  }, null, 2));
  return dbPath;
}

// The admin server runs as a child process, as it does beside the
// public app. Its save lock spin must not block this test process,
// or the test could never land the public update mid race.
async function startAdmin(dbPath) {
  const probe = createServer();
  await new Promise((r) => probe.listen(0, '127.0.0.1', r));
  const port = probe.address().port;
  await new Promise((r) => probe.close(r));
  const stateDir = mkdtempSync(join(tmpdir(), 'lane54-admin-state-'));
  const env = { ...process.env, PORT: String(port),
    ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: dbPath,
    GOAT_ADMIN_STATE_DIR: stateDir,
    GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests' };
  delete env.ADMIN_UI_LOCAL_PASSWORD_HASH;
  const serverPath = fileURLToPath(new URL('../../admin-ui/server.mjs', import.meta.url));
  const child = spawn(process.execPath, [serverPath], { env, stdio: 'ignore' });
  const base = `http://127.0.0.1:${port}`;
  const deadline = Date.now() + 15000;
  for (;;) {
    if (child.exitCode !== null) throw new Error(`admin server exited ${child.exitCode}`);
    try {
      const res = await fetch(`${base}/api/health`);
      if (res.status > 0) break;
    } catch { /* not up yet */ }
    if (Date.now() > deadline) throw new Error('admin server did not start');
    await sleep(100);
  }
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = async (role) => {
    const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r.body.token;
  };
  return { call, login, close: () => child.kill() };
}

// Hold the admin save lock with a live foreign owner so the admin
// write waits. While it waits, the test lands a public app update
// in the file, then releases the lock. That is the exact race the
// merge must survive, made deterministic.
function holdSaveLock(dbPath) {
  const child = spawn(process.execPath, ['-e', 'setTimeout(() => {}, 30000)'],
    { stdio: 'ignore' });
  const lockPath = `${dbPath}.save.lock`;
  writeFileSync(lockPath, JSON.stringify({
    pid: child.pid, hostname: hostname(), token: 'test-holder-token',
    createdAt: new Date().toISOString(),
  }));
  return {
    release() {
      try { unlinkSync(lockPath); } catch { /* already gone */ }
      child.kill();
    },
  };
}

const readDb = (dbPath) => JSON.parse(readFileSync(dbPath, 'utf8'));
function mutateDb(dbPath, fn) {
  const data = readDb(dbPath);
  fn(data);
  writeFileSync(dbPath, JSON.stringify(data, null, 2));
}

test('admin merge keeps a public update to another field of the same thread', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-merge-'));
  const dbPath = seedDb(dir);
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    const held = holdSaveLock(dbPath);
    const pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'We fixed the code. Please load it again.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.supportThreads[0].messages.push(
        { from: 'user', text: 'One more game is missing.', at: '2026-12-24T10:05:00.000Z' });
      data.supportThreads[0].updatedAt = '2026-12-24T10:05:00.000Z';
    });
    held.release();
    const r = await pending;
    assert.equal(r.status, 200, JSON.stringify(r.body));
    const thread = readDb(dbPath).supportThreads[0];
    assert.equal(thread.messages.length, 2, 'public message survived the admin write');
    assert.equal(thread.messages[1].text, 'One more game is missing.');
    assert.equal(thread.staffDraft, 'We fixed the code. Please load it again.');
    assert.equal(thread.queueStatus, 'draft_prepared');
    assert.equal(readDb(dbPath).referrals[0].code, 'REF-1');
  } finally { app.close(); }
});

test('admin merge refuses a same-field conflict and overwrites nothing', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-conflict-'));
  const dbPath = seedDb(dir);
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    const held = holdSaveLock(dbPath);
    const pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Admin draft written from the old copy.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.supportThreads[0].staffDraft = 'Draft saved by the newer writer.';
      data.supportThreads[0].queueStatus = 'draft_prepared';
    });
    held.release();
    const r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'support_store_conflict');
    assert.match(String(r.body.message || ''), /changed|reload/i);
    const thread = readDb(dbPath).supportThreads[0];
    assert.equal(thread.staffDraft, 'Draft saved by the newer writer.',
      'the newer writer copy was not overwritten');
  } finally { app.close(); }
});

test('admin moderation merge keeps a public field change and refuses a same-field change', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-moderation-'));
  const dbPath = seedDb(dir);
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    // Public side corrects the leg count while admin approves.
    let held = holdSaveLock(dbPath);
    let pending = app.call('/api/code-hub/moderation/hub-1', {
      method: 'POST', token: operator,
      body: { reason: 'checked the code', decision: 'approve' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => { data.codeHubEntries[0].legs = 4; });
    held.release();
    let r = await pending;
    assert.equal(r.status, 200, JSON.stringify(r.body));
    let entry = readDb(dbPath).codeHubEntries[0];
    assert.equal(entry.legs, 4, 'public field change survived moderation');
    assert.equal(entry.status, 'visible');
    assert.equal(entry.moderation, 'approved');

    // Second entry: an active report already exists. Approving
    // deactivates it, and the public side files another report at
    // the same time. Both sides change the reports field, so the
    // write must refuse instead of deciding over an unseen report.
    mutateDb(dbPath, (data) => {
      data.codeHubEntries.push({
        id: 'hub-2', code: 'XYZ789', bookmaker: 'seeded', status: 'pending',
        legs: 2, totalOdds: 3.1, submitterId: 'user-2',
        reports: [{ reason: 'first report', reportedAt: '2026-12-24T10:04:00.000Z', active: true }],
        activeReportCount: 1, moderationHistory: [],
      });
    });
    held = holdSaveLock(dbPath);
    pending = app.call('/api/code-hub/moderation/hub-2', {
      method: 'POST', token: operator,
      body: { reason: 'checked the code', decision: 'approve' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      const e = data.codeHubEntries.find((x) => x.id === 'hub-2');
      e.reports = [...e.reports,
        { reason: 'second report', reportedAt: '2026-12-24T10:06:00.000Z', active: true }];
      e.activeReportCount = 2;
    });
    held.release();
    r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'support_store_conflict');
    entry = readDb(dbPath).codeHubEntries.find((x) => x.id === 'hub-2');
    assert.equal(entry.status, 'pending', 'refused moderation changed nothing');
    assert.equal(entry.reports.length, 2);
    assert.equal(entry.activeReportCount, 2);
  } finally { app.close(); }
});

test('admin lock refusal is a plain client error and changes nothing', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-lock-'));
  const dbPath = seedDb(dir);
  const before = readFileSync(dbPath, 'utf8');
  const app = await startAdmin(dbPath);
  const held = holdSaveLock(dbPath);
  try {
    const operator = await app.login('operator');
    const r = await app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft that must not land.' },
    });
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'store_locked');
    assert.match(String(r.body.message || ''), /nothing was changed/i);
    assert.equal(readFileSync(dbPath, 'utf8'), before, 'file byte for byte unchanged');
    // Retry after the lock clears succeeds on the same server, so
    // the refusal is a retry signal and not a dead end.
    held.release();
    const retry = await app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft that lands on retry.' },
    });
    assert.equal(retry.status, 200, JSON.stringify(retry.body));
    assert.equal(readDb(dbPath).supportThreads[0].staffDraft, 'Draft that lands on retry.');
  } finally {
    held.release();
    app.close();
  }
});

const signBilling = (raw, secret = 'local-placeholder-secret') =>
  createHmac('sha512', secret).update(raw).digest('hex');

async function paidBilling() {
  const payments = createPayments({ webhookSecret: 'local-placeholder-secret', env: {} });
  const started = await payments.startCheckout(
    { userId: 'buyer-1', tier: 'odogwu', days: 30, provider: 'paystack' });
  assert.equal(started.ok, true, JSON.stringify(started));
  const checkout = started.checkout;
  const raw = JSON.stringify({ id: 'evt-lane54-paid', event: 'charge.success',
    data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  const paid = payments.handleWebhook(raw, signBilling(raw));
  assert.equal(paid.entitlementGranted, true, JSON.stringify(paid));
  return { payments, checkout };
}

test('billing signed reversal without currency is refused and the event id stays usable', async () => {
  const { payments, checkout } = await paidBilling();
  for (const [type, id] of [
    ['refund.processed', 'evt-lane54-refund-nocurrency'],
    ['charge.dispute.create', 'evt-lane54-dispute-nocurrency'],
  ]) {
    const raw = JSON.stringify({ id, event: type,
      data: { reference: checkout.reference, status: 'success',
        amount: checkout.amountMinor } });
    const r = payments.handleWebhook(raw, signBilling(raw));
    assert.equal(r.ok, false, `${type} without currency must refuse: ${JSON.stringify(r)}`);
    assert.equal(r.reason, 'amount_or_currency_mismatch');
    assert.ok(payments.entitlementFor('buyer-1'), 'entitlement untouched by refused reversal');
  }
  // The corrected event with the same id and the original currency
  // still processes, because the refusal did not burn the event id.
  const corrected = JSON.stringify({ id: 'evt-lane54-refund-nocurrency',
    event: 'refund.processed',
    data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  const r = payments.handleWebhook(corrected, signBilling(corrected));
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.action, 'payment.refunded');
  assert.equal(payments.entitlementFor('buyer-1'), null);
});

test('billing signed dispute won without currency is refused, corrected event restores', async () => {
  const { payments, checkout } = await paidBilling();
  const dispute = JSON.stringify({ id: 'evt-lane54-dispute', event: 'charge.dispute.create',
    data: { reference: checkout.reference, amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(payments.handleWebhook(dispute, signBilling(dispute)).action, 'payment.disputed');
  assert.equal(payments.entitlementFor('buyer-1'), null);
  const wonNoCurrency = JSON.stringify({ id: 'evt-lane54-won', event: 'charge.dispute.won',
    data: { reference: checkout.reference, amount: checkout.amountMinor } });
  const refused = payments.handleWebhook(wonNoCurrency, signBilling(wonNoCurrency));
  assert.equal(refused.ok, false, JSON.stringify(refused));
  assert.equal(refused.reason, 'amount_or_currency_mismatch');
  assert.equal(payments.entitlementFor('buyer-1'), null, 'no restore from a currency-free event');
  const won = JSON.stringify({ id: 'evt-lane54-won', event: 'charge.dispute.won',
    data: { reference: checkout.reference, amount: checkout.amountMinor, currency: 'NGN' } });
  const r = payments.handleWebhook(won, signBilling(won));
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.action, 'payment.dispute_won');
  assert.ok(payments.entitlementFor('buyer-1'));
});

test('local signed reversal without currency is refused and the event id stays usable', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-local-'));
  const db = createLocalDb({ path: join(dir, 'local-db.json') });
  const prices = { odogwu: [{ days: 30, naira: 9999 }] };
  const payments = createLocalPayments(
    { db, prices, webhookSecret: 'local-placeholder-secret-2' });
  const started = payments.startCheckout(
    { userId: 'buyer-2', tier: 'odogwu', days: 30, provider: 'paystack' });
  assert.equal(started.ok, true, JSON.stringify(started));
  const checkout = started.checkout;
  const signLocal = (raw) =>
    createHmac('sha512', 'local-placeholder-secret-2').update(raw).digest('hex');
  const paidRaw = JSON.stringify({ id: 'evt-lane54-local-paid', type: 'charge.success',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN' });
  assert.equal(payments.handleWebhook(paidRaw, signLocal(paidRaw)).entitlementGranted, true);
  assert.equal(db.data.entitlements.length, 1);

  const refundNoCurrency = JSON.stringify({ id: 'evt-lane54-local-refund',
    type: 'refund.processed', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor });
  const refused = payments.handleWebhook(refundNoCurrency, signLocal(refundNoCurrency));
  assert.equal(refused.ok, false, JSON.stringify(refused));
  assert.equal(refused.reason, 'amount_or_currency_mismatch');
  assert.equal(db.data.checkouts[0].status, 'paid', 'refused reversal changed nothing');

  const corrected = JSON.stringify({ id: 'evt-lane54-local-refund',
    type: 'refund.processed', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN' });
  const r = payments.handleWebhook(corrected, signLocal(corrected));
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.action, 'payment.refunded');
  db.close?.();
});

test('snapshot store seam: stale writer refused, restart reloads, corrupt fails closed', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-store-'));
  const path = join(dir, 'payments.json');
  // Two store instances on one file stand in for two processes on
  // one snapshot row, which is the shape the Neon adapter keeps:
  // load is a snapshot read, save is one transaction, and the save
  // must refuse when the snapshot moved under the writer.
  const a = createFileStore(path);
  const b = createFileStore(path);
  assert.equal(a.load(), null);
  assert.equal(b.load(), null);
  a.save({ version: 1, marker: 'writer-a' });
  assert.throws(() => b.save({ version: 1, marker: 'stale-writer-b' }),
    /conflict|stale/i, 'stale snapshot save must refuse, never overwrite');
  assert.equal(createFileStore(path).load().marker, 'writer-a',
    'the refused save left the newer state in place');

  // Restart: a fresh instance loads the saved snapshot and can save
  // the next state, and the older instance is now the stale one.
  const restarted = createFileStore(path);
  const snapshot = restarted.load();
  assert.equal(snapshot.marker, 'writer-a');
  restarted.save({ version: 1, marker: 'after-restart' });
  assert.throws(() => a.save({ version: 1, marker: 'stale-writer-a' }),
    /conflict|stale/i);
  assert.equal(createFileStore(path).load().marker, 'after-restart');

  // The lock still serialises a reload, mutate, save cycle, and a
  // held lock fails closed instead of mutating without it.
  const locked = createFileStore(path, { lockTimeoutMs: 150 });
  const inside = locked.lock(() => {
    const state = locked.load();
    locked.save({ ...state, marker: 'inside-lock' });
    return state.marker;
  });
  assert.equal(inside, 'after-restart');
  assert.equal(createFileStore(path).load().marker, 'inside-lock');
  const heldDir = `${path}.lock`;
  const { mkdirSync, rmdirSync } = await import('node:fs');
  mkdirSync(heldDir);
  try {
    assert.throws(() => locked.lock(() => 'must not run'), /lock/i);
  } finally { rmdirSync(heldDir); }
  assert.equal(createFileStore(path).load().marker, 'inside-lock',
    'lock refusal mutated nothing');

  // Corrupt snapshot fails closed on load and on save. It never
  // falls back to empty state and never overwrites the evidence.
  writeFileSync(path, '{not json');
  const corrupt = createFileStore(path);
  assert.throws(() => corrupt.load(), /corrupt/i);
  assert.throws(() => corrupt.save({ version: 1, marker: 'overwrite' }), /corrupt|conflict/i);
  assert.equal(readFileSync(path, 'utf8'), '{not json');

  // The memory store keeps the same contract for synthetic proof.
  const memory = createMemoryStore();
  assert.equal(memory.load(), null);
  memory.save({ version: 1, marker: 'memory-one' });
  const memorySnapshot = memory.load();
  memorySnapshot.marker = 'mutated-copy';
  assert.equal(memory.load().marker, 'memory-one',
    'load returns a copy, so callers cannot mutate saved state');
  assert.ok(existsSync(path));
});

test('payments restart on the snapshot seam keeps entitlement and replay guard', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-restart-'));
  const path = join(dir, 'payments.json');
  const first = createPayments({
    webhookSecret: 'local-placeholder-secret', env: {}, store: createFileStore(path) });
  const started = await first.startCheckout(
    { userId: 'buyer-3', tier: 'odogwu', days: 30, provider: 'paystack' });
  assert.equal(started.ok, true, JSON.stringify(started));
  const checkout = started.checkout;
  const paidRaw = JSON.stringify({ id: 'evt-lane54-restart-paid', event: 'charge.success',
    data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(first.handleWebhook(paidRaw, signBilling(paidRaw)).entitlementGranted, true);
  const expiry = first.entitlementFor('buyer-3').expiresAt;

  // Restart with a brand new payments instance and store instance
  // on the same snapshot file. Entitlement and the seen event
  // replay guard both survive.
  const restarted = createPayments({
    webhookSecret: 'local-placeholder-secret', env: {}, store: createFileStore(path) });
  assert.equal(restarted.entitlementFor('buyer-3').expiresAt, expiry);
  const replay = restarted.handleWebhook(paidRaw, signBilling(paidRaw));
  assert.equal(replay.deduped, true, JSON.stringify(replay));
  assert.equal(restarted.entitlementFor('buyer-3').expiresAt, expiry,
    'replay after restart grants nothing twice');

  // A second live instance on the same file sees the same truth
  // through the lock and reload cycle, and its refund is visible
  // to the first instance on its next read.
  const second = createPayments({
    webhookSecret: 'local-placeholder-secret', env: {}, store: createFileStore(path) });
  const refundRaw = JSON.stringify({ id: 'evt-lane54-restart-refund',
    event: 'refund.processed',
    data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(second.handleWebhook(refundRaw, signBilling(refundRaw)).action,
    'payment.refunded');
  assert.equal(first.entitlementFor('buyer-3'), null,
    'first instance reloads the refund instead of serving stale state');
});

test('verified reversal without currency changes nothing on the local route', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-verified-'));
  const db = createLocalDb({ path: join(dir, 'local-db.json') });
  const prices = { odogwu: [{ days: 30, naira: 9999 }] };
  const payments = createLocalPayments({ db, prices, webhookSecret: 'local-placeholder-secret-2' });
  const checkout = payments.startCheckout(
    { userId: 'buyer-4', tier: 'odogwu', days: 30, provider: 'paystack' }).checkout;
  const noCurrencyGrant = payments.grantVerifiedPaystack(
    { reference: checkout.reference, amountMinor: checkout.amountMinor, status: 'success' });
  assert.equal(noCurrencyGrant.ok, false, JSON.stringify(noCurrencyGrant));
  assert.equal(noCurrencyGrant.reason, 'amount_or_currency_mismatch');
  const granted = payments.grantVerifiedPaystack({ reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', status: 'success' });
  assert.equal(granted.entitlementGranted, true, JSON.stringify(granted));
  for (const status of ['refunded', 'disputed', 'dispute_won']) {
    const r = payments.grantVerifiedPaystack(
      { reference: checkout.reference, amountMinor: checkout.amountMinor, status });
    assert.equal(r.ok, false, `${status} without currency: ${JSON.stringify(r)}`);
    assert.equal(r.reason, 'amount_or_currency_mismatch');
    assert.equal(db.data.checkouts[0].status, 'paid', `${status} changed nothing`);
    assert.equal(db.data.entitlements.length, 1);
  }
  const refunded = payments.grantVerifiedPaystack({ reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', status: 'refunded' });
  assert.equal(refunded.ok, true, JSON.stringify(refunded));
  assert.equal(db.data.checkouts[0].status, 'refunded');
  db.close?.();
});

test('admin write refuses a corrupt neighbouring collection and preserves it', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-corrupt-neighbour-'));
  const dbPath = seedDb(dir);
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    const held = holdSaveLock(dbPath);
    const pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft that must not land.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.codeHubEntries = { other: 'keep-me' };
      data.challengeEntries = 'broken-shape';
    });
    held.release();
    const r = await pending;
    assert.equal(r.status, 503, JSON.stringify(r.body));
    assert.equal(r.body.error, 'support_store_corrupt');
    const after = readDb(dbPath);
    assert.deepEqual(after.codeHubEntries, { other: 'keep-me' });
    assert.equal(after.challengeEntries, 'broken-shape');
    assert.equal(after.supportThreads[0].staffDraft, undefined);
  } finally { app.close(); }
});

test('admin merge refuses duplicate identifiers and ignores other collections', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-duplicate-'));
  const dbPath = seedDb(dir, {
    codeHubEntries: [
      { id: 'hub-dup', code: 'FIRST', bookmaker: 'seeded', status: 'pending',
        legs: 3, totalOdds: 4.2, submitterId: 'user-1', reports: [],
        activeReportCount: 0, moderationHistory: [] },
      { id: 'hub-dup', code: 'SECOND', bookmaker: 'seeded', status: 'pending',
        legs: 5, totalOdds: 6.1, submitterId: 'user-2', reports: [],
        activeReportCount: 0, moderationHistory: [] },
      { id: 'thread-1', code: 'SAMEID', bookmaker: 'seeded', status: 'pending',
        legs: 2, totalOdds: 3.0, submitterId: 'user-3', reports: [],
        activeReportCount: 0, moderationHistory: [] },
    ],
  });
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    let held = holdSaveLock(dbPath);
    let pending = app.call('/api/code-hub/moderation/hub-dup', {
      method: 'POST', token: operator,
      body: { reason: 'checked the code', decision: 'approve' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => { data.codeHubEntries[1].legs = 9; });
    held.release();
    let r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'support_store_conflict');
    let entries = readDb(dbPath).codeHubEntries;
    assert.equal(entries[0].code, 'FIRST', 'first duplicate identity preserved');
    assert.equal(entries[0].status, 'pending');
    assert.equal(entries[1].legs, 9);

    // The same identifier in another collection is not this write.
    // Deleting that code hub entry during a support draft write
    // must not block or enter the support merge.
    held = holdSaveLock(dbPath);
    pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft for the real thread.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.codeHubEntries = data.codeHubEntries.filter((e) => e.id !== 'thread-1');
    });
    held.release();
    r = await pending;
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(readDb(dbPath).supportThreads[0].staffDraft, 'Draft for the real thread.');
    entries = readDb(dbPath).codeHubEntries;
    assert.equal(entries.some((e) => e.id === 'thread-1'), false);
  } finally { app.close(); }
});

test('admin merge refuses identity change and implausible timestamp races', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-identity-'));
  const dbPath = seedDb(dir);
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    // Thread deleted and recreated under the same identifier for a
    // different user during the admin race. The draft must not land
    // on the new identity.
    let held = holdSaveLock(dbPath);
    let pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft for the first user.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => { data.supportThreads[0].userId = 'user-99'; });
    held.release();
    let r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'support_store_conflict');
    assert.equal(readDb(dbPath).supportThreads[0].staffDraft, undefined);
    mutateDb(dbPath, (data) => { data.supportThreads[0].userId = 'user-1'; });

    // A far future updated time cannot win the timestamp merge.
    held = holdSaveLock(dbPath);
    pending = app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft after time race.' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.supportThreads[0].updatedAt = '2999-01-01T00:00:00.000Z';
    });
    held.release();
    r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(readDb(dbPath).supportThreads[0].staffDraft, undefined);
    mutateDb(dbPath, (data) => {
      data.supportThreads[0].updatedAt = '2026-12-24T10:00:00.000Z';
    });

    // Moderation time is a decision fact. A race on it refuses.
    held = holdSaveLock(dbPath);
    pending = app.call('/api/code-hub/moderation/hub-1', {
      method: 'POST', token: operator,
      body: { reason: 'checked the code', decision: 'approve' },
    });
    await sleep(400);
    mutateDb(dbPath, (data) => {
      data.codeHubEntries[0].moderatedAt = '2999-01-01T00:00:00.000Z';
    });
    held.release();
    r = await pending;
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(readDb(dbPath).codeHubEntries[0].status, 'pending');
  } finally { app.close(); }
});

test('admin hard linked store refusal names the extra link plainly', async () => {
  const { linkSync } = await import('node:fs');
  const dir = mkdtempSync(join(tmpdir(), 'lane54-admin-hardlink-'));
  const dbPath = seedDb(dir);
  linkSync(dbPath, join(dir, 'alias.json'));
  const before = readFileSync(dbPath, 'utf8');
  const app = await startAdmin(dbPath);
  try {
    const operator = await app.login('operator');
    const r = await app.call('/api/support/thread-1/draft-prepare', {
      method: 'POST', token: operator,
      body: { reason: 'answer the report', editedDraft: 'Draft that must not land.' },
    });
    assert.equal(r.status, 409, JSON.stringify(r.body));
    assert.equal(r.body.error, 'store_hardlinked');
    assert.match(String(r.body.message || ''), /extra link/i);
    assert.match(String(r.body.message || ''), /nothing was changed/i);
    assert.equal(readFileSync(dbPath, 'utf8'), before);
  } finally { app.close(); }
});

test('snapshot store lock owner token, hard link refusal and clean bad save', async () => {
  const fs = await import('node:fs');
  const dir = mkdtempSync(join(tmpdir(), 'lane54-store-hardening-'));
  const path = join(dir, 'payments.json');
  const store = createFileStore(path);
  assert.equal(store.load(), null);
  store.save({ version: 1, marker: 'one' });

  // A lock directory replaced by another owner during the locked
  // section is not removed by the first owner on exit.
  const lockDir = `${path}.lock`;
  store.lock(() => {
    fs.rmSync(lockDir, { recursive: true, force: true });
    fs.mkdirSync(lockDir);
    fs.writeFileSync(join(lockDir, 'owner.json'),
      JSON.stringify({ token: 'second-owner' }));
  });
  assert.equal(existsSync(lockDir), true, 'second owner lock survives first exit');
  fs.rmSync(lockDir, { recursive: true, force: true });

  // A hard linked snapshot refuses the save instead of breaking
  // the link and leaving two divergent copies.
  const alias = join(dir, 'alias.json');
  fs.linkSync(path, alias);
  const linked = createFileStore(path);
  assert.equal(linked.load().marker, 'one');
  assert.throws(() => linked.save({ version: 1, marker: 'two' }), /hard|link/i);
  assert.equal(JSON.parse(readFileSync(alias, 'utf8')).marker, 'one');
  fs.unlinkSync(alias);

  // A bad state value refuses before any temporary file is made.
  const fresh = createFileStore(join(dir, 'fresh.json'));
  assert.throws(() => fresh.save(undefined), TypeError);
  assert.deepEqual(fs.readdirSync(dir).filter((name) => name.includes('.tmp-')), []);
});

test('digest skip needs both digest functions, deleted snapshot still fails closed', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane54-digest-contract-'));
  const path = join(dir, 'payments.json');
  const inner = createFileStore(path);
  // Adapter exposing exactly the older documented contract:
  // load, save, lock and snapshotDigest, with no seenDigest.
  const adapter = {
    load: () => inner.load(),
    save: (state) => inner.save(state),
    lock: (fn) => inner.lock(fn),
    snapshotDigest: () => inner.snapshotDigest(),
  };
  const payments = createPayments(
    { webhookSecret: 'local-placeholder-secret', env: {}, store: adapter });
  const started = await payments.startCheckout(
    { userId: 'buyer-5', tier: 'odogwu', days: 30, provider: 'paystack' });
  assert.equal(started.ok, true, JSON.stringify(started));
  const checkout = started.checkout;
  const paidRaw = JSON.stringify({ id: 'evt-lane54-digest-paid', event: 'charge.success',
    data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(payments.handleWebhook(paidRaw, signBilling(paidRaw)).entitlementGranted, true);
  assert.ok(payments.entitlementFor('buyer-5'));
  unlinkSync(path);
  assert.throws(() => payments.entitlementFor('buyer-5'), /disappeared/i,
    'a deleted snapshot must fail closed, never serve stale entitlement');
});
