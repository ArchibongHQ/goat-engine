import { test } from 'node:test';
import assert from 'node:assert/strict';
import { boardBundleFixture, accountSnapshotFixture } from '../fixtures.mjs';
import {
  buildUserDashboard, revealFeelingLuckyCode, supportReverseResponsible,
  EXPORT_SECTIONS, DELETE_VENDOR_QUEUE, TIER_IDS,
} from '../contracts.mjs';
import { createDashboardStore } from '../../user-dashboard/dashboard-core.mjs';

const NOW = Date.parse('2026-12-16T07:00:00.000Z'); // 08:00 WAT
const build = (tierId, overrides) =>
  buildUserDashboard({ bundle: boardBundleFixture(), account: accountSnapshotFixture(tierId, overrides), nowMs: NOW });
const sentinels = () => boardBundleFixture().slips.map((s) => s.code);
const luckySentinel = () => boardBundleFixture().slips.find((s) => s.name === 'feeling-lucky').code;

test('every tier builds all fifteen screens from bundle plus snapshot', () => {
  for (const tierId of TIER_IDS) {
    const out = build(tierId);
    assert.equal(out.ok, true, tierId);
    assert.deepEqual(Object.keys(out.screens).sort(), [
      'accountMenu', 'exportDelete', 'feelingLucky', 'help', 'history',
      'howBillingWorks', 'meters', 'pendingPayment', 'profile', 'reports',
      'responsible', 'settings', 'slipCodes', 'subscription', 'thinkingDepth',
    ]);
    assert.equal(out.scorecard.hitRate, null, 'no invented hit rate');
  }
});

test('tier fencing: codes and bodies only inside the tier, corners top tier only', () => {
  const expectCopyable = {
    // Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value.
    'free-trial': ['odds-3'],
    jjc: ['odds-2', 'odds-3'],
    'obong-owo': ['odds-2', 'odds-3', 'odds-5', 'goal-rush', 'specialist'],
    odogwu: ['odds-2', 'odds-3', 'odds-5', 'goal-rush', 'specialist', 'corners'],
  };
  for (const tierId of TIER_IDS) {
    const out = build(tierId);
    const copyable = out.screens.slipCodes.filter((s) => s.copyable).map((s) => s.id).sort();
    assert.deepEqual(copyable, [...expectCopyable[tierId]].sort(), tierId);
    const corners = out.screens.reports.find((r) => r.id === 'corners');
    assert.equal(corners.status, tierId === 'odogwu' ? 'included' : 'not-in-tier', tierId);
    assert.equal(corners.slipCode === null, tierId !== 'odogwu', tierId);
    for (const r of out.screens.reports) {
      if (!r.included) {
        assert.equal(r.slipCode, null, `${tierId}/${r.id}`);
        assert.equal(r.body, null, `${tierId}/${r.id}`);
        assert.equal(r.legCount, 0, `${tierId}/${r.id}`);
      }
    }
    // Serialised model must not leak any fenced sentinel.
    const json = JSON.stringify(out);
    const allowed = new Set(out.screens.slipCodes.filter((s) => s.copyable).map((s) => s.slipCode));
    for (const code of sentinels()) {
      if (!allowed.has(code)) assert.ok(!json.includes(code), `${tierId} leaked a fenced code`);
    }
  }
});

test('feeling lucky: entitled tiers only, once daily, code never in model', () => {
  for (const tierId of TIER_IDS) {
    const out = build(tierId);
    assert.ok(!JSON.stringify(out).includes(luckySentinel()), tierId);
    const entitled = tierId === 'obong-owo' || tierId === 'odogwu';
    assert.equal(out.screens.feelingLucky.state, entitled ? 'ready' : 'not-in-tier', tierId);
    const reveal = revealFeelingLuckyCode(boardBundleFixture(), accountSnapshotFixture(tierId), NOW);
    assert.equal(reveal.ok, entitled, tierId);
  }
  const claimed = build('odogwu', { feelingLuckyClaimedOn: '2026-12-16' });
  assert.equal(claimed.screens.feelingLucky.state, 'claimed-today');
  assert.equal(revealFeelingLuckyCode(boardBundleFixture(),
    accountSnapshotFixture('odogwu', { feelingLuckyClaimedOn: '2026-12-16' }), NOW).ok, false);
});

