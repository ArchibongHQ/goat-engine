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

test('nested forbidden identity earns no featured receipt', () => {
  for (const meta of [{ identity: 'slot12_pending_category' },
    { identity: 'external_dispatch' }, { channel: 'f33ling lucky' },
    { channel: 'feeling lucky'.replace('i', '\u0456') },
    { identity: 'named_exception' }, { channel: 'whats app only' }]) {
    const forged = {
      ...board, slips: [], board51: [],
      featured12: { slips: [
        { key: 'single_pick', status: 'BOOKED', code: 'ABC123', meta },
        { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
          code: null },
      ] },
    };
    const produced = produceBookingReceipts(forged, [{
      category: 'featured12:single_pick', code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
    }]);
    assert.equal(produced.ok, false, JSON.stringify(meta));
  }
});

test('type, status, category identity and hostile rows refuse', () => {
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const patch of [{ type: 'feeling_lucky' }, { type: 'slot12' },
    { type: 'slot12_pending_category' }, { status: 'feeling_lucky' },
    { meta: { channel: 'fee1ing lucky' } },
    { meta: { a: 'feel', b: 'ing lucky' } }]) {
    assert.equal(produceBookingReceipts(featuredRow(patch), reloadRow).ok,
      false, JSON.stringify(patch));
  }
  const adopted = { ...board,
    slips: [{ category: 'fee1ing_lucky', code: 'ABC123' }],
    board51: [], featured12: { slips: [] } };
  assert.equal(produceBookingReceipts(adopted, [{
    category: 'fee1ing_lucky', code: 'ABC123', generation_id: 'g1',
    booking_reload_exact: true }]).ok, false);
  const hostile = { ...board };
  Object.defineProperty(hostile, 'slips',
    { get() { throw new Error('boom'); } });
  assert.doesNotThrow(() => produceBookingReceipts(hostile, reload));
  assert.equal(produceBookingReceipts(hostile, reload).ok, false);
});

test('guidance, alias, generation and category identity refuse', () => {
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const patch of [
    { guidance: { channel: 'external dispatch' } },
    { guidance: { channel: 'fee11ng lucky only' } },
    { guidance: { feeling_lucky_whatsapp: 'x' } },
    { link: 'feeling lucky' }, { link: 'external dispatch' },
    { legs: [{ fixture: 'Feeling', market: 'Lucky' }] },
    { legs: [{ fixture: 'ABC', market: 'Over 1.5', specifier: 'DEF' }] },
  ]) {
    assert.equal(produceBookingReceipts(featuredRow(patch), reloadRow).ok,
      false, JSON.stringify(patch));
  }
  const gen = { ...featuredRow({}), generationId: 'feeling_lucky_whatsapp' };
  assert.equal(produceBookingReceipts(gen, reloadRow).ok, false);
  const adopted = { ...board,
    slips: [{ category: 'fee11ng lucky', code: 'TEST02' }],
    board51: [], featured12: { slips: [] } };
  const produced = produceBookingReceipts(adopted, [{
    category: 'fee11ng lucky', code: 'TEST02', generation_id: 'g1',
    booking_reload_exact: true }]);
  assert.equal(produced.ok, false);
  assert.notEqual(produced.reason, 'booking_receipts_incomplete');
});

test('split and drop-letter identity, date and selection refuse', () => {
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const patch of [
    { guidance: { a: 'feel', b: 'ing lucky' } },
    { guidance: { channel: 'feelin lucky' } },
    { guidance: { channel: '%66eeling lucky' } },
    { legs: [{ fixture: 'Arsenal v Chelsea',
      selection: 'Feeling Lucky WhatsApp' }] },
  ]) {
    assert.equal(produceBookingReceipts(featuredRow(patch), reloadRow).ok,
      false, JSON.stringify(patch));
  }
  for (const patch of [
    { generationId: 'feelin-lucky-2027' },
    { date: 'Feeling Lucky WhatsApp' },
  ]) {
    assert.equal(produceBookingReceipts(
      { ...featuredRow({}), ...patch }, reloadRow).ok, false,
    JSON.stringify(patch));
  }
  for (const category of ['feelin_lucky', 'watsapp']) {
    const adopted = { ...board,
      slips: [{ category, code: 'TEST02' }],
      board51: [], featured12: { slips: [] } };
    assert.equal(produceBookingReceipts(adopted, [{
      category, code: 'TEST02', generation_id: 'g1',
      booking_reload_exact: true }]).ok, false, category);
  }
});

test('impossible dates refuse, reason and basket handled', () => {
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const date of ['2027-13-01', '2027-00-10', '2027-01-00',
    '2027-02-30']) {
    assert.equal(produceBookingReceipts(
      { ...featuredRow({}), date }, reloadRow).ok, false, date);
  }
  assert.equal(produceBookingReceipts(
    featuredRow({ shortfall_reason: 'feeling lucky whatsapp TEST09' }),
    reloadRow).ok, false);
  assert.equal(produceBookingReceipts(
    featuredRow({ guidance: { a: 'feel', b: 'pool', c: 'ing' } }),
    reloadRow).ok, false);
});

test('review round 9 alias, basket, duplicate and date refuse', () => {
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const patch of [
    { guidance: { a: 12, b: 34, c: 56 } },
    { guidance: { XYZ: '789' } },
    { guidance: { TEST09: 'x' } },
    { guidance: { channel: 'feel today ing lucky' } },
    { guidance: { note: 'XYZ today 789' } },
    { shortfall_reason: 'XYZ 789' },
    { shortfall_reason: 'AB CD EF' },
    { legs: [{ fixture: 'TEST09 v Bolton', market: 'Over 1.5' }] },
    { legs: [{ fixture: 'Bolton v Oxford', market: 'Over 1.5', odds: 1.8,
      oracle_pick: { a: 'XYZ', b: '789' } }] },
  ]) {
    assert.equal(produceBookingReceipts(featuredRow(patch), reloadRow).ok,
      false, JSON.stringify(patch));
  }
  const honest = produceBookingReceipts(featuredRow({
    legs: [{ fixture: 'Bolton v Oxford', market: 'Over 1.5', odds: 1.8,
      oracle_pick: { market: 'Over 1.5', outcome: 'Over 1.5',
        prob: 0.7 } }],
  }), reloadRow);
  assert.equal(honest.ok, true);
  const basketBoard = {
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'singles_basket', status: 'BOOKED', code: 'ABC123',
        booking_codes: ['ABC123', 'TEST02', 'TEST03'],
        legs: [{ fixture: 'Bolton v Oxford', market: 'Over 1.5', odds: 1.8 },
          { fixture: 'Hull v York', market: 'Over 1.5', odds: 1.8 },
          { fixture: 'Bari v Como', market: 'Over 1.5', odds: 1.8 }] },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  };
  const basketReload = [
    ['featured12:singles_basket', 'ABC123'],
    ['featured12:singles_basket_2', 'TEST02'],
    ['featured12:singles_basket_3', 'TEST03'],
  ].map(([category, code]) => ({
    category, code, generation_id: 'g1', booking_reload_exact: true,
  }));
  const basket = produceBookingReceipts(basketBoard, basketReload);
  assert.equal(basket.ok, true, JSON.stringify(basket));
  assert.equal(basket.artefact.receipts.length, 3);
  const dupBoard = {
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'EMPTY', code: null, legs: [] },
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123',
        legs: [] },
    ] },
  };
  assert.equal(produceBookingReceipts(dupBoard, reloadRow).ok, false);
  assert.equal(produceBookingReceipts(
    { ...featuredRow({}), date: '0000-01-01' }, reloadRow).ok, false);
});

test('review round 10 camel basket and nested honest legs', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', specifier: '1.5', bookie_odds: 1.8 };
  const basketBoard = { ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'singles_basket', status: 'BOOKED', code: 'ABC123',
        bookingCodes: ['ABC123', 'TEST02', 'TEST03'],
        legs: [leg, leg, leg] },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] } };
  const basketReload = [
    ['featured12:singles_basket', 'ABC123'],
    ['featured12:singles_basket_2', 'TEST02'],
    ['featured12:singles_basket_3', 'TEST03'],
  ].map(([category, code]) => ({
    category, code, generation_id: 'g1', booking_reload_exact: true,
  }));
  const basket = produceBookingReceipts(basketBoard, basketReload);
  assert.equal(basket.ok, true, JSON.stringify(basket));
  assert.equal(basket.artefact.receipts.length, 3);
  const featuredRow = (patch) => ({
    ...board, slips: [], board51: [],
    featured12: { slips: [
      { key: 'single_pick', status: 'BOOKED', code: 'ABC123', ...patch },
      { key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
        code: null },
    ] },
  });
  const reloadRow = [{
    category: 'featured12:single_pick', code: 'ABC123',
    generation_id: 'g1', booking_reload_exact: true,
  }];
  for (const extra of [
    { evidence_audit: { verdict: 'SUPPORTED' } },
    { engine_selfcheck: { evidence_audit: { verdict: 'SUPPORTED' } } },
    { reason: 'strong home form' },
    { repetition_rate: 0.2 },
  ]) {
    assert.equal(produceBookingReceipts(
      featuredRow({ legs: [{ ...leg, ...extra }] }), reloadRow).ok,
    true, JSON.stringify(extra));
  }
  for (const patch of [
    { legs: [{ ...leg,
      oracle_pick: { ...leg, fixture: 'Feel v Bolton' },
      goat_pick: { ...leg, fixture: 'ing Lucky v Oxford' } }] },
    { guidance: { singles_stake_pct: 987, accumulator_stake_pct: 654 },
      legs: [leg] },
    { legs: [{ ...leg, event_id: 'TEST09' }] },
    { legs: [{ ...leg, sharp_captured_at: 'XYZ market today 789' }] },
    { legs: [{ ...leg, fixture: 'ᖴᖽᖺᖽᖻ Lucky v Bolton' }] },
  ]) {
    assert.equal(produceBookingReceipts(
      featuredRow(patch), reloadRow).ok, false, JSON.stringify(patch));
  }
});

