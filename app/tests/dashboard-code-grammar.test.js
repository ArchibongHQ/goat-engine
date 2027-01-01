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
  cleanFeatured12, cleanServedRow, dashboard51Surface, linkStatusFor,
  sportyBetLoadUrl, validBookingCode,
} from '../board-product/src/index.js';
import { boardForTier } from '../public-app/board-feed.mjs';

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
      { category: 'steady_5', code: shape, legs: 5 },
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
      { category: 'steady_5', code: shape, legs: 5 },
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
    `${explainer}\n${render}\nreturn { sportyLink, slipCards, featured12Cards, boardRenderContext, dailyBoardSummary };`,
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


// Basket blockers: counts from rendered units, one board-wide
// duplicate set, verified alias targets, expiry-aware header.
const sub = (id, index, code, extra = {}) => ({
  subentryId: id, subentryIndex: index, code,
  state: 'bookable', status: 'booked', ...extra,
});
const basket = (subs, extra = {}) => ({
  name: 'Singles Basket', category: 'singles_basket',
  status: 'booked', state: 'bookable', legs: subs.length,
  subentries: subs, ...extra,
});
// Producer shape after the dashboard union: canonical Featured
// identity, parent code is the first live subentry code, legs
// carry identity, and reload proof records ride beside the row.
const featuredLeg = (i) => ({ fixture: 'Arsenal v Chelsea ' + i,
  market: 'Over', outcome: 'Yes', specifier: '1.5',
  odds: 1.8, bookie_odds: 1.8, event_id: 'sr:match:' + i });
const featuredBasket = (subs, extra = {}) => {
  const live = subs.filter((x) => x.code && !x.codeExpired);
  return {
    name: 'Singles Basket', key: 'singles_basket',
    row_id: 'featured12_singles_basket', section: 'featured12',
    slot: 2, source_key: 'singles_basket',
    type: 'individual_codes', status: 'BOOKED',
    primary_state: 'bookable', booking_reload_exact: true,
    code: live[0]?.code ?? null,
    bookingCodes: live.map((x) => x.code),
    legs: subs.map((x, i) => featuredLeg(i + 1)),
    subentries: subs.map((x) => ({ ...x,
      booking_reload_exact: Boolean(x.code && !x.codeExpired),
      reload_code: x.code && !x.codeExpired ? x.code : null })),
    ...extra,
  };
};
const featuredBoard = (subs, extra = {}) => {
  const row = featuredBasket(subs, extra);
  const live = subs.filter((x) => x.code && !x.codeExpired);
  return { generation_id: 'g1', slips: [row],
    reload_records: [
      { category: 'featured12_singles_basket', code: row.code,
        generation_id: 'g1', booking_reload_exact: true,
        legs: [row.legs[0]] },
      ...subs.map((x, i) => ({ category:
        'featured12_singles_basket#' + i, code: x.code,
        generation_id: 'g1', booking_reload_exact: true,
        legs: [row.legs[i]] })).filter((r) => live
          .some((x) => x.code === r.code)),
    ] };
};

test('daily text lists basket codes and counts rendered units', () => {
  const { dailyBoardSummary } = clientRender();
  const got = dailyBoardSummary({ slips: [
    basket([
      sub('singles_basket:01', 1, 'TEST01'),
      sub('singles_basket:02', 2, 'TEST02'),
    ]),
    { name: 'Empty', status: 'empty', legs: 0 },
  ] });
  assert.equal(got.ready, 2);
  assert.equal(got.empty, 1);
  assert.match(got.lines[0], /TEST01/);
  assert.match(got.lines[0], /TEST02/);
  assert.doesNotMatch(got.lines[0], /no code, empty or gated/);
});

test('duplicate plain against basket subentry prints code once', () => {
  const { slipCards } = clientRender();
  const html = slipCards([
    { name: 'Plain', status: 'booked', code: 'TEST01', legs: 1 },
    basket([sub('singles_basket:01', 1, 'TEST01')]),
  ]);
  assert.equal(html.split('data-copy="TEST01"').length - 1, 1);
  assert.match(html, /Alias of an earlier slip/);
});

