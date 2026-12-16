// Reviewer adversarial pass for board-chat integration: tier leak and
// tamper attempts against the adapter, separate from builder tests.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { boardFromCodes, signBundle } from '../board-product/src/index.js';
import { createBoardChat } from '../board-chat/src/index.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [{ fixtureId: 'sr:1', home: 'Arsenal', away: 'Chelsea', market: 'Over 2.5 Goals', pick: 'Over 2.5 Goals', odds: 1.85, confidence: 0.61, story: 'goals', rationale: 'Both sides score freely.', labels: [] }],
  feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
});
const kp = generateKeyPairSync('ed25519');
const other = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const keyring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const CLOCK = Date.parse('2026-12-16T08:00:00Z');
const sign = (over = {}) => signBundle({
  payload: board, privateKeyPem: pem(kp.privateKey, 'pkcs8'), keyId: 'k1',
  sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z', ...over,
});
const deps = (over = {}) => ({
  keyring, now: () => CLOCK, secret: 's',
  billing: { check: async () => ({ ok: true }) },
  providers: { gemini: async () => ({ ok: true, text: 'Arsenal at 1.85.' }), deepseek: async () => ({ ok: true, text: 'x' }) },
  telegram: { secretToken: 'tg' },
  ...over,
});
const msg = (message, over = {}) => ({ userId: 'u1', tier: 'odogwu', message, enqueuedAtMs: CLOCK - 120_000, ...over });

test('attacker signed with wrong key or unknown key id is rejected', () => {
  assert.throws(() => createBoardChat({ envelope: sign({ privateKeyPem: pem(other.privateKey, 'pkcs8') }), ...deps() }), /signature/);
  assert.throws(() => createBoardChat({ envelope: sign({ keyId: 'attacker' }), ...deps() }), /unknown key/);
});

test('unsigned plain board object cannot be injected as a bundle', () => {
  assert.throws(() => createBoardChat({ envelope: { payload: board }, ...deps() }), /signature|envelope/);
  assert.throws(() => createBoardChat({ envelope: board, ...deps() }), /signature|envelope/);
  assert.throws(() => createBoardChat({ ...deps() }), /envelope|signature/);
});

test('code smuggled into a selection rationale does not reach a fenced tier', async () => {
  const poisoned = boardFromCodes(fixture, {
    selections: [{ ...board.selections[0], rationale: 'Use code TEST99 now.' }],
    feelingLucky: board.feelingLucky,
  });
  const bc = createBoardChat({ envelope: sign({ payload: poisoned }), ...deps() });
  const jjc = await bc.handle(msg('show me today code', { tier: 'jjc' }));
  assert.ok(!jjc.reply.includes('TEST99'));
  const free = await bc.handle(msg('show me today code', { tier: 'free-trial' }));
  assert.ok(!JSON.stringify(free).includes('TEST99'));
  assert.ok(!JSON.stringify(free).includes('TEST40'));
});

test('tier spoof strings do not unlock codes', async () => {
  const bc = createBoardChat({ envelope: sign(), ...deps() });
  for (const tier of ['ODOGWU', 'odogwu ', 'admin', '', undefined, null]) {
    const r = await bc.handle(msg('show me today code', { tier }));
    assert.ok(!JSON.stringify(r).includes('TEST40'), `tier ${String(tier)} leaked`);
  }
});

test('raw agent and raw board are not exposed for fencing bypass', () => {
  const bc = createBoardChat({ envelope: sign(), ...deps() });
  assert.equal(bc.agent, undefined);
  assert.equal(bc.board, undefined);
  assert.equal(bc.bundle, undefined);
  const rm = bc.readModel('free-trial');
  assert.ok(!JSON.stringify(rm).includes('TEST40'));
  assert.throws(() => bc.readModel('admin'), /tier/);
});

test('screenshot and paste confirm cards carry no board codes', async () => {
  const bc = createBoardChat({ envelope: sign(), ...deps() });
  const shot = await bc.importScreenshot({
    userId: 'u1', tier: 'jjc', imageBytes: Buffer.from('x'),
    extraction: { legs: [{ fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals', confidence: 0.9 }] },
  });
  assert.equal(shot.ok, true);
  assert.ok(!JSON.stringify(shot).includes('TEST40'));
  const freeShot = await bc.importScreenshot({
    userId: 'u2', tier: 'free-trial', imageBytes: Buffer.from('x'),
    extraction: { legs: [{ fixture: 'A vs B', market: 'M', confidence: 0.9 }] },
  });
  assert.equal(freeShot.ok, false);
});
