// Reviewer pass on the public-app board-chat call site: adversarial
// flag spellings, tampered envelope at composition, wrong method and
// malformed body on the route. Written separately from the call-site
// tests so the wiring is checked from the outside.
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
const envelope = signBundle({
  payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z',
});
const deps = (over = {}) => ({
  envelope, keyring, secret: 's', providers: {}, telegram: { secretToken: 'tg' }, ...over,
});
const tmp = () => mkdtempSync(join(tmpdir(), 'goat-call-site-reviewer-'));
// Synthetic fixture codes plus the old real codes: neither may leak.
const CODES = ['TEST40', 'TEST01', 'TEST99', 'KA5' + 'KXH', 'HVU' + '50T'];

test('only 1 and true turn the flag on; every other spelling stays off and consumes nothing', async () => {
  for (const spelling of ['0', 'false', 'yes', 'on', '', 'enabled']) {
    const path = join(tmp(), 'sequence.json');
    const app = createApp({
      now: () => new Date(CLOCK),
      env: { GOAT_BOARD_CHAT_ENABLED: spelling, [SEQUENCE_STORE_PATH_ENV]: path },
      boardChatDeps: deps(),
    });
    await new Promise((r) => app.listen(0, '127.0.0.1', r));
    try {
      const r = await fetch(`http://127.0.0.1:${app.address().port}/api/board-chat`, {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ message: 'show me today code' }),
      });
      assert.equal(r.status, 404, `spelling ${JSON.stringify(spelling)} must stay off`);
    } finally {
      await new Promise((r) => app.close(r));
    }
    assert.equal(existsSync(path), false, `spelling ${JSON.stringify(spelling)} consumed a sequence`);
  }
});

test('tampered envelope fails closed at composition, before billing, sequence not claimed', () => {
  const path = join(tmp(), 'sequence.json');
  const tampered = structuredClone(envelope);
  tampered.payload = { ...tampered.payload, date: '2026-12-17' };
  let billing = 0;
  assert.throws(
    () => createApp({
      now: () => new Date(CLOCK),
      env: { GOAT_BOARD_CHAT_ENABLED: 'true', [SEQUENCE_STORE_PATH_ENV]: path },
      boardChatDeps: deps({
        envelope: tampered,
        billing: { check: async () => { billing += 1; return { ok: true }; } },
      }),
    }),
    /signature|tamper|verify|fingerprint/i,
  );
  assert.equal(billing, 0);
  // The genuine envelope still composes: the tamper claimed nothing.
  const app = createApp({
    now: () => new Date(CLOCK),
    env: { GOAT_BOARD_CHAT_ENABLED: 'true', [SEQUENCE_STORE_PATH_ENV]: path },
    boardChatDeps: deps(),
  });
  return new Promise((r) => app.close(r));
});

test('flag on: wrong method 404, malformed body 400, neither leaks a code', async () => {
  const path = join(tmp(), 'sequence.json');
  const app = createApp({
    now: () => new Date(CLOCK),
    env: { GOAT_BOARD_CHAT_ENABLED: '1', [SEQUENCE_STORE_PATH_ENV]: path },
    boardChatDeps: deps(),
  });
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${app.address().port}`;
  try {
    const get = await fetch(`${base}/api/board-chat`);
    assert.equal(get.status, 404);
    const getBody = JSON.stringify(await get.json());
    assert.ok(!CODES.some((c) => getBody.includes(c)));
    const bad = await fetch(`${base}/api/board-chat`, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: 'not json',
    });
    assert.equal(bad.status, 400);
    const badBody = await bad.json();
    assert.equal(badBody.error, 'invalid_json');
    assert.ok(!CODES.some((c) => JSON.stringify(badBody).includes(c)));
  } finally {
    await new Promise((r) => app.close(r));
  }
});
