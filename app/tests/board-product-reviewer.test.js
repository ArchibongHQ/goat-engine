import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { boardFromCodes, signBundle, createBundleConsumer, tierReadModel } from '../board-product/src/index.js';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, { selections: [{ fixtureId: 'f1', home: 'A', away: 'B', market: 'M', pick: 'P', odds: 1.5, confidence: 0.7, rationale: 'r', labels: [] }] });

test('reviewer: tampered bundle rejected, sequence not consumed', () => {
  const k = generateKeyPairSync('ed25519');
  const ring = [{ keyId: 'k1', publicKeyPem: k.publicKey.export({ type: 'spki', format: 'pem' }), notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-01T00:00:00Z' }];
  const c = createBundleConsumer({ keyring: ring });
  const env = signBundle({ payload: board, privateKeyPem: k.privateKey.export({ type: 'pkcs8', format: 'pem' }), keyId: 'k1', sequence: 1, issuedAt: '2026-12-16T05:00:00Z', expiresAt: '2026-12-17T00:00:00Z' });
  const bad = structuredClone(env); bad.payload.categories[3].code = 'HACKED';
  assert.throws(() => c.consume(bad, { now: '2026-12-16T06:00:00Z' }), /fingerprint|signature/);
  assert.ok(c.consume(env, { now: '2026-12-16T06:00:00Z' }));
});

test('reviewer: stale board labelled, never shown as today', () => {
  const rm = tierReadModel(board, 'jjc', { now: '2026-12-18T08:00:00Z' });
  assert.equal(rm.freshness.state, 'stale');
  assert.match(rm.freshness.label, /2026-12-16/);
  assert.match(rm.freshness.label, /stale|delayed|last verified/i);
});

test('reviewer: tier leak, free trial and jjc see no higher tier surfaces', () => {
  for (const tier of ['free-trial', 'jjc']) {
    const s = JSON.stringify(tierReadModel(board, tier, { now: '2026-12-16T08:00:00Z' }));
    assert.ok(!s.includes('earlyReport') && !s.includes('cornersShadow'), tier);
  }
  const free = JSON.stringify(tierReadModel(board, 'free-trial', { now: '2026-12-16T08:00:00Z' }));
  assert.ok(!free.includes('KA5KXH') && !free.includes('HVU50T'));
});
