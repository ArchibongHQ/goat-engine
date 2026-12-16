// Chat + Telegram link local proof. No live keys, no network: vendor
// fetch is injected, time is a fake clock, money is the local webhook
// placeholder. Covers billing first, tier delays, quotas, Gemini
// primary with DeepSeek fallback, link/unlink/relink, wrong-user
// rejection, shared account/plan/quota/history, webhook dedupe.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

function harness({ env = {}, fetchImpl } = {}) {
  let t = Date.parse('2026-12-16T12:00:00Z'); // 13:00 WAT
  const server = createApp({ now: () => new Date(t), env, fetchImpl, boardDir: '/nonexistent' });
  return {
    server,
    advance: (ms) => { t += ms; },
    async start() {
      await new Promise((r) => server.listen(0, '127.0.0.1', r));
      this.base = `http://127.0.0.1:${server.address().port}`;
      return this.base;
    },
  };
}
const post = (base, path, body, token, headers = {}) => fetch(base + path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
  body: JSON.stringify(body || {}),
});
const get = (base, path, token) => fetch(base + path, { headers: token ? { authorization: `Bearer ${token}` } : {} });
async function user(base, email, tier, days = 7) {
  // Test-change-reason: main legal gate (D27) needs the current legal
  // version accepted before /api/dashboard; harness registers with it,
  // same as dashboard.test.mjs. Assertions unchanged.
  const reg = await (await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' })).json();
  assert.ok(reg.token, JSON.stringify(reg));
  if (tier) {
    const co = await (await post(base, '/api/payments/checkout', { tier, days, provider: 'paystack' }, reg.token)).json();
    assert.ok(co.ok, JSON.stringify(co));
    const sim = await (await post(base, '/api/payments/simulate-success', { reference: co.checkout.reference })).json();
    assert.equal(sim.entitlementGranted, true);
  }
  return reg;
}
const chat = async (base, token, message, action) =>
  (await post(base, '/api/chat', { message, ...(action ? { action } : {}) }, token)).json();

test('billing first: signed-out and Free Trial never reach AI, quota untouched', async () => {
  const h = harness(); const base = await h.start();
  try {
    assert.equal((await post(base, '/api/chat', { tier: 'odogwu', message: 'hi' })).status, 401);
    const free = await user(base, 'free@example.com', null);
    const r = await chat(base, free.token, 'analyse this');
    assert.equal(r.ok, false); assert.equal(r.reason, 'tier_no_chat');
    assert.equal(r.aiMode, 'not-called'); assert.equal(r.quota.queries.limit, 0);
    const d = await (await get(base, '/api/dashboard', free.token)).json();
    assert.equal(d.subscription.meters.queries.used, 0);
  } finally { h.server.close(); }
});

test('delays deliver: JJC 60s, Obong Owo 10s, Odogwu instant, honest placeholder', async () => {
  const h = harness(); const base = await h.start();
  try {
    const jjc = await user(base, 'jjc@example.com', 'jjc', 1);
    const q = await chat(base, jjc.token, 'best market?');
    assert.equal(q.ok, true); assert.equal(q.status, 'queued'); assert.equal(q.waitMs, 60000);
    assert.equal(q.aiMode, 'not-called');
    let st = await (await get(base, `/api/chat/status?id=${q.jobId}`, jjc.token)).json();
    assert.equal(st.status, 'queued');
    h.advance(60000);
    st = await (await get(base, `/api/chat/status?id=${q.jobId}`, jjc.token)).json();
    assert.equal(st.status, 'answered'); assert.equal(st.aiMode, 'local-placeholder');
    assert.match(st.reply, /Local placeholder/); assert.match(st.reply, /no live Gemini key/i);

    const obong = await user(base, 'obong@example.com', 'obong-owo', 7);
    const q2 = await chat(base, obong.token, 'convert help');
    assert.equal(q2.waitMs, 10000); assert.equal(q2.status, 'queued');
    h.advance(10000);
    const st2 = await (await get(base, `/api/chat/status?id=${q2.jobId}`, obong.token)).json();
    assert.equal(st2.status, 'answered');

    const odogwu = await user(base, 'odogwu@example.com', 'odogwu', 1);
    const q3 = await chat(base, odogwu.token, 'now please');
    assert.equal(q3.waitMs, 0); assert.equal(q3.status, 'answered');
    assert.match(q3.reply, /Local placeholder/);
  } finally { h.server.close(); }
});

test('quota enforced per tier: Free 0, JJC 10+1, Obong 50+10, Odogwu 200+50', async () => {
  const h = harness(); const base = await h.start();
  try {
    const cases = [['jjc', 1, 10, 1], ['obong-owo', 7, 50, 10], ['odogwu', 1, 200, 50]];
    for (const [tier, days, queries, conversions] of cases) {
      const u = await user(base, `${tier}@example.com`, tier, days);
      for (let i = 0; i < queries; i++) assert.equal((await chat(base, u.token, `q${i}`)).ok, true, `${tier} q${i}`);
      const over = await chat(base, u.token, 'one too many');
      assert.equal(over.ok, false); assert.equal(over.reason, 'quota_exceeded');
      assert.equal(over.aiMode, 'not-called');
      for (let i = 0; i < conversions; i++) assert.equal((await chat(base, u.token, `c${i}`, 'convert')).ok, true, `${tier} c${i}`);
      const overC = await chat(base, u.token, 'convert too many', 'convert');
      assert.equal(overC.ok, false); assert.equal(overC.reason, 'quota_exceeded');
      const d = await (await get(base, '/api/dashboard', u.token)).json();
      assert.equal(d.subscription.meters.queries.used, queries);
      assert.equal(d.subscription.meters.conversions.used, conversions);
    }
  } finally { h.server.close(); }
});

test('Gemini primary through chat, DeepSeek fallback strips personal data', async () => {
  const calls = [];
  let n = 0;
  const fetchImpl = async (url, opts) => {
    calls.push({ url, body: opts.body }); n += 1;
    if (n === 1) return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: 'gemini answer' }] } }] }) };
    if (n === 2) return { ok: false, status: 500, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => ({ choices: [{ message: { content: 'deepseek answer' } }] }) };
  };
  const h = harness({ env: { GEMINI_API_KEY: 'test-gemini', DEEPSEEK_API_KEY: 'test-deepseek' }, fetchImpl });
  const base = await h.start();
  try {
    const u = await user(base, 'ai@example.com', 'odogwu', 1);
    const r1 = await chat(base, u.token, 'fixture story?');
    assert.equal(r1.aiProvider, 'gemini'); assert.equal(r1.reply, 'gemini answer');
    const r2 = await chat(base, u.token, 'mail me ai@example.com or 08031234567 about odds 1.85');
    assert.equal(r2.aiProvider, 'deepseek'); assert.equal(r2.reply, 'deepseek answer');
    assert.doesNotMatch(calls[2].body, /ai@example\.com|08031234567/);
    assert.match(calls[2].body, /1\.85/);
  } finally { h.server.close(); }
});

