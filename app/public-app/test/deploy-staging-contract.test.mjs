// Deploy staging contract, third offline slice. Staging is the
// first public deploy in test mode, so it must not behave like
// localhost: no simulate grant, no repo-known placeholder webhook
// secrets, no live keys, no local-only env names. Offline only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createApp } from '../server.mjs';
import { validateEnv } from '../../liveproof-publicapp/liveproof.mjs';
import { createPayments } from '../../payments/payments.mjs';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const PLACEHOLDER = 'local-placeholder-webhook-secret';

async function boot(env) {
  // Deployed boot requires Neon subscriber storage and explicit
  // shared control paths. The offline fake carries the commit
  // contract with no network, so staging behaviour stays proven.
  const subscriberStorage = {
    mode: 'neon', label: 'Neon subscriber storage', version: 0,
    state: { localDb: {}, paymentsState: null },
    async commit() { return { version: 1 }; },
  };
  const server = createApp({
    env: { GOAT_KILL_SWITCH_PATH: '/tmp/goat-staging-kill.json',
      GOAT_ANNOUNCEMENTS_PATH: '/tmp/goat-staging-announcements.json',
      ...env },
    subscriberStorage,
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, headers = {} } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json', ...headers },
      ...(body === undefined ? {} : { body: typeof body === 'string' ? body : JSON.stringify(body) }),
    });
    return { status: res.status, json: await res.json().catch(() => ({})) };
  };
  return { server, call };
}

test('validateEnv names staging and refuses local stand-ins', () => {
  assert.deepEqual(validateEnv({ GOAT_ENV: 'staging' }), { ok: true, mode: 'staging', problems: [] });
  assert.equal(validateEnv({}).mode, 'local');
  for (const [env, problem] of [
    [{ GOAT_ALLOW_SIMULATE: '1' }, 'GOAT_ALLOW_SIMULATE:simulate_enabled_in_staging'],
    [{ GOAT_LOCAL_WEBHOOK_SECRET: 'anything' }, 'GOAT_LOCAL_WEBHOOK_SECRET:local_only_in_staging'],
    [{ PAYSTACK_HELPER_PATH: '/tmp/helper' }, 'PAYSTACK_HELPER_PATH:local_only_in_staging'],
    [{ PAYSTACK_SECRET_KEY: 'sk_live_abc123' }, 'PAYSTACK_SECRET_KEY:live_key_in_staging'],
    [{ CLERK_SECRET_KEY: 'sk_live_abc123' }, 'CLERK_SECRET_KEY:live_key_in_staging'],
    [{ TELEGRAM_WEBHOOK_SECRET: PLACEHOLDER }, 'TELEGRAM_WEBHOOK_SECRET:placeholder_value'],
  ]) {
    const r = validateEnv({ GOAT_ENV: 'staging', ...env });
    assert.equal(r.ok, false, JSON.stringify(env));
    assert.ok(r.problems.includes(problem), `${problem} in ${r.problems}`);
    assert.ok(!JSON.stringify(r).includes('abc123'), 'values never echo');
  }
  // Test-shaped keys stay allowed in staging.
  assert.equal(validateEnv({ GOAT_ENV: 'staging', PAYSTACK_SECRET_KEY: 'sk_test_abc123' }).ok, true);
  // A production slot still wins over a staging slot.
  assert.equal(validateEnv({ GOAT_ENV: 'staging', NODE_ENV: 'production' }).mode, 'production');
});

