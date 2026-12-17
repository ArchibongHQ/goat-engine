import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { createStore, publishBundle } from '../../bundle-bridge/src/publisher.js';
import { createApi } from '../src/service.js';
import { handleWebRequest } from '../src/web.js';
import { handleTelegramCommand } from '../src/telegram.js';

const { publicKey, privateKey } = generateKeyPairSync('ed25519');
const pub = publicKey.export({ type: 'spki', format: 'pem' });
const priv = privateKey.export({ type: 'pkcs8', format: 'pem' });
const bundle = {
  schemaVersion: 1, generatedAt: '2026-12-13T00:05:00.000Z', validForDate: '2026-12-13',
  fixtures: [{ id: 'f1', home: 'Alpha', away: 'Beta', league: 'Test League', kickoff: '2026-12-13T15:00:00.000Z' }],
  selections: [{ fixtureId: 'f1', market: 'Match result', pick: 'Alpha', odds: 2.1, confidence: 0.6, rationale: 'Form edge.', labels: [] }],
  slips: [{ name: 'Steady 2', code: 'ABC123', totalOdds: 3.2, legs: [{ fixtureId: 'f1', pick: 'Alpha' }] }],
  reports: [], scorecard: { settled: 0, hits: 0 },
};
function api(now = new Date('2026-12-13T01:00:00Z')) {
  const store = createStore();
  publishBundle({ bundle, privateKeyPem: priv, store });
  return createApi({ getEnvelope: () => store.current, publicKeyPem: pub, now: () => now });
}
const auth = { userId: 'u1' };

test('web today returns verified fixtures+selections', () => {
  const r = handleWebRequest(api(), { method: 'GET', path: '/api/today', auth });
  assert.equal(r.statusCode, 200);
  assert.equal(r.body.freshness.state, 'fresh');
  assert.equal(r.body.fixtures[0].home, 'Alpha');
  assert.equal(r.body.selections[0].pick, 'Alpha');
});
test('web requires auth, unknown route 404, non-GET 405', () => {
  assert.equal(handleWebRequest(api(), { method: 'GET', path: '/api/today' }).statusCode, 401);
  assert.equal(handleWebRequest(api(), { method: 'GET', path: '/nope', auth }).statusCode, 404);
  assert.equal(handleWebRequest(api(), { method: 'POST', path: '/api/today', auth }).statusCode, 405);
});
test('web fixture + slips routes', () => {
  assert.equal(handleWebRequest(api(), { method: 'GET', path: '/api/fixture/f1', auth }).body.fixture.away, 'Beta');
  assert.equal(handleWebRequest(api(), { method: 'GET', path: '/api/fixture/zz', auth }).statusCode, 404);
  assert.equal(handleWebRequest(api(), { method: 'GET', path: '/api/slips', auth }).body.slips[0].code, 'ABC123');
});
test('tampered bundle fails closed 503, no data', () => {
  const store = createStore(); publishBundle({ bundle, privateKeyPem: priv, store });
  store.current.bundle.fixtures[0].home = 'Evil';
  const a = createApi({ getEnvelope: () => store.current, publicKeyPem: pub });
  const r = handleWebRequest(a, { method: 'GET', path: '/api/today', auth });
  assert.equal(r.statusCode, 503); assert.equal(r.body.fixtures, undefined);
});
test('missing bundle 503; stale bundle flagged, still verified data', () => {
  const none = createApi({ getEnvelope: () => null, publicKeyPem: pub });
  assert.equal(handleWebRequest(none, { method: 'GET', path: '/api/today', auth }).statusCode, 503);
  const r = handleWebRequest(api(new Date('2026-12-14T01:00:00Z')), { method: 'GET', path: '/api/today', auth });
  assert.equal(r.body.freshness.state, 'stale'); assert.ok(r.body.freshness.userMessage);
});
test('telegram /today and /slips use same service; unauth refused', async () => {
  assert.match(await handleTelegramCommand(api(), '/today', auth), /Alpha v Beta.*Alpha @2\.1/s);
  assert.match(await handleTelegramCommand(api(), '/slips', auth), /ABC123/);
  assert.match(await handleTelegramCommand(api(), '/today', null), /sign in/i);
  assert.match(await handleTelegramCommand(api(), '/bogus', auth), /Unknown/);
});
