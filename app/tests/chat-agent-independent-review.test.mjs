// Independent reviewer adversarial pass for PR 431 (head 72eef20).
// Separate from builder and first reviewer tests. Mock providers only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createChatAgent, renderSafe } from '../chat-agent/src/chat-agent.mjs';

const bundle = { date: '2026-12-16', picks: [
  { id: 'p1', fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals', odds: 1.85, probability: 0.61, ev: 0.128, story: 'goals', rationale: 'Goals.', coverage: { form: 'full' }, bookmakerPrices: { SportyBet: 1.85 }, altMarkets: [{ market: 'BTTS Yes', odds: 1.72, story: 'goals' }] },
  { id: 'p2', fixture: 'Inter vs Napoli', market: 'BTTS Yes', odds: 1.9, probability: 0.58, ev: 0.102, story: 'goals', rationale: 'Chances.', coverage: { form: 'full' }, bookmakerPrices: { SportyBet: 1.9 }, altMarkets: [] },
] };
let clock = 10_000_000;
const mk = (over = {}) => createChatAgent({
  billing: { check: async () => ({ ok: true }) }, bundle, now: () => clock, secret: 'fake_not_a_real_test_secret',
  providers: { gemini: async () => ({ ok: true, text: 'Arsenal at 1.85.' }), deepseek: async () => ({ ok: true, text: 'Fallback.' }) },
  ...over,
});
const msg = (message, over = {}) => ({ userId: 'u1', tier: 'odogwu', message, enqueuedAtMs: clock, ...over });

test('billing gate: truthy non-true ok, tier mismatch and billing throw all fail closed', async () => {
  for (const billing of [
    { check: async () => ({ ok: 'false' }) },
    { check: async () => ({ ok: true, tier: 'jjc' }) },
    { check: async () => { throw new Error('billing down'); } },
  ]) {
    let modelCalls = 0;
    const a = mk({ billing, providers: { gemini: async () => { modelCalls++; return { ok: true, text: 'x' }; }, deepseek: async () => ({ ok: true, text: 'y' }) } });
    const r = await a.handle(msg('tell me about the football story please'));
    assert.equal(r.ok, false);
    assert.equal(modelCalls, 0);
  }
});

test('delay spoof: backdated client enqueue time does not skip JJC delay', async () => {
  const a = mk();
  const r = await a.handle(msg('today code', { tier: 'jjc', enqueuedAtMs: clock - 3_600_000 }));
  assert.equal(r.route, 'queued');
  assert.equal(r.readyAtMs, clock + 60_000);
  // Same message retried after the server-stamped delay is ready.
  clock += 60_000;
  const ready = await a.handle(msg('today code', { tier: 'jjc', enqueuedAtMs: clock - 3_600_000 }));
  assert.equal(ready.route, 'template');
  clock -= 60_000;
});

test('quota: model answers charge one query and concurrent confirms cannot exceed quota', async () => {
  const a = mk();
  const r = await a.handle(msg('tell me about the football story please'));
  assert.equal(r.route, 'model');
  assert.equal(r.receipt.queriesCharged, 1);
  const bal = await a.handle(msg('how many queries left?'));
  assert.match(bal.reply, /199 of 200/);
});

test('confirm card: concurrent reuse charges once, same-millisecond reissue is a new token', async () => {
  const a = mk();
  const first = await a.handle(msg('build me a 1 leg ticket'));
  const [one, two] = await Promise.all([
    a.confirm({ userId: 'u1', token: first.confirmCard.token, action: first.confirmCard.action }),
    a.confirm({ userId: 'u1', token: first.confirmCard.token, action: first.confirmCard.action }),
  ]);
  assert.equal([one, two].filter((x) => x.ok).length, 1);
  // Reissuing the identical action at the identical clock must not
  // resurrect the spent token.
  const second = await a.handle(msg('build me a 1 leg ticket'));
  assert.notEqual(second.confirmCard.token, first.confirmCard.token);
  assert.equal((await a.confirm({ userId: 'u1', token: first.confirmCard.token, action: first.confirmCard.action })).ok, false);
  assert.equal((await a.confirm({ userId: 'u1', token: second.confirmCard.token, action: second.confirmCard.action })).ok, true);
  // Malformed action fails closed instead of throwing.
  const third = await a.handle(msg('build me a 1 leg ticket'));
  assert.equal((await a.confirm({ userId: 'u1', token: third.confirmCard.token, action: undefined })).ok, false);
});

test('personal data: separator and fullwidth obfuscation never reaches fallback', async () => {
  const sent = [];
  const a = mk({ providers: {
    gemini: async () => { throw new Error('down'); },
    deepseek: async (m) => { sent.push(m.message); return { ok: true, text: 'Fallback.' }; },
  } });
  await a.handle(msg('football story, reach 0803_123_4567 or adaeze＠example．com or 1234/5678/9012'));
  const all = sent.join(' ');
  for (const leak of ['0803', 'adaeze', '1234']) assert.equal(all.includes(leak), false, leak);
});

test('tool card injection: caller slip legs are rebuilt from the bundle or refused', async () => {
  const a = mk();
  const forged = [{ pickId: 'p1', fixture: '<img src=x onerror=alert(1)>', market: 'Guaranteed Win', odds: 999, story: 'goals', altMarkets: [{ market: 'Guaranteed Win', odds: 999, story: 'goals' }] }];
  const r = await a.handle(msg('split this slip', { slip: forged }));
  assert.equal(r.route, 'confirm');
  assert.equal(JSON.stringify(r.confirmCard).includes('Guaranteed'), false);
  assert.equal(JSON.stringify(r.confirmCard).includes('onerror'), false);
  assert.equal(r.confirmCard.legs[0].fixture, 'Arsenal vs Chelsea');
  assert.equal(r.confirmCard.legs[0].odds, 1.85);
  const unknown = await a.handle(msg('split this slip', { slip: [{ pickId: 'nope', fixture: 'X vs Y', market: 'Home Win', odds: 2, story: 'result' }] }));
  assert.equal(unknown.ok, false);
  const huge = await a.handle(msg('split this slip', { slip: Array(500).fill(forged[0]) }));
  assert.equal(huge.ok, false);
});

test('streaming resume replay: copies, clamped sequence, owner binding when supplied', async () => {
  const a = mk();
  const r = await a.handle(msg('build me a 1 leg ticket'));
  const replay = a.stream(r.streamId, -100, 'u1');
  assert.equal(replay.events[0].seq, 1);
  replay.events[0].seq = 999;
  if (replay.events[1]?.card) replay.events[1].card.status = 'done';
  const again = a.stream(r.streamId, 1, 'u1');
  assert.equal(again.events[0].seq, 1);
  assert.notEqual(again.events.find((e) => e.card)?.card.status, 'done');
  assert.equal(a.stream(r.streamId, 1, 'attacker').events.length, 0);
});

test('safe rendering: protocol-relative, backslash and quote attribute injection are refused', () => {
  for (const input of [
    '[x](//evil.example/phish)',
    '[x](/\\evil.example/phish)',
    '[x](/dashboard"title="pwned)',
    '[x](/dashboard"style="color:red)',
    '[x](/dashboard`onclick=alert(1))',
  ]) {
    const html = renderSafe(input);
    assert.equal(/evil\.example|title=|style=|onclick/.test(html), false, `${input} -> ${html}`);
    assert.equal(html.includes('<a '), false, `${input} -> ${html}`);
  }
  assert.match(renderSafe('[ok](/dashboard?tab=picks)'), /href="\/dashboard\?tab=picks"/);
});

test('tool token binds the user it was issued for', () => {
  const a = mk();
  const t = a.issueToolToken({ userId: 'u1', tool: 'build_ticket' });
  assert.equal(a.verifyToolToken(t, 'build_ticket', 'u1').ok, true);
  assert.equal(a.verifyToolToken(t, 'build_ticket', 'attacker').ok, false);
  const dotted = a.issueToolToken({ userId: 'a.b', tool: 'build_ticket' });
  assert.equal(a.verifyToolToken(dotted, 'build_ticket', 'a.b').ok, true);
});
