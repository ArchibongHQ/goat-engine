// Board-chat integration refresh: current board head carries synthetic
// fixture codes (TEST40, TEST01). They must never be presented as real
// bookable codes, never leak to a fenced tier, and tamper or replay
// must still be rejected before billing or any provider runs.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { boardFromCodes, signBundle, createBundleConsumer } from '../board-product/src/index.js';
import { createBoardChat } from '../board-chat/src/index.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [
    { fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [], coverage: { form: 'full' }, bookmakerPrices: { SportyBet: 1.85 }, altMarkets: [] },
  ],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const envelope = (over = {}) => signBundle({
  payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z', ...over,
});
let CLOCK = Date.parse('2026-12-16T08:00:00Z');
const advance = (ms) => { CLOCK += ms; };
function setup(over = {}) {
  const calls = { billing: 0, gemini: [] };
  const bc = createBoardChat({
    envelope: envelope(), keyring,
    billing: { check: async () => { calls.billing += 1; return { ok: true }; } },
    providers: { gemini: async (m) => { calls.gemini.push(m); return { ok: true, text: 'Arsenal vs Chelsea at 1.85.' }; } },
    now: () => CLOCK, secret: 'test-secret',
    telegram: { secretToken: 'tg-secret' },
    ...over,
  });
  return { bc, calls };
}
const msg = (message, over = {}) => ({ userId: 'u1', tier: 'odogwu', message, enqueuedAtMs: CLOCK - 120_000, ...over });

test('fixture is synthetic and board carries that label through', () => {
  assert.equal(fixture.synthetic, true);
  assert.equal(board.synthetic, true);
  assert.match(board.codeLabel, /synthetic/i);
  assert.match(board.codeLabel, /not (real|bookable)/i);
});

test('synthetic codes are labelled not bookable in chat, telegram and read model', async () => {
  const { bc } = setup();
  const r = await bc.handle(msg('show me today code'));
  assert.match(r.reply, /Lottery ticket: TEST40 \(40 legs\)/);
  assert.match(r.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.ok(!r.reply.includes('TEST99'), 'Feeling Lucky code must never reach chat');
  assert.match(r.reply, /synthetic/i);
  assert.match(r.reply, /not bookable/i);
  const tg = bc.telegram.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg-secret' },
    update: { update_id: 1, message: { text: '/slips' } }, tier: 'jjc', now: '2026-12-16T08:00:00Z',
  });
  assert.equal(tg.status, 200);
  assert.match(tg.reply, /TEST40/);
  assert.match(tg.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.ok(!tg.reply.includes('TEST99'), 'Feeling Lucky code must never reach Telegram');
  assert.match(tg.reply, /synthetic/i);
  assert.match(tg.reply, /not bookable/i);
  const rm = bc.readModel('jjc');
  assert.equal(rm.synthetic, true);
  const nonsenior = rm.slips.find((s) => s.category === 'nonsenior');
  assert.equal(nonsenior?.code, 'TEST01');
  assert.equal(nonsenior?.synthetic, true);
  assert.match(nonsenior?.label ?? '', /synthetic/i);
  for (const slip of rm.slips) {
    assert.equal(slip.synthetic, true);
    assert.match(slip.label, /synthetic/i);
  }
});

test('tier fencing: synthetic codes and Feeling Lucky never leak to fenced tiers', async () => {
  const { bc } = setup();
  for (const m of [
    msg('show me today code', { tier: 'free-trial' }),
    msg('why Arsenal? explain', { tier: 'free-trial' }),
    msg('show me today code', { tier: 'admin' }),
    msg('show me today code', { tier: 'ODOGWU' }),
    msg('show me today code', { tier: 'jjc', enqueuedAtMs: CLOCK }),
  ]) {
    const r = await bc.handle(m);
    for (const code of ['TEST40', 'TEST01', 'TEST99'])
      assert.ok(!JSON.stringify(r).includes(code), `${String(m.tier)} leaked ${code}`);
  }
  advance(61_000);
  const jjc = await bc.handle(msg('show me today code', { tier: 'jjc' }));
  assert.match(jjc.reply, /TEST40/);
  assert.match(jjc.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.match(jjc.reply, /synthetic/i);
  assert.ok(!jjc.reply.includes('TEST99'), 'Feeling Lucky code must never reach chat');
  const freeRm = bc.readModel('free-trial');
  assert.ok(!JSON.stringify(freeRm).includes('TEST40'));
  assert.ok(!JSON.stringify(freeRm).includes('TEST01'));
});

test('tamper and replay on the synthetic board are rejected before billing or provider', async () => {
  const calls = { billing: 0, gemini: 0 };
  const deps = {
    keyring, now: () => CLOCK, secret: 's',
    billing: { check: async () => { calls.billing += 1; return { ok: true }; } },
    providers: { gemini: async () => { calls.gemini += 1; return { ok: true, text: 'x' }; } },
  };
  const tampered = envelope();
  tampered.payload = structuredClone(tampered.payload);
  tampered.payload.categories.find((c) => c.code === 'TEST40').code = 'HACKED';
  assert.throws(() => createBoardChat({ envelope: tampered, ...deps }), /fingerprint|signature/);
  const relabelled = envelope();
  relabelled.payload = structuredClone(relabelled.payload);
  relabelled.payload.synthetic = false;
  assert.throws(() => createBoardChat({ envelope: relabelled, ...deps }), /fingerprint|signature/);
  const consumer = createBundleConsumer({ keyring });
  createBoardChat({ envelope: envelope({ sequence: 2 }), consumer, ...deps });
  assert.throws(() => createBoardChat({ envelope: envelope({ sequence: 2 }), consumer, ...deps }), /replay|sequence/);
  assert.throws(() => createBoardChat({ envelope: envelope({ sequence: 1 }), consumer, ...deps }), /replay|sequence/);
  assert.equal(calls.billing, 0);
  assert.equal(calls.gemini, 0);
});

test('model prompt carries no synthetic codes', async () => {
  const prompts = [];
  const { bc } = setup({
    providers: { gemini: async (m) => { prompts.push(m.message); return { ok: true, text: 'Arsenal vs Chelsea at 1.85.' }; } },
  });
  assert.equal((await bc.handle(msg('Arsenal football story market leg thoughts please', { tier: 'jjc' }))).route, 'queued');
  advance(61_000);
  const r = await bc.handle(msg('Arsenal football story market leg thoughts please', { tier: 'jjc' }));
  assert.equal(r.route, 'model');
  for (const code of ['TEST40', 'TEST01', 'TEST99'])
    assert.ok(!prompts[0].includes(code), `prompt leaked ${code}`);
});
