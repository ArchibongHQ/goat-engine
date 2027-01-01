// Author tests, slice O bundle gate build, 19 Dec 2026 WAT.
// Q43 canonical contract is the board-product envelope. These tests
// pin the hardening and the publish gate. Synthetic codes only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { boardFromCodes, signBundle, createBundleConsumer } from '../board-product/src/index.js';
import { publishBoardBundle } from '../board-product/src/publish-gate.js';
import { createMemorySequenceStore } from '../board-chat/src/sequence-store.js';
import { validateBundle } from '../bundle-bridge/src/schema.js';

const kp = generateKeyPairSync('ed25519');
const pem = (k, t) => k.export({ type: t, format: 'pem' });
const priv = pem(kp.privateKey, 'pkcs8');
const ring = [{ keyId: 'k1', publicKeyPem: pem(kp.publicKey, 'spki'),
  notBefore: '2026-12-01T00:00:00Z', notAfter: '2027-01-15T00:00:00Z' }];
const selections = [{ fixtureId: 'sr:match:1', rationale: 'Both sides score often.' }];
const codesJson = (slips) => ({
  date: '2026-12-19', synthetic: true,
  codes: Object.fromEntries(slips.filter((s) => s.code).map((s) => [s.category, s.code])),
  slips,
});
const goodCodes = () => codesJson([
  { category: 'steady_2', name: 'Steady 2', code: 'TEST40', legs: [{}, {}] },
]);
const baseBoard = () => boardFromCodes(goodCodes(), { selections });
const sign = (payload, extra = {}) => signBundle({ payload, privateKeyPem: priv,
  keyId: 'k1', sequence: 1, issuedAt: '2026-12-19T05:00:00Z',
  expiresAt: '2026-12-20T23:00:00Z', now: '2026-12-19T05:00:00Z', ...extra });
const tmp = () => mkdtempSync(join(tmpdir(), 'goat-bundle-gate-'));
const gate = (over = {}) => {
  const dir = tmp();
  return publishBoardBundle({
    codesJson: goodCodes(), selections, privateKeyPem: priv, keyId: 'k1',
    keyring: ring, sequenceStore: createMemorySequenceStore(),
    issuedAt: '2026-12-19T05:00:00Z', expiresAt: '2026-12-20T23:00:00Z',
    killSwitch: { enabled: false },
    envelopePath: join(dir, 'bundle_envelope.json'),
    recordPath: join(dir, 'bundle_publish_record.json'),
    now: () => new Date('2026-12-19T05:00:00Z'), ...over,
  });
};

test('hardening: whitespace code, early Overnight, selections, category set reject at sign', () => {
  const p1 = baseBoard();
  p1.categories[0] = { ...p1.categories[0], status: 'booked', code: '   ', legs: 2 };
  assert.throws(() => sign(p1), /empty code/);
  const p2 = { ...baseBoard(), earlyOvernight:
    { category: 'overnight', name: 'Overnight', code: '', legs: 3, status: 'booked' } };
  assert.throws(() => sign(p2), /empty code/);
  const p3 = baseBoard(); delete p3.selections;
  assert.throws(() => sign(p3), /selections/);
  const p4 = baseBoard(); p4.categories = p4.categories.slice(0, 1);
  assert.throws(() => sign(p4), /adopted 51 categories in order/);
  const p5 = baseBoard();
  p5.selections = [{ fixtureId: 'sr:match:1', rationale: '   ' }];
  assert.throws(() => sign(p5), /rationale/);
  assert.throws(() => sign(baseBoard(), { keyId: '  ' }), /keyId/);
});

test('hardening: strict times at sign and consume, no NaN pass', () => {
  assert.throws(() => sign(baseBoard(), { expiresAt: 'not-a-date' }), /expiresAt/);
  assert.throws(() => sign(baseBoard(), { issuedAt: 'not-a-date' }), /issuedAt/);
  assert.throws(() => sign(baseBoard(), {
    issuedAt: '2026-12-18T05:00:00Z', expiresAt: '2026-12-18T06:00:00Z',
  }), /expired/);
  const env = sign(baseBoard());
  assert.throws(() => createBundleConsumer({ keyring: ring })
    .consume(env, { now: 'not-a-date' }), /now/);
  assert.throws(() => createBundleConsumer({ keyring: ring })
    .consume(env, { now: '2026-12-19T04:00:00Z' }), /future/);
  const badRing = [{ ...ring[0], notAfter: 'not-a-date' }];
  assert.throws(() => createBundleConsumer({ keyring: badRing })
    .consume(env, { now: '2026-12-19T06:00:00Z' }), /notAfter/);
});

