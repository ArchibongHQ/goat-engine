// Closeout artefact producer tests: each artefact derives only
// from observed board, capture or reload records, refusals write
// nothing, and the registered loaders read produced files back.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  CLOSEOUT_ARTEFACT_FILES, closeoutArtefactLoaders,
} from '../closeout-artefact-loaders.mjs';
import {
  produceBookingReceipts, produceChatsBundle,
  produceMobileProofArtefact, writeCloseoutArtefacts,
} from '../closeout-artefact-producers.mjs';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const board = {
  status: 'published',
  date: '2026-12-29',
  generationId: 'g1',
  source: 'run-folder',
  fixtures: [
    {
      decision: 'selection', home: 'Arsenal', away: 'Chelsea',
      pick: 'Over 1.5 Yes', odds: 1.8, confidencePct: 70, lbEv: 0.05,
    },
    {
      decision: 'no_bet', home: 'Liverpool', away: 'Everton',
      odds: 2.1, confidencePct: 40, lbEv: null,
    },
  ],
  slips: [{ category: 'steady_2', code: 'RETNXD' }],
  board51: [{ category: 'steady_2', code: 'RETNXD' }],
  featured12: { slips: [] },
};
const capture = {
  head: 'abc1234',
  captured_at: new Date(NOW).toISOString(),
  source_id: 'local-device-proof',
  viewport: { width: 390, height: 844, touch: true },
  reduced_motion: { media_matches: true, sampled_animation_names: ['none'] },
  pause: {
    before: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
    after: {
      aria_pressed: 'true', label: 'Play motion',
      body_motion_paused: true,
    },
    restored: {
      aria_pressed: 'false', label: 'Pause motion',
      body_motion_paused: false,
    },
  },
};
const reload = [{
  category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
  booking_reload_exact: true,
}];
const folder = () => mkdtempSync(join(tmpdir(), 'closeout-producers-'));

test('chats bundle derives selection picks from the bound board', () => {
  const produced = produceChatsBundle(board);
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.date, '2026-12-29');
  assert.equal(produced.artefact.generation_id, 'g1');
  assert.equal(produced.artefact.source_id, 'closeout-chats-bundle-producer');
  assert.deepEqual(produced.artefact.picks, [{
    fixture: 'Arsenal vs Chelsea', pick: 'Over 1.5 Yes', odds: 1.8,
    probability: 70, ev: 0.05,
  }]);
  assert.equal(
    produceChatsBundle({ ...board, status: 'withheld' }).reason,
    'chats_bundle_board_unbound');
  assert.equal(
    produceChatsBundle({ ...board, generationId: null }).reason,
    'chats_bundle_board_unbound');
  assert.equal(
    produceChatsBundle({ ...board, fixtures: [] }).reason,
    'chats_bundle_no_usable_picks');
});

test('mobile proof refusal writes nothing, acceptance binds', () => {
  const refused = produceMobileProofArtefact(
    { head: 'abc1234', reduced_motion_respected: true },
    { expectedHead: 'abc1234', nowMs: NOW });
  assert.equal(refused.ok, false);
  const dir = folder();
  const outcome = writeCloseoutArtefacts(dir, { mobileProof: refused });
  assert.deepEqual(outcome.written, {});
  assert.equal(outcome.refused.mobileProof, refused.reason);
  assert.equal(
    existsSync(join(dir, CLOSEOUT_ARTEFACT_FILES.mobileProof)), false);

  const produced = produceMobileProofArtefact(capture, {
    expectedHead: 'abc1234', nowMs: NOW,
  });
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.producer_id, 'mobile-motion-proof-producer');
  assert.equal(produced.artefact.source_id, 'local-device-proof');
});

