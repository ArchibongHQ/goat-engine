// Lane 46 referral residual proof, 24 Dec 2026. Synthetic local
// accounts and signed synthetic provider events only. No live email,
// payment, credential, deployment, booking or delivery is used.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash, createHmac } from 'node:crypto';
import { existsSync, linkSync, mkdtempSync, symlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { hostname, tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { writeFeatureFlag } from '../../support/src/feature-flags.mjs';
import { createLocalDb, createLocalPayments, withLocalDbSaveLock } from '../local-services.mjs';
import { createProduct } from '../product.mjs';

const DAY = 24 * 3600e3;
let clock = Date.parse('2026-12-24T12:00:00Z');
const dir = mkdtempSync(join(tmpdir(), 'goat-referral-residual-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-24', codes: { '3 odds': 'TEST03' },
  slips: [{ category: 'three_odds', display_name: '3 odds', code: 'TEST03', legs: 3, combined_odds: 3.1 }],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-24', verdicts: [] }));

let server;
let base;
before(async () => {
  // The shared clock advances past the seeded flag expiry, so the
  // payments flag carries an explicit later expiry in this fixture.
  const flagPath = join(dir, 'flags.json');
  writeFeatureFlag(flagPath, 'payments', { enabled: true,
    owner: 'ops-owner', expiresAt: '2028-01-01T00:00:00.000Z',
    cohort: 'all', rolloutPercent: 100 });
  server = createApp({ env: { GOAT_FEATURE_FLAGS_PATH: flagPath },
    boardDir: dir, now: () => new Date(clock) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body, headers = {} } = {}) => {
  const response = await fetch(base + path, {
    method,
    headers: { 'content-type': 'application/json', ...headers,
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body === undefined ? {} : { body: typeof body === 'string' ? body : JSON.stringify(body) }),
  });
  return { status: response.status, body: await response.json().catch(() => ({})) };
};
let sequence = 0;
const register = async () => {
  sequence += 1;
  const email = `residual-${sequence}@example.com`;
  const result = await call('/api/auth/register', { method: 'POST', body: {
    email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft',
  } });
  assert.equal(result.status, 201, JSON.stringify(result.body));
  return { email, token: result.body.token, id: result.body.user.id };
};
const login = async (account) => {
  const result = await call('/api/auth/login', { method: 'POST',
    body: { email: account.email, password: 'password123' } });
  assert.equal(result.status, 200, JSON.stringify(result.body));
  account.token = result.body.token;
  return account;
};
const referral = async (account) => (await call('/api/referral', { token: account.token })).body;
const claim = (account, code) => call('/api/referral/claim', {
  method: 'POST', token: account.token, body: { code },
});
const entitlement = async (account) =>
  (await call('/api/payments/entitlement', { token: account.token })).body.entitlement;
const payLocal = async (account, { tier = 'odogwu', days = 30 } = {}) => {
  const checkout = await call('/api/payments/checkout', { method: 'POST', token: account.token,
    body: { tier, days, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const paid = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.body.checkout.reference } });
  assert.equal(paid.status, 200, JSON.stringify(paid.body));
  return { checkout: checkout.body.checkout, paid: paid.body };
};
const localWebhook = async (event) => {
  const raw = JSON.stringify(event);
  const signature = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  return call('/api/payments/webhook', { method: 'POST', body: raw,
    headers: { 'x-local-signature': signature } });
};
const billingWebhook = async (event) => {
  const raw = JSON.stringify(event);
  const signature = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  return call('/api/billing/webhook/paystack', { method: 'POST', body: raw,
    headers: { 'x-paystack-signature': signature } });
};

test('reward settlement sends one mock referral email to each side through the Resend seam', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const beforeEmails = server.goat.vendors.outbox.emails.length;
  const { checkout } = await payLocal(friend);
  const sent = server.goat.vendors.outbox.emails.slice(beforeEmails)
    .filter((row) => row.subject === 'Referral days added to your Defter account');
  assert.deepEqual(sent.map((row) => row.to).sort(), [friend.email, referrer.email].sort());
  assert.equal(new Set(sent.map((row) => row.idempotencyKey)).size, 2);
  assert.ok(sent.every((row) => /3 referral days were added/.test(row.text)));
  const replay = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.reference } });
  assert.equal(replay.body.deduped, true);
  assert.equal(server.goat.vendors.outbox.emails.slice(beforeEmails)
    .filter((row) => row.subject === 'Referral days added to your Defter account').length, 2);
});

test('deferred rewards settle first in first out when one daily slot opens', async () => {
  const referrer = await register();
  const code = (await referral(referrer)).code;
  const friends = [];
  for (let index = 0; index < 5; index += 1) {
    const friend = await register();
    assert.equal((await claim(friend, code)).body.status, 'pending_first_paid_pass');
    friends.push(friend);
  }
  await payLocal(friends[0], { tier: 'jjc', days: 1 });
  clock += 12 * 3600e3;
  for (const friend of friends.slice(1)) {
    await login(friend);
    await payLocal(friend, { tier: 'jjc', days: 1 });
  }
  await login(referrer);
  let state = await referral(referrer);
  assert.equal(state.joined, 3);
  assert.equal(state.pending, 2);
  clock += 12 * 3600e3 + 1000;
  await login(referrer);
  await login(friends[3]);
  await login(friends[4]);
  // Reading the newer deferred friend first must not let that friend
  // jump ahead of the older deferred friend.
  assert.equal((await referral(friends[4])).claimStatus, 'pending');
  assert.equal((await referral(friends[3])).claimStatus, 'rewarded');
  state = await referral(referrer);
  assert.equal(state.joined, 4);
  assert.equal(state.pending, 1);
});

test('dispute won restores the paid pass and both referral grants once', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const startedAt = clock;
  const { checkout } = await payLocal(friend);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);
  const disputed = await localWebhook({ id: `evt-residual-dispute-${sequence}`,
    type: 'charge.dispute.create', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(disputed.body.referral.status, 'revoked', JSON.stringify(disputed.body));
  assert.equal(await entitlement(friend), null);
  assert.equal(await entitlement(referrer), null);
  const wonEvent = { id: `evt-residual-dispute-won-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock };
  const won = await localWebhook(wonEvent);
  assert.equal(won.body.action, 'payment.dispute_won', JSON.stringify(won.body));
  assert.equal(won.body.referral.status, 'restored', JSON.stringify(won.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);
  assert.equal((await referral(referrer)).daysEarned, 3);
  const replay = await localWebhook(wonEvent);
  assert.equal(replay.body.deduped, true);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);
});

test('partial refunds claw back paid and referral access in proportion and cumulatively', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const startedAt = clock;
  const { checkout } = await payLocal(friend);
  const quarter = checkout.amountMinor / 4;
  assert.ok(Number.isInteger(quarter));
  const firstEvent = { id: `evt-residual-partial-1-${sequence}`,
    type: 'refund.processed', status: 'success', reference: checkout.reference,
    amountMinor: quarter, currency: 'NGN', occurredAt: clock };
  const first = await localWebhook(firstEvent);
  assert.equal(first.body.action, 'payment.partially_refunded', JSON.stringify(first.body));
  assert.equal(first.body.referral.status, 'partially_revoked', JSON.stringify(first.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY - 8.25 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 2.25 * DAY);
  const replay = await localWebhook(firstEvent);
  assert.equal(replay.body.deduped, true);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY - 8.25 * DAY);
  const second = await localWebhook({ ...firstEvent, id: `evt-residual-partial-2-${sequence}` });
  assert.equal(second.body.action, 'payment.partially_refunded', JSON.stringify(second.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY - 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);
  const rest = await localWebhook({ ...firstEvent,
    id: `evt-residual-partial-rest-${sequence}`, amountMinor: checkout.amountMinor / 2 });
  assert.equal(rest.body.action, 'payment.refunded', JSON.stringify(rest.body));
  assert.equal(rest.body.referral.status, 'revoked', JSON.stringify(rest.body));
  assert.equal(await entitlement(friend), null);
  assert.equal(await entitlement(referrer), null);
  assert.equal((await referral(referrer)).daysEarned, 0);
});

test('billing synthetic partial refund and dispute won use the same referral state', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkoutResult = await call('/api/billing/checkout', { method: 'POST', token: friend.token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  assert.equal(checkoutResult.status, 201, JSON.stringify(checkoutResult.body));
  const checkout = checkoutResult.body.checkout;
  const startedAt = clock;
  const paid = await billingWebhook({ id: `evt-residual-billing-paid-${sequence}`,
    event: 'charge.success', data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(paid.body.referral.status, 'rewarded', JSON.stringify(paid.body));
  const partial = await billingWebhook({ id: `evt-residual-billing-partial-${sequence}`,
    event: 'refund.processed', data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor / 2, currency: 'NGN' } });
  assert.equal(partial.body.action, 'payment.partially_refunded', JSON.stringify(partial.body));
  assert.equal(partial.body.referral.status, 'partially_revoked', JSON.stringify(partial.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY - 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);

  const referrer2 = await register();
  const friend2 = await register();
  await claim(friend2, (await referral(referrer2)).code);
  const checkout2Result = await call('/api/billing/checkout', { method: 'POST', token: friend2.token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  const checkout2 = checkout2Result.body.checkout;
  const started2 = clock;
  await billingWebhook({ id: `evt-residual-billing-paid-2-${sequence}`,
    event: 'charge.success', data: { reference: checkout2.reference, status: 'success',
      amount: checkout2.amountMinor, currency: 'NGN' } });
  const disputed = await billingWebhook({ id: `evt-residual-billing-dispute-${sequence}`,
    event: 'charge.dispute.create', data: { reference: checkout2.reference,
      amount: checkout2.amountMinor, currency: 'NGN' } });
  assert.equal(disputed.body.referral.status, 'revoked', JSON.stringify(disputed.body));
  assert.equal(await entitlement(friend2), null);
  const won = await billingWebhook({ id: `evt-residual-billing-won-${sequence}`,
    event: 'charge.dispute.won', data: { reference: checkout2.reference,
      amount: checkout2.amountMinor, currency: 'NGN' } });
  assert.equal(won.body.action, 'payment.dispute_won', JSON.stringify(won.body));
  assert.equal(won.body.referral.status, 'restored', JSON.stringify(won.body));
  assert.equal((await entitlement(friend2)).expiresAt, started2 + 33 * DAY);
  assert.equal((await entitlement(referrer2)).expiresAt, started2 + 3 * DAY);
});

function seedCrashDb(path) {
  const db = createLocalDb({ path });
  const t = clock;
  db.data.users.push(
    { id: 'referrer-crash', email: 'referrer-crash@example.com' },
    { id: 'friend-crash', email: 'friend-crash@example.com' },
  );
  db.data.checkouts.push({ reference: 'paid-crash', userId: 'friend-crash',
    tier: 'odogwu', days: 30, provider: 'paystack', amountMinor: 999900,
    currency: 'NGN', status: 'paid', createdAt: t, paidAt: t });
  db.data.entitlements.push({ userId: 'friend-crash', tier: 'odogwu',
    reference: 'paid-crash', provider: 'paystack', grantedAt: t,
    expiresAt: t + 30 * DAY, source: 'webhook' });
  db.data.referrals = db.data.referrals || [];
  db.data.referrals.push(
    { userId: 'referrer-crash', code: 'REF-CRASH', claimedBy: [],
      pendingBy: [{ userId: 'friend-crash', claimedAt: t - DAY,
        expiresAt: t + 29 * DAY, idempotencyKey: 'crash-key',
        paidPassStartedAt: t, paidReference: 'paid-crash' }],
      claimLog: [], claimStatus: null },
    { userId: 'friend-crash', code: 'REF-FRIEND', claimedBy: [], pendingBy: [],
      claimLog: [], claimedCode: 'REF-CRASH', claimedReferrerId: 'referrer-crash',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
  );
  db.save();
  db.close?.();
  return t;
}

test('crash before the settlement commit leaves pending state and retry grants once', () => {
  const path = join(dir, 'crash-before-commit.json');
  const t = seedCrashDb(path);
  const db = createLocalDb({ path });
  const originalSave = db.save;
  let saves = 0;
  db.save = () => { saves += 1; throw new Error('simulated_crash_before_commit'); };
  const product = createProduct({ db, prices: {}, now: () => t });
  assert.throws(() => product.settleReferralPaidPass('friend-crash',
    { reference: 'paid-crash' }), /simulated_crash_before_commit/);
  assert.equal(saves, 1, 'settlement must make one atomic local commit');
  db.save = originalSave;
  db.close?.();

  const recoveredDb = createLocalDb({ path });
  assert.equal(recoveredDb.data.referrals[0].pendingBy.length, 1);
  assert.equal(recoveredDb.data.entitlements.find((row) => row.userId === 'friend-crash').expiresAt,
    t + 30 * DAY);
  const recovered = createProduct({ db: recoveredDb, prices: {}, now: () => t });
  assert.equal(recovered.settleReferralPaidPass('friend-crash',
    { reference: 'paid-crash' }).status, 'rewarded');
  assert.equal(recovered.settleReferralPaidPass('friend-crash',
    { reference: 'paid-crash' }).status, 'already_rewarded');
  assert.equal(recoveredDb.data.entitlements.find((row) => row.userId === 'friend-crash').expiresAt,
    t + 33 * DAY);
  assert.equal(recoveredDb.data.entitlements.find((row) => row.userId === 'referrer-crash').expiresAt,
    t + 3 * DAY);
  recoveredDb.close?.();
});

test('external grant intent survives a crash after billing extension and retry dedupes', () => {
  const path = join(dir, 'crash-external-grant.json');
  const t = seedCrashDb(path);
  const extensions = new Map();
  let crashAfterFriendExtension = true;
  const extendExternalEntitlement = ({ userId, days, reference }) => {
    if (!extensions.has(reference)) extensions.set(reference, { userId, days, expiresAt: t + 33 * DAY });
    if (userId === 'friend-crash' && crashAfterFriendExtension) {
      crashAfterFriendExtension = false;
      throw new Error('simulated_crash_after_external_grant');
    }
    return { ok: true, tier: 'odogwu', expiresAt: extensions.get(reference).expiresAt,
      deduped: extensions.get(reference).seen === true };
  };
  const makeProduct = (db) => createProduct({ db, prices: {}, now: () => t,
    externalEntitlementFor: (userId) => userId === 'friend-crash'
      ? { userId, tier: 'odogwu', expiresAt: t + 30 * DAY, source: 'webhook' } : null,
    extendExternalEntitlement });
  const db = createLocalDb({ path });
  assert.throws(() => makeProduct(db).settleReferralPaidPass('friend-crash',
    { reference: 'paid-crash' }), /simulated_crash_after_external_grant/);
  db.close?.();
  const recoveredDb = createLocalDb({ path });
  const pending = recoveredDb.data.referrals[0].pendingBy[0];
  assert.equal(pending.grantIntent?.friend?.store, 'billing');
  assert.equal(pending.grantIntent?.friend?.reference.startsWith('referral_'), true);
  const recovered = makeProduct(recoveredDb);
  assert.equal(recovered.settleReferralPaidPass('friend-crash',
    { reference: 'paid-crash' }).status, 'rewarded');
  assert.equal(extensions.size, 1);
  assert.equal(recoveredDb.data.entitlements.find((row) => row.userId === 'referrer-crash').expiresAt,
    t + 3 * DAY);
  recoveredDb.close?.();
});

test('local database file fails closed for a second writer process and recovers after release', async () => {
  const path = join(dir, 'single-writer.json');
  const moduleUrl = new URL('../local-services.mjs', import.meta.url).href;
  const child = spawn(process.execPath, ['--input-type=module', '-e', `
    import { createLocalDb } from ${JSON.stringify(moduleUrl)};
    const db = createLocalDb({ path: ${JSON.stringify(path)} });
    db.data.users.push({ id: 'child-writer' });
    db.save();
    console.log('locked');
    setTimeout(() => { db.close(); console.log('released'); }, 700);
  `], { stdio: ['ignore', 'pipe', 'pipe'] });
  let output = '';
  let errorOutput = '';
  child.stdout.on('data', (chunk) => { output += chunk; });
  child.stderr.on('data', (chunk) => { errorOutput += chunk; });
  const deadline = Date.now() + 5000;
  while (!output.includes('locked') && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  assert.match(output, /locked/, errorOutput);
  assert.throws(() => createLocalDb({ path }), /local_db_locked/);
  await new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('exit', (code) => code === 0 ? resolve() : reject(new Error(errorOutput)));
  });
  const db = createLocalDb({ path });
  assert.equal(db.data.users[0].id, 'child-writer');
  db.close();
});


test('review regressions: invalid refund, refund during dispute, second dispute cycle', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const startedAt = clock;
  const { checkout } = await payLocal(friend);
  const invalidEvent = { id: `evt-residual-invalid-refund-${sequence}`,
    type: 'refund.processed', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor + 100, currency: 'NGN', occurredAt: clock };
  const invalid = await localWebhook(invalidEvent);
  assert.equal(invalid.status, 422, JSON.stringify(invalid.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  const invalidReplay = await localWebhook(invalidEvent);
  assert.equal(invalidReplay.status, 422, JSON.stringify(invalidReplay.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);

  const dispute1 = await localWebhook({ id: `evt-residual-cycle-dispute-1-${sequence}`,
    type: 'charge.dispute.create', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(dispute1.body.referral.status, 'revoked', JSON.stringify(dispute1.body));
  const partialDuringDispute = await localWebhook({
    id: `evt-residual-cycle-partial-${sequence}`, type: 'refund.processed',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor / 2, currency: 'NGN', occurredAt: clock });
  assert.equal(partialDuringDispute.body.action, 'payment.partially_refunded',
    JSON.stringify(partialDuringDispute.body));
  assert.equal(partialDuringDispute.body.referral.status, 'partially_revoked',
    JSON.stringify(partialDuringDispute.body));
  const won1 = await localWebhook({ id: `evt-residual-cycle-won-1-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(won1.body.referral.status, 'restored', JSON.stringify(won1.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);

  const dispute2 = await localWebhook({ id: `evt-residual-cycle-dispute-2-${sequence}`,
    type: 'charge.dispute.create', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(dispute2.body.referral.status, 'revoked', JSON.stringify(dispute2.body));
  assert.equal(await entitlement(friend), null);
  const won2 = await localWebhook({ id: `evt-residual-cycle-won-2-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(won2.body.referral.status, 'restored', JSON.stringify(won2.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);
});

test('review regressions: deleted referrer dispute win restores friend only', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const startedAt = clock;
  const { checkout } = await payLocal(friend);
  await localWebhook({ id: `evt-residual-delete-dispute-${sequence}`,
    type: 'charge.dispute.create', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  const deleted = await call('/api/dashboard/account', { method: 'DELETE', token: referrer.token });
  assert.equal(deleted.status, 200, JSON.stringify(deleted.body));
  const won = await localWebhook({ id: `evt-residual-delete-won-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(won.body.referral.status, 'restored', JSON.stringify(won.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal(server.goat.db.data.entitlements.some((row) => row.userId === referrer.id), false);
});

test('review regressions: pending partial clawback, verified replay, email backoff, unrecorded FIFO', async () => {
  const t = clock;
  const db = createLocalDb({});
  db.data.users.push({ id: 'r2', email: 'r2@example.com' },
    { id: 'f2', email: 'f2@example.com' });
  db.data.checkouts.push({ reference: 'paid-pending-partial', userId: 'f2',
    tier: 'odogwu', days: 30, provider: 'paystack', amountMinor: 999900,
    currency: 'NGN', status: 'partially_refunded', createdAt: t, paidAt: t,
    refundedMinor: 249975 });
  db.data.entitlements.push(
    { userId: 'f2', tier: 'odogwu', reference: 'paid-pending-partial',
      provider: 'paystack', grantedAt: t, expiresAt: t + 32.25 * DAY,
      source: 'webhook', referralGrantKeys: [] },
    { userId: 'r2', tier: 'jjc', reference: 'referral_pending_partial',
      provider: 'local', grantedAt: t, expiresAt: t + 2.25 * DAY,
      source: 'referral', referralGrantKeys: [] },
  );
  db.data.referrals = [
    { userId: 'r2', code: 'REF-PENDING-PARTIAL', claimedBy: [],
      pendingBy: [{ userId: 'f2', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
        idempotencyKey: 'pending-partial-key', paidPassStartedAt: t,
        paidReference: 'paid-pending-partial', partialRefundMinor: 249975,
        paidAmountMinor: 999900, friendPartialRevokedMs: 0.75 * DAY,
        referrerPartialRevokedMs: 0.75 * DAY,
        friendGrant: { ok: true, tier: 'odogwu', reference: 'referral_pending_partial', store: 'local' },
        referrerGrant: { ok: true, tier: 'jjc', reference: 'referral_pending_partial', store: 'local' } }],
      claimLog: [], claimStatus: null },
    { userId: 'f2', code: 'REF-F2', claimedBy: [], pendingBy: [], claimLog: [],
      claimedCode: 'REF-PENDING-PARTIAL', claimedReferrerId: 'r2',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
  ];
  let senderFails = true;
  const sent = [];
  const product = createProduct({ db, prices: {}, now: () => clock,
    referralEmailSender: async (input) => {
      if (senderFails) return { ok: false, reason: 'provider_down' };
      sent.push(input);
      return { ok: true, mode: 'local-placeholder', queued: true };
    } });
  assert.equal(product.settleReferralPaidPass('f2',
    { reference: 'paid-pending-partial' }).status, 'rewarded');
  assert.equal(db.data.entitlements.find((row) => row.userId === 'f2').expiresAt,
    t + 32.25 * DAY);
  assert.equal(db.data.entitlements.find((row) => row.userId === 'r2').expiresAt,
    t + 2.25 * DAY);
  for (let index = 0; index < 5; index += 1) await product.flushReferralEmails();
  assert.equal(db.data.referralEmails.every((row) => row.attempts === 1), true);
  senderFails = false;
  clock += 61e3;
  const flushed = await product.flushReferralEmails();
  assert.equal(flushed.sent, 2, JSON.stringify(flushed));
  assert.equal(sent.every((row) => row.vars.days === 2.25), true);
  assert.equal(db.data.referralEmails.every((row) => row.to === null), true);
  clock -= 61e3;

  const payDb = createLocalDb({});
  const prices = { odogwu: [{ days: 30, naira: 9999 }] };
  const payments = createLocalPayments({ db: payDb, prices, now: () => t });
  const checkout = payments.startCheckout({ userId: 'buyer', tier: 'odogwu', days: 30 }).checkout;
  payments.simulateProviderSuccess(checkout.reference);
  const quarter = checkout.amountMinor / 4;
  const first = payments.grantVerifiedPaystack({ reference: checkout.reference,
    amountMinor: quarter, currency: 'NGN', status: 'refunded' });
  const replay = payments.grantVerifiedPaystack({ reference: checkout.reference,
    amountMinor: quarter, currency: 'NGN', status: 'refunded' });
  assert.equal(first.cumulativeRefundMinor, quarter);
  assert.equal(replay.deduped, true);
  assert.equal(replay.cumulativeRefundMinor, quarter);

  const fifoDb = createLocalDb({});
  fifoDb.data.users.push({ id: 'owner', email: 'owner@example.com' },
    { id: 'older', email: 'older@example.com' },
    { id: 'newer', email: 'newer@example.com' });
  for (const [userId, paidAt] of [['older', t - 2 * 3600e3], ['newer', t - 3600e3]]) {
    fifoDb.data.checkouts.push({ reference: `paid-${userId}`, userId,
      tier: 'jjc', days: 1, provider: 'paystack', amountMinor: 20000,
      currency: 'NGN', status: 'paid', createdAt: paidAt, paidAt });
    fifoDb.data.entitlements.push({ userId, tier: 'jjc',
      reference: `paid-${userId}`, provider: 'paystack', grantedAt: paidAt,
      expiresAt: paidAt + DAY, source: 'webhook' });
  }
  fifoDb.data.referrals = [
    { userId: 'owner', code: 'REF-FIFO', claimedBy: ['a', 'b'],
      pendingBy: [
        { userId: 'older', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
          idempotencyKey: 'older-key', claimSeq: 1 },
        { userId: 'newer', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
          idempotencyKey: 'newer-key', claimSeq: 2,
          paidPassStartedAt: t - 3600e3, paidReference: 'paid-newer' },
      ],
      claimLog: [{ userId: 'a', at: t }, { userId: 'b', at: t }],
      claimStatus: null },
    { userId: 'older', code: 'REF-OLDER', claimedBy: [], pendingBy: [],
      claimLog: [], claimedCode: 'REF-FIFO', claimedReferrerId: 'owner',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
    { userId: 'newer', code: 'REF-NEWER', claimedBy: [], pendingBy: [],
      claimLog: [], claimedCode: 'REF-FIFO', claimedReferrerId: 'owner',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
  ];
  const fifoProduct = createProduct({ db: fifoDb, prices: {}, now: () => t });
  assert.equal(fifoProduct.settleReferralPaidPass('newer',
    { reference: 'paid-newer' }).status, 'pending_daily_limit');
  assert.equal(fifoDb.data.referrals.find((row) => row.userId === 'older').claimStatus,
    'rewarded');
  assert.equal(fifoDb.data.referrals.find((row) => row.userId === 'newer').claimStatus,
    'pending');
});


test('second review regressions: held reversals and billing currency', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkoutResult = await call('/api/billing/checkout', { method: 'POST',
    token: friend.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  const checkout = checkoutResult.body.checkout;
  const startedAt = clock;
  const dispute = await billingWebhook({ id: `evt-held-billing-dispute-${sequence}`,
    event: 'charge.dispute.create', data: { reference: checkout.reference,
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(dispute.body.action, 'payment.disputed', JSON.stringify(dispute.body));
  const paid = await billingWebhook({ id: `evt-held-billing-paid-${sequence}`,
    event: 'charge.success', data: { reference: checkout.reference, status: 'success',
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(paid.body.action, 'payment.disputed', JSON.stringify(paid.body));
  assert.equal(await entitlement(friend), null);
  const won = await billingWebhook({ id: `evt-held-billing-won-${sequence}`,
    event: 'charge.dispute.won', data: { reference: checkout.reference,
      amount: checkout.amountMinor, currency: 'NGN' } });
  assert.equal(won.body.referral.status, 'restored', JSON.stringify(won.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);

  const wrongCurrencyEvent = { id: `evt-billing-currency-${sequence}`,
    event: 'refund.processed', data: { reference: checkout.reference,
      amount: checkout.amountMinor / 2, currency: 'USD' } };
  const wrongCurrency = await billingWebhook(wrongCurrencyEvent);
  assert.equal(wrongCurrency.status, 422, JSON.stringify(wrongCurrency.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  const corrected = await billingWebhook({ ...wrongCurrencyEvent,
    data: { ...wrongCurrencyEvent.data, currency: 'NGN' } });
  assert.equal(corrected.body.action, 'payment.partially_refunded',
    JSON.stringify(corrected.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);

  const referrer2 = await register();
  const friend2 = await register();
  await claim(friend2, (await referral(referrer2)).code);
  const localCheckoutResult = await call('/api/payments/checkout', { method: 'POST',
    token: friend2.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  const localCheckout = localCheckoutResult.body.checkout;
  const localStartedAt = clock;
  await localWebhook({ id: `evt-held-local-partial-${sequence}`,
    type: 'refund.processed', status: 'success', reference: localCheckout.reference,
    amountMinor: localCheckout.amountMinor / 2, currency: 'NGN', occurredAt: clock });
  await localWebhook({ id: `evt-held-local-dispute-${sequence}`,
    type: 'charge.dispute.create', status: 'success', reference: localCheckout.reference,
    amountMinor: localCheckout.amountMinor, currency: 'NGN', occurredAt: clock });
  const localPaid = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: localCheckout.reference } });
  assert.equal(localPaid.body.action, 'payment.disputed', JSON.stringify(localPaid.body));
  assert.equal(await entitlement(friend2), null);
  const localWon = await localWebhook({ id: `evt-held-local-won-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: localCheckout.reference,
    amountMinor: localCheckout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(localWon.body.referral.status, 'restored', JSON.stringify(localWon.body));
  assert.equal((await entitlement(friend2)).expiresAt, localStartedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer2)).expiresAt, localStartedAt + 1.5 * DAY);
});

test('second review regressions: FIFO failure, lock handles, email net retry', async () => {
  const t = clock;
  const db = createLocalDb({});
  db.data.users.push({ id: 'owner2', email: 'owner2@example.com' },
    { id: 'older2', email: 'older2@example.com' },
    { id: 'newer2', email: 'newer2@example.com' });
  for (const userId of ['older2', 'newer2']) {
    db.data.checkouts.push({ reference: `paid-${userId}`, userId, tier: 'odogwu',
      days: 30, provider: 'paystack', amountMinor: 999900, currency: 'NGN',
      status: 'paid', createdAt: t, paidAt: t });
    db.data.entitlements.push({ userId, tier: 'odogwu',
      reference: `paid-${userId}`, provider: 'paystack', grantedAt: t,
      expiresAt: t + 30 * DAY, source: 'webhook' });
  }
  db.data.referrals = [
    { userId: 'owner2', code: 'REF-FIFO2', claimedBy: ['a', 'b'],
      pendingBy: [
        { userId: 'older2', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
          idempotencyKey: 'older2-key', claimSeq: 1, paidPassStartedAt: t,
          paidReference: 'paid-older2' },
        { userId: 'newer2', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
          idempotencyKey: 'newer2-key', claimSeq: 2, paidPassStartedAt: t,
          paidReference: 'paid-newer2' },
      ], claimLog: [{ userId: 'a', at: t }, { userId: 'b', at: t }], claimStatus: null },
    { userId: 'older2', code: 'REF-OLDER', claimedBy: [], pendingBy: [],
      claimLog: [], claimedCode: 'REF-FIFO2', claimedReferrerId: 'owner2',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
    { userId: 'newer2', code: 'REF-NEWER', claimedBy: [], pendingBy: [],
      claimLog: [], claimedCode: 'REF-FIFO2', claimedReferrerId: 'owner2',
      claimedAt: t - DAY, claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
  ];
  const product = createProduct({ db, prices: {}, now: () => t,
    externalEntitlementFor: (userId) => userId === 'older2'
      ? { userId, tier: 'odogwu', expiresAt: t + 30 * DAY } : null,
    extendExternalEntitlement: () => ({ ok: false, reason: 'billing_down' }) });
  const blocked = product.settleReferralPaidPass('newer2', { reference: 'paid-newer2' });
  assert.equal(blocked.status, 'pending_fifo', JSON.stringify(blocked));
  assert.equal(db.data.referrals.find((row) => row.userId === 'newer2').claimStatus,
    'pending');

  const lockPath = join(dir, 'shared-handle.json');
  const first = createLocalDb({ path: lockPath });
  first.data.users.push({ id: 'shared-user' });
  first.save();
  const linkPath = join(dir, 'shared-handle-link.json');
  symlinkSync(lockPath, linkPath);
  const second = createLocalDb({ path: linkPath });
  assert.equal(second.data.users.some((row) => row.id === 'shared-user'), true);
  first.close();
  first.close();
  assert.equal(existsSync(`${lockPath}.writer.lock`), true);
  second.close();
  assert.equal(existsSync(`${lockPath}.writer.lock`), false);

  const emailDb = createLocalDb({});
  emailDb.data.users.push({ id: 'er', email: 'er@example.com' },
    { id: 'ef', email: 'ef@example.com' });
  emailDb.data.checkouts.push({ reference: 'paid-email-net', userId: 'ef',
    tier: 'odogwu', days: 30, provider: 'paystack', amountMinor: 999900,
    currency: 'NGN', status: 'paid', createdAt: t, paidAt: t });
  emailDb.data.entitlements.push({ userId: 'ef', tier: 'odogwu',
    reference: 'paid-email-net', provider: 'paystack', grantedAt: t,
    expiresAt: t + 30 * DAY, source: 'webhook' });
  emailDb.data.referrals = [
    { userId: 'er', code: 'REF-EMAIL-NET', claimedBy: [],
      pendingBy: [{ userId: 'ef', claimedAt: t - DAY, expiresAt: t + 29 * DAY,
        idempotencyKey: 'email-net-key', paidPassStartedAt: t,
        paidReference: 'paid-email-net' }], claimLog: [], claimStatus: null },
    { userId: 'ef', code: 'REF-EF', claimedBy: [], pendingBy: [], claimLog: [],
      claimedCode: 'REF-EMAIL-NET', claimedReferrerId: 'er', claimedAt: t - DAY,
      claimExpiresAt: t + 29 * DAY, claimStatus: 'pending' },
  ];
  let failEmail = true;
  const sent = [];
  const emailProduct = createProduct({ db: emailDb, prices: {}, now: () => clock,
    referralEmailSender: async (input) => {
      if (failEmail) return { ok: false, reason: 'provider_down' };
      sent.push(input);
      return { ok: true, queued: true, mode: 'local-placeholder' };
    } });
  emailProduct.settleReferralPaidPass('ef', { reference: 'paid-email-net' });
  await emailProduct.flushReferralEmails();
  emailProduct.revokeReferralForPaidReference('paid-email-net',
    'payment.partially_refunded', { refundMinor: 499950, amountMinor: 999900,
      cumulativeRefundMinor: 499950, eventId: 'email-net-partial' });
  failEmail = false;
  clock += 61e3;
  await emailProduct.flushReferralEmails();
  clock -= 61e3;
  assert.equal(sent.length, 2);
  assert.equal(sent.every((row) => row.vars.days === 1.5), true);
});


test('third review regressions: intermediate events keep held reversals', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkout = (await call('/api/payments/checkout', { method: 'POST',
    token: friend.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } })).body.checkout;
  const startedAt = clock;
  await localWebhook({ id: `evt-third-partial-${sequence}`, type: 'refund.processed',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor / 2, currency: 'NGN', occurredAt: clock });
  await localWebhook({ id: `evt-third-dispute-${sequence}`, type: 'charge.dispute.create',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  await localWebhook({ id: `evt-third-failed-${sequence}`, type: 'charge.failed',
    status: 'failed', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  const paid = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.reference } });
  assert.equal(paid.body.action, 'payment.disputed', JSON.stringify(paid.body));
  assert.equal(await entitlement(friend), null);
  const won = await localWebhook({ id: `evt-third-won-${sequence}`,
    type: 'charge.dispute.won', status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  assert.equal(won.body.referral.status, 'restored', JSON.stringify(won.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);

  const referrer2 = await register();
  const friend2 = await register();
  await claim(friend2, (await referral(referrer2)).code);
  const billingCheckout = (await call('/api/billing/checkout', { method: 'POST',
    token: friend2.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } })).body.checkout;
  await billingWebhook({ id: `evt-third-billing-dispute-${sequence}`,
    event: 'charge.dispute.create', data: { reference: billingCheckout.reference,
      amount: billingCheckout.amountMinor, currency: 'NGN' } });
  const wrongCurrency = await billingWebhook({ id: `evt-third-billing-wrong-${sequence}`,
    event: 'charge.success', data: { reference: billingCheckout.reference,
      status: 'success', amount: billingCheckout.amountMinor, currency: 'USD' } });
  assert.equal(wrongCurrency.body.ok, false, JSON.stringify(wrongCurrency.body));
  const billingPaid = await billingWebhook({ id: `evt-third-billing-paid-${sequence}`,
    event: 'charge.success', data: { reference: billingCheckout.reference,
      status: 'success', amount: billingCheckout.amountMinor, currency: 'NGN' } });
  assert.equal(billingPaid.body.action, 'payment.disputed', JSON.stringify(billingPaid.body));
  assert.equal(await entitlement(friend2), null);

  const referrer3 = await register();
  const friend3 = await register();
  await claim(friend3, (await referral(referrer3)).code);
  const checkout3 = (await call('/api/billing/checkout', { method: 'POST',
    token: friend3.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } })).body.checkout;
  const started3 = clock;
  await billingWebhook({ id: `evt-third-held-dispute-${sequence}`,
    event: 'charge.dispute.create', data: { reference: checkout3.reference,
      amount: checkout3.amountMinor, currency: 'NGN' } });
  await referral(friend3);
  const wonBeforeSuccess = await billingWebhook({ id: `evt-third-held-won-${sequence}`,
    event: 'charge.dispute.won', data: { reference: checkout3.reference,
      amount: checkout3.amountMinor, currency: 'NGN' } });
  assert.equal(wonBeforeSuccess.body.referral.status, 'restored',
    JSON.stringify(wonBeforeSuccess.body));
  const paid3 = await billingWebhook({ id: `evt-third-held-paid-${sequence}`,
    event: 'charge.success', data: { reference: checkout3.reference, status: 'success',
      amount: checkout3.amountMinor, currency: 'NGN' } });
  assert.equal(paid3.body.referral.status, 'rewarded', JSON.stringify(paid3.body));
  assert.equal((await entitlement(friend3)).expiresAt, started3 + 33 * DAY);
  assert.equal((await entitlement(referrer3)).expiresAt, started3 + 3 * DAY);
});

test('third review regressions: email hash, dead letter, lock shapes', async () => {
  const t = clock;
  const db = createLocalDb({});
  db.data.users.push({ id: 'hash-owner', email: 'hash@example.com' });
  const originalKey = 'hash-referral-key';
  db.data.referrals = [{ userId: 'hash-owner', code: 'REF-HASH', claimedBy: [],
    pendingBy: [], claimStatus: null,
    claimLog: [{ userId: 'gone', at: t, idempotencyKey:
      createHash('sha256').update(originalKey).digest('hex'),
      revokedAt: t, partialRevokedMs: 3 * DAY }] }];
  db.data.referralEmails = [
    { id: 'mail-hash', userId: 'hash-owner', to: 'hash@example.com',
      template: 'referral_reward', days: 3, referralKey: originalKey,
      idempotencyKey: 'mail-hash-key', status: 'pending', attempts: 0,
      createdAt: t, nextAttemptAt: null },
    { id: 'mail-exhausted', userId: 'hash-owner', to: 'hash@example.com',
      template: 'referral_reward', days: 3, referralKey: 'other-key',
      idempotencyKey: 'mail-exhausted-key', status: 'pending', attempts: 5,
      createdAt: t, nextAttemptAt: null },
  ];
  let sends = 0;
  const product = createProduct({ db, prices: {}, now: () => t,
    referralEmailSender: async () => { sends += 1; return { ok: true }; } });
  const flushed = await product.flushReferralEmails();
  assert.equal(sends, 0);
  assert.equal(db.data.referralEmails.find((row) => row.id === 'mail-hash').status,
    'cancelled');
  assert.equal(db.data.referralEmails.find((row) => row.id === 'mail-exhausted').status,
    'failed');
  assert.equal(flushed.pending, 0);
  assert.equal(flushed.dead, 1);
  assert.equal(db.data.audit.some((row) =>
    row.action === 'referral.email_dead_letter'), true);

  const foreignPath = join(dir, 'foreign-lock.json');
  writeFileSync(foreignPath, '{}');
  // Test-change-reason: writer and claim locks are separate after
  // the landed B8 lock contract. A writer lock owned by a foreign
  // token must refuse a second writer at the .writer.lock path.
  writeFileSync(`${foreignPath}.writer.lock`, JSON.stringify({ pid: process.pid,
    hostname: hostname(), token: 'foreign-token',
    createdAt: new Date().toISOString() }));
  assert.throws(() => createLocalDb({ path: foreignPath }),
    (error) => error.code === 'local_db_locked');

  const hardPath = join(dir, 'hardlink-db.json');
  const hardAlias = join(dir, 'hardlink-alias.json');
  writeFileSync(hardPath, '{}');
  linkSync(hardPath, hardAlias);
  assert.throws(() => createLocalDb({ path: hardPath }),
    (error) => error.code === 'local_db_locked');

  const danglingTarget = join(dir, 'dangling-target.json');
  const danglingLink = join(dir, 'dangling-link.json');
  symlinkSync(danglingTarget, danglingLink);
  const viaLink = createLocalDb({ path: danglingLink });
  viaLink.data.users.push({ id: 'dangling-user' });
  viaLink.save();
  assert.equal(existsSync(danglingTarget), true);
  const viaTarget = createLocalDb({ path: danglingTarget });
  assert.equal(viaTarget.data.users.some((row) => row.id === 'dangling-user'), true);
  viaLink.close();
  viaTarget.close();

  const savePath = join(dir, 'save-lock-live.json');
  writeFileSync(savePath, '{}');
  writeFileSync(`${savePath}.save.lock`, JSON.stringify({ pid: 1,
    hostname: hostname(), token: 'live-save-owner',
    createdAt: new Date().toISOString() }));
  const old = new Date(Date.now() - 60e3);
  utimesSync(`${savePath}.save.lock`, old, old);
  assert.throws(() => withLocalDbSaveLock(savePath, () => true),
    (error) => error.code === 'local_db_locked');
});


test('fourth review regressions: held partial alone and hardlink after open', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkout = (await call('/api/payments/checkout', { method: 'POST',
    token: friend.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } })).body.checkout;
  const startedAt = clock;
  await localWebhook({ id: `evt-fourth-partial-${sequence}`, type: 'refund.processed',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor / 2, currency: 'NGN', occurredAt: clock });
  await localWebhook({ id: `evt-fourth-failed-${sequence}`, type: 'charge.failed',
    status: 'failed', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock });
  const paid = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.reference } });
  assert.equal(paid.body.action, 'payment.partially_refunded', JSON.stringify(paid.body));
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 16.5 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 1.5 * DAY);

  const referrer2 = await register();
  const friend2 = await register();
  await claim(friend2, (await referral(referrer2)).code);
  const billingCheckout = (await call('/api/billing/checkout', { method: 'POST',
    token: friend2.token, body: { tier: 'odogwu', days: 30, provider: 'paystack' } })).body.checkout;
  const started2 = clock;
  await billingWebhook({ id: `evt-fourth-billing-partial-${sequence}`,
    event: 'refund.processed', data: { reference: billingCheckout.reference,
      amount: billingCheckout.amountMinor / 2, currency: 'NGN' } });
  await billingWebhook({ id: `evt-fourth-billing-dispute-${sequence}`,
    event: 'charge.dispute.create', data: { reference: billingCheckout.reference,
      amount: billingCheckout.amountMinor, currency: 'NGN' } });
  await billingWebhook({ id: `evt-fourth-billing-won-${sequence}`,
    event: 'charge.dispute.won', data: { reference: billingCheckout.reference,
      amount: billingCheckout.amountMinor, currency: 'NGN' } });
  assert.equal(await entitlement(friend2), null);
  const billingPaid = await billingWebhook({ id: `evt-fourth-billing-paid-${sequence}`,
    event: 'charge.success', data: { reference: billingCheckout.reference,
      status: 'success', amount: billingCheckout.amountMinor, currency: 'NGN' } });
  assert.equal(billingPaid.body.action, 'payment.partially_refunded',
    JSON.stringify(billingPaid.body));
  assert.equal((await entitlement(friend2)).expiresAt, started2 + 16.5 * DAY);
  assert.equal((await entitlement(referrer2)).expiresAt, started2 + 1.5 * DAY);

  const path = join(dir, 'hardlink-after-open.json');
  const db = createLocalDb({ path });
  db.data.users.push({ id: 'version-one' });
  db.save();
  linkSync(path, join(dir, 'hardlink-after-open-alias.json'));
  db.data.users.push({ id: 'version-two' });
  assert.throws(() => db.save(), (error) => error.code === 'local_db_locked');
  db.close();
});
