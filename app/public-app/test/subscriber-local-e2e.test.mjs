// Subscriber local synthetic end-to-end proof. Every provider in this
// file is fake and named fake: generated board signing keys, synthetic
// board codes, example.com accounts and the local placeholder payment
// success route. No live payment, email, credential or board is used.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { BOARD_CATEGORY_VERSION, loadBoard } from '../board-feed.mjs';
import { CATEGORY_DEFS, signBundle } from '../../board-product/src/index.js';

const DAY = 24 * 3600e3;
const START = Date.parse('2026-12-23T06:00:00Z'); // 07:00 in Lagos, signup day.
// Test-change-reason: Peter four-step Free Trial, landed 26 December
// 2026. The signup day sends nothing. The next day, while the trial
// is still active, the 3 odds code shows once for 24 hours on the
// signed-in board and dashboard. This journey signs up on 23 December
// and reveals the next-day signed board on 24 December at 06:00 Lagos,
// one hour before the 24 hour trial ends.
const NEXT_DAY = Date.parse('2026-12-24T05:00:00Z'); // 06:00 in Lagos, next day.
const DATE = '2026-12-24';
const fakeKeys = generateKeyPairSync('ed25519');
const fakePublicKey = fakeKeys.publicKey.export({ type: 'spki', format: 'pem' });
const fakePrivateKey = fakeKeys.privateKey.export({ type: 'pkcs8', format: 'pem' });

function fakeSignedEnvelope({ date = DATE, sequence = 53,
  issuedAt = '2026-12-24T04:30:00Z', expiresAt = '2026-12-25T00:00:00Z' } = {}) {
  const slips = [
    { category: 'three_odds', display_name: '3 odds', code: 'TEST03', legs: 3, combined_odds: 3.12 },
    { category: 'steady_5', display_name: 'Steady 5', code: 'TEST55', legs: 5, combined_odds: 5.25 },
    { category: 'three_odds_enhanced', display_name: '3.0 Odds Enhanced', code: 'TEST33', legs: 3, combined_odds: 3.3 },
  ];
  return signBundle({
    privateKeyPem: fakePrivateKey,
    keyId: 'fake-board-key',
    sequence,
    issuedAt,
    expiresAt,
    payload: {
      date,
      selections: [],
      categoryVersion: BOARD_CATEGORY_VERSION,
      categories: CATEGORY_DEFS.map((c) => ({
        category: c.category,
        name: c.name,
        status: c.category === 'steady_5' ? 'booked' : 'empty',
        code: c.category === 'steady_5' ? 'TEST55' : null,
        legs: c.category === 'steady_5' ? 5 : 0,
      })),
      codes: {
        date,
        codes: { three_odds: 'TEST03', steady_5: 'TEST55', three_odds_enhanced: 'TEST33' },
        slips,
      },
      // Bundle payloads carry a selections array since the signed
      // board schema landed on main; each selection needs a rationale.
      selections: [{
        eventId: 'fake-event-1', home: 'Fake Home', away: 'Fake Away',
        league: 'Fake League', verdict: 'SELECTION', market: 'Over 1.5',
        outcome: 'Yes', odds: 1.8, c_hat: 72, lb_ev: 0.08,
        rationale: 'Synthetic fixture for local proof only.',
      }],
      verdicts: {
        date,
        verdicts: [{
          eventId: 'fake-event-1', home: 'Fake Home', away: 'Fake Away',
          league: 'Fake League', verdict: 'SELECTION', market: 'Over 1.5',
          outcome: 'Yes', odds: 1.8, c_hat: 72, lb_ev: 0.08,
          rationale: 'Synthetic fixture for local proof only.',
        }],
      },
    },
  });
}

