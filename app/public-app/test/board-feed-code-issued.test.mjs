import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, boardForTier } from '../board-feed.mjs';

// codeIssuedAt comes only from the per-slip booked_at_utc stamp.
// The document generated_at_utc must never stand in for it: a
// legacy slip with only a document stamp exposes null and no
// expiry flag.
function boardWith(slips, generatedAt) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-issued-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-19', generated_at_utc: generatedAt,
    codes: {}, slips,
  }));
  writeFileSync(join(dir, 'verdicts.json'),
    JSON.stringify({ date: '2026-12-19', verdicts: [] }));
  return loadBoard({ dir });
}

const slip = (extra) => ({
  category: 'steady_2', display_name: 'Steady 2', code: 'TESTCODE',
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
  assert.ok(!JSON.stringify(preview.dailyReport).includes(fresh));
});

test('dashboard card renders the expiry copy when flagged', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.ok(app.includes('codeExpired'));
  assert.ok(app.includes('This code has expired.'));
});
