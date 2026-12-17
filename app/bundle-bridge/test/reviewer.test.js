// Reviewer tests (separate from author tests in bundle.test.js).
// Each test asserts the CORRECT secure behaviour for the signed-bundle
// bridge. A failing test here is defect evidence against src/ — do not
// weaken these tests to make them pass; fix src/ or record a waiver.
//
// Areas probed: empty/missing arrays, null bundle, labels non-array,
// confidence out of range, odds <= 1, duplicate fixture ids, signature
// from wrong key, envelope algorithm confusion, generatedAt in future,
// kill switch with no prior bundle, alert throwing — plus adjacent
// integrity edges found while reading (required fields/types, orphan
// references, invalid calendar dates, signing failure, mutation of
// returned objects, malformed kill switch).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, createHmac } from 'node:crypto';
import { validateBundle, AllowlistError, canonicalJson } from '../src/schema.js';
import { publishBundle, createStore } from '../src/publisher.js';
import { verifyEnvelope, queryFixture } from '../src/consumer.js';
import { bundleFreshness, watchdog } from '../src/freshness.js';

const { publicKey, privateKey } = generateKeyPairSync('ed25519');
const pub = publicKey.export({ type: 'spki', format: 'pem' });
const priv = privateKey.export({ type: 'pkcs8', format: 'pem' });
// Attacker / wrong keypair.
const other = generateKeyPairSync('ed25519');
const otherPub = other.publicKey.export({ type: 'spki', format: 'pem' });
const otherPriv = other.privateKey.export({ type: 'pkcs8', format: 'pem' });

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

function publishedStore(bundle = good()) {
  const store = createStore();
  const r = publishBundle({ bundle, privateKeyPem: priv, store });
  assert.equal(r.published, true, 'setup publish must succeed');
  return store;
}

// ---------- null / non-object bundle ----------

test('reviewer: null/undefined/array/string/number bundle rejected by validateBundle', () => {
  for (const bad of [null, undefined, [], 'bundle', 42, true]) {
    assert.throws(() => validateBundle(bad), AllowlistError, `validateBundle(${String(bad)})`);
  }
});

test('reviewer: publishing null bundle fails closed, alerts, store untouched', () => {
  const store = publishedStore();
  const before = store.current;
  let alerts = 0;
  const r = publishBundle({ bundle: null, privateKeyPem: priv, store, alert: () => alerts++ });
  assert.equal(r.published, false);
  assert.equal(store.current, before);
  assert.equal(store.publishCount, 1);
  assert.equal(alerts, 1);
});

test('reviewer: empty object bundle rejected (all fields missing)', () => {
  assert.throws(() => validateBundle({}), AllowlistError);
});

// ---------- missing / empty arrays ----------

for (const field of ['fixtures', 'selections', 'slips', 'reports', 'scorecard']) {
  test(`reviewer: missing ${field} rejected`, () => {
    const b = good(); delete b[field];
    assert.throws(() => validateBundle(b), AllowlistError);
  });
  test(`reviewer: ${field} of wrong type rejected`, () => {
    const b = good(); b[field] = field === 'scorecard' ? [] : { not: 'an array' };
    assert.throws(() => validateBundle(b), AllowlistError);
  });
}

// An upstream bug producing zero fixtures/selections must not silently
// replace the last good board with a verified, "fresh", empty one.
// (If a legitimate empty-day bundle exists, it needs an explicit marker
// distinct from an accidental empty array.)
test('reviewer: empty fixtures array rejected', () => {
  const b = good(); b.fixtures = [];
  assert.throws(() => validateBundle(b), AllowlistError);
});

test('reviewer: empty selections array rejected', () => {
  const b = good(); b.selections = [];
  assert.throws(() => validateBundle(b), AllowlistError);
});

test('reviewer: publishing empty-fixtures bundle does not replace last good', () => {
  const store = publishedStore();
  const before = store.current;
  const b = good(); b.fixtures = []; b.selections = []; b.slips = [];
  const r = publishBundle({ bundle: b, privateKeyPem: priv, store });
  assert.equal(r.published, false);
  assert.equal(store.current, before);
});

