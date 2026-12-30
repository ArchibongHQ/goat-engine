import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier, BOARD_CATEGORY_VERSION } from '../board-feed.mjs';
import { signBundle, CATEGORY_DEFS } from '../../board-product/src/index.js';

// codeIssuedAt comes only from the per-slip booked_at_utc stamp.
// The document generated_at_utc must never stand in for it: a
// legacy slip with only a document stamp exposes null and no
// expiry flag.
function boardWith(slips, generatedAt, codes = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-issued-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-19', generated_at_utc: generatedAt,
    codes, slips,
  }));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2026-12-19', verdicts: [] }));
  return loadBoard({ dir });
}

// Test-change-reason: main's strict six-character code grammar
// refuses the old TESTCODE fixture; the stamp assertions are unchanged.
const slip = (extra) => ({
  category: 'steady_2', display_name: 'Steady 2', code: 'TEST32',
  status: 'booked', legs: 2, combined_odds: 2.4, ...extra,
});
const row = (b) => b.slips.find((s) => s.category === 'steady_2');

test('per-slip stamp exposed as codeIssuedAt, fresh not expired', () => {
  const fresh = new Date(Date.now() - 60e3).toISOString();
  const b = boardWith([slip({ booked_at_utc: fresh })],
    new Date().toISOString());
  assert.equal(row(b).codeIssuedAt, fresh);
  assert.equal(row(b).codeExpired, false);
});

test('stamp older than the catalogue window flags expired', () => {
  const old = new Date(Date.now() - 7 * 3600e3).toISOString();
  const b = boardWith([slip({ booked_at_utc: old })],
    new Date().toISOString());
  assert.equal(row(b).codeIssuedAt, old);
  assert.equal(row(b).codeExpired, true);
});

test('legacy slip: null, no generatedAt fallback, not expired', () => {
  const b = boardWith([slip({})], new Date().toISOString());
  assert.equal(row(b).codeIssuedAt, null);
  assert.equal(row(b).codeExpired, false);
});

test('dailyReport carries it for paid tiers, preview leaks none', () => {
  const fresh = new Date(Date.now() - 60e3).toISOString();
  const b = boardWith([slip({ booked_at_utc: fresh })],
    new Date().toISOString());
  const paid = boardForTier(b, 'jjc');
  const cat = paid.dailyReport.categories
    .find((c) => c.category === 'steady_2');
  assert.equal(cat.codeIssuedAt, fresh);
  const preview = boardForTier(b, 'free-trial');
  assert.ok(!JSON.stringify(preview).includes(fresh));
});

test('dashboard card renders the expiry copy when flagged', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.ok(app.includes('codeExpired'));
  assert.ok(app.includes('This code has expired.'));
});

test('signed bundle keeps the slip stamp through the allowlist', () => {
  const keys = generateKeyPairSync('ed25519');
  const pub = keys.publicKey.export({ type: 'spki', format: 'pem' });
  const priv = keys.privateKey.export({ type: 'pkcs8', format: 'pem' });
  const now = new Date();
  const today = new Date(now.getTime() + 3600e3).toISOString().slice(0, 10);
  const fresh = new Date(now.getTime() - 60e3).toISOString();
  const signed = signBundle({
    privateKeyPem: priv, keyId: 'board-1', sequence: 7,
    issuedAt: new Date(now.getTime() - 120e3).toISOString(),
    expiresAt: new Date(now.getTime() + 3600e3).toISOString(),
    payload: {
      date: today, categoryVersion: BOARD_CATEGORY_VERSION,
      selections: [], // bundle gate requires the array at sign time
      categories: CATEGORY_DEFS.map((c) => ({
        category: c.category, name: c.name,
        status: c.category === 'steady_2' ? 'booked' : 'empty',
        code: c.category === 'steady_2' ? 'TEST32' : null,
        legs: c.category === 'steady_2' ? 2 : 0,
      })),
      codes: {
        date: today, codes: { steady_2: 'TEST32' },
        slips: [slip({ booked_at_utc: fresh })],
      },
      verdicts: { date: today, verdicts: [] },
    },
  });
  const dir = mkdtempSync(join(tmpdir(), 'goat-issued-signed-'));
  writeFileSync(join(dir, 'signed-bundle.json'), JSON.stringify(signed));
  const b = loadBoard({
    dir, now,
    env: { GOAT_ENV: 'staging', BUNDLE_SIGNING_PUBLIC_KEY: pub,
      BUNDLE_SIGNING_KEY_ID: 'board-1' },
  });
  assert.equal(b.source, 'signed-bundle');
  assert.equal(row(b).codeIssuedAt, fresh);
  assert.equal(row(b).codeExpired, false);
});

