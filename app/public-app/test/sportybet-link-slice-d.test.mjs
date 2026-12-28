// Lane 4672 slice D: SportyBet slip links on the dashboard feed.
// Every booked row carries the canonical SportyBet Nigeria load link
// beside its code, built or validated from booking_links.py's exact
// shape. A recorded link is never rendered on trust: a forged, off
// domain, javascript or different-code link is rebuilt to the
// canonical link for the validated code. Rows with no code, alias
// rows, empty rows and the Feeling Lucky placeholder carry no link.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  loadBoard, boardForTier, sportybetLoadUrl, validatedSportybetLink,
} from '../board-feed.mjs';

const canonical = (code) => `https://www.sportybet.com/ng/?shareCode=${code}`;

function boardDir(codesJson) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-link-slice-d-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify(codesJson));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: codesJson.date || '2026-12-28', verdicts: [],
  }));
  return dir;
}

test('canonical link is built for a valid booked code and labelled SportyBet', () => {
  assert.equal(sportybetLoadUrl('RETNXD'), canonical('RETNXD'));
  assert.equal(sportybetLoadUrl('AB_12-cd'), canonical('AB_12-cd'));
  const dir = boardDir({
    date: '2026-12-28',
    codes: { 'Steady 2': 'RETNXD' },
    slips: [{ category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', legs: 2, combined_odds: 2.4 }],
  });
  const board = loadBoard({ dir });
  const row = board.slips.find((s) => s.category === 'steady_2');
  assert.equal(row.code, 'RETNXD');
  assert.equal(row.bookmaker, 'SportyBet');
  assert.equal(row.loadUrl, canonical('RETNXD'));
  assert.equal(row.linkStatus, 'canonical');
});

test('recorded canonical link is kept and anything else is rebuilt, named never rendered', () => {
  const code = 'RETNXD';
  assert.equal(sportybetLoadUrl(code, canonical(code)), canonical(code));
  const hostile = [
    `http://www.sportybet.com/ng/?shareCode=${code}`,
    `https://www.sportybet.com.evil.example/ng/?shareCode=${code}`,
    `https://evil.example/ng/?shareCode=${code}`,
    `https://www.sportybet.com/ng/?shareCode=OTHER1`,
    `https://www.sportybet.com/ng/?shareCode=${code}&next=https://evil.example`,
    `https://www.sportybet.com/ng/?shareCode=${code}#frag`,
    `https://user:pass@www.sportybet.com/ng/?shareCode=${code}`,
    `https://www.sportybet.com:8443/ng/?shareCode=${code}`,
    `javascript:alert(1)`,
    `data:text/html,<a href="https://www.sportybet.com/ng/?shareCode=${code}">x</a>`,
    `//www.sportybet.com/ng/?shareCode=${code}`,
  ];
  for (const recorded of hostile) {
    assert.equal(sportybetLoadUrl(code, recorded), canonical(code), recorded);
    const checked = validatedSportybetLink(code, recorded);
    assert.equal(checked.loadUrl, canonical(code), recorded);
    assert.equal(checked.linkStatus, 'rebuilt_mismatch', recorded);
    assert.notEqual(checked.loadUrl, recorded);
  }
  // A recorded link that is present and canonical reports canonical.
  assert.equal(validatedSportybetLink(code, canonical(code)).linkStatus, 'canonical');
});

test('hostile recorded link on the board is rebuilt, code untouched, mismatch named', () => {
  const dir = boardDir({
    date: '2026-12-28',
    codes: { 'Steady 2': 'RETNXD' },
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', legs: 2,
        loadUrl: 'javascript:alert(1)' },
      { category: 'steady_5', display_name: 'Steady 5', code: 'FIVE55', legs: 5,
        loadUrl: 'https://www.sportybet.com/ng/?shareCode=OTHER1' },
      { category: 'bold_10', display_name: 'Bold 10', code: 'BOLD10', legs: 10,
        load_url: 'https://evil.example/steal?shareCode=BOLD10' },
    ],
  });
  const board = loadBoard({ dir });
  const byCat = Object.fromEntries(board.slips.map((s) => [s.category, s]));
  assert.equal(byCat.steady_2.loadUrl, canonical('RETNXD'));
  assert.equal(byCat.steady_2.linkStatus, 'rebuilt_mismatch');
  assert.equal(byCat.steady_5.code, 'FIVE55');
  assert.equal(byCat.steady_5.loadUrl, canonical('FIVE55'));
  assert.equal(byCat.steady_5.linkStatus, 'rebuilt_mismatch');
  assert.equal(byCat.bold_10.loadUrl, canonical('BOLD10'));
  assert.equal(byCat.bold_10.linkStatus, 'rebuilt_mismatch');
  const text = JSON.stringify(board.slips);
  for (const bad of ['javascript:', 'evil.example', 'OTHER1']) {
    assert.ok(!text.includes(bad), bad);
  }
  for (const row of board.slips) {
    if (row.code) assert.equal(row.loadUrl, canonical(row.code));
    else assert.equal(row.loadUrl, null);
  }
});

