// Lane 4927: strict six uppercase SportyBet code grammar,
// Option B from the lane 4920 audit. Census evidence: 352 of
// 352 real codes are exactly six uppercase alphanumeric, 72
// all letter, none all digit, none lowercase, hyphen or
// underscore. Anything else is not a SportyBet code: it
// strips to no code and no link, never served as booked.
// Grammar is a shape fence only. A six letter word and a six
// digit number pass, and this file names that limit in a test
// instead of hiding it. Proof of booking stays journal,
// reload identity and the fresh board link click.
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import {
  cleanServedRow, dashboard51Surface, linkStatusFor,
  sportyBetLoadUrl, validBookingCode,
} from '../board-product/src/index.js';

const REFUSED = [
  'ABC_12', // underscore
  'ABC-12', // hyphen
  'abc123', // lowercase
  'AbC123', // mixed case
  'AB12', // four characters
  'ABC1234', // seven characters
  'A'.repeat(32), // 32 characters
  '____', // four underscores
  '----', // four hyphens
  '1234', // four digits
  'STEADY5', // seven character fake code shape
  'ABC123\n', // trailing newline
];

test('non grammar shapes refuse: no code, no link, code_refused', () => {
  for (const shape of REFUSED) {
    assert.equal(validBookingCode(shape), null, shape);
    assert.equal(sportyBetLoadUrl(shape), null, shape);
    assert.equal(linkStatusFor(shape, null), 'code_refused', shape);
    const row = cleanServedRow(
      { category: 'steady_5', code: shape },
      { category: 'steady_5', name: 'Steady 5' });
    assert.equal(row.code, null, shape);
    assert.equal(row.loadUrl, null, shape);
    assert.equal(row.linkStatus, 'code_refused', shape);
    assert.equal(JSON.stringify(row).includes(shape), false, shape);
  }
});

test('six character mixed and all letter shapes still book with exact link', () => {
  for (const shape of ['ABC123', 'VKJLYH', 'TEST40', 'A1B' + '2C3']) {
    assert.equal(validBookingCode(shape), shape);
    assert.equal(
      sportyBetLoadUrl(shape),
      `https://www.sportybet.com/ng/?shareCode=${shape}`);
    const row = cleanServedRow(
      { category: 'steady_5', code: shape },
      { category: 'steady_5', name: 'Steady 5' });
    assert.equal(row.code, shape);
    assert.equal(
      row.loadUrl,
      `https://www.sportybet.com/ng/?shareCode=${shape}`);
    assert.equal(row.linkStatus, 'canonical');
  }
});

test('named limit: six digit and six letter word pass by grammar', () => {
  // Grammar never proves a code was booked. These shapes pass
  // the fence and only journal, reload identity and the link
  // click prove a real slip.
  assert.equal(validBookingCode('123456'), '123456');
  assert.equal(validBookingCode('FAILED'), 'FAILED');
});

test('dashboard 51 surface strips a non grammar code with invalid reason', () => {
  const board = {
    date: '2026-12-28', selections: [],
    categories: [
      { category: 'steady_5', code: 'STEADY5', legs: 5, status: 'booked' },
    ],
  };
  const steady = dashboard51Surface(board, { tier: 'jjc' })
    .find((row) => row.category === 'steady_5');
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.notEqual(steady.status, 'booked');
  assert.match(steady.label, /invalid/i);
});

// Lane 4962: the public app client is the last fence. Server
// stripping cannot help a served row that still carries a
// wide shape, so sportyLink and slipCards in app.js share
// the same strict six grammar. The render functions are
// lifted from the shipped client source, never copied, so
// this test fails if the client grammar drifts wide again.
function clientRender() {
  const src = readFileSync(
    new URL('../public-app/app.js', import.meta.url), 'utf8');
  const explainer = src.slice(
    src.indexOf('const explainerLink='),
    src.indexOf('let token='));
  const render = src.slice(
    src.indexOf('const esc='), src.indexOf('function bindCopy'));
  assert.ok(explainer.length > 0 && render.length > 0);
  const localStorage = { getItem: () => null };
  return new Function(
    'localStorage',
    `${explainer}\n${render}\nreturn { sportyLink, slipCards };`,
  )(localStorage);
}

test('client render refuses non grammar shapes, honest still books', () => {
  const { sportyLink, slipCards } = clientRender();
  for (const shape of REFUSED) {
    assert.equal(sportyLink({ code: shape }), '', shape);
    const html = slipCards(
      [{ name: 'Steady 5', code: shape, legs: 5 }]);
    assert.equal(html.includes(shape), false, shape);
    assert.equal(html.includes('data-copy'), false, shape);
    assert.equal(html.includes('sportybet.com'), false, shape);
    const lottery = slipCards(
      [{ name: 'Lottery', code: shape, legs: 40, lottery: true }]);
    assert.equal(lottery.includes('data-lottery-ack'), false, shape);
    assert.equal(lottery.includes(shape), false, shape);
  }
  for (const shape of ['ABC123', 'VKJLYH']) {
    assert.match(
      sportyLink({ code: shape }),
      new RegExp(`shareCode=${shape}`));
    const html = slipCards(
      [{ name: 'Steady 5', code: shape, legs: 5 }]);
    assert.ok(html.includes(`data-copy="${shape}"`), shape);
    assert.ok(html.includes(`shareCode=${shape}`), shape);
    const lottery = slipCards(
      [{ name: 'Lottery', code: shape, legs: 40, lottery: true }]);
    assert.ok(
      lottery.includes(`data-lottery-ack="${shape}"`), shape);
  }
});
