// Q103 money-path contract tests. Recorded provider payload shapes
// are replayed against the real HTTP routes: checkout, signed
// webhook, entitlement. The contract under test: entitlement comes
// from a verified webhook for the exact amount on the rail that
// created the checkout, once, and from nothing else. Test mode and
// mock only; the signing secret here is the local placeholder the
// server falls back to when no provider key is wired.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createApp, PRICES } from '../server.mjs';
import { entitlementInvariant, seededRandom } from '../../qqueue/ux-eng-legal/src/engineering.mjs';

const SECRET = 'local-placeholder-webhook-secret';
let server, base, seq = 0;
before(async () => {
  server = createApp();
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

async function freshUser() {
  seq += 1;
  const r = await fetch(base + '/api/auth/register', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      email: `contract-${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft',
    }),
  });
  const body = await r.json();
  assert.ok(body.token, JSON.stringify(body));
  return body.token;
}
const post = async (path, body, token) => {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  });
  return { status: r.status, body: await r.json() };
};
const entitlement = async (token) => {
  const r = await fetch(base + '/api/payments/entitlement', { headers: { authorization: `Bearer ${token}` } });
  return (await r.json()).entitlement;
};
// Recorded Paystack charge.success shape (fields the handler reads,
// plus the noise a real delivery carries).
const paystackEvent = ({ id, reference, amount, currency = 'NGN', status = 'success' }) => JSON.stringify({
  event: 'charge.success',
  data: {
    id, reference, amount, currency, status,
    gateway_response: 'Successful', channel: 'card',
    customer: { email: 'contract@example.com' },
  },
});
const deliverBilling = async (provider, raw, signature) => {
  const r = await fetch(`${base}/api/billing/webhook/${provider}`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', [`x-${provider}-signature`]: signature },
    body: raw,
  });
  return { status: r.status, body: await r.json() };
};
const sign512 = (raw) => createHmac('sha512', SECRET).update(raw).digest('hex');

test('contract: checkout prices are exact kobo for every plan', async () => {
  for (const [tier, plans] of Object.entries(PRICES)) {
    for (const plan of plans.filter((p) => p.naira > 0)) {
      const token = await freshUser();
      const r = await post('/api/payments/checkout', { tier, days: plan.days, provider: 'paystack', country: 'NG' }, token);
      assert.equal(r.status, 201, `${tier} ${plan.days}d`);
      assert.equal(r.body.checkout.amountMinor, plan.naira * 100);
      assert.equal(r.body.checkout.currency, 'NGN');
      assert.equal(r.body.entitlementGranted, false);
      assert.equal(await entitlement(token), null, 'client return grants nothing');
    }
  }
});

test('contract: signed Paystack webhook grants once, replay dedupes', async () => {
  const token = await freshUser();
  const co = await post('/api/billing/checkout', { tier: 'obong-owo', days: 7, provider: 'paystack', country: 'NG' }, token);
  assert.equal(co.status, 201, JSON.stringify(co.body));
  const { reference, amountMinor } = co.body.checkout;
  const raw = paystackEvent({ id: 900001, reference, amount: amountMinor });
  const bad = await deliverBilling('paystack', raw, 'deadbeef');
  assert.equal(bad.status, 422);
  assert.equal(bad.body.reason, 'bad_signature');
  assert.equal(bad.body.entitlementGranted, false);
  const ok = await deliverBilling('paystack', raw, sign512(raw));
  assert.equal(ok.status, 200, JSON.stringify(ok.body));
  assert.equal(ok.body.entitlementGranted, true);
  const replay = await deliverBilling('paystack', raw, sign512(raw));
  assert.equal(replay.body.deduped, true);
  assert.equal(replay.body.entitlementGranted, false);
});

test('contract: underpaid, cross-rail and stale deliveries grant nothing', async () => {
  const token = await freshUser();
  const co = await post('/api/billing/checkout', { tier: 'odogwu', days: 1, provider: 'paystack', country: 'NG' }, token);
  const { reference, amountMinor } = co.body.checkout;
  const under = paystackEvent({ id: 900002, reference, amount: amountMinor - 100 });
  const underR = await deliverBilling('paystack', under, sign512(under));
  assert.equal(underR.status, 422);
  assert.equal(underR.body.reason, 'amount_or_currency_mismatch');
  assert.equal(underR.body.entitlementGranted, false);
  const crossRaw = paystackEvent({ id: 900003, reference, amount: amountMinor });
  const cross = await deliverBilling('bachs', crossRaw,
    createHmac('sha256', SECRET).update(crossRaw).digest('hex'));
  assert.equal(cross.status, 422);
  assert.equal(cross.body.reason, 'provider_mismatch');
  // Cross-rail refusal must not burn the event id: the real rail
  // can still deliver the same event and grant.
  const real = await deliverBilling('paystack', crossRaw, sign512(crossRaw));
  assert.equal(real.body.entitlementGranted, true);
  const staleRaw = JSON.stringify({
    event: 'charge.success', timestamp: Date.now() - 60 * 60e3,
    data: { id: 900004, reference, amount: amountMinor, currency: 'NGN', status: 'success' },
  });
  const stale = await deliverBilling('paystack', staleRaw, sign512(staleRaw));
  assert.equal(stale.body.reason, 'stale_timestamp');
  const noIdRaw = JSON.stringify({
    event: 'charge.success',
    data: { reference, amount: amountMinor, currency: 'NGN', status: 'success' },
  });
  const noId = await deliverBilling('paystack', noIdRaw, sign512(noIdRaw));
  assert.equal(noId.body.reason, 'missing_event_id');
});

test('contract: local payments webhook shape grants, mismatch refuses', async () => {
  const token = await freshUser();
  const co = await post('/api/payments/checkout', { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, token);
  const { reference, amountMinor } = co.body.checkout;
  const deliver = async (event) => {
    const raw = JSON.stringify(event);
    const r = await fetch(base + '/api/payments/webhook', {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-local-signature': sign512(raw) },
      body: raw,
    });
    return { status: r.status, body: await r.json() };
  };
  const short = await deliver({
    id: 'evt_contract_short', type: 'charge.success', status: 'success',
    reference, amountMinor: amountMinor - 1, currency: 'NGN',
  });
  assert.equal(short.body.reason, 'amount_or_currency_mismatch');
  assert.equal(await entitlement(token), null);
  const ok = await deliver({
    id: 'evt_contract_ok', type: 'charge.success', status: 'success',
    reference, amountMinor, currency: 'NGN',
  });
  assert.equal(ok.body.entitlementGranted, true);
  const e = await entitlement(token);
  assert.equal(e.tier, 'jjc');
  assert.ok(e.expiresAt > Date.now());
  const replay = await deliver({
    id: 'evt_contract_ok', type: 'charge.success', status: 'success',
    reference, amountMinor, currency: 'NGN',
  });
  assert.equal(replay.body.deduped, true);
});

test('property: entitlement invariant holds over seeded random cases', () => {
  const rand = seededRandom(20261217);
  for (let i = 0; i < 500; i += 1) {
    const priceKobo = 1 + Math.floor(rand() * 1000000);
    const paidKobo = Math.floor(rand() * 1200000);
    const webhookVerified = rand() > 0.5;
    // The only grant rule the money path may use.
    const granted = webhookVerified && paidKobo >= priceKobo;
    assert.equal(entitlementInvariant({ paidKobo, priceKobo, webhookVerified, granted }), null);
    if (granted) assert.ok(webhookVerified && paidKobo >= priceKobo);
  }
  // And the invariant checker itself catches both violations.
  assert.match(entitlementInvariant({ paidKobo: 100, priceKobo: 100, webhookVerified: false, granted: true }), /webhook/);
  assert.match(entitlementInvariant({ paidKobo: 99, priceKobo: 100, webhookVerified: true, granted: true }), /underpaid/);
});