test('telegram link: web code, bot confirms identity, shared plan quota history, unlink relink, wrong user rejected', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'link@example.com', 'obong-owo', 7);
    const svc = h.server.goat.chatTelegram;
    // Unlinked bot user is rejected before AI.
    let reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: 'hello' });
    assert.match(reply, /not linked/i);
    // Wrong code rejected.
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    assert.match(start.linkCode, /^\d{6}$/);
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: '/link 000000' });
    if (start.linkCode !== '000000') assert.match(reply, /not recognised|expired/i);
    // Correct code: bot confirms same account and plan.
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: `/link ${start.linkCode}` });
    assert.match(reply, /Linked/); assert.match(reply, /Owo/); assert.match(reply, /link@example\.com/);
    // Code is single use: a second Telegram user cannot reuse it.
    reply = await svc.handleTelegramText({ telegramUserId: 222, handle: '@other', text: `/link ${start.linkCode}` });
    assert.match(reply, /not recognised|expired/i);
    // Same Telegram id cannot be claimed by a different web account.
    const u2 = await user(base, 'second@example.com', 'jjc', 1);
    const start2 = await (await post(base, '/api/telegram/link-start', {}, u2.token)).json();
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: `/link ${start2.linkCode}` });
    assert.match(reply, /already linked to a different account/i);
    // Bot chat shares quota and history with web (Obong 10s delay).
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: 'telegram question' });
    assert.match(reply, /10 seconds/);
    const hist = await (await get(base, '/api/chat/history', u.token)).json();
    assert.equal(hist.history.length, 1);
    assert.equal(hist.history[0].channel, 'telegram');
    const d = await (await get(base, '/api/dashboard', u.token)).json();
    assert.equal(d.telegram.linked, true); assert.equal(d.telegram.handle, '@linkuser');
    assert.equal(d.subscription.meters.queries.used, 1);
    assert.equal(d.subscription.meters.queries.limit, 50);
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: '/account' });
    assert.match(reply, /49 of 50 queries left/);
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: '/history' });
    assert.match(reply, /telegram question/);
    // Unlink from web, bot loses access, relink works.
    const un = await (await post(base, '/api/telegram/unlink', {}, u.token)).json();
    assert.equal(un.ok, true);
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: '/account' });
    assert.match(reply, /not linked/i);
    const start3 = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    reply = await svc.handleTelegramText({ telegramUserId: 111, handle: '@linkuser', text: `/link ${start3.linkCode}` });
    assert.match(reply, /Linked/);
  } finally { h.server.close(); }
});

