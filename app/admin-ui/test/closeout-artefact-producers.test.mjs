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
  slips: [{ category: 'steady_2', code: 'RETNXD', status: 'booked', legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:1' }] }],
  board51: [{ category: 'steady_2', code: 'RETNXD', status: 'booked', legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:1' }] },
    ...["STATS_BEST", "STATS_BEST_TOP5", "STATS_BEST_TOP10", "STATS_GOALS", "STATS_BTTS", "STATS_TEAM_GOALS", "STATS_RESULT_HANDICAP", "STATS_HALVES", "STATS_CORRECT_SCORE", "STATS_CORNERS", "STATS_CARDS", "STATS_SHOTS", "STATS_FOULS", "STATS_OFFSIDES", "STATS_PLAYER_SHOTS", "LADDER_OVER15", "LADDER_OVER25", "LADDER_WEH", "STATS_TOP20", "STATS_ODDS100", "STATS_ODDS1000", "MORNING_KO", "EVENING_KO", "NONSENIOR", "TOP39_PRICE_ONLY", "three_odds", "lottery_ticket", "steady_5", "bold_10", "bold_20", "long_50", "long_100", "goal_rush", "corners_10", "banker_treble", "single_pick", "singles_basket", "three_odds_enhanced", "halves_10", "value_picks", "clean_sheet", "ev_plus_six", "xg_10", "nonsenior", "overnight", "oracle_best_40", "goat_best_40", "oracle_goat_best_40", "agreement_best_40", "arbiter_best_40"].map((category) => ({ category, status: 'empty', code: null, legs: 0 }))],
  featured12: { slips: [['single_pick','Single Pick (Anchor)',1],['singles_basket','Singles Basket',2],['3_odds','3 Odds (Priority)',3],['double_pick','Double Pick',4],['steady_5','Steady 5',5],['consensus_8','Consensus 8',6],['value_six','Value Six (EV+)',7],['goal_rush','Goal Rush',8],['xg_edge_6','xG Edge 6',9],['halves_tempo_6','Halves & Tempo 6',10],['lottery_ticket','Lottery Ticket (Priority)',11],['signed_final_4','Signed Final 4',12]].map(([key,name,slot]) => ({ key, row_id: 'featured12_'+key, section: 'featured12', slot, source_key: key, name, status: 'EMPTY', primary_state: 'lawful_empty', code: null, legs: [] })) },
};
board.slips = board.board51;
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
  legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
    specifier: '1.5', event_id: 'sr:match:1' }],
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
    legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1' }],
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
      { ...board, board51: board.board51.map((r) => r.category === 'steady_2' ? { ...r, code: 'OTHER1' } : r) },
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
    board51: board.board51.map((r) => r.category === 'single_pick' ? { category: 'single_pick', code: 'ABC123', status: 'booked', legs: [{ fixture: 'C v D', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:2' }] } : r),
  };
  twoBooked.slips = twoBooked.board51;
  // A partial set refuses: value_six was booked but never verified.
  assert.equal(
    produceBookingReceipts(twoBooked, reload).reason,
    'booking_receipts_incomplete');
  const complete = produceBookingReceipts(twoBooked, [
    ...reload,
    {
      category: 'single_pick', code: 'ABC123', generation_id: 'g1',
      booking_reload_exact: true,
      legs: [{ fixture: 'C v D', market: 'Over', outcome: 'Yes',
        specifier: '1.5', event_id: 'sr:match:2' }],
    },
  ]);
  assert.equal(complete.ok, true);
  assert.equal(complete.artefact.receipts.length, 2);
  // An invalid board code can never earn a receipt.
  assert.equal(
    produceBookingReceipts(
      { ...board, slips: board.slips.map((r) => r.category === 'steady_2' ? { ...r, code: 'x' } : r), board51: board.board51.map((r) => r.category === 'steady_2' ? { ...r, code: 'x' } : r) },
      [{
        category: 'steady_2', code: 'x', generation_id: 'g1',
        booking_reload_exact: true,
      }]).reason,
    'booking_receipts_board_code_invalid');
  // No booked code refuses by name, never an empty receipts file.
  assert.equal(
    produceBookingReceipts({ ...board, slips: board.slips.map((r) => ({ ...r, code: null, status: 'empty', legs: 0 })), board51: board.board51.map((r) => ({ ...r, code: null, status: 'empty', legs: 0 })) }, []).reason,
    'booking_receipts_no_booked_codes');
});

test('alias codes and featured rows join the booked population', () => {
  const aliased = {
    ...board,
    board51: board.board51.map((r) => r.category === 'steady_2' ? { ...r, legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:1' }] } : r.category === 'steady_5' ? { category: 'steady_5', code: 'RETNXD', status: 'alias', legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:1' }] } : r),
    featured12: {
      slips: [
        { key: 'value_six', row_id: 'featured12_value_six', section: 'featured12', slot: 7, source_key: 'value_six', name: 'Value Six (EV+)', status: 'BOOKED', primary_state: 'bookable', code: 'ABC123', legs: [0,1,2,3].map((i) => ({ fixture: 'A'+i+' v B'+i, market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:'+i })) },
        ...[['single_pick','Single Pick (Anchor)',1],['singles_basket','Singles Basket',2],['3_odds','3 Odds (Priority)',3],['double_pick','Double Pick',4],['steady_5','Steady 5',5],['consensus_8','Consensus 8',6],['goal_rush','Goal Rush',8],['xg_edge_6','xG Edge 6',9],['halves_tempo_6','Halves & Tempo 6',10],['lottery_ticket','Lottery Ticket (Priority)',11],['signed_final_4','Signed Final 4',12]].map(([key,name,slot]) => ({ key, row_id: 'featured12_'+key, section: 'featured12', slot, source_key: key, name, status: 'EMPTY', primary_state: 'lawful_empty', code: null, legs: [] })),
      ],
    },
  };
  aliased.slips = aliased.board51;
  // The featured booked code is part of the population, so a set
  // covering only the aliased code is incomplete.
  assert.equal(
    produceBookingReceipts(aliased, reload).reason,
    'booking_receipts_incomplete');
  const produced = produceBookingReceipts(aliased, [
    ...reload,
    {
      category: 'featured12_value_six', code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [0,1,2,3].map((i) => ({ fixture: 'A'+i+' v B'+i,
        market: 'Over', outcome: 'Yes', specifier: '1.5',
        event_id: 'sr:match:'+i })),
    },
  ]);
  assert.equal(produced.ok, true);
  // One receipt per code; the alias receipt names both categories.
  assert.deepEqual(produced.artefact.receipts, [
    {
      category: 'steady_2', categories: ['steady_2', 'steady_5'],
      code: 'RETNXD', generation_id: 'g1', booking_reload_exact: true,
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1' }],
    },
    {
      category: 'featured12_value_six',
      categories: ['featured12_value_six'], code: 'ABC123',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [0,1,2,3].map((i) => ({ fixture: 'A'+i+' v B'+i, market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:'+i })),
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
        slips: [{ key: 'value_six', row_id: 'featured12_value_six', section: 'featured12', slot: 7, source_key: 'value_six', status: 'SHORT_SHIPPED', code: null }],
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
    slips: board.slips,
    featured12: board.featured12,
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
    produceBookingReceipts({ ...board, featured12: board.featured12.slips }, reload).ok,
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
      { key: 'value_six', row_id: 'featured12_value_six', section: 'featured12', slot: 7, source_key: 'value_six', status: 'queued', code: null }] } },
    { slips: [...board.slips,
      { category: 'value_six', status: 'empty', code: null, legs: 3 }] },
    { slips: [...board.slips,
      { status: 'empty', code: null, legs: [{ fixture: 'A vs B' }] }] },
    { featured12: { slips: [
      { key: 'goal_rush', row_id: 'featured12_goal_rush', section: 'featured12', slot: 8, source_key: 'goal_rush', status: 'EMPTY', code: null,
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
    slips: board.slips.map((r) => ({ ...r, status: ({ STATS_BEST: 'benchmark', STATS_GOALS: 'shadow-stripped', STATS_BTTS: 'not-live', STATS_PLAYER_SHOTS: 'named_exception' }[r.category] ?? r.status), ...(r.category === 'STATS_PLAYER_SHOTS' ? { primary_state: 'named_exception' } : {}) })),
    board51: board.board51.map((r) => ({ ...r, status: ({ STATS_BEST: 'benchmark', STATS_GOALS: 'shadow-stripped', STATS_BTTS: 'not-live', STATS_PLAYER_SHOTS: 'named_exception' }[r.category] ?? r.status), ...(r.category === 'STATS_PLAYER_SHOTS' ? { primary_state: 'named_exception' } : {}) })),
    featured12: { slips: [['single_pick','Single Pick (Anchor)',1],['singles_basket','Singles Basket',2],['3_odds','3 Odds (Priority)',3],['double_pick','Double Pick',4],['steady_5','Steady 5',5],['consensus_8','Consensus 8',6],['value_six','Value Six (EV+)',7],['goal_rush','Goal Rush',8],['xg_edge_6','xG Edge 6',9],['halves_tempo_6','Halves & Tempo 6',10],['lottery_ticket','Lottery Ticket (Priority)',11],['signed_final_4','Signed Final 4',12]].map(([key,name,slot]) => ({ key, row_id: 'featured12_'+key, section: 'featured12', slot, source_key: key, name, status: key === 'goal_rush' ? 'UNAVAILABLE' : 'EMPTY', primary_state: key === 'goal_rush' ? 'named_exception' : 'lawful_empty', code: null, legs: [] })) },
  }, reload);
  assert.equal(produced.ok, true);
  assert.equal(produced.artefact.receipts.length, 1);
  // Feeling Lucky is WhatsApp only, never a board row: a claimed
  // row refuses the receipts population by name, codeless or not.
  assert.equal(produceBookingReceipts({
    ...board,
    featured12: { slips: [
      { key: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
        code: null, legs: [] }] },
  }, reload).reason, 'booking_receipts_feeling_lucky_board_refused');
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

test('round 13 extra code claims and deep feeling lucky refuse', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const cases = [
    (row) => { if (row.category === 'steady_2') row.shareCode = 'abc123'; },
    (row) => { if (row.category === 'steady_2') row.share = 'https://example.invalid/?shareCode=TEST09'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].shareCode = 'TEST09'; },
    (row) => { if (row.category === 'steady_5') { row.shareCode = 'TEST09'; row.loadUrl = 'https://example.invalid/?shareCode=TEST09'; } },
    (row) => { if (row.category === 'steady_2') row.deep = { a: { b: { c: { d: { e: { f: { g: 'TEST09' } } } } } } }; },
    (row) => { if (row.category === 'steady_2') row.primary_state = 'lawful_empty'; },
    (row) => { if (row.category === 'steady_2') row.deep = { a: { b: { c: { d: { e: { f: { g: { h: { i: { j: { k: { l: { m: 'Feeling Lucky' } } } } } } } } } } } } }; },
    (row) => { if (row.category === 'steady_2') row.tags = [...Array(512).fill('x'), 'Feeling Lucky']; },
  ];
  for (const mutate of cases) {
    assert.equal(produceBookingReceipts(mirror(mutate), reload).ok, false);
  }
  const reversedAlias = mirror((row) => {
    if (row.category === 'steady_2') {
      row.status = 'alias';
      row.primary_state = 'alias';
      row.alias_of = 'steady_5';
    }
    if (row.category === 'steady_5') {
      row.code = 'RETNXD';
      row.status = 'booked';
      row.primary_state = 'bookable';
      row.legs = [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', odds: 1.9, event_id: 'sr:match:1' }];
    }
  });
  assert.equal(produceBookingReceipts(reversedAlias, reload).ok, false);
});

test('round 14 extra code shapes in safe named fields refuse', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const cases = [
    (row) => { if (row.category === 'steady_2') row.note = 'TEST09'; },
    (row) => { if (row.category === 'steady_5') row.reason = 'TEST09'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'TEST09'; },
    (row) => { if (row.category === 'steady_2') row.share = 'https://example.invalid/?sharecode=TEST09'; },
    (row) => { if (row.category === 'steady_2') row.share = 'https://example.invalid/?shareCode%3DTEST09'; },
    (row) => { if (row.category === 'steady_2') row.shareCode = 123456; },
  ];
  for (const mutate of cases) {
    assert.equal(produceBookingReceipts(mirror(mutate), reload).ok, false);
  }
});

test('round 16 residual extra code shapes refuse', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const cases = [
    (row) => { if (row.category === 'steady_2') row.note = 'use TEST09 today'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'ABCDEF'; },
    (row) => { if (row.category === 'steady_2') row.TEST09 = 'x'; },
    (row) => { if (row.category === 'steady_2') row.share = 'https://example.invalid/?shareCode%253DTEST09'; },
    (row) => { if (row.category === 'steady_2') delete row.legs[0].specifier; },
  ];
  // The booked leg market is Over with no line in the base board,
  // so give the lawful shape a specifier first in every case.
  for (const mutate of cases) {
    const shaped = mirror((row) => {
      if (row.category === 'steady_2') row.legs[0].specifier = '1.5';
      mutate(row);
    });
    assert.equal(produceBookingReceipts(shaped, reload).ok, false);
  }
});

test('round 19 lawful caps pass and split codes refuse', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      if (copy.category === 'steady_2') copy.legs[0].specifier = '1.5';
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'FULHAM v WOLVES'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'MAN UNITED v CELTIC'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].league = 'LaLiga'; },
    (row) => { if (row.category === 'steady_2') row.note = 'UNITED won at home'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].event_id = 'sr:match:123456'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(
      produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.note = 'use %54EST09 today'; },
    (row) => { if (row.category === 'steady_2') row.note = 'use TEST-09 today'; },
    (row) => { if (row.category === 'steady_2') { row.legs[0].market = '1st Half Over'; row.legs[0].outcome = 'Yes'; delete row.legs[0].specifier; } },
    (row) => { if (row.category === 'steady_2') row.legs[0].specifier = 'banana'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(
      produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
});

test('round 36 identity text binds to reload and registry, not shape', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // Honest identity text serves however it is spelled, because the
  // reload record proves the exact leg tuple and the name is the
  // registry name for the row category.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'BAYERN v DORTMUND'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'GOLDEN Arrows v CASTLE'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'MONACO v LYON'; },
    (row) => { if (row.category === 'steady_2') row.name = 'Steady 2'; },
    (row) => { if (row.category === 'steady_2') row.name = 'Double Pick'; },
    (row) => { if (row.category === 'STATS_BEST') row.name = 'Stats Best 40'; },
    (row) => { if (row.category === 'bold_10') row.name = 'Bold 10'; },
    (row) => { if (row.category === 'steady_2') row.generation_id = 'g1'; },
    (row) => { if (row.category === 'steady_2') row.date = '2028-02-29'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(
      produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  // Forged identity refuses: fixture text the reload record does
  // not prove, a name bound to another category, a generation
  // that is not the board generation, an impossible date, and a
  // code claim in free text.
  const splitFixture = mirror((row) => {
    if (row.category === 'steady_2') row.legs[0].fixture = 'BAN v ANA';
  });
  assert.equal(
    produceBookingReceipts(splitFixture, reloadFor(mirror(() => {}))).ok,
    false);
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].fixture = 'TEST09'; },
    (row) => { if (row.category === 'steady_2') row.name = 'Bold 10'; },
    (row) => { if (row.category === 'steady_2') row.name = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.generation_id = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.date = '2027-02-31'; },
    (row) => { if (row.category === 'steady_2') row.date = '2027-02-29'; },
    (row) => { if (row.category === 'steady_2') row.note = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.note = 'use TEST09 today'; },
    (row) => { if (row.category === 'steady_2') row.extra = 'BANANA'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(
      produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
  // A reload record with no leg tuple proves nothing.
  assert.equal(produceBookingReceipts(mirror(() => {}), [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
  }]).ok, false);
});

test('round 37 descriptive leg fields carry no extra code claim', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // Honest descriptive text serves: a league or club name is not
  // a code claim merely for being one uppercase word.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].league = 'LaLiga'; },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'BAYERN v DORTMUND'; row.legs[0].home = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'BAYERN v DORTMUND'; row.legs[0].away = 'DORTMUND'; } },
    (row) => { if (row.category === 'steady_2') row.legs[0].pick = 'Over 1.5 Yes'; },
    (row) => { if (row.category === 'steady_2') row.league = 'LaLiga'; },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'BAYERN v DORTMUND'; row.home = 'BAYERN'; } },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(
      produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  // Descriptive fields are not bound by the reload leg tuple, so
  // an extra code claim inside one refuses receipts. Only the
  // tuple fields fixture, market and outcome are exempt.
  for (const field of ['league', 'home', 'away', 'family', 'pick',
    'selection']) {
    for (const claim of ['use TEST09 today', 'use BANANA today']) {
      const mutated = mirror((row) => {
        if (row.category === 'steady_2') row.legs[0][field] = claim;
      });
      assert.equal(
        produceBookingReceipts(mutated, reloadFor(mutated)).ok, false,
        field + ' ' + claim);
    }
  }
});

test('round 38 descriptive whole token binds to leg identity', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // Honest bound descriptive text serves.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'BAYERN v DORTMUND'; row.legs[0].fixture = 'BAYERN v DORTMUND'; row.legs[0].home = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') row.legs[0].league = 'ENG Premier League'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].league = 'LaLiga'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].pick = 'Over 1.5 Yes'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  // A whole-field uppercase token in a descriptive field that
  // no leg identity proves is an extra code claim, wherever it
  // sits, including nested under a descriptive key name.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].league = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].home = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].pick = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].family = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.league = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.meta = { league: 'BANANA' }; },
    (row) => { if (row.category === 'steady_2') row.legs[0].league = ['BANANA']; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
});

test('round 39 descriptive identity binding ignores case', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // Honest bound descriptive text serves whatever case the
  // reload-bound fixture, market or outcome spells it in.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.legs[0].home = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.legs[0].away = 'DORTMUND'; } },
    (row) => { if (row.category === 'steady_2') row.home = 'Arsenal'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  // An unbound whole-field uppercase token still refuses.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.legs[0].league = 'BANANA'; } },
    (row) => { if (row.category === 'steady_2') row.legs[0].home = 'BANANA'; },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
});

test('round 40 bound identity token serves in any descriptive field', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // A whole value the reload-bound leg tuple proves is identity
  // text whatever descriptive field carries it. Field name is
  // not identity, so team, country, label and venue serve like
  // home and league, and a bound digit token serves too.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.legs[0].team = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'France v Spain'; row.legs[0].country = 'FRANCE'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.label = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Munich v Dortmund'; row.legs[0].venue = 'MUNICH'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Test09 v Dortmund'; row.legs[0].home = 'TEST09'; } },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
  // An unbound token still refuses in those fields, and a bound
  // token in a code-like field is still a code claim, because a
  // code field must carry the row code, not a club name.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') row.legs[0].team = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') row.legs[0].country = 'BANANA'; },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.booking_code = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.note = 'use BAYERN today'; } },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
});

test('round 41 camelCase identity keys refuse bound club name', () => {
  const mirror = (mutate) => {
    const board51 = board.board51.map((row) => {
      const copy = JSON.parse(JSON.stringify(row));
      mutate(copy);
      return copy;
    });
    return { ...board, board51, slips: board51 };
  };
  const reloadFor = (mutated) => [{
    category: 'steady_2', code: 'RETNXD', generation_id: 'g1',
    booking_reload_exact: true,
    legs: mutated.board51.find((r) => r.category === 'steady_2')
      .legs.map((leg) => ({
        fixture: leg.fixture, market: leg.market,
        outcome: leg.outcome, specifier: leg.specifier ?? '',
        event_id: leg.event_id ?? '',
      })),
  }];
  // Identity fields must carry their own identity, never a club
  // name the leg tuple happens to prove. The camelCase spellings
  // of the identity keys refuse like the snake_case forms, and
  // slot and generation are identity fields too.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.rowId = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.sourceKey = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.aliasOf = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.primaryState = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.eventId = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.generation = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.slot = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.row_id = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.source_key = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.alias_of = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.primary_state = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.event_id = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.generation_id = 'BAYERN'; } },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, false);
  }
  // Honest neighbours still serve: a descriptive field carrying
  // the bound club name, and lawful camelCase identity values.
  for (const mutate of [
    (row) => { if (row.category === 'steady_2') { row.legs[0].fixture = 'Bayern v Dortmund'; row.team = 'BAYERN'; } },
    (row) => { if (row.category === 'steady_2') { row.primaryState = 'bookable'; row.aliasOf = 'steady_2'; } },
  ]) {
    const mutated = mirror(mutate);
    assert.equal(produceBookingReceipts(mutated, reloadFor(mutated)).ok, true);
  }
});

// Merge note, 1 Jan 2027: the slot 12 branch structural tests
// below are adapted to the Signed Final 4 namespace. Slot 12 is
// a bookable Signed Final 4 row with an actual code, reload
// records prove the exact leg tuple, Feeling Lucky refuses by
// name wherever it is claimed, and the receipts artefact copies
// no arbitrary row fields. The identity tests above remain.

test('forged featured rows earn no booking receipt', () => {
  for (const [row, reason] of [
    [{ key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
      code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ key: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: 'ABC123', legs: [] },
      'booking_receipts_feeling_lucky_board_refused'],
    [{ key: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: null, legs: [] },
      'booking_receipts_feeling_lucky_board_refused'],
    [{ key: 'not_a_featured_key', status: 'BOOKED',
      code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ key: 'goal_rush', status: 'EMPTY', code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
  ]) {
    assert.equal(
      produceBookingReceipts(
        { ...board, featured12: { slips: [row] } }, reload).reason,
      reason, row.key);
  }
});

test('forged slot12 booked and alias rows earn no receipt', () => {
  for (const [row, reason] of [
    [{ key: 'slot12_pending_category', status: 'BOOKED',
      code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ key: 'slot12_pending_category', status: 'SHORT_SHIPPED',
      code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ key: 'slot12_pending_category', status: 'NAMED_EXCEPTION',
      booking_code: 'ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ key: 'goal_rush', status: 'EMPTY',
      booking_code: 'ABC123', link: 'https://x/ABC123', legs: [] },
      'booking_receipts_board_row_malformed'],
    [{ sourceKey: 'feeling_lucky_whatsapp', status: 'whatsapp_only',
      code: null, legs: [] },
      'booking_receipts_feeling_lucky_board_refused'],
  ]) {
    assert.equal(
      produceBookingReceipts(
        { ...board, featured12: { slips: [row] } }, reload).reason,
      reason, JSON.stringify(row));
  }
});

test('structural receipts identity code link and signed final 4', () => {
  const singleLeg = { fixture: 'Arsenal v Chelsea', market: 'Over',
    outcome: 'Yes', specifier: '1.5', odds: 1.8,
    event_id: 'sr:match:9' };
  const finalLegs = [0, 1, 2, 3].map((i) => ({
    fixture: 'Final' + i + ' v Other' + i, market: 'Over',
    outcome: 'Yes', specifier: '1.5', odds: 1.9,
    event_id: 'sr:match:3' + i }));
  const tuple = (leg) => ({ fixture: leg.fixture, market: leg.market,
    outcome: leg.outcome, specifier: leg.specifier,
    event_id: leg.event_id });
  const withSingle = (over = {}) => ({ ...board,
    featured12: { slips: board.featured12.slips.map((row) =>
      row.key === 'single_pick' ? { ...row, status: 'BOOKED',
        primary_state: 'bookable', code: 'TEST09',
        generation_id: 'g1', note: 'honest note', team: 'ARSENAL',
        venue: 'CHELSEA', legs: [singleLeg], ...over }
        : row.key === 'signed_final_4' ? { ...row, status: 'BOOKED',
          primary_state: 'bookable', code: 'FINAL4',
          legs: finalLegs } : row) } });
  const records = [reload[0],
    { category: 'featured12_single_pick', code: 'TEST09',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [tuple(singleLeg)] },
    { category: 'featured12_signed_final_4', code: 'FINAL4',
      generation_id: 'g1', booking_reload_exact: true,
      legs: finalLegs.map(tuple) }];
  const produced = produceBookingReceipts(withSingle(), records);
  assert.equal(produced.ok, true);
  // Slot 12 Signed Final 4 serves with its actual code.
  const finalReceipt = produced.artefact.receipts
    .find((receipt) => receipt.code === 'FINAL4');
  assert.deepEqual(finalReceipt.categories,
    ['featured12_signed_final_4']);
  // The artefact copies no arbitrary row fields: honest team,
  // venue and note text serve on the row and stay off the
  // receipt, and each receipt leg carries the tuple only.
  const singleReceipt = produced.artefact.receipts
    .find((receipt) => receipt.code === 'TEST09');
  assert.deepEqual(Object.keys(singleReceipt).sort(),
    ['booking_reload_exact', 'categories', 'category', 'code',
      'generation_id', 'legs']);
  assert.equal('note' in singleReceipt, false);
  assert.equal('team' in singleReceipt, false);
  assert.equal('venue' in singleReceipt, false);
  assert.deepEqual(Object.keys(singleReceipt.legs[0]).sort(),
    ['event_id', 'fixture', 'market', 'outcome', 'specifier']);
  // A canonical link carrying the row code serves. An extra
  // code claim, nested or in a link, refuses.
  assert.equal(produceBookingReceipts(withSingle({
    sportybet_link:
      'https://www.sportybet.com/ng/?shareCode=TEST09' }),
    records).ok, true);
  for (const over of [
    { nested: { booking_code: 'TEST99' } },
    { sportybet_link:
      'https://www.sportybet.com/ng/?shareCode=TEST99' },
    { key: 'feeling_lucky' },
    { source_key: 'feeling_lucky' },
    { sourceKey: 'other_pick' },
    { rowId: 'featured12_other_pick' },
    { name: 'Feeling Lucky' },
    { slot: 12 },
    { section: 'whatsapp' },
    { type: 'accumulator' },
    { shareCode: 'TEST99' },
  ]) {
    assert.equal(produceBookingReceipts(
      withSingle(over), records).ok, false, JSON.stringify(over));
  }
});

test('structural basket codes bound to cleaned legs', () => {
  const basketBoard = (secondFixture) => ({ ...board,
    featured12: { slips: board.featured12.slips.map((row) =>
      row.key === 'singles_basket' ? { ...row, status: 'BOOKED',
        primary_state: 'bookable', code: 'TEST09',
        booking_codes: ['TEST09', 'TEST99', 'TEST98'],
        subentries: [{ code: 'TEST09' }, { code: 'TEST99' },
          { code: 'TEST98' }],
        legs: [
          { fixture: 'Arsenal v Chelsea', market: 'Over',
            outcome: 'Yes', specifier: '1.5', odds: 1.8,
            event_id: 'sr:match:21' },
          { fixture: secondFixture, market: 'Over',
            outcome: 'Yes', specifier: '1.5', odds: 1.8,
            event_id: 'sr:match:22' },
          { fixture: 'Liverpool v Everton', market: 'Over',
            outcome: 'Yes', specifier: '1.5', odds: 1.8,
            event_id: 'sr:match:23' }] } : row) } });
  const basketRecords = (secondFixture) => [reload[0],
    { category: 'featured12_singles_basket', code: 'TEST09',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [
        { fixture: 'Arsenal v Chelsea', market: 'Over',
          outcome: 'Yes', specifier: '1.5',
          event_id: 'sr:match:21' },
        { fixture: secondFixture, market: 'Over', outcome: 'Yes',
          specifier: '1.5', event_id: 'sr:match:22' },
        { fixture: 'Liverpool v Everton', market: 'Over',
          outcome: 'Yes', specifier: '1.5',
          event_id: 'sr:match:23' }] },
    { category: 'featured12_singles_basket#1', code: 'TEST99',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [{ fixture: secondFixture, market: 'Over',
        outcome: 'Yes', specifier: '1.5',
        event_id: 'sr:match:22' }] },
    { category: 'featured12_singles_basket#2', code: 'TEST98',
      generation_id: 'g1', booking_reload_exact: true,
      legs: [{ fixture: 'Liverpool v Everton', market: 'Over',
        outcome: 'Yes', specifier: '1.5',
        event_id: 'sr:match:23' }] }];
  // Honest basket legs serve with every bound code.
  assert.equal(produceBookingReceipts(
    basketBoard('Chelsea v Arsenal'),
    basketRecords('Chelsea v Arsenal')).ok, true);
  // A leg fixture carrying the second code as text, plain or
  // folded through confusables, earns no receipt.
  for (const fixture of ['TEST99 v Chelsea',
    '\u0422\u0415ST99 v Chelsea',
    '\u1d1b\u1d07\ua731\u1d1b99 v Chelsea',
    'TEST\u0669\u0669 v Chelsea',
    '\u{1f1f9}\u{1f1ea}\u{1f1f8}\u{1f1f9}99 v Chelsea',
    'TEST\ufe0f99 v Chelsea']) {
    assert.equal(produceBookingReceipts(
      basketBoard(fixture), basketRecords(fixture)).ok, false,
      fixture);
  }
});
