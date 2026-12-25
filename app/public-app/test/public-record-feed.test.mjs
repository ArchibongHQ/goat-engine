// PROD-005: the daily public record feed must say when it is stale,
// when its counts do not add up, and when a claim is not publishable.
import test from 'node:test';
import assert from 'node:assert/strict';
import { assessPublicRecordFeed } from '../public-record-feed.mjs';

const base = {
  scoredDays: 17, targetDays: 30, latestScoredDate: '2026-12-22',
  wins: 70, losses: 30, decisivePicks: 100, hitRatePct: 70,
  claimedConfidencePct: 66, claimedConfidenceN: 100,
  bands: [{ band: '60-70', n: 100, wins: 70, losses: 30 }],
};

test('fresh interim record is honest, not publishable as proven', () => {
  const r = assessPublicRecordFeed(base, { today: '2026-12-23' });
  assert.equal(r.freshness, 'fresh');
  assert.deepEqual(r.errors, []);
  assert.equal(r.publishable, false);
  assert.ok(r.publishBlockers.some((b) => /30 scored days/.test(b)));
  assert.ok(r.publishBlockers.some((b) => /300/.test(b)));
  assert.match(r.label, /interim/i);
});

test('stale feed and broken counts are named, never smoothed', () => {
  const r = assessPublicRecordFeed(
    { ...base, latestScoredDate: '2026-12-10', wins: 71 },
    { today: '2026-12-23' });
  assert.equal(r.freshness, 'stale');
  assert.equal(r.ageDays, 13);
  assert.ok(r.errors.some((e) => /wins plus losses/.test(e)));
  assert.ok(r.errors.some((e) => /hit rate/.test(e)));
});

test('missing record says unavailable with nulls, no invented numbers', () => {
  const r = assessPublicRecordFeed(null, { today: '2026-12-23' });
  assert.equal(r.freshness, 'unavailable');
  assert.equal(r.publishable, false);
  assert.equal(r.ageDays, null);
  assert.match(r.label, /Not publicly available/);
});

test('publishable only at 30 days, 300 per band, 80 percent closing cover', () => {
  const ok = assessPublicRecordFeed({
    ...base, scoredDays: 30,
    bands: [{ band: '60-70', n: 300, wins: 210, losses: 90 }],
    wins: 210, losses: 90, decisivePicks: 300, hitRatePct: 70,
    claimedConfidenceN: 300, clvCoveragePct: 85,
  }, { today: '2026-12-23' });
  assert.equal(ok.publishable, true);
  const noClv = assessPublicRecordFeed({
    ...base, scoredDays: 30,
    bands: [{ band: '60-70', n: 300, wins: 210, losses: 90 }],
    wins: 210, losses: 90, decisivePicks: 300, hitRatePct: 70,
    claimedConfidenceN: 300,
  }, { today: '2026-12-23' });
  assert.equal(noClv.publishable, false);
  assert.ok(noClv.publishBlockers.some((b) => /closing/.test(b)));
});

// Lane789: shape plus Date.parse is not a calendar check. An
// overflow latest date rolled forward and read fresh, and freshness
// feeds publishable. Today sits after each rollover target, so only
// the calendar check can refuse. The bad date echoes nowhere.
const publishGrade = {
  ...base, scoredDays: 30,
  bands: [{ band: '60-70', n: 300, wins: 210, losses: 90 }],
  wins: 210, losses: 90, decisivePicks: 300, hitRatePct: 70,
  claimedConfidenceN: 300, clvCoveragePct: 85,
};

test('overflow latest date is unreadable, never fresh or publishable', () => {
  const shapes = [
    ['2026-02-30', '2026-03-03'],
    ['2027-02-29', '2027-03-02'],
    ['2026-04-31', '2026-05-02'],
    ['2026-13-01', '2027-01-02'],
    ['2026-01-32', '2026-02-02'],
    ['1900-02-29', '1900-03-02'],
    ['2100-02-29', '2100-03-02'],
  ];
  for (const [latest, today] of shapes) {
    const r = assessPublicRecordFeed(
      { ...publishGrade, latestScoredDate: latest }, { today });
    assert.equal(r.ageDays, null, latest);
    assert.equal(r.freshness, 'unavailable', latest);
    assert.equal(r.publishable, false, latest);
    assert.ok(r.errors.some((e) => /missing or unreadable/.test(e)), latest);
    assert.equal(JSON.stringify(r).includes(latest), false, latest);
  }
});

test('overflow today is unreadable, never fresh or publishable', () => {
  const r = assessPublicRecordFeed(
    { ...publishGrade, latestScoredDate: '2026-03-02' },
    { today: '2026-02-30' });
  assert.equal(r.ageDays, null);
  assert.equal(r.freshness, 'unavailable');
  assert.equal(r.publishable, false);
  assert.ok(r.errors.some((e) => /today date is missing or unreadable/.test(e)));
  assert.equal(JSON.stringify(r).includes('2026-02-30'), false);
});

test('leap and century leap latest dates keep exact age and freshness', () => {
  for (const [latest, today] of [['2028-02-29', '2028-03-01'],
    ['2000-02-29', '2000-03-01']]) {
    const r = assessPublicRecordFeed(
      { ...publishGrade, latestScoredDate: latest }, { today });
    assert.equal(r.ageDays, 1, latest);
    assert.equal(r.freshness, 'fresh', latest);
    assert.equal(r.publishable, true, latest);
    assert.deepEqual(r.errors, [], latest);
  }
});
