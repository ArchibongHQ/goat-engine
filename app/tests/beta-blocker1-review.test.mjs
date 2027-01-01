// Beta blocker 1 reviewer tests: PR 453 against the PR 426 board
// review and PR 431 chat review. Server stamped tier delay for JJC
// and Obong Owo on the board-chat path, fixture code scan with
// synthetic labelled codes only, synthetic label on every surface.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createChatAgent } from '../chat-agent/src/chat-agent.mjs';
import { boardFromCodes, telegramParity } from '../board-product/src/index.js';
import { findBookingCodes, scanApp } from '../scripts/scan-fixture-codes.mjs';

const bundle = {
  date: '2026-12-16',
  picks: [
    { id: 'p1', fixture: 'Arsenal vs Chelsea', market: 'Over 2.5 Goals', odds: 1.85, probability: 0.61, ev: 0.128, story: 'goals', rationale: 'Both sides score freely.', coverage: { form: 'full' }, bookmakerPrices: {}, altMarkets: [] },
  ],
};
const paid = { check: async () => ({ ok: true }) };

test('server tier delay: backdated enqueuedAtMs cannot skip JJC 60s or Obong 10s', async () => {
  let clock = 1_000_000;
  const a = createChatAgent({ billing: paid, bundle, now: () => clock, secret: 's', providers: {} });
  const jjc = await a.handle({ userId: 'u1', tier: 'jjc', message: 'today code', enqueuedAtMs: clock - 999_999 });
  assert.equal(jjc.route, 'queued', 'JJC backdate skipped the server delay');
  assert.equal(jjc.readyAtMs, clock + 60_000);
  const obong = await a.handle({ userId: 'u2', tier: 'obong-owo', message: 'today code', enqueuedAtMs: clock - 999_999 });
  assert.equal(obong.route, 'queued', 'Obong backdate skipped the server delay');
  assert.equal(obong.readyAtMs, clock + 10_000);
  clock += 10_000;
  const obongReady = await a.handle({ userId: 'u2', tier: 'obong-owo', message: 'today code', enqueuedAtMs: clock - 999_999 });
  assert.notEqual(obongReady.route, 'queued', 'same Obong request after 10s must be ready');
  const jjcStill = await a.handle({ userId: 'u1', tier: 'jjc', message: 'today code' });
  assert.equal(jjcStill.route, 'queued', 'JJC ready before 60s');
  clock += 50_000;
  const jjcReady = await a.handle({ userId: 'u1', tier: 'jjc', message: 'today code' });
  assert.notEqual(jjcReady.route, 'queued', 'same JJC request after 60s must be ready');
});

test('server tier delay: a pre-warmed stamp does not carry to a different message', async () => {
  let clock = 2_000_000;
  const a = createChatAgent({ billing: paid, bundle, now: () => clock, secret: 's', providers: {} });
  const warm = await a.handle({ userId: 'u1', tier: 'jjc', message: 'hello there' });
  assert.equal(warm.route, 'queued');
  clock += 61_000;
  const other = await a.handle({ userId: 'u1', tier: 'jjc', message: 'today code' });
  assert.equal(other.route, 'queued', 'different message rode the pre-warmed delay stamp');
  const same = await a.handle({ userId: 'u1', tier: 'jjc', message: 'hello there' });
  assert.notEqual(same.route, 'queued', 'the exact queued message is ready after its delay');
});

test('fixture scan: app tree carries synthetic labelled codes only', () => {
  const root = new URL('..', import.meta.url).pathname;
  assert.deepEqual(scanApp(root), [], 'real-looking booking code in fixtures, tests or READMEs');
  // Scanner shapes from the PR 426 review, values never reported.
  assert.equal(findBookingCodes('code TEST40 and TEST99 and ABC123').length, 0);
  const planted = 'ZZ9' + 'ZZ9';
  assert.equal(findBookingCodes(`wrapped slip_${planted}_today`).length, 1);
  assert.equal(findBookingCodes('split ZZ9' + '-ZZ9').length, 1);
});

test('Feeling Lucky is WhatsApp only on Telegram; synthetic slips keep the synthetic label', () => {
  const fixture = JSON.parse(readFileSync(
    new URL('../board-product/fixtures/board-2026-12-16.json', import.meta.url), 'utf8',
  ));
  const board = boardFromCodes(fixture, {
    selections: [],
    feelingLucky: { code: 'TEST99', label: 'Feeling Lucky: TEST99. Once daily.' },
  });
  const tg = telegramParity({ board, secretToken: 'tg' });
  const r = tg.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg' },
    update: { update_id: 1, message: { text: '/lucky' } },
    tier: 'obong-owo', now: '2026-12-16T08:00:00Z',
  });
  assert.ok(!r.reply.includes('TEST99'), 'Feeling Lucky code must never reach Telegram');
  assert.match(r.reply, /Feeling Lucky is sent on WhatsApp once daily/);
  assert.match(r.reply, /never served in the app or dashboard/);
  const slips = tg.webhook({
    headers: { 'x-telegram-bot-api-secret-token': 'tg' },
    update: { update_id: 2, message: { text: '/slips' } },
    tier: 'obong-owo', now: '2026-12-16T08:00:00Z',
  });
  assert.match(slips.reply, /NONSENIOR: TEST01 \(1 legs\)/);
  assert.ok(!slips.reply.includes('TEST99'), 'Feeling Lucky code must never reach Telegram');
  assert.match(slips.reply, /Synthetic fixture codes.*Not real booking codes, not bookable/);
});
