// CP-23, 18 Dec 2026: bulk and tipster fan out. One supplied slip
// becomes a share card payload per listed bookmaker plus Telegram,
// WhatsApp and X text. No code is minted and Betway conversion stays refused, with no link offered.
// Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { tipsterFanOut, FANOUT_BOOKMAKERS } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const SLIP = { title: 'Saturday slip', bookmaker: 'SportyBet',
  code: 'TEST23', legs: [
    { game: 'Arsenal v Chelsea', market: '1x2', selection: 'Home', odds: 2.1 },
    { game: 'Liverpool v Everton', market: 'Over/Under', selection: 'Over 2.5', odds: 1.85 },
  ] };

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

test('fan out: pack covers every listed bookmaker, source code carried once', () => {
  const r = tipsterFanOut(SLIP);
  assert.equal(r.ok, true);
  assert.equal(r.entryCount, FANOUT_BOOKMAKERS.length);
  assert.deepEqual(r.entries.map((e) => e.bookmaker), [...FANOUT_BOOKMAKERS]);
  assert.equal(r.totalOdds, 3.89);
  assert.deepEqual(r.failures, []);
  const coded = r.entries.filter((e) => e.code);
  assert.equal(coded.length, 1);
  assert.equal(coded[0].bookmaker, 'SportyBet');
  assert.equal(coded[0].code, 'TEST23');
  assert.equal(coded[0].status, 'source-code-as-supplied');
  for (const e of r.entries) {
    assert.equal(e.codeMinted, false);
    assert.equal(e.shareCard.bookmaker, e.bookmaker);
    assert.equal(e.shareCard.legs.length, 2);
    assert.match(e.shareCardLines.join('\n'), /Total odds 3\.89/);
  }
  const betway = r.entries.find((e) => e.bookmaker === 'Betway');
  assert.equal(betway.role, 'refused');
  assert.equal(betway.code, null);
  assert.match(betway.note, /refused/);
  const bet9ja = r.entries.find((e) => e.bookmaker === 'Bet9ja');
  assert.equal(bet9ja.status, 'code-not-minted');
  assert.equal(bet9ja.shareCard.code, null);
  assert.match(r.label, /No booking code is minted/);
  assert.match(r.label, /Betway conversion is refused/);
});

test('fan out: Telegram, WhatsApp and X text ready to paste', () => {
  const r = tipsterFanOut(SLIP);
  assert.match(r.texts.telegram, /Saturday slip/);
  assert.match(r.texts.telegram, /SportyBet: code TEST23 \(as supplied, not verified\)/);
  assert.match(r.texts.telegram, /Bet9ja: code not minted yet/);
  assert.match(r.texts.telegram, /Betway: conversion refused/);
  assert.match(r.texts.telegram, /Picks can lose\. 18\+/);
  assert.ok(r.texts.whatsapp.startsWith('*Saturday slip*'));
  assert.ok(r.texts.x.length <= 280);
  assert.match(r.texts.x, /Total odds 3\.89/);
  assert.match(r.texts.x, /SportyBet code TEST23/);
});

test('fan out: X text stays in one post on a long slip, drops named', () => {
  const legs = Array.from({ length: 12 }, (_, i) => ({
    game: `Team Number ${i} v Other Side ${i}`, market: '1x2',
    selection: 'Home', odds: 1.5 }));
  const r = tipsterFanOut({ ...SLIP, legs });
  assert.equal(r.ok, true);
  assert.ok(r.texts.x.length <= 280, `x text ${r.texts.x.length} chars`);
  assert.match(r.texts.x, /\+\d+ more legs/);
  assert.match(r.texts.x, /Picks can lose/);
  // Telegram keeps every leg; only the X post is trimmed.
  assert.match(r.texts.telegram, /12\. Team Number 11/);
});

test('fan out: narrowed targets, duplicates in the list folded', () => {
  const r = tipsterFanOut({ ...SLIP, targets: ['bet9ja', 'Bet9ja', 'MSport'] });
  assert.equal(r.ok, true);
  assert.deepEqual(r.entries.map((e) => e.bookmaker), ['Bet9ja', 'MSport']);
  assert.equal(r.entries.every((e) => e.code === null), true);
});

test('fan out: unknown bookmaker refuses the whole pack, listed named', () => {
  const r = tipsterFanOut({ ...SLIP, targets: ['Bet9ja', 'NoSuchBook'] });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'unknown_bookmaker');
  assert.deepEqual(r.listed, [...FANOUT_BOOKMAKERS]);
});

test('fan out: refusals for bad input, nothing invented', () => {
  assert.equal(tipsterFanOut({ legs: [] }).reason, 'legs_required');
  assert.equal(tipsterFanOut({ ...SLIP, extra: 1 }).reason, 'unknown_fields');
  assert.equal(tipsterFanOut({ ...SLIP, targets: [] }).reason, 'targets_invalid');
  const dup = { ...SLIP, legs: [SLIP.legs[0], SLIP.legs[0]] };
  assert.equal(tipsterFanOut(dup).reason, 'duplicate_leg');
  // A code with no source bookmaker is carried nowhere.
  const orphan = tipsterFanOut({ code: 'TEST23', legs: SLIP.legs });
  assert.equal(orphan.ok, true);
  assert.equal(orphan.entries.every((e) => e.code === null), true);
  assert.doesNotMatch(orphan.texts.x, /TEST23/);
});

test('route: POST /api/slip/fan-out builds the pack, guest bucket guards it', async () => {
  const ok = await post('/api/slip/fan-out', SLIP);
  assert.equal(ok.status, 200);
  assert.equal(ok.body.entryCount, FANOUT_BOOKMAKERS.length);
  const bad = await post('/api/slip/fan-out', { ...SLIP, extra: 1 });
  assert.equal(bad.status, 422);
  const unknown = await post('/api/slip/fan-out',
    { ...SLIP, targets: ['NoSuchBook'] });
  assert.equal(unknown.status, 422);
  assert.equal(unknown.body.reason, 'unknown_bookmaker');
  assert.equal(policyFor('POST', '/api/slip/fan-out').name, 'guest');
  const home = await (await fetch(base + '/')).text();
  assert.match(home, /Tipster fan out pack/);
});
