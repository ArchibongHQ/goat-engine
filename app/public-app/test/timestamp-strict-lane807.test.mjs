// Lane807: Date.parse rolls overflow timestamps forward, so
// 2026-02-30T10:00:00Z reads as 2 March. Inside a signed bundle
// that extends expiry validity the signature never granted.
// Every timestamp consumer strict-parses: overflow refuses by
// the site's existing named shape, bad strings echo nowhere,
// and valid leap, offset, and fractional forms keep exact
// instants. Admin directory filters calendar-check too.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, findBoardDir as findBoardDirForTest,
  BOARD_CATEGORY_VERSION } from '../board-feed.mjs';
import { bestPriceTable } from '../best-price.mjs';
import { normalizeAiSearchScores } from '../product.mjs';
import { diffLegAlerts } from '../tracking-alerts.mjs';
import { parseStrictTimestampMs } from '../strict-timestamp.mjs';
import { personalRecords } from '../subscriber-ledger.mjs';
import { createApp } from '../server.mjs';
import { signBundle, CATEGORY_DEFS } from '../../board-product/src/index.js';
import { loadEvaluationRecords } from '../../admin-ui/evaluations.mjs';
import { buildHomeRecord } from '../../admin-ui/home-record.mjs';

const keys = generateKeyPairSync('ed25519');
const pub = keys.publicKey.export({ type: 'spki', format: 'pem' });
const priv = keys.privateKey.export({ type: 'pkcs8', format: 'pem' });
const env = { GOAT_ENV: 'staging', BUNDLE_SIGNING_PUBLIC_KEY: pub,
  BUNDLE_SIGNING_KEY_ID: 'board-1' };

function signedDir({ date, issuedAt, expiresAt }) {
  const dir = mkdtempSync(join(tmpdir(), 'lane807-board-'));
  const signed = signBundle({
    privateKeyPem: priv, keyId: 'board-1', sequence: 7,
    issuedAt, expiresAt,
    payload: {
      date, categoryVersion: BOARD_CATEGORY_VERSION,
      categories: CATEGORY_DEFS.map((c) => ({ category: c.category,
        name: c.name, status: 'empty', code: null, legs: 0 })),
      selections: [],
      codes: { date, codes: {}, slips: [] },
      verdicts: { date, verdicts: [] },
      selections: [],
    },
  });
  writeFileSync(join(dir, 'signed-bundle.json'), JSON.stringify(signed));
  return dir;
}

test('signed bundle overflow expiry never extends validity', () => {
  // Now is 1 March in Lagos. An expiry written 30 February rolls
  // to 2 March under Date.parse and would serve; strict refuses.
  const dir = signedDir({ date: '2026-03-01',
    issuedAt: '2026-02-28T04:30:00Z', expiresAt: '2026-02-30T00:00:00Z' });
  const board = loadBoard({ dir, env, now: new Date('2026-03-01T05:00:00Z') });
  assert.equal(board.status, 'unknown');
  assert.equal(board.reason, 'signed_bundle_unverified');
  assert.deepEqual(board.slips, []);
  assert.equal(JSON.stringify(board).includes('2026-02-30'), false);
});

test('signed bundle overflow issued time refuses, valid leap serves', () => {
  const bad = signedDir({ date: '2026-03-03',
    issuedAt: '2026-02-30T04:30:00Z', expiresAt: '2026-03-04T00:00:00Z' });
  const refused = loadBoard({ dir: bad, env,
    now: new Date('2026-03-03T05:00:00Z') });
  assert.equal(refused.status, 'unknown');
  assert.deepEqual(refused.slips, []);
  const good = signedDir({ date: '2028-02-29',
    issuedAt: '2028-02-29T04:30:00.500+01:00',
    expiresAt: '2028-03-01T00:00:00Z' });
  const served = loadBoard({ dir: good, env,
    now: new Date('2028-02-29T05:00:00Z') });
  assert.equal(served.status, 'published');
  assert.equal(served.date, '2028-02-29');
});