test('invalid code shape is refused with a named reason and no link', () => {
  for (const missing of [null, undefined, '']) {
    const absent = validatedSportybetLink(missing, canonical('ABCD'));
    assert.equal(absent.code, null);
    assert.equal(absent.loadUrl, null);
    assert.equal(absent.linkStatus, 'no_code');
  }
  for (const bad of ['abc', 'has space', 'bad?x=1', 'bad/slash', 'x'.repeat(33),
    'shareCode=ABC', '<script>', 12345]) {
    const checked = validatedSportybetLink(bad, canonical('ABCD'));
    assert.equal(checked.code, null, String(bad));
    assert.equal(checked.loadUrl, null, String(bad));
    assert.equal(checked.linkStatus, 'code_refused', String(bad));
    assert.equal(sportybetLoadUrl(bad), null, String(bad));
  }
  const dir = boardDir({
    date: '2026-12-28',
    codes: {},
    slips: [
      { category: 'steady_2', display_name: 'Steady 2', code: 'bad code', legs: 2,
        loadUrl: canonical('ABCD') },
      { category: 'steady_5', display_name: 'Steady 5', code: '', legs: 0,
        loadUrl: canonical('ABCD') },
    ],
  });
  const board = loadBoard({ dir });
  const byCat = Object.fromEntries(board.slips.map((s) => [s.category, s]));
  for (const key of ['steady_2', 'steady_5']) {
    const row = byCat[key];
    assert.equal(row.code, null, key);
    assert.equal(row.bookmaker, null, key);
    assert.equal(row.loadUrl, null, key);
    assert.equal(row.status, 'empty', key);
    assert.equal(row.linkStatus, key === 'steady_2' ? 'code_refused' : 'no_code');
    assert.match(row.shortfall, /^empty: /);
  }
  assert.match(byCat.steady_2.shortfall,
    /booking code failed the SportyBet shape check/);
});

test('codeless, empty and Feeling Lucky rows never carry a link', () => {
  const dir = boardDir({
    date: '2026-12-28',
    codes: { 'Corners 10': '' },
    slips: [
      { category: 'corners_10', display_name: 'Corners 10', code: '', legs: 0,
        loadUrl: canonical('NOPE01') },
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', legs: 2 },
    ],
  });
  const board = loadBoard({ dir });
  const corners = board.slips.find((s) => s.category === 'corners_10');
  assert.equal(corners.code, null);
  assert.equal(corners.loadUrl, null);
  assert.equal(corners.linkStatus, 'no_code');
  assert.equal(board.feelingLucky.loadUrl, null);
  assert.equal(board.feelingLucky.code, null);
  const paid = boardForTier(board, 'jjc');
  for (const row of paid.slips) {
    assert.equal(row.loadUrl, row.code ? canonical(row.code) : null);
  }
});

test('free trial reveal carries its link only inside the reveal, paid report carries links', () => {
  const dir = boardDir({
    date: '2026-12-28',
    codes: { '3 odds': 'TRIAL3', 'Steady 2': 'RETNXD' },
    slips: [
      { category: 'three_odds', display_name: '3 odds', code: 'TRIAL3', legs: 3, combined_odds: 3.1 },
      { category: 'steady_2', display_name: 'Steady 2', code: 'RETNXD', legs: 2, combined_odds: 2.4 },
    ],
  });
  const board = loadBoard({ dir });
  assert.equal(board.freeTrialSlip.loadUrl, canonical('TRIAL3'));
  const unrevealed = boardForTier(board, 'free-trial');
  assert.ok(!JSON.stringify(unrevealed).includes('TRIAL3'));
  assert.ok(!JSON.stringify(unrevealed).includes('shareCode'));
  const revealed = boardForTier(board, 'free-trial', {
    freeTrialSlip: board.freeTrialSlip, freeTrialRevealState: 'revealed',
  });
  assert.equal(revealed.slips[0].code, 'TRIAL3');
  assert.equal(revealed.slips[0].loadUrl, canonical('TRIAL3'));
  assert.equal(revealed.dailyReport.categories[0].loadUrl, canonical('TRIAL3'));
  assert.ok(!JSON.stringify(revealed.dailyReport.categories.slice(1)).includes('shareCode'));
  const paid = boardForTier(board, 'jjc');
  const reportSteady = paid.dailyReport.categories.find((c) => c.category === 'steady_2');
  assert.equal(reportSteady.loadUrl, canonical('RETNXD'));
});
