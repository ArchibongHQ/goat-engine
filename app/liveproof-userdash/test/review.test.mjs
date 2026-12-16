// Independent reviewer adversarial tests. New coverage only: tier leak,
// Feeling Lucky code leak, exclusion reversal, export secrets.
// Assertions state the safe contract. A failure here names a live bug
// for the owner to fix in src; this file must not be weakened to pass.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { boardBundleFixture, accountSnapshotFixture } from '../fixtures.mjs';
import {
  buildUserDashboard, revealFeelingLuckyCode, supportReverseResponsible,
  validateAccountSnapshot,
} from '../contracts.mjs';
import { createDashboardStore } from '../../user-dashboard/dashboard-core.mjs';

const NOW = Date.parse('2026-12-16T07:00:00.000Z'); // 08:00 WAT
const FUTURE = new Date(NOW + 864e5).toISOString();
const responsible = (pausedUntil, selfExcludedUntil) => ({
  pausedUntil, selfExcludedUntil,
  limits: { dailyNaira: null, weeklyNaira: null, monthlyNaira: null },
  pendingLimitRaise: null,
});
const build = (tierId, overrides, bundle = boardBundleFixture()) =>
  buildUserDashboard({ bundle, account: accountSnapshotFixture(tierId, overrides), nowMs: NOW });
const luckyCode = () =>
  boardBundleFixture().slips.find((s) => s.name === 'feeling-lucky').code;

// --- Tier leak ---

test('review: tier id spoof shapes fail closed, never coerce or throw', () => {
  for (const tierId of [['odogwu'], { toString: () => 'odogwu' }, '__proto__', 'constructor', 'toString', 'ODOGWU', ' odogwu']) {
    let out;
    assert.doesNotThrow(() => { out = build(tierId); }, String(tierId));
    assert.equal(out.ok, false, `tier spoof accepted: ${String(tierId)}`);
    assert.equal(out.screens, undefined, String(tierId));
  }
});

test('review: fenced codes embedded in an entitled report body do not leak', () => {
  const bundle = boardBundleFixture();
  const odds5 = bundle.slips.find((s) => s.name === 'odds-5').code;
  bundle.reports.find((r) => r.title === 'daily-board').body =
    `Fixture body. ${odds5} ${luckyCode()}`;
  const out = build('jjc', undefined, bundle);
  assert.equal(out.ok, true);
  const json = JSON.stringify(out);
  assert.ok(!json.includes(odds5), 'odds-5 code leaked to JJC via report body');
  assert.ok(!json.includes(luckyCode()), 'Feeling Lucky code leaked via report body');
});

test('review: duplicate slip names are rejected, not last-one-wins', () => {
  const bundle = boardBundleFixture();
  bundle.slips.push({
    name: 'odds-2', code: 'REVIEW-DUP-SECOND', totalOdds: 2,
    legs: [{ fixtureId: 'fx-fixture-1', pick: 'Fixture pick one' }],
  });
  const out = build('jjc', undefined, bundle);
  assert.equal(out.ok, false, 'ambiguous duplicate slip name was accepted');
});

test('review: duplicate report titles are rejected, not first-one-wins', () => {
  const bundle = boardBundleFixture();
  bundle.reports.push({ title: 'daily-board', body: 'Review duplicate body.' });
  const out = build('jjc', undefined, bundle);
  assert.equal(out.ok, false, 'ambiguous duplicate report title was accepted');
});

// --- Feeling Lucky code leak ---

test('review: Feeling Lucky reveal refuses while paused or self-excluded', () => {
  for (const r of [responsible(FUTURE, null), responsible(null, FUTURE)]) {
    const account = accountSnapshotFixture('odogwu', { responsible: r });
    const built = buildUserDashboard({ bundle: boardBundleFixture(), account, nowMs: NOW });
    assert.notEqual(built.accessBlock, null);
    const reveal = revealFeelingLuckyCode(boardBundleFixture(), account, NOW);
    assert.equal(reveal.ok, false, 'code revealed during responsible block');
    assert.equal(reveal.code, undefined);
  }
});

