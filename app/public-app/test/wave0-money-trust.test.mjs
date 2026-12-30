// Wave 0 W0-04 money, trial, referral and identity safety.
// Error-injected abuse cases: forged Challenge tier, caller-supplied
// Telegram identifier, trial preview extra value, webhook replay with
// a fresh event id, referral farming velocity, delete and rejoin,
// excluded Clerk-shaped deletion, recovery intake, cancellation and
// credit desk structure. Localhost proof only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { writeFeatureFlag } from '../../support/src/feature-flags.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-wave0-'));
// Lane759 neighbour repair, same shape as lane742: the 3 odds
// slip carries generation and leg tuples so board-feed can bind
// the B8 claim identity. Without them the coded day reads
// identity unbound and the reveal correctly refuses.
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-24',
  generation_id: 'gen-2026-12-24-fixture',
  codes: { '3 odds': 'TEST03' },
  slips: [{ category: 'three_odds', display_name: '3 odds', code: 'TEST03',
    combined_odds: 3.1,
    legs: [
      { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
      { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' },
      { eventId: 'sr:match:3', market: 'Home Win', specifier: '', outcome: 'Home' },
    ] }],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-24', verdicts: [] }));

// Test-change-reason: trial rebound to Peter four steps. The trial
// starts on 23 December and the first coded board is dated the next
// day, 24 December, as the governing next-day rule requires.
let server, base;
let clockMs = Date.parse('2026-12-23T10:00:00+01:00');
before(async () => {
  // Lane759: pin the app clock to the signup day before the fixture
  // board date so the date guard sees a next-day coded board.
  // Telegram parity defaults dark; SEC-014 exercises the parity
  // surface, so it turns the flag on the way admin would.
  const flagPath = join(dir, 'flags.json');
  writeFeatureFlag(flagPath, 'telegram-parity', { enabled: true,
    owner: 'ops-owner', expiresAt: '2027-06-01T00:00:00.000Z',
    cohort: 'all', rolloutPercent: 100 });
  server = createApp({ env: { GOAT_FEATURE_FLAGS_PATH: flagPath },
    boardDir: dir,
    now: () => new Date(clockMs) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body, headers = {} } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const register = async (email) => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: email || `w0-${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  return r.body;
};
// Sessions expire after 12 hours and idle time, so a next-day read
// signs in again the way a real subscriber does the next morning.
const signIn = async (email) => {
  const r = await call('/api/auth/login', { method: 'POST',
    body: { email, password: 'password123' } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
};
const leg = (id) => ({ eventId: id, selection: 'Home win', odds: 6,
  kickoffAt: new Date(Date.now() + 48 * 3600e3).toISOString() });

test('SEC-013: Challenge tier comes from server entitlement, never the body', async () => {
  const unpaid = await register();
  const forged = await call('/api/challenge/submit', { method: 'POST', token: unpaid.token,
    body: { tier: 'odogwu', legs: [leg('w0-forge-1')] } });
  assert.equal(forged.status, 201, JSON.stringify(forged.body));
  assert.equal(forged.body.entry.tier, 'free-trial');
  assert.equal(forged.body.entry.practice, true);

  const paid = await register();
  const co = await call('/api/payments/checkout', { method: 'POST', token: paid.token,
    body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: co.body.checkout.reference } });
  const downgradeClaim = await call('/api/challenge/submit', { method: 'POST', token: paid.token,
    body: { tier: 'odogwu', legs: [leg('w0-forge-2')] } });
  assert.equal(downgradeClaim.body.entry.tier, 'jjc');
  assert.equal(downgradeClaim.body.entry.practice, false);
});

test('SEC-014: legacy Telegram redeem refuses a caller-supplied identifier', async () => {
  const attacker = await register();
  const issue = await call('/api/auth/telegram/link-token',
    { method: 'POST', token: attacker.token, body: {} });
  assert.equal(issue.status, 410);
  const redeem = await call('/api/auth/telegram/redeem', { method: 'POST',
    body: { token: 'anything', telegramId: '777001' } });
  assert.equal(redeem.status, 410);
  assert.equal(redeem.body.error, 'telegram_link_flow_moved');
  const parity = await call('/api/telegram/parity?telegramId=777001',
    { headers: { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' } });
  assert.equal(parity.status, 404, 'victim identifier must not be bound');

  // The bot code flow still binds, once, to the true owner only.
  const owner = await register();
  const start = await call('/api/telegram/link-start',
    { method: 'POST', token: owner.token, body: {} });
  assert.equal(start.status, 200, JSON.stringify(start.body));
  const hook = (fromId, text, updateId) => call('/api/telegram/webhook', { method: 'POST',
    headers: { 'x-telegram-bot-api-secret-token': 'local-placeholder-webhook-secret' },
    body: { update_id: updateId,
      message: { message_id: updateId, text, from: { id: fromId, username: 'owner' },
        chat: { id: fromId, type: 'private' } } } });
  const linked = await hook(777001, `/link ${start.body.linkCode}`, 9001);
  assert.equal(linked.status, 200, JSON.stringify(linked.body));
  const me = await call('/api/auth/me', { token: owner.token });
  assert.equal(me.body.user.telegramLinked, true);
  const thief = await register();
  const start2 = await call('/api/telegram/link-start',
    { method: 'POST', token: thief.token, body: {} });
  await hook(777001, `/link ${start2.body.linkCode}`, 9002);
  const thiefMe = await call('/api/auth/me', { token: thief.token });
  assert.equal(thiefMe.body.user.telegramLinked, false,
    'a second account cannot steal a bound Telegram identifier');
});

test('Free Trial: preview routes give no extra value beside the one code', async () => {
  const u = await register();
  await call('/api/trial/start', { method: 'POST', token: u.token, body: {} });
  for (const path of ['/api/trial/preview/opt-in', '/api/trial/preview/confirm',
    '/api/trial/conversion-preview']) {
    const r = await call(path, { method: 'POST', token: u.token,
      body: { token: 'x', legs: [], idempotencyKey: 'k' } });
    assert.equal(r.status, 410, path);
    assert.equal(r.body.error, 'trial_preview_removed');
    assert.ok(!JSON.stringify(r.body).includes('TEST03'));
  }
  const html = await (await fetch(base + '/')).text();
  assert.ok(!html.includes('one conversion preview'), 'preview card leaves the page');
});

test('webhook replay with a fresh event id grants entitlement once only', async () => {
  const u = await register();
  const co = await call('/api/payments/checkout', { method: 'POST', token: u.token,
    body: { tier: 'odogwu', days: 1, provider: 'paystack' } });
  const ref = co.body.checkout.reference;
  const amountMinor = co.body.checkout.amountMinor;
  const send = (event) => {
    const raw = JSON.stringify(event);
    return call('/api/payments/webhook', { method: 'POST', body: event,
      headers: { 'x-local-signature': server.goat.payments.sign(raw) } });
  };
  const first = await send({ id: 'evt-w0-1', type: 'charge.success', status: 'success',
    reference: ref, amountMinor, currency: 'NGN', occurredAt: Date.now() });
  assert.equal(first.body.entitlementGranted, true);
  const expiry = first.body.entitlement.expiresAt;
  const replay = await send({ id: 'evt-w0-2', type: 'charge.success', status: 'success',
    reference: ref, amountMinor, currency: 'NGN', occurredAt: Date.now() + 86400e3 });
  assert.equal(replay.body.deduped, true);
  assert.equal(replay.body.entitlementGranted, false);
  const ent = await call('/api/payments/entitlement', { token: u.token });
  assert.equal(ent.body.entitlement.expiresAt, expiry, 'replay must not extend the pass');
  const failedAfterPaid = await send({ id: 'evt-w0-3', type: 'charge.failed',
    status: 'failed', reference: ref, amountMinor, currency: 'NGN' });
  assert.equal(failedAfterPaid.body.entitlementGranted, false);
  const ent2 = await call('/api/payments/entitlement', { token: u.token });
  assert.equal(ent2.body.entitlement.expiresAt, expiry, 'late failure must not unpay');
});

test('referral farming: claims grant nothing and rewards are velocity capped per day', async () => {
  const referrer = await register();
  const mine = await call('/api/referral', { token: referrer.token });
  const friends = [];
  for (let i = 0; i < 4; i += 1) {
    const friend = await register();
    const claim = await call('/api/referral/claim', { method: 'POST',
      token: friend.token, body: { code: mine.body.code } });
    assert.equal(claim.status, 200);
    assert.equal(claim.body.status, 'pending_first_paid_pass');
    assert.equal(claim.body.giveDays, 0);
    friends.push(friend);
  }
  const beforePay = await call('/api/referral', { token: referrer.token });
  assert.equal(beforePay.body.joined, 0);
  assert.equal(beforePay.body.pending, 4);
  for (const friend of friends) {
    const co = await call('/api/payments/checkout', { method: 'POST', token: friend.token,
      body: { tier: 'jjc', days: 1, provider: 'paystack' } });
    assert.equal(co.status, 201, JSON.stringify(co.body));
    const paid = await call('/api/payments/simulate-success', { method: 'POST',
      body: { reference: co.body.checkout.reference } });
    assert.equal(paid.status, 200, JSON.stringify(paid.body));
  }
  const after = await call('/api/referral', { token: referrer.token });
  assert.equal(after.body.joined, 3);
  assert.equal(after.body.pending, 1);
  assert.equal(after.body.daysEarned, 9);
});

test('SEC-015: delete and rejoin cannot reset the one-time trial', async () => {
  const email = `w0-rejoin-${Date.now()}@example.com`;
  clockMs = Date.parse('2026-12-22T23:00:00+01:00');
  const first = await register(email);
  const start = await call('/api/trial/start', { method: 'POST', token: first.token, body: {} });
  assert.equal(start.status, 201);
  clockMs = Date.parse('2026-12-24T09:00:00+01:00');
  const dayToken = await signIn(email);
  const board = await call('/api/board', { token: dayToken });
  assert.deepEqual(board.body.slips.map((s) => s.code), ['TEST03']);
  assert.equal(board.body.freeTrialRevealState, 'revealed');
  const del = await call('/api/dashboard/account', { method: 'DELETE', token: dayToken });
  assert.equal(del.status, 200, JSON.stringify(del.body));
  assert.equal(del.body.deleted, true);
  assert.ok(del.body.receipt?.reference, 'deletion returns a receipt reference');
  assert.ok(JSON.stringify(del.body).includes('clerk'),
    'identity provider step is named, not hidden');
  const rejoined = await register(email);
  const restart = await call('/api/trial/start',
    { method: 'POST', token: rejoined.token, body: {} });
  assert.equal(restart.status, 422);
  assert.equal(restart.body.reason, 'trial_already_used');
  const board2 = await call('/api/board', { token: rejoined.token });
  assert.ok(!JSON.stringify(board2.body).includes('TEST03'), 'no second reveal');
  clockMs = Date.parse('2026-12-23T10:00:00+01:00');
});

test('SEC-015: excluded Clerk-shaped account deletes cleanly and cannot rejoin', async () => {
  const { db, auth, dashboard } = server.goat;
  const clerkId = `user_w0_${Date.now()}`;
  db.data.users.push({ id: `usr_w0_${Date.now()}`, clerkId, authProvider: 'clerk',
    email: null, password: null, roles: ['viewer'], createdAt: new Date().toISOString(),
    paused: false, excluded: true, telegramId: null, legalVersion: '2026-12-draft' });
  const seeded = db.data.users[db.data.users.length - 1];
  const del = dashboard.deleteAccount(seeded.id);
  assert.equal(del.ok, true, JSON.stringify(del));
  const rejoin = auth.provisionClerk({ id: clerkId, roles: ['viewer'] },
    { ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(rejoin.ok, false);
  assert.equal(rejoin.reason, 'account_excluded');
});

test('deletion reaches the billing store and export shows billing history', async () => {
  const u = await register();
  const co = await call('/api/billing/checkout', { method: 'POST', token: u.token,
    body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(co.status, 201, JSON.stringify(co.body));
  const exp = await call('/api/dashboard/export', { token: u.token });
  assert.ok(exp.body.billing, 'export carries the billing section');
  assert.ok(JSON.stringify(exp.body.billing).includes(co.body.checkout.reference),
    'billing checkout appears in export');
  const del = await call('/api/dashboard/account', { method: 'DELETE', token: u.token });
  assert.equal(del.body.deleted, true);
  const snap = server.goat.billing.snapshot(u.user.id);
  assert.equal(snap.entitlement ?? snap.pass ?? null, null);
  const audit = server.goat.billing.billingAudit(u.user.id);
  assert.deepEqual(audit, [], 'billing audit identity is erased');
});

test('account recovery: named Clerk path plus generic support intake, no grant', async () => {
  const info = await call('/api/auth/recovery');
  assert.equal(info.status, 200);
  assert.match(JSON.stringify(info.body), /Clerk/);
  const known = await register();
  const a = await call('/api/auth/recovery/request', { method: 'POST',
    body: { contact: known.user.email, note: 'lost phone' } });
  const b = await call('/api/auth/recovery/request', { method: 'POST',
    body: { contact: 'nobody-here@example.com', note: 'lost phone' } });
  assert.equal(a.status, 202);
  assert.equal(b.status, 202);
  assert.ok(a.body.reference && b.body.reference);
  assert.equal(a.body.note, b.body.note, 'same words whether the account exists or not');
  assert.ok(!a.body.token && !b.body.token, 'intake never issues a session');
  const stored = JSON.stringify(server.goat.db.data.recoveryRequests || []);
  assert.ok(!stored.includes(known.user.email), 'contact is stored hashed only');
});

test('cancellation and credit desk: structured reason, reference, dedupe', async () => {
  const u = await register();
  const bad = await call('/api/billing/cancel', { method: 'POST', token: u.token,
    body: { reason: 'made-up-reason' } });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.reason, 'cancel_reason_unknown');
  const cancel = await call('/api/billing/cancel', { method: 'POST', token: u.token,
    body: { reason: 'too-expensive' } });
  assert.equal(cancel.status, 403);
  assert.equal(cancel.body.thread.kind, 'cancellation');
  assert.equal(cancel.body.thread.reason, 'too-expensive');
  assert.ok(cancel.body.thread.reference);
  assert.equal(cancel.body.entitlementChanged, false);

  const claim = await call('/api/billing/credit-claim', { method: 'POST', token: u.token,
    body: { receiptReference: 'local_paystack_abc', reason: 'duplicate-payment',
      detail: 'Charged twice for one pass.' } });
  assert.equal(claim.status, 201, JSON.stringify(claim.body));
  assert.equal(claim.body.thread.kind, 'credit-claim');
  assert.ok(claim.body.thread.reference);
  assert.equal(claim.body.entitlementChanged, false);
  const again = await call('/api/billing/credit-claim', { method: 'POST', token: u.token,
    body: { receiptReference: 'local_paystack_abc', reason: 'duplicate-payment' } });
  assert.equal(again.body.thread.reference, claim.body.thread.reference,
    'repeat claim on one receipt reuses the open thread');
  const badClaim = await call('/api/billing/credit-claim', { method: 'POST', token: u.token,
    body: { reason: 'duplicate-payment' } });
  assert.equal(badClaim.status, 422);
});
