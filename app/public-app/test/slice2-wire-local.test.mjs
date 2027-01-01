import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { writeFeatureFlag } from '../../support/src/feature-flags.mjs';

import { loadBoard, boardForTier } from '../board-feed.mjs';
import { createVendorClients } from '../vendors.mjs';
import { vendorTestEvents } from '../vendor-test-events.mjs';
import { dispatchCommand } from '../../bot/src/commands.js';

const dir = mkdtempSync(join(tmpdir(), 'goat-slice2-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: '2026-12-16', codes: { 'Steady 2': 'ABC123' },
  slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'ABC123', legs: 2, combined_odds: 2.4 }],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-16',
  verdicts: [{ eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05, rationale: 'data backed' }],
}));
writeFileSync(join(dir, 'feeling_lucky.json'), JSON.stringify({
  date: '2026-12-16', total_odds: 1.82, qualifying_legs: 1,
  legs: [{ home: 'Gimnastic Manresa CF', away: 'SD Huesca', league: 'U19', market: 'Home O/U', outcome: 'Over 1.5', odds: 1.82, confidence: 73, rationale: 'edge' }],
}));
writeFileSync(join(dir, 'feeling_lucky_code.json'), JSON.stringify({ date: '2026-12-16', code: 'TESTFL', totalOdds: 1.82, booked: 1 }));

const flagDir = mkdtempSync(join(tmpdir(), 'goat-flags-'));
const flagPath = join(flagDir, 'flags.json');
// Telegram parity defaults dark; this suite exercises the surface,
// so it turns the flag on the way admin would.
writeFeatureFlag(flagPath, 'telegram-parity', { enabled: true, owner: 'ops-owner',
  expiresAt: '2027-06-01T00:00:00.000Z', cohort: 'all', rolloutPercent: 100 });
async function withApp(fn, env = {}) {
  const server = createApp({ env: { GOAT_FEATURE_FLAGS_PATH: flagPath, ...env }, boardDir: dir, now: () => new Date('2026-12-16T12:00:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}
const post = async (base, path, body, token, headers = {}) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers }, body: JSON.stringify(body || {}) });
  return { status: r.status, body: await r.json() };
};
const get = async (base, path, token, headers = {}) => {
  const r = await fetch(base + path, { headers: { ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers } });
  return { status: r.status, body: await r.json() };
};
async function paidUser(base, email) {
  const reg = await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  const token = reg.body.token;
  const co = await post(base, '/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' }, token);
  await post(base, '/api/payments/simulate-success', { reference: co.body.checkout.reference });
  return token;
}

// Test-change-reason: Feeling Lucky WhatsApp-only hold supersedes in-app wiring; code never served in app.
test('board bundle Feeling Lucky is WhatsApp only, code never served', () => {
  const b = loadBoard({ dir });
  assert.equal(b.feelingLucky.status, 'whatsapp_only'); assert.equal(b.feelingLucky.code, null); assert.equal(b.feelingLucky.legs.length, 0);
  const free = boardForTier(b, 'free-trial');
  assert.equal(free.feelingLucky.code, null);
  assert.equal(free.feelingLucky.status, 'whatsapp_only');
  const paid = boardForTier(b, 'odogwu');
  assert.equal(paid.feelingLucky.status, 'whatsapp_only');
  assert.equal(paid.feelingLucky.code, null);
});