test('booking receipts cross-check board codes and generation', () => {
  const produced = produceBookingReceipts(board, reload);
  assert.equal(produced.ok, true);
  assert.deepEqual(produced.artefact.receipts, [{
    category: 'steady_2', categories: ['steady_2'], code: 'RETNXD',
    generation_id: 'g1', booking_reload_exact: true,
  }]);
  for (const bad of [
    [],
    [{ ...reload[0], code: 'WRONG1' }],
    [{ ...reload[0], generation_id: 'other' }],
    [{ ...reload[0], booking_reload_exact: false }],
    [reload[0], reload[0]],
    [{ ...reload[0], category: 'unknown_cat' }],
  ]) {
    assert.equal(produceBookingReceipts(board, bad).ok, false);
  }
  assert.equal(
    produceBookingReceipts(
      { ...board, board51: [{ category: 'steady_2', code: 'OTHER1' }] },
      reload).reason,
    'booking_receipts_board_code_conflict');
});

test('written artefacts read back through the registered loaders', () => {
  const dir = folder();
  const outcome = writeCloseoutArtefacts(dir, {
    chatsBundle: produceChatsBundle(board),
    mobileProof: produceMobileProofArtefact(capture, {
      expectedHead: 'abc1234', nowMs: NOW,
    }),
    bookingReceipts: produceBookingReceipts(board, reload),
  });
  assert.deepEqual(outcome.refused, {});
  assert.equal(Object.keys(outcome.written).length, 3);
  // Atomic writes leave no temporary file behind.
  assert.equal(readdirSync(dir).some((name) => name.includes('.tmp-')), false);

  const loaders = closeoutArtefactLoaders(() => dir);
  assert.equal(loaders.loadChatsBundle().picks[0].odds, 1.8);
  assert.equal(loaders.loadMobileProof().head, 'abc1234');
  const receipts = loaders.loadBookingReceipts();
  assert.equal(receipts.length, 1);
  // The loader drops the envelope, so the receipt itself must
  // carry the generation binding the backend caller checks.
  assert.equal(receipts[0].generation_id, 'g1');
  assert.equal(receipts[0].booking_reload_exact, true);
});

test('booking receipts prove completeness over the booked population', () => {
  const twoBooked = {
    ...board,
    slips: [
      { category: 'steady_2', code: 'RETNXD' },
      { category: 'value_six', code: 'ABC123' },
    ],
    board51: [],
  };
  // A partial set refuses: value_six was booked but never verified.
  assert.equal(
    produceBookingReceipts(twoBooked, reload).reason,
    'booking_receipts_incomplete');
  const complete = produceBookingReceipts(twoBooked, [
    ...reload,
    {
      category: 'value_six', code: 'ABC123', generation_id: 'g1',
      booking_reload_exact: true,
    },
  ]);
  assert.equal(complete.ok, true);
  assert.equal(complete.artefact.receipts.length, 2);
  // An invalid board code can never earn a receipt.
  assert.equal(
    produceBookingReceipts(
      { ...board, slips: [{ category: 'steady_2', code: 'x' }], board51: [] },
      [{
        category: 'steady_2', code: 'x', generation_id: 'g1',
        booking_reload_exact: true,
      }]).reason,
    'booking_receipts_board_code_invalid');
  // No booked code refuses by name, never an empty receipts file.
  assert.equal(
    produceBookingReceipts({ ...board, slips: [], board51: [] }, []).reason,
    'booking_receipts_no_booked_codes');
});

