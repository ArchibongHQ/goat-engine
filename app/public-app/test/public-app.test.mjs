import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp, PRICES } from '../server.mjs';

let server, base;
before(async () => {
  server = createApp();
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

let token;
const post = async (path, body, auth = true) => {
  if (auth && !token) {
    const r = await fetch(base + '/api/auth/register', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email: 'p0@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }) });
    token = (await r.json()).token;
  }
  const headers = { 'content-type': 'application/json', ...(auth && token ? { authorization: `Bearer ${token}` } : {}) };
  const r = await fetch(base + path, { method: 'POST', headers, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('health is local only, no money', async () => {
  const b = await (await fetch(base + '/health')).json();
  assert.equal(b.ok, true); assert.equal(b.money, false); assert.equal(b.subscriberData, false);
});

test('home page serves dashboard sections', async () => {
  const html = await (await fetch(base + '/')).text();
  for (const s of ['Weekly Challenge', 'Code Hub', 'Rewards', 'Chat', '18+']) assert.ok(html.includes(s), s);
  assert.ok(!html.includes('—'), 'no em dash');
});

test('tiers carry decided prices and delays', async () => {
  const { tiers } = await (await fetch(base + '/api/tiers')).json();
  const byId = Object.fromEntries(tiers.map((t) => [t.id, t]));
  assert.equal(byId.jjc.prices[0].naira, 200);
  assert.equal(byId['obong-owo'].prices[1].naira, 5999);
  assert.equal(byId.odogwu.prices[2].naira, 9999);
  assert.equal(byId.jjc.chat.delayMs, 60000);
  assert.equal(byId['free-trial'].chat.enabled, false);
  assert.equal(PRICES.jjc[0].days, 1);
});

// Test-change-reason: chat now requires sign-in and takes tier only
// from the paid entitlement. The old shape let a signed-out caller
// name any tier in the body, which broke billing-before-AI. Delay and
// Free Trial rejection are covered per tier in chat-telegram.test.mjs.
test('chat gate requires sign-in, body tier never grants chat', async () => {
  const spoof = await post('/api/chat', { tier: 'odogwu', message: 'hi' }, false);
  assert.equal(spoof.status, 401);
  const free = await post('/api/chat', { tier: 'odogwu', message: 'hi' });
  assert.equal(free.body.ok, false);
  assert.equal(free.body.reason, 'tier_no_chat');
  assert.equal(free.body.aiMode, 'not-called');
});

test('challenge submit, category and leaderboard end to end', async () => {
  const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
  const r = await post('/api/challenge/submit', {
    tier: 'jjc',
    legs: [
      { eventId: 'e1', selection: 'Home win', odds: 2.5, kickoffAt },
      { eventId: 'e2', selection: 'Over 1.5', odds: 2.4, kickoffAt },
    ],
  });
  assert.equal(r.status, 201);
  assert.equal(r.body.entry.category, 'odds-5');
  const dup = await post('/api/challenge/submit', {
    tier: 'jjc',
    legs: [{ eventId: 'e3', selection: 'Away win', odds: 6, kickoffAt }],
  });
  assert.equal(dup.status, 422); // one entry per category per day
  const board = await (await fetch(base + '/api/challenge/leaderboard?period=day')).json();
  assert.equal(board.period, 'day');
});

test('code hub requires bookmaker, lists newest, report works', async () => {
  const bad = await post('/api/code-hub', { bookmaker: '', category: '3-odds', code: 'ABC123' });
  assert.equal(bad.status, 422);
  const ok = await post('/api/code-hub', { bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123', legs: 3, totalOdds: 3.1 });
  assert.equal(ok.status, 201);
  const list = await (await fetch(base + '/api/code-hub')).json();
  assert.equal(list.entries[0].code, 'ABC123');
  assert.equal(list.entries[0].bookmaker, 'SportyBet');
  const rep = await post('/api/code-hub/report', { id: ok.body.entry.id });
  assert.equal(rep.status, 200);
});

test('rewards earn is participation only', async () => {
  const ok = await post('/api/rewards/earn', { action: 'daily_checkin', idempotencyKey: 'k1' });
  assert.equal(ok.status, 201);
  const bad = await post('/api/rewards/earn', { action: 'betting', idempotencyKey: 'k2' });
  assert.equal(bad.status, 422);
  const info = await (await fetch(base + '/api/rewards')).json();
  assert.ok(info.redeem.length > 0);
});