test('dashboard serves real bundle: reports, slips copy data, feeling lucky, history, profile, meters', async () => {
  await withApp(async (base) => {
    const token = await paidUser(base, 'dash2@example.com');
    await post(base, '/api/chat', { message: 'hello' }, token);
    const d = (await get(base, '/api/dashboard', token)).body;
    assert.equal(d.reports.status, 'published');
    assert.equal(d.reports.date, '2026-12-16');
    assert.equal(d.reports.counts.fixtures, 1);
    // All 63 emitted rows serve paid in contract order; steady_2
    // displays as Double Pick and is found by category, not index.
    assert.equal(d.board51.length, 51);
    assert.equal(d.board63.length, 63);
    const doublePick = d.slips.find((s) => s.category === 'steady_2');
    assert.equal(doublePick.name, 'Double Pick');
    assert.equal(doublePick.code, 'ABC123');
    assert.match(doublePick.loadUrl, /shareCode=ABC123/);
    assert.equal(d.feelingLucky.status, 'whatsapp_only'); assert.equal(d.feelingLucky.code, null);
    assert.ok(!JSON.stringify(d).includes('TESTFL'), 'Feeling Lucky code leaked to dashboard');
    assert.equal(d.profile.telegram.linked, false);
    assert.equal(d.profile.emailConfirmed, false);
    assert.equal(d.subscription.meters.queries.used, 1);
    assert.ok(d.history.queries.length >= 1);
    assert.ok(Array.isArray(d.history.conversions));
    assert.ok(Array.isArray(d.history.imports));
    assert.equal(d.history.checkouts.length, 1);
    // Test-change-reason: the CSP split (B26) moved page script from
    // index.html to /app.js, so read both served surfaces. Same assertions.
    const html = await (await fetch(base + '/dashboard')).text()
      + await (await fetch(base + '/app.js')).text();
    assert.match(html, /Copy code/);
    assert.doesNotMatch(html, /feelingLucky\.note/);
  });
});