test('future, impossible and zoneless stamps expose null', () => {
  for (const stamp of [new Date(Date.now() + 3600e3).toISOString(),
    '2026-02-31T04:00:00Z', '2026-12-19T04:00:00']) {
    const b = boardWith([slip({ booked_at_utc: stamp })],
      new Date().toISOString());
    assert.equal(row(b).codeIssuedAt, null);
    assert.equal(row(b).codeExpired, false);
  }
});

test('stamp requires slip code exactly equal to served code', () => {
  const fresh = new Date(Date.now() - 60e3).toISOString();
  for (const code of ['TEST31', null, 'bad code!']) {
    const b = boardWith([slip({ code, booked_at_utc: fresh })],
      new Date().toISOString(), { steady_2: 'TEST32' });
    assert.equal(row(b).code, code === 'TEST31' ? 'TEST31' : 'TEST32');
    assert.equal(row(b).booked_at_utc, null);
    assert.equal(row(b).codeIssuedAt, null);
    assert.equal(row(b).codeExpired, false);
  }
});

test('stamp kept when map code absent, equal or invalid', () => {
  const fresh = new Date(Date.now() - 60e3).toISOString();
  for (const codes of [{}, { steady_2: 'TEST32' },
    { steady_2: 'bad code!' }]) {
    const b = boardWith([slip({ booked_at_utc: fresh })],
      new Date().toISOString(), codes);
    assert.equal(row(b).codeIssuedAt, fresh);
  }
});

test('signed bundle cleaner drops stamp for mismatched codes', () => {
  const keys = generateKeyPairSync('ed25519');
  const pub = keys.publicKey.export({ type: 'spki', format: 'pem' });
  const priv = keys.privateKey.export({ type: 'pkcs8', format: 'pem' });
  const now = new Date();
  const today = new Date(now.getTime() + 3600e3).toISOString().slice(0, 10);
  const fresh = new Date(now.getTime() - 60e3).toISOString();
  const signed = signBundle({
    privateKeyPem: priv, keyId: 'board-1', sequence: 8,
    issuedAt: new Date(now.getTime() - 120e3).toISOString(),
    expiresAt: new Date(now.getTime() + 3600e3).toISOString(),
    payload: {
      date: today, categoryVersion: BOARD_CATEGORY_VERSION,
      selections: [], // bundle gate requires the array at sign time
      categories: CATEGORY_DEFS.map((c) => ({
        category: c.category, name: c.name,
        status: c.category === 'steady_2' ? 'booked' : 'empty',
        code: c.category === 'steady_2' ? 'TEST32' : null,
        legs: c.category === 'steady_2' ? 2 : 0,
      })),
      codes: {
        date: today, codes: { steady_2: 'TEST32' },
        slips: [slip({ code: 'TEST31', booked_at_utc: fresh })],
      },
      verdicts: { date: today, verdicts: [] },
    },
  });
  assert.equal('booked_at_utc' in signed.payload.codes.slips[0], false);
  const dir = mkdtempSync(join(tmpdir(), 'goat-issued-signed-mismatch-'));
  writeFileSync(join(dir, 'signed-bundle.json'), JSON.stringify(signed));
  const b = loadBoard({
    dir, now,
    env: { GOAT_ENV: 'staging', BUNDLE_SIGNING_PUBLIC_KEY: pub,
      BUNDLE_SIGNING_KEY_ID: 'board-1' },
  });
  assert.equal(b.source, 'signed-bundle');
  assert.equal(row(b).code, 'TEST31');
  assert.equal(row(b).booked_at_utc, null);
  assert.equal(row(b).codeIssuedAt, null);
});

test('hand built codeIssuedAt alone exposes null', () => {
  const fresh = new Date(Date.now() - 60e3).toISOString();
  const b = boardWith([slip({})], new Date().toISOString());
  b.slips = b.slips.map((x) => x.category === 'steady_2'
    ? { ...x, codeIssuedAt: fresh } : x);
  const paid = boardForTier(b, 'jjc');
  const cat = paid.slips.find((x) => x.category === 'steady_2');
  assert.equal(cat.codeIssuedAt, null);
});
