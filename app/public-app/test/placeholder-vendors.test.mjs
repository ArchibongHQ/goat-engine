// Placeholder vendors honesty: an unconfigured vendor must never read
// as success. Every placeholder shape is ok false with a named
// reason, success fields are false, and no network call is made.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createVendorClients } from '../vendors.mjs';

function clients() {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('network must not be called'); };
  return { v: createVendorClients({ env: {}, fetchImpl }), calls: () => calls };
}

test('unconfigured payment placeholders are not success', async () => {
  const { v, calls } = clients();
  const init = await v.payments.paystackInitialize({ email: 'a@example.com', amountMinor: 100, reference: 'r1' });
  assert.equal(init.ok, false);
  assert.equal(init.reason, 'vendor_not_configured');
  assert.equal(init.authorizationUrl, null);
  const verify = await v.payments.paystackVerify('r1');
  assert.equal(verify.ok, false);
  assert.equal(verify.verified, false);
  const bachs = await v.payments.bachsCheckout({ email: 'a@example.com', amountMinor: 100, reference: 'r2' });
  assert.equal(bachs.ok, false);
  assert.equal(bachs.checkoutUrl, null);
  assert.equal(calls(), 0);
});

test('unconfigured email, cache, errors, storage, analytics and ai are not success', async () => {
  const { v, calls } = clients();
  const email = await v.email.send({ to: 'a@example.com', subject: 's', text: 't' });
  assert.equal(email.ok, false);
  assert.equal(email.queued, false);
  const limit = await v.cache.rateLimit({ key: 'k', limit: 5 });
  assert.equal(limit.ok, false);
  assert.equal(limit.allowed, false);
  const quota = await v.cache.chargeQuota({ key: 'k', amount: 1, limit: 5 });
  assert.equal(quota.ok, false);
  assert.equal(quota.allowed, false);
  const captured = await v.errors.capture(new Error('boom'));
  assert.equal(captured.ok, false);
  assert.equal(captured.captured, false);
  const stored = await v.storage.putObject({ key: 'a.txt', body: 'x' });
  assert.equal(stored.ok, false);
  assert.equal(stored.stored, null);
  const tracked = await v.analytics.track({ name: 'page_view', consent: true });
  assert.equal(tracked.ok, false);
  assert.equal(tracked.tracked, false);
  const noConsent = await v.analytics.track({ name: 'page_view', consent: false });
  assert.equal(noConsent.ok, false);
  assert.equal(noConsent.reason, 'consent_required');
  const ai = await v.ai.chat({ prompt: 'hello' });
  assert.equal(ai.ok, false);
  assert.equal(ai.reply, null);
  assert.equal(calls(), 0);
});