test('free trial dashboard gets summary, no slip or feeling lucky code', async () => {
  await withApp(async (base) => {
    const reg = await post(base, '/api/auth/register', { email: 'free2@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
    const d = (await get(base, '/api/dashboard', reg.body.token)).body;
    assert.equal(d.reports.access, 'summary');
    assert.deepEqual(d.slips, []);
    assert.equal(d.feelingLucky.code, null);
    assert.equal(d.reports.freeTrialPick, null); // Test-change-reason: Peter's correction of 20 Dec 2026, no free pick value.
  });
});

test('telegram parity: link, same plan quota history, wrong user rejected, unlink and relink', async () => {
  await withApp(async (base) => {
    const token = await paidUser(base, 'tg@example.com');
    await post(base, '/api/chat', { message: 'hello' }, token);
    // Test-change-reason: SEC-014 retired the caller-supplied
    // identifier redeem; linking proves Telegram control through
    // the bot code flow.
    const linkViaBot = async (updateId) => {
      const start = await post(base, '/api/telegram/link-start', {}, token);
      assert.equal(start.status, 200, JSON.stringify(start.body));
      const hook = await post(base, '/api/telegram/webhook',
        { update_id: updateId, message: { message_id: updateId,
          text: `/link ${start.body.linkCode}`,
          from: { id: 4242, username: 'parity' },
          chat: { id: 4242, type: 'private' } } },
        null, { 'x-telegram-bot-api-secret-token': 'local-placeholder-webhook-secret' });
      assert.equal(hook.status, 200, JSON.stringify(hook.body));
    };
    await linkViaBot(88001);
    const parity = await get(base, '/api/telegram/parity?telegramId=4242', null, { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' });
    assert.equal(parity.status, 200, JSON.stringify(parity.body));
    assert.equal(parity.body.subscription.tier, 'odogwu');
    assert.equal(parity.body.subscription.meters.queries.used, 1);
    const parityDoublePick = parity.body.slips.find((s) => s.category === 'steady_2');
    assert.equal(parityDoublePick.name, 'Double Pick');
    assert.equal(parityDoublePick.code, 'ABC123');
    assert.ok(!JSON.stringify(parity.body).includes('TESTFL'), 'Feeling Lucky code leaked to telegram parity');
    assert.equal(parity.body.history.checkouts.length, 1);
    const wrong = await get(base, '/api/telegram/parity?telegramId=9999', null, { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' });
    assert.equal(wrong.status, 404);
    const noSecret = await get(base, '/api/telegram/parity?telegramId=4242');
    assert.equal(noSecret.status, 401);
    const unlink = await post(base, '/api/auth/telegram/unlink', {}, token);
    assert.equal(unlink.body.ok, true);
    assert.equal((await get(base, '/api/telegram/parity?telegramId=4242', null, { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' })).status, 404);
    await linkViaBot(88002);
    assert.equal((await get(base, '/api/telegram/parity?telegramId=4242', null, { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' })).status, 200);
  });
});

test('bot commands render parity snapshot, unlinked stays honest', async () => {
  const parity = { subscription: { tier: 'odogwu', displayName: 'Odogwu', meters: { queries: { used: 1, limit: 200 }, conversions: { used: 0, limit: 50 } } },
    reports: { status: 'published', date: '2026-12-16', counts: { fixtures: 143, selections: 40 } },
    slips: [{ category: 'steady_2', name: 'Steady 2', code: 'ABC123', legs: 2, combinedOdds: 2.4 }] };
  assert.match(await dispatchCommand('/account', { parity }), /odogwu|Odogwu/);
  assert.match(await dispatchCommand('/today', { parity }), /2026-12-16/);
  assert.match(await dispatchCommand('/slips', { parity }), /ABC123/);
  assert.match(await dispatchCommand('/account', {}), /link|not live|beta/i);
});

test('vendors: R2 SigV4 signed PUT, Umami consent gate, Paystack live refused, Bachs gate named', async () => {
  const calls = [];
  const fetchImpl = async (url, opts = {}) => { calls.push({ url, opts }); return { ok: true, status: 200, json: async () => ({}) }; };
  const v = createVendorClients({ env: {
    R2_ACCESS_KEY_ID: 'testkey', R2_SECRET_ACCESS_KEY: 'testsecret', R2_BUCKET: 'bkt', R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com',
    UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site1', PAYSTACK_SECRET_KEY: 'sk_live_x',
  }, fetchImpl });
  const put = await v.storage.putObject({ key: 'bundle/2026-12-16.json', body: '{"a":1}', contentType: 'application/json' });
  assert.equal(put.ok, true); assert.equal(put.mode, 'vendor');
  assert.match(calls[0].opts.headers.authorization, /^AWS4-HMAC-SHA256 Credential=testkey\//);
  assert.doesNotMatch(JSON.stringify(put), /testsecret/);
  const noConsent = await v.analytics.track({ name: 'pageview' });
  assert.equal(noConsent.mode, 'local-placeholder'); assert.equal(noConsent.reason, 'consent_required');
  const consented = await v.analytics.track({ name: 'pageview', consent: true });
  assert.equal(consented.mode, 'vendor');
  const live = await v.payments.paystackInitialize({ email: 'a@b.ng', amountMinor: 20000, reference: 'r1' });
  assert.equal(live.ok, false); assert.equal(live.reason, 'live_money_gated');
  const bachs = await v.payments.bachsCheckout({ email: 'a@b.ng', amountMinor: 20000, reference: 'r1' });
  assert.equal(bachs.mode, 'local-placeholder'); assert.match(bachs.reason, /bachs/);
});

test('vendor test events: gates named when keys missing, no network', async () => {
  let calls = 0;
  const r = await vendorTestEvents({ env: {}, fetchImpl: async () => { calls += 1; throw new Error('must not call'); } });
  assert.equal(calls, 0);
  for (const name of ['paystack', 'bachs', 'resend', 'upstash', 'sentry', 'r2', 'umami']) {
    assert.equal(r[name].status, 'gated', name);
    assert.ok(r[name].missing.length >= 1, name);
  }
});

test('simulate-success phases out when Paystack test key is configured', async () => {
  await withApp(async (base) => {
    const r = await post(base, '/api/payments/simulate-success', { reference: 'x' });
    assert.equal(r.status, 404);
  }, { PAYSTACK_SECRET_KEY: 'sk_test_example' });
});
