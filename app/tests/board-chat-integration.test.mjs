// Board-chat integration: chat answers only from a verified signed
// bundle, codes are fenced by the same tier read model as Telegram.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { boardFromCodes, signBundle, createBundleConsumer } from '../board-product/src/index.js';
import { createBoardChat } from '../board-chat/src/index.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [
    { fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [], coverage: { form: 'full' }, bookmakerPrices: { SportyBet: 1.85 }, altMarkets: [{ market: 'BTTS Yes', odds: 1.72, story: 'goals' }] },
    { fixtureId: 'sr:2', home: 'Inter', away: 'Napoli', market: 'BTTS Yes', pick: 'BTTS Yes', odds: 1.9, confidence: 0.58, story: 'goals', rationale: 'Chances at both ends.', labels: [] },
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
  const calls = { billing: 0, gemini: [], deepseek: [] };
  const bc = createBoardChat({
    envelope: envelope(), keyring,
    billing: { check: async () => { calls.billing += 1; return { ok: true }; } },
    providers: {
      gemini: async (m) => { calls.gemini.push(m); return { ok: true, text: 'Arsenal vs Chelsea is the goals pick at 1.85.' }; },
      deepseek: async (m) => { calls.deepseek.push(m); return { ok: true, text: 'Fallback.' }; },
    },
    now: () => CLOCK, secret: 'test-secret',
    telegram: { secretToken: 'tg-secret' },
    ...over,
  });
  return { bc, calls };
}
const msg = (message, over = {}) => ({ userId: 'u1', tier: 'odogwu', message, enqueuedAtMs: CLOCK - 120_000, ...over });
const CODES = ['TEST40', 'TEST01', 'TEST99'];