test('review round 11 admin duplicate basket structural', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', specifier: '1.5', odds: 1.8,
    evidence_audit: { verdict: 'SUPPORTED' } };
  const row = { key: 'single_pick', status: 'BOOKED', code: 'ABC123',
    legs: [leg] };
  const reversed = { legs: [{ evidence_audit: { verdict: 'SUPPORTED' },
    odds: 1.8, specifier: '1.5', outcome: 'Over 1.5',
    market: 'Over 1.5', fixture: 'Arsenal v Chelsea' }],
    code: 'ABC123', status: 'BOOKED', key: 'single_pick' };
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'ABC123', generation_id: 'g1', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(mk([row, reversed]),
    reloadRow).ok, true);
  const basket = { key: 'singles_basket', status: 'BOOKED',
    code: 'ABC123', booking_codes: ['ABC123', 'TEST02', 'TEST03'],
    legs: [leg] };
  assert.equal(produceBookingReceipts(mk([basket]), reloadRow).ok,
    false);
  for (const patch of [
    { booking_codes: ['ABC123'],
      bookingCodes: ['ABC123', 'TEST02'], legs: [leg] },
    { presentation_html: 'TEST09', legs: [leg] },
    { note: 'BOLTON', legs: [leg] },
    { booking_link: 'https://x.example/TEST09', legs: [leg] },
    { legs: [{ ...leg, confidence: 'ABC123' }] },
  ]) {
    assert.equal(produceBookingReceipts(
      mk([{ ...row, ...patch }]), reloadRow).ok, false,
    JSON.stringify(patch));
  }
});

test('review round 12 admin valid legs structural honest clubs', () => {
  const leg = { fixture: 'FC Schalke 04 v Hannover 96',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8 };
  const row = { key: 'single_pick', status: 'BOOKED', code: 'ABC123',
    legs: [leg] };
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'ABC123', generation_id: 'g1', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(mk([row]), reloadRow).ok, true);
  for (const patch of [
    { legs: [] }, { legs: [{}] },
    { presentation_html: 'TEST09', legs: [leg] },
    { source_key: 123456, legs: [leg] },
    { legs: [{ ...leg, data_tier: 'test09' }] },
    { joint_hit_prob: 123456, legs: [leg] },
  ]) {
    assert.equal(produceBookingReceipts(
      mk([{ ...row, ...patch }]), reloadRow).ok, false,
    JSON.stringify(patch));
  }
  const basket = { key: 'singles_basket', status: 'BOOKED',
    code: 'ABC123', booking_codes: ['ABC123', 'TEST02'],
    legs: [{}, {}] };
  assert.equal(produceBookingReceipts(mk([basket]), reloadRow).ok,
    false);
});

test('round13 admin honest clubs and known-field escapes', () => {
  const leg = (over = {}) => ({ fixture: 'KAA Gent v RSC Anderlecht',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1', booking_reload_exact: true }];
  for (const fixture of ['KAA Gent v RSC Anderlecht',
      '1. FC Köln v 1. FSV Mainz 05', 'Arsenal U21 v Chelsea U21']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ fixture })] })]), reloadRow).ok, true, fixture);
  }
  for (const data_tier of ['te-st09', 'test 09', 'xtest09', 'test09x']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ data_tier })] })]), reloadRow).ok, false, data_tier);
  }
  for (const field of ['p_win', 'raw_prob', 'implied_probability',
      'confidence_calibrated', 'p_model_pct', 'weaker_engine_prob',
      'fair_odds', 'coherence_gap', 'story_strength', 'data_completeness',
      'xg_sample_matches', 'league_over15_rate', 'repetition_rate',
      'historical_repetition_frequency']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ [field]: 123456 })] })]), reloadRow).ok, false, field);
  }
  assert.equal(produceBookingReceipts(mk([row({
    guidance: { bonus_adjusted_ev: 123456 } })]), reloadRow).ok, false);
  assert.equal(produceBookingReceipts(mk([row({ section: 123456 })]),
    reloadRow).ok, false);
  assert.equal(produceBookingReceipts(
    mk([row({ legs: [leg({ event_id: 123456 })] })]), reloadRow).ok, false);
});

test('round14 admin basket served legs presentation identity', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8 };
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloads = [
    { category: 'featured12:singles_basket', code: 'TEST09',
      generation_id: 'g1', booking_reload_exact: true },
    { category: 'featured12:singles_basket_2', code: 'TEST08',
      generation_id: 'g1', booking_reload_exact: true }];
  for (const badLeg of [
      { fixture: 'evil.example v Bolton', market: 'Over 1.5', odds: 1.8 },
      { fixture: ' ', market: ' ', odds: 1.8 }]) {
    assert.equal(produceBookingReceipts(mk([{ key: 'singles_basket',
      status: 'BOOKED', code: 'TEST09',
      booking_codes: ['TEST09', 'TEST08'], legs: [leg, badLeg] }]),
      reloads).ok, false);
  }
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg], ...over });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const over of [{ presentation_html: 123456 },
      { presentation_html: '&#84;EST09' },
      { joint_hit_prob: '123 456' }, { section: true },
      { name: 123456 }, { channel: 123456 },
      { legs: [{ ...leg, goat_tier_preference: 123456 }] },
      { combined_odds: -123456 }]) {
    assert.equal(produceBookingReceipts(mk([row(over)]), reloadRow).ok,
      false, JSON.stringify(over));
  }
});

test('round15 admin padded known codes and honest clubs', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const fixture of ['PSV Eindhoven v AFC Ajax',
      'AFC Bournemouth v Brighton and Hove Albion',
      'FC København v Brøndby IF', 'PFC Ludogorets v PFC CSKA Sofia',
      'FK Partizan v FK Crvena zvezda', 'FC Zenit v PFC CSKA Moscow',
      'Al Ahly v Zamalek SC', 'Legia Warszawa v Lech Poznań']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ fixture })] })]), reloadRow).ok, true, fixture);
  }
  for (const data_tier of ['xxtest09x', 'test09xxx', 'xxxtest09',
      'xxx-test-09', 'test09 test09', 'xABCDEFx', 'xxABCDEF',
      '123 456', '123-456']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ data_tier })] })]), reloadRow).ok, false, data_tier);
  }
  for (const field of ['family', 'xg_source', 'level', 'audit_status']) {
    assert.equal(produceBookingReceipts(
      mk([row({ legs: [leg({ [field]: 'xxtest09x' })] })]),
      reloadRow).ok, false, field);
  }
  for (const field of ['channel', 'source']) {
    assert.equal(produceBookingReceipts(
      mk([row({ [field]: 'xxtest09x' })]), reloadRow).ok, false, field);
  }
  assert.equal(produceBookingReceipts(
    mk([row({ legs: [leg({ p_win: '123 456' })] })]), reloadRow).ok, false);
});

test('round16 admin basket spaced domain entity duplicate identity', () => {
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8 };
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloads = [
    { category: 'featured12:singles_basket', code: 'TEST09',
      generation_id: 'g1', booking_reload_exact: true },
    { category: 'featured12:singles_basket_2', code: 'TEST08',
      generation_id: 'g1', booking_reload_exact: true }];
  for (const badLeg of [
      { ...leg, fixture: 'evil . example v Bolton' },
      { ...leg, market: 'evil . example' },
      { ...leg, fixture: 'evil%2eexample v Bolton' },
      { ...leg, market: 'evil%2eexample' }]) {
    assert.equal(produceBookingReceipts(mk([{ key: 'singles_basket',
      status: 'BOOKED', code: 'TEST09',
      booking_codes: ['TEST09', 'TEST08'], legs: [leg, badLeg] }]),
      reloads).ok, false, JSON.stringify(badLeg));
  }
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg], ...over });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  assert.equal(produceBookingReceipts(mk([row({
    presentation_html: '&#84EST09' })]), reloadRow).ok, false);
  for (const dup of [
      { row_id: 'featured12_single_pick' },
      { source_key: 'single_pick' },
      { name: 'Single Pick (Anchor)' },
      { id: 'single_pick' },
      { key: 'Single_Pick' },
      { category: 'featured12:single_pick' }]) {
    assert.equal(produceBookingReceipts(mk([row(),
      { ...dup, status: 'BOOKED', code: 'TEST08', legs: [leg] }]),
      reloadRow).ok, false, JSON.stringify(dup));
  }
});

test('round17 admin exempt fields scanned padded lowercase', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const field of ['narrative_summary', 'probability_label',
      'motivation_signal', 'devig_method', 'literal_tier', 'sharp_reason']) {
    for (const value of ['xxABC123x', 'ABC123xxx', 'xxABCDEFx',
        'ABCDEF united']) {
      assert.equal(produceBookingReceipts(mk([row({
        legs: [leg({ [field]: value })] })]), reloadRow).ok, false,
        field + ' ' + value);
    }
  }
  for (const field of ['shareCode', 'share_code', 'loadUrl', 'url',
      'link', 'href', 'sportybet_link', 'booking_link', 'share_url',
      'booking_url']) {
    assert.equal(produceBookingReceipts(mk([row({ [field]: 'xxABC123x' })]),
      reloadRow).ok, false, field);
  }
  for (const data_tier of ['ABCDEF united', 'united ABCDEF', 'xUNITEDx',
      'xxBOLTONxx', 'ABCDEF oracle', 'ABCDEF fotmob']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ data_tier })] })]), reloadRow).ok, false, data_tier);
  }
  for (const value of ['abcdefg', 'xabcdef', 'abcdefx', 'xxabcdef']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ family: value })] })]), reloadRow).ok, false, value);
    for (const field of ['channel', 'source']) {
      assert.equal(produceBookingReceipts(mk([row({ [field]: value })]),
        reloadRow).ok, false, field + ' ' + value);
    }
  }
});

test('round18 admin mixed title padded strict and link refused', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const field of ['family', 'channel', 'source', 'narrative_summary',
      'probability_label', 'motivation_signal', 'devig_method',
      'literal_tier', 'sharp_reason']) {
    for (const value of ['aBcDeFg', 'AbCdEfG', 'abcDEFg', 'ABCdefg',
        'xAbcdef', 'Abcdefx', 'Abcdefg']) {
      assert.equal(produceBookingReceipts(mk([row({
        legs: [leg({ [field]: value })] })]), reloadRow).ok, false,
        field + ' ' + value);
    }
  }
  for (const field of ['shareCode', 'share_code', 'loadUrl', 'load_url',
      'loadURL', 'url', 'link', 'href', 'sportybet_link', 'sportyBetLink',
      'sportybetLink', 'booking_link', 'share_url', 'booking_url']) {
    for (const value of ['Abcdefg', 'https://x.example/Abcdefg']) {
      assert.equal(produceBookingReceipts(mk([row({ [field]: value })]),
        reloadRow).ok, false, field + ' ' + value);
    }
  }
});

test('round19 admin honest narrative motivation sharp serve', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const honest = [
    ['narrative_summary', 'combined expected goals 2.5; expected goals '
      + 'source understat; historical repetition 80%; motivation '
      + 'Not publicly available'],
    ['motivation_signal', 'relegation battle'],
    ['motivation_signal', 'champions league race'],
    ['sharp_reason', 'SHARP_RECORD_MISSING'],
    ['sharp_reason', 'SHARP_PROVIDER_NOT_APPROVED'],
  ];
  for (const [field, value] of honest) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ [field]: value })] })]), reloadRow).ok, true,
      field + ' ' + value);
  }
});

