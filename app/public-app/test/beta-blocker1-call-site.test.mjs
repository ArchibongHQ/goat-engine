// Beta blocker 1 call-site reviewer tests: a pre-warmed tier delay
// stamp must not carry to a different board-chat message, and no
// call-site error may echo internal detail or a code back.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardFromCodes, signBundle } from '../../board-product/src/index.js';
import { SEQUENCE_STORE_PATH_ENV } from '../../board-chat/src/local-entry.js';
import { createApp } from '../server.mjs';

const fixture = JSON.parse(readFileSync(
  new URL('../../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8',
));
const board = boardFromCodes(fixture, {
  selections: [{
    fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals',
    pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals',
    rationale: 'Both sides score freely.', labels: [],
  }],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const CLOCK = Date.parse('2026-12-16T08:00:00Z');
let sequence = 0;
const deps = () => ({
  envelope: signBundle({
    payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
    sequence: ++sequence, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z',
  }),
  keyring, secret: 's', providers: {}, telegram: { secretToken: 'tg' },
});
async function serve(app) {
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${app.address().port}`;
}
const close = (app) => new Promise((r) => app.close(r));
async function post(base, path, body, token) {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body),
  });
  return { status: r.status, body: await r.json() };
}
async function paidToken(base, tier, email) {
  const reg = await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(reg.status, 201);
  const checkout = await post(base, '/api/payments/checkout',
    { tier, days: tier === 'obong-owo' ? 7 : 1 }, reg.body.token);
  assert.equal(checkout.status, 201);
  const sim = await post(base, '/api/payments/simulate-success', { reference: checkout.body.checkout.reference });
  assert.equal(sim.status, 200);
  return reg.body.token;
}

test('call site: pre-warmed JJC and Obong stamps do not carry to a different message', async () => {
  let clockMs = CLOCK;
  const path = join(mkdtempSync(join(tmpdir(), 'goat-blocker1-')), 'sequence.json');
  const app = createApp({
    now: () => new Date(clockMs),
    env: { GOAT_BOARD_CHAT_ENABLED: '1', [SEQUENCE_STORE_PATH_ENV]: path },
    boardChatDeps: deps(),
  });
  const base = await serve(app);
  try {
    const jjc = await paidToken(base, 'jjc', 'prewarm-jjc@example.com');
    const warm = await post(base, '/api/board-chat', { message: 'hello there' }, jjc);
    assert.equal(warm.body.route, 'queued');
    clockMs += 61_000;
    const other = await post(base, '/api/board-chat', { message: 'show me today code' }, jjc);
    assert.equal(other.body.route, 'queued', 'different JJC message rode the pre-warmed stamp');
    assert.ok(!/TEST40|TEST01|TEST99/i.test(JSON.stringify(other.body)));
    clockMs += 61_000;
    const waited = await post(base, '/api/board-chat', { message: 'show me today code' }, jjc);
    assert.match(waited.body.reply, /TEST40/);
    assert.match(waited.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/);

    const obong = await paidToken(base, 'obong-owo', 'prewarm-obong@example.com');
    const warmObong = await post(base, '/api/board-chat', { message: 'hello there' }, obong);
    assert.equal(warmObong.body.route, 'queued');
    clockMs += 11_000;
    const otherObong = await post(base, '/api/board-chat', { message: 'show me today code' }, obong);
    assert.equal(otherObong.body.route, 'queued', 'different Obong message rode the pre-warmed stamp');
    clockMs += 11_000;
    const waitedObong = await post(base, '/api/board-chat', { message: 'show me today code' }, obong);
    // Feeling Lucky is WhatsApp only: its code never reaches chat on
    // any tier. Served slips, NONSENIOR included, still arrive.
    assert.match(waitedObong.body.reply, /TEST40/);
    assert.match(waitedObong.body.reply, /NONSENIOR: TEST01 \(1 legs\)/);
    assert.ok(!/TEST99/i.test(JSON.stringify(waitedObong.body)), 'Feeling Lucky code leaked to chat');
    assert.match(waitedObong.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/);
  } finally { await close(app); }
});

test('call site error leak: unknown tier detail never echoes back', async () => {
  const app = createApp({ now: () => new Date(CLOCK), env: {} });
  const base = await serve(app);
  try {
    const r = await post(base, '/api/chat', { message: 'hi', tier: 'TEST40-secret-value' });
    assert.equal(r.status, 400);
    assert.deepEqual(r.body, { error: 'invalid_tier' });
    assert.ok(!/TEST40|secret-value|unknown tier/i.test(JSON.stringify(r.body)),
      `error detail leaked: ${JSON.stringify(r.body)}`);
  } finally { await close(app); }
});
