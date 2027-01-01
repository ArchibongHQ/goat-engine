import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  validateEnv, assertEnv, createClients, createWebhookProcessor,
  verifyClerkWebhook, verifyTelegramWebhook, createTelegramLink, paritySnapshot,
} from '../liveproof.mjs';
import { startFakeVendors, fakeEnv, FAKE } from '../fake-vendors.mjs';
import { loadBoard, boardForTier } from '../../public-app/board-feed.mjs';

let fake, env, clients;
before(async () => { fake = await startFakeVendors(); env = fakeEnv(fake.base); clients = createClients({ env }); });
after(() => fake.close());

test('env fails closed in production: missing, placeholder, test keys, loopback, simulate', () => {
  assert.equal(validateEnv({}).ok, true); // local mode
  const empty = validateEnv({ NODE_ENV: 'production' });
  assert.equal(empty.ok, false);
  assert.ok(empty.problems.includes('CLERK_SECRET_KEY:missing'));
  assert.ok(empty.problems.includes('GOAT_ALLOW_LIVE_VENDORS:not_set'));
  const bad = validateEnv({
    NODE_ENV: 'production', GOAT_ALLOW_LIVE_VENDORS: '1', GOAT_ALLOW_SIMULATE: '1',
    CLERK_SECRET_KEY: 'sk_test_fake', NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_test_x', CLERK_WEBHOOK_SECRET: 'whsec_x',
    DATABASE_URL: 'postgresql://u:p@host/db', PAYSTACK_SECRET_KEY: 'sk_test_x', NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_test_x',
    BACHS_API_KEY: 'k', BACHS_API_URL: 'http://127.0.0.1:9', BACHS_WEBHOOK_SECRET: 's',
    GEMINI_API_KEY: 'g', TELEGRAM_BOT_TOKEN: 't', TELEGRAM_WEBHOOK_SECRET: 's',
  });
  assert.equal(bad.ok, false);
  for (const p of ['CLERK_SECRET_KEY:not_live_key', 'PAYSTACK_SECRET_KEY:not_live_key', 'DATABASE_URL:sslmode_require_missing', 'BACHS_API_URL:not_https', 'BACHS_API_URL:loopback_in_production', 'simulate_or_local_db_enabled_in_production']) {
    assert.ok(bad.problems.includes(p), p);
  }
  assert.throws(() => assertEnv({ NODE_ENV: 'production' }), /env_fail_closed/);
  const good = validateEnv({
    NODE_ENV: 'production', GOAT_ALLOW_LIVE_VENDORS: '1',
    CLERK_SECRET_KEY: 'sk_live_x', NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_live_x', CLERK_WEBHOOK_SECRET: 'whsec_x',
    DATABASE_URL: 'postgresql://u:p@host/db?sslmode=require', PAYSTACK_SECRET_KEY: 'sk_live_x', NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_live_x',
    BACHS_API_KEY: 'k', BACHS_API_URL: 'https://api.bachs.example', BACHS_WEBHOOK_SECRET: 's',
    GEMINI_API_KEY: 'g', TELEGRAM_BOT_TOKEN: 't', TELEGRAM_WEBHOOK_SECRET: 's',
  });
  // bachs.example is a placeholder marker, so this must still fail closed.
  assert.equal(good.ok, false);
  assert.ok(good.problems.includes('BACHS_API_URL:placeholder_value'));
});

test('live vendor call is blocked without the explicit live flag', async () => {
  const c = createClients({ env: { ...env, CLERK_API_URL: 'https://api.clerk.com' } });
  await assert.rejects(() => c.clerk.verifySession('sess_1'), /live_vendor_call_blocked/);
});

test('clerk stub: verify and revoke session, fake secret enforced', async () => {
  const s = await clients.clerk.verifySession('sess_fake_1');
  assert.equal(s.status, 'active'); assert.equal(s.user_id, 'user_fake_1');
  assert.equal((await clients.clerk.revokeSession('sess_fake_1')).status, 'revoked');
  const bad = createClients({ env: { ...env, CLERK_SECRET_KEY: 'sk_test_dummy_dummy_dummy' } });
  await assert.rejects(() => bad.clerk.verifySession('sess_fake_1'), /vendor_http_401/);
});