test('round20 admin split padded strict and link refused', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const field of ['narrative_summary', 'family', 'channel', 'source',
      'sharp_reason', 'motivation_signal']) {
    for (const value of ['AB-CDEFG', 'ABC-DEFG', 'abc defg', 'ABC-DEFg']) {
      assert.equal(produceBookingReceipts(mk([row({
        legs: [leg({ [field]: value })] })]), reloadRow).ok, false,
        field + ' ' + value);
    }
  }
  for (const value of ['https://x.example/ABC-DEFg',
      'https://x.example/ABC_DEFG']) {
    assert.equal(produceBookingReceipts(mk([row({
      sportybet_link: value })]), reloadRow).ok, false, value);
  }
});

test('round21 admin link title six folded level senior', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const value of ['https://x.example/Abcdef',
      'https://x.example/?shareCode=Xyzabc', 'Abcdef-g', 'Abcdéfg',
      'Ａｂｃｄｅｆｇ', 'Abc\u200bdefg']) {
    assert.equal(produceBookingReceipts(mk([row({ link: value })]),
      reloadRow).ok, false, value);
  }
  for (const level of ['Senior', 'senior', 'Junior', 'junior']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ level })] })]), reloadRow).ok, true, level);
  }
});

test('round22 admin split exact link honest narrative', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const value of ['ABC-DEF', 'ABC/DEF', 'A-B-C-D-E-F',
      'https://x.example/ABC-DEF']) {
    assert.equal(produceBookingReceipts(mk([row({ link: value })]),
      reloadRow).ok, false, value);
  }
  const honest = [
    ['narrative_summary', 'combined expected goals 2.5; expected goals '
      + 'source understat; historical repetition 80%; motivation '
      + 'champions league race'],
    ['motivation_signal', 'promotion battle'],
    ['sharp_reason', 'SHARP_EVENT_MISMATCH'],
    ['sharp_reason', 'SHARP_PARTITION_INCOMPLETE'],
    ['sharp_reason', 'SHARP_AFTER_KICKOFF'],
  ];
  for (const [field, value] of honest) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ [field]: value })] })]), reloadRow).ok, true,
      field + ' ' + value);
  }
});

test('round23 admin padded outside home leg free suffix', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const field of ['provider', 'bookmaker', 'fixture', 'market',
      'outcome', 'selection', 'league', 'home', 'away']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ [field]: 'ABC-DEFG' })] })]), reloadRow).ok, false,
      field);
  }
  for (const field of ['narrative_summary', 'level']) {
    assert.equal(produceBookingReceipts(mk([row({
      [field]: 'ABC-DEFG' })]), reloadRow).ok, false, field);
  }
  for (const value of ['ABC-code', 'ABC-link', 'ABC-proof', 'XYZ-terms']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ narrative_summary: value })] })]), reloadRow).ok,
      false, value);
  }
  assert.equal(produceBookingReceipts(mk([row({
    link: 'https://x.example/ABC-code' })]), reloadRow).ok, false);
});

test('round24 admin padded date presentation positions', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const field of ['date', 'board_date', 'presentation_html',
      'audit_verdict', 'evidence_verdict', 'probability_label',
      'literal_tier', 'provider', 'bookmaker', 'home', 'away']) {
    assert.equal(produceBookingReceipts(mk([row({
      [field]: 'ABC-DEFG' })]), reloadRow).ok, false, 'top ' + field);
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ [field]: 'ABC-DEFG' })] })]), reloadRow).ok, false,
      'leg ' + field);
  }
  assert.equal(produceBookingReceipts(mk([row({ date: '2027-01-01' })]),
    reloadRow).ok, true);
});

test('round25 admin sharp fixture reasons split honest alias', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  for (const value of ['SHARP_FIXTURE_AMBIGUOUS',
      'SHARP_FIXTURE_NOT_FOUND']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ sharp_reason: value })] })]), reloadRow).ok, true,
      value);
  }
  for (const value of ['https://x.example/title-1',
      'https://x.example/race-ab', 'https://x.example/sharp-1',
      'https://x.example/event-1', 'https://x.example/after-1',
      'https://x.example/proof-1', 'https://x.example/bonus-1',
      'https://x.example/code-ab', 'https://x.example/link-ab',
      'https://x.example/title-ab12', 'https://x.example/event-xy99',
      'https://x.example/after-zz12']) {
    assert.equal(produceBookingReceipts(mk([row({ link: value })]),
      reloadRow).ok, false, value);
  }
  for (const value of ['title 1', 'title-ab12', 'sharp abcde',
      'event xy99', 'race ab', 'after zz12']) {
    assert.equal(produceBookingReceipts(mk([row({
      legs: [leg({ narrative_summary: value })] })]), reloadRow).ok,
      false, value);
  }
});

test('round26 admin nested padded three frag long suffix mls', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const container of ['sharp_record', 'arbiter_scores',
      'goal_verifier', 'evidence_audit', 'engine_selfcheck']) {
    for (const field of ['date', 'board_date', 'presentation_html',
        'home', 'away', 'provider', 'bookmaker']) {
      assert.equal(ok(row({ legs: [leg({
        [container]: { [field]: 'ABC-DEFG' } })] })), false,
        container + ' ' + field);
    }
  }
  for (const field of ['date', 'board_date', 'presentation_html',
      'home', 'away', 'provider', 'bookmaker']) {
    assert.equal(ok(row({ guidance: { [field]: 'ABC-DEFG' } })), false,
      'guidance ' + field);
  }
  assert.equal(ok(row({ legs: [leg({
    arbiter_scores: { parts: { date: 'ABC-DEFG' } } })] })), false);
  assert.equal(ok(row({ legs: [leg({
    sharp_record: { date: 'ABC', board_date: 'DEFG' } })] })), false);
  for (const value of ['AB-CD-EFG', 'ABC-DE-FG', 'AB-CDE-FG',
      'abc-de-fg', 'ABC-qualified', 'ABC-featured', 'ABC-single',
      'ABC-steady', 'ABC-basket', 'ABC-available', 'ABC-expected',
      'ABC-combined', 'ABC-motivation', 'ABC-publicly',
      'qualified-ABC', 'featured-ABC']) {
    assert.equal(ok(row({ legs: [leg({
      narrative_summary: value })] })), false, value);
  }
  assert.equal(ok(row({ legs: [leg({ provider: 'AB', bookmaker: 'CD',
    level: 'EFG' })] })), false);
  for (const fixture of ['Inter Miami v LA Galaxy',
      'New York City v New York Red Bulls',
      'San Jose Earthquakes v Portland Timbers',
      'Real Salt Lake v Colorado Rapids',
      'Nashville SC v Philadelphia Union']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), true, fixture);
  }
});

test('round27 admin long honest space fragment honest markets', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const [field, value] of [
      ['narrative_summary', 'fixture ab12'],
      ['sharp_reason', 'ambiguous xy99'],
      ['arbiter_reason', 'fixture 1'],
      ['fixture', 'Fixture AB12 v Chelsea'],
      ['market', 'Ambiguous XY99'],
      ['reason', 'fixture ab12'],
      ['family', 'missing ab12'],
      ['source', 'provider xy99']]) {
    assert.equal(ok(row({ legs: [leg({ [field]: value })] })), false,
      field + ' ' + value);
  }
  assert.equal(ok(row({ fixture: 'ab12' })), false);
  assert.equal(ok(row({ ambiguous: 'xy99' })), false);
  for (const [market, outcome] of [['Both Teams To Score', 'Yes'],
      ['Half Time/Full Time', 'Home/Home'], ['Win To Nil', 'Yes']]) {
    assert.equal(ok(row({ legs: [leg({ market, outcome })] })), true,
      market);
  }
  for (const reason of [
      'pool exhausted at 3 lawful legs, never padded',
      'pool exhausted at 12 lawful legs, never padded',
      'live rebind left 3 lawful legs below target 5']) {
    assert.equal(ok(row({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason })), true, reason);
  }
});

test('round28 admin title suffix long suffix honest clubs', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Abc-Home', 'Abc-Away', 'Abc-Draw', 'Abc-Over',
        'Abc-Under', 'Abc-Clean', 'Abc-Goals', 'Home-Abcd', 'ABC-Code',
        'ABC-Empty', 'ABC-Today', 'ABC-Proof', 'ABC-Race', 'ABC-Title',
        'ABC-Sharp', 'Code-Abcd', 'ABC-West', 'ABC-Abcdefg',
        'abc-defghij']) {
      assert.equal(ok(row({ legs: [leg({ [field]: value })] })), false,
        field + ' ' + value);
    }
  }
  assert.equal(ok(row({ legs: [leg({ kickoff: 'ABC-DEFG' })] })), false);
  for (const fixture of ['Bodo Glimt v Molde', 'Young Boys v Basel',
      'Rapid Wien v Salzburg', 'Celta Vigo v Girona',
      'Celta Vigo v Real Betis', 'Brest v Reims', 'PAOK v Aris',
      'Molde v Brann', 'Paris FC v Laval', 'Jong PSV v Ajax',
      'Man United v Man City']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), true, fixture);
  }
  assert.equal(ok(row({ legs: [leg({
    market: 'Shots On Target' })] })), true);
  assert.equal(ok(row({ legs: [leg({ league: 'Super Lig' })] })), true);
  assert.equal(ok(row({ generation_id: 'g1' })), true);
  assert.equal(ok(row({ kickoff: '2027-01-01T20:00:00+01:00' })), true);
});

test('round29 admin honest token fragment folded key bounds', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const [market, outcome] of [
      ['Both Teams To Score ab12', 'Yes'],
      ['Half Time/Full Time ab12', 'Home/Home'],
      ['Win To Nil ab12', 'Yes'],
      ['Over 12.34', 'Over 12.34']]) {
    assert.equal(ok(row({ legs: [leg({ market, outcome })] })), false,
      market);
  }
  assert.equal(ok(row({ legs: [leg({
    fixture: 'Arsenal ab12 v Chelsea' })] })), false);
  assert.equal(ok(row({ 'fixturé': 'ab12' })), false);
  assert.equal(ok(row({ guidance: { fixture_ab12: 1 } })), false);
  for (const value of ['fixture a', 'fixture 1234', 'fixture 12.34']) {
    assert.equal(ok(row({ legs: [leg({
      narrative_summary: value })] })), false, value);
  }
  for (const reason of [
      'pool exhausted at 123456 lawful legs, never padded',
      'live rebind left 123456 lawful legs below target 654321']) {
    assert.equal(ok(row({ status: 'SHORT_SHIPPED',
      shortfall_reason: reason })), false, reason);
  }
  assert.equal(ok(row({ legs: [leg({ market: 'Over 10.5',
    outcome: 'Over 10.5' })] })), true);
});

