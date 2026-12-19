// Chat + Telegram link local proof. No live keys, no network: vendor
// fetch is injected, time is a fake clock, money is the local webhook
// placeholder. Covers billing first, tier delays, quotas, Gemini
// primary with DeepSeek fallback, link/unlink/relink, wrong-user
// rejection, shared account/plan/quota/history, webhook dedupe.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { writeFeatureFlag } from '../../support/src/feature-flags.mjs';

import { createChatTelegram } from '../chat-telegram.mjs';

const hashCode = (code) => createHash('sha256').update(String(code)).digest('hex');

const flagDir = mkdtempSync(join(tmpdir(), 'goat-flags-'));
const flagPath = join(flagDir, 'flags.json');
// Telegram parity defaults dark; this suite exercises the surface,
// so it turns the flag on the way admin would.
writeFeatureFlag(flagPath, 'telegram-parity', { enabled: true, owner: 'ops-owner',
  expiresAt: '2027-06-01T00:00:00.000Z', cohort: 'all', rolloutPercent: 100 });
function harness({ env = {}, fetchImpl, boardDir = '/nonexistent' } = {}) {
  let t = Date.parse('2026-12-16T12:00:00Z'); // 13:00 WAT
  const server = createApp({ now: () => new Date(t), env: { GOAT_FEATURE_FLAGS_PATH: flagPath, ...env }, fetchImpl, boardDir });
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
    if (n === 2 || n === 3) return { ok: false, status: 503, json: async () => ({}) };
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
    assert.match(calls[2].url, /gemini-3\.5-flash-lite/);
    assert.doesNotMatch(calls[3].body, /ai@example\.com|08031234567/);
    assert.match(calls[3].body, /1\.85/);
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

// Test-change-reason: reviewer blocker 1 replaces burn-every-code
// with a per-Telegram-user lockout; assertions below are unchanged,
// only the name now states the behaviour they prove.
test('link code guessing: five wrong guesses lock that Telegram user out', async () => {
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

// Reviewer blockers 1 to 3 plus lows (16 Dec 2026, slice 3e).
test('link guessing lockout is per Telegram user: five wrong guesses burn nobody else code', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const victim = await user(base, 'victim@example.com', 'jjc', 1);
    const other = await user(base, 'other@example.com', 'jjc', 1);
    const victimCode = (await (await post(base, '/api/telegram/link-start', {}, victim.token)).json()).linkCode;
    const otherCode = (await (await post(base, '/api/telegram/link-start', {}, other.token)).json()).linkCode;
    const wrong = ['000000', '111111', '222222'].find((c) => c !== victimCode && c !== otherCode);
    for (let i = 0; i < 5; i++) {
      assert.match(await svc.handleTelegramText({ telegramUserId: 801, text: `/link ${wrong}` }), /not recognised|expired|too many|locked/i);
    }
    // The victim code still works from the victim Telegram account.
    assert.match(await svc.handleTelegramText({ telegramUserId: 802, text: `/link ${victimCode}` }), /Linked/);
    // The attacker is locked out even with a correct code, and that
    // code is not burned: its owner can still use it.
    assert.match(await svc.handleTelegramText({ telegramUserId: 801, text: `/link ${otherCode}` }), /not recognised|expired|too many|locked/i);
    assert.match(await svc.handleTelegramText({ telegramUserId: 803, text: `/link ${otherCode}` }), /Linked/);
    // Lockout lasts 10 minutes, then the same Telegram user can link.
    h.advance(10 * 60e3 + 1000);
    const third = await user(base, 'third@example.com', 'jjc', 1);
    const thirdCode = (await (await post(base, '/api/telegram/link-start', {}, third.token)).json()).linkCode;
    assert.match(await svc.handleTelegramText({ telegramUserId: 801, text: `/link ${thirdCode}` }), /Linked/);
  } finally { h.server.close(); }
});

test('link code collision regenerates, expired codes are pruned and never shadow a live code', async () => {
  const mk = (codes) => {
    let t = Date.parse('2026-12-16T12:00:00Z');
    const db = {
      data: { users: [{ id: 'u1', email: 'u1@example.com' }, { id: 'u2', email: 'u2@example.com' }] },
      audit() {}, save() {},
    };
    const svc = createChatTelegram({
      db,
      payments: { entitlementFor: () => ({ tier: 'jjc' }) },
      vendors: { ai: { chat: async () => ({ mode: 'x', reply: 'y' }) }, errors: { capture: async () => {} } },
      now: () => t,
      codeGenerator: () => codes.shift(),
    });
    return { db, svc, advance: (ms) => { t += ms; } };
  };
  // Collision with a pending code: regenerate, never share a hash.
  {
    const { db, svc } = mk(['123456', '654321']);
    db.data.telegramLinkCodes.push({ userId: 'u2', codeHash: hashCode('123456'), expiresAt: Date.now() + 9e15, attempts: 0 });
    const start = svc.linkStart('u1');
    assert.equal(start.ok, true);
    assert.equal(start.linkCode, '654321');
    const hashes = db.data.telegramLinkCodes.map((c) => c.codeHash);
    assert.equal(new Set(hashes).size, hashes.length);
    assert.equal(svc.linkConfirm({ code: '123456', telegramUserId: 901 }).userId, 'u2');
    assert.equal(svc.linkConfirm({ code: '654321', telegramUserId: 902 }).userId, 'u1');
  }
  // Expired row with the same hash must not shadow the live row, and
  // linkStart prunes expired rows.
  {
    const { db, svc, advance } = mk(['333333']);
    const t0 = Date.parse('2026-12-16T12:00:00Z');
    db.data.telegramLinkCodes.push(
      { userId: 'u2', codeHash: hashCode('222222'), expiresAt: t0 - 1000, attempts: 0 },
      { userId: 'u1', codeHash: hashCode('222222'), expiresAt: t0 + 600e3, attempts: 0 },
      { userId: 'u2', codeHash: hashCode('444444'), expiresAt: t0 - 1000, attempts: 0 },
    );
    const r = svc.linkConfirm({ code: '222222', telegramUserId: 903 });
    assert.equal(r.ok, true); assert.equal(r.userId, 'u1');
    advance(1000);
    assert.equal(svc.linkStart('u2').linkCode, '333333');
    assert.equal(db.data.telegramLinkCodes.some((c) => c.codeHash === hashCode('444444')), false);
  }
});

test('queue then exclude: processDue never calls AI, job cancelled; paused job waits', async () => {
  let aiCalls = 0;
  const fetchImpl = async () => {
    aiCalls += 1;
    return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: 'model answer' }] } }] }) };
  };
  const h = harness({ env: { GEMINI_API_KEY: 'test-gemini' }, fetchImpl });
  const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const db = h.server.goat.db;
    const u = await user(base, 'queue-exclude@example.com', 'jjc', 1);
    const userId = db.data.users.find((x) => x.email === 'queue-exclude@example.com').id;
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    assert.match(await svc.handleTelegramText({ telegramUserId: 1001, text: `/link ${start.linkCode}` }), /Linked/);
    const q = await chat(base, u.token, 'secret queued question');
    assert.equal(q.status, 'queued');
    assert.equal((await post(base, '/api/dashboard/self-exclude', {}, u.token)).status, 200);
    h.advance(60000);
    await svc.processDue();
    assert.equal(aiCalls, 0);
    const job = db.data.chatJobs.find((j) => j.id === q.jobId);
    assert.equal(job.status, 'cancelled');
    assert.equal(job.aiMode, 'not-called');
    assert.equal(job.reply, null);
    for (const text of [`/status ${q.jobId}`, '/history', '/account', 'another question']) {
      const reply = await svc.handleTelegramText({ telegramUserId: 1001, text });
      assert.match(reply, /self-excluded|excluded/i, text);
      assert.doesNotMatch(reply, /secret queued question|queue-exclude@example\.com|model answer/);
    }
    assert.equal(aiCalls, 0);
    assert.match(await svc.handleTelegramText({ telegramUserId: 1001, text: '/help' }), /Commands/);
    assert.match(await svc.handleTelegramText({ telegramUserId: 1001, text: '/unlink' }), /Unlinked/);
    assert.equal(userId, job.userId);

    // Paused: due job is skipped, not answered and not cancelled.
    const p = await user(base, 'queue-pause@example.com', 'jjc', 1);
    const pq = await chat(base, p.token, 'paused question');
    assert.equal(pq.status, 'queued');
    assert.equal((await post(base, '/api/dashboard/pause', {}, p.token)).status, 200);
    h.advance(60000);
    await svc.processDue();
    assert.equal(aiCalls, 0);
    assert.equal(db.data.chatJobs.find((j) => j.id === pq.jobId).status, 'queued');
    db.data.users.find((x) => x.email === 'queue-pause@example.com').paused = false;
    await svc.processDue();
    assert.equal(aiCalls, 1);
    assert.equal(db.data.chatJobs.find((j) => j.id === pq.jobId).status, 'answered');
  } finally { h.server.close(); }
});

