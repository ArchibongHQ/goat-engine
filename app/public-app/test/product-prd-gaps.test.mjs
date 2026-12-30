// Product PRD gaps, 17 Dec 2026 decisions 41 to 48: trial Steady 2
// and Banker once, referral give 3 get 3, founding badge and price
// lock, cancellation hard wall, live scores AI search shape,
// conversion fan-out shape. Localhost proof only, stays BUILT.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { normalizeAiSearchScores, createProduct } from '../product.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-product-'));
// Lane742: the 3 odds slip carries its generation and leg tuples,
// as a real board document must, so board-feed can bind the B8
// claim identity. Without them the coded day reads identity
// unbound and the reveal correctly refuses without consuming.
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-18',
  generation_id: 'gen-2026-12-18-fixture',
  codes: { 'Steady 2': 'TEST22', 'Banker Treble': 'TEST23', '3 odds': 'TEST03' },
  slips: [
    { category: 'steady_2', display_name: 'Steady 2', code: 'TEST22', legs: 2, combined_odds: 2.4 },
    { category: 'banker_treble', display_name: 'Banker Treble', code: 'TEST23', legs: 3, combined_odds: 3.1 },
    { category: 'three_odds', display_name: '3 odds', code: 'TEST03', combined_odds: 3.1,
      legs: [
        { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
        { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' },
        { eventId: 'sr:match:3', market: 'Home Win', specifier: '', outcome: 'Home' },
      ] },
    { category: 'three_odds_enhanced', display_name: '3.0 Odds Enhanced', code: 'TEST33', legs: 3, combined_odds: 3.2 },
  ],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-18', verdicts: [] }));

// Test-change-reason: trial rebound to Peter four steps. The trial
// starts on 17 December and the first coded board is dated the next
// day, 18 December, as the governing next-day rule requires.

let server, base;
let clockMs = Date.parse('2026-12-17T10:00:00+01:00');
before(async () => {
  // Lane759: pin the app clock to the signup day before the fixture
  // board date so the date guard sees a next-day coded board.
  server = createApp({ env: {}, boardDir: dir,
    now: () => new Date(clockMs) });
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
const register = async (email) => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: email || `p${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201);
  return r.body.token;
};
// Sessions expire after 12 hours and idle time, so a next-day read
// signs in again the way a real subscriber does the next morning.
const signIn = async (email) => {
  const r = await call('/api/auth/login', { method: 'POST',
    body: { email, password: 'password123' } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
};
const pay = async (token) => {
  const co = await call('/api/payments/checkout', { method: 'POST', token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  assert.equal(co.status, 201, JSON.stringify(co.body));
  const sim = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: co.body.checkout.reference } });
  assert.equal(sim.status, 200, JSON.stringify(sim.body));
};

// Test-change-reason: trial rebound to Peter four steps. The trial
// starts on the signup day, the next day board sends the 3 odds code
// once, it stays visible for 24 hours, then it is gone for good.
test('trial: once, 1 day, no card, no chat, 3 odds code one time only', async () => {
  const email = 'p-trial-once@example.com';
  let token = await register(email);
  const anon = await call('/api/board');
  assert.equal(anon.body.access, 'summary');
  assert.ok(!JSON.stringify(anon.body).includes('TEST03'));
  const start = await call('/api/trial/start', { method: 'POST', token, body: {} });
  assert.equal(start.status, 201);
  assert.equal(start.body.trial.cardRequired, false);
  assert.equal(start.body.trial.chat, false);
  assert.equal(start.body.trial.fullBoard, false);
  assert.equal(start.body.trial.expiresAt - start.body.trial.startedAt, 24 * 3600e3);
  assert.ok(!JSON.stringify(start.body).includes('TEST03'), 'no code at trial start');
  assert.ok(!JSON.stringify(start.body).includes('TEST22'));
  const again = await call('/api/trial/start', { method: 'POST', token, body: {} });
  assert.equal(again.status, 422);
  assert.equal(again.body.reason, 'trial_already_used');
  const sameDay = await call('/api/board', { token });
  assert.deepEqual(sameDay.body.slips, [], 'no code on signup day');
  clockMs = Date.parse('2026-12-18T09:00:00+01:00');
  token = await signIn(email);
  const board = await call('/api/board', { token });
  assert.equal(board.body.access, 'summary');
  assert.equal(board.body.tier, 'free-trial');
  assert.deepEqual(board.body.slips.map((x) => x.code), ['TEST03'], JSON.stringify([board.body.tier,board.body.access,board.body.freeTrialRevealState,board.body.date]));
  assert.ok(!JSON.stringify(board.body).includes('TEST22'));
  assert.ok(!JSON.stringify(board.body).includes('TEST23'));
  assert.ok(!JSON.stringify(board.body).includes('TEST33'));
  const second = await call('/api/board', { token });
  assert.deepEqual(second.body.slips.map((x) => x.code), ['TEST03'],
    'visible for 24 hours after it is sent');
  const dashVisible = await call('/api/dashboard', { token });
  assert.ok(JSON.stringify(dashVisible.body).includes('TEST03'),
    'dashboard shows it inside the 24 hour window');
  clockMs = Date.parse('2026-12-19T10:00:01+01:00');
  token = await signIn(email);
  const third = await call('/api/board', { token });
  assert.deepEqual(third.body.slips, []);
  assert.equal(third.body.freeTrialRevealState, 'already-revealed');
  assert.ok(!JSON.stringify(third.body).includes('TEST03'), 'code must not show after 24 hours');
  const dash = await call('/api/dashboard', { token });
  assert.ok(!JSON.stringify(dash.body).includes('TEST03'), 'dashboard must not show it again');
  const chat = await call('/api/chat', { method: 'POST', token, body: { message: 'hi' } });
  assert.notEqual(chat.body.reply?.includes('TEST03'), true);
  clockMs = Date.parse('2026-12-17T10:00:00+01:00');
});

test('referral: give 3 get 3, self and repeat claims refused, page sells benefits', async () => {
  const a = await register();
  const b = await register();
  const mine = await call('/api/referral', { token: a });
  assert.equal(mine.body.giveDays, 3);
  assert.equal(mine.body.getDays, 3);
  assert.match(mine.body.link, /^\/referral\?ref=REF-/);
  const self = await call('/api/referral/claim', { method: 'POST', token: a,
    body: { code: mine.body.code } });
  assert.equal(self.body.reason, 'referral_self_claim');
  const claim = await call('/api/referral/claim', { method: 'POST', token: b,
    body: { code: mine.body.code } });
  assert.equal(claim.status, 200);
  assert.equal(claim.body.status, 'pending_first_paid_pass');
  assert.equal(claim.body.giveDays, 0);
  assert.equal(claim.body.getDays, 0);
  const beforePay = await call('/api/payments/entitlement', { token: b });
  assert.equal(beforePay.body.entitlement, null);
  await pay(b);
  const entB = await call('/api/payments/entitlement', { token: b });
  assert.equal(entB.body.entitlement.tier, 'odogwu');
  assert.equal(entB.body.entitlement.expiresAt - entB.body.entitlement.grantedAt,
    33 * 24 * 3600e3);
  const entA = await call('/api/payments/entitlement', { token: a });
  assert.equal(entA.body.entitlement.source, 'referral');
  assert.equal(entA.body.entitlement.tier, 'jjc');
  const repeat = await call('/api/referral/claim', { method: 'POST', token: b,
    body: { code: mine.body.code } });
  assert.equal(repeat.body.reason, 'referral_already_claimed');
  const after1 = await call('/api/referral', { token: a });
  assert.equal(after1.body.joined, 1);
  assert.equal(after1.body.pending, 0);
  assert.equal(after1.body.daysEarned, 3);
  const page = await (await fetch(base + '/referral')).text();
  assert.match(page, /Give 3 days, get 3 days/);
  assert.match(page, /first paid pass/);
  assert.ok(!page.includes('\u2014'));
});

test('founding: first paid members get badge and locked price snapshot, idempotent', async () => {
  const token = await register();
  const before1 = await call('/api/founding', { token });
  assert.equal(before1.body.founding, false);
  await pay(token);
  const f = await call('/api/founding', { token });
  assert.equal(f.body.founding, true);
  assert.equal(f.body.badge, 'Founding member');
  assert.equal(f.body.priceLock.odogwu[2].naira, 9999);
  const again = await call('/api/founding', { token });
  assert.equal(again.body.seq, f.body.seq);
  const me = await call('/api/auth/me', { token });
  assert.equal(me.body.founding.founding, true);
});

test('cancellation hard wall: no self-serve cancel, thread opened, pass untouched', async () => {
  const token = await register();
  await pay(token);
  const info = await call('/api/billing/cancel-info');
  assert.equal(info.body.selfServeCancel, false);
  assert.match(info.body.faq, /How to cancel/);
  const r = await call('/api/billing/cancel', { method: 'POST', token, body: {} });
  assert.equal(r.status, 403);
  assert.equal(r.body.hardWall, true);
  assert.equal(r.body.entitlementChanged, false);
  assert.equal(r.body.thread.status, 'pending');
  assert.match(r.body.thread.reference, /^SUP-[0-9A-F]{6}$/);
  const ent = await call('/api/payments/entitlement', { token });
  assert.equal(ent.body.entitlement.tier, 'odogwu');
  const page = await (await fetch(base + '/cancel')).text();
  assert.match(page, /How to cancel/);
});

test('live scores: honest AI search shape, unverifiable rows drop, stale labelled', async () => {
  const r = await call('/api/live-scores');
  assert.equal(r.body.source, 'ai_search');
  assert.equal(r.body.licensedFeed, false);
  assert.deepEqual(r.body.scores, []);
  const now = Date.parse('2026-12-17T20:00:00Z');
  const out = normalizeAiSearchScores([
    { home: 'A', away: 'B', homeGoals: 1, awayGoals: 0, minute: 55,
      sourceUrl: 'https://example.com/match', observedAt: '2026-12-17T19:59:00Z' },
    { home: 'C', away: 'D', homeGoals: 2, awayGoals: 2,
      sourceUrl: 'https://example.com/old', observedAt: '2026-12-17T19:00:00Z' },
    { home: 'E', away: 'F', homeGoals: 1, awayGoals: 0, observedAt: '2026-12-17T19:59:00Z' },
    { home: 'G', away: 'H', homeGoals: '1', awayGoals: 0,
      sourceUrl: 'https://example.com/x', observedAt: '2026-12-17T19:59:00Z' },
  ], now);
  assert.equal(out.scores.length, 2);
  assert.equal(out.dropped, 2);
  assert.equal(out.scores[0].stale, false);
  assert.equal(out.scores[1].stale, true);
});

test('conversion fan-out: per-direction outcomes, Betway refused, code never minted', async () => {
  const free = await register();
  const denied = await call('/api/convert/fan-out', { method: 'POST', token: free,
    body: { legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] } });
  assert.equal(denied.body.reason, 'tier_cannot_convert');
  const token = await register();
  await pay(token);
  const r = await call('/api/convert/fan-out', { method: 'POST', token,
    body: { idempotencyKey: 'fan-1',
      legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.code, null);
  assert.equal(r.body.quotaCharged, 1);
  assert.equal(r.body.directions.length, 8);
  assert.equal(r.body.directions.find((d) => d.targetBookmaker === 'Betway').status, 'refused');
  assert.ok(r.body.directions.every((d) => d.code === null));
  assert.match(r.body.label, /SportyBet is the source/);
  assert.match(r.body.label, /0 live routes are proven/);
  const unknown = await call('/api/convert/fan-out', { method: 'POST', token,
    body: { targetBookmakers: ['NopeBet'],
      legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] } });
  assert.equal(unknown.body.reason, 'unknown_bookmaker');
});

// Test-change-reason: trial rebound to Peter four steps. The empty
// board is the next-day board after signup, so it is an empty day
// that sends nothing and does not consume the one-time code. A sent
// code stays visible for 24 hours, then is gone for good.
test('trial: empty 3 odds day does not consume the one time reveal', () => {
  const db = { data: { trials: [], entitlements: [] }, save() {}, audit() {} };
  const legs = [{ eventId: 'sr:match:1', market: 'Total Goals',
    specifier: '1.5', outcome: 'Over 1.5' }];
  const codedDay = { status: 'published', date: '2026-12-21',
    generationId: 'gen-2026-12-21',
    freeTrialSlip: { category: 'three_odds', code: 'TEST03', legs,
      combinedOdds: 3.1 } };
  let clock = Date.parse('2026-12-20T10:00:00+01:00');
  const product = createProduct({ db, prices: {}, now: () => clock,
    getBoard: () => ({ status: 'published', date: '2026-12-21',
      generationId: 'gen-2026-12-21', freeTrialSlip: null }) });
  assert.equal(product.startTrial('u1').ok, true);
  clock = Date.parse('2026-12-21T10:00:00+01:00');
  const empty = product.revealFreeTrialCode('u1',
    { status: 'published', date: '2026-12-21', generationId: 'gen-2026-12-21',
      freeTrialSlip: { category: 'three_odds', code: null } });
  assert.deepEqual(empty,
    { slip: null, state: 'empty-today', reason: 'three_odds_empty' });
  const revealed = product.revealFreeTrialCode('u1', codedDay);
  assert.equal(revealed.state, 'revealed');
  assert.ok(revealed.slip.code === 'TEST03');
  const again = product.revealFreeTrialCode('u1', codedDay);
  assert.equal(again.state, 'revealed', 'code stays visible for 24 hours');
  assert.equal(again.slip.code, 'TEST03');
  clock = Date.parse('2026-12-22T10:00:01+01:00');
  const gone = product.revealFreeTrialCode('u1', codedDay);
  assert.deepEqual(gone,
    { slip: null, state: 'already-revealed', reason: 'already_revealed' });
});