test('duplicate Featured against adopted prints code once', () => {
  const { featured12Cards, slipCards, boardRenderContext } =
    clientRender();
  const featured = featuredBoard([
      sub('featured12_singles_basket:01', 1, 'TEST01')]);
  const adopted = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      state: 'alias',
      aliasTarget: 'featured12_singles_basket:01',
    }),
  ])];
  const ctx = boardRenderContext([featured.slips, adopted]);
  const html = featured12Cards(featured, ctx)
    + slipCards(adopted, ctx);
  assert.equal(html.split('data-copy="TEST01"').length - 1, 1);
  assert.match(html, /alias of featured12_singles_basket:01/);
});

test('alias absent codeless and non-earliest targets refuse', () => {
  const { slipCards, boardRenderContext } = clientRender();
  const absent = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      state: 'alias', aliasTarget: 'singles_basket:02',
    }),
  ])];
  assert.doesNotMatch(slipCards(absent), /data-copy="TEST01"/);

  const codeless = [
    basket([sub('singles_basket:01', 1, null)]),
    basket([sub('singles_basket:02', 2, 'TEST01', {
      state: 'alias', aliasTarget: 'singles_basket:01',
    })]),
  ];
  assert.doesNotMatch(
    slipCards(codeless, boardRenderContext([codeless])),
    /data-copy="TEST01"/);

  const nonEarliest = [
    { name: 'Plain', status: 'booked', code: 'TEST01', legs: 1 },
    basket([sub('singles_basket:01', 1, 'TEST01')]),
    basket([sub('singles_basket:02', 2, 'TEST01', {
      state: 'alias', aliasTarget: 'singles_basket:01',
    })]),
  ];
  const html = slipCards(
    nonEarliest, boardRenderContext([nonEarliest]));
  assert.equal(html.split('data-copy="TEST01"').length - 1, 1);
  assert.match(html, /not the earliest live holder/);
});

test('mixed live expired Featured basket header counts live only', () => {
  const { featured12Cards } = clientRender();
  const html = featured12Cards(featuredBoard([
      sub('featured12_singles_basket:01', 1, 'TEST01'),
      sub('featured12_singles_basket:02', 2, 'TEST02', {
        codeExpired: true,
      }),
      sub('featured12_singles_basket:03', 3, null, {
        state: 'named_exception',
        reason: 'No code. Empty today, never padded.',
      }),
    ]));
  assert.match(html, /- 1 legs/);
  assert.equal(html.split('data-copy=').length - 1, 1);
  assert.doesNotMatch(html, /TEST02/);
});


test('daily and context apply basket identity gates', () => {
  const { dailyBoardSummary, slipCards, featured12Cards,
    boardRenderContext } = clientRender();
  const dupId = { slips: [basket([
    sub('singles_basket:01', 1, 'TEST01'),
    sub('singles_basket:01', 1, 'TEST02'),
  ])] };
  assert.equal(dailyBoardSummary(dupId).ready, 0);
  assert.doesNotMatch(dailyBoardSummary(dupId).lines[0], /TEST0/);

  const absentAlias = { slips: [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      state: 'alias', aliasTarget: 'singles_basket:02',
    }),
  ])] };
  assert.equal(dailyBoardSummary(absentAlias).ready, 0);

  const gatedTarget = { slips: [featuredBasket([
    sub('featured12_singles_basket:01', 1, 'TEST01', {
      name: 'featured12_singles_basket_02',
    }),
  ])] };
  const adoptedAlias = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      state: 'alias',
      aliasTarget: 'featured12_singles_basket:01',
    }),
  ])];
  const ctx = boardRenderContext([gatedTarget.slips, adoptedAlias]);
  const html = featured12Cards(gatedTarget, ctx)
    + slipCards(adoptedAlias, ctx);
  assert.doesNotMatch(html, /data-copy="TEST01"/);

  const sameLeg = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      legIdentity: { eventId: 'e1', market: 'm', outcome: 'o' },
    }),
    sub('singles_basket:02', 2, 'TEST02', {
      legIdentity: { eventId: 'e1', market: 'm', outcome: 'o' },
    }),
  ])];
  assert.doesNotMatch(slipCards(sameLeg), /data-copy=/);
});