test('thinking depth is top tier only and labelled honestly', () => {
  for (const tierId of TIER_IDS) {
    const s = build(tierId).screens.thinkingDepth;
    assert.equal(s.entitled, tierId === 'odogwu', tierId);
    if (tierId !== 'odogwu') { assert.equal(s.thinkingDepth, null); assert.deepEqual(s.options, []); }
  }
  assert.match(build('odogwu').screens.thinkingDepth.label, /does not .* promise a win/);
});

test('meters, profile, subscription, account menu carry decided prices and quotas', () => {
  const jjc = build('jjc').screens;
  assert.equal(jjc.meters.queries.limit, 10);
  assert.equal(jjc.meters.chatDelayMs, 60e3);
  assert.equal(jjc.profile.emailConfirmedBadge, true);
  assert.equal(jjc.profile.telegram.status, 'not-connected');
  const cards = Object.fromEntries(jjc.subscription.tierCards.map((c) => [c.id, c.durations]));
  assert.deepEqual(cards.jjc, [{ days: 1, priceNaira: 200 }]);
  assert.deepEqual(cards['obong-owo'], [{ days: 7, priceNaira: 1899 }, { days: 30, priceNaira: 5999 }]);
  assert.deepEqual(cards.odogwu, [{ days: 1, priceNaira: 599 }, { days: 7, priceNaira: 3499 }, { days: 30, priceNaira: 9999 }]);
  assert.equal(jjc.subscription.payButton.enabled, false, 'no live provider, pay stays gated');
  assert.deepEqual(jjc.accountMenu.items, ['profile', 'upgrade', 'settings', 'help', 'clear-chat', 'sign-out']);
  assert.ok(jjc.accountMenu.meters.every((m) => typeof m.percentUsed === 'number'));
  assert.equal(build('free-trial').screens.help.supportWindow, 'No chat on Free Trial.');
  assert.equal(build('odogwu').screens.help.supportWindow, 'Instant.');
});

test('history counts kinds, newest first; settings round-trip', () => {
  const s = build('jjc').screens;
  assert.deepEqual(s.history.counts, { query: 1, conversion: 1, import: 1 });
  assert.equal(s.history.rows[0].kind, 'import');
  assert.match(s.history.rows[0].atWAT, /WAT$/);
  assert.equal(s.settings.defaultBookmaker, 'SportyBet');
  assert.equal(s.settings.country, 'NG');
});

test('pending payment: confirming is never an error, reference after 2 minutes', () => {
  const started = new Date(NOW - 60e3).toISOString();
  const early = build('jjc', { checkout: { reference: 'fixture-ref', startedAt: started, entitlementActive: false } });
  assert.equal(early.screens.pendingPayment.state, 'confirming');
  assert.equal(early.screens.pendingPayment.reference, null);
  const late = build('jjc', { checkout: { reference: 'fixture-ref', startedAt: new Date(NOW - 3 * 60e3).toISOString(), entitlementActive: false } });
  assert.equal(late.screens.pendingPayment.reference, 'fixture-ref');
  const active = build('jjc', { checkout: { reference: 'fixture-ref', startedAt: started, entitlementActive: true } });
  assert.equal(active.screens.pendingPayment.state, 'active');
  const billing = build('jjc').screens.howBillingWorks;
  assert.equal(billing.autoRenew, false);
  assert.equal(billing.cardStoredByUs, false);
  assert.match(billing.entitlementRule, /signed webhook/);
});

test('invalid bundle or snapshot fails closed, secrets refused', () => {
  const badBundle = boardBundleFixture(); badBundle.engineInternal = true;
  assert.equal(buildUserDashboard({ bundle: badBundle, account: accountSnapshotFixture('jjc'), nowMs: NOW }).ok, false);
  const withSecret = accountSnapshotFixture('jjc', { passwordHash: 'x' });
  assert.equal(buildUserDashboard({ bundle: boardBundleFixture(), account: withSecret, nowMs: NOW }).reason, 'secret_field_refused');
  assert.equal(build('nope').ok, false);
});