test('hardening: bundle-bridge schema rejects whitespace code and rationale', () => {
  const b = { schemaVersion: 1, generatedAt: '2026-12-19T01:00:00Z',
    validForDate: '2026-12-19',
    fixtures: [{ id: 'sr:match:1', home: 'A', away: 'B', league: 'L',
      kickoff: '2026-12-19T15:00:00Z' }],
    selections: [{ fixtureId: 'sr:match:1', market: 'M', pick: 'P', odds: 1.5,
      confidence: 0.7, rationale: '   ', labels: [] }],
    slips: [{ name: 'Steady 2', code: '   ', totalOdds: 3.2,
      legs: [{ fixtureId: 'sr:match:1', pick: 'P' }] }],
    reports: [], scorecard: { settled: 0, hits: 0 } };
  assert.throws(() => validateBundle(b), /allowlist/);
});

test('gate: honest empty categories publish labelled and listed, record carries no code', () => {
  const dir = tmp();
  const envelopePath = join(dir, 'bundle_envelope.json');
  const recordPath = join(dir, 'bundle_publish_record.json');
  const out = gate({ envelopePath, recordPath });
  assert.equal(out.published, true);
  assert.equal(out.record.gate_result, 'published');
  assert.equal(out.record.sequence, 1);
  assert.equal(out.record.key_id, 'k1');
  assert.equal(out.record.fingerprint, out.envelope.fingerprint);
  assert.ok(out.record.empty_categories.length >= 12);
  assert.ok(!readFileSync(recordPath, 'utf8').includes('TEST40'));
  const env = JSON.parse(readFileSync(envelopePath, 'utf8'));
  const consumer = createBundleConsumer({ keyring: ring });
  assert.equal(consumer.consume(env, { now: '2026-12-19T06:00:00Z' }).sequence, 1);
  assert.throws(() => consumer.consume(env, { now: '2026-12-19T06:01:00Z' }), /replay/);
});

test('gate: legs with empty or whitespace code reject, slip named, no envelope', () => {
  for (const code of ['', '   ']) {
    const dir = tmp();
    const envelopePath = join(dir, 'bundle_envelope.json');
    writeFileSync(envelopePath, 'previous\n');
    const out = gate({ envelopePath,
      recordPath: join(dir, 'bundle_publish_record.json'),
      codesJson: codesJson([{ category: 'steady_2', name: 'Steady 2', code, legs: [{}, {}] }]) });
    assert.equal(out.published, false);
    assert.match(out.record.reasons.join(' '), /Double Pick: 2 legs with empty code/);
    assert.equal(readFileSync(envelopePath, 'utf8'), 'previous\n');
  }
  const zero = gate({ codesJson: codesJson([
    { category: 'steady_2', name: 'Steady 2', code: 'TEST40', legs: [] }]) });
  assert.equal(zero.published, false);
  assert.match(zero.record.reasons.join(' '), /zero legs/);
});

test('gate: sequence advances, kill switch and missing key reject with reason recorded', () => {
  const store = createMemorySequenceStore();
  assert.equal(gate({ sequenceStore: store }).record.sequence, 1);
  assert.equal(gate({ sequenceStore: store }).record.sequence, 2);
  const killed = gate({ killSwitch: { enabled: true } });
  assert.equal(killed.published, false);
  assert.match(killed.record.reasons.join(' '), /kill switch/);
  const noKey = gate({ privateKeyPem: null, keyId: null });
  assert.equal(noKey.published, false);
  assert.deepEqual(noKey.record.reasons, ['signing_key_unavailable']);
});

test('cli: no signing key configured writes rejected record and exits non-zero', () => {
  const dir = tmp();
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(goodCodes()));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ verdicts: [
    { eventId: 'sr:match:1', verdict: 'SELECTION', rationale: 'Both sides score often.' }] }));
  const cli = fileURLToPath(new URL('../board-product/src/publish-cli.js', import.meta.url));
  const env = { ...process.env };
  for (const k of Object.keys(env)) if (k.startsWith('BUNDLE_PUBLISH_')) delete env[k];
  let code = 0;
  try { execFileSync(process.execPath, [cli, dir], { env, encoding: 'utf8' }); }
  catch (e) { code = e.status; }
  assert.notEqual(code, 0);
  const record = JSON.parse(readFileSync(join(dir, 'bundle_publish_record.json'), 'utf8'));
  assert.equal(record.gate_result, 'rejected');
  assert.deepEqual(record.reasons, ['signing_key_unavailable']);
  assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
});

// BA brief regression tests, slice DD, 19 Dec 2026 WAT. Spelling
// variants must classify through the builder resolver, and the
// consumer self-check must run at the gate now, not issuedAt.
const gateIn = (over = {}) => {
  const dir = tmp();
  const store = createMemorySequenceStore();
  const out = gate({ sequenceStore: store,
    envelopePath: join(dir, 'bundle_envelope.json'),
    recordPath: join(dir, 'bundle_publish_record.json'), ...over });
  return { dir, store, out };
};