test('review: Feeling Lucky reveal validates bundle and account, fails closed', () => {
  const badBundle = boardBundleFixture();
  badBundle.engineInternal = true;
  const cases = [
    () => revealFeelingLuckyCode(badBundle, accountSnapshotFixture('odogwu'), NOW),
    () => revealFeelingLuckyCode(boardBundleFixture(), accountSnapshotFixture('nope'), NOW),
    () => revealFeelingLuckyCode(boardBundleFixture(), null, NOW),
    () => revealFeelingLuckyCode(null, accountSnapshotFixture('odogwu'), NOW),
    () => revealFeelingLuckyCode(boardBundleFixture(),
      accountSnapshotFixture('odogwu', { passwordHash: 'review' }), NOW),
  ];
  for (const fn of cases) {
    let out;
    assert.doesNotThrow(() => { out = fn(); });
    assert.equal(out.ok, false);
    assert.equal(out.code, undefined);
  }
});

test('review: duplicate Feeling Lucky slips never reveal the second code', () => {
  const bundle = boardBundleFixture();
  bundle.slips.push({
    name: 'feeling-lucky', code: 'REVIEW-LUCKY-SECOND', totalOdds: 2,
    legs: [{ fixtureId: 'fx-fixture-1', pick: 'Fixture pick one' }],
  });
  const reveal = revealFeelingLuckyCode(bundle, accountSnapshotFixture('odogwu'), NOW);
  assert.equal(reveal.ok, false, 'duplicate Feeling Lucky slip was accepted');
  assert.notEqual(reveal.code, 'REVIEW-LUCKY-SECOND');
});

test('review: non-canonical claimed-on values cannot replay the daily code', () => {
  for (const claimed of ['2026-12-16T00:00:00.000Z', '16/12/2026', '2026-12-16 ', 20261216]) {
    const account = accountSnapshotFixture('odogwu', { feelingLuckyClaimedOn: claimed });
    const reveal = revealFeelingLuckyCode(boardBundleFixture(), account, NOW);
    assert.equal(reveal.ok, false, `claimed-on shape replayed: ${String(claimed)}`);
  }
});

test('review: claim returned by reveal blocks a second reveal same Lagos day', () => {
  const account = accountSnapshotFixture('odogwu');
  const first = revealFeelingLuckyCode(boardBundleFixture(), account, NOW);
  assert.equal(first.ok, true);
  // Caller obligation: persist claimedOn. With it persisted, replay refuses
  // even late that Lagos day, and a new Lagos day is a fresh claim.
  const claimed = accountSnapshotFixture('odogwu', { feelingLuckyClaimedOn: first.claimedOn });
  assert.equal(revealFeelingLuckyCode(boardBundleFixture(), claimed, NOW + 12 * 3600e3).ok, false);
  const nextLagosDay = Date.parse('2026-12-16T23:30:00.000Z'); // 17 Dec 00:30 WAT
  assert.equal(revealFeelingLuckyCode(boardBundleFixture(), claimed, nextLagosDay).ok, true);
});

// --- Exclusion reversal ---

test('review: malformed exclusion dates fail closed, never throw or unblock', () => {
  for (const bad of ['garbage', '2026-13-99', 123, {}, true, [FUTURE]]) {
    const account = accountSnapshotFixture('odogwu', { responsible: responsible(null, bad) });
    let out;
    assert.doesNotThrow(() => {
      out = buildUserDashboard({ bundle: boardBundleFixture(), account, nowMs: NOW });
    }, String(bad));
    assert.equal(out.ok, false, `malformed selfExcludedUntil accepted: ${String(bad)}`);
    let reverse;
    assert.doesNotThrow(() => { reverse = supportReverseResponsible(account, NOW); });
    assert.equal(reverse.ok, false, `support reverse opened on malformed date: ${String(bad)}`);
  }
});

test('review: missing responsible, telegram, or balance sections fail closed', () => {
  for (const key of ['responsible', 'telegram', 'researchBalance']) {
    const account = accountSnapshotFixture('jjc');
    delete account[key];
    let out;
    assert.doesNotThrow(() => {
      out = buildUserDashboard({ bundle: boardBundleFixture(), account, nowMs: NOW });
    }, key);
    assert.equal(out.ok, false, `missing ${key} was accepted`);
  }
  const badHistory = accountSnapshotFixture('jjc', { history: [null] });
  assert.equal(validateAccountSnapshot(badHistory).ok, false);
});