test('round30 admin separator pair generation shape', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Abc/Home', 'Abc Home', 'AbcHome', 'HomeAbcd',
        'ABC/Code', 'ABC Code', 'ABCCode', 'CodeAbcd', 'ABC/Abcdefg',
        'ABC Abcdefg', 'ABCAbcdefg', 'abcDefghij', 'Abc/Bodo',
        'Abc Bodo', 'AbcBodo', 'XYZ Bodo', 'XYZBodo', 'BodoXYZ',
        'PaokXYZ', 'XYZPaok', 'SuperXYZ', 'ShotsXYZ', 'Bodo 123',
        'Abc Glimt', 'AbcGlimt', 'GlimtAbc']) {
      assert.equal(ok(row({ legs: [leg({ [field]: value })] })), false,
        field + ' ' + value);
    }
  }
  for (const field of ['home', 'league']) {
    for (const value of ['Abc.Home', 'ABC.Code', 'ABC.Abcdefg',
        'abc.defghij', 'Abc.Bodo', 'Bodo.Abc']) {
      assert.equal(ok(row({ legs: [leg({ [field]: value })] })), false,
        field + ' ' + value);
    }
  }
  for (const value of ['gTEST123', 'g1TEST123', 'gen-TEST123',
      'g1-TEST123', 'Abc-Home', 'TEST123']) {
    assert.equal(ok(row({ generation_id: value })), false, value);
    assert.equal(ok(row({ generationId: value })), false, value);
  }
  assert.equal(ok(row({
    generation_id: '2027-01-01-early-222846-5e7e7bff' })), true);
});

test('round31 admin digit sequence lowercase key youth', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const market of ['Over 1.234', 'Over 12.3', 'Over 123.4',
      'Over 1.23', 'Over 0.1234', 'Over 1,234', 'Over 12,34',
      'Over 1:234', 'Over 1-234', 'Over 1/234', 'Over 1_234',
      'Over 1.2345', 'Over 1234.5', 'Over 10.55',
      'anytime goalscorer ab12']) {
    assert.equal(ok(row({ legs: [leg({ market,
      outcome: market })] })), false, market);
  }
  assert.equal(ok(row({ legs: [leg({
    fixture: 'arsenal ab12 v chelsea' })] })), false);
  for (const value of ['fixture 1.234', 'fixture and 1.234',
      'fixture and 12.34']) {
    assert.equal(ok(row({ legs: [leg({
      narrative_summary: value })] })), false, value);
  }
  for (const patch of [{ fixture: 'a' }, { fixture: '12' },
      { fixture: '1234' }, { fixture: 1234 }, { 'fixturé': 'a' },
      { 'fixturé': '12' }, { 'fixturé': 1234 },
      { guidance: { fixture: 'a' } }, { guidance: { fixture: '12' } },
      { guidance: { fixture: 1234 } }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  for (const market of ['Over 10.5', 'Over 2.75', 'Over 0.5',
      'Asian Handicap -0.25', 'Asian Handicap +1.25',
      '1st Half Over 0.5', 'Corners Over 10.5']) {
    assert.equal(ok(row({ legs: [leg({ market,
      outcome: market })] })), true, market);
  }
  for (const fixture of ['Arsenal U15 v Chelsea U15',
      'Arsenal U16 v Chelsea U16', 'Arsenal U17 v Chelsea U17',
      'Arsenal U22 v Chelsea U22', 'Arsenal U24 v Chelsea U24',
      'Bayer 04 Leverkusen v Borussia Dortmund',
      'Schalke 04 v Hannover 96']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), true, fixture);
  }
  for (const value of ['win probability 62.5 percent',
      'win probability 62.50 percent', 'stepped to 1.19 today',
      'odds 1.40 today']) {
    assert.equal(ok(row({ legs: [leg({
      narrative_summary: value })] })), true, value);
  }
});

test('round32 admin honest clubs leagues markets generation', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;

  for (const fixture of ['Al-Ahli v Al-Nassr', 'Al-Hilal v Al-Ittihad', 'Al-Sadd v Al-Duhail', 'Al-Fayha v Al-Okhdood', 'Sint-Truiden v Genk', 'Lausanne-Sport v Servette', 'Torpedo-BelAZ Zhodino v Dinamo Minsk', 'Araz-Naxcivan v Qarabag', 'Weston-super-Mare v Bath City', 'FC St Pauli v Hamburger SV', 'Casa Pia v Rio Ave', 'Sao Paulo v Corinthians', 'Boca Juniors v River Plate', 'Cork City v Derry City', 'Remo Stars v Shooting Stars', 'Raja Casablanca v Wydad Casablanca', 'LA Galaxy v LAFC', 'Chicago Fire v Columbus Crew', 'Perth Glory v Adelaide United', 'Mohun Bagan v East Bengal', 'The New Saints v Connah\'s Quay Nomads', 'HJK Helsinki v KuPS Kuopio', 'FCSB v CFR Cluj']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), true, fixture);
  }
  for (const league of ['UEFA Champions League', 'CAF Champions League', 'AFC Champions League Elite', 'Saudi Pro League', 'Qatar Stars League', 'UAE Pro League', 'League One', 'J1 League', 'A-League Men', 'UEFA Europa League', 'Premier League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
  for (const market of ['Goal Range 2-3', 'Odd/Even', 'Throw-ins Over 30.5', 'Fouls Over 20.5', 'Goal Kicks Over 12.5', 'Offsides Over 2.5']) {
    assert.equal(ok(row({ legs: [leg({ market, outcome: market })] })), true, market);
  }
  const narrative = 'combined expected goals 2.85; expected goals source fotmob; historical repetition 62%; motivation Not publicly available';
  assert.equal(ok(row({ legs: [leg({ narrative_summary: narrative })] })), true);
  for (const kickoff of ['2027-01-01T20:00:00.123Z', '2027-01-01T20:00:00.123456+01:00']) {
    assert.equal(ok(row({ legs: [leg({ kickoff })] })), true, kickoff);
    assert.equal(ok(row({ kickoff })), true, kickoff);
  }
  for (const value of ['g1', '2027-01-01-early-222846-5e7e7bff', 'gen-20270101-0500']) {
    assert.equal(ok(row({ generation_id: value })), true, value);
  }
  for (const field of ['fixture', 'home', 'market', 'league']) {
    for (const value of ['Xyzabc-Home', 'Home-Xyzabc', 'Xyzabc Home']) {
      assert.equal(ok(row({ legs: [leg({ [field]: value })] })), false, field + ' ' + value);
    }
  }
  for (const value of ['ABC-DEFG', 'ABC DEFG', 'ABC.DEFG', 'Xyzabc-Home']) {
    assert.equal(ok(row({ generation_id: value })), false, value);
    assert.equal(ok(row({ generationId: value })), false, value);
  }
});

test('round33 separator fragment known nested keys receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const market of ['Over 12+34', 'Over 12..34', 'Over 12 . 34',
      '1st ab12', 'Over 1.5 ab12', 'ab 123']) {
    assert.equal(ok(row({ legs: [leg({ market, outcome: market })] })),
      false, market);
  }
  for (const patch of [
      { legs: [leg({ narrative_summary: '12 and 34' })] },
      { legs: [leg({ family: 'ab12' })] },
      { family: 'ab12' }, { fixture_: 'ab12' },
      { guidance: { market: 'a' } },
      { legs: [leg({ sharp_record: { x: 'ab12' } })] },
      { href: 'https://evil.example/ab12' }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  assert.equal(ok(row({ legs: [leg({
    narrative_summary: 'season 2026-27 form' })] })), true);
  assert.equal(ok(row({ legs: [leg({
    fixture: 'B36 Torshavn v HB Torshavn' })] })), true);
});

test('round34 compound list ordinal youth dates time receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ guidance: { probability_summary: ['f'] } })), false);
  assert.equal(ok(row({ legs: [leg({ market: 'Over 12th goals',
    outcome: 'Over 12th goals' })] })), false);
  assert.equal(ok(row({ legs: [leg({
    fixture: 'Arsenal Under-13 v Chelsea Under-13' })] })), true);
  assert.equal(ok(row({ legs: [leg({
    fixture: 'Arsenal v Chelsea 20:45' })] })), true);
});

test('round35 digit scripts boolean link clubs fair receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ legs: [leg({
    market: 'Over \u0661\u0662+\u0663\u0664',
    outcome: 'Over \u0661\u0662+\u0663\u0664' })] })), false);
  assert.equal(ok(row({ family: true })), false);
  assert.equal(ok(row({ url: '12/34' })), false);
  assert.equal(ok(row({ url: 1234 })), false);
  assert.equal(ok(row({ legs: [leg({
    fixture: 'Sporting CP v SL Benfica' })] })), true);
  assert.equal(ok(row({ legs: [leg({
    narrative_summary: 'fair value today' })] })), true);
});

test('round36 alias specifier hostile honest prose receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ bookingCode: 'ab12' })), false);
  assert.equal(ok(row({ legs: [leg({ specifier: 'ab',
    outcome: 'Over 12' })] })), false);
  assert.equal(ok(row({ family: NaN })), false);
  assert.equal(ok(row({ family: new Date(0) })), false);
  assert.equal(ok(row({ legs: [leg({
    narrative_summary: 'season 2026-2027 form' })] })), true);
});

test('round37 neighbours receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ guidance: { x: [true] } })), false);
  assert.equal(ok(row({ generation_id: 'gen-ab12' })), false);
  assert.equal(ok(row({ legs: [leg(), ['ab12']] })), false);
  assert.equal(ok(row({ section: 'featured12 ' })), false);
  assert.equal(ok(row({ legs: [leg({
    narrative_summary: 'won 3-1 today' })] })), true);
});

test('round38 specifier shapes receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ legs: [leg({ specifier: 12 })] })), false);
  assert.equal(ok(row({ legs: [leg({
    specifier: 'total=123456' })] })), false);
  assert.equal(ok(row({ legs: [leg({
    specifier: 'hcp=123456' })] })), false);
  assert.equal(ok(row({ legs: [leg({ specifier: 'hcp=0:1' })] })), true);
  assert.equal(ok(row({ legs: [leg({ specifier: 'hcp=1:0' })] })), true);
  assert.equal(ok(row({ legs: [leg({ specifier: 'total=1.5' })] })), true);
  assert.equal(ok(row({ legs: [leg({
    narrative_summary: 'form WWDLW today' })] })), true);
});

test('round39 generation pair filler receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ generation_id: 'xyz-123' })), false);
  for (const generation of ['123-xyz', '123-abc', '12-xyz', '1234-xyz',
      '123-xy', '123_xyz', '123.xyz', 'xyz-v-123', 'xyz-x-123',
      '123-v-xyz', '123-vs-xyz', 'xyz-versus-123']) {
    assert.equal(ok(row({ generation_id: generation })), false,
      generation);
  }
  assert.equal(ok(row({ legs: [leg({ fixture: 'Abc v Home' })] })), false);
  assert.equal(ok(row({ legs: [leg({ reason: 'Abc Home' })] })), false);
  assert.equal(ok(row({ generation_id: 'g1' })), true);
});

