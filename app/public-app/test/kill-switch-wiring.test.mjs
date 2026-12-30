// Kill switches persist in admin and enforce in the user app.
// One shared file, read fresh per gated request, fail closed on a
// corrupt file. Payment webhooks stay open so paid grants land.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { createVendorClients } from '../vendors.mjs';
import {
  KILL_SWITCH_DEFAULTS, readKillSwitches, writeKillSwitch, isEngaged,
} from '../../support/src/kill-switches.mjs';

const SECRET = 'local-placeholder-webhook-secret';
const sign512 = (raw) => createHmac('sha512', SECRET).update(raw).digest('hex');

function harness(env = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'kill-switch-'));
  const path = join(dir, 'switches.json');
  let t = Date.parse('2026-12-19T12:00:00Z');
  const server = createApp({
    now: () => new Date(t), boardDir: '/nonexistent',
    env: { GOAT_KILL_SWITCH_PATH: path, ...env },
  });
  return {
    server, path, advance: (ms) => { t += ms; },
    set: (name, engaged) => writeKillSwitch(path, name, engaged,
      { updatedBy: 'test', reason: 'test toggle' }),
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

test('defaults: built surfaces open, unknown name engaged, missing file is defaults', () => {
  assert.equal(Object.keys(KILL_SWITCH_DEFAULTS).length, 9);
  for (const [name, engaged] of Object.entries(KILL_SWITCH_DEFAULTS)) {
    assert.equal(engaged, false, `${name} defaults open`);
  }
  const state = readKillSwitches(join(tmpdir(), 'no-such-kill-switch-file.json'));
  assert.equal(isEngaged(state, 'feature:payments'), false);
  assert.equal(isEngaged(state, 'feature:nope'), true);
});

test('payments stopped: both checkouts refuse 503, no record, signed webhook still grants', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'pay@example.com');
    const open = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    assert.equal(open.status, 201, JSON.stringify(open.body));
    const { reference, amountMinor } = open.body.checkout;
    const before = h.server.goat.db.data.checkouts.length;
    h.set('feature:payments', true);
    for (const path of ['/api/payments/checkout', '/api/billing/checkout']) {
      const r = await post(base, path,
        { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
      assert.equal(r.status, 503, path);
      assert.equal(r.body.error, 'surface_stopped', path);
      assert.equal(r.body.switch, 'feature:payments', path);
    }
    assert.equal(h.server.goat.db.data.checkouts.length, before);
    const raw = JSON.stringify({ id: 'evt_kill_1', type: 'charge.success',
      status: 'success', reference, amountMinor, currency: 'NGN' });
    const hook = await post(base, '/api/payments/webhook', raw, null,
      { 'x-local-signature': sign512(raw) });
    assert.equal(hook.status, 200, JSON.stringify(hook.body));
    assert.equal(hook.body.entitlementGranted, true);
  } finally { h.server.close(); }
});

test('challenge, code hub and conversion posts refuse 503 when engaged', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'surfaces@example.com');
    h.set('feature:challenge', true);
    h.set('feature:code-hub', true);
    h.set('feature:conversion', true);
    const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
    const cases = [
      ['/api/challenge/submit', { tier: 'jjc', legs: [
        { eventId: 'e1', selection: 'Home win', odds: 2.5, kickoffAt },
        { eventId: 'e2', selection: 'Over 1.5', odds: 2.4, kickoffAt }] }, u.token, 'feature:challenge'],
      ['/api/code-hub', { bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123', legs: 3, totalOdds: 3.1 }, u.token, 'feature:code-hub'],
      ['/api/convert/guest', { idempotencyKey: 'g1', targetBookmaker: 'Betway', legs: [] }, null, 'feature:conversion'],
      ['/api/convert/fan-out', { targetBookmakers: ['Betway'], legs: [] }, u.token, 'feature:conversion'],
      ['/api/convert/fan-out/job', { targetBookmakers: ['Betway'], legs: [] }, u.token, 'feature:conversion'],
    ];
    for (const [path, body, token, name] of cases) {
      const r = await post(base, path, body, token);
      assert.equal(r.status, 503, `${path} ${JSON.stringify(r.body)}`);
      assert.equal(r.body.error, 'surface_stopped', path);
      assert.equal(r.body.switch, name, path);
    }
    // Reads stay open.
    assert.equal((await fetch(base + '/api/code-hub')).status, 200);
    assert.equal((await fetch(base + '/api/convert/guest')).status, 200);
  } finally { h.server.close(); }
});

