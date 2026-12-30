// Promise 24 wall health and Promise 25 research coverage labels.
// Localhost proof only, stays BUILT until deploy and phone check.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createProduct } from '../product.mjs';
import { boardForTier, explainPick, loadBoard, researchCoverage } from '../board-feed.mjs';

const NOW = Date.parse('2026-12-19T12:00:00Z');
const productWith = (canaryRecords) => createProduct({
  db: { data: { entitlements: [], canaryRecords },
    save() {}, audit() {} },
  prices: {}, now: () => NOW, getBoard: () => ({ slips: [] }),
});

test('Promise 24: no canary means not checked yet, never healthy', () => {
  const wall = productWith([]).bookmakerWall();
  assert.ok(wall.directions.length > 0);
  assert.ok(wall.directions.every((d) => d.health !== 'healthy'));
  assert.ok(wall.directions.every((d) => d.healthLabel === 'not checked yet'));
  assert.equal(wall.counts.checked, 0);
  assert.equal(wall.counts.notCheckedYet, wall.directions.length);
  assert.equal(wall.counts.directions, wall.directions.length);
});

test('Promise 24: wall reads the last canary per direction only', () => {
  const wall = productWith([
    { direction: 'SportyBet->Bet9ja', status: 'failed', at: '2026-12-19T10:00:00Z' },
    { direction: 'SportyBet->Bet9ja', status: 'complete', at: '2026-12-19T11:00:00Z' },
    { direction: 'SportyBet->BetKing', status: 'partial', at: '2026-12-19T11:00:00Z' },
    { direction: 'SportyBet->MSport', status: 'complete', at: '2026-12-10T11:00:00Z' },
    { direction: 'SportyBet->Betano', status: 'complete', at: 'not-a-date' },
    { direction: 'SportyBet->1xBet', status: 'complete', at: '2026-12-20T11:00:00Z' },
  ]).bookmakerWall();
  const by = Object.fromEntries(wall.directions.map((d) => [d.direction, d]));
  assert.equal(by['SportyBet->Bet9ja'].health, 'healthy');
  assert.match(by['SportyBet->Bet9ja'].healthLabel, /healthy/);
  assert.equal(by['SportyBet->Bet9ja'].lastCanaryAt, '2026-12-19T11:00:00.000Z');
  assert.equal(by['SportyBet->BetKing'].health, 'degraded');
  assert.equal(by['SportyBet->MSport'].health, 'stale');
  assert.equal(by['SportyBet->Betano'].healthLabel, 'not checked yet');
  assert.equal(by['SportyBet->1xBet'].healthLabel, 'not checked yet');
  assert.equal(wall.counts.checked, 3);
  assert.equal(wall.counts.notCheckedYet, wall.directions.length - 3);
  assert.equal(wall.counts.healthy, 1);
});

test('Promise 25: coverage label names present fields and gaps', () => {
  const full = researchCoverage({ form: 'WWD', h2h: ['1-0'], injuries: 'none reported' });
  assert.deepEqual(full.gaps, []);
  assert.match(full.label, /form present/);
  assert.match(full.label, /head-to-head present/);
  assert.match(full.label, /injuries present/);
  const bare = researchCoverage({});
  assert.deepEqual(bare.gaps, ['form', 'h2h', 'injuries']);
  assert.match(bare.label, /form not publicly available/);
  assert.match(bare.label, /injuries not publicly available/);
  assert.match(bare.label, /never filled in/);
  const nested = researchCoverage({ research: { recent_form: 'WW', head_to_head: '2 meetings' } });
  assert.deepEqual(nested.gaps, ['injuries']);
  assert.equal(researchCoverage(null).gaps.length, 3);
  assert.deepEqual(researchCoverage({ form: '', h2h: [], injuries: {} }).gaps,
    ['form', 'h2h', 'injuries']);
});

test('Promise 25: explanation and board fixtures carry the label', () => {
  const e = explainPick({ confidencePct: 60, lbEv: 0.01, rationale: 'Story.',
    form: 'WWD', injuries: 'one doubt' });
  assert.equal(e.coverageLabel, e.coverage.label);
  assert.match(e.coverageLabel, /head-to-head not publicly available/);

  const dir = mkdtempSync(join(process.env.TMPDIR || '/tmp', 'goat-p25-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-19', codes: {}, slips: [] }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-19', verdicts: [
    { eventId: 'sr:match:9', home: 'A', away: 'B', verdict: 'SELECTION',
      market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05,
      rationale: 'Story.', form: 'WWD', head_to_head: 'last meeting 2-1' },
  ] }));
  const board = loadBoard({ dir });
  assert.match(board.fixtures[0].explanation.coverageLabel, /form present/);
  assert.match(board.fixtures[0].explanation.coverageLabel, /injuries not publicly available/);
  // Raw research text is not shipped, only presence.
  assert.ok(!JSON.stringify(board.fixtures[0]).includes('last meeting'));
  // Current main serves fixtures only through the boardForTier
  // allowlist; the coverage label must survive that fence.
  const served = boardForTier(board, 'odogwu');
  assert.match(served.fixtures[0].explanation.coverageLabel, /form present/);
  assert.match(served.fixtures[0].explanation.coverageLabel, /injuries not publicly available/);
  assert.ok(!JSON.stringify(served.fixtures[0]).includes('last meeting'));
});

test('Promise 25: pick card renders the coverage label escaped', () => {
  const app = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(app, /coverageLabel/);
  assert.match(app, /esc\(e\.coverageLabel\)/);
});

test('Promise 25: planted coverage label is refused by the fence', () => {
  // The served-board allowlist must accept only the exact generated
  // label shape, never arbitrary text riding in that field.
  const hostile = { status: 'published', fixtures: [{ eventId: 'sr:match:9', home: 'A', away: 'B',
    explanation: { coverageLabel: 'RAW RESEARCH SECRET last meeting blah' } }] };
  const served = boardForTier(hostile, 'odogwu');
  assert.equal(served.fixtures[0].explanation.coverageLabel, null);
  assert.ok(!JSON.stringify(served).includes('RAW RESEARCH SECRET'));
});