test('round40 league digits cross segment receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick', code: 'TEST09',
    generation_id: 'g1', booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ legs: [leg({ league: 'L10' })] })), true);
  assert.equal(ok(row({ legs: [leg({ league: 'Named' }),
    leg({ league: 'Exception' })] })), false);
  assert.equal(ok(row({ legs: [leg({ fixture: 'Whats v Chelsea' }),
    leg({ fixture: 'App v Chelsea' })] })), false);
});

test('round41 cross row identity fragments receipts', () => {
  const leg = (fixture) => ({ fixture, market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8 });
  const row = (key, code, fixture) => ({ key, status: 'BOOKED',
    code, legs: [leg(fixture)] });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloads = [
    { category: 'featured12:single_pick', code: 'TEST09',
      generation_id: 'g1', booking_reload_exact: true },
    { category: 'featured12:double_pick', code: 'TEST66',
      generation_id: 'g1', booking_reload_exact: true }];
  for (const [first, second] of [['Whats', 'App'], ['Slot', 'Twelve'],
      ['Named', 'Exception'], ['External', 'Dispatch'],
      ['Feeling', 'Lucky']]) {
    assert.equal(produceBookingReceipts(mk([
      row('single_pick', 'TEST09', first + ' v Chelsea'),
      row('double_pick', 'TEST66', second + ' v Chelsea')]),
    reloads).ok, false, first + '|' + second);
  }
});

test('round42 honest numeric leg and fragment gaps receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ legs: [leg({ fixture: 'A12 v B12',
    league: 'L22', market: 'Over/Under', outcome: 'Over 1.5',
    bookie_odds: 1.5, model_prob: 0.72,
    sharp_record: { event_id: 'sr:match:12', provider: 'oddspapi',
      bookmaker: 'pinnacle', market: 'Over/Under', specifier: '',
      outcomes: { 'Over 1.5': 1.45, Other: 2.8 } } })] })), true);
  for (const patch of [
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Named v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ fixture: 'Feel v Chelsea' }),
        leg({ fixture: 'Lucky v Chelsea' })] },
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Ap v Chelsea' })] },
      { legs: [leg({ league: 'External' }),
        leg({ league: 'Dispatc' })] },
      { legs: [leg({ league: 'League 1000' })] }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  for (const league of ['Tier 10', 'Level 10', 'League-10']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
});

test('round43 finer splits and generation fillers receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const patch of [
      { legs: [leg({ fixture: 'Feel v Chelsea' }),
        leg({ fixture: 'Inglucky v Chelsea' })] },
      { legs: [leg({ fixture: 'Feelingluck v Chelsea' }),
        leg({ fixture: 'Y v Chelsea' })] },
      { legs: [leg({ fixture: 'Slo v Chelsea' }),
        leg({ fixture: 'Ttwelve v Chelsea' })] },
      { legs: [leg({ fixture: 'Namedexcep v Chelsea' }),
        leg({ fixture: 'Tion v Chelsea' })] },
      { legs: [leg({ fixture: 'Externaldis v Chelsea' }),
        leg({ fixture: 'Patch v Chelsea' })] },
      { legs: [leg({ fixture: 'Whaats v Chelsea' }),
        leg({ fixture: 'App v Chelsea' })] },
      { legs: [leg({ fixture: 'Whats v Chelsea' }),
        leg({ fixture: 'Appp v Chelsea' })] },
      { generation_id: 'xyz-gen-123' },
      { generation_id: 'xyz-a-123' },
      { generation_id: 'xyz-1-123' }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  assert.equal(ok(row({ generation_id: 'gen-20270101-0500' })), true);
});

test('round44 honest league abbreviations receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const league of ['MLS', 'USA MLS', 'NWSL', 'USL',
      'USL Championship', 'EPL', 'NPFL', 'Nigeria NPFL', 'NPFL U19',
      'FA Cup', 'FA WSL', 'WSL', 'SPL', 'SPFL', 'NNL', 'GPL',
      'PSL', 'ISL', 'CSL', 'CPL', 'CONCACAF Champions Cup',
      'Liga MX', 'LaLiga2', 'K-League', 'J-League',
      'LOI Premier Division', 'EURO 2028', 'AFCON', 'WAFCON',
      'UCL', 'UEL', 'UECL', 'UYL', 'UWCL', 'KPL', 'COSAFA Cup',
      'FIFA World Cup', 'MLS Next Pro', 'LigaMX', 'I-League',
      'KNVB Beker', 'EFL Championship']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
  for (const patch of [
      { legs: [leg({ league: 'XYZ' })] },
      { legs: [leg({ league: 'XYZ Cup' })] },
      { legs: [leg({ league: 'MLS XYZ' })] },
      { legs: [leg({ league: 'Abc Cup' })] },
      { legs: [leg({ league: 'MLS 123' })] },
      { legs: [leg({ league: 'Whats App' })] },
      { legs: [leg({ league: 'MLS' })], note: '123' }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
});

test('round45 short splits repeats keys generation receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  const pair = (a, b) => ({ legs: [leg({ fixture: `${a} v Chelsea` }),
    leg({ fixture: `${b} v Chelsea` })] });
  for (const patch of [
      pair('F', 'Eelinglucky'), pair('Fe', 'Elinglucky'),
      pair('Na', 'Medexception'), pair('Namedexcepti', 'On'),
      pair('Ex', 'Ternaldispatch'), pair('Sl', 'Otttwelve'),
      pair('Whaaaats', 'App'), pair('Whats', 'Apppp'),
      pair('Slooot', 'Twelve'), pair('Slot', 'Tweeelve'),
      pair('Named', 'Exceptiooon'),
      { legs: [leg({ fixture: 'Fe v Chelsea' }),
        leg({ fixture: 'Eling v Chelsea' }),
        leg({ fixture: 'Lucky v Chelsea' })] },
      { legs: [leg({ sharp_odds: { Feel: 1.8 } }),
        leg({ sharp_odds: { Inglucky: 1.8 } })] },
      { legs: [leg({ sharp_market_odds: { Whats: 1.8 } }),
        leg({ sharp_market_odds: { App: 1.8 } })] },
      { generation_id: 'xyz-g1-123' },
      { generation_id: '123-g1-xyz' }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  assert.equal(ok(row({ legs: [leg({ league: 'MLS',
    sharp_odds: { 'Over 1.5': 1.8, Other: 2.1 } })],
    generation_id: 'g1' })), true);
});

test('round46 country code leagues receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const league of ['ENG Premier League', 'ESP LaLiga',
      'NGA NPFL', 'KOR K League 1', 'LaLiga', 'LaLiga EA Sports',
      'Sky Bet Championship', 'MTN8', 'WSL2', 'HNL', 'NB I',
      'FKF Premier League', 'Copa do Brasil', 'USA MLS', 'FA WSL',
      'MTN FA Cup', 'UEFA UCL']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
  for (const patch of [
      { legs: [leg({ league: 'W H A T S' }), leg({ league: 'A P P' })] },
      { legs: [leg({ league: 'T E S T 0 9' })] },
      { legs: [leg({ league: 'NG GH KE' })] },
      { legs: [leg({ league: 'MLS EPL' })] },
      { legs: [leg({ league: 'ENG' })] },
      { legs: [leg({ league: 'XYZ Cup' })] }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
});

test('round47 many piece splits receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  const pieces = (...words) => ({ legs: words.map((w) =>
    leg({ fixture: `${w} v Chelsea` })) });
  const filler = Array(11).fill('value').join(' ');
  const six = ['fe', 'el', 'in', 'gl', 'uc']
    .map((x) => `${x} ${filler}`).join(' ') + ' ky';
  for (const patch of [
      pieces('Fe', 'El', 'I', 'Nglucky'),
      pieces('Na', 'Med', 'Ex', 'Ception'),
      pieces('Fe', 'El', 'In', 'Gl', 'Uc', 'Ky'),
      { generation_id: six }]) {
    assert.equal(ok(row(patch)), false, JSON.stringify(patch));
  }
  assert.equal(ok(row({ legs: [leg({
    fixture: 'Deportivo de La Coruna v Chelsea' })] })), true);
});

test('round48 league joins and honest names receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8, ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const league of ['NWFL', 'NWFL Premiership', 'NWFL Championship', 'NWFL Nationwide League', 'SWPL', 'SWPL 2', 'SWPL1', 'FA WNL', 'WNL Premier Division', 'Liga BPI', 'MLS NEXT', 'JD Cymru Premier', 'JD Cymru North', 'JD Cymru South', 'JD Welsh Cup', 'PKO BP Ekstraklasa', 'OTP Bank Liga', 'Ligue 2 BKT', 'Serie BKT', 'ABC Motsepe League', 'SuperSport HNL', 'VBET UPL', 'FNB Premiership', 'Nathaniel MG Cup', 'FAW Welsh Cup', 'Taça da Liga', 'ÖFB-Cup', 'ÖFB Cup', 'ÖFB Jugendliga', 'FNL', 'Liga II', 'Liga III', 'League1 Ontario', 'League1 BC', 'League1 Alberta', 'NPL NSW', 'NM Cup', 'NM Cupen', 'Première ligue de soccer du Québec', 'Primera División de El Salvador', 'ENG Premier League 2026/27', "FRA Ligue 1 McDonald's", 'WAL JD Cymru Premier', 'ENG Premier League', 'NGA NPFL', 'USA MLS', 'FA WSL', 'UEFA UCL', 'MTN FA Cup', 'LaLiga EA Sports']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
  for (const league of ['eng esp ger League', 'Eng Esp Ger League', 'ENG esp GER League', 'mls epl npfl League', 'ng gh ke League', 'ENG ESP League', 'mls epl League', 'SKY EA League', 'MLS1 EPL2', 'MLS1 EPL2 NPFL3 League', 'WSL2 MTN8 NB1 League', 'SKY1 EA2 WC3 League', 'sky ea wc League', 'obos sse sky League', 'FA EPL', 'UEFA MLS', 'CAF WSL', 'FIFA NPFL', 'NGA EPL', 'ENG MLS', 'USA EPL', 'Share Code League', 'Sporty Bet League', 'T1 E2 S3 T4 League', 'WhatsApp League', 'WhatsApp', 'FeelingLucky League', 'MLS EPL Cup', 'ENG ESP Premier League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
});

test('round49 reversed split caps club abbreviations receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  assert.equal(ok(row({ narrative_summary: 'cky lu' })), true);
  const reversed = produceBookingReceipts(mk([
    row({ narrative_summary: 'cky lu' }),
    row({ key: 'double_pick', code: 'TEST66',
      narrative_summary: 'ing el fe' })]), [
    ...reloadRow,
    { category: 'featured12:double_pick', code: 'TEST66',
      generation_id: 'g1', booking_reload_exact: true }]);
  assert.equal(reversed.ok, false);
  assert.equal(ok(row({
    generation_id: Array(201).fill('el').join(' ') })), false);
  for (const [fixture, league] of [
      ['De Graafschap v ADO Den Haag', 'NED Eerste Divisie'],
      ['El Nacional v LDU Quito', 'ECU Liga Pro'],
      ['Ulsan HD v Jeonbuk Hyundai', 'KOR K League 1'],
      ['Crvena Zvezda v Partizan', 'SRB SuperLiga']]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      true, fixture);
  }
});