test('reviewer: slip with empty legs rejected', () => {
  const b = good(); b.slips[0].legs = [];
  assert.throws(() => validateBundle(b), AllowlistError);
});

test('reviewer: null items inside arrays rejected', () => {
  for (const field of ['fixtures', 'selections', 'slips', 'reports']) {
    const b = good(); b[field] = [null];
    assert.throws(() => validateBundle(b), AllowlistError, field);
  }
  const b = good(); b.slips[0].legs = [null];
  assert.throws(() => validateBundle(b), AllowlistError, 'legs');
});

// ---------- required fields / types (allowlist must not be extra-keys-only) ----------

test('reviewer: empty fixture/selection/slip/report/scorecard objects rejected', () => {
  const cases = [
    (b) => { b.fixtures = [{}]; },
    (b) => { b.selections = [{}]; },
    (b) => { b.slips = [{ legs: [{ fixtureId: 'sr:match:1', pick: '1X' }] }]; },
    (b) => { b.reports = [{}]; },
    (b) => { b.scorecard = {}; },
    (b) => { b.slips[0].legs = [{}]; },
  ];
  for (const mutate of cases) {
    const b = good(); mutate(b);
    assert.throws(() => validateBundle(b), AllowlistError);
  }
});

test('reviewer: fixture fields must be non-empty strings, kickoff a real date', () => {
  const cases = [
    (b) => { b.fixtures[0].id = ''; },
    (b) => { b.fixtures[0].id = 123; },
    (b) => { b.fixtures[0].home = ''; },
    (b) => { b.fixtures[0].away = { name: 'B' }; },
    (b) => { b.fixtures[0].league = null; },
    (b) => { b.fixtures[0].kickoff = 'not-a-date'; },
    (b) => { delete b.fixtures[0].kickoff; },
  ];
  for (const mutate of cases) {
    const b = good(); mutate(b);
    assert.throws(() => validateBundle(b), AllowlistError);
  }
});

test('reviewer: scorecard must be non-negative integers with hits <= settled', () => {
  const cases = [
    { settled: 14, hits: 15 },
    { settled: -1, hits: 0 },
    { settled: 14, hits: -1 },
    { settled: 14.5, hits: 9 },
    { settled: '14', hits: 9 },
    { settled: NaN, hits: 9 },
  ];
  for (const scorecard of cases) {
    const b = good(); b.scorecard = scorecard;
    assert.throws(() => validateBundle(b), AllowlistError, JSON.stringify(scorecard));
  }
});

test('reviewer: validForDate must be a real calendar date', () => {
  for (const d of ['2026-02-31', '2026-13-01', '2026-00-10', '13-12-2026', '2026-12-13T00:00:00Z']) {
    const b = good(); b.validForDate = d;
    assert.throws(() => validateBundle(b), AllowlistError, d);
  }
});

test('reviewer: generatedAt must be an ISO timestamp string', () => {
  for (const g of [123, 0, {}, [], 'not-a-date', '']) {
    const b = good(); b.generatedAt = g;
    assert.throws(() => validateBundle(b), AllowlistError, String(g));
  }
});

// ---------- labels ----------

test('reviewer: labels non-array rejected', () => {
  for (const labels of ['thin-data', { thin: true }, 42, null, undefined]) {
    const b = good(); b.selections[0].labels = labels;
    assert.throws(() => validateBundle(b), AllowlistError, String(labels));
  }
});

test('reviewer: labels must be strings (no smuggled objects/internals)', () => {
  for (const labels of [[{ rawEdge: 0.2 }], [42], [null], [['nested']], ['ok', { evil: 1 }]]) {
    const b = good(); b.selections[0].labels = labels;
    assert.throws(() => validateBundle(b), AllowlistError, JSON.stringify(labels));
  }
});

test('reviewer: string labels and empty labels accepted', () => {
  const b = good(); b.selections[0].labels = ['thin-data', 'negative-ev'];
  assert.equal(validateBundle(b), b);
});

// ---------- confidence / odds ranges ----------