test('clerk svix webhook: good signature passes, stale and forged fail', () => {
  const raw = JSON.stringify({ type: 'user.created', data: { id: 'user_fake_1' } });
  const ts = String(Math.floor(Date.now() / 1000));
  const key = Buffer.from(FAKE.clerkWebhookSecret.replace(/^whsec_/, ''), 'base64');
  const sig = createHmac('sha256', key).update(`msg_1.${ts}.${raw}`).digest('base64');
  const headers = { 'svix-id': 'msg_1', 'svix-timestamp': ts, 'svix-signature': `v1,${sig}` };
  assert.equal(verifyClerkWebhook(raw, headers, FAKE.clerkWebhookSecret), true);
  assert.equal(verifyClerkWebhook(raw, { ...headers, 'svix-signature': 'v1,forged' }, FAKE.clerkWebhookSecret), false);
  assert.equal(verifyClerkWebhook(raw, headers, FAKE.clerkWebhookSecret, Date.now() + 10 * 60e3), false);
});

test('neon stub: parameterised query works, stacked and mismatched refused pre-call', async () => {
  assert.deepEqual(await clients.neon.query('SELECT 1 AS ok'), [{ ok: 1 }]);
  assert.deepEqual(await clients.neon.query('INSERT INTO audit_log (action) VALUES ($1) RETURNING id', ['auth.register']), [{ id: 1 }]);
  const beforeCount = fake.count('/sql');
  await assert.rejects(() => clients.neon.query('SELECT 1; DROP TABLE users'), /multi_statement/);
  await assert.rejects(() => clients.neon.query('SELECT * FROM entitlements WHERE user_id = $1', []), /param_mismatch/);
  assert.equal(fake.count('/sql'), beforeCount);
});

test('paystack and bachs stubs: initialize, verify, checkout shapes', async () => {
  const init = await clients.paystack.initialize({ email: 'a@b.co', amountMinor: 189900, reference: 'ref_ps_1', callbackUrl: 'http://127.0.0.1/return' });
  assert.equal(init.status, true); assert.ok(init.data.authorization_url.includes('ref_ps_1'));
  const ver = await clients.paystack.verify('ref_ps_1');
  assert.equal(ver.data.status, 'success'); assert.equal(ver.data.amount, 189900);
  const co = await clients.bachs.checkout({ email: 'a@b.co', amountMinor: 999900, reference: 'ref_ba_1' });
  assert.ok(co.checkout_url.includes('ref_ba_1'));
});

test('webhook processor: signature, amount match, replay dedupe, corrected redelivery', async () => {
  await clients.paystack.initialize({ email: 'a@b.co', amountMinor: 599900, reference: 'ref_ps_2' });
  const checkouts = new Map([['ref_ps_2', { userId: 'u1', tier: 'obong-owo', days: 30, amountMinor: 599900, currency: 'NGN' }]]);
  const proc = createWebhookProcessor({ checkouts, paystackSecret: FAKE.paystackSecret, bachsSecret: FAKE.bachsWebhookSecret });
  const good = fake.paystackWebhook('ref_ps_2');
  assert.equal(proc.process('paystack', good.raw, 'forged').reason, 'bad_signature');
  const wrongAmount = fake.paystackWebhook('ref_ps_2', { amount: 100 });
  assert.equal(proc.process('paystack', wrongAmount.raw, wrongAmount.headers['x-paystack-signature']).reason, 'amount_or_currency_mismatch');
  // Same event id, corrected amount: not burned by the mismatch.
  const granted = proc.process('paystack', good.raw, good.headers['x-paystack-signature']);
  assert.equal(granted.entitlementGranted, true); assert.equal(granted.entitlement.tier, 'obong-owo');
  const replay = proc.process('paystack', good.raw, good.headers['x-paystack-signature']);
  assert.equal(replay.deduped, true); assert.equal(proc.grants.length, 1);
  assert.equal(proc.entitlementFor('u1').tier, 'obong-owo');
  // Bachs path, same rules.
  await clients.bachs.checkout({ email: 'a@b.co', amountMinor: 999900, reference: 'ref_ba_2' });
  checkouts.set('ref_ba_2', { userId: 'u1', tier: 'odogwu', days: 30, amountMinor: 999900, currency: 'NGN' });
  const bw = fake.bachsWebhook('ref_ba_2');
  assert.equal(proc.process('bachs', bw.raw, bw.headers['x-bachs-signature']).entitlementGranted, true);
  assert.equal(proc.process('bachs', bw.raw, bw.headers['x-bachs-signature']).deduped, true);
  assert.equal(proc.grants.length, 2);
});