test('excluded and paused reads refused, linkConfirm after exclusion or pause refused', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const u = await user(base, 'reads@example.com', 'odogwu', 1);
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    assert.match(await svc.handleTelegramText({ telegramUserId: 1101, text: `/link ${start.linkCode}` }), /Linked/);
    assert.match(await svc.handleTelegramText({ telegramUserId: 1101, text: 'private history question' }), /Local placeholder/);
    assert.equal((await post(base, '/api/dashboard/self-exclude', {}, u.token)).status, 200);
    for (const text of ['/history', '/account', '/status job_whatever', 'hello']) {
      const reply = await svc.handleTelegramText({ telegramUserId: 1101, text });
      assert.match(reply, /self-excluded|excluded/i, text);
      assert.doesNotMatch(reply, /private history question|reads@example\.com/);
    }
    // Correct code, excluded owner: no link is created.
    const x = await user(base, 'link-excluded@example.com', 'jjc', 1);
    const xCode = (await (await post(base, '/api/telegram/link-start', {}, x.token)).json()).linkCode;
    assert.equal((await post(base, '/api/dashboard/self-exclude', {}, x.token)).status, 200);
    assert.match(await svc.handleTelegramText({ telegramUserId: 1102, text: `/link ${xCode}` }), /not recognised|expired|excluded/i);
    assert.equal(h.server.goat.db.data.telegramLinks.some((l) => String(l.telegramUserId) === '1102'), false);
    // Correct code, paused owner: refused too.
    const p = await user(base, 'link-paused@example.com', 'jjc', 1);
    const pCode = (await (await post(base, '/api/telegram/link-start', {}, p.token)).json()).linkCode;
    assert.equal((await post(base, '/api/dashboard/pause', {}, p.token)).status, 200);
    assert.match(await svc.handleTelegramText({ telegramUserId: 1103, text: `/link ${pCode}` }), /not recognised|expired|paused/i);
    assert.equal(h.server.goat.db.data.telegramLinks.some((l) => String(l.telegramUserId) === '1103'), false);
  } finally { h.server.close(); }
});

