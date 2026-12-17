// CP-13, 18 Dec 2026: plain words slip editing on supplied legs.
// Localhost proof only, strict counts unchanged. An edited leg that
// needs a new price says so; no odds are invented and no code minted.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { editSlip, EDIT_INSTRUCTIONS } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const leg = (game, market, selection, odds) => ({ game, market, selection, odds });
const SLIP = [
  leg('Arsenal v Chelsea', '1x2', 'Home', 2.1),
  leg('Liverpool v Everton', '1x2', 'Away', 3.4),
  leg('Inter v Roma', 'Over/Under', 'Over 2.5', 1.8),
  leg('Real Madrid v Sevilla', '1x2', 'Draw', 3.1),
];

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const post = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('remove the risky games: legs at 2.00 or above go, changes listed', () => {
  const r = editSlip({ code: 'TEST01', legs: SLIP, instruction: 'remove the risky games' });
  assert.equal(r.ok, true);
  assert.equal(r.code, null);
  assert.equal(r.sourceCode, 'TEST01');
  assert.deepEqual(r.legs.map((l) => l.game), ['Inter v Roma']);
  assert.equal(r.legCount, 1);
  assert.equal(r.totalOdds, 1.8);
  assert.equal(r.removed.length, 3);
  assert.ok(r.removed.every((x) => x.reason === 'risky_odds'));
  assert.match(r.changes.join('\n'), /Removed Arsenal v Chelsea/);
  assert.match(r.label, /not verified/i);
  assert.match(r.label, /no booking code is minted/i);
});

test('risky threshold can be named in plain words', () => {
  const r = editSlip({ legs: SLIP, instruction: 'remove games above 3.2 odds' });
  assert.equal(r.ok, true);
  assert.deepEqual(r.legs.map((l) => l.game),
    ['Arsenal v Chelsea', 'Inter v Roma', 'Real Madrid v Sevilla']);
  const bad = editSlip({ legs: SLIP, instruction: 'remove games above 0.5 odds' });
  assert.equal(bad.ok, false);
  assert.equal(bad.reason, 'threshold_invalid');
});

test('switch wins to double chance: selection changes, price is not invented', () => {
  const r = editSlip({ legs: SLIP, instruction: 'switch wins to double chance' });
  assert.equal(r.ok, true);
  const byGame = Object.fromEntries(r.legs.map((l) => [l.game, l]));
  assert.equal(byGame['Arsenal v Chelsea'].market, 'Double Chance');
  assert.equal(byGame['Arsenal v Chelsea'].selection, 'Home or Draw (1X)');
  assert.equal(byGame['Liverpool v Everton'].selection, 'Draw or Away (X2)');
  // A double chance leg does not carry the win price. It needs a
  // fresh price from the bookmaker, so odds is null, never copied.
  assert.equal(byGame['Arsenal v Chelsea'].odds, null);
  assert.equal(byGame['Arsenal v Chelsea'].needsReprice, true);
  assert.equal(r.needsRepriceCount, 2);
  assert.equal(r.totalOdds, null);
  // Draw and goals legs are not wins, so they stay untouched.
  assert.equal(byGame['Real Madrid v Sevilla'].selection, 'Draw');
  assert.equal(byGame['Real Madrid v Sevilla'].odds, 3.1);
  assert.equal(byGame['Inter v Roma'].odds, 1.8);
  assert.match(r.changes.join('\n'), /Arsenal v Chelsea.*Home.*Home or Draw/);
  assert.match(r.lines.join('\n'), /needs a fresh price/);
});

test('team win selections switch by team name, 1 and 2 switch by side', () => {
  const r = editSlip({ legs: [
    leg('Arsenal v Chelsea', 'Match Winner', 'Arsenal win', 2.1),
    leg('Inter v Roma', 'Full Time Result', '2', 2.9),
  ], instruction: 'change wins to double chance' });
  assert.equal(r.ok, true);
  assert.equal(r.legs[0].selection, 'Arsenal or draw');
  assert.equal(r.legs[1].selection, 'Draw or Away (X2)');
});

