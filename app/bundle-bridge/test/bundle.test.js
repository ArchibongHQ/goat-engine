import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { validateBundle, AllowlistError } from '../src/schema.js';
import { publishBundle, createStore } from '../src/publisher.js';
import { verifyEnvelope, queryFixture } from '../src/consumer.js';
import { bundleFreshness, watchdog } from '../src/freshness.js';

const { publicKey, privateKey } = generateKeyPairSync('ed25519');
const pub = publicKey.export({ type: 'spki', format: 'pem' });
const priv = privateKey.export({ type: 'pkcs8', format: 'pem' });

const good = () => ({
  schemaVersion: 1,
  generatedAt: '2026-12-13T01:00:00.000Z',
  validForDate: '2026-12-13',
  fixtures: [{ id: 'sr:match:1', home: 'A', away: 'B', league: 'L', kickoff: '2026-12-13T15:00:00.000Z' }],
  selections: [{ fixtureId: 'sr:match:1', market: 'Double Chance', pick: '1X', odds: 1.5, confidence: 0.7, rationale: 'data', labels: [] }],
  slips: [{ name: 'Steady 2', code: 'ABC123', totalOdds: 3.2, legs: [{ fixtureId: 'sr:match:1', pick: '1X' }] }],
  reports: [{ title: 'Board', body: 'text' }],
  scorecard: { settled: 14, hits: 9 },
});

test('valid bundle passes allowlist', () => { assert.equal(validateBundle(good()).schemaVersion, 1); });
test('non-allowlisted top field rejected', () => {
  assert.throws(() => validateBundle({ ...good(), engineInternals: {} }), AllowlistError);
});
test('non-allowlisted nested field rejected', () => {
  const b = good(); b.selections[0].rawEdge = 0.2;
  assert.throws(() => validateBundle(b), /selections\[0\]\.rawEdge/);
});
test('wrong schema version rejected', () => {
  assert.throws(() => validateBundle({ ...good(), schemaVersion: 99 }), AllowlistError);
});
test('publish signs and consumer verifies', () => {
  const store = createStore();
  const r = publishBundle({ bundle: good(), privateKeyPem: priv, store });
  assert.equal(r.published, true);
  assert.equal(verifyEnvelope(store.current, pub).validForDate, '2026-12-13');
});
test('fail-closed: bad bundle does not replace last good, alert fires', () => {
  const store = createStore(); let alerts = 0;
  publishBundle({ bundle: good(), privateKeyPem: priv, store });
  const before = store.current;
  const bad = { ...good(), secret: 'x' };
  const r = publishBundle({ bundle: bad, privateKeyPem: priv, store, alert: () => alerts++ });
  assert.equal(r.published, false); assert.equal(store.current, before); assert.equal(alerts, 1);
});
test('tampered envelope fails verification', () => {
  const store = createStore();
  publishBundle({ bundle: good(), privateKeyPem: priv, store });
  const tampered = structuredClone(store.current);
  tampered.bundle.selections[0].odds = 99;
  assert.throws(() => verifyEnvelope(tampered, pub), /signature/);
});
test('kill switch blocks publish, last good serves', () => {
  const store = createStore();
  publishBundle({ bundle: good(), privateKeyPem: priv, store });
  const before = store.current;
  const r = publishBundle({ bundle: good(), privateKeyPem: priv, store, killSwitch: { enabled: true } });
  assert.equal(r.published, false); assert.equal(r.reason, 'kill_switch'); assert.equal(store.current, before);
});
test('query requires authorisation inside query', () => {
  const store = createStore();
  publishBundle({ bundle: good(), privateKeyPem: priv, store });
  assert.throws(() => queryFixture(store.current, pub, 'sr:match:1', null), /authoris/);
  assert.equal(queryFixture(store.current, pub, 'sr:match:1', { userId: 'u1' }).status, 'ok');
});
test('unknown fixture honest not-in-catalogue', () => {
  const store = createStore();
  publishBundle({ bundle: good(), privateKeyPem: priv, store });
  const r = queryFixture(store.current, pub, 'sr:match:999', { userId: 'u1' });
  assert.equal(r.status, 'not_in_catalogue');
});
test('freshness stale detection and watchdog alert', () => {
  const b = good();
  assert.equal(bundleFreshness(b, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3).state, 'fresh');
  assert.equal(bundleFreshness(b, new Date('2026-12-14T02:00:00Z'), 6 * 3600e3).state, 'stale');
  let alerts = 0;
  watchdog(b, new Date('2026-12-14T02:00:00Z'), 6 * 3600e3, () => alerts++);
  assert.equal(alerts, 1);
});