test('telegram webhook local: secret checked, update deduped, kill switch spares web', async () => {
  const h = harness({ env: { GOAT_TELEGRAM_WEBHOOK_SECRET: 'local-test-secret' } });
  const base = await h.start();
  try {
    const u = await user(base, 'hook@example.com', 'odogwu', 1);
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    const update = { update_id: 9001, message: { from: { id: 333, username: 'hookuser' }, text: `/link ${start.linkCode}` } };
    assert.equal((await post(base, '/api/telegram/webhook', update, null, { 'x-telegram-bot-api-secret-token': 'wrong' })).status, 401);
    const ok = await post(base, '/api/telegram/webhook', update, null, { 'x-telegram-bot-api-secret-token': 'local-test-secret' });
    assert.equal(ok.status, 200);
    assert.match((await ok.json()).reply, /Linked/);
    const dup = await post(base, '/api/telegram/webhook', update, null, { 'x-telegram-bot-api-secret-token': 'local-test-secret' });
    assert.equal((await dup.json()).action, 'duplicate-ignored');
    const chatUpdate = { update_id: 9002, message: { from: { id: 333, username: 'hookuser' }, text: 'webhook question' } };
    const r = await (await post(base, '/api/telegram/webhook', chatUpdate, null, { 'x-telegram-bot-api-secret-token': 'local-test-secret' })).json();
    assert.match(r.reply, /Local placeholder/);
  } finally { h.server.close(); }

  const h2 = harness({ env: { GOAT_TELEGRAM_WEBHOOK_SECRET: 'local-test-secret', GOAT_TELEGRAM_BOT_DISABLED: '1' } });
  const base2 = await h2.start();
  try {
    const r = await post(base2, '/api/telegram/webhook', { update_id: 1, message: { from: { id: 1 }, text: 'hi' } }, null, { 'x-telegram-bot-api-secret-token': 'local-test-secret' });
    assert.equal(r.status, 503);
    assert.equal((await get(base2, '/health')).status, 200);
  } finally { h2.server.close(); }
});

// Reviewer findings 1, 2, 4, 5 (16 Dec 2026): invalid-tier guard
// matrix, pause/self-exclude reaching Telegram, delete/export
// covering chat and link rows, link-code guessing limit.
test('invalid-tier guard matrix: bogus tier never echoes, never meters, entitled tier wins', async () => {
  const h = harness(); const base = await h.start();
  try {
    const raw = async (body, token) => {
      const r = await post(base, '/api/chat', body, token);
      return { status: r.status, body: await r.json() };
    };
    let r = await raw({ tier: 'bogus-tier', message: 'hi' });
    assert.equal(r.status, 400); assert.equal(r.body.error, 'invalid_tier');
    assert.doesNotMatch(JSON.stringify(r.body), /bogus-tier/);
    r = await raw({ tier: 'odogwu', message: 'hi' });
    assert.equal(r.status, 401);
    for (const tier of [null, { x: 1 }, '__proto__', 42]) {
      r = await raw({ tier, message: 'hi' });
      assert.equal(r.status, 400, JSON.stringify(tier));
      assert.doesNotMatch(JSON.stringify(r.body), /__proto__/);
    }
    const free = await user(base, 'guard-free@example.com', null);
    r = await raw({ tier: 'bogus-tier', message: 'hi' }, free.token);
    assert.equal(r.status, 400); assert.doesNotMatch(JSON.stringify(r.body), /bogus-tier/);
    let d = await (await get(base, '/api/dashboard', free.token)).json();
    assert.equal(d.subscription.meters.queries.used, 0);
    const jjc = await user(base, 'guard-jjc@example.com', 'jjc', 1);
    for (const tier of ['bogus-tier', 'odogwu']) {
      r = await raw({ tier, message: 'hi' }, jjc.token);
      assert.equal(r.status, 200, tier);
      assert.equal(r.body.status, 'queued'); assert.equal(r.body.waitMs, 60000);
      assert.equal(r.body.tier, 'jjc');
    }
    r = await raw({ message: { x: 1 } }, jjc.token);
    assert.equal(r.status, 422); assert.equal(r.body.ok, false);
    d = await (await get(base, '/api/dashboard', jjc.token)).json();
    assert.equal(d.subscription.meters.queries.used, 2);
  } finally { h.server.close(); }
});