test('staging boot: simulate and placeholder webhooks grant nothing', async () => {
  const { server, call } = await boot({ GOAT_ENV: 'staging' });
  try {
    const health = await call('/health');
    assert.equal(health.status, 200);
    assert.equal(health.json.envMode, 'staging');
    const reg = await call('/api/auth/register', {
      method: 'POST',
      body: { email: 'staging@example.com', password: 'staging-password-1', ageDeclared18: true, legalVersion: '2026-12-draft' },
    });
    assert.equal(reg.status, 403, 'placeholder register is unreachable in staging, W0-05');
    const login = await call('/api/auth/login', {
      body: { password: 'fake-staging-password', email: 'staging@example.com' }, method: 'POST',
    });
    assert.equal(login.status, 403, 'placeholder login is unreachable in staging, W0-05');
    const co = await call('/api/payments/checkout', {
      method: 'POST', body: { tier: 'jjc', days: 1, provider: 'paystack' },
    });
    assert.equal(co.status, 401, 'no placeholder session can check out in staging');
    const reference = 'forged-reference';
    const amountMinor = 100000;

    const sim = await call('/api/payments/simulate-success', { method: 'POST', body: { reference } });
    assert.equal(sim.status, 404, 'simulate must not exist in staging');

    const raw = JSON.stringify({ id: 'evt_forged', type: 'charge.success', status: 'success', reference, amountMinor, currency: 'NGN' });
    const sig = createHmac('sha512', PLACEHOLDER).update(raw).digest('hex');
    const forged = await call('/api/payments/webhook', { method: 'POST', body: raw, headers: { 'x-local-signature': sig } });
    assert.equal(forged.status, 422);
    assert.equal(forged.json.entitlementGranted, false);

    const billingRaw = JSON.stringify({ id: 'evt_forged2', event: 'charge.success', data: { reference, amount: amountMinor, currency: 'NGN', status: 'success' } });
    const billingSig = createHmac('sha512', PLACEHOLDER).update(billingRaw).digest('hex');
    const billing = await call('/api/billing/webhook/paystack', {
      method: 'POST', body: billingRaw, headers: { 'x-paystack-signature': billingSig },
    });
    assert.equal(billing.status, 422);
    assert.equal(billing.json.entitlementGranted, false);

    const tg = await call('/api/telegram/webhook', {
      method: 'POST', body: { update_id: 1 }, headers: { 'x-telegram-bot-api-secret-token': PLACEHOLDER },
    });
    assert.equal(tg.status, 401, 'placeholder telegram secret must not answer in staging');
    const parity = await call('/api/telegram/parity?telegramId=1', {
      headers: { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' },
    });
    assert.equal(parity.status, 401);

    const ent = await call('/api/payments/entitlement');
    assert.equal(ent.status, 401, 'no forged path granted a pass or a session');
  } finally {
    server.close();
  }
});

test('staging telegram webhook accepts the canonical secret name', async () => {
  const { server, call } = await boot({ GOAT_ENV: 'staging', TELEGRAM_WEBHOOK_SECRET: 'whsec-staging-9f27c1' });
  try {
    const ok = await call('/api/telegram/webhook', {
      method: 'POST', body: {}, headers: { 'x-telegram-bot-api-secret-token': 'whsec-staging-9f27c1' },
    });
    assert.notEqual(ok.status, 401, 'canonical TELEGRAM_WEBHOOK_SECRET must be read');
    const bad = await call('/api/telegram/webhook', {
      method: 'POST', body: {}, headers: { 'x-telegram-bot-api-secret-token': PLACEHOLDER },
    });
    assert.equal(bad.status, 401);
  } finally {
    server.close();
  }
});

test('billing webhook secrets are per provider, unknown provider refused', () => {
  const billing = createPayments({
    env: {}, webhookSecret: 'paystack-test-secret-1', bachsWebhookSecret: 'bachs-test-secret-2',
    confirmSecret: null,
  });
  const raw = JSON.stringify({ id: 'evt_1', event: 'charge.success', data: { reference: 'nope', amount: 100, currency: 'NGN', status: 'success' } });
  const paySig = createHmac('sha512', 'paystack-test-secret-1').update(raw).digest('hex');
  const bachsSig = createHmac('sha256', 'bachs-test-secret-2').update(raw).digest('hex');
  // Right secret, unknown reference: signature stage passed.
  assert.equal(billing.handleWebhook(raw, paySig, { provider: 'paystack' }).reason, 'unknown_reference');
  assert.equal(billing.handleWebhook(raw, bachsSig, { provider: 'bachs' }).reason, 'unknown_reference');
  // Cross-rail signatures fail at the signature stage.
  assert.equal(billing.handleWebhook(raw, paySig, { provider: 'bachs' }).reason, 'bad_signature');
  assert.equal(billing.handleWebhook(raw, bachsSig, { provider: 'paystack' }).reason, 'bad_signature');
  assert.equal(billing.handleWebhook(raw, paySig, { provider: 'evil' }).reason, 'unknown_provider');
  // No confirm secret in a deployed shape: cards refuse, never throw.
  assert.equal(billing.issueConfirmCard({ action: 'x' }).reason, 'confirm_not_configured');
  assert.equal(billing.redeemConfirmCard('a.b', {}).reason, 'confirm_not_configured');
});

test('compose validator refuses staging contract regressions', () => {
  const files = {
    dockerfile: readFileSync(join(root, 'deploy/Dockerfile'), 'utf8'),
    compose: readFileSync(join(root, 'deploy/docker-compose.coolify.yml'), 'utf8'),
    dockerignore: readFileSync(join(root, '.dockerignore'), 'utf8'),
  };
  assert.equal(validateDeployConfig(files).ok, true);
  for (const line of [
    '      GOAT_ALLOW_SIMULATE: "1"',
    '      GOAT_LOCAL_WEBHOOK_SECRET: "${GOAT_LOCAL_WEBHOOK_SECRET}"',
    '      PAYSTACK_HELPER_PATH: "/srv/helper"',
    '      GOAT_ENV: "production"',
  ]) {
    const compose = files.compose.replace('      GOAT_ENV: "staging"', `      GOAT_ENV: "staging"\n${line}`);
    assert.equal(validateDeployConfig({ ...files, compose }).ok, false, line);
  }
  for (const [label, mutate] of [
    ['privileged', (c) => c.replace('    read_only: true', '    read_only: true\n    privileged: true')],
    ['host network', (c) => c.replace('    read_only: true', '    read_only: true\n    network_mode: host')],
    ['cap_add', (c) => c.replace('    cap_drop:', '    cap_add:\n      - SYS_ADMIN\n    cap_drop:')],
    ['bind mount', (c) => c.replace('- app-data:/data', '- /etc:/data')],
  ]) {
    assert.equal(validateDeployConfig({ ...files, compose: mutate(files.compose) }).ok, false, label);
  }
});