test('review: mixed limit patch lowers at once while the raise cools', () => {
  const store = createDashboardStore({ now: () => NOW });
  store.setLimits({ dailyNaira: 1000, weeklyNaira: 5000 });
  const out = store.setLimits({ dailyNaira: 2000, weeklyNaira: 3000 });
  assert.equal(out.applied, false, 'raise must wait');
  assert.equal(store.state.responsible.limits.dailyNaira, 1000, 'old daily holds');
  assert.equal(store.state.responsible.limits.weeklyNaira, 3000,
    'lowering weekly must apply at once, not wait with the raise');
});

test('review: spend check rejects spoofed period keys', () => {
  const store = createDashboardStore({ now: () => NOW });
  store.setLimits({ dailyNaira: 1000 });
  for (const period of ['__proto__', 'constructor', 'toString', 'daily', null]) {
    const out = store.checkSpend(999999, period);
    assert.equal(out.ok, false, `spoofed period accepted: ${String(period)}`);
    assert.notEqual(out.allowed, true);
  }
});

test('review: deleted account cannot be revived through tier preview', () => {
  const store = createDashboardStore({ now: () => NOW });
  store.selfExclude({ months: 12, confirm: 'SELF EXCLUDE' });
  assert.equal(store.deleteAccount({ confirm: 'DELETE' }).ok, true);
  assert.equal(store.setTier('odogwu').ok, false, 'setTier revived a deleted account');
  assert.equal(store.accessBlock(), 'account_deleted');
  assert.equal(store.exportData().ok, false);
  assert.equal(store.pause({ days: 1 }).ok, false);
});

// --- Export and snapshot secrets ---

test('review: nested secret fields never ride into the screen model', () => {
  const cases = [
    { history: [{ id: 'h1', kind: 'query', at: '2026-12-16T06:00:00.000Z', summary: 'x', sessionToken: 'REVIEW-LEAK-HISTORY' }] },
    { settings: { country: 'NG', defaultBookmaker: 'SportyBet', language: 'en', notifications: { boardAlerts: true, apiKey: 'REVIEW-LEAK-SETTINGS' }, thinkingDepth: 'standard', mode: 'story-first' } },
    { responsible: { ...responsible(null, null), pendingLimitRaise: { limits: { dailyNaira: 1 }, appliesAt: FUTURE, secret: 'REVIEW-LEAK-PENDING' } } },
    { responsible: { pausedUntil: null, selfExcludedUntil: null, limits: { dailyNaira: 1, token: 'REVIEW-LEAK-LIMITS' }, pendingLimitRaise: null } },
    { Password: 'REVIEW-LEAK-CASE', PASSWORDHASH: 'REVIEW-LEAK-CASE2' },
  ];
  for (const overrides of cases) {
    const out = build('jjc', overrides);
    const json = JSON.stringify(out);
    assert.ok(!json.includes('REVIEW-LEAK'), `nested secret leaked: ${json.slice(0, 120)}`);
  }
});

test('review: export strips secret-shaped fields from slips and scored rows', () => {
  const store = createDashboardStore({ now: () => NOW });
  store.saveSlip({
    bookmaker: 'SportyBet',
    legs: [{ fixture: 'Fixture A v B', market: 'Match result', odds: 1.8, sessionToken: 'REVIEW-EXPORT-SLIP' }],
  });
  store.addScored({ claimedConfidence: 50, won: true, apiKey: 'REVIEW-EXPORT-SCORED' });
  const link = store.telegramLinkStart();
  const json = JSON.stringify(store.exportData().export);
  assert.ok(!json.includes('REVIEW-EXPORT-SLIP'), 'slip leg secret exported');
  assert.ok(!json.includes('REVIEW-EXPORT-SCORED'), 'scored row secret exported');
  assert.ok(!json.includes(link.linkCode), 'pending telegram link code exported');
});

test('review: screen model is a snapshot, later account mutation cannot rewrite it', () => {
  const account = accountSnapshotFixture('jjc', {
    responsible: {
      ...responsible(null, null),
      pendingLimitRaise: { limits: { dailyNaira: 9000 }, appliesAt: FUTURE },
    },
  });
  const out = buildUserDashboard({ bundle: boardBundleFixture(), account, nowMs: NOW });
  assert.equal(out.ok, true);
  account.responsible.pendingLimitRaise.limits.dailyNaira = 1;
  account.responsible.pendingLimitRaise.secret = 'REVIEW-ALIAS-LEAK';
  assert.equal(out.screens.responsible.pendingLimitRaise.limits.dailyNaira, 9000);
  assert.ok(!JSON.stringify(out).includes('REVIEW-ALIAS-LEAK'));
});
