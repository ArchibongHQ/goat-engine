// Persisted bundle sequence store: replay protection must survive a
// process restart, fail closed on a corrupt store, and let exactly one
// of two concurrent consumers win the same sequence.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { execFile } from 'node:child_process';
import { mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { boardFromCodes, signBundle } from '../board-product/src/index.js';
import {
  createBoardChat, createFileSequenceStore, createPersistedBundleConsumer,
} from '../board-chat/src/index.js';

const execFileAsync = promisify(execFile);
const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [{ fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [] }],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp1 = generateKeyPairSync('ed25519');
const kp2 = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
// Rotation overlap: k1 and k2 are both valid on 2026-12-16; k1 retires
// 2026-12-20, k2 runs on. Overlap must keep working across restarts.
const keyring = [
  { keyId: 'k1', publicKeyPem: pem(kp1.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2026-12-20T00:00:00Z' },
  { keyId: 'k2', publicKeyPem: pem(kp2.publicKey, 'spki'), notBefore: '2026-12-10T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' },
];
const CLOCK = Date.parse('2026-12-16T08:00:00Z');
const sign = (over = {}) => signBundle({
  payload: board, privateKeyPem: pem(kp1.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z', ...over,
});
const signK2 = (over = {}) => sign({ privateKeyPem: pem(kp2.privateKey, 'pkcs8'), keyId: 'k2', ...over });
const deps = (over = {}) => ({
  keyring, now: () => CLOCK, secret: 's',
  billing: { check: async () => ({ ok: true }) },
  providers: {}, telegram: { secretToken: 'tg' },
  ...over,
});
const storePath = () => join(mkdtempSync(join(tmpdir(), 'goat-seq-')), 'sequence.json');
// A fresh consumer over the same file is a process restart.
const restarted = (path) => createPersistedBundleConsumer({ keyring, store: createFileSequenceStore(path) });
const NOW = { now: '2026-12-16T08:00:00Z' };

test('sequence survives restart: replay rejected, next sequence accepted, write is atomic', () => {
  const path = storePath();
  const first = restarted(path);
  assert.equal(first.consume(sign(), NOW).sequence, 1);
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).lastSequence, 1);
  // No temp or lock leftovers beside the store file.
  assert.deepEqual(readdirSync(join(path, '..')).sort(), ['sequence.json']);

  const afterRestart = restarted(path);
  assert.equal(afterRestart.lastSequence, 1);
  assert.throws(() => afterRestart.consume(sign(), NOW), /replay|sequence/);
  assert.equal(afterRestart.consume(sign({ sequence: 2 }), NOW).sequence, 2);
  assert.equal(restarted(path).lastSequence, 2);
});

test('board chat wired to a sequence store path rejects replay after restart', () => {
  const path = storePath();
  const bc = createBoardChat({ envelope: sign(), sequenceStorePath: path, ...deps() });
  assert.equal(bc.sequence, 1);
  assert.throws(
    () => createBoardChat({ envelope: sign(), sequenceStorePath: path, ...deps() }),
    /replay|sequence/,
  );
  const next = createBoardChat({ envelope: sign({ sequence: 2 }), sequenceStorePath: path, ...deps() });
  assert.equal(next.sequence, 2);
});

test('corrupt store fails closed: no chat, store file untouched', () => {
  for (const corrupt of ['not json', '', '{"lastSequence":"5"}', '{"lastSequence":-1}', '{"lastSequence":1.5}', '{"version":99,"lastSequence":5}', '[]']) {
    const path = storePath();
    writeFileSync(path, corrupt);
    let billing = 0;
    assert.throws(
      () => createBoardChat({
        envelope: sign({ sequence: 9 }), sequenceStorePath: path,
        ...deps({ billing: { check: async () => { billing += 1; return { ok: true }; } } }),
      }),
      /corrupt/,
      `store ${JSON.stringify(corrupt)} must fail closed`,
    );
    assert.equal(readFileSync(path, 'utf8'), corrupt, 'corrupt store must not be overwritten');
    assert.equal(billing, 0);
  }
});

test('rejected bundle does not consume its sequence in the persisted store', () => {
  const path = storePath();
  const consumer = restarted(path);
  const tampered = sign({ sequence: 5 });
  tampered.signature = Buffer.from('forged').toString('base64');
  assert.throws(() => consumer.consume(tampered, NOW), /signature/);
  assert.throws(() => consumer.consume(sign({ sequence: 5, expiresAt: '2026-12-16T07:00:00Z' }), NOW), /expired/);
  assert.equal(restarted(path).lastSequence, 0);
  assert.equal(restarted(path).consume(sign({ sequence: 5 }), NOW).sequence, 5);
});

test('key rotation overlap preserved across restart; retired key rejected without consuming', () => {
  const path = storePath();
  assert.equal(restarted(path).consume(sign(), NOW).sequence, 1); // k1
  assert.equal(restarted(path).consume(signK2({ sequence: 2 }), NOW).sequence, 2); // k2 during overlap
  assert.throws(() => restarted(path).consume(sign(), NOW), /replay|sequence/); // old k1 bundle replay
  assert.equal(restarted(path).consume(sign({ sequence: 3 }), NOW).sequence, 3); // k1 still in window
  const afterRetire = { now: '2026-12-21T08:00:00Z' };
  assert.throws(
    () => restarted(path).consume(sign({ sequence: 4, expiresAt: '2026-12-22T00:00:00Z' }), afterRetire),
    /validity window/,
  );
  assert.equal(restarted(path).lastSequence, 3, 'retired-key rejection must not consume');
  assert.equal(
    restarted(path).consume(signK2({ sequence: 4, expiresAt: '2026-12-22T00:00:00Z' }), afterRetire).sequence,
    4,
  );
});

test('concurrent consume of the same sequence: exactly one process wins', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-seq-race-'));
  const path = join(dir, 'sequence.json');
  const envelopePath = join(dir, 'envelope.json');
  const keyringPath = join(dir, 'keyring.json');
  const childPath = join(dir, 'child.mjs');
  writeFileSync(envelopePath, JSON.stringify(sign({ sequence: 7 })));
  writeFileSync(keyringPath, JSON.stringify(keyring));
  const indexUrl = new URL('../board-chat/src/index.js', import.meta.url).href;
  writeFileSync(childPath, `
import { readFileSync } from 'node:fs';
import { createFileSequenceStore, createPersistedBundleConsumer } from ${JSON.stringify(indexUrl)};
const [storePath, envelopePath, keyringPath] = process.argv.slice(2);
const consumer = createPersistedBundleConsumer({
  keyring: JSON.parse(readFileSync(keyringPath, 'utf8')),
  store: createFileSequenceStore(storePath),
});
try {
  const out = consumer.consume(JSON.parse(readFileSync(envelopePath, 'utf8')), { now: '2026-12-16T08:00:00Z' });
  console.log('won ' + out.sequence);
} catch (err) {
  console.log('lost ' + err.message);
}
`);
  const run = () => execFileAsync(process.execPath, [childPath, path, envelopePath, keyringPath])
    .then(({ stdout }) => stdout.trim());
  const results = await Promise.all([run(), run(), run(), run()]);
  assert.equal(results.filter((r) => r.startsWith('won')).length, 1, results.join(' | '));
  assert.equal(results.filter((r) => r.startsWith('lost') && /replay|sequence/.test(r)).length, 3, results.join(' | '));
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).lastSequence, 7);
});
