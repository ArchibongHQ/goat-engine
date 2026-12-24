// Reviewer pass on the payments persistence seam: adversarial restart,
// cross-instance and corruption cases the implementer tests did not
// cover. Localhost only, mock provider, no money, no secrets.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createPayments } from '../payments/payments.mjs';
import { createFileStore } from '../payments/store.mjs';
import { createApp } from '../public-app/server.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0);
const DAY = 24 * 3600e3;
const sign = (raw) => createHmac('sha512', 'test-webhook-secret').update(raw).digest('hex');
const tmpStore = () => join(mkdtempSync(join(tmpdir(), 'goat-pay-rev-')), 'payments.json');
function boot(store, t = T0) {
  return createPayments({ now: () => t, webhookSecret: 'test-webhook-secret', confirmSecret: 'test-confirm-secret', store });
}
async function paid(pay, { userId = 'u1', tier = 'obong-owo', days = 7 } = {}) {
  const co = await pay.startCheckout({ userId, tier, days, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  const c = co.checkout;
  const raw = JSON.stringify({ id: `evt_${c.reference}`, event: 'charge.success', data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign(raw)).entitlementGranted, true);
  return { c, raw };
}

test('reviewer: refund from a second instance survives restart, success replay never resurrects', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const { c, raw } = await paid(a);
  const b = boot(createFileStore(path));
  const refund = JSON.stringify({ id: 'evt_refund_1', event: 'refund.processed', data: { reference: c.reference, currency: 'NGN' } });
  assert.equal(b.handleWebhook(refund, sign(refund)).revoked, true);
  const again = boot(createFileStore(path));
  assert.equal(again.snapshot('u1').tier, 'free-trial');
  assert.equal(again.pendingPaymentScreen(c.reference).state, 'refunded');
  const resurrect = JSON.stringify({ id: 'evt_resurrect', event: 'charge.success', data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(again.handleWebhook(resurrect, sign(resurrect)).entitlementGranted, false);
  assert.equal(again.handleWebhook(raw, sign(raw)).deduped, true);
  assert.equal(again.snapshot('u1').tier, 'free-trial');
});

test('reviewer: pending checkout survives restart, poller grants once, webhook after dedupes', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const co = await a.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const c = co.checkout;
  const later = boot(createFileStore(path), T0 + 11 * 60e3);
  const poll = await later.pollPending();
  assert.deepEqual([poll.checked, poll.granted], [1, 1]);
  const poll2 = await boot(createFileStore(path), T0 + 12 * 60e3).pollPending();
  assert.equal(poll2.granted, 0);
  const raw = JSON.stringify({ id: 'evt_late_hook', event: 'charge.success', data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(later.handleWebhook(raw, sign(raw)).deduped, true);
  assert.equal(later.snapshot('u1').expiresAtMs, T0 + 11 * 60e3 + DAY);
});

test('reviewer: queued pass, missed-board credit and promotion survive restart', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  await paid(a, { tier: 'odogwu', days: 7 });
  await paid(a, { tier: 'jjc', days: 1 }); // queues after the higher pass
  assert.equal(a.creditMissedBoard({ boardDate: '2026-12-16' }).credited, 1);
  assert.equal(a.creditMissedBoard({ boardDate: '2026-12-16' }).credited, 0);
  const mid = boot(createFileStore(path), T0 + DAY);
  assert.equal(mid.snapshot('u1').tier, 'odogwu');
  assert.equal(mid.snapshot('u1').expiresAtMs, T0 + 8 * DAY);
  const promoted = boot(createFileStore(path), T0 + 8 * DAY + 1000);
  assert.equal(promoted.snapshot('u1').tier, 'jjc');
  // Promotion itself persisted: a fresh boot at the same time agrees.
  assert.equal(boot(createFileStore(path), T0 + 8 * DAY + 1000).snapshot('u1').tier, 'jjc');
});

test('reviewer: quota use survives restart and still exhausts', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  await paid(a, { tier: 'jjc', days: 1 });
  for (let i = 0; i < 10; i += 1) assert.equal(a.consume('u1', 'query').ok, true);
  const again = boot(createFileStore(path));
  assert.equal(again.consume('u1', 'query').reason, 'quota_exhausted');
  assert.equal(again.snapshot('u1').quota.queriesUsed, 10);
});

test('reviewer: store corrupted or deleted mid-life fails closed on the next call', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const { raw } = await paid(a);
  writeFileSync(path, '{"version":1,"checkouts":"tampered"}');
  assert.throws(() => a.handleWebhook(raw, sign(raw)), /payments_store_corrupt/);
  assert.throws(() => a.snapshot('u1'), /payments_store_corrupt/);

  const path2 = tmpStore();
  const b = boot(createFileStore(path2));
  await paid(b);
  rmSync(path2);
  assert.throws(() => b.snapshot('u1'), /payments_store_corrupt/);
});

test('reviewer: held store lock fails closed instead of mutating unlocked', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const co = await a.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const c = co.checkout;
  mkdirSync(`${path}.lock`); // another process holds it and never releases
  const raw = JSON.stringify({ id: 'evt_locked', event: 'charge.success', data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' } });
  const impatient = boot(createFileStore(path, { lockTimeoutMs: 60 }));
  assert.throws(() => impatient.handleWebhook(raw, sign(raw)), /payments_store_corrupt/);
  rmSync(`${path}.lock`, { recursive: true });
  assert.equal(boot(createFileStore(path)).handleWebhook(raw, sign(raw)).entitlementGranted, true);
});

test('reviewer: saved state holds no webhook secret, confirm secret or card token', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  await paid(a);
  const card = a.issueConfirmCard({ action: 'admin.grant', userId: 'u2', tier: 'jjc', days: 1, actor: 'admin1' });
  const saved = readFileSync(path, 'utf8');
  assert.ok(!saved.includes('test-webhook-secret'));
  assert.ok(!saved.includes('test-confirm-secret'));
  assert.ok(!saved.includes(card.token.split('.')[1]));
});

test('reviewer: confirm mismatch after restart does not burn the card', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const card = a.issueConfirmCard({ action: 'admin.grant', userId: 'u3', tier: 'jjc', days: 1, actor: 'admin1' });
  const again = boot(createFileStore(path));
  const wrong = again.adminGrant({ userId: 'u3', tier: 'odogwu', days: 1, actor: 'admin1', confirmToken: card.token });
  assert.equal(wrong.reason, 'confirm_mismatch');
  const right = again.adminGrant({ userId: 'u3', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card.token });
  assert.equal(right.ok, true);
});