test('lows: export has no codeHash, pending code dies on delete, missing telegram id refused', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const db = h.server.goat.db;
    const u = await user(base, 'lows@example.com', 'jjc', 1);
    const userId = db.data.users.find((x) => x.email === 'lows@example.com').id;
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    const exp = await (await get(base, '/api/dashboard/export', u.token)).json();
    assert.equal(exp.telegramLinkCodes.length, 1);
    assert.equal('codeHash' in exp.telegramLinkCodes[0], false);
    assert.doesNotMatch(JSON.stringify(exp), new RegExp(hashCode(start.linkCode)));
    // Missing or invalid Telegram id never consumes the code.
    for (const telegramUserId of [undefined, null, '', 0, -1, 1.5, 'abc']) {
      const r = svc.linkConfirm({ code: start.linkCode, telegramUserId });
      assert.equal(r.ok, false, String(telegramUserId));
      assert.equal(r.reason, 'missing_telegram_id', String(telegramUserId));
    }
    assert.match(await svc.handleTelegramText({ text: `/link ${start.linkCode}` }), /not recognised|expired|missing/i);
    assert.equal(db.data.telegramLinkCodes.filter((c) => c.userId === userId).length, 1);
    assert.equal(db.data.telegramLinks.length, 0);
    // Delete while the code is still pending removes it.
    const del = await fetch(base + '/api/dashboard/account', { method: 'DELETE', headers: { authorization: `Bearer ${u.token}` } });
    assert.equal(del.status, 200);
    assert.equal(db.data.telegramLinkCodes.filter((c) => c.userId === userId).length, 0);
  } finally { h.server.close(); }
});

