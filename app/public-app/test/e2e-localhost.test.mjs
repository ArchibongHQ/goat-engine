// End-to-end localhost path: register, sign in, dashboard real board,
// chat honest state, checkout webhook entitlement, Telegram link, admin
// route locked. Vendor steps stay labelled: no key means no vendor call
// is claimed. Fixture board is synthetic and test-only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

function fixtureBoardDir() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-e2e-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-16',
    slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'TEST06', legs: 2, combined_odds: 3.5 }],
    codes: {},
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-16',
    verdicts: [{
      eventId: 'e2e-1', home: 'Home FC', away: 'Away FC', league: 'Test League',
      verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8,
      c_hat: 70, lb_ev: 0.1, rationale: 'Synthetic fixture for e2e only.',
    }],
  }));
  return dir;
}

test('e2e localhost: account, real board dashboard, chat, entitlement, telegram, admin locked', async () => {
  const server = createApp({ env: {}, boardDir: fixtureBoardDir() });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token, headers = {} } = {}) => {
    const r = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try {
    assert.equal((await call('/health')).body.ok, true);
    const vendors = await call('/api/vendors');
    assert.ok(Object.values(vendors.body.vendors).every((v) => v.configured === false));

    const reg = await call('/api/auth/register', { method: 'POST', body: { email: 'e2e@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' } });
    assert.equal(reg.status, 201);
    assert.equal((await call('/api/auth/login', { method: 'POST', body: { email: 'e2e@example.com', password: 'wrong-password' } })).status, 401);
    const login = await call('/api/auth/login', { method: 'POST', body: { email: 'e2e@example.com', password: 'password123' } });
    assert.equal(login.status, 200);
    const token = login.body.token;
    assert.equal((await call('/api/auth/me', { token })).body.user.email, 'e2e@example.com');

    // Dashboard serves the real board bundle, tier-gated, not placeholder data.
    const free = await call('/api/dashboard', { token });
    assert.equal(free.status, 200);
    assert.equal(free.body.reports.status, 'published');
    assert.equal(free.body.reports.date, '2026-12-16');
    assert.deepEqual(free.body.slips, [], 'free trial has no slips');
    assert.notEqual(free.body.feelingLucky.status, 'placeholder');
    assert.equal(free.body.feelingLucky.available, false);

    // Checkout plus simulated webhook: labelled local, never vendor proof.
    const co = await call('/api/payments/checkout', { method: 'POST', token, body: { tier: 'odogwu', days: 1, provider: 'paystack' } });
    assert.equal(co.status, 201);
    assert.equal((await call('/api/payments/entitlement', { token })).body.entitlement, null);
    const sim = await call('/api/payments/simulate-success', { method: 'POST', body: { reference: co.body.checkout.reference } });
    assert.equal(sim.body.entitlementGranted, true);
    assert.match(sim.body.note, /Local placeholder only/);
    assert.equal((await call('/api/payments/entitlement', { token })).body.entitlement.tier, 'odogwu');

    const paid = await call('/api/dashboard', { token });
    // All 63 emitted rows serve paid in contract order; steady_2
    // displays as Double Pick and is found by category, not index.
    assert.equal(paid.body.board51.length, 51);
    assert.equal(paid.body.board63.length, 63);
    const doublePick = paid.body.slips.find((s) => s.category === 'steady_2');
    assert.equal(doublePick.name, 'Double Pick');
    assert.equal(doublePick.code, 'TEST06', 'paid tier sees the real board code');
    assert.equal(paid.body.feelingLucky.code, null, 'Feeling Lucky code never served in app');

    // Chat: entitled, but no Gemini key in env, so honest not-vendor state.
    // Test-change-reason: the shared chat queue returns a labelled
    // placeholder reply text instead of null; aiMode still proves no
    // model was called, and the text says so in plain words.
    const chat = await call('/api/chat', { method: 'POST', token, body: { message: 'Analyse Home FC v Away FC' } });
    assert.equal(chat.body.entitled, true);
    assert.equal(chat.body.aiMode, 'local-placeholder');
    assert.match(chat.body.reply, /Local placeholder/);

    // Telegram bot code link (SEC-014: no caller-supplied identifier).
    const link = await call('/api/telegram/link-start', { method: 'POST', token, body: {} });
    assert.equal(link.status, 200, JSON.stringify(link.body));
    const redeem = await call('/api/telegram/webhook', { method: 'POST',
      headers: { 'x-telegram-bot-api-secret-token': 'local-placeholder-webhook-secret' },
      body: { update_id: 99001, message: { message_id: 1,
        text: `/link ${link.body.linkCode}`,
        from: { id: 515001, username: 'e2e' },
        chat: { id: 515001, type: 'private' } } } });
    assert.equal(redeem.status, 200, JSON.stringify(redeem.body));
    assert.equal((await call('/api/dashboard', { token })).body.profile.telegram.linked, true);

    // Admin route is never open unauthenticated.
    const admin = await call('/api/admin');
    assert.ok([401, 403, 404].includes(admin.status), `admin status ${admin.status}`);

    // No demo data prefilled on the page.
    const page = await (await fetch(base + '/')).text();
    assert.ok(!page.includes('demo-1') && !page.includes('demo-2'), 'no demo legs prefilled');
  } finally {
    server.close();
  }
});

test('chat response carries aiModel for an entitled vendor reply', async () => {
  const helperDir = mkdtempSync(join(tmpdir(), 'goat-e2e-helper-'));
  const helperPath = join(helperDir, 'helper.py');
  writeFileSync(helperPath, [
    'import json, sys',
    'print(json.dumps({"status": 200, "model": sys.argv[2], "text": "vendor reply", "error": None}))',
  ].join('\n'));
  // No GEMINI_CHAT_MODEL: the Helium default must reach the response, so a
  // restart without the env pin still reports the proven model.
  const server = createApp({ env: { GEMINI_HELPER_PATH: helperPath }, boardDir: fixtureBoardDir() });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token } = {}) => {
    const r = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try {
    await call('/api/auth/register', { method: 'POST', body: { email: 'model@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' } });
    const login = await call('/api/auth/login', { method: 'POST', body: { email: 'model@example.com', password: 'password123' } });
    const token = login.body.token;
    const co = await call('/api/payments/checkout', { method: 'POST', token, body: { tier: 'odogwu', days: 1, provider: 'paystack' } });
    await call('/api/payments/simulate-success', { method: 'POST', body: { reference: co.body.checkout.reference } });
    const chat = await call('/api/chat', { method: 'POST', token, body: { message: 'Analyse Home FC v Away FC' } });
    assert.equal(chat.body.entitled, true);
    assert.equal(chat.body.aiMode, 'vendor');
    assert.equal(chat.body.aiProvider, 'gemini');
    assert.equal(chat.body.aiModel, 'gemini-helium');
    assert.equal(chat.body.aiThinkingLevel, 'MEDIUM');
  } finally {
    server.close();
  }
});
