// Public-app call site for the board-chat local entry: one import in
// the public-app composition, behind a config flag that defaults off.
// Flag off must leave the app exactly as it was. Flag on must keep
// restart replay rejection, Free Trial code fencing and fail-closed
// store path handling, with tier taken from the session entitlement,
// never from the request body.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardFromCodes, signBundle } from '../../board-product/src/index.js';
import { SEQUENCE_STORE_PATH_ENV } from '../../board-chat/src/local-entry.js';
import { createApp } from '../server.mjs';

const fixture = JSON.parse(readFileSync(
  new URL('../../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8',
));
const board = boardFromCodes(fixture, {
  selections: [{ fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [] }],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const CLOCK = Date.parse('2026-12-16T08:00:00Z');
const sign = (over = {}) => signBundle({
  payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z', ...over,
});
const deps = (over = {}) => ({
  envelope: sign(), keyring, secret: 's', providers: {},
  telegram: { secretToken: 'tg' }, ...over,
});
const tmp = () => mkdtempSync(join(tmpdir(), 'goat-call-site-'));
const envOn = (path) => ({ GOAT_BOARD_CHAT_ENABLED: '1', [SEQUENCE_STORE_PATH_ENV]: path });
// Fixture codes are synthetic (TEST40, TEST01) and must stay labelled
// as such; the old real codes must never appear in any reply.
const CODES = ['TEST40', 'TEST01', 'TEST99'];
// Split so this guard never re-commits the real codes it bans.
const REAL_CODES = ['KA5' + 'KXH', 'HVU' + '50T'];

async function serve(app) {
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${app.address().port}`;
}
const post = (base, path, body, token) => fetch(base + path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
  body: JSON.stringify(body),
}).then(async (r) => ({ status: r.status, body: await r.json() }));
const msg = { message: 'show me today code', enqueuedAtMs: CLOCK - 120_000 };

test('flag off by default: app unchanged, board-chat route absent, sequence not consumed', async () => {
  const path = join(tmp(), 'sequence.json');
  // Even a bad store path and full deps are inert while the flag is off.
  const app = createApp({
    now: () => new Date(CLOCK),
    env: { [SEQUENCE_STORE_PATH_ENV]: tmp() },
    boardChatDeps: deps(),
  });
  const base = await serve(app);
  try {
    const health = await (await fetch(`${base}/health`)).json();
    assert.equal(health.ok, true);
    assert.equal(health.money, false);
    const r = await post(base, '/api/board-chat', { ...msg, tier: 'odogwu' });
    assert.equal(r.status, 404);
    const tiers = await (await fetch(`${base}/api/tiers`)).json();
    assert.ok(tiers.tiers.some((t) => t.id === 'jjc'));
  } finally {
    await new Promise((r) => app.close(r));
  }
  assert.equal(existsSync(path), false);
  // The same envelope still composes once the flag turns on: flag off
  // consumed nothing.
  const on = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: deps() });
  await new Promise((r) => on.close(r));
});

test('flag on: restart replay rejected through the public-app composition', async () => {
  const path = join(tmp(), 'sequence.json');
  const first = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: deps() });
  await new Promise((r) => first.close(r));
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).lastSequence, 1);
  // A fresh composition over the same env is a process restart.
  assert.throws(
    () => createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: deps() }),
    /replay|sequence/,
  );
  const next = createApp({
    now: () => new Date(CLOCK), env: envOn(path),
    boardChatDeps: deps({ envelope: sign({ sequence: 2 }) }),
  });
  await new Promise((r) => next.close(r));
});

test('flag on: Free Trial gets no codes, entitled tier does, body tier cannot spoof', async () => {
  // Test-change-reason: enqueue time is server-stamped now, so the
  // JJC delay is waited out on the clock instead of claimed in the
  // request body. Assertions below are unchanged in strength.
  let clockMs = CLOCK;
  const path = join(tmp(), 'sequence.json');
  const app = createApp({ now: () => new Date(clockMs), env: envOn(path), boardChatDeps: deps() });
  const base = await serve(app);
  try {
    // No session, body claims the top tier: still Free Trial fencing.
    const free = await post(base, '/api/board-chat', { ...msg, tier: 'odogwu', userId: 'spoof' });
    assert.equal(free.status, 200);
    for (const code of [...CODES, ...REAL_CODES]) {
      assert.ok(!JSON.stringify(free.body).includes(code), `Free Trial leaked ${code}`);
    }
    // Register, check out JJC, local simulate-success stands in for
    // the provider webhook. Entitlement, not the body, sets the tier.
    // Legal acceptance before pay (checkout gate): accept the current
    // draft version at register, as the consent box does in the UI.
    const reg = await post(base, '/api/auth/register', {
      email: 'call-site@example.com', password: 'password123', ageDeclared18: true,
      legalVersion: '2026-12-draft',
    });
    assert.equal(reg.status, 201);
    const token = reg.body.token;
    const checkout = await post(base, '/api/payments/checkout', { tier: 'jjc', days: 1 }, token);
    assert.equal(checkout.status, 201);
    const sim = await post(base, '/api/payments/simulate-success', { reference: checkout.body.checkout.reference });
    assert.equal(sim.status, 200);
    const queued = await post(base, '/api/board-chat', { ...msg, tier: 'free-trial' }, token);
    assert.equal(queued.body.route, 'queued', 'JJC delay runs from the server stamp');
    clockMs += 61_000;
    const paid = await post(base, '/api/board-chat', { ...msg, tier: 'free-trial' }, token);
    assert.equal(paid.status, 200);
    assert.match(paid.body.reply, /TEST40/, 'entitled tier gets its slips');
    assert.match(paid.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/, 'synthetic codes stay labelled for paid tiers');
    for (const code of REAL_CODES) {
      assert.ok(!paid.body.reply.includes(code), `real code ${code} must never ship in a fixture reply`);
    }
    assert.ok(!paid.body.reply.includes('TEST99'), 'Feeling Lucky stays off JJC');
  } finally {
    await new Promise((r) => app.close(r));
  }
});

test('flag on: invalid store path fails closed before any billing check', () => {
  for (const badPath of ['', '   ', tmp()]) {
    let billing = 0;
    assert.throws(
      () => createApp({
        now: () => new Date(CLOCK),
        env: envOn(badPath),
        boardChatDeps: deps({
          billing: { check: async () => { billing += 1; return { ok: true }; } },
        }),
      }),
      /sequence store/,
      `store path ${JSON.stringify(badPath)} must fail closed`,
    );
    assert.equal(billing, 0);
  }
  // Flag on with no injected deps also fails closed at composition.
  assert.throws(
    () => createApp({ now: () => new Date(CLOCK), env: envOn(join(tmp(), 'sequence.json')) }),
    /board-chat/,
  );
});
