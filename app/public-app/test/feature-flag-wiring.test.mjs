// Feature flags persist in admin and enforce in the user app.
// Separate file from kill switches, read fresh per gated request,
// fail closed on a corrupt file. Kill switch beats flag. Payment
// webhooks stay open so paid grants land.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import {
  FLAG_DEFAULTS, readFeatureFlags, writeFeatureFlag, isFlagEnabled,
} from '../../support/src/feature-flags.mjs';
import { writeKillSwitch } from '../../support/src/kill-switches.mjs';

const SECRET = 'local-placeholder-webhook-secret';
const sign512 = (raw) => createHmac('sha512', SECRET).update(raw).digest('hex');
const ON = { enabled: true, owner: 'ops-owner', expiresAt: '2027-06-01T00:00:00.000Z', cohort: 'all', rolloutPercent: 100 };
const OFF = { ...ON, enabled: false, cohort: 'dark', rolloutPercent: 0 };

function harness(env = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'feature-flag-'));
  const flagPath = join(dir, 'flags.json');
  const killPath = join(dir, 'switches.json');
  const server = createApp({
    now: () => new Date('2026-12-19T12:00:00Z'), boardDir: '/nonexistent',
    env: { GOAT_FEATURE_FLAGS_PATH: flagPath, GOAT_KILL_SWITCH_PATH: killPath, ...env },
  });
  return {
    server, flagPath, killPath,
    set: (name, record) => writeFeatureFlag(flagPath, name, record),
    async start() {
      await new Promise((r) => server.listen(0, '127.0.0.1', r));
      this.base = `http://127.0.0.1:${server.address().port}`;
      return this.base;
    },
  };
}
const post = async (base, path, body, token, headers = {}) => {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
    body: typeof body === 'string' ? body : JSON.stringify(body || {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
async function user(base, email) {
  const r = await post(base, '/api/auth/register',
    { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.ok(r.body.token, JSON.stringify(r.body));
  return r.body;
}

test('missing file: six built flags on, three dark off, unknown off', () => {
  const state = readFeatureFlags(join(tmpdir(), 'no-such-flag-file.json'));
  for (const name of ['conversion', 'llm-chat', 'challenge', 'code-hub', 'loyalty', 'payments']) {
    assert.equal(isFlagEnabled(state, name, {}), true, `${name} guest on at all 100`);
    assert.equal(FLAG_DEFAULTS[name].enabled, true, name);
  }
  for (const name of ['telegram-parity', 'corners-shadow', 'feeling-lucky']) {
    assert.equal(isFlagEnabled(state, name, { userId: 'u1' }), false, name);
  }
  assert.equal(isFlagEnabled(state, 'nope', { userId: 'u1' }), false);
});

test('evaluation: expiry, beta, founding, guest and stable rollout', () => {
  const dir = mkdtempSync(join(tmpdir(), 'feature-flag-unit-'));
  const path = join(dir, 'flags.json');
  const at = (record, caller) => {
    writeFeatureFlag(path, 'challenge', record);
    return isFlagEnabled(readFeatureFlags(path), 'challenge',
      { now: new Date('2026-12-19T12:00:00Z'), ...caller });
  };
  assert.equal(at({ ...ON, expiresAt: '2026-12-01T00:00:00.000Z' }, { userId: 'u1' }), false, 'expired off');
  assert.equal(at({ ...ON, cohort: 'beta' }, { userId: 'u1', founding: true }), false, 'beta has no source yet');
  assert.equal(at({ ...ON, cohort: 'founding-first' }, { userId: 'u1', founding: true }), true);
  assert.equal(at({ ...ON, cohort: 'founding-first' }, { userId: 'u1', founding: false }), false);
  assert.equal(at({ ...ON, rolloutPercent: 50 }, {}), false, 'guest needs all and 100');
  assert.equal(at(ON, {}), true);
  // Rollout is stable per user and raising it only adds callers.
  let seenOn = false;
  for (let pct = 0; pct <= 100; pct += 5) {
    const on = at({ ...ON, rolloutPercent: pct }, { userId: 'stable-user' });
    assert.equal(on, at({ ...ON, rolloutPercent: pct }, { userId: 'stable-user' }));
    if (seenOn) assert.equal(on, true, `still on at ${pct}`);
    seenOn = seenOn || on;
  }
  assert.equal(seenOn, true);
});

test('gated routes refuse 503 feature_off, reads stay open, no side effects', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'gated@example.com');
    for (const name of ['conversion', 'llm-chat', 'challenge', 'code-hub', 'loyalty', 'payments']) h.set(name, OFF);
    const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
    const cases = [
      ['/api/payments/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token, 'payments'],
      ['/api/billing/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token, 'payments'],
      ['/api/challenge/submit', { tier: 'jjc', legs: [
        { eventId: 'e1', selection: 'Home win', odds: 2.5, kickoffAt },
        { eventId: 'e2', selection: 'Over 1.5', odds: 2.4, kickoffAt }] }, u.token, 'challenge'],
      ['/api/code-hub', { bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123', legs: 3, totalOdds: 3.1 }, u.token, 'code-hub'],
      ['/api/rewards/earn', { action: 'daily_checkin', idempotencyKey: 'k1' }, u.token, 'loyalty'],
      ['/api/rewards/redeem', { itemId: 'x', idempotencyKey: 'k2' }, u.token, 'loyalty'],
      ['/api/convert/guest', { idempotencyKey: 'g1', targetBookmaker: 'Betway', legs: [] }, null, 'conversion'],
      ['/api/convert/fan-out', { targetBookmakers: ['Betway'], legs: [] }, u.token, 'conversion'],
      ['/api/convert/fan-out/job', { targetBookmakers: ['Betway'], legs: [] }, u.token, 'conversion'],
      ['/api/chat', { message: 'analyse this' }, u.token, 'llm-chat'],
    ];
    for (const [path, body, token, flag] of cases) {
      const r = await post(base, path, body, token);
      assert.equal(r.status, 503, `${path} ${JSON.stringify(r.body)}`);
      assert.equal(r.body.error, 'feature_off', path);
      assert.equal(r.body.flag, flag, path);
    }
    assert.equal(h.server.goat.db.data.checkouts.length, 0);
    assert.equal(h.server.goat.db.data.chatJobs.length, 0);
    for (const path of ['/api/code-hub', '/api/challenge/leaderboard', '/api/rewards', '/api/convert/guest']) {
      assert.equal((await fetch(base + path)).status, 200, `${path} read stays open`);
    }
    const account = await fetch(base + '/api/rewards/account',
      { headers: { authorization: `Bearer ${u.token}` } });
    assert.equal(account.status, 200, 'points stay visible');
  } finally { h.server.close(); }
});

test('flag on serves, GET /api/flags returns booleans only', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'on@example.com');
    const co = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    assert.equal(co.status, 201, JSON.stringify(co.body));
    const flags = await (await fetch(base + '/api/flags',
      { headers: { authorization: `Bearer ${u.token}` } })).json();
    assert.equal(flags.ok, true);
    assert.equal(Object.keys(flags.flags).length, 9);
    assert.ok(Object.values(flags.flags).every((v) => typeof v === 'boolean'));
    assert.equal(flags.flags.payments, true);
    assert.equal(flags.flags['feeling-lucky'], false);
    assert.equal(JSON.stringify(flags).includes('owner'), false);
    assert.equal(JSON.stringify(flags).includes('cohort'), false);
    h.set('payments', OFF);
    const guest = await (await fetch(base + '/api/flags')).json();
    assert.equal(guest.flags.payments, false, 'rollback lands on next request');
  } finally { h.server.close(); }
});

test('founding-first admits founding member, refuses non-member', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'founding@example.com');
    h.set('challenge', { ...ON, cohort: 'founding-first' });
    const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
    const body = { tier: 'jjc', legs: [
      { eventId: 'e1', selection: 'Home win', odds: 2.5, kickoffAt },
      { eventId: 'e2', selection: 'Over 1.5', odds: 2.4, kickoffAt }] };
    assert.equal((await post(base, '/api/challenge/submit', body, u.token)).status, 503);
    h.server.goat.db.data.founding.push({ userId: u.user.id, seq: 1 });
    const r = await post(base, '/api/challenge/submit', body, u.token);
    assert.notEqual(r.body.error, 'feature_off', JSON.stringify(r.body));
  } finally { h.server.close(); }
});

