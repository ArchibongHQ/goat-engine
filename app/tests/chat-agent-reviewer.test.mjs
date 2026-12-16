// Reviewer adversarial pass, separate from the builder tests.
// Tries to break billing, confirm, fallback stripping and rendering.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createChatAgent, renderSafe, reshapeSlip, validateScreenshotExtraction, createProvidersFromEnv } from '../chat-agent/src/chat-agent.mjs';

const bundle = { date: '2026-12-16', picks: [
  { id: 'p1', fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals', odds: 1.85, probability: 0.61, ev: 0.128, story: 'goals', rationale: 'Goals.', coverage: { form: 'full' }, bookmakerPrices: { SportyBet: 1.85 }, altMarkets: [{ market: 'BTTS Yes', odds: 1.72, story: 'goals' }] },
] };
let clock = 5_000_000;
const mk = (over = {}) => createChatAgent({
  billing: { check: async () => ({ ok: true }) }, bundle, now: () => clock, secret: 'rev',
  providers: { gemini: async () => ({ ok: true, text: 'Arsenal at 1.85.' }), deepseek: async () => ({ ok: true, text: 'Fallback.' }) },
  ...over,
});
const msg = (message, over = {}) => ({ userId: 'u1', tier: 'odogwu', message, enqueuedAtMs: clock, ...over });

test('extra fields and type confusion cannot grant entitlement', async () => {
  const a = mk({ billing: { check: async () => ({ ok: false, reason: 'unpaid' }) } });
  const r = await a.handle(msg('today code', { paid: true, entitlement: 'odogwu', tier: 'odogwu' }));
  assert.equal(r.ok, false); assert.equal(r.reason, 'unpaid');
  assert.equal((await a.handle(msg('today code', { tier: { id: 'odogwu' } }))).ok, false);
  assert.equal((await a.handle({ userId: 42, tier: 'odogwu', message: 'today code' })).ok, false, 'non-string id fails closed');
});

test('confirm token cannot be spent by another user or replayed after quota charge', async () => {
  const a = mk();
  const r = await a.handle(msg('build me a 1 leg ticket'));
  assert.equal((await a.confirm({ userId: 'attacker', token: r.confirmCard.token, action: r.confirmCard.action })).ok, false);
  assert.equal((await a.confirm({ userId: 'u1', token: r.confirmCard.token, action: r.confirmCard.action })).ok, true);
  assert.equal((await a.confirm({ userId: 'u1', token: r.confirmCard.token, action: r.confirmCard.action })).reason, 'confirm_token_used');
});

test('obfuscated personal data never reaches fallback', async () => {
  const sent = [];
  const a = mk({ providers: {
    gemini: async () => { throw new Error('down'); },
    deepseek: async (m) => { sent.push(m.message); return { ok: true, text: 'Fallback.' }; },
  } });
  await a.handle(msg('football story, reach me adaeze [at] example [dot] com or +234 803 123 4567, BVN 12345678901'));
  const all = sent.join(' ');
  for (const leak of ['adaeze', '803', '12345678901']) assert.equal(all.includes(leak), false, leak);
});

test('rendering kills javascript links, event handlers and data images', () => {
  const html = renderSafe('[x](javascript:alert(1)) <img src=x onerror=alert(1)> ![y](data:image/png;base64,AAAA)');
  assert.equal(/javascript:|onerror|<img|data:image/.test(html), false);
});

test('screenshot extraction rejects oversized and malformed legs', () => {
  assert.equal(validateScreenshotExtraction({ legs: Array(51).fill({ fixture: 'A vs B', market: 'Home Win', confidence: 0.9 }) }).ok, false);
  assert.equal(validateScreenshotExtraction({ legs: [{ fixture: 'A vs B', market: 'Home Win', confidence: 2 }] }).ok, false);
  assert.equal(validateScreenshotExtraction(null).ok, false);
});

test('change-markets reshape stays story aligned; unknown verb throws', () => {
  const slip = [{ pickId: 'p1', fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals', odds: 1.85, story: 'goals', altMarkets: [{ market: 'BTTS Yes', odds: 1.72, story: 'goals' }, { market: 'Home Win', odds: 2.1, story: 'result' }] }];
  assert.equal(reshapeSlip(slip, 'change-markets')[0].market, 'BTTS Yes');
  assert.throws(() => reshapeSlip(slip, 'double-my-money'), RangeError);
});

test('broker token tampering fails', () => {
  const a = mk();
  const t = a.issueToolToken({ userId: 'u1', tool: 'build_ticket' });
  assert.equal(a.verifyToolToken(t.slice(0, -2) + 'xx', 'build_ticket').ok, false);
  assert.equal(a.verifyToolToken('garbage', 'build_ticket').ok, false);
});

test('export is per user and delete does not touch others', async () => {
  const a = mk();
  await a.handle(msg('today code'));
  await a.handle(msg('today code', { userId: 'u2' }));
  a.deleteConversation('u1');
  assert.equal(a.exportConversation('u1').messages.length, 0);
  assert.ok(a.exportConversation('u2').messages.length >= 2);
});

test('future enqueue time cannot bypass tier delay', async () => {
  const a = mk();
  const r = await a.handle(msg('today code', { tier: 'jjc', enqueuedAtMs: clock + 10 * 60_000 }));
  assert.equal(r.route, 'queued');
});

test('quota exhaustion gives quota banner, not degraded', async () => {
  const a = mk();
  for (let i = 0; i < 10; i++) {
    // Server stamped delay: queue, wait past 60s, retry same message.
    assert.equal((await a.handle(msg('build me a 1 leg ticket', { tier: 'jjc' }))).route, 'queued');
    clock += 61_000;
    const r = await a.handle(msg('build me a 1 leg ticket', { tier: 'jjc' }));
    await a.confirm({ userId: 'u1', token: r.confirmCard.token, action: r.confirmCard.action });
  }
  const r = await a.handle(msg('today code', { tier: 'jjc' }));
  assert.equal(r.reason, 'quota_exceeded');
  assert.equal(r.banners[0].kind, 'quota');
});

test('env providers: unconfigured makes no call, configured uses adapter shape', async () => {
  let calls = 0;
  const transport = async () => { calls++; return { candidates: [{ content: { parts: [{ text: 'ok' }] } }] }; };
  const none = createProvidersFromEnv({ env: {}, transport });
  assert.equal(none.configured.gemini, false);
  assert.equal((await none.gemini({ message: 'hi' })).ok, false);
  assert.equal(calls, 0);
  const some = createProvidersFromEnv({ env: { GEMINI_API_KEY: 'test-key' }, transport });
  assert.equal((await some.gemini({ message: 'hi' })).text, 'ok');
  assert.equal(calls, 1);
});