test('reviewer: public app boots on the file store path and persists billing state', async () => {
  const path = tmpStore();
  const env = { GOAT_PAYMENTS_STORE_PATH: path };
  const server = createApp({ env });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const reg = await (await fetch(`${base}/api/auth/register`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ email: 'persist@example.invalid', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
    })).json();
    const co = await (await fetch(`${base}/api/billing/checkout`, {
      method: 'POST', headers: { 'content-type': 'application/json', authorization: `Bearer ${reg.token}` },
      body: JSON.stringify({ tier: 'jjc', days: 1, provider: 'paystack' }),
    })).json();
    assert.equal(co.ok, true, JSON.stringify(co));
    const raw = JSON.stringify({ id: 'evt_wire_persist', event: 'charge.success', data: { reference: co.checkout.reference, amount: 20000, currency: 'NGN', status: 'success' } });
    const sig = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
    const hook = await (await fetch(`${base}/api/billing/webhook/paystack`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-paystack-signature': sig }, body: raw,
    })).json();
    assert.equal(hook.entitlementGranted, true, JSON.stringify(hook));
  } finally { server.close(); }
  const saved = JSON.parse(readFileSync(path, 'utf8'));
  assert.equal(saved.version, 1);
  assert.equal(saved.entitlements.length, 1);
  assert.equal(saved.entitlements[0][1].tier, 'jjc');
});
