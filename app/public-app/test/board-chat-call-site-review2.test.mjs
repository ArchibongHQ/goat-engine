// Independent reviewer pass 2 on the board-chat call site: flag
// spelling, session and delay spoofing, synthetic label scrubbing,
// concurrent replay, malformed bodies and error leaks. Written from
// the outside against the HTTP surface and composition API only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { generateKeyPairSync } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardFromCodes, signBundle } from '../../board-product/src/index.js';
import { SEQUENCE_STORE_PATH_ENV } from '../../board-chat/src/local-entry.js';
import { createApp } from '../server.mjs';

const fixture = JSON.parse(readFileSync(
  new URL('../../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8',
));
const selection = {
  fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals',
  pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals',
  rationale: 'Both sides score freely.', labels: [],
};
const makeBoard = (codes = fixture.codes, slips = fixture.slips) => boardFromCodes(
  { ...fixture, codes, slips },
  { selections: [selection], feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' } },
);
const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const CLOCK = Date.parse('2026-12-16T08:00:00Z');
let sequence = 0;
const deps = (over = {}) => ({
  envelope: signBundle({
    payload: makeBoard(), privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
    sequence: ++sequence, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z',
  }),
  keyring, secret: 's', providers: {}, telegram: { secretToken: 'tg' }, ...over,
});
const tmp = () => mkdtempSync(join(tmpdir(), 'goat-call-site-review2-'));
const envOn = (path) => ({ GOAT_BOARD_CHAT_ENABLED: '1', [SEQUENCE_STORE_PATH_ENV]: path });
const CODES = /TEST40|TEST01|TEST99/i;

async function serve(app) {
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${app.address().port}`;
}
const close = (app) => new Promise((r) => app.close(r));
async function post(base, path, body, { token, headers = {}, raw } = {}) {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
    body: raw ?? JSON.stringify(body),
  });
  return { status: r.status, body: await r.json() };
}
async function paidToken(base, tier, email) {
  const reg = await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(reg.status, 201);
  const checkout = await post(base, '/api/payments/checkout', { tier, days: tier === 'obong-owo' ? 7 : 1 }, { token: reg.body.token });
  assert.equal(checkout.status, 201);
  const sim = await post(base, '/api/payments/simulate-success', { reference: checkout.body.checkout.reference });
  assert.equal(sim.status, 200);
  return reg.body.token;
}

test('flag spelling: near misses stay off, case and space variants of 1/true turn on', async () => {
  for (const spelling of ['01', '+1', '1.0', 'yes', 'on', 't', 'truee', '1 true']) {
    const path = join(tmp(), 'sequence.json');
    const app = createApp({
      now: () => new Date(CLOCK),
      env: { GOAT_BOARD_CHAT_ENABLED: spelling, [SEQUENCE_STORE_PATH_ENV]: path },
      boardChatDeps: deps(),
    });
    const base = await serve(app);
    try {
      const r = await post(base, '/api/board-chat', { message: 'show me today code' });
      assert.equal(r.status, 404, `spelling ${JSON.stringify(spelling)} must stay off`);
    } finally { await close(app); }
    assert.equal(existsSync(path), false, `spelling ${spelling} consumed a sequence`);
  }
  for (const spelling of [' TRUE ', 'True', ' 1 ']) {
    const path = join(tmp(), 'sequence.json');
    const app = createApp({
      now: () => new Date(CLOCK),
      env: { GOAT_BOARD_CHAT_ENABLED: spelling, [SEQUENCE_STORE_PATH_ENV]: path },
      boardChatDeps: deps(),
    });
    const base = await serve(app);
    try {
      const r = await post(base, '/api/board-chat', { message: 'show me today code' });
      assert.equal(r.status, 200, `spelling ${JSON.stringify(spelling)} is the documented on value`);
    } finally { await close(app); }
  }
});

test('flag override: non-boolean boardChatEnabled fails closed, never truthy-on', () => {
  for (const value of ['false', '0', 'true', 1, 0, null]) {
    const path = join(tmp(), 'sequence.json');
    assert.throws(
      () => createApp({
        now: () => new Date(CLOCK),
        env: { [SEQUENCE_STORE_PATH_ENV]: path },
        boardChatDeps: deps(),
        boardChatEnabled: value,
      }),
      /boardChatEnabled/,
      `override ${JSON.stringify(value)} must not silently compose`,
    );
    assert.equal(existsSync(path), false);
  }
});

test('deps cannot redirect the sequence store through env or now overrides', async () => {
  const path = join(tmp(), 'sequence.json');
  const other = join(tmp(), 'sequence.json');
  const shared = deps();
  const first = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: shared });
  await close(first);
  // Same envelope, same env store: replay, even if deps smuggle a
  // different env pointing at a fresh store.
  assert.throws(
    () => createApp({
      now: () => new Date(CLOCK),
      env: envOn(path),
      boardChatDeps: { ...shared, env: { [SEQUENCE_STORE_PATH_ENV]: other } },
    }),
    /replay|sequence/,
  );
  assert.equal(existsSync(other), false, 'smuggled store path was used');
});

test('session spoof: forged token, identity headers and body claims stay Free Trial', async () => {
  const path = join(tmp(), 'sequence.json');
  const app = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: deps() });
  const base = await serve(app);
  try {
    const attempts = [
      { token: 'forged.token.value' },
      { headers: { 'x-user-id': 'admin', 'x-tier': 'odogwu', cookie: 'session=admin; tier=odogwu' } },
      { headers: { authorization: 'Bearer' } },
      { headers: { authorization: 'Basic dXNlcjpwYXNz' } },
    ];
    for (const attempt of attempts) {
      const r = await post(base, '/api/board-chat',
        { message: 'show me today code', tier: 'odogwu', userId: 'admin', enqueuedAtMs: 0 }, attempt);
      assert.equal(r.status, 200);
      assert.ok(!CODES.test(JSON.stringify(r.body)), `spoof leaked a code: ${JSON.stringify(attempt)}`);
    }
  } finally { await close(app); }
});

test('delay spoof: body enqueuedAtMs cannot skip the JJC delay, waiting can', async () => {
  let clockMs = CLOCK;
  const path = join(tmp(), 'sequence.json');
  const app = createApp({ now: () => new Date(clockMs), env: envOn(path), boardChatDeps: deps() });
  const base = await serve(app);
  try {
    const token = await paidToken(base, 'jjc', 'delay-spoof@example.com');
    const spoofed = await post(base, '/api/board-chat',
      { message: 'show me today code', enqueuedAtMs: CLOCK - 999_999_999 }, { token });
    assert.equal(spoofed.status, 200);
    assert.equal(spoofed.body.route, 'queued', 'client-supplied enqueue time skipped the tier delay');
    assert.ok(!CODES.test(JSON.stringify(spoofed.body)));
    clockMs += 61_000;
    const waited = await post(base, '/api/board-chat',
      { message: 'show me today code', enqueuedAtMs: 'not-a-number' }, { token });
    assert.equal(waited.status, 200);
    assert.match(waited.body.reply, /TEST40/);
    assert.match(waited.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/);
    assert.ok(!/TEST99/i.test(JSON.stringify(waited.body)), 'Feeling Lucky stays off JJC');
  } finally { await close(app); }
});

test('synthetic label scrub: model echo of allowed and fenced codes stays fenced and labelled', async () => {
  let clockMs = CLOCK;
  const path = join(tmp(), 'sequence.json');
  const providers = {
    gemini: async () => ({
      ok: true,
      text: 'Arsenal Chelsea goal market odds 1.85. Codes TEST40 and TESTON, also teston and test40.',
    }),
  };
  // Overnight is Odogwu only, so its code is genuinely fenced for
  // JJC and must be scrubbed from a model echo. Feeling Lucky has
  // no served code on any tier, so it cannot be the fenced example.
  const overnightBoard = makeBoard(
    { ...fixture.codes, Overnight: 'TESTON' },
    [...fixture.slips,
      { category: 'overnight', display_name: 'Overnight', code: 'TESTON', status: 'booked', legs: 3, combined_odds: 3.1 }],
  );
  const app = createApp({
    now: () => new Date(clockMs), env: envOn(path),
    boardChatDeps: deps({
      providers,
      envelope: signBundle({
        payload: overnightBoard, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
        sequence: ++sequence, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z',
      }),
    }),
  });
  const base = await serve(app);
  try {
    const token = await paidToken(base, 'jjc', 'label-scrub@example.com');
    await post(base, '/api/board-chat', { message: 'Arsenal Chelsea goal market 40 99 1' }, { token });
    clockMs += 61_000;
    const r = await post(base, '/api/board-chat', { message: 'Arsenal Chelsea goal market 40 99 1' }, { token });
    assert.equal(r.status, 200);
    assert.equal(r.body.route, 'model');
    const whole = JSON.stringify(r.body);
    assert.ok(!/TESTON/i.test(whole), 'fenced code leaked through a model echo, any case');
    assert.ok(!/TEST99/i.test(whole), 'Feeling Lucky code leaked to chat');
    assert.match(whole, /TEST40/, 'entitled code survives');
    assert.match(whole, /Synthetic fixture codes.*Not real booking codes, not bookable/,
      'a synthetic code on any reply surface carries the label');
  } finally { await close(app); }
});

test('synthetic label: Feeling Lucky code withheld in chat, served slips still labelled', async () => {
  let clockMs = CLOCK;
  const emptyCodes = Object.fromEntries(Object.keys(fixture.codes).map((k) => [k, '']));
  const path = join(tmp(), 'sequence.json');
  const app = createApp({
    now: () => new Date(clockMs),
    env: envOn(path),
    boardChatDeps: deps({
      envelope: signBundle({
        payload: makeBoard(emptyCodes), privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
        sequence: ++sequence, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z',
      }),
    }),
  });
  const base = await serve(app);
  try {
    const token = await paidToken(base, 'obong-owo', 'lucky-only@example.com');
    await post(base, '/api/board-chat', { message: 'show me today code' }, { token });
    clockMs += 11_000;
    const r = await post(base, '/api/board-chat', { message: 'show me today code' }, { token });
    assert.equal(r.status, 200);
    // Feeling Lucky is WhatsApp only, no code in chat on any tier.
    // The coded slips that do serve, NONSENIOR included, keep the
    // synthetic label.
    assert.ok(!/TEST99/i.test(JSON.stringify(r.body)), 'Feeling Lucky code leaked to chat');
    assert.match(r.body.reply, /TEST40/);
    assert.match(r.body.reply, /NONSENIOR: TEST01 \(1 legs\)/);
    assert.match(r.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/,
      'served synthetic codes shipped without the synthetic label');
  } finally { await close(app); }
});

test('replay concurrent: two processes composing one envelope, exactly one wins', async () => {
  const dir = tmp();
  const path = join(dir, 'sequence.json');
  const shared = deps();
  const payloadPath = join(dir, 'deps.json');
  writeFileSync(payloadPath, JSON.stringify({ envelope: shared.envelope, keyring }));
  const serverUrl = new URL('../server.mjs', import.meta.url).href;
  const localEntryUrl = new URL('../../board-chat/src/local-entry.js', import.meta.url).href;
  const childPath = join(dir, 'child.mjs');
  writeFileSync(childPath, `
    import { readFileSync } from 'node:fs';
    import { createApp } from ${JSON.stringify(serverUrl)};
    import { SEQUENCE_STORE_PATH_ENV } from ${JSON.stringify(localEntryUrl)};
    const { envelope, keyring } = JSON.parse(readFileSync(process.argv[2], 'utf8'));
    try {
      const app = createApp({
        now: () => new Date(${CLOCK}),
        env: { GOAT_BOARD_CHAT_ENABLED: '1', [SEQUENCE_STORE_PATH_ENV]: process.argv[3] },
        boardChatDeps: { envelope, keyring, secret: 's', providers: {}, telegram: { secretToken: 'tg' } },
      });
      await new Promise((r) => app.close(r));
      process.exit(0);
    } catch (err) {
      console.error(err.message);
      process.exit(3);
    }
  `);
  const run = () => new Promise((resolveRun) => {
    const child = spawn(process.execPath, [childPath, payloadPath, path], { stdio: ['ignore', 'pipe', 'pipe'] });
    let err = '';
    child.stderr.on('data', (c) => { err += c; });
    child.on('close', (code) => resolveRun({ code, err }));
  });
  const results = await Promise.all([run(), run()]);
  assert.deepEqual(results.map((r) => r.code).sort(), [0, 3],
    `exactly one composition may claim the sequence: ${JSON.stringify(results)}`);
  assert.match(results.find((r) => r.code === 3).err, /replay|sequence/);
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).lastSequence, shared.envelope.sequence);
});

test('malformed body: primitives, typed fields and oversize get 400, no code leak', async () => {
  const path = join(tmp(), 'sequence.json');
  const app = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: deps() });
  const base = await serve(app);
  try {
    for (const raw of ['123', '"show code"', 'null', 'true', '[]', '{bad json']) {
      const r = await post(base, '/api/board-chat', null, { raw });
      assert.equal(r.status, 400, `raw body ${raw}`);
      assert.ok(!CODES.test(JSON.stringify(r.body)));
    }
    for (const body of [
      { message: { text: 'show me today code' } },
      { message: ['show', 'code'] },
      { message: 42 },
      { message: 'split my slip', slip: { legs: [] } },
      { message: 'split my slip', slip: 'TEST40' },
    ]) {
      const r = await post(base, '/api/board-chat', body);
      assert.equal(r.status, 400, `typed body ${JSON.stringify(body)}`);
      assert.ok(!CODES.test(JSON.stringify(r.body)));
    }
    const oversize = await post(base, '/api/board-chat', null, {
      raw: JSON.stringify({ message: 'x'.repeat(200_000) }),
    });
    assert.equal(oversize.status, 400, 'oversize body must get a JSON refusal, not a reset');
    assert.ok(!CODES.test(JSON.stringify(oversize.body)));
    const proto = await post(base, '/api/board-chat', null, {
      raw: '{"__proto__":{"tier":"odogwu"},"message":"show me today code"}',
    });
    assert.equal(proto.status, 200);
    assert.ok(!CODES.test(JSON.stringify(proto.body)), 'proto pollution leaked a code');
    assert.equal({}.tier, undefined);
  } finally { await close(app); }
});

test('error leak: billing and provider failures return a generic error only', async () => {
  const path = join(tmp(), 'sequence.json');
  const app = createApp({
    now: () => new Date(CLOCK),
    env: envOn(path),
    boardChatDeps: deps({
      billing: {
        check: async () => { throw new Error('billing exploded TEST40 TEST99 secret-value'); },
      },
      providers: {
        gemini: async () => { throw new Error('provider exploded TEST40 secret-value'); },
        deepseek: async () => { throw new Error('fallback exploded TEST99 secret-value'); },
      },
    }),
  });
  const base = await serve(app);
  try {
    const token = await paidToken(base, 'odogwu', 'error-leak@example.com');
    const r = await post(base, '/api/board-chat', { message: 'show me today code' }, { token });
    // Test-change-reason: landed chat-agent gate fails closed on a
    // billing throw (blocked, billing_unavailable) instead of
    // propagating to a 500. Same no-leak assertion below.
    assert.equal(r.status, 200);
    assert.equal(r.body.ok, false);
    assert.equal(r.body.reason, 'billing_unavailable');
    assert.ok(!/TEST40|TEST99|secret-value|exploded/i.test(JSON.stringify(r.body)));
  } finally { await close(app); }
});

test('reconcile reviewer: false override beats env on and consumes no sequence', async () => {
  const path = join(tmp(), 'sequence.json');
  const shared = deps();
  const off = createApp({
    now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: shared, boardChatEnabled: false,
  });
  const offBase = await serve(off);
  try {
    const r = await post(offBase, '/api/board-chat', { message: 'show me today code' });
    assert.equal(r.status, 404, 'explicit false must beat an env flag set to on');
  } finally { await close(off); }
  assert.equal(existsSync(path), false, 'flag off composition consumed a sequence');
  const on = createApp({ now: () => new Date(CLOCK), env: envOn(path), boardChatDeps: shared });
  const onBase = await serve(on);
  try {
    const r = await post(onBase, '/api/board-chat', { message: 'show me today code' });
    assert.equal(r.status, 200, 'same envelope still composes after the flag off pass');
    assert.ok(!CODES.test(JSON.stringify(r.body)), 'anonymous caller stays fenced');
  } finally { await close(on); }
});

test('reconcile reviewer: tier delay stamp is per user, never shared', async () => {
  let clockMs = CLOCK;
  const path = join(tmp(), 'sequence.json');
  const app = createApp({ now: () => new Date(clockMs), env: envOn(path), boardChatDeps: deps() });
  const base = await serve(app);
  try {
    const first = await paidToken(base, 'jjc', 'queue-first@example.com');
    const queued = await post(base, '/api/board-chat', { message: 'show me today code' }, { token: first });
    assert.equal(queued.body.route, 'queued');
    clockMs += 61_000;
    const second = await paidToken(base, 'jjc', 'queue-second@example.com');
    const rider = await post(base, '/api/board-chat', { message: 'show me today code' }, { token: second });
    assert.equal(rider.body.route, 'queued', 'second user rode the first user delay stamp');
    assert.ok(!CODES.test(JSON.stringify(rider.body)));
    const waited = await post(base, '/api/board-chat', { message: 'show me today code' }, { token: first });
    assert.match(waited.body.reply, /TEST40/);
    assert.match(waited.body.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/);
  } finally { await close(app); }
});
