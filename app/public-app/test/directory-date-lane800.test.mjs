// Lane800: directory names are calendar-checked at load. A shape
// only filter counted 2026-02-30 as a scored day and latest date,
// and the feed assessment that refuses it had no production
// caller, so record routes bypassed it. Impossible directories
// are excluded with a census count, never scored, latest, fresh,
// or publishable. Real leap days still count and sort exact.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadPublicRecord } from '../public-record.mjs';
import { loadScoredRecords } from '../challenge-settlement.mjs';
import { findBoardDir } from '../board-feed.mjs';
import { createApp } from '../server.mjs';

const runs = mkdtempSync(join(tmpdir(), 'goat-dirdate-'));
const scores = (date) => ({
  date,
  summary: { overall: { n_graded: 2, n_win: 1, n_loss: 1, n_push: 0, profit_units: 0 } },
  by_confidence_band: [{ band: '60-70%', claimed: 0.65, n_win: 1, n_loss: 1 }],
  picks: [{
    eventId: `ev-${date}`, home: 'Alpha', away: 'Beta', market: '1x2',
    outcome: 'home', specifier: '', odds: 1.8, result: '2-0', grade: 'W',
    confidence: 65,
  }],
});
const day = (date, doc = scores(date)) => {
  mkdirSync(join(runs, date), { recursive: true });
  writeFileSync(join(runs, date, 'scores.json'), JSON.stringify(doc));
};
// Valid leap controls plus one ordinary day, sorted exact.
day('2000-02-29');
day('2028-02-29');
day('2028-03-01');
// Impossible directories that sort after every valid day here, so
// shape-only loading would name one of them latest.
for (const bad of ['2028-02-30', '2029-02-29', '2028-04-31',
  '2028-13-01', '2100-02-29']) day(bad);
// Board feed fixtures: newest valid day carries codes, the
// impossible later directory also carries codes and must be skipped.
writeFileSync(join(runs, '2028-03-01', 'codes.json'), '{}');
mkdirSync(join(runs, '2028-03-32'), { recursive: true });
writeFileSync(join(runs, '2028-03-32', 'codes.json'), '{}');

test('public record excludes impossible directories with census', () => {
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.scoredDays, 3);
  assert.equal(r.latestScoredDate, '2028-03-01');
  assert.equal(r.invalidDateDirectories, 6);
  assert.deepEqual(r.days.map((d) => d.date),
    ['2028-03-01', '2028-02-29', '2000-02-29']);
  assert.equal(r.latestDay.date, '2028-03-01');
  assert.equal(JSON.stringify(r).includes('2028-02-30'), false);
});

test('challenge settlement excludes impossible directories', () => {
  const r = loadScoredRecords({ runsDir: runs });
  assert.equal(r.scoredDays, 3);
  assert.equal(r.latestScoredDate, '2028-03-01');
  assert.equal(r.invalidDateDirectories, 6);
  assert.deepEqual(r.records.map((x) => x.date).sort(),
    ['2000-02-29', '2028-02-29', '2028-03-01']);
});

test('board feed skips impossible directory to newest valid day', () => {
  assert.equal(findBoardDir({}, runs), join(runs, '2028-03-01'));
});

const badOnly = mkdtempSync(join(tmpdir(), 'goat-dirdate-bad-'));
mkdirSync(join(badOnly, '2026-02-30'));
writeFileSync(join(badOnly, '2026-02-30', 'scores.json'),
  JSON.stringify(scores('2026-02-30')));

let server, base;
before(async () => {
  server = createApp({ env: {}, runsDir: badOnly });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('record route assessment is not publishable on impossible day', async () => {
  const res = await fetch(`${base}/api/record`);
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.scoredDays, 0);
  assert.equal(body.latestScoredDate, null);
  assert.equal(body.invalidDateDirectories, 1);
  assert.equal(body.feedAssessment.publishable, false);
  assert.equal(body.feedAssessment.freshness, 'unavailable');
  const page = await (await fetch(`${base}/record`)).text();
  assert.equal(page.includes('2026-02-30'), false);
});