test('chat stopped before quota on web and telegram channel, no job created', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'chat@example.com');
    const co = await post(base, '/api/payments/checkout',
      { tier: 'odogwu', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    await post(base, '/api/payments/simulate-success', { reference: co.body.checkout.reference });
    h.set('feature:llm-chat', true);
    const r = await post(base, '/api/chat', { message: 'analyse this' }, u.token);
    assert.equal(r.status, 503, JSON.stringify(r.body));
    assert.equal(r.body.error, 'surface_stopped');
    assert.equal(r.body.switch, 'feature:llm-chat');
    assert.equal(r.body.quota.queries.used, 0);
    const tg = await h.server.goat.chatTelegram.submitChat(
      { userId: u.user.id, message: 'analyse this', channel: 'telegram' });
    assert.equal(tg.ok, false);
    assert.equal(tg.reason, 'surface_stopped');
    assert.equal(tg.quota.queries.used, 0);
    assert.equal(h.server.goat.db.data.chatJobs.length, 0);
  } finally { h.server.close(); }
});

test('queued job rechecks at release: switch engaged after queueing cancels, no vendor call', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'queued@example.com');
    const co = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    await post(base, '/api/payments/simulate-success', { reference: co.body.checkout.reference });
    const q = await post(base, '/api/chat', { message: 'analyse this' }, u.token);
    assert.equal(q.body.status, 'queued', JSON.stringify(q.body));
    h.set('feature:llm-chat', true);
    h.advance(61000);
    const st = await (await fetch(`${base}/api/chat/status?id=${q.body.jobId}`,
      { headers: { authorization: `Bearer ${u.token}` } })).json();
    assert.equal(st.status, 'cancelled', JSON.stringify(st));
    assert.equal(st.cancelReason, 'surface_stopped');
    assert.equal(st.aiMode, 'not-called');
    assert.equal(st.reply, null);
    // Charged at enqueue, refunded once when the kill switch
    // cancels at release, so effective use returns to zero.
    assert.equal(st.quota.queries.used, 0);
    assert.equal(st.quotaRefund.refunded, true);
    assert.equal(st.quotaRefund.reason, 'surface_stopped');
  } finally { h.server.close(); }
});

test('provider switches: gemini stopped falls back stripped, deepseek stopped never called, both stopped no network', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'kill-provider-'));
  const path = join(dir, 'switches.json');
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url: String(url), body: opts?.body || '' });
    const payload = String(url).includes('deepseek')
      ? { choices: [{ message: { content: 'fallback reply' } }] }
      : null;
    if (!payload) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => payload };
  };
  const env = { GOAT_KILL_SWITCH_PATH: path,
    GEMINI_API_KEY: 'test-gemini-key', DEEPSEEK_API_KEY: 'test-deepseek-key' };
  const vendors = createVendorClients({ env, fetchImpl });

  writeKillSwitch(path, 'provider:gemini', true, { updatedBy: 'test', reason: 'drill' });
  const fb = await vendors.ai.chat({ prompt: 'mail me at a@example.com about odds' });
  assert.equal(fb.ok, true, JSON.stringify(fb));
  assert.equal(fb.provider, 'deepseek');
  assert.equal(calls.length, 1);
  assert.ok(calls[0].url.includes('deepseek'));
  assert.ok(!calls[0].body.includes('a@example.com'), 'fallback stays stripped');

  writeKillSwitch(path, 'provider:gemini', false, { updatedBy: 'test', reason: 'drill' });
  writeKillSwitch(path, 'provider:deepseek', true, { updatedBy: 'test', reason: 'drill' });
  calls.length = 0;
  const noFallback = await vendors.ai.chat({ prompt: 'odds?' });
  assert.equal(noFallback.ok, false);
  assert.equal(noFallback.mode, 'vendor-error');
  // Test-change-reason: main now retries Gemini Flash-Lite before the
  // DeepSeek fallback, so both calls stay on Gemini and DeepSeek is
  // never called while its switch is engaged.
  assert.ok(calls.length >= 1, 'gemini attempted');
  assert.ok(calls.every((c) => c.url.includes('generativelanguage')), 'only gemini called');
  assert.equal(noFallback.fallbackGate, 'deepseek_stopped');

  writeKillSwitch(path, 'provider:gemini', true, { updatedBy: 'test', reason: 'drill' });
  calls.length = 0;
  const both = await vendors.ai.chat({ prompt: 'odds?' });
  assert.equal(both.ok, false);
  assert.equal(both.mode, 'vendor-error');
  assert.equal(both.error, 'providers_stopped');
  assert.equal(calls.length, 0, 'no network call when both stopped');
});

test('corrupt switch file fails closed on gated routes', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'corrupt@example.com');
    writeFileSync(h.path, '{not json');
    const co = await post(base, '/api/payments/checkout',
      { tier: 'jjc', days: 1, provider: 'paystack', country: 'NG' }, u.token);
    assert.equal(co.status, 503);
    assert.equal(co.body.error, 'surface_stopped');
    const guest = await post(base, '/api/convert/guest',
      { idempotencyKey: 'g1', targetBookmaker: 'Betway', legs: [] });
    assert.equal(guest.status, 503);
    const state = readKillSwitches(h.path);
    assert.equal(isEngaged(state, 'bundle:publish'), true);
  } finally { h.server.close(); }
});