test('gate variant: category steady2 and STEADY_2 with legs and empty code reject', () => {
  for (const category of ['steady2', 'STEADY_2']) {
    const { dir, store, out } = gateIn({ codesJson: codesJson([
      { category, code: '', legs: [{}, {}] }]) });
    assert.equal(out.published, false, category);
    assert.match(out.record.reasons.join(' '), /Double Pick: 2 legs with empty code/);
    assert.equal(out.record.gate_result, 'rejected');
    assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
    assert.equal(store.readLastSequence(), 0);
  }
});

test('gate variant: display name Steady2 with legs and whitespace code rejects', () => {
  const { dir, store, out } = gateIn({ codesJson: {
    date: '2026-12-19', synthetic: true, codes: {},
    slips: [{ name: 'Steady2', code: '   ', legs: [{}, {}] }] } });
  assert.equal(out.published, false);
  assert.match(out.record.reasons.join(' '), /Double Pick: 2 legs with empty code/);
  assert.equal(out.record.gate_result, 'rejected');
  assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
  assert.equal(store.readLastSequence(), 0);
});

test('gate variant: early over-night with legs and empty code rejects', () => {
  const { dir, store, out } = gateIn({ codesJson: codesJson([
    { category: 'over-night', code: '', legs: [{}, {}] }]) });
  assert.equal(out.published, false);
  assert.match(out.record.reasons.join(' '), /Overnight: 2 legs with empty code/);
  assert.equal(out.record.gate_result, 'rejected');
  assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
  assert.equal(store.readLastSequence(), 0);
});

test('gate variant: retired spelling does not block, adopted xg_10 empty code blocks', () => {
  const { out } = gateIn({ codesJson: codesJson([
    { category: 'steady_2', name: 'Steady 2', code: 'TEST40', legs: [{}, {}] },
    { category: 'hundred_odds', code: '', legs: [{}, {}] }]) });
  assert.equal(out.published, true);
  assert.ok(!out.record.stripped.includes('xG 10'));
  assert.ok(out.record.stripped.includes('100 odds'));
  assert.deepEqual(out.envelope.payload.shadowStripped, []);
  for (const row of out.envelope.payload.retiredStripped)
    assert.equal(row.code, null);
  // xg_10 is an adopted optional row now, not shadow. Legs with
  // an empty code reject by name like every adopted row.
  const blocked = gateIn({ codesJson: codesJson([
    { category: 'steady_2', name: 'Steady 2', code: 'TEST40', legs: [{}, {}] },
    { category: 'xg10', code: '', legs: [{}, {}] }]) });
  assert.equal(blocked.out.published, false);
  assert.match(blocked.out.record.reasons.join(' '),
    /xG 10: 2 legs with empty code/);
  assert.equal(blocked.out.record.gate_result, 'rejected');
  assert.equal(existsSync(join(blocked.dir, 'bundle_envelope.json')), false);
  assert.equal(blocked.store.readLastSequence(), 0);
});

test('gate variant: code under variant codes map key publishes booked', () => {
  const { out } = gateIn({ codesJson: {
    date: '2026-12-19', synthetic: true, codes: { steady2: 'TEST40' },
    slips: [{ category: 'steady_2', name: 'Steady 2', legs: [{}, {}] }] } });
  assert.equal(out.published, true);
  const row = out.envelope.payload.categories.find((c) => c.category === 'steady_2');
  assert.equal(row.status, 'booked');
  assert.equal(row.code, 'TEST40');
});

test('gate time: backdated issue with expired key window rejects, sequence kept', () => {
  const { dir, store, out } = gateIn({
    issuedAt: '2026-12-19T05:00:00Z', expiresAt: '2027-02-02T23:00:00Z',
    now: () => new Date('2027-02-01T05:00:00Z') });
  assert.equal(out.published, false);
  assert.match(out.record.reasons.join(' '), /validity window/);
  assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
  assert.equal(store.readLastSequence(), 0);
});

test('gate time: future issue beyond skew rejects, sequence kept', () => {
  const { dir, store, out } = gateIn({
    issuedAt: '2026-12-19T06:00:00Z', expiresAt: '2026-12-20T23:00:00Z',
    now: () => new Date('2026-12-19T05:00:00Z') });
  assert.equal(out.published, false);
  assert.match(out.record.reasons.join(' '), /future/);
  assert.equal(existsSync(join(dir, 'bundle_envelope.json')), false);
  assert.equal(store.readLastSequence(), 0);
});

test('gate time: issue inside five minute skew still publishes', () => {
  const { out } = gateIn({
    issuedAt: '2026-12-19T05:04:00Z', expiresAt: '2026-12-20T23:00:00Z',
    now: () => new Date('2026-12-19T05:00:00Z') });
  assert.equal(out.published, true);
  assert.equal(out.record.gate_result, 'published');
});