test('pause and self-exclusion block board screens, export and delete stay', () => {
  const paused = build('odogwu', { responsible: {
    pausedUntil: new Date(NOW + 864e5).toISOString(), selfExcludedUntil: null,
    limits: { dailyNaira: null, weeklyNaira: null, monthlyNaira: null }, pendingLimitRaise: null } });
  assert.equal(paused.accessBlock, 'paused');
  assert.deepEqual(paused.screens.reports, []);
  assert.deepEqual(paused.screens.slipCodes, []);
  assert.equal(paused.screens.feelingLucky.state, 'paused');
  assert.ok(paused.screens.exportDelete.export.sections.length > 0);
  assert.equal(supportReverseResponsible(accountSnapshotFixture('odogwu', {
    responsible: paused.screens.responsible && { pausedUntil: new Date(NOW + 864e5).toISOString(), selfExcludedUntil: null,
      limits: { dailyNaira: null, weeklyNaira: null, monthlyNaira: null }, pendingLimitRaise: null } }), NOW).ok, false);
});

test('responsible irreversibility in the live store: shorten, reverse, raise', () => {
  let t = NOW;
  const store = createDashboardStore({ now: () => t });
  assert.equal(store.pause({ days: 30 }).ok, true);
  assert.equal(store.pause({ days: 1 }).reason, 'pause_cannot_be_shortened');
  assert.equal(store.accessBlock(), 'paused');
  assert.equal(store.selfExclude({ months: 12, confirm: 'SELF EXCLUDE' }).ok, true);
  assert.equal(store.selfExclude({ months: 6, confirm: 'SELF EXCLUDE' }).reason, 'self_exclusion_cannot_be_shortened');
  assert.equal(store.accessBlock(), 'self_excluded');
  // No reverse method exists on the store at all.
  assert.equal(store.reverseExclusion, undefined);
  assert.equal(store.unpause, undefined);
  // Limits: lower at once, raise waits 24 hours.
  assert.equal(store.setLimits({ dailyNaira: 5000 }).applied, true);
  assert.equal(store.setLimits({ dailyNaira: 1000 }).applied, true);
  const raise = store.setLimits({ dailyNaira: 9000 });
  assert.equal(raise.applied, false);
  assert.equal(store.state.responsible.limits.dailyNaira, 1000, 'old limit holds during cooling');
  assert.equal(store.applyPendingLimitRaise().applied, false);
  t += 25 * 3600e3;
  assert.equal(store.applyPendingLimitRaise().applied, true);
  assert.equal(store.state.responsible.limits.dailyNaira, 9000);
  // Export still works while excluded; support reverse still refuses.
  assert.equal(store.exportData().ok, true);
});

test('export completeness and delete erasure', () => {
  const store = createDashboardStore({ now: () => NOW });
  store.updateProfile({ displayName: 'Fixture Account', email: 'fixture@example.invalid' });
  store.saveSlip({ bookmaker: 'SportyBet', legs: [{ fixture: 'Fixture A v B', market: 'Match result', odds: 1.8 }] });
  const out = store.exportData();
  assert.equal(out.ok, true);
  for (const section of EXPORT_SECTIONS) assert.ok(section in out.export, `export missing ${section}`);
  const json = JSON.stringify(out.export);
  assert.ok(!/password|token|secret/i.test(json.replace('Passwords and session tokens are never included.', '')));
  assert.equal(store.deleteAccount({ confirm: 'no' }).ok, false);
  assert.equal(store.deleteAccount({ confirm: 'DELETE' }).ok, true);
  assert.equal(store.state.profile.email, null);
  assert.deepEqual(store.state.slips, []);
  assert.deepEqual(store.state.history, []);
  assert.equal(store.state.audit.length, 1);
  assert.equal(store.state.audit[0].action, 'account.deleted');
  assert.equal(store.exportData().ok, false, 'export after delete refuses');
  assert.deepEqual(DELETE_VENDOR_QUEUE, ['neon', 'clerk', 'backups']);
});