test('best price overflow capture time refuses named, no echo', () => {
  const nowMs = Date.parse('2026-03-02T12:00:00Z');
  const leg = (capturedAt) => ({ legs: [{ game: 'A v B',
    market: 'Match result', selection: 'A', prices: [
      { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt }] }] });
  const bad = bestPriceTable(leg('2026-02-30T11:55:00Z'), nowMs);
  assert.equal(bad.ok, false);
  assert.equal(bad.reason, 'price_time_invalid');
  assert.equal(JSON.stringify(bad).includes('2026-02-30'), false);
  for (const overflow of ['2026-03-02T24:00:00Z', '2026-03-02T11:60:00Z',
    '2026-13-02T11:55:00Z', '2027-02-29T11:55:00Z']) {
    assert.equal(bestPriceTable(leg(overflow), nowMs).reason,
      'price_time_invalid', overflow);
  }
  const good = bestPriceTable(leg('2026-03-02T12:55:00.250+01:00'), nowMs);
  assert.equal(good.ok, true, JSON.stringify(good));
  assert.equal(good.rows[0].prices[0].capturedAt,
    '2026-03-02T11:55:00.250Z');
});

test('live score overflow observed time drops the row', () => {
  const nowMs = Date.parse('2026-03-02T12:00:00Z');
  const row = (observedAt) => ({ home: 'A', away: 'B', homeGoals: 1,
    awayGoals: 0, minute: 10, sourceUrl: 'https://example.com/m',
    observedAt });
  const bad = normalizeAiSearchScores([row('2026-02-30T11:59:00Z')], nowMs);
  assert.deepEqual(bad, { scores: [], dropped: 1 });
  const good = normalizeAiSearchScores(
    [row('2028-02-29T12:59:00+01:00')],
    Date.parse('2028-02-29T12:00:00Z'));
  assert.equal(good.dropped, 0);
  assert.equal(good.scores[0].observedAt, '2028-02-29T11:59:00.000Z');
});

test('tracking overflow observed time never replaces a valid score', () => {
  const leg = (goals, observedAt) => ({ fixtureId: 'f1', home: 'A',
    away: 'B', market: '1x2', selection: 'A', state: 'live',
    score: { homeGoals: goals, awayGoals: 0, minute: 50,
      finished: false, sourceUrl: 'https://example.com/m',
      observedAt, stale: false } });
  const prev = [leg(1, '2026-03-01T12:00:00Z')];
  const bad = diffLegAlerts(prev, [leg(2, '2026-02-30T13:00:00Z')]);
  assert.deepEqual(bad.alerts, []);
  assert.equal(bad.legs[0].score.homeGoals, 1);
  assert.equal(bad.legs[0].score.observedAt, '2026-03-01T12:00:00Z');
  const good = diffLegAlerts(prev, [leg(2, '2026-03-01T12:05:00Z')]);
  assert.deepEqual(good.alerts.map((a) => a.kind), ['goal']);
  assert.equal(good.legs[0].score.homeGoals, 2);
});

test('ledger overflow settled time excludes the entry', () => {
  const entry = (settledAt) => ({ status: 'won', stakeNaira: 1000,
    returnedNaira: 2000, combinedOdds: 2, market: 'Match result',
    closingOdds: null, settledAt });
  const bad = personalRecords([entry('2026-02-30T12:00:00.000Z')],
    { from: '2026-03-01', to: '2026-03-31' });
  assert.equal(bad.ok, true);
  assert.equal(bad.sampleSize, 0);
  assert.equal(JSON.stringify(bad).includes('2026-02-30'), false);
  const good = personalRecords([entry('2028-02-29T13:00:00+01:00')],
    { from: '2028-02-01', to: '2028-02-29' });
  assert.equal(good.sampleSize, 1);
});

test('admin directory filters calendar-check impossible days', () => {
  const runs = mkdtempSync(join(tmpdir(), 'lane807-admin-'));
  for (const day of ['2028-02-29', '2028-02-30', '2029-02-29-revised']) {
    mkdirSync(join(runs, day), { recursive: true });
    writeFileSync(join(runs, day, 'scored_share.json'),
      JSON.stringify({ markets_offered: 1, markets_scored: 1,
        scored_share: 1 }));
  }
  assert.equal(loadEvaluationRecords(runs).sourceRun, '2028-02-29');
  const home = buildHomeRecord({ dailyRunsDir: runs,
    now: Date.parse('2028-03-01T12:00:00Z') });
  assert.equal(home.date, '2028-02-29');
  assert.equal(home.runId, '2028-02-29');
});