test('round50 sharecode invisible honest leagues receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const league of ["RSA Betway Premiership", "RSA MTN8", "GHA BetPawa Premier League", "ZAM MTN Super League", "TAN NBC Premier League", "UGA StarTimes Uganda Premier League", "POL PKO BP Ekstraklasa", "SWE OBOS Damallsvenskan", "ITA Serie A eBay", "ALG Ligue 1", "ALG Ligue Professionnelle 1", "AGO Girabola", "JPN J1 League", "JPN J2 League", "JPN J1", "JPN WE League", "KOR WK League", "ECU LigaPro", "PAN LPF", "DOM LDF", "TRI TT Premier Football League", "SCO FA Cup", "Serie A 2025-2026", "Bundesliga 2025/2026", "Premier League 2025-2026", "LaLiga 2025-2026", "2025-2026 Premier League", "Türkiye Kupası", "Ziraat Türkiye Kupası", "RSA ABC Motsepe League"]) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true,
      league);
  }
  for (const league of ["ENG​ESP League", "ENG‌ESP League", "ENG‍ESP League", "ENG⁠ESP League", "ENG­ESP League", "ENG﻿ESP League", "MLS​EPL League", "Share​Codee League", "ShareCodee League", "SportyBett League", "ShareCodeLeague", "Share Codee League", "Sportyy Bet League", "ShareCodex League", "ShareCod League", "ShareCodes League", "SportyBetx League", "SportyBets League", "Share Codex League", "Sporty Betx League", "Sharee Code League", "Sporty Bett League", "QWERTY ASDF League", "QWERTY ASDFGH League", "ASDF QWER League", "USA Foo MLS", "ESP Foo LaLiga Bar EA"]) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false,
      league);
  }
  for (const field of ['home', 'away']) {
    for (const value of ['ShareCode', 'SportyBet']) {
      assert.equal(ok(row({ legs: [leg({ [field]: value })] })),
        false, field + ' ' + value);
    }
  }
  assert.equal(ok(row({ legs: [
    leg({ sharp_odds: { Share: 1.8 } }),
    leg({ fixture: 'Liverpool v Everton',
      sharp_odds: { Code: 1.9 } })] })), false);
  for (const [a, b] of [['Share', 'Code League'],
      ['Sporty', 'Bet League']]) {
    const out = produceBookingReceipts(mk([
      row({ legs: [leg({ league: a })] }),
      row({ key: 'double_pick', code: 'TEST66',
        legs: [leg({ league: b })] })]), [
      ...reloadRow,
      { category: 'featured12:double_pick', code: 'TEST66',
        generation_id: 'g1', booking_reload_exact: true }]);
    assert.equal(out.ok, false, a + ' ' + b);
  }
});

test('round51 shuffled split club league long token receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  const shuffled = produceBookingReceipts(mk([
    row({ narrative_summary: 'fe el' }),
    row({ key: 'double_pick', code: 'TEST66',
      narrative_summary: 'ing cky lu' })]), [
    ...reloadRow,
    { category: 'featured12:double_pick', code: 'TEST66',
      generation_id: 'g1', booking_reload_exact: true }]);
  assert.equal(shuffled.ok, false);
  for (const [fixture, league] of [
      ['MSV Duisburg v Arsenal', 'GER Bundesliga'],
      ['KF Tirana v Arsenal', 'ALB Superliga'],
      ['Arsenal v Chelsea', 'ESP La Liga'],
      ['KFC Uerdingen v MSV Duisburg', 'GER Regionalliga'],
      ['CD Leganes v UD Las Palmas', 'ESP La Liga'],
      ['Teuta Durres v KF Tirana', 'ALB Superliga']]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      true, fixture);
  }
  assert.equal(ok(row({ generation_id: 'z'.repeat(400000) })), false);
});

test('round52 invisible repeat caps sponsor receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const [fixture, league] of [["ARSENAL v CHELSEA", "ENG Premier League"], ["REAL MADRID v BARCELONA", "ESP LaLiga"], ["Arsenal v Chelsea", "BOT FNB Premiership"], ["Arsenal v Chelsea", "CASTLE LAGER League"]]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      true, fixture + ' ' + league);
  }
  for (const league of ["ENG᠎ESP League", "ENG͏ESP League", "MLS᠎EPL League", "ShaaareCode League", "ShareeeCode League", "ShareeeeCode League", "SportyyyBet League"]) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false,
      league);
  }
});

test('round53 invisible key honest wider forged neighbours receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const [fixture, league] of [["LOSC Lille v RC Lens", "ENG Premier League"], ["OGC Nice v Stade Rennais", "ENG Premier League"], ["Juventus v SSC Napoli", "ENG Premier League"], ["AS Roma v SS Lazio", "ENG Premier League"], ["Atalanta BC v Bologna FC", "ENG Premier League"], ["ACF Fiorentina v Torino FC", "ENG Premier League"], ["Udinese Calcio v Genoa CFC", "ENG Premier League"], ["Gor Mahia v AFC Leopards", "ENG Premier League"], ["TP Mazembe v AS Vita Club", "ENG Premier League"], ["CR Belouizdad v USM Alger", "ENG Premier League"], ["MC Alger v JS Kabylie", "ENG Premier League"], ["Tigres UANL v CF Monterrey", "ENG Premier League"], ["Borussia Dortmund II v FC Bayern München II", "ENG Premier League"], ["SD Eibar v Real Oviedo", "ENG Premier League"], ["Arsenal v Chelsea", "CRO Prva NL"], ["Arsenal v Chelsea", "BWA Premier League"], ["Arsenal v Chelsea", "GAM GFA League"], ["Arsenal v Chelsea", "ZAN Premier League"], ["Arsenal v Chelsea", "MEX Liga de Expansion MX"], ["Arsenal v Chelsea", "COL Liga BetPlay Dimayor"], ["Arsenal v Chelsea", "JPN J3 League"], ["Arsenal v Chelsea", "MYS Malaysia Super League"], ["Arsenal v Chelsea", "SGP Singapore Premier League"], ["Arsenal v Chelsea", "SAU Saudi Pro League"], ["Arsenal v Chelsea", "SAU Roshn Saudi League"], ["Arsenal v Chelsea", "SAU First Division League"], ["Arsenal v Chelsea", "IRN Persian Gulf Pro League"]]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      true, fixture + ' ' + league);
  }
  for (const [fixture, league] of [["Arsenal v Chelsea", "QWERTY League"], ["Arsenal v Chelsea", "ASDFGH League"], ["Arsenal v Chelsea", "ENG Foo Premier League"], ["Arsenal v Chelsea", "Foo USA MLS"], ["Arsenal v Chelsea", "USA MLS Foo"], ["Arsenal v Chelsea", "USA Premier MLS"], ["Arsenal v Chelsea", "ENG؜Premier League"], ["Arsenal v Chelsea", "ENG‎Premier League"], ["Arsenal v Chelsea", "ENG‏Premier League"], ["Arsenal v Chelsea", "ENG‪Premier League"], ["Arsenal v Chelsea", "ENG‮Premier League"], ["Arsenal v Chelsea", "ENG⁦Premier League"], ["Arsenal v Chelsea", "ENG⁩Premier League"], ["Arsenal v Chelsea", "ENG឴Premier League"], ["Arsenal v Chelsea", "ENG︀Premier League"], ["Arsenal v Chelsea", "ENG️Premier League"], ["Arsenal v Chelsea", "ENG⠀Premier League"], ["Arsenal v Chelsea", "ENGㅤPremier League"], ["Arsenal v Chelsea", "ENGﾠPremier League"], ["Arsenal v Chelsea", "ENGᅟPremier League"], ["Arsenal v Chelsea", "ENGᅠPremier League"], ["Arsenal v Chelsea", "ENG󠁡Premier League"], ["Ars؜enal v Chelsea", "ENG Premier League"], ["Ars‎enal v Chelsea", "ENG Premier League"], ["Ars‏enal v Chelsea", "ENG Premier League"], ["Ars‪enal v Chelsea", "ENG Premier League"], ["Ars‮enal v Chelsea", "ENG Premier League"], ["Ars⁦enal v Chelsea", "ENG Premier League"], ["Ars⁩enal v Chelsea", "ENG Premier League"], ["Ars឴enal v Chelsea", "ENG Premier League"], ["Ars︀enal v Chelsea", "ENG Premier League"], ["Ars️enal v Chelsea", "ENG Premier League"], ["Ars⠀enal v Chelsea", "ENG Premier League"], ["Arsㅤenal v Chelsea", "ENG Premier League"], ["Arsﾠenal v Chelsea", "ENG Premier League"], ["Arsᅟenal v Chelsea", "ENG Premier League"], ["Arsᅠenal v Chelsea", "ENG Premier League"], ["Ars󠁡enal v Chelsea", "ENG Premier League"]]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      false, fixture + ' ' + league);
  }
  for (const key of ["ShareCode", "sharecode", "ShraeCode", "ShareCodee"]) {
    for (const field of ['sharp_odds', 'sharp_market_odds']) {
      assert.equal(ok(row({ legs: [leg({ [field]: { [key]: 1.8 } })] })),
        false, key);
    }
  }
});

test('round54 distinct fragment cap timing receipts', () => {
  const halves = ['feeling', 'lucky', 'whats', 'app', 'slot',
    'twelve', 'named', 'exception', 'external', 'dispatch'];
  const words = [];
  for (const half of halves) {
    for (let i = 0; i < half.length; i++) {
      for (const r of 'abcdefghijklmnopqrstuvwxyz') {
        if (r !== half[i]) {
          words.push(half.slice(0, i) + r + half.slice(i + 1));
        }
      }
    }
  }
  const unique = [...new Set(words)];
  const leg = { fixture: 'Arsenal v Chelsea', market: 'Over 1.5',
    outcome: 'Over 1.5', odds: 1.8, league: 'ENG Premier League' };
  const rows = Array.from({ length: 12 }, (_, n) => ({
    key: 'single_pick', status: 'BOOKED', code: 'TEST09',
    generation_id: unique.slice(n * 126, n * 126 + 126).join(' '),
    legs: [leg] }));
  const start = Date.now();
  const out = produceBookingReceipts(
    { ...board, slips: [], board51: [], featured12: { slips: rows } },
    [{ category: 'featured12:single_pick', code: 'TEST09',
       generation_id: 'g1', booking_reload_exact: true }]);
  assert.ok(Date.now() - start < 5000, 'timing');
  assert.equal(out.ok, false);
});