test('reviewer: confidence outside [0,1] rejected', () => {
  for (const c of [-0.1, 1.01, 99, -1]) {
    const b = good(); b.selections[0].confidence = c;
    assert.throws(() => validateBundle(b), AllowlistError, `confidence=${c}`);
  }
});

test('reviewer: confidence non-finite / non-number rejected', () => {
  for (const c of [NaN, Infinity, -Infinity, '0.7', null, undefined, {}]) {
    const b = good(); b.selections[0].confidence = c;
    assert.throws(() => validateBundle(b), AllowlistError, `confidence=${String(c)}`);
  }
});

test('reviewer: odds <= 1 rejected', () => {
  for (const o of [1, 0.99, 0.5, 0, -2]) {
    const b = good(); b.selections[0].odds = o;
    assert.throws(() => validateBundle(b), AllowlistError, `odds=${o}`);
  }
});

test('reviewer: odds non-finite / non-number rejected', () => {
  for (const o of [NaN, Infinity, '1.5', null, undefined]) {
    const b = good(); b.selections[0].odds = o;
    assert.throws(() => validateBundle(b), AllowlistError, `odds=${String(o)}`);
  }
});

test('reviewer: slip totalOdds <= 1 / non-finite rejected', () => {
  for (const o of [1, 0.5, NaN, Infinity, '3.2']) {
    const b = good(); b.slips[0].totalOdds = o;
    assert.throws(() => validateBundle(b), AllowlistError, `totalOdds=${String(o)}`);
  }
});

test('reviewer: boundary values accepted (confidence 0 and 1, odds just above 1)', () => {
  for (const [confidence, odds] of [[0, 1.01], [1, 1.01], [0.5, 1000]]) {
    const b = good(); b.selections[0].confidence = confidence; b.selections[0].odds = odds;
    assert.equal(validateBundle(b), b);
  }
});

// ---------- duplicate ids / orphan references ----------

test('reviewer: duplicate fixture ids rejected', () => {
  const b = good();
  b.fixtures.push({ id: 'sr:match:1', home: 'C', away: 'D', league: 'L', kickoff: '2026-12-13T18:00:00.000Z' });
  assert.throws(() => validateBundle(b), AllowlistError);
});

test('reviewer: selection referencing unknown fixture rejected', () => {
  const b = good(); b.selections[0].fixtureId = 'sr:match:does-not-exist';
  assert.throws(() => validateBundle(b), AllowlistError);
});

test('reviewer: slip leg referencing unknown fixture rejected', () => {
  const b = good(); b.slips[0].legs[0].fixtureId = 'sr:match:does-not-exist';
  assert.throws(() => validateBundle(b), AllowlistError);
});

// ---------- signature from wrong key / tampering variants ----------

test('reviewer: bundle signed with wrong private key fails verification', () => {
  const store = createStore();
  const r = publishBundle({ bundle: good(), privateKeyPem: otherPriv, store });
  assert.equal(r.published, true); // publisher cannot know; consumer must catch it
  assert.throws(() => verifyEnvelope(store.current, pub), /signature/);
});

test('reviewer: valid envelope fails against wrong public key', () => {
  const store = publishedStore();
  assert.throws(() => verifyEnvelope(store.current, otherPub), /signature/);
});

test('reviewer: signature transplanted from another bundle rejected', () => {
  const a = publishedStore();
  const b2 = good(); b2.selections[0].odds = 9.9;
  const bStore = publishedStore(b2);
  const swapped = { bundle: bStore.current.bundle, signature: a.current.signature, algorithm: 'Ed25519' };
  assert.throws(() => verifyEnvelope(swapped, pub), /signature/);
});

test('reviewer: garbage / truncated / empty signature rejected', () => {
  const store = publishedStore();
  for (const signature of ['', '!!!not-base64!!!', store.current.signature.slice(0, 20),
    Buffer.alloc(64, 7).toString('base64')]) {
    assert.throws(() => verifyEnvelope({ ...store.current, signature }, pub), undefined, signature);
  }
});