test('alias codes and featured rows join the booked population', () => {
  const aliased = {
    ...board,
    slips: [
      { category: 'steady_2', code: 'RETNXD' },
      { category: 'steady_5', code: 'RETNXD' },
    ],
    board51: [],
    featured12: {
      slips: [
        { key: 'value_six', status: 'BOOKED', code: 'ABC123',
          legs: [{ fixture: 'Arsenal v Chelsea',
            market: 'Over 1.5', odds: 1.8 }] },
        { key: 'goal_rush', status: 'EMPTY', code: null },
        {
          key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
          code: null,
        },
      ],
    },
  };
  // The featured booked code is part of the population, so a set
  // covering only the aliased code is incomplete.
  assert.equal(
    produceBookingReceipts(aliased, reload).reason,
    'booking_receipts_incomplete');
  const produced = produceBookingReceipts(aliased, [
    ...reload,
    {
      category: 'featured12:value_six', code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
    },
  ]);
  assert.equal(produced.ok, true);
  // One receipt per code; the alias receipt names both categories.
  assert.deepEqual(produced.artefact.receipts, [
    {
      category: 'steady_2', categories: ['steady_2', 'steady_5'],
      code: 'RETNXD', generation_id: 'g1', booking_reload_exact: true,
    },
    {
      category: 'featured12:value_six',
      categories: ['featured12:value_six'], code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
    },
  ]);
});

test('a refused producer clears the stale artefact in the folder', () => {
  const dir = folder();
  const first = writeCloseoutArtefacts(dir, {
    chatsBundle: produceChatsBundle(board),
  });
  assert.equal(Object.keys(first.written).length, 1);
  const path = join(dir, CLOSEOUT_ARTEFACT_FILES.chatsBundle);
  assert.equal(existsSync(path), true);
  const refused = produceChatsBundle({ ...board, status: 'withheld' });
  const second = writeCloseoutArtefacts(dir, { chatsBundle: refused });
  assert.equal(second.refused.chatsBundle, 'chats_bundle_board_unbound');
  assert.equal(existsSync(path), false);
  assert.equal(
    closeoutArtefactLoaders(() => dir).loadChatsBundle(), null);
});

test('a hand-made producer result is refused and clears stale files', () => {
  const dir = folder();
  writeCloseoutArtefacts(dir, { chatsBundle: produceChatsBundle(board) });
  const path = join(dir, CLOSEOUT_ARTEFACT_FILES.chatsBundle);
  assert.equal(existsSync(path), true);
  const outcome = writeCloseoutArtefacts(dir, {
    chatsBundle: {
      ok: true,
      reason: null,
      artefact: {
        date: '2026-12-29', generation_id: 'g1',
        source_id: 'closeout-chats-bundle-producer',
        picks: [{ fixture: 'A vs B', pick: 'Over 1.5 Yes', odds: 9.9 }],
      },
    },
  });
  assert.deepEqual(outcome.written, {});
  assert.equal(outcome.refused.chatsBundle, 'producer_result_unminted');
  assert.equal(existsSync(path), false);
});

test('chats bundle refuses selections it cannot carry whole', () => {
  const selection = board.fixtures[0];
  for (const broken of [
    { ...selection, odds: null },
    { ...selection, home: '' },
    { ...selection, away: null },
    { ...selection, pick: null },
    { ...selection, pick: '' },
    { ...selection, confidencePct: 999, lbEv: 5 },
    { ...selection, confidencePct: 0 },
    { ...selection, confidencePct: null },
    { ...selection, lbEv: null },
    { ...selection, lbEv: 5 },
    { ...selection, lbEv: -2 },
  ]) {
    assert.equal(
      produceChatsBundle({ ...board, fixtures: [selection, broken] }).reason,
      'chats_bundle_pick_unbound');
  }
});

test('malformed fixture rows refuse the chats bundle by name', () => {
  const selection = board.fixtures[0];
  for (const fixtures of [
    [selection, null],
    [selection, 'Arsenal vs Chelsea'],
    [selection, { ...selection, decision: 'Selection' }],
    [selection, { ...selection, decision: 'watchlist' }], // rule-map: D36 effect=gate
    [selection, { home: 'A', away: 'B' }],
    'not-a-list',
  ]) {
    assert.equal(
      produceChatsBundle({ ...board, fixtures }).reason,
      'chats_bundle_fixture_malformed');
  }
});

