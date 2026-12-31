// CP-07 and CP-20, 18 Dec 2026: public scored record and confidence
// calibration from scored records only. Misses stay on the page, no
// proven edge is claimed before 30 scored days, and an empty record
// says so instead of inventing numbers. Localhost proof only,
// strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { loadPublicRecord, recordPage } from '../public-record.mjs';

const runs = mkdtempSync(join(tmpdir(), 'goat-record-'));
const day = (date, doc) => {
  mkdirSync(join(runs, date));
  writeFileSync(join(runs, date, 'scores.json'), JSON.stringify(doc));
};
day('2026-12-16', {
  date: '2026-12-16',
  summary: { overall: { n_graded: 4, n_win: 3, n_loss: 1, n_push: 0, profit_units: 1.5 } },
  by_confidence_band: [
    { band: '60-70%', claimed: 0.65, n_win: 2, n_loss: 1 },
    { band: '70-80%', claimed: 0.75, n_win: 1, n_loss: 0 },
  ],
  picks: [
    { home: 'Alpha', away: 'Beta', market: '1x2', outcome: 'home', odds: 1.8, result: '2-0', grade: 'W', picked: true },
    { home: 'Gamma', away: 'Delta', market: 'btts', outcome: 'yes', odds: 1.9, result: '1-0', grade: 'L', picked: true },
    { home: 'Hidden', away: 'Row', market: '1x2', outcome: 'away', odds: 2.1, result: '0-1', grade: 'W', picked: true, labelled: true },
    { home: 'No', away: 'Bet', market: null, outcome: null, odds: null, result: '0-0', grade: 'no_bet', picked: false },
  ],
});
day('2026-12-17', {
  date: '2026-12-17',
  summary: { overall: { n_graded: 2, n_win: 1, n_loss: 1, n_push: 0, profit_units: -0.2 } },
  by_confidence_band: [{ band: '60-70%', claimed: 0.65, n_win: 1, n_loss: 1 }],
  picks: [
    { home: '<script>x</script>', away: 'Zeta', market: '1x2', outcome: 'draw', odds: 3.0, result: '1-1', grade: 'W', picked: true },
  ],
});
// A broken day and an ungraded day must not break or pad the record.
mkdirSync(join(runs, '2026-12-15'));
writeFileSync(join(runs, '2026-12-15', 'scores.json'), '{broken');
day('2026-12-18', { date: '2026-12-18', summary: { overall: { n_graded: 0 } }, picks: [] });

let server, base;
before(async () => {
  server = createApp({ env: {}, runsDir: runs });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('record aggregates scored days, bands and flat stake result', () => {
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.status, 'interim');
  assert.equal(r.scoredDays, 2);
  assert.equal(r.targetDays, 30);
  assert.equal(r.latestScoredDate, '2026-12-17');
  assert.equal(r.decisivePicks, 6);
  assert.equal(r.wins, 4);
  assert.equal(r.losses, 2);
  assert.equal(r.hitRatePct, 66.7);
  assert.equal(r.profitUnits, 1.3);
  assert.equal(r.roiPct, 21.7);
  assert.match(r.claim, /No proven edge yet/);
  const band = r.bands.find((b) => b.band === '60-70%');
  assert.deepEqual(
    { n: band.n, wins: band.wins, losses: band.losses, claimedPct: band.claimedPct, hitRatePct: band.hitRatePct, gapPct: band.gapPct },
    { n: 5, wins: 3, losses: 2, claimedPct: 65, hitRatePct: 60, gapPct: -5 });
  assert.deepEqual(r.days.map((d) => d.date), ['2026-12-17', '2026-12-16']);
});

test('latest day picks show misses, hide labelled and no-bet rows', () => {
  const r = loadPublicRecord({ runsDir: runs });
  assert.equal(r.latestDay.date, '2026-12-17');
  assert.equal(r.latestDay.picks.length, 1);
  const empty = loadPublicRecord({ runsDir: join(runs, 'nope') });
  assert.equal(empty.status, 'empty');
  assert.equal(empty.hitRatePct, null);
  assert.deepEqual(empty.bands, []);
});

test('GET /api/record and /record serve the same record in public', async () => {
  const api = await (await fetch(base + '/api/record')).json();
  assert.equal(api.scoredDays, 2);
  assert.equal(api.hitRatePct, 66.7);
  const page = await fetch(base + '/record');
  assert.equal(page.status, 200);
  const html = await page.text();
  assert.match(html, /Public scored record/);
  assert.match(html, /No proven edge yet/);
  assert.match(html, /60-70%/);
  assert.match(html, /18\+ only/);
  assert.ok(!html.includes('<script>x</script>'), 'pick names are escaped');
  assert.ok(!html.includes('\u2014'), 'no em dash in page copy');
  const home = await (await fetch(base + '/')).text();
  assert.match(home, /href="\/record"/);
});

test('claimed confidence is per-pick mean on headline denominator, not band midpoint', () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-record-conf-'));
  mkdirSync(join(dir, '2026-12-17'));
  writeFileSync(join(dir, '2026-12-17', 'scores.json'), JSON.stringify({
    date: '2026-12-17',
    summary: { overall: { n_graded: 2, n_win: 2, n_loss: 0, n_push: 1, profit_units: 1 } },
    by_confidence_band: [{ band: '80-90%', claimed: 0.85, n_win: 2, n_loss: 0 }],
    picks: [
      { confidence: 60, in_slip: true, grade: { outcome: 'W' } },
      { confidence: 50, in_slip: true, grade: { outcome: 'W' } },
      { confidence: 10, in_slip: false, grade: { outcome: 'W' } },
      { confidence: 80, grade: { outcome: 'L' } },
      { confidence: 10, in_slip: true, grade: { outcome: 'P' } },
    ],
  }));
  const r = loadPublicRecord({ runsDir: dir });
  assert.equal(r.claimedConfidencePct, 55);
  assert.equal(r.claimedConfidenceN, 2);
});

test('record page carries the site icon so mobile browsers do not 404', () => {
  const html = recordPage({ scoredDays: 0, claim: 'c', emptyNote: 'e' });
  assert.match(html, /rel="icon" href="\/icon\.svg"/);
});
