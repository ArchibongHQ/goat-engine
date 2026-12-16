import { test } from 'node:test';
import assert from 'node:assert/strict';
import { loadConfig, redact, createJobQueue, createChatAgent, createOrchestrator, dueSchedules } from '../core.mjs';
import { createApp } from '../server.mjs';

test('config: local placeholders named, production fails closed', () => {
  const local = loadConfig({});
  assert.equal(local.mode, 'local-beta'); assert.equal(local.ready, true);
  assert.equal(local.vendors.aiPrimary.mode, 'local-placeholder');
  assert.ok(local.missingKeys.includes('GEMINI_API_KEY'));
  const prod = loadConfig({ GOAT_ENV: 'production' });
  assert.equal(prod.ready, false);
  const named = loadConfig({ GEMINI_API_KEY: 'x' });
  assert.equal(named.vendors.aiPrimary.mode, 'configured');
  assert.ok(!JSON.stringify(named).includes('"x"'), 'values never exposed');
});

test('redact strips secrets and personal data from logs', () => {
  const out = redact({ apiKey: 'abc', note: 'mail a@b.ng or +234 801 234 5678' });
  assert.equal(out.apiKey, '[redacted]');
  assert.ok(!out.note.includes('a@b.ng')); assert.ok(!out.note.includes('801'));
});

test('queue: delay, idempotency, retry then dead letter', async () => {
  let t = 1000; const q = createJobQueue({ now: () => t, maxAttempts: 2 });
  const a = q.enqueue({ type: 'x', idempotencyKey: 'k1' });
  const dup = q.enqueue({ type: 'x', idempotencyKey: 'k1' });
  assert.equal(dup.id, a.id); assert.equal(dup.deduplicated, true);
  q.enqueue({ type: 'later', delayMs: 60000 });
  let calls = 0;
  await q.drain({ x: async () => { calls++; throw new Error('boom'); }, later: async () => 'ok' });
  assert.equal(calls, 1); // delayed job not run early
  t += 1000; await q.drain({ x: async () => { calls++; throw new Error('boom'); } });
  assert.equal(q.deadLetters().length, 1);
  t += 60000;
  const r = await q.drain({ later: async () => 'ok' });
  assert.equal(r.processed, 1);
});

test('schedule definitions use Lagos times', () => {
  // 00:00 UTC is 01:00 in Lagos.
  const due = dueSchedules(new Date('2026-12-16T00:00:00Z'));
  assert.deepEqual(due.map((s) => s.name), ['board-review-main']);
});

test('chat: billing before AI, unpaid never reaches provider', async () => {
  let called = 0;
  const agent = createChatAgent({ checkBilling: async () => ({ ok: false, reason: 'unpaid' }),
    providers: { gemini: async () => { called++; return { text: 'hi' }; } } });
  const r = await agent.turn({ userId: 'u1', tier: 'odogwu', message: 'hello' });
  assert.equal(r.ok, false); assert.equal(r.reason, 'unpaid'); assert.equal(called, 0);
});

test('chat: tier delay, free trial rejected, quota enforced', async () => {
  const paid = async () => ({ ok: true });
  const agent = createChatAgent({ checkBilling: paid, providers: { gemini: async () => ({ text: 'answer' }) } });
  const jjc = await agent.turn({ userId: 'u2', tier: 'jjc', message: 'hi' });
  assert.equal(jjc.ok, false); assert.equal(jjc.gate.waitMs, 60000);
  const free = await agent.turn({ userId: 'u3', tier: 'free-trial', message: 'hi' });
  assert.equal(free.ok, false);
  const ok = await agent.turn({ userId: 'u4', tier: 'odogwu', message: 'hi' });
  assert.equal(ok.ok, true); assert.equal(ok.provider, 'gemini_free');
});

test('chat: Gemini failure falls back, personal data stripped', async () => {
  let fallbackSeen = '';
  const agent = createChatAgent({ checkBilling: async () => ({ ok: true }), providers: {
    gemini: async () => { throw new Error('down'); },
    deepseek: async ({ message }) => { fallbackSeen = message; return { text: 'fb' }; },
  } });
  const r = await agent.turn({ userId: 'u5', tier: 'odogwu', message: 'mail me a@b.ng' });
  assert.equal(r.provider, 'deepseek_fallback'); assert.equal(r.fellBack, true);
  assert.ok(!fallbackSeen.includes('a@b.ng'));
});

test('chat: fenced geography uses fallback, tools are allowlisted', async () => {
  const agent = createChatAgent({ checkBilling: async () => ({ ok: true }), providers: {
    gemini: async () => ({ text: 'g' }), deepseek: async () => ({ text: 'd' }),
  } });
  const r = await agent.turn({ userId: 'u6', tier: 'odogwu', countryCode: 'DE', message: 'hi' });
  assert.equal(r.provider, 'deepseek_fallback');
  const bad = await agent.turn({ userId: 'u6', tier: 'odogwu', message: 'hi', tool: 'shell' });
  assert.equal(bad.reason, 'unknown_tool');
  const tool = await agent.turn({ userId: 'u6', tier: 'odogwu', message: 'board', tool: 'today_board' });
  assert.equal(tool.ok, true); assert.equal(tool.result.status, 'placeholder');
  const jjcBook = await agent.turn({ userId: 'u7', tier: 'jjc', message: 'book', tool: 'book_code',
    enqueuedAtMs: Date.now() - 61000 });
  assert.equal(jjcBook.reason, 'capability_not_in_tier');
});

test('chat: no provider gives honest placeholder, kill switch blocks', async () => {
  const agent = createChatAgent({ checkBilling: async () => ({ ok: true }) });
  const r = await agent.turn({ userId: 'u8', tier: 'odogwu', message: 'picks?' });
  assert.equal(r.mode, 'local-placeholder'); assert.ok(r.text.includes('No picks are invented'));
  const killed = createChatAgent({ checkBilling: async () => ({ ok: true }), killSwitches: { chat: true } });
  assert.equal((await killed.turn({ userId: 'u8', tier: 'odogwu', message: 'hi' })).reason, 'chat_kill_switch_on');
});

test('orchestrator and server end to end locally', async () => {
  const orch = createOrchestrator({ env: {}, checkBilling: async () => ({ ok: true }) });
  assert.equal(orch.health().ok, true);
  assert.equal(orch.ready().ready, true);
  assert.ok(orch.metrics().schedules >= 6);
  const { server } = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const h = await (await fetch(base + '/health')).json();
    assert.equal(h.mode, 'local-beta'); assert.equal(h.money, false);
    const v = await (await fetch(base + '/api/vendors')).json();
    assert.equal(v.vendors.aiPrimary.mode, 'local-placeholder');
    const chat = await (await fetch(base + '/api/chat', { method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ tier: 'odogwu', message: 'hello' }) })).json();
    assert.equal(chat.job.status, 'completed');
    assert.equal(chat.job.result.mode, 'local-placeholder');
  } finally { server.close(); }
});