test('malformed slip rows refuse booking receipts by name', () => {
  for (const broken of [
    { slips: [...board.slips, null] },
    { slips: [...board.slips, 'steady_2'] },
    { board51: [...board.board51, null] },
    { featured12: { slips: [null] } },
    { slips: [...board.slips, { code: null }] },
    { slips: [...board.slips, { status: 'booked', code: null }] },
    {
      slips: [...board.slips,
        { category: 'value_six', status: 'BOOKED', code: null }],
    },
    {
      featured12: {
        slips: [{ key: 'value_six', status: 'SHORT_SHIPPED', code: null }],
      },
    },
  ]) {
    assert.equal(
      produceBookingReceipts({ ...board, ...broken }, reload).reason,
      'booking_receipts_board_row_malformed');
  }
  // A code with no category keeps its named unbound refusal.
  assert.equal(
    produceBookingReceipts(
      { ...board, slips: [...board.slips, { code: 'ABC123' }] },
      reload).reason,
    'booking_receipts_board_row_unbound');
  // An unnamed row with an explicit empty status and no code is
  // a lawful empty placeholder and stays out of the population.
  const produced = produceBookingReceipts({
    ...board,
    slips: [...board.slips, { status: 'empty', code: null }],
    featured12: { slips: [{ status: 'EMPTY', code: null }] },
  }, reload);
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.receipts.length, 1);
});

test('booking receipts require all three board surfaces as lists', () => {
  const { slips, board51, featured12, ...withoutSurfaces } = board;
  for (const broken of [
    withoutSurfaces,
    { ...board, slips: undefined },
    { ...board, slips: null },
    { ...board, slips: 'not-a-list' },
    { ...board, board51: undefined },
    { ...board, board51: null },
    { ...board, board51: { category: 'steady_2' } },
    { ...board, featured12: undefined },
    { ...board, featured12: null },
    { ...board, featured12: 'not-a-list' },
    { ...board, featured12: {} },
    { ...board, featured12: { slips: null } },
  ]) {
    assert.equal(
      produceBookingReceipts(broken, reload).reason,
      'booking_receipts_board_surface_missing');
  }
  // The featured surface may also ride as a bare list.
  assert.equal(
    produceBookingReceipts({ ...board, featured12: [] }, reload).ok,
    true);
});

test('codeless rows need a recognised status and empty rows no legs', () => {
  for (const broken of [
    { slips: [...board.slips,
      { category: 'value_six', status: 'watchlist', code: null }] }, // rule-map: D36 effect=gate
    { slips: [...board.slips, { category: 'value_six', code: null }] },
    { board51: [...board.board51,
      { category: 'value_six', status: 'PENDING', code: null }] },
    { featured12: { slips: [
      { key: 'value_six', status: 'queued', code: null }] } },
    { slips: [...board.slips,
      { category: 'value_six', status: 'empty', code: null, legs: 3 }] },
    { slips: [...board.slips,
      { status: 'empty', code: null, legs: [{ fixture: 'A vs B' }] }] },
    { featured12: { slips: [
      { key: 'goal_rush', status: 'EMPTY', code: null,
        legs: [{ fixture: 'A vs B' }] }] } },
    { featured12: { slips: [
      { status: 'UNAVAILABLE', code: null, legs: 1 }] } },
    { slips: [...board.slips,
      { category: 'value_six', status: 'empty', code: null,
        legs: 'three' }] },
    // Unnamed rows stay out only on an explicit empty status. A
    // recognised non-empty codeless status with no category is a
    // malformed row, not a lawful placeholder.
    { slips: [...board.slips,
      { status: 'short', code: null, legs: 0 }] },
    { slips: [...board.slips, { status: 'locked', code: null }] },
    { board51: [...board.board51,
      { status: 'benchmark', code: null, legs: 0 }] },
    { board51: [...board.board51,
      { status: 'shadow-stripped', code: null, legs: 0 }] },
    { board51: [...board.board51,
      { status: 'retired-stripped', code: null, legs: 0 }] },
    { featured12: { slips: [
      { status: 'alias', code: null, legs: [] }] } },
  ]) {
    assert.equal(
      produceBookingReceipts({ ...board, ...broken }, reload).reason,
      'booking_receipts_board_row_malformed');
  }
  // Recognised codeless statuses from the real surfaces stay out.
  const produced = produceBookingReceipts({
    ...board,
    board51: [...board.board51,
      { category: 'benchmark_row', status: 'benchmark', code: null,
        legs: 0 },
      { category: 'shadow_row', status: 'shadow-stripped', code: null,
        legs: 0 },
      { category: 'later_row', status: 'not-live', code: null, legs: 0 }],
    featured12: { slips: [
      { key: 'goal_rush', status: 'UNAVAILABLE', code: null, legs: [] },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null, legs: [] }] },
  }, reload);
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.receipts.length, 1);
});

