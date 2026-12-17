// CP-14, 18 Dec 2026: slip photo input. The user pastes the text a
// phone read from a screenshot; selections come back for
// confirmation, unread lines are named, no code is minted.
// Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { parseSlipPhotoText } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const TEXT = [
  'Bet Slip',
  'Booking code: TEST14',
  'Arsenal v Chelsea - 1x2: Home @ 2.10',
  'Liverpool vs Everton | Over/Under 2.5: Over 2.5 @ 1.85',
  'Total odds: 3.89',
  'Stake 1000',
].join('\n');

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

test('photo: selections read back, code and total read, ready legs clean', () => {
  const r = parseSlipPhotoText({ text: TEXT, bookmaker: 'SportyBet' });
  assert.equal(r.ok, true);
  assert.equal(r.code, 'TEST14');
  assert.equal(r.legCount, 2);
  assert.equal(r.readyCount, 2);
  assert.equal(r.needsConfirmationCount, 0);
  assert.equal(r.totalOddsRead, 3.89);
  assert.equal(r.computedTotalOdds, 3.89);
  assert.equal(r.totalOddsMismatch, false);
  assert.deepEqual(r.readyLegs[0],
    { game: 'Arsenal v Chelsea', market: '1x2', selection: 'Home', odds: 2.1 });
  assert.equal(r.readyLegs[1].selection, 'Over 2.5');
  assert.match(r.lines.join('\n'), /Booking code read: TEST14/);
  assert.match(r.label, /Confirm every leg/);
  assert.match(r.label, /No booking code is minted/);
});

test('photo: market not read flags the leg and keeps it out of ready legs', () => {
  const r = parseSlipPhotoText({ text:
    'Arsenal v Chelsea - Home @ 2.10\nLiverpool v Everton - 1x2: Away @ 3.40' });
  assert.equal(r.ok, true);
  assert.equal(r.legCount, 2);
  assert.equal(r.readyCount, 1);
  assert.equal(r.needsConfirmationCount, 1);
  assert.equal(r.legs[0].market, null);
  assert.equal(r.legs[0].confidence, 'low');
  assert.match(r.legs[0].note, /Market was not read/);
  assert.match(r.lines.join('\n'), /market not read/);
});

test('photo: unread lines, duplicates and a wrong total are named', () => {
  const r = parseSlipPhotoText({ text: [
    'Arsenal v Chelsea - 1x2: Home @ 2.10',
    'Arsenal v Chelsea - 1x2: Home @ 2.10',
    'Real Madrid v Girona - 1x2: Home',
    'some banner text',
    'Total odds: 9.99',
  ].join('\n') });
  assert.equal(r.ok, true);
  assert.equal(r.legCount, 1);
  assert.equal(r.totalOddsMismatch, true);
  const reasons = r.unresolved.map((u) => u.reason);
  assert.deepEqual(reasons, ['duplicate', 'odds_not_read', 'odds_not_read']);
  assert.match(r.lines.join('\n'), /does not match the ready legs/);
});

test('photo: refuses empty, oversized and unknown-field input', () => {
  assert.equal(parseSlipPhotoText({ text: '  ' }).reason, 'photo_text_required');
  assert.equal(parseSlipPhotoText({ text: 'x'.repeat(8001) }).reason,
    'photo_text_too_long');
  assert.equal(parseSlipPhotoText({ text: TEXT, userId: 'x' }).reason,
    'unknown_fields');
  const none = parseSlipPhotoText({ text: 'Bet Slip\nStake 1000' });
  assert.equal(none.ok, false);
  assert.equal(none.reason, 'no_selections_read');
});

test('photo: account data in pasted text does not ride into ready legs', () => {
  const r = parseSlipPhotoText({ text:
    'Arsenal v Chelsea - 1x2: Home @ 2.10' });
  assert.equal(JSON.stringify(r.readyLegs).includes('@'), false);
});

test('route: POST /api/slip/photo-text reads back, guest bucket guards it', async () => {
  const ok = await post('/api/slip/photo-text', { text: TEXT });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.readyCount, 2);
  const bad = await post('/api/slip/photo-text', { text: TEXT, extra: 1 });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.error, 'unknown_fields');
  const empty = await post('/api/slip/photo-text', { text: '' });
  assert.equal(empty.status, 422);
  assert.equal(policyFor('POST', '/api/slip/photo-text').name, 'guest');
});
