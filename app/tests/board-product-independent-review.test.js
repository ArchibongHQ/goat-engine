import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  boardFromCodes, tierReadModel, createConversionAudit, telegramParity, rewardsView,
} from '../board-product/src/index.js';
import { createChallengeStore } from '../backend/challenge/index.js';
import { LoyaltyLedger } from '../backend/loyalty/src/loyalty.js';
import { findBookingCodes, scanApp } from '../scripts/scan-fixture-codes.mjs';

const fixture = JSON.parse(readFileSync(new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8'));
const board = boardFromCodes(fixture, {
  selections: [{
    fixtureId: 'f1', home: 'A', away: 'B', market: 'Over 1.5', pick: 'Over 1.5',
    odds: 1.4, confidence: 0.8, rationale: 'Both sides score often.', labels: [],
    code: 'TEST40', slip: { code: 'TEST01' }, feelingLucky: { code: 'TEST40' },
  }],
  feelingLucky: { code: 'TEST40', label: 'Feeling Lucky synthetic.' },
});
const NOW = '2026-12-16T08:00:00Z';

// Test-change-reason: Peter's correction of 20 Dec 2026 makes the 3 odds slip code, shown one time only, the only Free Trial value, so Free Trial gets no pick and no code before the account reveal.
test('review: tier fence strips slip fields nested in selections', () => {
  const free = tierReadModel(board, 'free-trial', { now: NOW });
  assert.equal(free.pick, null);
  assert.deepEqual(free.slips, []);
  assert.ok(!JSON.stringify(free).includes('TEST40'));
  assert.ok(!JSON.stringify(free).includes('TEST01'));
  const revealed = tierReadModel(board, 'free-trial', { now: NOW,
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code: 'TEST03', legs: 3 },
    freeTrialRevealState: 'revealed' });
  assert.deepEqual(revealed.slips.map((x) => x.code), ['TEST03']);
  assert.ok(!JSON.stringify(revealed).includes('TEST40'));
  assert.ok(!JSON.stringify(revealed).includes('TEST01'));
  const jjc = tierReadModel(board, 'jjc', { now: NOW });
  assert.ok(!('code' in jjc.selections[0]) && !('slip' in jjc.selections[0]));
  assert.ok(!('feelingLucky' in jjc.selections[0]));
});

test('review: tier views never share mutable objects with the board', () => {
  const ob = tierReadModel(board, 'obong-owo', { now: NOW });
  // Feeling Lucky is WhatsApp only: code, link and legs strip on
  // the board and on every tier view, whatever arrived.
  assert.equal(ob.feelingLucky.code, null);
  assert.equal(ob.feelingLucky.loadUrl, null);
  assert.equal(ob.feelingLucky.legs, 0);
  assert.equal(ob.feelingLucky.status, 'whatsapp_only');
  ob.specialist.categories[0].code = 'MUTATED';
  ob.feelingLucky.code = 'MUTATED';
  const specialist = board.categories.find((c) => c.name === 'Goal Rush');
  assert.equal(specialist.code, null);
  assert.equal(board.feelingLucky.code, null);
  assert.equal(board.feelingLucky.loadUrl, null);
  assert.equal(board.feelingLucky.legs, 0);
  assert.equal(board.feelingLucky.status, 'whatsapp_only');
});

test('review: challenge padded user id cannot take a second entry', () => {
  const store = createChallengeStore({ now: () => new Date(NOW) });
  const leg = { eventId: 'f1', selection: 'Over 1.5', odds: 2.5, kickoffAt: '2026-12-16T12:00:00Z' };
  const entry = { userId: 'u1', tier: 'jjc', legs: [leg, { ...leg, eventId: 'f2' }] };
  assert.equal(store.submit(entry).ok, true);
  assert.equal(store.submit({ ...entry, userId: ' u1 ' }).ok, false);
  assert.equal(store.size, 1);
});

test('review: loyalty double redeem and expired points cannot spend', () => {
  let now = Date.parse(NOW);
  const ledger = new LoyaltyLedger({ now: () => now });
  for (let day = 0; day < 45; day += 1) {
    ledger.earn({ userId: 'u1', action: 'daily_checkin', at: now, idempotencyKey: `earn-${day}` });
    now += 86_400_000;
  }
  const first = ledger.redeem({ userId: 'u1', itemId: 'jjc_day', at: now, idempotencyKey: 'redeem-1' });
  const balanceAfter = ledger.balance('u1');
  const replay = ledger.redeem({ userId: 'u1', itemId: 'jjc_day', at: now, idempotencyKey: 'redeem-1' });
  assert.equal(first.duplicate, false);
  assert.equal(replay.duplicate, true);
  assert.equal(ledger.balance('u1'), balanceAfter);
  assert.throws(
    () => ledger.redeem({ userId: 'u1', itemId: 'jjc_day', at: now, idempotencyKey: 'redeem-2' }),
    /need .* points|limit/i,
  );

  let at = Date.parse(NOW);
  const expiring = new LoyaltyLedger({
    now: () => at, caps: { dailyCapPoints: 10_000, hourlyEarnLimit: 100 },
  });
  const earns = [
    ['referral', 3], ['challenge_submission', 2], ['code_hub_share', 2], ['daily_checkin', 1],
  ];
  let n = 0;
  for (const [action, times] of earns) {
    for (let i = 0; i < times; i += 1) {
      expiring.earn({ userId: 'u2', action, at, idempotencyKey: `seed-${n}` });
      n += 1;
    }
  }
  assert.equal(rewardsView(expiring, 'u2', { at }).availableBalance, 1000);
  at += 400 * 86_400_000;
  assert.equal(rewardsView(expiring, 'u2', { at }).availableBalance, 0);
  assert.throws(
    () => expiring.redeem({ userId: 'u2', itemId: 'chat_priority_pass', at, idempotencyKey: 'late-1' }),
    /need .* points/i,
  );
});

test('review: conversion audit cannot be tampered through returned refs', async () => {
  const audit = createConversionAudit({
    service: {
      convert: async (request) => {
        if (request.fail) throw new Error('adapter down');
        return { status: 'ok', code: null, quotaCharged: 1, legs: [{ fixtureId: 'f1', ok: true, flags: [] }] };
      },
    },
  });
  const out = await audit.convert({ sourceBookmaker: 'A', targetBookmaker: 'B' });
  out.audit.quotaCharged = 0;
  out.audit.legs[0].ok = false;
  audit.records[0].quotaCharged = 0;
  audit.records.length = 0;
  assert.equal(audit.records.length, 1);
  assert.equal(audit.records[0].quotaCharged, 1);
  assert.equal(audit.records[0].legs[0].ok, true);
  await assert.rejects(
    () => audit.convert({ sourceBookmaker: 'A', targetBookmaker: 'B', nested: { password: 'x' } }),
    /credential/i,
  );
  await assert.rejects(
    () => audit.convert({ sourceBookmaker: 'A', targetBookmaker: 'B', Credentials: {} }),
    /credential/i,
  );
  await assert.rejects(
    () => audit.convert({ sourceBookmaker: 'A', targetBookmaker: 'B', fail: true }),
    /adapter down/,
  );
  assert.equal(audit.records.length, 2);
  assert.equal(audit.records[1].status, 'error');
});

test('review: telegram labels stale slips and never defaults to board date', () => {
  const staleBoard = boardFromCodes({ ...fixture, date: '2020-01-01' }, { selections: [] });
  const tg = telegramParity({ board: staleBoard, secretToken: 'local-secret' });
  const headers = { 'x-telegram-bot-api-secret-token': 'local-secret' };
  const slips = tg.webhook({ headers, update: { update_id: 1, message: { text: '/slips' } }, tier: 'jjc' });
  assert.match(slips.reply, /stale/i);
  assert.match(slips.reply, /2020-01-01/);
  const lucky = tg.webhook({
    headers, update: { update_id: 2, message: { text: '/lucky' } }, tier: 'obong-owo', now: NOW,
  });
  assert.match(lucky.reply, /stale/i);
});

test('review: fixture scanner catches wrapped, split and encoded shapes', () => {
  const [head, tail] = ['Q7X', '2KP'];
  const code = head + tail;
  for (const text of [
    `_${code}`, `${code}_`, `slip_${code}_today`,
    `${head}-${tail}`, `${head} ${tail}`, `${head}.${tail}`, `${head}_${tail}`,
    `${head}\u200b${tail}`, `${head}&#50;KP`, `${head}&#x32;KP`,
  ]) {
    assert.equal(findBookingCodes(text).length, 1, text.replace(code, '<code>'));
  }
  assert.deepEqual(findBookingCodes('TEST40 TEST01 ABC123 SHA256'), []);
  const root = mkdtempSync(join(tmpdir(), 'fixture-scan-review-'));
  mkdirSync(join(root, 'board-product'), { recursive: true });
  writeFileSync(join(root, 'board-product', 'fixture.html'), `<p>${code}</p>\n`);
  writeFileSync(join(root, 'README.txt'), `Slip ${code}\n`);
  assert.equal(scanApp(root).length, 2);
});