test('round55 alias key filler scheme smallcaps honest receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (r) => produceBookingReceipts(mk([r]), reloadRow).ok;
  for (const [fixture, league] of [["Club Brugge KV v RSC Anderlecht", "ENG Premier League"], ["Hamburger SV v FC St. Pauli", "ENG Premier League"], ["Wydad AC v Raja CA", "ENG Premier League"], ["RS Berkane v AS FAR", "ENG Premier League"], ["FUS Rabat v Maghreb Fes", "ENG Premier League"], ["Sekhukhune United v TS Galaxy", "ENG Premier League"], ["Cape Town City v Royal AM", "ENG Premier League"], ["Botafogo v Fortaleza EC", "ENG Premier League"], ["San Diego FC v D.C. United", "ENG Premier League"], ["KCB FC v Police FC", "ENG Premier League"], ["Riga FC v RFS Riga", "ENG Premier League"], ["Petrojet v ZED FC", "ENG Premier League"], ["KMC FC v Mashujaa FC", "ENG Premier League"], ["JKT Tanzania v KenGold FC", "ENG Premier League"], ["Cusco FC v ADT Tarma", "ENG Premier League"], ["UTC Cajamarca v Juan Pablo II", "ENG Premier League"], ["Yokohama F. Marinos v Kawasaki Frontale", "ENG Premier League"], ["Sporting Kansas City v St. Louis City", "ENG Premier League"], ["Arsenal v Chelsea", "POR Taca de Portugal"], ["Arsenal v Chelsea", "POR Taça de Portugal"], ["Arsenal v Chelsea", "THA Thai League 1"], ["Arsenal v Chelsea", "LTU A Lyga"], ["Arsenal v Chelsea", "SVK Nike Liga"], ["Arsenal v Chelsea", "HRV SuperSport HNL"], ["Arsenal v Chelsea", "UKR Persha Liha"], ["Arsenal v Chelsea", "ROU Liga II"], ["Arsenal v Chelsea", "HRV Prva NL"], ["Arsenal v Chelsea", "UGA FUFA Big League"], ["Arsenal v Chelsea", "MWI Super League"], ["Arsenal v Chelsea", "MDG Pro League"], ["Arsenal v Chelsea", "CAN League1 Canada"]]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      true, fixture + ' ' + league);
  }
  for (const [fixture, league] of [["Arsenal v Chelsea", "Qwerty League"], ["Arsenal v Chelsea", "Asdfgh League"], ["Arsenal v Chelsea", "Foo Bar League"], ["Arsenal v Chelsea", "Foo Bar Premier League"], ["Arsenal v Chelsea", "Premier Foo Bar League"], ["Arsenal v Chelsea", "Premier Foo League"], ["Arsenal v Chelsea", "Foo League"], ["Arsenal v Chelsea", "Bar League"], ["Arsenal v Chelsea", "Foo Premier League"], ["Arsenal v Chelsea", "Tes League"], ["Arsenal v Chelsea", "T09 League"], ["Arsenal v Chelsea", "javascript:alert(1)"], ["Arsenal v Chelsea", "javascript:alert(1) League"], ["Arsenal v Chelsea", "data:text League"], ["Arsenal v Chelsea", "Evil:Code League"], ["Arsenal v Chelsea", "vbscript:msgbox League"], ["Arsenal v Chelsea", "chrome://settings League"], ["Arsenal v Chelsea", "about:blank League"], ["Arsenal v Chelsea", "intent://x League"], ["Arsenal v Chelsea", "market://details League"], ["Arsenal v Chelsea", "geo:0,0 League"], ["Arsenal v Chelsea", "alert(1) League"], ["Arsenal v Chelsea", "javascript League"], ["javascript:alert(1)", "ENG Premier League"]]) {
    assert.equal(ok(row({ legs: [leg({ fixture, league })] })),
      false, fixture + ' ' + league);
  }
  for (const [key, value] of [["code", 'FOR' + 'GE1'], ["code", "TES T09"], ["booking_code", 'FOR' + 'GE1'], ["bookingCodes", 'FOR' + 'GE1'], ["myShareCode", 1.8], ["shareCodeValue", 1.8], ["shareCodeUrl", 1.8], ["codeShare", 1.8], ["bookingcode", 1.8], ["loadurl", 1.8], ["sportybetlink", 1.8], ["bookingCode", 1.8], ["loadUrl", 1.8]]) {
    for (const field of ['sharp_odds', 'sharp_market_odds']) {
      assert.equal(ok(row({ legs: [leg({ [field]: { [key]: value } })] })),
        false, key);
    }
  }
  for (const field of ['name', 'source_key', 'sourceKey', 'row_id',
      'rowId', 'section']) {
    for (const value of ['ꜰᴇᴇʟɪɴɢ ʟᴜᴄᴋʏ',
        '🇫🇪🇪🇱🇮🇳🇬 🇱🇺🇨🇰🇾']) {
      assert.equal(ok(row({ [field]: value })), false, field);
    }
  }
});

test('round56 caps six country stage fragments timing receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  for (const fixture of ['Real Betis v Getafe', 'Napoli v Torino', 'Go Ahead Eagles v PEC Zwolle', 'Queen of the South v Ayr United', 'Coastal Union v KMC', 'JKT Tanzania v Dodoma Jiji', 'BORUSSIA DORTMUND v BAYERN MUNICH', 'CELTIC v RANGERS', 'AJAX v PSV EINDHOVEN', 'PORTO v BENFICA', 'GALATASARAY v FENERBAHCE', 'LIVERPOOL v EVERTON', 'JUVENTUS v NAPOLI', 'AFC Wimbledon v MK Dons', 'ŁKS Łódź v Widzew Łódź', 'LKS Lodz v Widzew Lodz', 'Valur v KR Reykjavik', 'FC St. Pauli v 1. FC Köln', 'MSV Duisburg v KF Tirana']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), true, fixture);
  }
  for (const league of ['ZAF Betway Premiership', 'TZA NBC Premier League', 'ZWE Castle Lager Premier Soccer League', 'NER Super Ligue', 'TGO Championnat National', 'ZAF Premiership', 'VNM V.League 1', 'PHL Philippines Football League', 'BRN Brunei Super League', 'LAO Lao League 1', 'MMR Myanmar National League', 'BGD Bangladesh Premier League', 'LKA Sri Lanka Super League', 'BTN Bhutan Premier League', 'HRV Croatian Football League', 'BGR Bulgarian First League', 'ESP La Liga 2', 'Round of 16', 'Last 32', 'Last 16', 'Stage 10', 'Phase 10', 'Class 10', 'League_10', 'League 10A', 'League 0010']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
  for (const club of ['Getafe', 'Girona', 'Napoli', 'Torino', 'Zwolle', 'Vipers', 'Exeter', 'Burton', 'Bolton', 'Oxford']) {
    for (const field of ['home', 'away']) {
      assert.equal(ok(row({ legs: [leg({ [field]: club })] })),
        true, club);
    }
  }
  for (const fixture of ['KF HSV SSV BSV v FCU SCP SLB FCP',
      'FC AC SV CD v US AZ ST']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['ESP La Liga MSV KF HSV SSV',
      'ENG Premier League MSV KF HSV', 'esp la liga msv kf']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const cp of [0xFFFC, 0x0640, 0x2065, 0x1F3FB, 0xE0100]) {
    const ch = String.fromCodePoint(cp);
    for (const league of [`USA${ch}MLS League`,
        `ENG${ch}Premier League`, `ENG${ch}FA Cup`]) {
      assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
    }
  }
  for (const [a, b] of [['Fe', 'Lucky'], ['F', 'Lucky'], ['W', 'App'], ['Fe', 'Luck'], ['W', 'Ap'], ['External', 'Di'], ['Named', 'Ex'], ['Na', 'Exception']]) {
    assert.equal(ok([row({ narrative_summary: a }),
      row({ key: 'double_pick', name: 'Double Pick', code: 'TEST66',
        narrative_summary: b })]), false, a + b);
    assert.equal(ok(row({ narrative_summary: a + ' ' + b })),
      false, a + b);
  }
  const perms = (arr) => arr.length < 2 ? [arr]
    : arr.flatMap((v, i) => perms([...arr.slice(0, i),
      ...arr.slice(i + 1)]).map((p) => [v, ...p]));
  for (const perm of perms(['sl', 'ot', '1', '2'])) {
    assert.equal(ok([row({ narrative_summary: perm.slice(0, 2).join(' ') }),
      row({ key: 'double_pick', name: 'Double Pick', code: 'TEST66',
        narrative_summary: perm.slice(2).join(' ') })]),
      false, perm.join());
  }
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0, code: null,
    shortfall_reason: 'ing cky lu' };
  assert.equal(ok([row({ shortfall_reason: 'fe el' }), slot12]), false);
  assert.equal(ok([row({ narrative_summary: 'lucky' }),
    { ...slot12, shortfall_reason: 'feeling' }]), false);
  assert.equal(ok([row(), { ...slot12,
    shortfall_reason: 'Featured slot 12 category not named yet; '
      + 'named exception row, never padded' }]), true);
  const words = [];
  for (const half of ['slot', 'named']) {
    for (let i = 0; i < half.length; i++) {
      for (const r of 'abcdefghijklmnopqrstuvwxyz') {
        if (r !== half[i]) words.push(half.slice(0, i) + r + half.slice(i + 1));
      }
    }
  }
  const uniq = [...new Set(words)].slice(0, 128);
  const keys = [['single_pick', 'Single Pick (Anchor)'],
    ['singles_basket', 'Singles Basket'],
    ['three_odds', '3 Odds (Priority)'],
    ['double_pick', 'Double Pick'], ['steady_5', 'Steady 5'],
    ['consensus_8', 'Consensus 8'], ['value_six', 'Value Six (EV+)'],
    ['goal_rush', 'Goal Rush'], ['xg_edge_6', 'xG Edge 6'],
    ['halves_tempo_6', 'Halves and Tempo 6'],
    ['lottery_ticket', 'Lottery Ticket (Priority)']];
  for (const ws of [uniq, uniq.slice(0, 64)]) {
    let idx = 0;
    const rows = keys.map(([k, n], i) => {
      const toks = Array.from({ length: 182 },
        (_, j) => ws[(idx + j) % ws.length]);
      idx += 182;
      return row({ key: k, name: n,
        code: i === 0 ? 'TEST09' : 'TEST66',
        generation_id: toks.join(' ') });
    });
    const start = Date.now();
    assert.equal(ok(rows), false);
    assert.ok(Date.now() - start < 2000, 'admin timing');
  }
});

