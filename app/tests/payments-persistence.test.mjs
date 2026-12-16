// Payments persistence seam: file-backed store survives restart.
// Localhost only, mock provider, no live DB, no money, no secrets.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createPayments } from '../payments/payments.mjs';
import { createFileStore, createMemoryStore } from '../payments/store.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0);
const DAY = 24 * 3600e3;
const sign = (raw) => createHmac('sha512', 'test-webhook-secret').update(raw).digest('hex');
const tmpStore = () => join(mkdtempSync(join(tmpdir(), 'goat-pay-')), 'payments.json');
function boot(store, t = T0) {
  return createPayments({ now: () => t, webhookSecret: 'test-webhook-secret', confirmSecret: 'test-confirm-secret', store });
}
async function checkout(pay, userId = 'u1') {
  const co = await pay.startCheckout({ userId, tier: 'obong-owo', days: 7, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  return co.checkout;
}
const successRaw = (c, id = `evt_${c.reference}`, amount = c.amountMinor) => JSON.stringify({
  id, event: 'charge.success',
  data: { reference: c.reference, amount, currency: 'NGN', status: 'success' },
});

test('entitlement, checkout and audit survive restart through the file store', async () => {
  const path = tmpStore();
  const pay = boot(createFileStore(path));
  const c = await checkout(pay);
  assert.equal(pay.handleWebhook(successRaw(c), sign(successRaw(c))).entitlementGranted, true);
  pay.consume('u1', 'query');

  const again = boot(createFileStore(path)); // restart: new instance, same file
  const snap = again.snapshot('u1');
  assert.equal(snap.tier, 'obong-owo');
  assert.equal(snap.expiresAtMs, T0 + 7 * DAY);
  assert.equal(snap.quota.queriesUsed, 1);
  assert.equal(again.pendingPaymentScreen(c.reference).state, 'confirmed');
  assert.ok(again.billingAudit('u1').some((e) => e.action === 'payment.paid'));
  assert.equal(again.reconciliationReport().paidCount, 1);
  // Atomic write: no temp litter beside the store file.
  assert.deepEqual(readdirSync(join(path, '..')), ['payments.json']);
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).version, 1);
});

test('webhook replay after restart dedupes and never double grants', async () => {
  const path = tmpStore();
  const pay = boot(createFileStore(path));
  const c = await checkout(pay);
  const raw = successRaw(c);
  assert.equal(pay.handleWebhook(raw, sign(raw)).entitlementGranted, true);

  const again = boot(createFileStore(path));
  const replay = again.handleWebhook(raw, sign(raw));
  assert.equal(replay.deduped, true);
  assert.equal(replay.entitlementGranted, false);
  // A fresh event id for the same paid reference also grants nothing.
  const raw2 = successRaw(c, 'evt_second');
  assert.equal(again.handleWebhook(raw2, sign(raw2)).deduped, true);
  assert.equal(again.snapshot('u1').expiresAtMs, T0 + 7 * DAY);
});

test('amount mismatch queue survives restart and grants nothing', async () => {
  const path = tmpStore();
  const pay = boot(createFileStore(path));
  const c = await checkout(pay);
  const bad = successRaw(c, 'evt_bad_amount', c.amountMinor - 100);
  assert.equal(pay.handleWebhook(bad, sign(bad)).reason, 'amount_or_currency_mismatch');

  const again = boot(createFileStore(path));
  assert.equal(again.snapshot('u1').tier, 'free-trial');
  assert.equal(again.mismatchQueue().length, 1);
  assert.equal(again.mismatchQueue()[0].reason, 'amount_mismatch');
  // The correct webhook can still land after restart.
  const good = successRaw(c, 'evt_good_amount');
  assert.equal(again.handleWebhook(good, sign(good)).entitlementGranted, true);
});

test('confirm card single-use survives restart', async () => {
  const path = tmpStore();
  const pay = boot(createFileStore(path));
  const payload = { action: 'admin.grant', userId: 'u9', tier: 'jjc', days: 1, actor: 'admin1' };
  const card = pay.issueConfirmCard(payload);
  assert.equal(card.ok, true);

  const again = boot(createFileStore(path));
  const grant = again.adminGrant({ userId: 'u9', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card.token });
  assert.equal(grant.ok, true, JSON.stringify(grant));

  const third = boot(createFileStore(path));
  const reuse = third.adminGrant({ userId: 'u9', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card.token });
  assert.equal(reuse.ok, false);
  assert.equal(reuse.reason, 'confirm_used');
  assert.equal(third.snapshot('u9').expiresAtMs, T0 + DAY);
});

test('corrupt store file fails closed at boot, never grants from empty state', async () => {
  for (const junk of ['not json{', '', '{"version":99}', '{"version":1,"checkouts":{}}', '[]']) {
    const path = tmpStore();
    writeFileSync(path, junk);
    assert.throws(() => boot(createFileStore(path)), /payments_store_corrupt/, junk);
  }
});

test('concurrent duplicate webhooks across two instances grant exactly once', async () => {
  const path = tmpStore();
  const a = boot(createFileStore(path));
  const c = await checkout(a);
  const b = boot(createFileStore(path)); // second process shape: own instance, same file
  const raw = successRaw(c);
  const results = await Promise.all([
    Promise.resolve().then(() => a.handleWebhook(raw, sign(raw))),
    Promise.resolve().then(() => b.handleWebhook(raw, sign(raw))),
    Promise.resolve().then(() => a.handleWebhook(raw, sign(raw))),
    Promise.resolve().then(() => b.handleWebhook(raw, sign(raw))),
  ]);
  assert.equal(results.filter((r) => r.entitlementGranted).length, 1);
  assert.equal(boot(createFileStore(path)).snapshot('u1').expiresAtMs, T0 + 7 * DAY);
});

test('memory store adapter shares state across instances; no store stays in-memory', async () => {
  const store = createMemoryStore();
  const pay = boot(store);
  const c = await checkout(pay);
  pay.handleWebhook(successRaw(c), sign(successRaw(c)));
  assert.equal(boot(store).snapshot('u1').tier, 'obong-owo');
  // Default unchanged: a fresh no-store instance knows nothing.
  assert.equal(boot(undefined).snapshot('u1').tier, 'free-trial');
});