test('legacy telegramId reconciles with link rows both ways', async () => {
  const h = harness(); const base = await h.start();
  try {
    const svc = h.server.goat.chatTelegram;
    const db = h.server.goat.db;
    const u = await user(base, 'legacy@example.com', 'jjc', 1);
    db.data.users.find((x) => x.email === 'legacy@example.com').telegramId = '888001';
    const d = await (await get(base, '/api/dashboard', u.token)).json();
    assert.equal(d.telegram.linked, true);
    assert.equal(d.telegram.telegramId, '888001');
    assert.equal(svc.telegramStatus(db.data.users.find((x) => x.email === 'legacy@example.com').id).linked, true);
    assert.match(await svc.handleTelegramText({ telegramUserId: 888001, text: '/account' }), /legacy@example\.com/);
    // Legacy holder cannot be claimed by another account code.
    const u2 = await user(base, 'legacy-two@example.com', 'jjc', 1);
    const code2 = (await (await post(base, '/api/telegram/link-start', {}, u2.token)).json()).linkCode;
    assert.match(await svc.handleTelegramText({ telegramUserId: 888001, text: `/link ${code2}` }), /already linked to a different account/i);
    // Unlink clears the legacy field too, so nothing resurrects it.
    assert.equal((await post(base, '/api/telegram/unlink', {}, u.token)).status, 200);
    assert.equal(db.data.users.find((x) => x.email === 'legacy@example.com').telegramId, null);
    assert.match(await svc.handleTelegramText({ telegramUserId: 888001, text: '/account' }), /not linked/i);
    // New-flow link cannot be stolen through the legacy token redeem.
    const u3 = await user(base, 'legacy-three@example.com', 'jjc', 1);
    const code3 = (await (await post(base, '/api/telegram/link-start', {}, u3.token)).json()).linkCode;
    assert.match(await svc.handleTelegramText({ telegramUserId: 888002, text: `/link ${code3}` }), /Linked/);
    const u4 = await user(base, 'legacy-four@example.com', 'jjc', 1);
    const u4Id = db.data.users.find((x) => x.email === 'legacy-four@example.com').id;
    const issued = h.server.goat.auth.issueTelegramLink(u4Id);
    assert.equal(issued.ok, true);
    assert.equal(h.server.goat.auth.redeemTelegramLink(issued.token, '888002').reason, 'telegram_already_linked');
    assert.ok(u4.token);
  } finally { h.server.close(); }
});

