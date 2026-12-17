import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadConfig } from '../src/config.js';
import { checkEntitlement, gateLLM, TIERS } from '../src/billing-gate.js';
import { COMMANDS, dispatchCommand } from '../src/commands.js';
import { createBot } from '../src/bot.js';
import { createRateLimiter } from '../src/rate-limit.js';

// --- config: no token = stub mode, never throws, never echoes secrets ---
test('config without token is stub mode', () => {
  const c = loadConfig({});
  assert.equal(c.mode, 'stub');
  assert.equal(c.hasToken, false);
});
test('config with token is live-capable but token not exposed in summary', () => {
  const c = loadConfig({ TELEGRAM_BOT_TOKEN: '123456:' + 'A'.repeat(35) });
  assert.equal(c.mode, 'live');
  assert.equal(JSON.stringify(c.summary()).includes('AAAA'), false);
});
test('malformed token falls back to stub, does not throw', () => {
  assert.equal(loadConfig({ TELEGRAM_BOT_TOKEN: 'not a token' }).mode, 'stub');
});

// --- billing-before-LLM gate ---
test('no entitlement: LLM is never called', async () => {
  let called = false;
  const r = await gateLLM({ userId: 1, entitlement: null }, async () => { called = true; return 'x'; });
  assert.equal(called, false);
  assert.equal(r.ok, false);
  assert.match(r.reply, /plan|subscri/i);
});
test('expired entitlement: LLM is never called', async () => {
  let called = false;
  const ent = { tier: 'jjc', expiresAt: Date.now() - 1000, quotaLeft: 5 };
  const r = await gateLLM({ userId: 1, entitlement: ent }, async () => { called = true; return 'x'; });
  assert.equal(called, false);
  assert.equal(r.ok, false);
});
test('quota exhausted: LLM is never called', async () => {
  let called = false;
  const ent = { tier: 'odogwu', expiresAt: Date.now() + 864e5, quotaLeft: 0 };
  const r = await gateLLM({ userId: 1, entitlement: ent }, async () => { called = true; return 'x'; });
  assert.equal(called, false);
  assert.match(r.reply, /quota|limit/i);
});
test('active entitlement with quota: LLM called exactly once', async () => {
  let calls = 0;
  const ent = { tier: 'obong-owo', expiresAt: Date.now() + 864e5, quotaLeft: 3 };
  const r = await gateLLM({ userId: 1, entitlement: ent }, async () => { calls++; return 'answer'; });
  assert.equal(calls, 1);
  assert.equal(r.ok, true);
  assert.equal(r.reply, 'answer');
});
test('checkEntitlement rejects unknown tier', () => {
  assert.equal(checkEntitlement({ tier: 'platinum', expiresAt: Date.now() + 1e6, quotaLeft: 1 }).ok, false);
});
test('tiers are the four decided tiers', () => {
  assert.deepEqual(Object.keys(TIERS).sort(), ['free-trial', 'jjc', 'obong-owo', 'odogwu']);
});

// --- commands ---
test('all core commands registered', () => {
  for (const c of ['start', 'help', 'today', 'slips', 'convert', 'account', 'support'])
    assert.ok(COMMANDS[c], c);
});
test('/start carries 18+ and truthful description, no guaranteed winnings', async () => {
  const r = await dispatchCommand('/start', { userId: 1 });
  assert.match(r, /18\+/);
  assert.doesNotMatch(r, /guaranteed/i);
});
// Test-change-reason: Telegram parity local wiring, unlinked user gets link instruction.
test('/today unlinked invents no picks or codes', async () => {
  const r = await dispatchCommand('/today', { userId: 1 });
  assert.doesNotMatch(r, /\b[A-Z0-9]{6}\b.*@\d/);
  assert.match(r, /link/i);
});
test('unknown command gets honest fallback', async () => {
  assert.match(await dispatchCommand('/nope', { userId: 1 }), /unknown|help/i);
});
test('free text goes through billing gate before LLM', async () => {
  let called = false;
  const bot = createBot({ config: loadConfig({}), llm: async () => { called = true; return 'x'; },
    entitlementProvider: async () => null });
  const r = await bot.handle({ userId: 7, text: 'analyse Arsenal' });
  assert.equal(called, false);
  assert.match(r, /plan|subscri/i);
});
test('entitled free text reaches LLM', async () => {
  const bot = createBot({ config: loadConfig({}), llm: async () => 'analysis stub',
    entitlementProvider: async () => ({ tier: 'odogwu', expiresAt: Date.now() + 864e5, quotaLeft: 2 }) });
  assert.equal(await bot.handle({ userId: 7, text: 'hi' }), 'analysis stub');
});
test('start() without token refuses clearly (no live bot)', async () => {
  const bot = createBot({ config: loadConfig({}) });
  await assert.rejects(() => bot.start(), /no token|stub/i);
});

// --- rate limit ---
test('rate limiter blocks burst per user, not other users', () => {
  const rl = createRateLimiter({ max: 2, windowMs: 60000 });
  assert.equal(rl.allow(1), true);
  assert.equal(rl.allow(1), true);
  assert.equal(rl.allow(1), false);
  assert.equal(rl.allow(2), true);
});
