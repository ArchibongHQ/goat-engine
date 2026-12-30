// Referral trigger alignment, 24 Dec 2026. Approved rule: give 3
// days, get 3 days, up to 10 friends, access time only and never
// cash. A claim records pending attribution only. Both sides are
// rewarded once, after the invited friend starts a first paid pass.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { writeFeatureFlag } from '../../support/src/feature-flags.mjs';
import { SUPPORT_ARTICLES, SUPPORT_MACROS } from '../../support/src/articles.mjs';
import { renderTemplate } from '../../email/src/email.js';

const DAY = 24 * 3600e3;
let clock = Date.parse('2026-12-24T12:00:00Z');
const dir = mkdtempSync(join(tmpdir(), 'goat-referral-'));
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
const register = async (givenEmail = null) => {
  sequence += 1;
  const email = givenEmail || `referral-${sequence}@example.com`;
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
const referral = async (account) => {
  const result = await call('/api/referral', { token: account.token });
  assert.equal(result.status, 200, JSON.stringify(result.body));
  return result.body;
};
const claim = (account, code) => call('/api/referral/claim', {
  method: 'POST', token: account.token, body: { code },
});
const entitlement = async (account) => {
  const result = await call('/api/payments/entitlement', { token: account.token });
  assert.equal(result.status, 200, JSON.stringify(result.body));
  return result.body.entitlement;
};
const payLocal = async (account, { tier = 'odogwu', days = 30 } = {}) => {
  const checkout = await call('/api/payments/checkout', { method: 'POST', token: account.token,
    body: { tier, days, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const paid = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.body.checkout.reference } });
  assert.equal(paid.status, 200, JSON.stringify(paid.body));
  return { checkout: checkout.body.checkout, paid: paid.body };
};

test('claim is pending only, first paid pass rewards both sides once', async () => {
  const referrer = await register();
  const friend = await register();
  const other = await register();
  const mine = await referral(referrer);
  const otherCode = (await referral(other)).code;

  assert.equal(mine.maxReferrerDays, 30);
  assert.equal(mine.maxTotalAccessDaysPerReferrer, 60);
  assert.equal(mine.cash, 0);
  assert.equal((await claim(referrer, mine.code)).body.reason, 'referral_self_claim');
  assert.equal((await claim(friend, 'REF-UNKNOWN')).body.reason, 'referral_code_unknown');

  const pending = await claim(friend, mine.code);
  assert.equal(pending.status, 200, JSON.stringify(pending.body));
  assert.equal(pending.body.status, 'pending_first_paid_pass');
  assert.equal(pending.body.giveDays, 0);
  assert.equal(pending.body.getDays, 0);
  assert.equal(pending.body.expiresAt - pending.body.claimedAt, 30 * DAY);
  assert.equal(await entitlement(friend), null);
  assert.equal(await entitlement(referrer), null);

  const duplicate = await claim(friend, mine.code);
  assert.equal(duplicate.status, 200);
  assert.equal(duplicate.body.idempotentReplay, true);
  assert.equal((await claim(friend, otherCode)).body.reason, 'referral_already_claimed');
  assert.equal((await referral(referrer)).pending, 1);
  assert.equal((await referral(referrer)).joined, 0);

  const startedAt = clock;
  const { checkout, paid } = await payLocal(friend);
  assert.equal(paid.entitlementGranted, true);
  assert.equal(paid.referral.status, 'rewarded');
  const friendPass = await entitlement(friend);
  assert.equal(friendPass.tier, 'odogwu');
  assert.equal(friendPass.expiresAt, startedAt + 33 * DAY);
  const referrerPass = await entitlement(referrer);
  assert.equal(referrerPass.tier, 'jjc');
  assert.equal(referrerPass.source, 'referral');
  assert.equal(referrerPass.expiresAt, startedAt + 3 * DAY);
  assert.equal((await referral(referrer)).joined, 1);
  assert.equal((await referral(referrer)).daysEarned, 3);
  assert.equal((await claim(friend, mine.code)).body.reason, 'referral_already_claimed');

  const replay = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: checkout.reference } });
  assert.equal(replay.body.deduped, true);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);
  const audit = server.goat.db.data.audit.filter((row) => row.action.startsWith('referral.'));
  assert.ok(audit.some((row) => row.action === 'referral.claimed_pending'));
  assert.equal(audit.filter((row) => row.action === 'referral.rewarded'
    && row.detail.refereeId === friend.id).length, 1);
});