test('duplicate leg identity canonicalises key order case aliases', () => {
  const { dailyBoardSummary, slipCards, featured12Cards } =
    clientRender();
  const adopted = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      legIdentity: { eventId: 'E1', market: 'M', outcome: 'O' },
    }),
    sub('singles_basket:02', 2, 'TEST02', {
      legIdentity: { selection: ' o ', market_name: 'm', event_id: 'e1' },
    }),
  ])];
  assert.doesNotMatch(slipCards(adopted), /data-copy=/);
  assert.equal(dailyBoardSummary({ slips: adopted }).ready, 0);
  const featured = { slips: [featuredBasket([
    sub('featured12_singles_basket:01', 1, 'TEST01', {
      legIdentity: 'E1 M O',
    }),
    sub('featured12_singles_basket:02', 2, 'TEST02', {
      legIdentity: ' e1 m o ',
    }),
  ])] };
  assert.doesNotMatch(featured12Cards(featured), /data-copy=/);
});


test('leg identity whitespace specifier list forms duplicate', () => {
  const { slipCards, dailyBoardSummary } = clientRender();
  const exact = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      legIdentity: ['e1', 'm', '', 'o'],
    }),
    sub('singles_basket:02', 2, 'TEST02', {
      legIdentity: { eventId: 'e1', market: 'm', outcome: 'o' },
    }),
  ])];
  const spaced = [basket([
    sub('singles_basket:01', 1, 'TEST01', {
      legIdentity: { eventId: 'e1', market: 'm', specifier: 'total=2.50', outcome: 'over  2.5' },
    }),
    sub('singles_basket:02', 2, 'TEST02', {
      legIdentity: { eventId: 'e1', market: 'm', specifier: 2.5, outcome: 'over 2.5' },
    }),
  ])];
  assert.doesNotMatch(slipCards(spaced), /data-copy=/);
  assert.doesNotMatch(slipCards(exact), /data-copy=/);
  assert.equal(dailyBoardSummary({ slips: exact }).ready, 0);
});

test('empty plain slip renders no code on cards', () => {
  const { slipCards, featured12Cards } = clientRender();
  assert.doesNotMatch(slipCards([
    { name: 'Empty', status: 'booked', code: 'TEST01', legs: 0 },
  ]), /data-copy=/);
  assert.doesNotMatch(featured12Cards({ slips: [{
    name: 'Empty', key: 'single_pick', status: 'BOOKED',
    code: 'TEST01', legs: [],
  }] }), /data-copy=/);
});

test('empty and placeholder plain codes never serve', () => {
  // Absent legs is unknown under main serving law; every
  // explicit empty or invalid leg claim refuses the code.
  for (const legs of [0, 51, [null], [{}], ['x']]) {
    const row = dashboard51Surface(
      { slips: [{ category: 'steady_5', code: 'TEST01', legs }] })
      .find((r) => r.category === 'steady_5');
    assert.equal(row.code, null, String(legs));
    assert.equal(row.loadUrl, null, String(legs));
    assert.equal(cleanServedRow(
      { category: 'steady_5', code: 'TEST01', legs }).code, null);
  }
});

test('client slipCards placeholder and 51 array legs refuse', () => {
  const { slipCards } = clientRender();
  const real = { fixture: 'A v B', market: 'Total', outcome: 'Over' };
  for (const legs of [[{}], [null], Array(51).fill(real)]) {
    const html = slipCards([{ name: 'Steady', category: 'steady_5',
      status: 'booked', code: 'ABC123', legs }]);
    assert.equal(html.includes('data-copy'), false);
    assert.equal(html.includes('shareCode=ABC123'), false);
  }
});

