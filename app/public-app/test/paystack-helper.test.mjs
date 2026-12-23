import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, chmodSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const dir = mkdtempSync(join(tmpdir(), 'paystack-helper-'));
const helper = join(dir, 'helper.py');
writeFileSync(helper, `import json,sys
cmd=sys.argv[1]
if cmd=='init': print(json.dumps({"status":200,"ok":True,"reference":sys.argv[4],"authorization_url":"https://checkout.paystack.com/test123"}))
elif cmd=='verify': print(json.dumps({"status":200,"ok":True,"data_status":"success","amount":59900,"currency":"NGN","reference":sys.argv[2]}))
else: print(json.dumps({"status":400,"ok":False}))
`);
chmodSync(helper, 0o755);

async function withApp(fn) {
  const app = createApp({ env: { PAYSTACK_HELPER_PATH: helper }, dbPath: join(dir, `db-${Date.now()}.json`) });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  try { await fn(`http://127.0.0.1:${app.address().port}`); } finally { app.close(); }
}
const post = async (base, path, body, token, headers = {}) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('paystack helper checkout hosted URL, simulate off, webhook verify grants entitlement only', async () => {
  await withApp(async (base) => {
    const reg = await post(base, '/api/auth/register', { email: 'pay@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
    const token = reg.body.token;
    const co = await post(base, '/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' }, token);
    assert.equal(co.status, 201, JSON.stringify(co.body));
    assert.match(co.body.hostedCheckoutUrl, /checkout\.paystack\.com/);
    const sim = await post(base, '/api/payments/simulate-success', { reference: co.body.checkout.reference });
    assert.equal(sim.status, 404);
    const before = await (await fetch(base + '/api/payments/entitlement', { headers: { authorization: `Bearer ${token}` } })).json();
    assert.equal(before.entitlement, null);
    // Forged webhook with an invented reference is fenced before
    // any outbound provider verify call (SEC-016 fence).
    const forged = await post(base, '/api/payments/webhook', { event: 'charge.success', data: { reference: 'invented-ref', amount: 59900, currency: 'NGN', status: 'success' } }, null, { 'x-paystack-signature': 'forged' });
    assert.equal(forged.status, 422);
    assert.equal(forged.body.entitlementGranted, false);
    // Test-change-reason: real Paystack webhooks always carry the
    // signature header; the fence requires it before verify.
    const wh = await post(base, '/api/payments/webhook', { event: 'charge.success', data: { reference: co.body.checkout.reference, amount: 59900, currency: 'NGN', status: 'success' } }, null, { 'x-paystack-signature': 'test-signature' });
    assert.equal(wh.status, 200, JSON.stringify(wh.body));
    assert.equal(wh.body.entitlementGranted, true);
    const after = await (await fetch(base + '/api/payments/entitlement', { headers: { authorization: `Bearer ${token}` } })).json();
    assert.equal(after.entitlement.tier, 'odogwu');
  });
});
