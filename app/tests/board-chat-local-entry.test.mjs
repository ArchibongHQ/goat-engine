// Local composition entry: the production-shaped entry point must wire
// board-chat to the persisted sequence store itself. Callers inject the
// envelope, keyring, billing and providers; they cannot opt out of
// replay persistence, and a bad store path fails closed before chat.
// Current board fixture codes are synthetic (TEST40, TEST01): paid
// replies through this entry must label them synthetic and not
// bookable, and Free Trial must see none of them.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardFromCodes, signBundle } from '../board-product/src/index.js';
import {
  createLocalBoardChat, createLocalBoardChatServer,
  resolveSequenceStorePath, SEQUENCE_STORE_PATH_ENV,
  DEFAULT_SEQUENCE_STORE_PATH,
} from '../board-chat/src/local-entry.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [{ fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [] }],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
let CLOCK = Date.parse('2026-12-16T08:00:00Z');
const advance = (ms) => { CLOCK += ms; };
const sign = (over = {}) => signBundle({
  payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z', ...over,
});
const deps = (over = {}) => ({
  envelope: sign(), keyring, now: () => CLOCK, secret: 's',
  billing: { check: async () => ({ ok: true }) },
  providers: {}, telegram: { secretToken: 'tg' },
  ...over,
});
const tmp = () => mkdtempSync(join(tmpdir(), 'goat-local-entry-'));
const envFor = (path) => ({ [SEQUENCE_STORE_PATH_ENV]: path });
const CODES = ['TEST40', 'TEST01', 'TEST99'];

test('sequence store path comes from the env name, with a local data default', () => {
  assert.equal(SEQUENCE_STORE_PATH_ENV, 'GOAT_BOARD_CHAT_SEQUENCE_STORE_PATH');
  assert.equal(resolveSequenceStorePath({}), DEFAULT_SEQUENCE_STORE_PATH);
  assert.match(DEFAULT_SEQUENCE_STORE_PATH, /board-chat[/\\]data[/\\]board-chat-sequence\.json$/);
  const path = join(tmp(), 'nested', 'sequence.json');
  assert.equal(resolveSequenceStorePath(envFor(path)), path);
});

test('entry point persists sequence: restart replay rejected, next sequence accepted', () => {
  const path = join(tmp(), 'sequence.json');
  const first = createLocalBoardChat({ env: envFor(path), ...deps() });
  assert.equal(first.sequence, 1);
  assert.equal(first.sequenceStorePath, path);
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).lastSequence, 1);
  // A fresh composition over the same env is a process restart.
  assert.throws(
    () => createLocalBoardChat({ env: envFor(path), ...deps() }),
    /replay|sequence/,
  );
  const next = createLocalBoardChat({ env: envFor(path), ...deps({ envelope: sign({ sequence: 2 }) }) });
  assert.equal(next.sequence, 2);
});

test('missing or invalid store path fails closed before billing', () => {
  const dir = tmp();
  const fileParent = join(dir, 'a-file');
  writeFileSync(fileParent, 'x');
  const corrupt = join(dir, 'corrupt.json');
  writeFileSync(corrupt, 'not json');
  for (const env of [
    envFor(''),
    envFor('   '),
    envFor(42),
    envFor(dir), // a directory, not a store file
    envFor(join(fileParent, 'sequence.json')), // parent is a file
    envFor(corrupt),
  ]) {
    let billing = 0;
    assert.throws(
      () => createLocalBoardChat({
        env,
        ...deps({ billing: { check: async () => { billing += 1; return { ok: true }; } } }),
      }),
      /sequence store|corrupt/,
      `env ${JSON.stringify(env)} must fail closed`,
    );
    assert.equal(billing, 0);
  }
  assert.equal(readFileSync(corrupt, 'utf8'), 'not json', 'corrupt store left untouched');
});

test('callers cannot bypass the persisted store through the entry point', () => {
  const path = join(tmp(), 'sequence.json');
  for (const bypass of [
    { sequenceStorePath: join(tmp(), 'other.json') },
    { sequenceStore: { readLastSequence: () => 0, claimSequence: () => true } },
    { consumer: { consume: () => { throw new Error('must not be called'); } } },
  ]) {
    assert.throws(
      () => createLocalBoardChat({ env: envFor(path), ...deps(), ...bypass }),
      /sequence store|consumer/,
    );
  }
});

test('local server serves board-chat with no code leak to Free Trial', async () => {
  const path = join(tmp(), 'sequence.json');
  const server = createLocalBoardChatServer({ env: envFor(path), ...deps() });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const health = await (await fetch(`${base}/health`)).json();
    assert.equal(health.ok, true);
    assert.equal(health.mode, 'local-only');
    assert.equal(health.sequence, 1);
    for (const code of CODES) assert.ok(!JSON.stringify(health).includes(code));

    const post = (body) => fetch(`${base}/api/board-chat`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
    }).then((r) => r.json());
    const msg = (tier) => ({
      userId: `u-${tier}`, tier, message: 'show me today code',
      enqueuedAtMs: CLOCK - 120_000,
    });
    const free = await post(msg('free-trial'));
    for (const code of CODES) {
      assert.ok(!JSON.stringify(free).includes(code), `Free Trial leaked ${code}`);
    }
    assert.equal((await post(msg('jjc'))).route, 'queued');
    advance(61_000);
    const paid = await post(msg('jjc'));
    assert.match(paid.reply, /TEST40/, 'paid tier still gets its slips through the entry point');
    assert.match(paid.reply, /synthetic/i, 'synthetic label survives the local entry');
    assert.match(paid.reply, /not bookable/i, 'synthetic codes are not bookable through the local entry');
    assert.ok(!paid.reply.includes('TEST99'));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
  // The server consumed the sequence through the same persisted store.
  assert.throws(
    () => createLocalBoardChatServer({ env: envFor(path), ...deps() }),
    /replay|sequence/,
  );
});