test('expired plain code never serves in dashboard51', () => {
  const row = dashboard51Surface({ slips: [{ category: 'steady_5',
    code: 'ABC123', legs: 1, codeExpired: true }] })
    .find((r) => r.category === 'steady_5');
  assert.equal(row.code, null);
  assert.equal(row.loadUrl, null);
  assert.equal(row.codeExpired, true);
});

test('cleanSlip keeps codeExpired into board51 and client parent expiry', () => {
  const view = boardForTier({ status: 'published', date: '2027-01-01',
    slips: [{ category: 'steady_5', name: 'Steady 5', status: 'booked',
      code: 'ABC123', legs: 1, codeExpired: true },
    { category: 'singles_basket', name: 'Singles Basket', status: 'booked',
      state: 'bookable', codeExpired: true,
      subentries: [sub('singles_basket:01', 1, 'TEST01')] }] }, 'jjc');
  const steady = view.slips.find((r) => r.category === 'steady_5');
  assert.equal(steady.code, null);
  assert.equal(steady.loadUrl, null);
  assert.equal(steady.codeExpired, true);
  const row51 = view.board51.find((r) => r.category === 'steady_5');
  assert.equal(row51.code, null);
  assert.equal(row51.loadUrl, null);
  assert.equal(row51.codeExpired, true);
  const basket51 = view.board51.find((r) => r.category === 'singles_basket');
  assert.equal(basket51.subentries.some((x) => x.code), false);
  assert.equal(JSON.stringify(basket51).includes('shareCode=TEST01'), false);

  const { slipCards, featured12Cards, dailyBoardSummary } = clientRender();
  const expiredParent = [basket([sub('singles_basket:01', 1, 'TEST01')],
    { codeExpired: true })];
  assert.doesNotMatch(slipCards(expiredParent), /data-copy=|shareCode=TEST01/);
  assert.equal(dailyBoardSummary({ slips: expiredParent }).ready, 0);
  const expiredFeatured = featuredBoard(
    [sub('featured12_singles_basket:01', 1, 'TEST01')],
    { codeExpired: true });
  assert.doesNotMatch(featured12Cards(expiredFeatured),
    /data-copy=|shareCode=TEST01/);
});

test('Featured shortfall reason uses code-shaped label bound', () => {
  for (const reason of ['ABC123', 'Use ABC123 today', 'AB CD EF',
    'shareCode=ABC123']) {
    const featured = cleanFeatured12({ slips: [
      { key: 'single_pick', name: 'Single Pick (Anchor)',
        row_id: 'featured12_single_pick', section: 'featured12',
        slot: 1, source_key: 'single_pick', type: 'single',
        status: 'EMPTY', legs: [], shortfall_reason: reason },
      { key: 'singles_basket', name: 'Singles Basket',
        row_id: 'featured12_singles_basket', section: 'featured12',
        slot: 2, source_key: 'singles_basket',
        type: 'individual_codes', status: 'EMPTY', legs: [],
        subentries: [], shortfall_reason: reason },
    ] });
    for (const key of ['single_pick', 'singles_basket']) {
      const row = featured.slips.find((r) => r.key === key);
      assert.equal(row.shortfallReason, null, `${key} ${reason}`);
      assert.equal(JSON.stringify(row).includes('ABC123'), false);
    }
  }
  const honest = cleanFeatured12({ slips: [
    { key: 'single_pick', name: 'Single Pick (Anchor)',
      row_id: 'featured12_single_pick', section: 'featured12',
      slot: 1, source_key: 'single_pick', type: 'single',
      status: 'EMPTY', legs: [],
      shortfall_reason: 'Only 3 strict legs' }] });
  assert.equal(honest.slips.find((r) => r.key === 'single_pick')
    .shortfallReason, 'Only 3 strict legs');
});