test('a friend who already started a first paid pass cannot claim later', async () => {
  const referrer = await register();
  const friend = await register();
  await payLocal(friend, { tier: 'jjc', days: 1 });
  const result = await claim(friend, (await referral(referrer)).code);
  assert.equal(result.status, 422);
  assert.equal(result.body.reason, 'referral_first_pass_already_started');
  assert.equal((await referral(referrer)).pending, 0);
  assert.equal(await entitlement(referrer), null);
});

test('pending attribution expires after 30 days and frees the slot', async () => {
  const firstReferrer = await register();
  const secondReferrer = await register();
  const friend = await register();
  assert.equal((await claim(friend, (await referral(firstReferrer)).code)).body.status,
    'pending_first_paid_pass');
  clock += 31 * DAY;
  await login(friend);
  await login(firstReferrer);
  await login(secondReferrer);
  assert.equal((await referral(friend)).claimStatus, 'expired');
  assert.equal((await referral(firstReferrer)).pending, 0);
  const secondClaim = await claim(friend, (await referral(secondReferrer)).code);
  assert.equal(secondClaim.body.status, 'pending_first_paid_pass');
  const startedAt = clock;
  await payLocal(friend);
  assert.equal(await entitlement(firstReferrer), null);
  assert.equal((await entitlement(secondReferrer)).expiresAt, startedAt + 3 * DAY);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
});

test('daily reward cap defers the fourth reward instead of losing it', async () => {
  const referrer = await register();
  const code = (await referral(referrer)).code;
  const friends = [];
  for (let index = 0; index < 4; index += 1) {
    const friend = await register();
    assert.equal((await claim(friend, code)).body.status, 'pending_first_paid_pass');
    friends.push(friend);
  }
  for (const friend of friends) await payLocal(friend);
  let state = await referral(referrer);
  assert.equal(state.joined, 3);
  assert.equal(state.pending, 1);
  assert.equal(state.daysEarned, 9);
  assert.equal((await entitlement(friends[3])).expiresAt, clock + 30 * DAY);

  clock += DAY + 1000;
  await login(referrer);
  await login(friends[3]);
  state = await referral(referrer);
  assert.equal(state.joined, 4);
  assert.equal(state.pending, 0);
  assert.equal(state.daysEarned, 12);
  assert.equal((await entitlement(friends[3])).expiresAt, clock - DAY - 1000 + 33 * DAY);
});

test('ten pending or rewarded friends reserve the lifetime cap', async () => {
  const referrer = await register();
  const code = (await referral(referrer)).code;
  for (let index = 0; index < 10; index += 1) {
    const friend = await register();
    assert.equal((await claim(friend, code)).body.status, 'pending_first_paid_pass');
  }
  const eleventh = await register();
  const refused = await claim(eleventh, code);
  assert.equal(refused.status, 422);
  assert.equal(refused.body.reason, 'referral_cap_reached');
  assert.equal((await referral(referrer)).pending, 10);
});