test('payments flag off: signed webhook still grants', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'hook@example.com');
    const open = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    const { reference, amountMinor } = open.body.checkout;
    h.set('payments', OFF);
    const raw = JSON.stringify({ id: 'evt_flag_1', type: 'charge.success',
      status: 'success', reference, amountMinor, currency: 'NGN' });
    const hook = await post(base, '/api/payments/webhook', raw, null,
      { 'x-local-signature': sign512(raw) });
    assert.equal(hook.status, 200, JSON.stringify(hook.body));
    assert.equal(hook.body.entitlementGranted, true);
  } finally { h.server.close(); }
});

test('telegram parity: secret check before flag answer', async () => {
  const h = harness(); const base = await h.start();
  try {
    const anon = await fetch(base + '/api/telegram/parity?telegramId=1');
    assert.equal(anon.status, 401);
    const authed = await fetch(base + '/api/telegram/parity?telegramId=1',
      { headers: { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' } });
    assert.equal(authed.status, 503, 'dark by default after secret passes');
    assert.equal((await authed.json()).error, 'feature_off');
  } finally { h.server.close(); }
});

test('kill engaged plus flag on answers surface_stopped, not feature_off', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'precedence@example.com');
    writeKillSwitch(h.killPath, 'feature:payments', true, { updatedBy: 'test', reason: 'drill' });
    const r = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    assert.equal(r.status, 503);
    assert.equal(r.body.error, 'surface_stopped');
  } finally { h.server.close(); }
});

test('corrupt flag file fails closed on gated routes and /api/flags', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'corrupt-flag@example.com');
    writeFileSync(h.flagPath, '{not json');
    const co = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    assert.equal(co.status, 503);
    assert.equal(co.body.error, 'feature_off');
    const flags = await (await fetch(base + '/api/flags')).json();
    assert.ok(Object.values(flags.flags).every((v) => v === false));
    assert.equal(readFeatureFlags(h.flagPath).corrupt, true);
  } finally { h.server.close(); }
});