const perms57a = (arr) => arr.length < 2 ? [arr]
  : arr.flatMap((v, i) => perms57a([...arr.slice(0, i),
    ...arr.slice(i + 1)]).map((q) => [v, ...q]));
const honestLeagues57a = ['IRQ Iraq Stars League',
  'IRQ Iraq Premier League', 'ARE UAE Pro League',
  'ARE Premier League', 'ISR Ligat HaAl', 'GEO Erovnuli Liga',
  'GEO Premier League', 'HKG Hong Kong Premier League',
  'Hong Kong Premier League', 'ROM Liga I', 'ROM Premier League',
  'ZAR Premiership', 'ZAR Premier Soccer League', 'Play-offs',
  'Play-off', 'Play Off', 'Relegation Play-off', 'Matchday 10',
  'Match Day 10', 'First Leg', 'First leg', 'Second Leg',
  'Week 10'];
const forged57a = [
  { fixture: 'Foobar v Bazqux' }, { fixture: 'Lorem v Ipsum' },
  { fixture: 'Sample v Example' },
  { fixture: 'Dummy v Placeholder' }, { home: 'Foobar' },
  { league: 'Foobar League' }, { league: 'Lorem League' },
  { league: 'Placeholder League' },
  { league: 'ESP La Liga KF' },
  { league: 'ENG Premier League KF' },
  { league: 'ENG KF Premier League' }];

test('round57 digit12 filler country stage slot12 receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  for (const perm of perms57a(['sl', 'ot', '12'])) {
    assert.equal(ok([row({ narrative_summary: perm[0] }),
      row({ key: 'double_pick', name: 'Double Pick',
        code: 'TEST66', narrative_summary: perm[1] }),
      row({ key: 'steady_5', name: 'Steady 5', code: 'TEST77',
        narrative_summary: perm[2] })]), false, perm.join());
  }
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const reason of ['whatsapp only', 'WhatsApp',
      'feeling lucky']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok([row(), { ...slot12,
    shortfall_reason: 'Category not named yet' }]), true);
  for (const over of forged57a) {
    assert.equal(ok(row({ legs: [leg(over)] })), false,
      JSON.stringify(over));
  }
  for (const league of honestLeagues57a) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
});

test('round57 builder suffix and long varied receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  const prefix = 'Featured slot 12 category not named yet; '
    + 'named exception row, never padded';
  for (const suffix of [' ing cky lu', ' feeling lucky',
      ' whatsapp', ' share code forged1']) {
    assert.equal(ok([row({ narrative_summary: 'fe el' }),
      { ...slot12, shortfall_reason: prefix + suffix }]), false,
      suffix);
  }
  assert.equal(ok([row(),
    { ...slot12, shortfall_reason: prefix }]), true);
  const varied = Array.from({ length: 5000 },
    (_, i) => String.fromCharCode(97 + (i * 7) % 26)).join('');
  for (const over of [{ league: varied }, { fixture: varied }]) {
    const start = Date.now();
    assert.equal(ok(row({ legs: [leg(over)] })), false);
    assert.ok(Date.now() - start < 2000, 'long varied timing');
  }
});

test('round58 filler variants digit fragment receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  for (const fixture of ['Test v Demo', 'Examples v Samples',
      'Dummies v Placeholders', 'Foobars v Bazquxes',
      'TBD v Arsenal', 'Unknown v Arsenal']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  assert.equal(ok([row({ narrative_summary: 'sl' }),
    row({ key: 'double_pick', name: 'Double Pick', code: 'TEST66',
      narrative_summary: 'ot12' })]), false);
});

test('round59 neighbour filler tail slot12 caps receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Mock v Stub', 'Team A v Team B',
      'Home v Away', 'Club v Club', 'X v Y', 'Trial v Test',
      'Fake v Chelsea']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['Bundesliga KF', 'Ligue 1 KF',
      'Matchday 10 KF', 'Week 10 KF', 'Mock League',
      'Fake League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const reason of ['feel luck', 'whats ap', 'share cod',
      'extern dispatch', 'slot twelve']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok([row(), { ...slot12, legs: [leg()] }]), false);
  assert.equal(ok([row(), { ...slot12,
    shortfall_reason: 'Awaiting category name' }]), true);
});

test('round60 filler sides slot12 abbrev en receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Acme v Chelsea', 'TBC v Chelsea',
      'Team C v Team D', 'Side A v Side B', 'Club A v Club B',
      'Home Team v Away Team', 'Mocks v Stubs',
      'Unnamed v Chelsea', 'Host v Visitor', 'None v Chelsea',
      'To Be Confirmed v Chelsea']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const reason of ['s12', 'sl12', 'slot-12', 'watsapp',
      'extern', 'mint code', 'dispatch only', 'booking code']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok(row({ legs: [leg(
    { league: 'EN Premier League' })] })), true);
  assert.equal(ok([row(), { ...slot12,
    shortfall_reason: 'Awaiting a category name' }]), true);
});

test('round61 plural suffix tba lower tail reason receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Hosts v Visitors', 'Guest v Chelsea',
      'Acme FC v Chelsea', 'Acme United v Chelsea',
      'TBA v Chelsea', 'To Be Announced v Chelsea',
      'Anon v Chelsea', 'Team One v Team Two']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['Acme League', 'Bundesliga kf']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const reason of ['sl-12', 'booking codes',
      'dispatched only', 'wa only', 'lucky only', 'off board',
      'never booked', 'unbookable', 'codeless', 'chat only',
      'no code', 'link only']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok(row()), true);
});

test('round62 stem glued separator reason cap receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['Testers v Chelsea', 'DummyFC v Chelsea',
      'To Be Decided v Chelsea', 'NA v Chelsea',
      'Team Three v Team Four', 'Squad A v Squad B',
      'Winner v Chelsea', 'Null v Chelsea',
      'Team Alpha v Team Beta']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['Testers League', 'TestLeague',
      'Bundesliga a', 'Host League', 'Bundesliga testers']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const reason of ['wa-only', 'sl_12', 'booking-code',
      'xwhatsapp only', 'luckyonly', 'no codes',
      'telegram only', 'twelfth slot', 'aa bb cc dd '.repeat(1500)]) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason.slice(0, 20));
  }
  assert.equal(ok(row()), true);
  assert.equal(ok(row({ legs: [leg(
    { league: 'SC Premier League' })] })), true);
});

test('round63 plural glued channel timing receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['No Name v Chelsea',
      'PlaceholderFC v Chelsea', 'WinnerFC v Chelsea',
      'Qualifiers v Chelsea', 'Winners v Chelsea',
      'Empty Rovers v Chelsea', 'FL v Chelsea', 'WA v Chelsea']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['Tester League', 'DummyLeague',
      'Bundesliga tester', 'Bundesliga X', 'ENG Q League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const reason of ['signal only', 'telegram', 'DMs only',
      'inbox only', 'slot dozen', 'elsewhere only']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok(row()), true);
  assert.equal(ok(row({ legs: [leg(
    { league: 'WA Premier League' })] })), true);
});

test('round64 nb filler channel fields receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const fixture of ['DummiesFC v Chelsea', 'Noname v Chelsea',
      'Vacant v Chelsea', 'Fictional v Chelsea', 'Bot v Chelsea',
      'Group A v Group B']) {
    assert.equal(ok(row({ legs: [leg({ fixture })] })), false, fixture);
  }
  for (const league of ['Q Liga', 'Bundesliga WA', 'V Bundesliga',
      'Bundesliga fictional']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  for (const reason of ['telegrams only', 'no link', 'signal',
      'bonus code', 'row 12', 'members only']) {
    assert.equal(ok([row(),
      { ...slot12, shortfall_reason: reason }]), false, reason);
  }
  assert.equal(ok([row(), { ...slot12, title: 'signal only' }]), false);
  assert.equal(ok(row({ legs: [leg({ league: 'NB II' })] })), true);
  assert.equal(ok(row()), true);
});

test('round65 slot12 any field receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  for (const field of ['name', 'description', 'subtitle',
      'caption', 'badge', 'display_name', 'comment', 'text']) {
    assert.equal(ok([row(),
      { ...slot12, [field]: 'signal only' }]), false, field);
  }
  assert.equal(ok([row(), slot12]), true);
});

test('round66 team numbers bot chat group receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  assert.equal(ok(row({ legs: [leg(
    { fixture: 'Team Eleven v Team Twelve' })] })), false);
  for (const league of ['Bot League', 'Bundesliga BOT']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  assert.equal(ok([row(),
    { ...slot12, shortfall_reason: 'chat' }]), false);
  for (const league of ['Group A', 'BOT Premier League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), true, league);
  }
});

test('round67 canonical exempt keys filler receipts', () => {
  const leg = (over = {}) => ({ fixture: 'Arsenal v Chelsea',
    market: 'Over 1.5', outcome: 'Over 1.5', odds: 1.8,
    league: 'ENG Premier League', ...over });
  const row = (over = {}) => ({ key: 'single_pick',
    name: 'Single Pick (Anchor)', status: 'BOOKED',
    code: 'TEST09', legs: [leg()], ...over });
  const mk = (slips) => ({ ...board, slips: [], board51: [],
    featured12: { slips } });
  const reloadRow = [{ category: 'featured12:single_pick',
    code: 'TEST09', generation_id: 'g1',
    booking_reload_exact: true }];
  const ok = (slips) => produceBookingReceipts(
    mk(Array.isArray(slips) ? slips : [slips]), reloadRow).ok;
  const slot12 = { key: 'slot12_pending_category',
    name: 'Featured Slot 12',
    row_id: 'featured12_slot12_pending_category',
    section: 'featured12', slot: 12,
    source_key: 'slot12_pending_category',
    type: 'named_exception', status: 'NAMED_EXCEPTION',
    booking_eligible: false, legs: [], legs_count: 0 };
  assert.equal(ok([row(),
    { ...slot12, generation_id: 'signal only' }]), false);
  assert.equal(ok(row({ legs: [leg(
    { fixture: 'Team 01 v Team 02' })] })), false);
  for (const league of ['Bundesliga United', 'Group League',
      'Chat League']) {
    assert.equal(ok(row({ legs: [leg({ league })] })), false, league);
  }
  assert.equal(ok([row(), slot12]), true);
});