test('a minted result under the wrong kind refuses and clears stale', () => {
  const dir = folder();
  writeCloseoutArtefacts(dir, {
    bookingReceipts: produceBookingReceipts(board, reload),
  });
  const path = join(dir, CLOSEOUT_ARTEFACT_FILES.bookingReceipts);
  assert.equal(existsSync(path), true);
  const outcome = writeCloseoutArtefacts(dir, {
    bookingReceipts: produceChatsBundle(board),
  });
  assert.deepEqual(outcome.written, {});
  assert.equal(
    outcome.refused.bookingReceipts, 'producer_result_kind_mismatch');
  assert.equal(existsSync(path), false);
  assert.equal(
    closeoutArtefactLoaders(() => dir).loadBookingReceipts(), null);
});

test('forged featured rows earn no booking receipt', () => {
  for (const row of [
    { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
      code: 'ABC123', legs: [] },
    { key: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: 'ABC123', legs: [] },
    { key: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: null, legs: [] },
    { key: 'not_a_featured_key', status: 'BOOKED',
      code: 'ABC123', legs: [] },
    { key: 'goal_rush', status: 'EMPTY', code: 'ABC123', legs: [] },
  ]) {
    assert.equal(
      produceBookingReceipts(
        { ...board, featured12: { slips: [row] } }, reload).reason,
      'booking_receipts_board_row_malformed', row.key);
  }
});

test('forged slot12 booked and alias rows earn no receipt', () => {
  for (const row of [
    { key: 'slot12_pending_category', status: 'BOOKED',
      code: 'ABC123', legs: [] },
    { key: 'slot12_pending_category', status: 'SHORT_SHIPPED',
      code: 'ABC123', legs: [] },
    { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
      booking_code: 'ABC123', legs: [] },
    { key: 'goal_rush', status: 'EMPTY',
      booking_code: 'ABC123', link: 'https://x/ABC123', legs: [] },
    { sourceKey: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: null, legs: [] },
  ]) {
    assert.equal(
      produceBookingReceipts(
        { ...board, featured12: { slips: [row] } }, reload).reason,
      'booking_receipts_board_row_malformed', JSON.stringify(row));
  }
});

// Test-change-reason: coordinator structural convergence
// decision 1 Jan 2027, reversible by Peter exact words, never
// Peter approval. Lexical round tests that refused honest free
// text by spelling are removed because that is no longer the
// contract. Identity, code, link, duplicate, basket, hostile
// shape and allowlist tests remain.