test('instructions chain with and, applied in order', () => {
  const r = editSlip({ legs: SLIP,
    instruction: 'remove the risky games and switch wins to double chance' });
  assert.equal(r.ok, true);
  assert.deepEqual(r.legs.map((l) => l.game), ['Inter v Roma']);
  assert.equal(r.operations.length, 2);
});

test('remove leg N and keep only the first N legs', () => {
  const removed = editSlip({ legs: SLIP, instruction: 'remove leg 2' });
  assert.equal(removed.ok, true);
  assert.deepEqual(removed.legs.map((l) => l.game),
    ['Arsenal v Chelsea', 'Inter v Roma', 'Real Madrid v Sevilla']);
  assert.equal(removed.removed[0].reason, 'removed_by_number');
  const kept = editSlip({ legs: SLIP, instruction: 'keep only the first 2 legs' });
  assert.equal(kept.ok, true);
  assert.equal(kept.legCount, 2);
  assert.equal(editSlip({ legs: SLIP, instruction: 'remove leg 9' }).reason,
    'leg_number_invalid');
  assert.equal(editSlip({ legs: SLIP, instruction: 'keep only the first 0 legs' }).reason,
    'keep_count_invalid');
});

test('unknown words refuse the whole edit, nothing half applied', () => {
  const r = editSlip({ legs: SLIP,
    instruction: 'remove the risky games and make it a banker' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'instruction_not_understood');
  assert.deepEqual(r.supported, EDIT_INSTRUCTIONS);
  assert.equal(editSlip({ legs: SLIP, instruction: '' }).reason, 'instruction_required');
  assert.equal(editSlip({ legs: SLIP, instruction: 'x'.repeat(201) }).reason,
    'instruction_too_long');
  assert.equal(editSlip({ legs: SLIP, instruction: 42 }).reason, 'instruction_required');
});

test('an edit that leaves no legs refuses instead of shipping empty', () => {
  const r = editSlip({ legs: [SLIP[0]], instruction: 'remove the risky games' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'no_legs_left');
  assert.equal(r.removed.length, 1);
});

test('a switch with no win legs says so, slip unchanged', () => {
  const r = editSlip({ legs: [SLIP[2]], instruction: 'switch wins to double chance' });
  assert.equal(r.ok, true);
  assert.equal(r.needsRepriceCount, 0);
  assert.equal(r.totalOdds, 1.8);
  assert.match(r.changes.join('\n'), /No win legs to switch/);
});

test('unknown fields refuse, account data cannot ride in', () => {
  assert.equal(editSlip({ legs: SLIP, instruction: 'remove leg 1', userId: 'x' }).reason,
    'unknown_slip_fields');
  assert.equal(editSlip({ legs: [{ ...SLIP[0], userId: 'x' }],
    instruction: 'remove leg 1' }).reason, 'unknown_leg_fields');
});

test('route: edit over HTTP, unknown fields refused, guest bucket', async () => {
  const r = await post('/api/slip/edit',
    { legs: SLIP, instruction: 'switch wins to double chance' });
  assert.equal(r.status, 200);
  assert.equal(r.body.needsRepriceCount, 2);
  const extra = await post('/api/slip/edit',
    { legs: SLIP, instruction: 'remove leg 1', userId: 'x' });
  assert.equal(extra.status, 422);
  assert.equal(extra.body.error, 'unknown_fields');
  const refused = await post('/api/slip/edit',
    { legs: SLIP, instruction: 'make it safe' });
  assert.equal(refused.status, 422);
  assert.equal(refused.body.reason, 'instruction_not_understood');
  assert.equal(policyFor('POST', '/api/slip/edit').name, 'guest');
});

test('home page carries the edit card, no banned dash', async () => {
  const page = await (await fetch(base + '/')).text();
  assert.match(page, /Edit a slip in plain words/);
  assert.match(page, /\/api\/slip\/edit/);
  assert.ok(!page.includes('\u2014'));
  assert.ok(!page.includes('\u2013'));
});