test('pause and self-exclude reach Telegram: refusal, quota unchanged, AI not called', async () => {
  let aiCalls = 0;
  const fetchImpl = async () => {
    aiCalls += 1;
    return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: 'model answer' }] } }] }) };
  };
  const h = harness({ env: { GEMINI_API_KEY: 'test-gemini' }, fetchImpl });
  const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const cases = [['paused@example.com', 501, '/api/dashboard/pause', /paused/i],
      ['excluded@example.com', 502, '/api/dashboard/self-exclude', /self-excluded|excluded/i]];
    for (const [email, tgId, route, pattern] of cases) {
      const u = await user(base, email, 'odogwu', 1);
      const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
      assert.match(await svc.handleTelegramText({ telegramUserId: tgId, text: `/link ${start.linkCode}` }), /Linked/);
      assert.equal((await post(base, route, {}, u.token)).status, 200);
      const before = aiCalls;
      const reply = await svc.handleTelegramText({ telegramUserId: tgId, text: 'analyse this' });
      assert.match(reply, pattern);
      assert.equal(aiCalls, before);
      const direct = await svc.submitChat({ userId: u.id || h.server.goat.db.data.users.find((x) => x.email === email).id, message: 'hi', channel: 'telegram' });
      assert.equal(direct.ok, false); assert.equal(direct.aiMode, 'not-called');
      assert.equal(direct.quota.queries.used, 0);
    }
    // Deleted or unknown user cannot chat either.
    const ghost = await svc.submitChat({ userId: 'usr_ghost', message: 'hi', channel: 'telegram' });
    assert.equal(ghost.ok, false); assert.equal(ghost.aiMode, 'not-called');
  } finally { h.server.close(); }
});

test('export and delete cover chat jobs and telegram link rows', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const db = h.server.goat.db;
    const u = await user(base, 'delete@example.com', 'odogwu', 1);
    const userId = db.data.users.find((x) => x.email === 'delete@example.com').id;
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    let exp = await (await get(base, '/api/dashboard/export', u.token)).json();
    assert.equal(exp.telegramLinkCodes.length, 1);
    assert.match(await svc.handleTelegramText({ telegramUserId: 601, handle: '@deluser', text: `/link ${start.linkCode}` }), /Linked/);
    assert.match(await svc.handleTelegramText({ telegramUserId: 601, text: 'remember this question' }), /Local placeholder/);
    const d = await (await get(base, '/api/dashboard', u.token)).json();
    assert.equal(d.telegram.linked, true);
    assert.equal(d.profile.telegram.linked, true);
    assert.equal(d.profile.telegram.handle, '@deluser');
    exp = await (await get(base, '/api/dashboard/export', u.token)).json();
    assert.equal(exp.chatJobs.length, 1);
    assert.match(JSON.stringify(exp.chatJobs), /remember this question/);
    assert.equal(exp.telegramLinks.length, 1);
    assert.equal(exp.telegramLinks[0].handle, '@deluser');
    const del = await fetch(base + '/api/dashboard/account', { method: 'DELETE', headers: { authorization: `Bearer ${u.token}` } });
    assert.equal(del.status, 200);
    assert.equal(db.data.chatJobs.filter((j) => j.userId === userId).length, 0);
    assert.equal(db.data.telegramLinks.filter((l) => l.userId === userId).length, 0);
    assert.equal(db.data.telegramLinkCodes.filter((c) => c.userId === userId).length, 0);
    const reply = await svc.handleTelegramText({ telegramUserId: 601, text: '/account' });
    assert.match(reply, /not linked/i);
    // Orphan link row for a missing user must not crash the bot.
    db.data.telegramLinks.push({ userId: 'usr_gone', telegramUserId: '602', handle: '@gone', linkedAt: Date.now() });
    assert.match(await svc.handleTelegramText({ telegramUserId: 602, text: '/account' }), /not linked/i);
  } finally { h.server.close(); }
});

test('link code guessing: five wrong guesses invalidate the pending code', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const u = await user(base, 'guess@example.com', 'jjc', 1);
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    const wrong = start.linkCode === '000000' ? '111111' : '000000';
    for (let i = 0; i < 5; i++) {
      assert.match(await svc.handleTelegramText({ telegramUserId: 701, text: `/link ${wrong}` }), /not recognised|expired/i);
    }
    assert.match(await svc.handleTelegramText({ telegramUserId: 701, text: `/link ${start.linkCode}` }), /not recognised|expired/i);
    assert.equal(h.server.goat.db.data.telegramLinks.length, 0);
  } finally { h.server.close(); }
});
