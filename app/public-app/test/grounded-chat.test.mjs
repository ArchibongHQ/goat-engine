import test from 'node:test';
import assert from 'node:assert/strict';
import { groundedChatPrompt, boardForTier } from '../board-feed.mjs';

const board = {
  status: 'published', date: '2026-12-16', counts: { fixtures: 2, selections: 1, noBets: 1, bookedSlips: 1 },
  slips: [{ category: 'steady_5', name: 'Steady 5', code: 'ABC123', legs: 5, combinedOdds: 6.45, status: 'booked' }],
  fixtures: [
    { home: 'Arsenal', away: 'Chelsea', league: 'Premier League', decision: 'selection', pick: 'Over 2.5', odds: 1.9, confidencePct: 71, lbEv: 0.05, rationale: 'Both sides create chances.' },
    { home: 'Real Madrid', away: 'Getafe', league: 'La Liga', decision: 'no_bet', pick: null, odds: null, confidencePct: null, lbEv: null, rationale: 'Thin data, no clean market.' },
  ],
  feelingLucky: { status: 'published', available: true, code: 'SECRETFL', legs: [{ home: 'X', away: 'Y' }] },
};

test('grounded prompt cites selections and no-bets, forbids invention', () => {
  const p = groundedChatPrompt(board, 'Why Arsenal?');
  assert.match(p, /\[S1\] Arsenal vs Chelsea/);
  assert.match(p, /Over 2\.5/);
  assert.match(p, /\[N1\] Real Madrid vs Getafe/);
  assert.match(p, /Thin data/);
  assert.match(p, /never invent/i);
  assert.match(p, /not in today's board/i);
  assert.match(p, /cite/i);
  assert.doesNotMatch(p, /SECRETFL/);
});

test('boardForTier never serves Feeling Lucky code, WhatsApp only', () => {
  for (const tier of ['free-trial', 'odogwu']) {
    const b = boardForTier(board, tier);
    assert.equal(b.feelingLucky.status, 'whatsapp_only');
    assert.equal(b.feelingLucky.code, null);
    assert.doesNotMatch(JSON.stringify(b.feelingLucky), /SECRETFL/);
  }
  assert.equal(boardForTier(board, 'odogwu').slips[0].code, 'ABC123');
});