test('record route judges Lagos today from the injected clock', async () => {
  const runs = mkdtempSync(join(tmpdir(), 'lane807-record-'));
  mkdirSync(join(runs, '2026-03-01'), { recursive: true });
  writeFileSync(join(runs, '2026-03-01', 'scores.json'), JSON.stringify({
    date: '2026-03-01',
    summary: { overall: { n_graded: 2, n_win: 1, n_loss: 1,
      n_push: 0, profit_units: 0 } },
    by_confidence_band: [{ band: '60-70%', claimed: 0.65,
      n_win: 1, n_loss: 1 }],
    picks: [{ eventId: 'ev-1', home: 'Alpha', away: 'Beta',
      market: '1x2', outcome: 'home', specifier: '', odds: 1.8,
      result: '2-0', grade: 'W', confidence: 65 }],
  }));
  // 23:30 UTC on 1 March is 00:30 Lagos on 2 March, so age is
  // one day and fresh, whatever the host clock says.
  const server = createApp({ env: {}, runsDir: runs,
    now: () => new Date('2026-03-01T23:30:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const res = await fetch(
      `http://127.0.0.1:${server.address().port}/api/record`);
    const body = await res.json();
    assert.equal(body.feedAssessment.ageDays, 1);
    assert.equal(body.feedAssessment.freshness, 'fresh');
  } finally { server.close(); }
});

test('tracking invalid observed time alone alerts nothing, echoes nothing', () => {
  const leg = { fixtureId: 'f1', home: 'A', away: 'B', market: '1x2',
    selection: 'A', state: 'live',
    score: { homeGoals: 2, awayGoals: 0, minute: 50, finished: false,
      sourceUrl: 'https://example.com/m',
      observedAt: '2026-02-30T13:00:00Z', stale: false } };
  const r = diffLegAlerts([], [leg]);
  assert.deepEqual(r.alerts, []);
  assert.equal(r.legs[0].score, null);
  assert.equal(JSON.stringify(r).includes('2026-02-30'), false);
});

test('directory review: date-named files are not run directories', () => {
  const runs = mkdtempSync(join(tmpdir(), 'lane807-files-'));
  mkdirSync(join(runs, '2028-03-01'), { recursive: true });
  writeFileSync(join(runs, '2028-03-01', 'codes.json'), '{}');
  writeFileSync(join(runs, '2029-01-01'), 'not a directory');
  writeFileSync(join(runs, '2029-02-30'), 'not a directory');
  assert.equal(findBoardDirForTest({}, runs), join(runs, '2028-03-01'));
});

test('tracking legacy invalid previous score is no score at all', () => {
  const leg = (goals, observedAt) => ({ fixtureId: 'f1', home: 'A',
    away: 'B', market: '1x2', selection: 'A', state: 'live',
    score: { homeGoals: goals, awayGoals: 0, minute: 50,
      finished: false, sourceUrl: 'https://example.com/m',
      observedAt, stale: false } });
  // Stored before the strict fix, so the previous stamp is an
  // impossible day. It must not be kept, echoed, or alerted from.
  const prev = [leg(1, '2026-02-30T10:00:00Z')];
  const bothBad = diffLegAlerts(prev, [leg(2, '2026-02-31T10:00:00Z')]);
  assert.deepEqual(bothBad.alerts, []);
  assert.equal(bothBad.legs[0].score, null);
  assert.equal(JSON.stringify(bothBad).includes('2026-02-30'), false);
  assert.equal(JSON.stringify(bothBad).includes('2026-02-31'), false);
  // A valid incoming score stands on its own: first sourced
  // score, never a goal against the impossible baseline.
  const good = diffLegAlerts(prev, [leg(2, '2026-12-25T10:00:00Z')]);
  assert.deepEqual(good.alerts.map((a) => a.kind), ['first_score']);
  assert.equal(good.legs[0].score.homeGoals, 2);
  assert.equal(JSON.stringify(good).includes('2026-02-30'), false);
});

test('strict timestamp offsets bound to real zones, minus 12 to plus 14', () => {
  const at = (zone) => parseStrictTimestampMs(`2026-03-01T12:00:00${zone}`);
  assert.equal(at('-12:00'), Date.parse('2026-03-02T00:00:00Z'));
  assert.equal(at('+14:00'), Date.parse('2026-02-28T22:00:00Z'));
  for (const zone of ['-12:01', '-13:45', '-14:00', '+14:01']) {
    assert.equal(Number.isNaN(at(zone)), true, zone);
  }
});
