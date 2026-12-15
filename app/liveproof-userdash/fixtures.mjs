// Synthetic fixtures only. No real user, win, or bookable code lives here.
// Slip code values are fixture sentinels used to prove tier fencing and
// leak checks. They must never be shown as real codes or copied into a
// report. The Feeling Lucky sentinel is held to the same rule, harder:
// screen models never carry it at all (see contracts.mjs).
export const FIXTURE_LABEL = 'synthetic-fixture-not-live-data';

const slip = (name, sentinel, totalOdds, legs) => ({ name, code: sentinel, totalOdds, legs });

// Board bundle in the bundle-bridge schema shape (schemaVersion 1).
// Slip names are the contract keys that map to dashboard report ids.
export function boardBundleFixture() {
  return {
    schemaVersion: 1,
    generatedAt: '2026-12-16T05:30:00.000Z',
    validForDate: '2026-12-16',
    fixtures: [
      { id: 'fx-fixture-1', home: 'Fixture Home A', away: 'Fixture Away A', league: 'Fixture League', kickoff: '2026-12-16T18:00:00.000Z' },
      { id: 'fx-fixture-2', home: 'Fixture Home B', away: 'Fixture Away B', league: 'Fixture League', kickoff: '2026-12-16T20:00:00.000Z' },
    ],
    selections: [
      { fixtureId: 'fx-fixture-1', market: 'Match result', pick: 'Fixture pick one', odds: 1.8, confidence: 0.62, rationale: 'Fixture rationale. Not a real analysis.', labels: ['fixture'] },
      { fixtureId: 'fx-fixture-2', market: 'Total goals', pick: 'Fixture pick two', odds: 1.7, confidence: 0.58, rationale: 'Fixture rationale. Not a real analysis.', labels: ['fixture'] },
    ],
    slips: [
      slip('odds-2', 'FIXTURE-SENTINEL-ODDS2', 2.1, [{ fixtureId: 'fx-fixture-1', pick: 'Fixture pick one' }]),
      slip('odds-3', 'FIXTURE-SENTINEL-ODDS3', 3.06, [{ fixtureId: 'fx-fixture-1', pick: 'Fixture pick one' }, { fixtureId: 'fx-fixture-2', pick: 'Fixture pick two' }]),
      slip('odds-5', 'FIXTURE-SENTINEL-ODDS5', 5.2, [{ fixtureId: 'fx-fixture-2', pick: 'Fixture pick two' }]),
      slip('goal-rush', 'FIXTURE-SENTINEL-GOALRUSH', 4.4, [{ fixtureId: 'fx-fixture-2', pick: 'Fixture pick two' }]),
      slip('specialist', 'FIXTURE-SENTINEL-SPECIALIST', 3.3, [{ fixtureId: 'fx-fixture-1', pick: 'Fixture pick one' }]),
      slip('corners', 'FIXTURE-SENTINEL-CORNERS', 2.9, [{ fixtureId: 'fx-fixture-1', pick: 'Fixture corners pick' }]),
      slip('feeling-lucky', 'FIXTURE-SENTINEL-FEELING-LUCKY', 9.9, [{ fixtureId: 'fx-fixture-2', pick: 'Fixture pick two' }]),
    ],
    reports: [
      { title: 'daily-board', body: 'Fixture daily board body.' },
      { title: 'all-fixtures', body: 'Fixture all fixtures body.' },
      { title: 'early-report', body: 'Fixture early report body.' },
    ],
    scorecard: { settled: 0, hits: 0 },
  };
}

// Account snapshot: the shape the live account service must supply.
// One factory per tier so fencing tests share everything but the tier.
export function accountSnapshotFixture(tierId, overrides = {}) {
  return {
    label: FIXTURE_LABEL,
    accountId: 'acct-fixture-1',
    displayName: 'Fixture Account',
    email: 'fixture@example.invalid',
    emailConfirmed: true,
    tierId,
    planExpiresAt: '2026-12-23T05:30:00.000Z',
    telegram: { linked: false, handle: null },
    usageToday: { queries: 2, conversions: 0 },
    researchBalance: { units: 0, resetAt: '2026-12-16T23:00:00.000Z' },
    settings: {
      country: 'NG', defaultBookmaker: 'SportyBet', language: 'en',
      notifications: { boardAlerts: true, feelingLuckyAlerts: true, emailDigest: false },
      thinkingDepth: 'standard', mode: 'story-first',
    },
    responsible: {
      pausedUntil: null, selfExcludedUntil: null,
      limits: { dailyNaira: null, weeklyNaira: null, monthlyNaira: null },
      pendingLimitRaise: null,
    },
    history: [
      { id: 'hist-fixture-1', kind: 'query', at: '2026-12-16T06:00:00.000Z', summary: 'Fixture query entry.' },
      { id: 'hist-fixture-2', kind: 'conversion', at: '2026-12-16T06:05:00.000Z', summary: 'Fixture conversion entry.' },
      { id: 'hist-fixture-3', kind: 'import', at: '2026-12-16T06:10:00.000Z', summary: 'Fixture import entry.' },
    ],
    checkout: null,
    feelingLuckyClaimedOn: null,
    ...overrides,
  };
}