test('verified bundle feeds chat: template answer carries picks and tier slips, no model call', async () => {
  const { bc, calls } = setup();
  assert.equal(bc.sequence, 1);
  assert.match(bc.fingerprint, /^[0-9a-f]{64}$/);
  const r = await bc.handle(msg('show me today code'));
  assert.equal(r.route, 'template');
  assert.match(r.reply, /Arsenal vs Chelsea/);
  assert.match(r.reply, /Lottery ticket: TEST40 \(40 legs\)/);
  assert.match(r.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.match(r.reply, /synthetic/i);
  assert.match(r.reply, /not bookable/i);
  assert.ok(!r.reply.includes('TEST99'), 'Feeling Lucky code must never reach chat');
  assert.equal(calls.gemini.length, 0);
});

test('explain uses signed bundle numbers only', async () => {
  const { bc } = setup();
  const r = await bc.handle(msg('why Arsenal vs Chelsea? explain the pick'));
  assert.match(r.reply, /0\.61/);
  assert.match(r.reply, /Both sides score freely/);
});

test('tampered, expired and replayed bundles are rejected before chat exists', async () => {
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
  assert.throws(() => createBoardChat({ envelope: envelope({ expiresAt: '2026-12-16T07:00:00Z' }), ...deps }), /expired/);
  const consumer = createBundleConsumer({ keyring });
  createBoardChat({ envelope: envelope(), consumer, ...deps });
  assert.throws(() => createBoardChat({ envelope: envelope(), consumer, ...deps }), /replay|sequence/);
  assert.equal(calls.billing, 0);
  assert.equal(calls.gemini, 0);
});

test('rejected bundle does not consume its sequence; valid retry succeeds', () => {
  const consumer = createBundleConsumer({ keyring });
  const bad = envelope();
  bad.signature = Buffer.from('forged').toString('base64');
  assert.throws(() => createBoardChat({
    envelope: bad, consumer, now: () => CLOCK, secret: 's',
    billing: { check: async () => ({ ok: true }) }, providers: {},
  }), /signature/);
  const bc = createBoardChat({
    envelope: envelope(), consumer, now: () => CLOCK, secret: 's',
    billing: { check: async () => ({ ok: true }) }, providers: {},
  });
  assert.equal(bc.sequence, 1);
});

test('tier fencing: Free Trial and unpaid and queued replies carry no codes', async () => {
  const { bc } = setup();
  for (const m of [
    msg('show me today code', { tier: 'free-trial' }),
    msg('why Arsenal? explain', { tier: 'free-trial' }),
    msg('build me a 2 leg ticket', { tier: 'free-trial' }),
    msg('show me today code', { tier: 'jjc', enqueuedAtMs: CLOCK }),
  ]) {
    const r = await bc.handle(m);
    for (const code of CODES) assert.ok(!JSON.stringify(r).includes(code), `${m.tier} leaked ${code}`);
  }
  const unpaid = setup({ billing: { check: async () => ({ ok: false, reason: 'unpaid' }) } }).bc;
  const r = await unpaid.handle(msg('show me today code'));
  assert.equal(r.reason, 'unpaid');
  for (const code of CODES) assert.ok(!JSON.stringify(r).includes(code));
});

test('jjc and obong-owo see slips including NONSENIOR; neither sees a Feeling Lucky code', async () => {
  const { bc } = setup();
  assert.equal((await bc.handle(msg('show me today code', { tier: 'jjc' }))).route, 'queued');
  advance(61_000);
  const jjc = await bc.handle(msg('show me today code', { tier: 'jjc' }));
  assert.match(jjc.reply, /TEST40/);
  assert.match(jjc.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.match(jjc.reply, /synthetic/i);
  assert.ok(!jjc.reply.includes('TEST99'), 'Feeling Lucky code must never reach chat');
  assert.equal((await bc.handle(msg('show me today code', { tier: 'obong-owo', userId: 'u2' }))).route, 'queued');
  advance(11_000);
  const obong = await bc.handle(msg('show me today code', { tier: 'obong-owo', userId: 'u2' }));
  assert.match(obong.reply, /TEST40/);
  assert.match(obong.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.match(obong.reply, /synthetic/i);
  assert.ok(!obong.reply.includes('TEST99'), 'Feeling Lucky code must never reach chat');
});

test('model prompt carries no slip codes, and disallowed codes are scrubbed from model text', async () => {
  const prompts = [];
  // Overnight is Odogwu only, so its code is genuinely disallowed
  // for jjc and must be scrubbed from model text.
  const overnightBoard = boardFromCodes({
    ...fixture,
    codes: { ...fixture.codes, Overnight: 'TESTON' },
    slips: [...fixture.slips,
      { category: 'overnight', display_name: 'Overnight', code: 'TESTON', status: 'booked', legs: 3, combined_odds: 3.1 }],
  }, {
    selections: board.selections,
    feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
  });
  const { bc } = setup({
    envelope: envelope({ payload: overnightBoard }),
    providers: {
      gemini: async (m) => { prompts.push(m.message); return { ok: true, text: 'Try TESTON today at 1.85.' }; },
      deepseek: async () => ({ ok: true, text: 'Fallback.' }),
    },
  });
  assert.equal((await bc.handle(msg('Arsenal football story market leg thoughts 99 please', { tier: 'jjc' }))).route, 'queued');
  advance(61_000);
  const r = await bc.handle(msg('Arsenal football story market leg thoughts 99 please', { tier: 'jjc' }));
  assert.equal(r.route, 'model');
  for (const code of [...CODES, 'TESTON']) assert.ok(!prompts[0].includes(code), `prompt leaked ${code}`);
  assert.ok(!r.reply.includes('TESTON'), 'Overnight code leaked to jjc through model text');
});

test('telegram parity: same read model, same slips per tier, secret and dedupe held', async () => {
  const { bc } = setup();
  assert.equal((await bc.handle(msg('show me today code', { tier: 'jjc' }))).route, 'queued');
  advance(61_000);
  const chat = await bc.handle(msg('show me today code', { tier: 'jjc' }));
  const tg = bc.telegram.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg-secret' },
    update: { update_id: 1, message: { text: '/slips' } }, tier: 'jjc', now: '2026-12-16T08:00:00Z',
  });
  assert.equal(tg.status, 200);
  for (const line of tg.reply.split('\n')) assert.ok(chat.reply.includes(line), `chat missing telegram line: ${line}`);
  assert.ok(!tg.reply.includes('TEST99'));
  const free = bc.telegram.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg-secret' },
    update: { update_id: 2, message: { text: '/slips' } }, tier: 'free-trial', now: '2026-12-16T08:00:00Z',
  });
  for (const code of CODES) assert.ok(!free.reply.includes(code));
  assert.equal(bc.telegram.webhook({ headers: {}, update: { update_id: 3, message: { text: '/slips' } }, tier: 'jjc' }).status, 401);
  assert.equal(bc.telegram.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg-secret' },
    update: { update_id: 1, message: { text: '/slips' } }, tier: 'jjc',
  }).deduped, true);
});

test('confirm flow still works through the adapter and carries no codes', async () => {
  const { bc } = setup();
  const r = await bc.handle(msg('build me a 2 leg ticket'));
  assert.equal(r.route, 'confirm');
  for (const code of CODES) assert.ok(!JSON.stringify(r.confirmCard).includes(code));
  const done = await bc.confirm({ userId: 'u1', token: r.confirmCard.token, action: r.confirmCard.action });
  assert.equal(done.ok, true);
});

test('empty selections board stays honest: no invented pick, no empty confirm card', async () => {
  const empty = boardFromCodes(fixture, { selections: [] });
  const { bc } = setup({ envelope: envelope({ payload: empty }) });
  const codes = await bc.handle(msg('show me today code'));
  assert.match(codes.reply, /TEST40/);
  assert.match(codes.reply, /no picks|No pick/i);
  const explain = await bc.handle(msg('why this pick? explain', { userId: 'u9' }));
  assert.equal(explain.ok, false);
  assert.match(explain.reply, /no pick/i);
  const build = await bc.handle(msg('build me a 2 leg ticket', { userId: 'u10' }));
  assert.equal(build.ok, false);
  assert.equal(build.confirmCard, undefined);
});

test('stale board is labelled stale in chat, never as today', async () => {
  const stale = boardFromCodes({ ...fixture, date: '2026-12-15' }, { selections: board.selections });
  const { bc } = setup({ envelope: envelope({ payload: stale }) });
  const r = await bc.handle(msg('show me today code'));
  assert.match(r.reply, /Stale/);
});