// Merge with main (grounded chat, aiModel reporting, dashboard
// history): the shared queue must not drop those behaviours.
test('chat prompt is grounded in the board, reply carries aiModel, dashboard history records the query', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-chat-board-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-16', codes: { 'Steady 2': 'ABC123' },
    slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'ABC123', legs: 2, combined_odds: 2.4 }],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-16',
    verdicts: [{ eventId: 'sr:match:1', home: 'Arsenal', away: 'Chelsea', league: 'Premier League', verdict: 'SELECTION', market: 'Over 2.5', outcome: 'Yes', odds: 1.9, c_hat: 71, lb_ev: 0.05, rationale: 'Both sides create chances.' }],
  }));
  writeFileSync(join(dir, 'feeling_lucky_code.json'), JSON.stringify({ date: '2026-12-16', code: 'SECRETFL', totalOdds: 1.82, booked: 1 }));
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push(opts.body);
    return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: 'grounded answer' }] } }] }) };
  };
  const h = harness({ env: { GEMINI_API_KEY: 'test-gemini' }, fetchImpl, boardDir: dir });
  const base = await h.start();
  try {
    const u = await user(base, 'grounded@example.com', 'odogwu', 1);
    const r = await chat(base, u.token, 'Why Arsenal?');
    assert.equal(r.reply, 'grounded answer');
    assert.equal(r.aiProvider, 'gemini');
    assert.equal(r.aiModel, 'gemini-helium');
    assert.equal(r.aiThinkingLevel, 'MEDIUM');
    assert.equal(r.aiFallback, false);
    assert.equal(r.aiReceipt.model, 'gemini-helium');
    assert.match(calls[0], /Arsenal/);
    assert.match(calls[0], /Over 2\.5/);
    assert.match(calls[0], /never invent/i);
    assert.doesNotMatch(calls[0], /SECRETFL/);
    const d = await (await get(base, '/api/dashboard', u.token)).json();
    assert.equal(d.subscription.meters.queries.used, 1);
    assert.equal(d.history.queries.length, 1);
  } finally { h.server.close(); }
});

test('vendor error is reported with status and error, never masked as placeholder', async () => {
  const fetchImpl = async () => ({ ok: false, status: 400, json: async () => ({}) });
  const h = harness({ env: { GEMINI_API_KEY: 'test-gemini' }, fetchImpl });
  const base = await h.start();
  try {
    const u = await user(base, 'vendorerr@example.com', 'odogwu', 1);
    const r = await chat(base, u.token, 'analyse this');
    assert.equal(r.aiMode, 'vendor-error');
    assert.equal(r.aiStatus, 400);
    assert.match(String(r.aiError), /vendor_http_400/);
    assert.doesNotMatch(String(r.reply), /Local placeholder/);
  } finally { h.server.close(); }
  // Helper route returns a vendor-error object instead of throwing:
  // same rule, reply must not become the placeholder text.
  const db = { data: { users: [{ id: 'u1', email: 'u1@example.com' }] }, audit() {}, save() {} };
  const svc = createChatTelegram({
    db,
    payments: { entitlementFor: () => ({ tier: 'odogwu' }) },
    vendors: {
      ai: { chat: async () => ({ mode: 'vendor-error', provider: 'gemini', model: 'gemini-3.5-flash-lite', status: 400, error: 'key not valid', reply: null }) },
      errors: { capture: async () => {} },
    },
    now: () => Date.parse('2026-12-16T12:00:00Z'),
  });
  const r2 = await svc.submitChat({ userId: 'u1', message: 'analyse this' });
  assert.equal(r2.aiMode, 'vendor-error');
  assert.equal(r2.aiModel, 'gemini-3.5-flash-lite');
  assert.equal(r2.aiStatus, 400);
  assert.equal(r2.aiError, 'key not valid');
  assert.doesNotMatch(String(r2.reply), /Local placeholder/);
});

test('legacy auth unlink also clears the link row, nothing resurrects', async () => {
  const h = harness(); const base = await h.start();
  try {
    const u = await user(base, 'auth-unlink@example.com', 'jjc', 1);
    const start = await (await post(base, '/api/telegram/link-start', {}, u.token)).json();
    const svc = h.server.goat.chatTelegram;
    assert.match(await svc.handleTelegramText({ telegramUserId: 777001, text: `/link ${start.linkCode}` }), /Linked/);
    assert.equal((await post(base, '/api/auth/telegram/unlink', {}, u.token)).status, 200);
    const status = await (await get(base, '/api/telegram', u.token)).json();
    assert.equal(status.telegram.linked, false);
    const parity = await fetch(base + '/api/telegram/parity?telegramId=777001',
      { headers: { 'x-telegram-parity-secret': 'local-placeholder-parity-secret' } });
    assert.equal(parity.status, 404);
    assert.match(await svc.handleTelegramText({ telegramUserId: 777001, text: '/account' }), /not linked/i);
  } finally { h.server.close(); }
});
