// Billing routes wired into the public app: subscription screen,
// pending-payment screen, how-billing-works, mock checkout and the
// signed webhook, end to end on localhost. No money moves.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createApp } from '../public-app/server.mjs';

let server; let base; let token;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const r = await fetch(`${base}/api/auth/register`, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'billing@example.invalid', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
  });
  token = (await r.json()).token;
});
after(() => server.close());
const auth = () => ({ 'content-type': 'application/json', authorization: `Bearer ${token}` });

test('how-billing-works is public and states no auto-renew', async () => {
  const body = await (await fetch(`${base}/api/billing/how-it-works`)).json();
  assert.match(body.autoRenew, /No auto-renew/);
  assert.equal(body.entitlementSource, 'signed provider webhook only');
});

test('mock checkout, pending screen, signed webhook, subscription snapshot', async () => {
  const co = await (await fetch(`${base}/api/billing/checkout`, {
    method: 'POST', headers: auth(),
    body: JSON.stringify({ tier: 'jjc', days: 1, provider: 'paystack' }),
  })).json();
  assert.equal(co.ok, true, JSON.stringify(co));
  assert.equal(co.mode, 'mock');
  const pending = await (await fetch(`${base}/api/billing/pending?reference=${co.checkout.reference}`, { headers: auth() })).json();
  assert.equal(pending.state, 'confirming');
  const raw = JSON.stringify({ id: 'evt_wire_1', event: 'charge.success', data: { reference: co.checkout.reference, amount: 20000, currency: 'NGN', status: 'success' } });
  const sig = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  const hook = await (await fetch(`${base}/api/billing/webhook/paystack`, {
    method: 'POST', headers: { 'content-type': 'application/json', 'x-paystack-signature': sig }, body: raw,
  })).json();
  assert.equal(hook.entitlementGranted, true);
  const screen = await (await fetch(`${base}/api/billing/subscription`, { headers: auth() })).json();
  assert.equal(screen.current.tier, 'jjc');
  assert.equal(screen.current.quota.queriesPerDay, 10);
  const audit = await (await fetch(`${base}/api/billing/audit`, { headers: auth() })).json();
  assert.equal(audit.events.some((e) => e.action === 'payment.paid'), true);
});

test('billing checkout requires auth and forged webhook grants nothing', async () => {
  const noAuth = await fetch(`${base}/api/billing/checkout`, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ tier: 'jjc', days: 1, provider: 'paystack' }),
  });
  assert.equal(noAuth.status, 401);
  const raw = JSON.stringify({ id: 'evt_wire_forged', event: 'charge.success', data: { reference: 'whatever', amount: 20000, currency: 'NGN', status: 'success' } });
  const hook = await fetch(`${base}/api/billing/webhook/paystack`, {
    method: 'POST', headers: { 'content-type': 'application/json', 'x-paystack-signature': 'forged' }, body: raw,
  });
  assert.equal(hook.status, 422);
});