test('chat billing before AI: no entitlement or delay pending means zero vendor calls', async () => {
  const geminiBefore = fake.count('generateContent');
  const denied = await clients.ai.chat({ prompt: 'hi', entitlement: null });
  assert.equal(denied.mode, 'not-called'); assert.equal(denied.reason, 'billing_not_verified');
  const delayed = await clients.ai.chat({ prompt: 'hi', entitlement: { tier: 'jjc' }, delayReady: false });
  assert.equal(delayed.reason, 'tier_delay_pending');
  assert.equal(fake.count('generateContent'), geminiBefore);
  const ok = await clients.ai.chat({ prompt: 'hi', entitlement: { tier: 'odogwu' } });
  assert.equal(ok.provider, 'gemini'); assert.equal(ok.reply, 'Fake Gemini reply.');
});

test('gemini outage falls back to deepseek with personal data stripped', async () => {
  const failing = await startFakeVendors({ geminiFails: true });
  try {
    const c = createClients({ env: fakeEnv(failing.base) });
    const r = await c.ai.chat({ prompt: 'mail me at beta@example.com or 08031234567', entitlement: { tier: 'odogwu' } });
    assert.equal(r.provider, 'deepseek');
    const sent = failing.requests.find((x) => x.path === '/chat/completions').body.messages[0].content;
    assert.ok(!sent.includes('beta@example.com') && !sent.includes('08031234567'), sent);
  } finally { await failing.close(); }
});

test('telegram parity: link single use, webhook secret, same snapshot both doors', async () => {
  assert.equal(verifyTelegramWebhook({ 'x-telegram-bot-api-secret-token': FAKE.telegramWebhookSecret }, FAKE.telegramWebhookSecret), true);
  assert.equal(verifyTelegramWebhook({ 'x-telegram-bot-api-secret-token': 'wrong' }, FAKE.telegramWebhookSecret), false);
  const link = createTelegramLink();
  const issued = link.issue('u1');
  assert.equal(link.redeem(issued.token, 4242).ok, true);
  assert.equal(link.redeem(issued.token, 4242).ok, false);
  const snap = paritySnapshot({ userId: 'u1', entitlement: { tier: 'jjc', expiresAt: 123 }, quotaLeft: 7 });
  assert.deepEqual(snap.doors, ['web', 'telegram']); assert.equal(snap.tier, 'jjc');
  const sent = await clients.telegram.sendMessage(4242, 'Your board is ready.');
  assert.equal(sent.ok, true); assert.equal((await clients.telegram.getMe()).result.username, 'GOAT_AI_bot');
});

test('board feed tier fence: free trial gets no codes, paid gets slips, missing is honest', () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-16', slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'ABC123', legs: 3, combined_odds: 3.2 }] }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-16', verdicts: [{ eventId: 'e1', home: 'A', away: 'B', verdict: 'SELECTION', market: 'Over 1.5', odds: 1.4, c_hat: 80, lb_ev: 0.12, rationale: 'goals rich' }] }));
  const board = loadBoard({ dir });
  const free = boardForTier(board, 'free-trial');
  assert.equal(free.access, 'summary'); assert.deepEqual(free.slips, []); assert.equal(free.freeTrialPick, null); // Test-change-reason: Peter's correction of 20 Dec 2026.
  assert.ok(!JSON.stringify(free).includes('ABC123'), 'free trial leaked a paid code');
  const paid = boardForTier(board, 'jjc');
  assert.equal(paid.access, 'full');
  // Paid serves the adopted 51 categories and all 63 emitted rows;
  // steady_2 displays as Double Pick in contract order.
  assert.equal(paid.board51.length, 51); assert.equal(paid.board63.length, 63);
  const doublePick = paid.slips.find((s) => s.category === 'steady_2');
  assert.equal(doublePick.name, 'Double Pick'); assert.equal(doublePick.code, 'ABC123'); assert.ok(doublePick.loadUrl.includes('ABC123'));
  const missing = boardForTier(loadBoard({ dir: join(dir, 'nope') }), 'jjc');
  assert.equal(missing.status, 'empty'); assert.equal(missing.access, 'none'); assert.equal(missing.slips.length, 0);
});