function fakeSignedBoardDir() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-lane53-board-'));
  const envelope = fakeSignedEnvelope();
  writeFileSync(join(dir, 'signed-bundle.json'), JSON.stringify(envelope));
  // Unsigned files sit beside the signed bundle on purpose. The signed
  // requirement must ignore these forged local rows.
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: DATE,
    codes: { steady_5: 'FORGED5', three_odds: 'FORGED3' },
    slips: [{ category: 'steady_5', code: 'FORGED5', legs: 5, combined_odds: 5 }],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: DATE, verdicts: [] }));
  return { dir, envelope };
}

test('subscriber journey: signup, trial once, referral, fake paid pass, signed board, support, restart, expiry, export and delete', async () => {
  let clock = START;
  const root = mkdtempSync(join(tmpdir(), 'goat-lane53-'));
  const dbPath = join(root, 'subscriber-db.json');
  const { dir: boardDir, envelope } = fakeSignedBoardDir();
  const env = {
    GOAT_BOARD_REQUIRE_SIGNED: '1',
    BUNDLE_SIGNING_PUBLIC_KEY: fakePublicKey,
    BUNDLE_SIGNING_KEY_ID: 'fake-board-key',
  };

  let server;
  let base;
  const boot = async () => {
    server = createApp({ env, dbPath, boardDir, now: () => new Date(clock) });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    base = `http://127.0.0.1:${server.address().port}`;
  };
  const stop = async () => {
    if (!server) return;
    const closing = server;
    server = null;
    await new Promise((resolve) => closing.close(resolve));
  };
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  };
  const register = async (email) => {
    const result = await call('/api/auth/register', {
      method: 'POST',
      body: { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' },
    });
    assert.equal(result.status, 201, JSON.stringify(result.body));
    return { email, id: result.body.user.id, token: result.body.token };
  };
  const login = async (account) => {
    const result = await call('/api/auth/login', {
      method: 'POST', body: { email: account.email, password: 'password123' },
    });
    assert.equal(result.status, 200, JSON.stringify(result.body));
    account.token = result.body.token;
    return account;
  };
  const entitlement = async (account) => {
    const result = await call('/api/payments/entitlement', { token: account.token });
    assert.equal(result.status, 200, JSON.stringify(result.body));
    return result.body.entitlement;
  };

  try {
    await boot();

    const vendors = await call('/api/vendors');
    assert.ok(Object.keys(vendors.body.vendors).length > 0);
    assert.ok(Object.values(vendors.body.vendors).every((v) => v.configured === false),
      'fake local proof must not claim a configured live vendor');

    const referrer = await register('lane53-referrer@example.com');
    const friend = await register('lane53-friend@example.com');
    assert.equal((await call('/api/auth/login', {
      body: { password: 'dummy-wrong-password', email: friend.email }, method: 'POST',
    })).status, 401);
    await login(referrer);
    await login(friend);
    assert.equal((await call('/api/auth/me', { token: friend.token })).body.user.email, friend.email);
    assert.equal((await call('/api/auth/me')).status, 401);

    const trial = await call('/api/trial/start', { method: 'POST', token: friend.token, body: {} });
    assert.equal(trial.status, 201, JSON.stringify(trial.body));
    assert.equal(trial.body.trial.cardRequired, false);
    assert.equal(trial.body.trial.fullBoard, false);
    assert.ok(!JSON.stringify(trial.body).includes('TEST03'), 'trial start must not reveal the code');
    const trialAgain = await call('/api/trial/start', { method: 'POST', token: friend.token, body: {} });
    assert.equal(trialAgain.status, 422);
    assert.equal(trialAgain.body.reason, 'trial_already_used');

    clock = NEXT_DAY;
    await login(friend);
    await login(referrer);
    const anonymousBoard = await call('/api/board');
    assert.equal(anonymousBoard.body.access, 'summary');
    assert.ok(!JSON.stringify(anonymousBoard.body).includes('TEST03'));
    assert.ok(!JSON.stringify(anonymousBoard.body).includes('TEST55'));
    assert.ok(!JSON.stringify(anonymousBoard.body).includes('FORGED'));
    const revealed = await call('/api/board', { token: friend.token });
    assert.equal(revealed.body.access, 'summary');
    assert.deepEqual(revealed.body.slips.map((s) => s.code), ['TEST03']);
    assert.ok(!JSON.stringify(revealed.body).includes('TEST55'));
    assert.ok(!JSON.stringify(revealed.body).includes('TEST33'));
    // The code stays visible for 24 hours on the signed-in board and
    // dashboard, then disappears for good.
    const revealedAgain = await call('/api/board', { token: friend.token });
    assert.deepEqual(revealedAgain.body.slips.map((s) => s.code), ['TEST03']);
    assert.equal(revealedAgain.body.freeTrialRevealState, 'revealed');
    const trialDashboard = await call('/api/dashboard', { token: friend.token });
    assert.ok(JSON.stringify(trialDashboard.body).includes('TEST03'));

    const mine = await call('/api/referral', { token: referrer.token });
    assert.equal(mine.status, 200, JSON.stringify(mine.body));
    assert.equal(mine.body.giveDays, 3);
    assert.equal(mine.body.getDays, 3);
    assert.equal(mine.body.cash, 0);
    const claim = await call('/api/referral/claim', {
      method: 'POST', token: friend.token, body: { code: mine.body.code },
    });
    assert.equal(claim.status, 200, JSON.stringify(claim.body));
    assert.equal(claim.body.status, 'pending_first_paid_pass');
    assert.equal(claim.body.giveDays, 0);
    assert.equal(claim.body.getDays, 0);
    assert.equal(await entitlement(friend), null);
    assert.equal(await entitlement(referrer), null);
    const pendingReferral = await call('/api/referral', { token: referrer.token });
    assert.equal(pendingReferral.body.pending, 1);
    assert.equal(pendingReferral.body.joined, 0);
    assert.equal(pendingReferral.body.daysEarned, 0);

    const checkout = await call('/api/payments/checkout', {
      method: 'POST', token: friend.token,
      body: { tier: 'odogwu', days: 30, provider: 'paystack' },
    });
    assert.equal(checkout.status, 201, JSON.stringify(checkout.body));
    assert.equal(await entitlement(friend), null, 'checkout alone must grant nothing');
    const fakePaid = await call('/api/payments/simulate-success', {
      method: 'POST', body: { reference: checkout.body.checkout.reference },
    });
    assert.equal(fakePaid.status, 200, JSON.stringify(fakePaid.body));
    assert.equal(fakePaid.body.entitlementGranted, true);
    assert.match(fakePaid.body.note, /Local placeholder only/);
    assert.match(fakePaid.body.note, /No money moved/);
    assert.equal(fakePaid.body.referral.status, 'rewarded');

    const friendPass = await entitlement(friend);
    assert.equal(friendPass.tier, 'odogwu');
    assert.equal(friendPass.expiresAt, NEXT_DAY + 33 * DAY);
    const referrerPass = await entitlement(referrer);
    assert.equal(referrerPass.tier, 'jjc');
    assert.equal(referrerPass.source, 'referral');
    assert.equal(referrerPass.expiresAt, NEXT_DAY + 3 * DAY);
    const rewardedReferral = await call('/api/referral', { token: referrer.token });
    assert.equal(rewardedReferral.body.pending, 0);
    assert.equal(rewardedReferral.body.joined, 1);
    assert.equal(rewardedReferral.body.daysEarned, 3);

    const replay = await call('/api/payments/simulate-success', {
      method: 'POST', body: { reference: checkout.body.checkout.reference },
    });
    assert.equal(replay.body.deduped, true);
    assert.equal((await entitlement(friend)).expiresAt, NEXT_DAY + 33 * DAY);
    assert.equal((await entitlement(referrer)).expiresAt, NEXT_DAY + 3 * DAY);

    const paidBoard = await call('/api/board', { token: friend.token });
    assert.equal(paidBoard.body.access, 'full');
    assert.equal(paidBoard.body.source, 'signed-bundle');
    assert.equal(paidBoard.body.bundleSequence, 53);
    assert.equal(paidBoard.body.bundleKeyId, 'fake-board-key');
    assert.ok(paidBoard.body.slips.some((s) => s.category === 'steady_5' && s.code === 'TEST55'));
    assert.ok(paidBoard.body.slips.some((s) => s.category === 'three_odds' && s.code === 'TEST03'));
    assert.deepEqual(paidBoard.body.slips.filter((s) => s.code).map((s) => s.code).sort(), ['TEST03', 'TEST55']);
    assert.ok(!JSON.stringify(paidBoard.body).includes('FORGED'));
    assert.equal(paidBoard.body.fixtures[0].home, 'Fake Home');
    const dashboard = await call('/api/dashboard', { token: friend.token });
    assert.ok(JSON.stringify(dashboard.body).includes('TEST55'));

    const forged = structuredClone(envelope);
    forged.payload.codes.codes.steady_5 = 'FORGED5';
    forged.payload.codes.slips[1].code = 'FORGED5';
    const forgedDir = mkdtempSync(join(tmpdir(), 'goat-lane53-forged-'));
    writeFileSync(join(forgedDir, 'signed-bundle.json'), JSON.stringify(forged));
    const forgedBoard = loadBoard({ dir: forgedDir, env, now: new Date(clock) });
    assert.equal(forgedBoard.status, 'unknown');
    assert.deepEqual(forgedBoard.slips, []);
    assert.ok(!JSON.stringify(forgedBoard).includes('FORGED5'));
    writeFileSync(join(boardDir, 'signed-bundle.json'), JSON.stringify(forged));
    const forgedRouteBoard = await call('/api/board', { token: friend.token });
    assert.equal(forgedRouteBoard.body.status, 'unknown');
    assert.ok(!JSON.stringify(forgedRouteBoard.body).includes('FORGED5'));
    assert.ok(!JSON.stringify(forgedRouteBoard.body).includes('TEST55'));
    writeFileSync(join(boardDir, 'signed-bundle.json'), JSON.stringify(envelope));

    const support = await call('/api/support/report-problem', {
      method: 'POST', token: friend.token,
      body: { tag: 'account', summary: 'Fake local journey support check.' },
    });
    assert.equal(support.status, 201, JSON.stringify(support.body));
    assert.match(support.body.item.reference, /^SUP-[A-Z0-9]{6}$/);
    const supportReference = support.body.item.reference;
    assert.equal((await call('/api/support/threads', { token: referrer.token })).body.threads.length, 0);
    assert.equal((await call('/api/support/threads/reply', {
      method: 'POST', token: referrer.token,
      body: { reference: supportReference, message: 'Not my thread.' },
    })).status, 404);
    const reply = await call('/api/support/threads/reply', {
      method: 'POST', token: friend.token,
      body: { reference: supportReference, message: 'One more fake local detail.' },
    });
    assert.equal(reply.status, 201, JSON.stringify(reply.body));
    assert.equal(reply.body.thread.messages.length, 2);

    const exported = await call('/api/dashboard/export', { token: friend.token });
    assert.equal(exported.status, 200, JSON.stringify(exported.body));
    assert.equal(exported.body.user.email, friend.email);
    assert.equal(exported.body.entitlement.tier, 'odogwu');
    assert.equal(exported.body.supportThreads.length, 1);
    assert.equal(exported.body.trials.length, 1);
    assert.equal(exported.body.referrals.length, 1);
    assert.ok(!JSON.stringify(exported.body).includes(referrer.id),
      'export must not leak the referrer account identifier');
    assert.ok(!JSON.stringify(exported.body).includes('password123'));
    assert.ok(!JSON.stringify(exported.body).includes(friend.token));

    const preRestartToken = friend.token;
    await stop();
    await boot();
    assert.equal((await call('/api/auth/me', { token: preRestartToken })).body.user.email, friend.email,
      'session issued before restart must survive the local file store restart');
    await login(referrer);
    await login(friend);
    assert.equal((await entitlement(friend)).expiresAt, NEXT_DAY + 33 * DAY);
    assert.equal((await entitlement(referrer)).expiresAt, NEXT_DAY + 3 * DAY);
    assert.equal((await call('/api/referral', { token: referrer.token })).body.joined, 1);
    assert.equal((await call('/api/trial/start', {
      method: 'POST', token: friend.token, body: {},
    })).body.reason, 'trial_already_used');
    const restartedBoard = await call('/api/board', { token: friend.token });
    assert.equal(restartedBoard.body.access, 'full');
    assert.equal(restartedBoard.body.source, 'signed-bundle');
    assert.ok(restartedBoard.body.slips.some((s) => s.code === 'TEST55'));
    const restartedSupport = await call('/api/support/threads', { token: friend.token });
    assert.equal(restartedSupport.body.threads.length, 1);
    assert.equal(restartedSupport.body.threads[0].reference, supportReference);
    assert.equal(restartedSupport.body.threads[0].messages.length, 2);

    // Test-change-reason: main tier policy governs grace. Premium
    // holds 2 days past expiry, other tiers hold none, replacing
    // the 7 day window this journey first asserted. Paid pass plus
    // referral days expire at NEXT_DAY + 33 days, so grace ends at
    // NEXT_DAY + 35 days and the probe sits one day into grace.
    clock = NEXT_DAY + 34 * DAY;
    await login(friend);
    const gracePass = await entitlement(friend);
    assert.equal(gracePass.tier, 'odogwu');
    assert.equal(gracePass.grace, true);
    assert.equal(gracePass.graceEndsAt, NEXT_DAY + 35 * DAY);

    clock = NEXT_DAY + 36 * DAY;
    await login(friend);
    writeFileSync(join(boardDir, 'signed-bundle.json'), JSON.stringify(fakeSignedEnvelope({
      date: '2027-01-29', sequence: 54,
      issuedAt: '2027-01-29T04:30:00Z', expiresAt: '2027-01-30T00:00:00Z',
    })));
    assert.equal(await entitlement(friend), null,
      'paid pass plus referral days plus D34 grace must read expired after 36 days');
    const expiredBoard = await call('/api/board', { token: friend.token });
    assert.notEqual(expiredBoard.body.access, 'full');
    assert.ok(!JSON.stringify(expiredBoard.body).includes('TEST55'));
    assert.ok(!JSON.stringify(expiredBoard.body).includes('TEST03'),
      'fresh signed board must still refuse paid and trial codes after expiry and reveal');
    const expiredExport = await call('/api/dashboard/export', { token: friend.token });
    assert.equal(expiredExport.status, 200);
    assert.equal(expiredExport.body.entitlement, null);
    assert.equal(expiredExport.body.supportThreads.length, 1);

    const deleted = await call('/api/dashboard/account', { method: 'DELETE', token: friend.token });
    assert.equal(deleted.status, 200, JSON.stringify(deleted.body));
    assert.equal(deleted.body.deleted, true);
    assert.equal((await call('/api/dashboard/export', { token: friend.token })).status, 401);
    assert.equal((await call('/api/auth/login', {
      method: 'POST', body: { email: friend.email, password: 'password123' },
    })).status, 401);

    await login(referrer);
    const referrerAfterDelete = await call('/api/referral', { token: referrer.token });
    assert.equal(referrerAfterDelete.body.joined, 1,
      'anonymised referral accounting stays so deletion cannot reset the cap');
    const referrerExport = await call('/api/dashboard/export', { token: referrer.token });
    assert.equal(referrerExport.status, 200);
    assert.ok(!JSON.stringify(referrerExport.body).includes(friend.id),
      'referrer export must not retain the deleted friend identifier');
    assert.ok(!JSON.stringify(referrerExport.body).includes(friend.email));
  } finally {
    await stop();
  }
});