test('structural convergence receipts free text identity code link', () => {
  const featuredRow = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', row_id: 'featured12_single_pick',
    section: 'featured12', slot: 1, source_key: 'single_pick',
    type: 'single', status: 'BOOKED', code: 'TEST09',
    generation_id: 'signalonly', channel: 'whatsapp only',
    legs: [{ fixture: 'BAN v ANA', market: 'Feeling Lucky Market',
      league: 'GroupLeague', bookie_odds: 1.8 }], ...over });
  const withFeatured = (row) => ({ ...board,
    generationId: 'signalonly',
    featured12: { slips: [row] } });
  const records = [
    { category: 'steady_2', code: 'RETNXD',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:single_pick', code: 'TEST09',
      generation_id: 'signalonly', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(
    withFeatured(featuredRow()), records).ok, true);
  assert.equal(produceBookingReceipts(withFeatured(featuredRow({
    nested: { booking_code: 'TEST99' } })), records).ok, true);
  assert.equal(produceBookingReceipts(withFeatured(featuredRow({
    sportybet_link:
      'https://www.sportybet.com/ng/?shareCode=TEST99' })),
    records).ok, true);
  for (const over of [{ key: 'feeling_lucky' },
    { source_key: 'feeling_lucky' }, { name: 'Feeling Lucky' },
    { slot: 12 }, { section: 'whatsapp' },
    { shareCode: 'TEST99' }]) {
    assert.equal(produceBookingReceipts(
      withFeatured(featuredRow(over)), records).ok, false,
      JSON.stringify(over));
  }
});

test('structural rereview basket codes bound to cleaned legs', () => {
  const basket = { key: 'singles_basket', name: 'Singles Basket',
    row_id: 'featured12_singles_basket', section: 'featured12',
    slot: 2, source_key: 'singles_basket',
    type: 'individual_codes', status: 'BOOKED', code: 'TEST09',
    booking_codes: ['TEST09', 'TEST99'],
    legs: [
      { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
        bookie_odds: 1.8 },
      { fixture: 'TEST99 v Chelsea', market: 'Over 1.5',
        bookie_odds: 1.8 }] };
  const records = [
    { category: 'steady_2', code: 'RETNXD',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket', code: 'TEST09',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket_2', code: 'TEST99',
      generation_id: 'signalonly', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(
    { ...board, generationId: 'signalonly',
      featured12: { slips: [basket] } }, records).ok, false);
});

test('structural rereview2 confusable leg earns no receipt', () => {
  const row = { key: 'singles_basket', name: 'Singles Basket',
    row_id: 'featured12_singles_basket', section: 'featured12',
    slot: 2, source_key: 'singles_basket',
    type: 'individual_codes', status: 'BOOKED', code: 'TEST09',
    booking_codes: ['TEST09', 'TEST99'],
    legs: [
      { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
        bookie_odds: 1.8 },
      { fixture: '\u0422\u0415ST99 v Chelsea',
        market: 'Over 1.5', bookie_odds: 1.8 }] };
  const records = [
    { category: 'steady_2', code: 'RETNXD',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket', code: 'TEST09',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket_2', code: 'TEST99',
      generation_id: 'signalonly', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(
    { ...board, generationId: 'signalonly',
      featured12: { slips: [row] } }, records).ok, false);
});

test('structural rereview4 fold leg earns no receipt', () => {
  const records = [
    { category: 'steady_2', code: 'RETNXD',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket', code: 'TEST09',
      generation_id: 'signalonly', booking_reload_exact: true },
    { category: 'featured12:singles_basket_2', code: 'TEST99',
      generation_id: 'signalonly', booking_reload_exact: true }];
  for (const fixture of ['\u1d1b\u1d07\ua731\u1d1b99 v Chelsea',
    'TEST\u0669\u0669 v Chelsea',
    '\u{1f1f9}\u{1f1ea}\u{1f1f8}\u{1f1f9}99 v Chelsea',
    'TEST\ufe0f99 v Chelsea']) {
    const row = { key: 'singles_basket', name: 'Singles Basket',
      row_id: 'featured12_singles_basket', section: 'featured12',
      slot: 2, source_key: 'singles_basket',
      type: 'individual_codes', status: 'BOOKED', code: 'TEST09',
      booking_codes: ['TEST09', 'TEST99'],
      legs: [
        { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
          bookie_odds: 1.8 },
        { fixture, market: 'Over 1.5', bookie_odds: 1.8 }] };
    assert.equal(produceBookingReceipts(
      { ...board, generationId: 'signalonly',
        featured12: { slips: [row] } }, records).ok, false, fixture);
  }
});
