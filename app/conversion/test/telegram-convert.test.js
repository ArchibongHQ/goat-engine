// CP-05 Telegram converter bot, 18 Dec 2026: command parsing, honest
// local conversion shape and reply text. No live bookmaker call, no
// code is ever minted here, skipped legs keep their reasons.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  CONVERT_TARGETS, parseConvertCommand, createLocalTelegramConverter,
  formatConvertReply, convertUsage,
} from '../src/telegram-convert.js';

test('targets match the proven wall minus source and link-only', () => {
  assert.deepEqual([...CONVERT_TARGETS],
    ['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet']);
});

test('parses target and pipe legs, group bot suffix included', () => {
  const r = parseConvertCommand(
    '/convert@DefterBot Premier Bet\nsr:match:101 | 1x2 | Home\nsr:match:102 | 1x2 | Away');
  assert.equal(r.ok, true);
  assert.equal(r.target, 'Premier Bet');
  assert.deepEqual(r.legs, [
    { fixtureId: 'sr:match:101', market: '1x2', selection: 'Home' },
    { fixtureId: 'sr:match:102', market: '1x2', selection: 'Away' },
  ]);
});

test('target names match case-insensitively, semicolons split legs', () => {
  const r = parseConvertCommand('/convert bet9ja sr:match:1 | 1x2 | Draw; sr:match:2 | 1x2 | Home');
  assert.equal(r.ok, true);
  assert.equal(r.target, 'Bet9ja');
  assert.equal(r.legs.length, 2);
});

test('bare command and unknown bookmaker get usage, no attempt', () => {
  assert.equal(parseConvertCommand('/convert').reason, 'usage');
  assert.equal(parseConvertCommand('/convert NopeBook\nsr:match:1 | 1x2 | Home').reason,
    'unknown_bookmaker');
  assert.match(convertUsage(), /\/convert Bet9ja/);
  assert.match(convertUsage(), /18\+/);
});

test('Betway is link only and SportyBet is the source, both refused', () => {
  assert.equal(parseConvertCommand('/convert Betway\nsr:match:1 | 1x2 | Home').reason,
    'target_link_only');
  assert.equal(parseConvertCommand('/convert SportyBet\nsr:match:1 | 1x2 | Home').reason,
    'target_is_source');
});

test('a pasted code alone is not resolved offline and says so', () => {
  const r = parseConvertCommand('/convert Bet9ja ABC123');
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'code_resolution_owed');
});

test('bad leg lines and more than 50 legs are refused', () => {
  assert.equal(parseConvertCommand('/convert Bet9ja\njust some words here').reason, 'leg_format');
  const many = Array.from({ length: 51 }, (_, i) => `sr:match:${i} | 1x2 | Home`).join('\n');
  assert.equal(parseConvertCommand(`/convert Bet9ja\n${many}`).reason, 'too_many_legs');
});

test('local converter mirrors the web shape: per-leg reasons, code null', async () => {
  const convert = createLocalTelegramConverter();
  const r = await convert({
    target: 'Bet9ja',
    legs: [
      { fixtureId: 'sr:match:101', market: '1x2', selection: 'Home' },
      { fixtureId: 'sr:match:102', market: 'corners', selection: 'Over 9.5' },
    ],
  });
  assert.equal(r.code, null);
  assert.equal(r.targetBookmaker, 'Bet9ja');
  assert.equal(r.legs.length, 2);
  assert.equal(r.legs.every((l) => l.ok === false), true);
  assert.ok(r.legs[0].flags.includes('market-unavailable'));
  assert.ok(r.legs[1].flags.includes('no-equivalent-market'));
});

test('reply names skipped reasons, mints nothing, carries 18+', async () => {
  const convert = createLocalTelegramConverter();
  const result = await convert({
    target: 'BetKing',
    legs: [{ fixtureId: 'sr:match:101', market: '1x2', selection: 'Home' }],
  });
  const reply = formatConvertReply(result, { quotaLine: '0 of 1 conversions left today.' });
  assert.match(reply, /BetKing/);
  assert.match(reply, /skipped/i);
  assert.match(reply, /No code was minted/);
  assert.match(reply, /0 of 1 conversions left/);
  assert.match(reply, /18\+/);
  assert.doesNotMatch(reply, /guaranteed/i);
});

test('a 50-leg reply stays inside one Telegram message', async () => {
  const convert = createLocalTelegramConverter();
  const legs = Array.from({ length: 50 }, (_, i) => ({
    fixtureId: `sr:match:${1000 + i}-with-a-long-fixture-name`,
    market: '1x2', selection: 'Home team to win the match',
  }));
  const reply = formatConvertReply(await convert({ target: 'Bet9ja', legs }),
    { quotaLine: '9 of 10 conversions left today.' });
  assert.ok(reply.length <= 4096, `reply was ${reply.length} chars`);
  assert.match(reply, /more legs not listed/);
  assert.match(reply, /No code was minted/);
});