test('reviewer: null/missing envelope rejected by consumer and query', () => {
  for (const env of [null, undefined, {}, { bundle: good() }, { signature: 'x' }]) {
    assert.throws(() => verifyEnvelope(env, pub));
    assert.throws(() => queryFixture(env, pub, 'sr:match:1', { userId: 'u1' }));
  }
});

test('reviewer: envelope survives JSON round-trip and still verifies', () => {
  const store = publishedStore();
  const wire = JSON.parse(JSON.stringify(store.current));
  assert.equal(verifyEnvelope(wire, pub).validForDate, '2026-12-13');
});

test('reviewer: canonical JSON is key-order independent', () => {
  assert.equal(canonicalJson({ b: 1, a: { d: 2, c: 3 } }), canonicalJson({ a: { c: 3, d: 2 }, b: 1 }));
});

test('reviewer: __proto__/constructor keys in parsed bundle rejected', () => {
  const b = JSON.parse(JSON.stringify(good()));
  const poisoned = JSON.parse(`{"__proto__":{"polluted":true},${JSON.stringify(b).slice(1)}`);
  assert.throws(() => validateBundle(poisoned), AllowlistError);
  assert.equal({}.polluted, undefined);
});

// ---------- envelope algorithm confusion ----------

test('reviewer: algorithm "none" with empty signature rejected', () => {
  const store = publishedStore();
  assert.throws(() => verifyEnvelope({ bundle: store.current.bundle, signature: '', algorithm: 'none' }, pub));
});

test('reviewer: HMAC forgery using public key as secret rejected (HS256 confusion)', () => {
  const bundle = good();
  const forged = createHmac('sha256', pub).update(canonicalJson(bundle)).digest('base64');
  assert.throws(() => verifyEnvelope({ bundle, signature: forged, algorithm: 'HS256' }, pub));
});

// Strict envelope: the declared algorithm must be exactly the one the
// consumer verifies with. Accepting a mislabelled/missing algorithm is
// how downgrade/confusion bugs start when a second algorithm is added.
for (const algorithm of ['none', 'HS256', 'ed25519', 'EdDSA', undefined, null]) {
  test(`reviewer: envelope algorithm=${String(algorithm)} rejected even with valid signature`, () => {
    const store = publishedStore();
    assert.throws(() => verifyEnvelope({ ...store.current, algorithm }, pub));
  });
}

// ---------- generatedAt in future / freshness ----------

test('reviewer: bundle generated far in the future is not fresh', () => {
  const b = good(); b.generatedAt = '2027-12-13T01:00:00.000Z';
  const f = bundleFreshness(b, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3);
  assert.notEqual(f.state, 'fresh');
});

test('reviewer: watchdog alerts on future-dated bundle', () => {
  const b = good(); b.generatedAt = '2026-12-20T01:00:00.000Z';
  let alerts = 0;
  const f = watchdog(b, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3, () => alerts++);
  assert.notEqual(f.state, 'fresh');
  assert.equal(alerts, 1);
});

test('reviewer: small clock skew (2 minutes future) still fresh', () => {
  const b = good(); b.generatedAt = '2026-12-13T02:02:00.000Z';
  assert.equal(bundleFreshness(b, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3).state, 'fresh');
});

test('reviewer: freshness boundary — exactly maxAge fresh, 1ms over stale', () => {
  const b = good();
  const t0 = Date.parse(b.generatedAt);
  assert.equal(bundleFreshness(b, new Date(t0 + 6 * 3600e3), 6 * 3600e3).state, 'fresh');
  assert.equal(bundleFreshness(b, new Date(t0 + 6 * 3600e3 + 1), 6 * 3600e3).state, 'stale');
});

test('reviewer: invalid generatedAt is stale, never fresh', () => {
  const b = good(); b.generatedAt = 'garbage';
  assert.equal(bundleFreshness(b, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3).state, 'stale');
});

// No bundle at all is the stalest possible state: the watchdog must
// alert, not crash (a crash in the watchdog is a silent failure).
test('reviewer: watchdog on null bundle alerts instead of throwing', () => {
  let alerts = 0;
  let f;
  assert.doesNotThrow(() => {
    f = watchdog(null, new Date('2026-12-13T02:00:00Z'), 6 * 3600e3, () => alerts++);
  });
  assert.notEqual(f.state, 'fresh');
  assert.equal(alerts, 1);
});