test('billing webhook first paid pass extends the billed pass and rewards referrer', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkout = await call('/api/billing/checkout', { method: 'POST', token: friend.token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const reference = checkout.body.checkout.reference;
  const raw = JSON.stringify({
    id: `evt-referral-${sequence}`,
    event: 'charge.success',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' },
  });
  const signature = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  const startedAt = clock;
  const paid = await call('/api/billing/webhook/paystack', { method: 'POST', body: raw,
    headers: { 'x-paystack-signature': signature } });
  assert.equal(paid.status, 200, JSON.stringify(paid.body));
  assert.equal(paid.body.referral.status, 'rewarded');
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);
  assert.equal((await entitlement(referrer)).expiresAt, startedAt + 3 * DAY);

  const replay = await call('/api/billing/webhook/paystack', { method: 'POST', body: raw,
    headers: { 'x-paystack-signature': signature } });
  assert.equal(replay.body.deduped, true);
  assert.equal((await entitlement(friend)).expiresAt, startedAt + 33 * DAY);

  const refundRaw = JSON.stringify({
    id: `evt-referral-refund-${sequence}`,
    event: 'refund.processed',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' },
  });
  const refundSignature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(refundRaw).digest('hex');
  const refunded = await call('/api/billing/webhook/paystack', { method: 'POST', body: refundRaw,
    headers: { 'x-paystack-signature': refundSignature } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal(refunded.body.referral.status, 'revoked');
  assert.equal(await entitlement(friend), null);
  assert.equal(await entitlement(referrer), null);
  assert.equal((await referral(referrer)).daysEarned, 0);
});

test('copy, terms, email and support all name the same trigger', async () => {
  const page = await (await fetch(`${base}/referral`)).text();
  const terms = readFileSync(new URL('../../legal/TERMS-DRAFT.md', import.meta.url), 'utf8');
  const home = readFileSync(new URL('../../web-home/index.html', import.meta.url), 'utf8');
  const webTerms = readFileSync(new URL('../../web-home/terms.html', import.meta.url), 'utf8');
  const article = SUPPORT_ARTICLES.find((row) => row.slug === 'referral-days');
  const macro = SUPPORT_MACROS.find((row) => row.id === 'referral-pending');
  const email = renderTemplate('referral_credit', { days: 3 }).text;
  for (const text of [page, terms, home, webTerms, article?.body || '', macro?.text || '', email]) {
    assert.match(text, /first paid pass/i);
    assert.match(text, /3 days/i);
    assert.match(text, /10 friends/i);
    assert.match(text, /never cash/i);
    assert.doesNotMatch(text, /one (?:Òdógwú|Odogwu) day/i);
    assert.ok(!text.includes('\u2014'));
  }
  assert.match(page, /30 days/);
  assert.match(terms, /30 days/);
  assert.match(article.body, /30 days/);
});

test('delete and rejoin, legacy claims and orphaned pending claims cannot farm rewards', async () => {
  const referrer = await register();
  const friend = await register();
  const code = (await referral(referrer)).code;
  assert.equal((await claim(friend, code)).body.status, 'pending_first_paid_pass');
  await payLocal(friend, { tier: 'jjc', days: 1 });
  assert.equal((await referral(friend)).claimStatus, 'rewarded');
  const deleted = await call('/api/dashboard/account', { method: 'DELETE', token: friend.token });
  assert.equal(deleted.status, 200, JSON.stringify(deleted.body));
  const rejoined = await register(friend.email);
  const secondReferrer = await register();
  const secondCode = (await referral(secondReferrer)).code;
  assert.equal((await claim(rejoined, secondCode)).body.reason, 'referral_already_claimed');

  const legacy = await register();
  await referral(legacy);
  const legacyRow = server.goat.db.data.referrals.find((row) => row.userId === legacy.id);
  legacyRow.claimedCode = code;
  legacyRow.claimStatus = null;
  assert.equal((await claim(legacy, secondCode)).body.reason, 'referral_already_claimed');

  const orphan = await register();
  const orphanReferrer = await register();
  const orphanCode = (await referral(orphanReferrer)).code;
  assert.equal((await claim(orphan, orphanCode)).body.status, 'pending_first_paid_pass');
  server.goat.db.data.referrals = server.goat.db.data.referrals
    .filter((row) => row.userId !== orphanReferrer.id);
  assert.equal((await referral(orphan)).claimStatus, 'expired');
  assert.equal((await claim(orphan, secondCode)).body.status, 'pending_first_paid_pass');
});

test('review regressions: ledger, deletion caps, local refund, grace and export privacy', async () => {
  const referrer = await register();
  const code = (await referral(referrer)).code;
  const friends = [];
  const checkouts = [];
  for (let i = 0; i < 3; i += 1) {
    const friend = await register();
    assert.equal((await claim(friend, code)).body.status, 'pending_first_paid_pass');
    checkouts.push((await payLocal(friend, { tier: 'jjc', days: 1 })).checkout);
    friends.push(friend);
  }
  assert.equal((await referral(referrer)).joined, 3);
  const exported = await call('/api/dashboard/export', { token: referrer.token });
  assert.equal(exported.status, 200, JSON.stringify(exported.body));
  for (const friend of friends) assert.ok(!JSON.stringify(exported.body).includes(friend.id));
  assert.ok(!JSON.stringify(await entitlement(friends[0])).includes('referralGrantKeys'));

  clock += 2 * DAY;
  await login(referrer);
  const fourth = await register();
  assert.equal((await claim(fourth, code)).body.status, 'pending_first_paid_pass');
  await payLocal(fourth, { tier: 'jjc', days: 1 });
  assert.equal((await referral(referrer)).joined, 4);

  const refundEvent = { id: `evt-local-refund-${sequence}`, type: 'refund.processed',
    status: 'success', reference: checkouts[0].reference,
    amountMinor: checkouts[0].amountMinor, currency: 'NGN', occurredAt: clock };
  const refundRaw = JSON.stringify(refundEvent);
  const refunded = await call('/api/payments/webhook', { method: 'POST', body: refundEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(refundRaw) } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal(refunded.body.referral.status, 'revoked');
  assert.equal((await referral(referrer)).daysEarned, 9);

  for (const friend of friends.slice(1)) {
    await login(friend);
    const deleted = await call('/api/dashboard/account', { method: 'DELETE', token: friend.token });
    assert.equal(deleted.status, 200, JSON.stringify(deleted.body));
  }
  const afterDelete = await referral(referrer);
  assert.equal(afterDelete.joined, 4);
  assert.equal(afterDelete.daysEarned, 9);
  assert.equal(afterDelete.rewardedToday, 1);

  const graceReferrer = await register();
  await payLocal(graceReferrer, { tier: 'odogwu', days: 1 });
  const graceStart = clock;
  clock += 2 * DAY;
  await login(graceReferrer);
  const graceFriend = await register();
  assert.equal((await claim(graceFriend, (await referral(graceReferrer)).code)).body.status,
    'pending_first_paid_pass');
  await payLocal(graceFriend, { tier: 'jjc', days: 1 });
  const gracePass = await entitlement(graceReferrer);
  assert.equal(gracePass.tier, 'odogwu');
  assert.equal(gracePass.expiresAt, graceStart + 4 * DAY);
});

test('review regressions: poller paid inside window settles, refunded poller pass does not', async () => {
  const referrer = await register();
  const friend = await register();
  assert.equal((await claim(friend, (await referral(referrer)).code)).body.status,
    'pending_first_paid_pass');
  clock += 29 * DAY;
  await login(referrer);
  await login(friend);
  const checkout = await call('/api/billing/checkout', { method: 'POST', token: friend.token,
    body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  clock += 11 * 60e3;
  const polled = await server.goat.billing.pollPending();
  assert.equal(polled.granted, 1, JSON.stringify(polled));
  clock += 2 * DAY;
  await login(referrer);
  await login(friend);
  assert.equal((await referral(referrer)).joined, 1);
  assert.equal((await referral(friend)).claimStatus, 'rewarded');

  const referrer2 = await register();
  const friend2 = await register();
  assert.equal((await claim(friend2, (await referral(referrer2)).code)).body.status,
    'pending_first_paid_pass');
  const checkout2 = await call('/api/billing/checkout', { method: 'POST', token: friend2.token,
    body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(checkout2.status, 201, JSON.stringify(checkout2.body));
  clock += 11 * 60e3;
  assert.equal((await server.goat.billing.pollPending()).granted, 1);
  const reference = checkout2.body.checkout.reference;
  const refundRaw = JSON.stringify({ id: `evt-poller-refund-${sequence}`,
    event: 'refund.processed',
    data: { reference, status: 'success',
      amount: checkout2.body.checkout.amountMinor, currency: 'NGN' } });
  const signature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(refundRaw).digest('hex');
  const refunded = await call('/api/billing/webhook/paystack', { method: 'POST', body: refundRaw,
    headers: { 'x-paystack-signature': signature } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal((await referral(referrer2)).joined, 0);
  assert.equal((await referral(friend2)).claimStatus, 'expired');
  assert.equal(await entitlement(referrer2), null);
});

test('review regressions: founding needs a current paid pass and referral points are not self-reported', async () => {
  server.goat.db.data.founding = [];
  const billingPaid = await register();
  const checkout = await call('/api/billing/checkout', { method: 'POST', token: billingPaid.token,
    body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const reference = checkout.body.checkout.reference;
  const raw = JSON.stringify({ id: `evt-founding-${sequence}`, event: 'charge.success',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' } });
  const signature = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  const paid = await call('/api/billing/webhook/paystack', { method: 'POST', body: raw,
    headers: { 'x-paystack-signature': signature } });
  assert.equal(paid.status, 200, JSON.stringify(paid.body));
  const founding = await call('/api/founding', { token: billingPaid.token });
  assert.equal(founding.body.founding, true, JSON.stringify(founding.body));

  clock += 9 * DAY;
  await login(billingPaid);
  const lapsed = await call('/api/founding', { token: billingPaid.token });
  assert.equal(lapsed.body.founding, false, JSON.stringify(lapsed.body));

  const earner = await register();
  const earn = await call('/api/rewards/earn', { method: 'POST', token: earner.token,
    body: { userId: earner.id, action: 'referral', idempotencyKey: `referral-points-${sequence}` } });
  assert.notEqual(earn.status, 201, JSON.stringify(earn.body));
});

test('second review regressions: deletion clawback, founding source and rejoin, forced paid time', async () => {
  const referrer = await register();
  const referrerStart = clock;
  await payLocal(referrer, { tier: 'odogwu', days: 30 });
  const friend = await register();
  assert.equal((await claim(friend, (await referral(referrer)).code)).body.status,
    'pending_first_paid_pass');
  const friendCheckout = (await payLocal(friend, { tier: 'jjc', days: 1 })).checkout;
  assert.equal((await entitlement(referrer)).expiresAt, referrerStart + 33 * DAY);
  const deletedFriend = await call('/api/dashboard/account', { method: 'DELETE', token: friend.token });
  assert.equal(deletedFriend.status, 200, JSON.stringify(deletedFriend.body));
  const refundEvent = { id: `evt-delete-refund-${sequence}`, type: 'refund.processed',
    status: 'success', reference: friendCheckout.reference,
    amountMinor: friendCheckout.amountMinor, currency: 'NGN', occurredAt: clock };
  const refundRaw = JSON.stringify(refundEvent);
  const refunded = await call('/api/payments/webhook', { method: 'POST', body: refundEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(refundRaw) } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal(refunded.body.referral.status, 'revoked');
  assert.equal(refunded.body.referral.referrer.revoked, true);
  assert.equal((await entitlement(referrer)).expiresAt, referrerStart + 30 * DAY);
  assert.equal((await referral(referrer)).daysEarned, 0);

  const deletedReferrer = await register();
  const friend2 = await register();
  assert.equal((await claim(friend2, (await referral(deletedReferrer)).code)).body.status,
    'pending_first_paid_pass');
  const friend2Checkout = (await payLocal(friend2, { tier: 'jjc', days: 1 })).checkout;
  assert.ok(await entitlement(friend2));
  const deleted = await call('/api/dashboard/account', { method: 'DELETE', token: deletedReferrer.token });
  assert.equal(deleted.status, 200, JSON.stringify(deleted.body));
  const refund2Event = { id: `evt-referrer-delete-refund-${sequence}`, type: 'refund.processed',
    status: 'success', reference: friend2Checkout.reference,
    amountMinor: friend2Checkout.amountMinor, currency: 'NGN', occurredAt: clock };
  const refund2Raw = JSON.stringify(refund2Event);
  const refunded2 = await call('/api/payments/webhook', { method: 'POST', body: refund2Event,
    headers: { 'x-local-signature': server.goat.payments.sign(refund2Raw) } });
  assert.equal(refunded2.status, 200, JSON.stringify(refunded2.body));
  assert.equal(refunded2.body.referral.status, 'revoked');
  assert.equal(await entitlement(friend2), null);

  server.goat.db.data.founding = [];
  const adminUser = await register();
  const card = server.goat.billing.issueConfirmCard({
    action: 'admin.grant', userId: adminUser.id, tier: 'free-trial', days: 1, actor: 'review-test',
  });
  const adminGrant = server.goat.billing.adminGrant({
    userId: adminUser.id, tier: 'free-trial', days: 1, actor: 'review-test',
    confirmToken: card.token || card.confirmToken || card.card?.token,
  });
  assert.equal(adminGrant.ok, true, JSON.stringify(adminGrant));
  assert.equal((await call('/api/founding', { token: adminUser.token })).body.founding, false);

  const founder = await register();
  await payLocal(founder, { tier: 'jjc', days: 1 });
  const firstFounding = await call('/api/founding', { token: founder.token });
  assert.equal(firstFounding.body.founding, true, JSON.stringify(firstFounding.body));
  assert.equal(firstFounding.body.seq, 1);
  await call('/api/dashboard/account', { method: 'DELETE', token: founder.token });
  const rejoinedFounder = await register(founder.email);
  await payLocal(rejoinedFounder, { tier: 'jjc', days: 1 });
  const secondFounding = await call('/api/founding', { token: rejoinedFounder.token });
  assert.equal(secondFounding.body.founding, true, JSON.stringify(secondFounding.body));
  assert.equal(secondFounding.body.seq, 1);
  assert.equal(server.goat.db.data.founding.length, 1);

  const lateClaimReferrer = await register();
  const lateClaimFriend = await register();
  const lateCheckout = await call('/api/payments/checkout', { method: 'POST',
    token: lateClaimFriend.token, body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(lateCheckout.status, 201, JSON.stringify(lateCheckout.body));
  clock += DAY;
  await login(lateClaimReferrer);
  await login(lateClaimFriend);
  assert.equal((await claim(lateClaimFriend, (await referral(lateClaimReferrer)).code)).body.status,
    'pending_first_paid_pass');
  const lateEvent = { id: `evt-late-claim-${sequence}`, type: 'charge.success', status: 'success',
    reference: lateCheckout.body.checkout.reference,
    amountMinor: lateCheckout.body.checkout.amountMinor, currency: 'NGN',
    occurredAt: clock - 12 * 3600e3 };
  const lateRaw = JSON.stringify(lateEvent);
  const latePaid = await call('/api/payments/webhook', { method: 'POST', body: lateEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(lateRaw) } });
  assert.equal(latePaid.status, 200, JSON.stringify(latePaid.body));
  assert.equal(latePaid.body.referral.status, 'expired');
  assert.equal((await referral(lateClaimReferrer)).joined, 0);
  assert.equal(await entitlement(lateClaimReferrer), null);
});

test('second review regression: referral clawback keeps surviving paid pass grace', async () => {
  const referrer = await register();
  const start = clock;
  await payLocal(referrer, { tier: 'odogwu', days: 30 });
  const friend = await register();
  assert.equal((await claim(friend, (await referral(referrer)).code)).body.status,
    'pending_first_paid_pass');
  const checkout = (await payLocal(friend, { tier: 'jjc', days: 1 })).checkout;
  const refundEvent = { id: `evt-grace-refund-${sequence}`, type: 'refund.processed',
    status: 'success', reference: checkout.reference,
    amountMinor: checkout.amountMinor, currency: 'NGN', occurredAt: clock };
  const refundRaw = JSON.stringify(refundEvent);
  const refunded = await call('/api/payments/webhook', { method: 'POST', body: refundEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(refundRaw) } });
  assert.equal(refunded.body.referral.status, 'revoked');
  assert.equal((await entitlement(referrer)).expiresAt, start + 30 * DAY);
  clock = start + 31 * DAY;
  await login(referrer);
  const grace = await entitlement(referrer);
  assert.equal(grace.tier, 'odogwu');
  assert.equal(grace.grace, true);
});

test('third review regressions: deleted referrer billing clawback and deferred reward', async () => {
  const referrer = await register();
  const friend = await register();
  assert.equal((await claim(friend, (await referral(referrer)).code)).body.status,
    'pending_first_paid_pass');
  const checkout = await call('/api/billing/checkout', { method: 'POST', token: friend.token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const reference = checkout.body.checkout.reference;
  const paidRaw = JSON.stringify({ id: `evt-third-paid-${sequence}`, event: 'charge.success',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' } });
  const paidSignature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(paidRaw).digest('hex');
  const paid = await call('/api/billing/webhook/paystack', { method: 'POST', body: paidRaw,
    headers: { 'x-paystack-signature': paidSignature } });
  assert.equal(paid.body.referral.status, 'rewarded', JSON.stringify(paid.body));
  await call('/api/dashboard/account', { method: 'DELETE', token: referrer.token });
  const refundRaw = JSON.stringify({ id: `evt-third-refund-${sequence}`, event: 'refund.processed',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' } });
  const refundSignature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(refundRaw).digest('hex');
  const refunded = await call('/api/billing/webhook/paystack', { method: 'POST', body: refundRaw,
    headers: { 'x-paystack-signature': refundSignature } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal(refunded.body.referral.status, 'revoked');
  assert.equal(refunded.body.referral.friend.revoked, true, JSON.stringify(refunded.body));
  assert.equal(await entitlement(friend), null);

  const deferredReferrer = await register();
  const deferredCode = (await referral(deferredReferrer)).code;
  for (let i = 0; i < 3; i += 1) {
    const earlyFriend = await register();
    await claim(earlyFriend, deferredCode);
    await payLocal(earlyFriend, { tier: 'jjc', days: 1 });
  }
  const deferredFriend = await register();
  const deferredStart = clock;
  await claim(deferredFriend, deferredCode);
  await payLocal(deferredFriend, { tier: 'jjc', days: 1 });
  assert.equal((await referral(deferredFriend)).claimStatus, 'pending');
  await call('/api/dashboard/account', { method: 'DELETE', token: deferredReferrer.token });
  clock += DAY + 1000;
  await login(deferredFriend);
  assert.equal((await referral(deferredFriend)).claimStatus, 'rewarded');
  // Test-change-reason: D34 grace is Premium only, so the expired
  // JJC pass is not extended. The deferred grant starts a fresh
  // three day pass at settlement time.
  assert.equal((await entitlement(deferredFriend)).expiresAt, deferredStart + 4 * DAY + 1000);
});

test('third review regressions: partial grant refund and grace restore', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  const checkout = await call('/api/billing/checkout', { method: 'POST', token: friend.token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
  const reference = checkout.body.checkout.reference;
  const paidRaw = JSON.stringify({ id: `evt-partial-paid-${sequence}`, event: 'charge.success',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' } });
  const paidSignature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(paidRaw).digest('hex');
  const paid = await call('/api/billing/webhook/paystack', { method: 'POST', body: paidRaw,
    headers: { 'x-paystack-signature': paidSignature } });
  assert.equal(paid.body.referral.status, 'rewarded', JSON.stringify(paid.body));
  const ownerRow = server.goat.db.data.referrals.find((row) => row.userId === referrer.id);
  const entry = ownerRow.claimLog.pop();
  ownerRow.claimedBy = ownerRow.claimedBy.filter((id) => id !== friend.id);
  ownerRow.pendingBy.push({ userId: friend.id, claimedAt: clock - DAY,
    expiresAt: clock + 29 * DAY, idempotencyKey: entry.idempotencyKey,
    paidPassStartedAt: clock, paidReference: reference, friendGrant: entry.friendGrant });
  const friendRow = server.goat.db.data.referrals.find((row) => row.userId === friend.id);
  friendRow.claimStatus = 'pending';
  const refundRaw = JSON.stringify({ id: `evt-partial-refund-${sequence}`, event: 'refund.processed',
    data: { reference, status: 'success', amount: checkout.body.checkout.amountMinor, currency: 'NGN' } });
  const refundSignature = createHmac('sha512', 'local-placeholder-webhook-secret')
    .update(refundRaw).digest('hex');
  const refunded = await call('/api/billing/webhook/paystack', { method: 'POST', body: refundRaw,
    headers: { 'x-paystack-signature': refundSignature } });
  assert.equal(refunded.status, 200, JSON.stringify(refunded.body));
  assert.equal(refunded.body.referral.status, 'cancelled_before_reward');
  assert.equal(refunded.body.referral.friend.revoked, true, JSON.stringify(refunded.body));
  assert.equal(await entitlement(friend), null);

  const graceReferrer = await register();
  const graceStart = clock;
  await payLocal(graceReferrer, { tier: 'odogwu', days: 1 });
  clock += 2 * DAY;
  await login(graceReferrer);
  const graceFriend = await register();
  await claim(graceFriend, (await referral(graceReferrer)).code);
  const graceCheckout = (await payLocal(graceFriend, { tier: 'jjc', days: 1 })).checkout;
  const graceRefundEvent = { id: `evt-grace-restore-${sequence}`, type: 'refund.processed',
    status: 'success', reference: graceCheckout.reference,
    amountMinor: graceCheckout.amountMinor, currency: 'NGN', occurredAt: clock };
  const graceRefundRaw = JSON.stringify(graceRefundEvent);
  const graceRefunded = await call('/api/payments/webhook', { method: 'POST',
    body: graceRefundEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(graceRefundRaw) } });
  assert.equal(graceRefunded.body.referral.status, 'revoked', JSON.stringify(graceRefunded.body));
  // Test-change-reason: D34 Premium grace is 2 days, so grace
  // ends at graceStart plus 3 days, never plus 8. The clawback
  // restores only the grace that remained.
  await login(graceReferrer);
  const grace = await entitlement(graceReferrer);
  assert.equal(grace.tier, 'odogwu');
  assert.equal(grace.grace, true);
  clock = graceStart + 5 * DAY;
  await login(graceReferrer);
  assert.equal(await entitlement(graceReferrer), null);
});

test('fourth review regressions: deleted identity scrub and grace window clawback', async () => {
  const referrer = await register();
  const friend = await register();
  await claim(friend, (await referral(referrer)).code);
  await payLocal(friend, { tier: 'jjc', days: 1 });
  await call('/api/dashboard/account', { method: 'DELETE', token: referrer.token });
  assert.ok(!JSON.stringify(server.goat.db.data.referrals).includes(referrer.id),
    'plain deleted referrer id stays in referral rows');

  const deferredReferrer = await register();
  const deferredFriend = await register();
  await claim(deferredFriend, (await referral(deferredReferrer)).code);
  await call('/api/dashboard/account', { method: 'DELETE', token: deferredReferrer.token });
  await payLocal(deferredFriend, { tier: 'jjc', days: 1 });
  assert.equal((await referral(deferredFriend)).claimStatus, 'rewarded');
  assert.ok(!JSON.stringify(server.goat.db.data.referrals).includes(deferredReferrer.id),
    'plain deleted referrer id was written back at settlement');

  const graceReferrer = await register();
  const graceStart = clock;
  await payLocal(graceReferrer, { tier: 'odogwu', days: 30 });
  const graceFriend = await register();
  await claim(graceFriend, (await referral(graceReferrer)).code);
  const graceCheckout = (await payLocal(graceFriend, { tier: 'jjc', days: 1 })).checkout;
  assert.equal((await entitlement(graceReferrer)).expiresAt, graceStart + 33 * DAY);
  clock = graceStart + 31 * DAY;
  const refundEvent = { id: `evt-grace-window-${sequence}`, type: 'refund.processed',
    status: 'success', reference: graceCheckout.reference,
    amountMinor: graceCheckout.amountMinor, currency: 'NGN', occurredAt: clock };
  const refundRaw = JSON.stringify(refundEvent);
  const refunded = await call('/api/payments/webhook', { method: 'POST', body: refundEvent,
    headers: { 'x-local-signature': server.goat.payments.sign(refundRaw) } });
  assert.equal(refunded.body.referral.status, 'revoked', JSON.stringify(refunded.body));
  await login(graceReferrer);
  const grace = await entitlement(graceReferrer);
  assert.equal(grace.tier, 'odogwu');
  assert.equal(grace.expiresAt, graceStart + 30 * DAY);
  assert.equal(grace.grace, true);
});
