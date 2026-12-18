// CP-07 and CP-20 fail closed: the public record must never print
// impossible numbers from inconsistent scored data. A bad day is
// left out and counted, a bad band is dropped, missing profit reads
// as not recorded, and 30 scored days alone never claims a fitted
// calibration. Localhost proof only, strict counts unchanged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadPublicRecord, recordPage } from '../public-record.mjs';

const makeRuns = (days) => {
  const runs = mkdtempSync(join(tmpdir(), 'goat-record-failclosed-'));
  for (const [date, doc] of days) {
    mkdirSync(join(runs, date));
    writeFileSync(join(runs, date, 'scores.json'), JSON.stringify(doc));
  }
  return runs;
};
const good = (date, overall = {}, extra = {}) => [date, {
  date,
  summary: { overall: { n_graded: 2, n_win: 1, n_loss: 1, n_push: 0, profit_units: 0.5, ...overall } },
  by_confidence_band: [{ band: '60-70%', claimed: 0.65, n_win: 1, n_loss: 1 }],
  picks: [],
  ...extra,
}];

test('inconsistent scored days are left out and counted, never padded in', () => {
  const runs = makeRuns([
    good('2026-12-10'),
    good('2026-02-30'), // not a real calendar day
    ['2026-12-11', { date: '2026-12-09', summary: { overall: { n_graded: 2, n_win: 2, n_loss: 0, n_push: 0, profit_units: 9 } }, picks: [] }],
    good('2026-12-12', { n_graded: 2, n_win: 2, n_loss: 2, n_push: 0 }), // parts exceed graded
    good('2026-12-13', { n_win: -1 }),
    good('2026-12-14', { n_win: 1.5 }),
    good('2026-12-15', { n_win: '1' }),
  ]);
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.scoredDays, 1);
  assert.equal(r.rejectedDays, 6);
  assert.equal(r.wins, 1);
  assert.equal(r.losses, 1);
  assert.equal(r.profitUnits, 0.5);
  assert.equal(r.latestScoredDate, '2026-12-10');
  assert.match(recordPage(r), /6 scored days were left out/);
});

test('impossible or conflicting calibration bands are dropped', () => {
  const runs = makeRuns([
    good('2026-12-10', {}, { by_confidence_band: [
      { band: '60-70%', claimed: 0.65, n_win: 1, n_loss: 1 },
      { band: '70-80%', claimed: 5, n_win: 9, n_loss: 0 },
      { band: '80-90%', claimed: 0.55, n_win: 9, n_loss: 0 },
      { band: 'unknown', claimed: 0.5, n_win: 9, n_loss: 0 },
      { band: '50-60%', claimed: 0.55, n_win: -2, n_loss: 0 },
    ] }),
    good('2026-12-11', { n_graded: 6, n_win: 4, n_loss: 2 }, { by_confidence_band: [
      { band: '60-70%', claimed: 0.62, n_win: 4, n_loss: 0 },
    ] }),
  ]);
  const r = loadPublicRecord({ runsDir: runs });
  assert.deepEqual(r.bands, []);
  assert.equal(r.claimedConfidencePct, null);
});

test('missing profit and no decisive picks read as not recorded, not null', () => {
  const runs = makeRuns([
    good('2026-12-10', { n_graded: 2, n_win: 0, n_loss: 0, n_push: 2, profit_units: undefined },
      { by_confidence_band: [] }),
  ]);
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.scoredDays, 1);
  assert.equal(r.hitRatePct, null);
  assert.equal(r.profitUnits, null);
  assert.equal(r.roiPct, null);
  const html = recordPage(r);
  assert.ok(!html.includes('null'), 'page never prints null');
  assert.match(html, /not recorded/);
});

test('30 scored days is ready for fitting, never a fitted claim by itself', () => {
  const days = [];
  for (let d = 1; d <= 30; d += 1) {
    days.push(good(`2026-11-${String(d).padStart(2, '0')}`));
  }
  const r = loadPublicRecord({ runsDir: makeRuns(days) });
  assert.equal(r.scoredDays, 30);
  assert.equal(r.calibrationReady, true);
  assert.equal(r.status, 'interim');
  assert.match(r.claim, /No proven edge yet/);
});

test('pick odds at or below 1 are not recorded odds', () => {
  const runs = makeRuns([
    good('2026-12-10', {}, { picks: [
      { home: 'Alpha', away: 'Beta', market: '1x2', outcome: 'home', odds: 0.5, result: '2-0', grade: 'W', picked: true },
    ] }),
  ]);
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.latestDay.picks[0].odds, null);
});