// ---------- kill switch with no prior bundle ----------

test('reviewer: kill switch with no prior bundle blocks publish, store stays empty', () => {
  const store = createStore();
  const r = publishBundle({ bundle: good(), privateKeyPem: priv, store, killSwitch: { enabled: true } });
  assert.equal(r.published, false);
  assert.equal(r.reason, 'kill_switch');
  assert.equal(store.current, null);
  assert.equal(store.publishCount, 0);
  // And consumers get no data from the empty store.
  assert.throws(() => queryFixture(store.current, pub, 'sr:match:1', { userId: 'u1' }));
});

test('reviewer: malformed kill switch (null) fails closed gracefully, does not throw or publish', () => {
  const store = createStore();
  let r;
  assert.doesNotThrow(() => {
    r = publishBundle({ bundle: good(), privateKeyPem: priv, store, killSwitch: null });
  });
  assert.equal(r.published, false);
  assert.equal(store.current, null);
});

// ---------- alert throwing / signing failure ----------

test('reviewer: alert throwing on allowlist violation does not crash publisher or publish', () => {
  const store = publishedStore();
  const before = store.current;
  let r;
  assert.doesNotThrow(() => {
    r = publishBundle({
      bundle: { ...good(), secret: 'x' }, privateKeyPem: priv, store,
      alert: () => { throw new Error('alert channel down'); },
    });
  });
  assert.equal(r.published, false);
  assert.equal(store.current, before);
});

test('reviewer: watchdog alert throwing does not lose the stale result', () => {
  const b = good();
  let f;
  assert.doesNotThrow(() => {
    f = watchdog(b, new Date('2026-12-14T02:00:00Z'), 6 * 3600e3,
      () => { throw new Error('alert channel down'); });
  });
  assert.equal(f.state, 'stale');
});

test('reviewer: invalid private key fails closed with alert, does not throw or publish', () => {
  const store = publishedStore();
  const before = store.current;
  let alerts = 0; let r;
  assert.doesNotThrow(() => {
    r = publishBundle({
      bundle: good(), privateKeyPem: 'not-a-key', store, alert: () => alerts++,
    });
  });
  assert.equal(r.published, false);
  assert.equal(store.current, before);
  assert.equal(alerts, 1);
});

// ---------- mutation / reference sharing ----------

test('reviewer: mutating caller bundle after publish cannot poison stored bundle', () => {
  // Author fix (clone on publish) supersedes detection: mutation is isolated,
  // stored bundle still verifies with original values. Deliberate update.
  const b = good();
  const store = publishedStore(b);
  b.selections[0].odds = 99;
  assert.equal(verifyEnvelope(store.current, pub).selections[0].odds, 1.5);
});

// queryFixture hands out references into the stored bundle; a caller
// mutating its result must not poison the bundle for everyone else
// (currently that turns into a signature failure = denial of service).
test('reviewer: mutating query result does not poison subsequent queries', () => {
  const store = publishedStore();
  const first = queryFixture(store.current, pub, 'sr:match:1', { userId: 'u1' });
  first.fixture.home = 'HACKED';
  if (first.selections[0]) first.selections[0].odds = 99;
  const second = queryFixture(store.current, pub, 'sr:match:1', { userId: 'u2' });
  assert.equal(second.status, 'ok');
  assert.equal(second.fixture.home, 'A');
  assert.equal(second.selections[0].odds, 1.5);
});

// ---------- authorisation ordering ----------

test('reviewer: unauthenticated query rejected before envelope is even read', () => {
  // No auth + garbage envelope: must fail on authorisation, leaking
  // nothing about envelope validity.
  assert.throws(() => queryFixture(null, pub, 'sr:match:1', null), /authoris/);
  assert.throws(() => queryFixture(null, pub, 'sr:match:1', { userId: '' }), /authoris/);
  assert.throws(() => queryFixture(null, pub, 'sr:match:1', {}), /authoris/);
});
