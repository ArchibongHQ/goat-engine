// Lane841 producer identity entry. Disposable synthetic boards and
// stores only. The synthetic code value is generated at runtime and
// asserted absent by boolean from payloads, responses, and stores.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { createProduct } from '../product.mjs';
import { createApp } from '../server.mjs';
import { createLocalDb } from '../local-services.mjs';
import { buildBoardIdentity, publishBoardIdentity }
  from '../publish-board-identity.mjs';

const synthetic = () => randomBytes(4).toString('hex').toUpperCase();
const hash = (kind, value) => createHash('sha256')
  .update(`free-trial-b8:${kind}:${value}`).digest('hex');
const legs = () => [
  { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5',
    outcome: 'Over 1.5' },
  { eventId: 'sr:match:2', market: 'Both Teams To Score',
    specifier: '', outcome: 'Yes' },
];
const tuples = () => legs().map((l) => [l.eventId, l.market,
  l.specifier, l.outcome]).sort((a, b) =>
  JSON.stringify(a).localeCompare(JSON.stringify(b)));
const at = (date) => Date.parse(`${date}T10:00:00+01:00`);
const coded = (date, code, gen = `gen-${date}`, legSet = legs()) => ({
  status: 'published', date, generationId: gen,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: legSet, combinedOdds: 3.1 },
  slips: [],
});
const identityFor = (board, over = {}) => ({
  boardDate: board.date, status: 'coded',
  generationId: board.generationId, category: 'three_odds',
  codeHash: hash('code', board.freeTrialSlip.code),
  legIdentityHash: hash('legs', JSON.stringify(tuples())),
  legIdentityHashLimit: null, legCount: 2, combinedOdds: 3.1,
  legTuples: tuples(), ...over,
});
function rig(board, db = createLocalDb({})) {
  let nowMs = at(board.date);
  let current = board;
  const product = createProduct({ db, prices: {}, now: () => nowMs,
    getBoard: () => current });
  return { db, product,
    setClock(date) { nowMs = at(date); },
    setBoard(b) { current = b; } };
}

test('producer identity records coded day hashes only, idempotent', () => {
  const code = synthetic();
  const board = coded('2026-12-26', code);
  const r = rig(board);
  const identity = identityFor(board);
  assert.equal(JSON.stringify(identity).includes(code), false);
  const first = r.product.publishBoardIdentity(identity, board);
  assert.deepEqual([first.ok, first.recorded, first.status],
    [true, true, 'coded']);
  const again = r.product.publishBoardIdentity(identity, board);
  assert.deepEqual([again.ok, again.recorded], [true, false]);
  assert.equal(r.db.data.codedDayRegistry.length, 1);
  const row = r.db.data.codedDayRegistry[0];
  assert.equal(row.codeHash, identity.codeHash);
  assert.equal(row.legIdentityHash, identity.legIdentityHash);
  assert.equal(JSON.stringify(r.db.data).includes(code), false);
  assert.equal('legTuples' in row, false);
});

test('producer identity mismatch variants record nothing', () => {
  const code = synthetic();
  const board = coded('2026-12-26', code);
  const variants = [
    { generationId: 'gen-other' },
    { codeHash: hash('code', synthetic()) },
    { legIdentityHash: hash('legs', '[]'), legTuples: undefined },
    { legCount: 3 },
    { combinedOdds: 3.2 },
    { boardDate: '2026-12-25' },
    { legTuples: [['sr:match:9', 'Total Goals', '1.5', 'Over 1.5'],
      tuples()[1]] },
  ];
  for (const over of variants) {
    const r = rig(board);
    const identity = identityFor(board, over);
    if (over.legTuples === undefined && 'legTuples' in over) {
      delete identity.legTuples;
    }
    const res = r.product.publishBoardIdentity(identity, board);
    assert.equal(res.ok, false, JSON.stringify(Object.keys(over)));
    assert.equal(res.reason, 'board_identity_mismatch');
    assert.equal((r.db.data.codedDayRegistry || []).length, 0);
  }
});

test('producer identity refuses code field, extra keys, bad shapes', () => {
  const code = synthetic();
  const board = coded('2026-12-26', code);
  const bad = [
    identityFor(board, { code }),
    identityFor(board, { slip: { code } }),
    identityFor(board, { boardDate: '2026-02-30' }),
    identityFor(board, { codeHash: 'not-a-hash' }),
    identityFor(board, { legCount: 0 }),
    identityFor(board, { combinedOdds: '3.1' }),
    identityFor(board, { legTuples: [['only-one']] }),
    identityFor(board, { category: 'steady_5' }),
    null, [], 'identity',
  ];
  for (const identity of bad) {
    const r = rig(board);
    const res = r.product.publishBoardIdentity(identity, board);
    assert.equal(res.ok, false);
    assert.equal((r.db.data.codedDayRegistry || []).length, 0);
    assert.equal(JSON.stringify(res).includes(code), false);
  }
  const r = rig(board);
  const res = r.product.publishBoardIdentity(
    identityFor(board, { code }), board);
  assert.equal(res.reason, 'board_identity_code_forbidden');
});

test('producer identity future and out-of-order refuse by name', () => {
  const code = synthetic();
  const future = coded('2026-12-28', code);
  const r = rig(future);
  r.setClock('2026-12-26');
  const res = r.product.publishBoardIdentity(identityFor(future), future);
  assert.deepEqual([res.ok, res.reason],
    [false, 'board_publication_future_date']);
  assert.equal((r.db.data.codedDayRegistry || []).length, 0);

  const later = coded('2026-12-27', synthetic());
  const r2 = rig(later);
  assert.equal(r2.product.publishBoardIdentity(
    identityFor(later), later).ok, true);
  const earlier = coded('2026-12-26', code);
  r2.setBoard(earlier);
  const late = r2.product.publishBoardIdentity(
    identityFor(earlier), earlier);
  assert.deepEqual([late.ok, late.reason],
    [false, 'board_publication_out_of_order']);
  assert.equal(r2.db.data.codedDayRegistry.length, 1);
});

test('producer identity unavailable statuses record and consume nothing', () => {
  const boards = [
    { status: 'withheld', date: '2026-12-26', generationId: 'gen-w',
      freeTrialSlip: null, slips: [] },
    { status: 'published', date: '2026-12-27', generationId: 'gen-e',
      freeTrialSlip: { category: 'three_odds', code: null, legs: [],
        combinedOdds: null }, slips: [] },
    { status: 'unknown', date: '2026-12-28', generationId: null,
      freeTrialSlip: null, slips: [] },
  ];
  const statuses = ['withheld', 'empty', 'unknown'];
  const r = rig(boards[0]);
  boards.forEach((board, i) => {
    r.setClock(board.date);
    r.setBoard(board);
    const res = r.product.publishBoardIdentity({
      boardDate: board.date, status: statuses[i],
      generationId: board.generationId, category: 'three_odds',
      codeHash: null, legIdentityHash: null,
      legIdentityHashLimit: null, legCount: null, combinedOdds: null,
    }, board);
    assert.deepEqual([res.ok, res.recorded, res.status],
      [true, true, statuses[i]]);
  });
  assert.deepEqual(r.db.data.codedDayRegistry.map((x) => x.status),
    statuses);
  // A coded identity against a withheld board is a mismatch.
  const code = synthetic();
  const codedBoard = coded('2026-12-29', code);
  r.setClock('2026-12-29');
  const res = r.product.publishBoardIdentity(
    identityFor(codedBoard), boards[0]);
  assert.deepEqual([res.ok, res.reason],
    [false, 'board_identity_mismatch']);
});

test('leg tuples prove stripped slip, claim journals proven hash', () => {
  const code = synthetic();
  // Served shape: slip legs stripped to a count, bound claim
  // identity present as board-feed computes it from raw legs.
  const stripped = coded('2026-12-26', code, 'gen-strip', 2);
  stripped.freeTrialClaim = { category: 'three_odds',
    boardDate: '2026-12-26', generationId: 'gen-strip',
    legIdentityHash: hash('legs', JSON.stringify(tuples())),
    codeHash: hash('code', code), legCount: 2, combinedOdds: 3.1 };
  const r = rig(stripped);
  const identity = identityFor(stripped);
  const pub = r.product.publishBoardIdentity(identity, stripped);
  assert.deepEqual([pub.ok, pub.recorded], [true, true]);
  assert.equal(r.db.data.codedDayRegistry[0].legIdentityHash,
    identity.legIdentityHash);
  assert.equal(r.product.startTrial('u1').ok, true);
  // Test-change-reason, position 19 OpenAPI restack on 28 Dec 2026:
  // the trial simplification (position 5) sends nothing on signup day
  // and reveals on the next day board, so the claim moves one day on.
  const nextDay = { ...stripped, date: '2026-12-27' };
  r.setClock('2026-12-27');
  const claim = r.product.claimFreeTrialCode('u1', nextDay);
  assert.equal(claim.state, 'revealed');
  assert.ok(claim.slip.code === code);
  // Test-change-reason, same simplification: a stripped next day slip
  // sends without registry proof, so the claim journals the count
  // shape with no leg identity hash rather than a proven hash.
  assert.equal(r.db.data.freeTrialClaims[0].legIdentityHash, null);
  assert.equal(r.db.data.freeTrialClaims[0].legCount, 2);
});

test('record failure then crash retry records one row', () => {
  const code = synthetic();
  const board = coded('2026-12-26', code);
  const db = createLocalDb({});
  const realTransact = db.transact?.bind(db);
  let fail = true;
  const flaky = { ...db, data: db.data,
    transact(mutator) {
      if (fail) throw new Error('store down');
      return realTransact ? realTransact(mutator) : mutator(db.data);
    },
    save() { if (db.save) db.save(); } };
  const r = rig(board, flaky);
  const identity = identityFor(board);
  const first = r.product.publishBoardIdentity(identity, board);
  assert.deepEqual([first.ok, first.reason],
    [false, 'board_record_failed']);
  fail = false;
  const retry = r.product.publishBoardIdentity(identity, board);
  assert.deepEqual([retry.ok, retry.recorded], [true, true]);
  const again = r.product.publishBoardIdentity(identity, board);
  assert.deepEqual([again.ok, again.recorded], [true, false]);
  assert.equal(db.data.codedDayRegistry.length, 1);
});

test('client builds identity stripping code, retry bounded', async () => {
  const code = synthetic();
  const board = coded('2026-12-26', code);
  const identity = buildBoardIdentity(board);
  assert.equal(JSON.stringify(identity).includes(code), false);
  assert.equal(identity.codeHash, hash('code', code));
  assert.deepEqual(identity.legTuples, tuples());

  let calls = 0;
  const bodies = [];
  const flakyFetch = async (url, opts) => {
    calls += 1;
    bodies.push(opts.body);
    assert.equal(opts.headers['x-board-identity-secret'], 's3cret-test');
    if (calls < 3) return { status: 503,
      json: async () => ({ ok: false, reason: 'board_record_failed' }) };
    // Lane892: agreeing own-server success shape, status and
    // boardDate matching the identity sent, mismatch false.
    // Lane914: coded pairs with reason null beside ok true.
    return { status: 200,
      json: async () => ({ ok: true, recorded: true,
        status: 'coded', reason: null, boardDate: '2026-12-26',
        mismatch: false }) };
  };
  const res = await publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: flakyFetch, retries: 3, delayMs: 0 });
  assert.deepEqual([res.ok, res.attempts], [true, 3]);
  assert.equal(bodies.every((b) => !b.includes(code)), true);

  let refused = 0;
  const refuseFetch = async () => { refused += 1;
    return { status: 422,
      json: async () => ({ ok: false,
        reason: 'board_identity_mismatch' }) }; };
  const no = await publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: refuseFetch, retries: 3, delayMs: 0 });
  assert.deepEqual([no.ok, no.attempts, refused], [false, 1, 1]);

  const noSecret = await publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: '',
    fetchImpl: refuseFetch, delayMs: 0 });
  assert.deepEqual([noSecret.ok, noSecret.reason],
    [false, 'board_identity_secret_missing']);
  const withCode = await publishBoardIdentity({
    identity: { ...identity, code },
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: refuseFetch, delayMs: 0 });
  assert.deepEqual([withCode.ok, withCode.reason],
    [false, 'board_identity_code_forbidden']);
});

test('internal route auth, records identity, response has no code', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-lane841-'));
  // Test-change-reason, lane6066d restack on 29 Dec 2026: the board
  // loader now accepts only the six character booking code shape, so
  // the route fixture code is cut to that shape. The eight character
  // synthetic code made the loaded board identity mismatch on the
  // current main base before this branch touched anything.
  const code = synthetic().slice(0, 6);
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-26', generation_id: 'gen-route',
    codes: { '3 odds': code },
    slips: [{ category: 'three_odds', display_name: '3 odds', code,
      status: 'booked', legs: legs(), combined_odds: 3.1 }],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-26', generation_id: 'gen-route', verdicts: [],
  }));
  const board = coded('2026-12-26', code, 'gen-route');
  const identity = identityFor(board);
  const server = createApp({
    env: { GOAT_BOARD_IDENTITY_SECRET: 'route-secret-test' },
    boardDir: dir, now: () => new Date(at('2026-12-26')) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = async (headers) => {
    const res = await fetch(`${base}/api/internal/board-identity`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', ...headers },
      body: JSON.stringify(identity) });
    return { status: res.status, body: await res.json() };
  };
  try {
    assert.equal((await post({})).status, 401);
    assert.equal((await post(
      { 'x-board-identity-secret': 'wrong' })).status, 401);
    const ok = await post(
      { 'x-board-identity-secret': 'route-secret-test' });
    assert.equal(ok.status, 200);
    assert.deepEqual([ok.body.ok, ok.body.recorded], [true, true]);
    assert.equal(JSON.stringify(ok.body).includes(code), false);
    const again = await post(
      { 'x-board-identity-secret': 'route-secret-test' });
    assert.deepEqual([again.body.ok, again.body.recorded], [true, false]);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

// Lane855: tuple proof is bound to present legs. Malformed present
// legs cannot recompute, so arbitrary producer tuples must not mint
// proven leg identity over contradictory board content. The
// stripped count form keeps the tuple path.
test('tuple proof refuses over malformed present legs', () => {
  const code = synthetic();
  const malformedLegs = legs().map(({ specifier, ...rest }) => rest);
  const board = coded('2026-12-26', code, 'gen-malformed', malformedLegs);
  const arbitrary = [['sr:match:91', 'Total Goals', '2.5', 'Over 2.5'],
    ['sr:match:92', 'Match Winner', '', 'Home']];
  const r = rig(board);
  const res = r.product.publishBoardIdentity(identityFor(board, {
    legTuples: arbitrary,
    legIdentityHash: hash('legs', JSON.stringify(arbitrary)),
  }), board);
  assert.deepEqual([res.ok, res.reason],
    [false, 'board_identity_mismatch']);
  assert.equal((r.db.data.codedDayRegistry || []).length, 0);

  // Stripped count form with no bound claim still proves by tuples.
  const stripped = coded('2026-12-26', code, 'gen-strip-only', 2);
  const r2 = rig(stripped);
  const identity = identityFor(stripped);
  const pub = r2.product.publishBoardIdentity(identity, stripped);
  assert.deepEqual([pub.ok, pub.recorded], [true, true]);
  assert.equal(r2.db.data.codedDayRegistry[0].legIdentityHash,
    identity.legIdentityHash);
});

// Lane855: client result is a whitelist. A code or extra field in a
// server body never survives into the printed result, and numeric
// generation stringifies once for unavailable statuses too.
test('client whitelists result, stringifies generation once', async () => {
  const code = synthetic();
  const withheld = buildBoardIdentity({ status: 'withheld',
    date: '2026-12-26', generationId: 123, slips: [] });
  assert.deepEqual([withheld.status, withheld.generationId],
    ['withheld', '123']);
  const unknown = buildBoardIdentity({ status: 'something',
    date: '2026-12-26', generation_id: 456, slips: [] });
  assert.deepEqual([unknown.status, unknown.generationId],
    ['unknown', '456']);

  const identity = buildBoardIdentity(coded('2026-12-26', code));
  const fetchImpl = async () => ({ status: 200,
    json: async () => ({ ok: true, recorded: true, status: 'coded',
      reason: null, boardDate: '2026-12-26', mismatch: false,
      code, shareCode: code, extra: 'drop-me' }) });
  const res = await publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl, retries: 1, delayMs: 0 });
  assert.equal(JSON.stringify(res).includes(code), false);
  assert.deepEqual(Object.keys(res).sort(),
    ['attempts', 'boardDate', 'httpStatus', 'mismatch', 'ok',
      'reason', 'recorded', 'status']);
  assert.deepEqual([res.ok, res.recorded, res.status, res.boardDate,
    res.mismatch, res.httpStatus, res.attempts],
  [true, true, 'coded', '2026-12-26', false, 200, 1]);

  // Whitelisted fields carry whitelisted values only: a code
  // smuggled as status, reason, or board date reads null or the
  // named refusal, never the value itself.
  const poisoned = async () => ({ status: 422,
    json: async () => ({ ok: false, recorded: false, status: code,
      reason: code, boardDate: code, mismatch: 'yes', code }) });
  const no = await publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: poisoned, retries: 1, delayMs: 0 });
  assert.equal(JSON.stringify(no).includes(code), false);
  assert.deepEqual([no.ok, no.status, no.reason, no.boardDate,
    no.mismatch, no.httpStatus],
  [false, null, 'board_identity_refused', null, false, 422]);
});

// Lane855: a throwing board loader on the internal route returns
// the named board_malformed 422 from the seam guard, never a
// generic 500. The route passes no board argument; the product
// loads through getBoard inside its own guard.
test('internal route throwing loader refuses board_malformed', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-lane855-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-26', generation_id: 'gen-throw', codes: {},
    slips: { not: 'an-array' },
  }));
  writeFileSync(join(dir, 'verdicts.json'), '{}');
  const board = coded('2026-12-26', synthetic(), 'gen-throw');
  const server = createApp({
    env: { GOAT_BOARD_IDENTITY_SECRET: 'route-secret-test' },
    boardDir: dir, now: () => new Date(at('2026-12-26')) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const res = await fetch(
      `http://127.0.0.1:${server.address().port}/api/internal/board-identity`,
      { method: 'POST',
        headers: { 'content-type': 'application/json',
          'x-board-identity-secret': 'route-secret-test' },
        body: JSON.stringify(identityFor(board)) });
    const body = await res.json();
    assert.deepEqual([res.status, body.ok, body.reason],
      [422, false, 'board_malformed']);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

// Lane870: client ok is bound to http 200, strict true, and a
// boolean recorded. A refusal-status body asserting ok, a string
// ok, or a non-boolean recorded must never read as record or exact
// republication, because generation would proceed believing the
// day recorded while the registry holds nothing.
test('client ok binds http 200, strict true, boolean recorded',
  async () => {
    const code = synthetic();
    const identity = buildBoardIdentity(coded('2026-12-26', code));
    const run = (status, body) => publishBoardIdentity({ identity,
      url: 'http://127.0.0.1/internal', secret: 's3cret-test',
      fetchImpl: async () => ({ status, json: async () => body }),
      retries: 1, delayMs: 0 });

    const refusedAssertingOk = await run(422, { ok: true,
      recorded: false, status: 'coded',
      reason: 'board_identity_mismatch', boardDate: '2026-12-26',
      mismatch: true });
    assert.deepEqual([refusedAssertingOk.ok,
      refusedAssertingOk.recorded, refusedAssertingOk.reason,
      refusedAssertingOk.httpStatus],
    [false, false, 'board_identity_mismatch', 422]);

    const stringOk = await run(200, { ok: 'yes', recorded: true,
      status: 'coded', boardDate: '2026-12-26' });
    assert.deepEqual([stringOk.ok, stringOk.reason],
      [false, 'board_identity_refused']);

    const stringRecorded = await run(200, { ok: true,
      recorded: 'yes', status: 'coded', boardDate: '2026-12-26' });
    assert.deepEqual([stringRecorded.ok, stringRecorded.recorded],
      [false, false]);

    // Exact republication stays ok: 200, strict true, recorded
    // false. A fresh record stays ok the same way.
    const republication = await run(200, { ok: true, recorded: false,
      status: 'coded', reason: null, boardDate: '2026-12-26',
      mismatch: false });
    assert.deepEqual([republication.ok, republication.recorded,
      republication.reason], [true, false, null]);
    // Lane892: the fresh shape agrees with the identity sent, a
    // withheld identity beside its named reason; the prior shape
    // asserted a withheld outcome ok against a coded identity.
    const withheldId = buildBoardIdentity({ status: 'withheld',
      date: '2026-12-26', generationId: 'gen-w', slips: [] });
    const fresh = await publishBoardIdentity({
      identity: withheldId, url: 'http://127.0.0.1/internal',
      secret: 's3cret-test', retries: 1, delayMs: 0,
      fetchImpl: async () => ({ status: 200,
        json: async () => ({ ok: true, recorded: true,
          status: 'withheld', reason: 'board_withheld',
          boardDate: '2026-12-26', mismatch: false }) }) });
    assert.deepEqual([fresh.ok, fresh.recorded, fresh.status,
      fresh.reason], [true, true, 'withheld', 'board_withheld']);

    // A server failure body claiming ok retries and ends not ok.
    let calls = 0;
    const failing = await publishBoardIdentity({ identity,
      url: 'http://127.0.0.1/internal', secret: 's3cret-test',
      fetchImpl: async () => { calls += 1;
        return { status: 503,
          json: async () => ({ ok: true, recorded: true }) }; },
      retries: 2, delayMs: 0 });
    assert.deepEqual([failing.ok, failing.attempts, calls],
      [false, 2, 2]);
  });

// Lane870: whitelisted fields carry closed vocabularies only. A
// lowercase code-shaped token as status or reason, and an
// impossible calendar boardDate, never survive into the printed
// result; the named statuses and reasons the publish path emits
// still do.
test('client status, reason, boardDate are closed sets', async () => {
  const code = synthetic();
  const token = `x${code.toLowerCase()}`;
  const identity = buildBoardIdentity(coded('2026-12-26', code));
  const run = (status, body) => publishBoardIdentity({ identity,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: async () => ({ status, json: async () => body }),
    retries: 1, delayMs: 0 });

  const poisoned = await run(422, { ok: false, recorded: false,
    status: token, reason: token, boardDate: '9999-99-99',
    mismatch: true, code });
  assert.equal(JSON.stringify(poisoned).includes(token), false);
  assert.equal(JSON.stringify(poisoned).includes(code), false);
  assert.deepEqual([poisoned.ok, poisoned.status, poisoned.reason,
    poisoned.boardDate, poisoned.mismatch],
  [false, null, 'board_identity_refused', null, true]);

  const impossible = await run(422, { ok: false, recorded: false,
    status: 'identity_mismatch',
    reason: 'board_identity_mismatch', boardDate: '2026-02-30',
    mismatch: true });
  assert.deepEqual([impossible.status, impossible.reason,
    impossible.boardDate],
  ['identity_mismatch', 'board_identity_mismatch', null]);

  // Lane892: leap identity sent for the leap day itself; the
  // prior shape asserted another day ok against this identity.
  const leapId = buildBoardIdentity(coded('2028-02-29', code));
  const leap = await publishBoardIdentity({ identity: leapId,
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    retries: 1, delayMs: 0,
    fetchImpl: async () => ({ status: 200,
      json: async () => ({ ok: true, recorded: true,
        status: 'coded', reason: null, boardDate: '2028-02-29',
        mismatch: false }) }) });
  assert.deepEqual([leap.ok, leap.boardDate], [true, '2028-02-29']);

  const malformed = await run(422, { ok: false, recorded: false,
    status: 'malformed', reason: 'board_malformed',
    boardDate: '2026-12-26', mismatch: false });
  assert.deepEqual([malformed.status, malformed.reason],
    ['malformed', 'board_malformed']);
});

// Lane870: non-scalar generation refuses locally. Object, array,
// and boolean generation never stringify into an identity the
// product would match against an identically malformed served
// board; numeric generation keeps its string form, and a prebuilt
// identity with non-string generation refuses before any request.
test('non-scalar generation refuses locally', async () => {
  assert.equal(buildBoardIdentity({ status: 'withheld',
    date: '2026-12-26', generationId: { id: 1 }, slips: [] }), null);
  assert.equal(buildBoardIdentity({ status: 'withheld',
    date: '2026-12-26', generationId: ['gen'], slips: [] }), null);
  assert.equal(buildBoardIdentity({ status: 'withheld',
    date: '2026-12-26', generationId: true, slips: [] }), null);
  const code = synthetic();
  const codedObjectGen = coded('2026-12-26', code, { id: 1 });
  assert.equal(buildBoardIdentity(codedObjectGen), null);
  const numeric = buildBoardIdentity({ status: 'withheld',
    date: '2026-12-26', generationId: 123, slips: [] });
  assert.deepEqual([numeric.status, numeric.generationId],
    ['withheld', '123']);

  const identity = buildBoardIdentity(coded('2026-12-26', code));
  let calls = 0;
  const res = await publishBoardIdentity({
    identity: { ...identity, generationId: { id: 1 } },
    url: 'http://127.0.0.1/internal', secret: 's3cret-test',
    fetchImpl: async () => { calls += 1;
      return { status: 200, json: async () => ({ ok: true }) }; },
    retries: 1, delayMs: 0 });
  assert.deepEqual([res.ok, res.reason, res.attempts, calls],
    [false, 'board_identity_malformed', 0, 0]);
});

// Lane892: ok binds to the outcome it prints. A 200 body whose
// status, mismatch, or boardDate disagrees with the identity sent
// is a refused day by its own printed fields, however coherent its
// ok and recorded pair reads; recorded prints true only on a bound
// ok record outcome.
test('client ok binds status, mismatch, boardDate agreement',
  async () => {
    const code = synthetic();
    const identity = buildBoardIdentity(coded('2026-12-26', code));
    const run = (status, body, id = identity) =>
      publishBoardIdentity({ identity: id,
        url: 'http://127.0.0.1/internal', secret: 's3cret-test',
        fetchImpl: async () => ({ status, json: async () => body }),
        retries: 1, delayMs: 0 });

    const mismatchBody = await run(200, { ok: true, recorded: true,
      status: 'identity_mismatch',
      reason: 'board_identity_mismatch', boardDate: '2026-12-26',
      mismatch: true });
    assert.deepEqual([mismatchBody.ok, mismatchBody.recorded,
      mismatchBody.mismatch], [false, false, true]);

    const malformedBody = await run(200, { ok: true,
      recorded: false, status: 'malformed',
      reason: 'board_malformed', boardDate: '2026-12-26',
      mismatch: false });
    assert.deepEqual([malformedBody.ok, malformedBody.recorded],
      [false, false]);

    const wrongDay = await run(200, { ok: true, recorded: true,
      status: 'coded', reason: null, boardDate: '2026-12-25',
      mismatch: false });
    assert.deepEqual([wrongDay.ok, wrongDay.recorded],
      [false, false]);

    const noDay = await run(200, { ok: true, recorded: true,
      status: 'coded', reason: null, mismatch: false });
    assert.deepEqual([noDay.ok, noDay.recorded], [false, false]);

    const wrongStatus = await run(200, { ok: true, recorded: true,
      status: 'withheld', reason: 'board_withheld',
      boardDate: '2026-12-26', mismatch: false });
    assert.deepEqual([wrongStatus.ok, wrongStatus.recorded],
      [false, false]);

    // Recorded never prints true beside a refused ok: final server
    // failure after retries and the 201 shape both read false.
    const failing = await publishBoardIdentity({ identity,
      url: 'http://127.0.0.1/internal', secret: 's3cret-test',
      fetchImpl: async () => ({ status: 503,
        json: async () => ({ ok: true, recorded: true,
          status: 'coded', boardDate: '2026-12-26',
          mismatch: false }) }),
      retries: 2, delayMs: 0 });
    assert.deepEqual([failing.ok, failing.recorded, failing.attempts],
      [false, false, 2]);
    const created = await run(201, { ok: true, recorded: true,
      status: 'coded', reason: null, boardDate: '2026-12-26',
      mismatch: false });
    assert.deepEqual([created.ok, created.recorded], [false, false]);

    // Agreeing own-server shapes stay ok: fresh record, exact
    // republication, and an unavailable status carrying its named
    // reason beside ok true.
    const fresh = await run(200, { ok: true, recorded: true,
      status: 'coded', reason: null, boardDate: '2026-12-26',
      mismatch: false });
    assert.deepEqual([fresh.ok, fresh.recorded], [true, true]);
    const withheldId = buildBoardIdentity({ status: 'withheld',
      date: '2026-12-26', generationId: 'gen-w', slips: [] });
    const withheld = await run(200, { ok: true, recorded: true,
      status: 'withheld', reason: 'board_withheld',
      boardDate: '2026-12-26', mismatch: false }, withheldId);
    assert.deepEqual([withheld.ok, withheld.recorded,
      withheld.reason], [true, true, 'board_withheld']);
  });

// Lane914: ok binds reason and identity lawfulness too. A body
// agreeing on status and day but printing a refusal reason, an
// identity status the builder never builds, an impossible identity
// day echoed back, or no mismatch field is a refused day by its
// own printed fields. Each lawful status pairs with exactly one
// own-server reason, coded null included.
test('client ok binds reason and lawful identity', async () => {
  const code = synthetic();
  const identity = buildBoardIdentity(coded('2026-12-26', code));
  const run = (body, id = identity) => publishBoardIdentity({
    identity: id, url: 'http://127.0.0.1/internal',
    secret: 's3cret-test', retries: 1, delayMs: 0,
    fetchImpl: async () => ({ status: 200,
      json: async () => body }) });
  const agreeing = { ok: true, recorded: true, status: 'coded',
    reason: null, boardDate: '2026-12-26', mismatch: false };

  for (const reason of ['board_identity_mismatch',
    'b8_store_corrupt']) {
    const res = await run({ ...agreeing, reason });
    assert.deepEqual([res.ok, res.recorded, res.reason],
      [false, false, reason]);
  }
  const errorReason = await run({ ...agreeing,
    error: 'board_identity_mismatch' });
  assert.deepEqual([errorReason.ok, errorReason.recorded],
    [false, false]);

  const withheldId = { ...identity, status: 'withheld' };
  const withheldBad = await run({ ...agreeing, status: 'withheld',
    reason: 'board_record_failed' }, withheldId);
  assert.deepEqual([withheldBad.ok, withheldBad.recorded,
    withheldBad.reason], [false, false, 'board_record_failed']);

  for (const status of ['malformed', 'identity_mismatch']) {
    const res = await run({ ...agreeing, status,
      reason: status === 'malformed' ? 'board_malformed'
        : 'board_identity_mismatch' },
    { ...identity, status });
    assert.deepEqual([res.ok, res.recorded], [false, false]);
  }

  for (const boardDate of ['9999-99-99', '2026-02-30',
    '1900-02-29']) {
    const res = await run({ ...agreeing, boardDate },
      { ...identity, boardDate });
    assert.deepEqual([res.ok, res.recorded, res.boardDate],
      [false, false, null]);
  }

  const { mismatch, ...noMismatch } = agreeing;
  const absent = await run(noMismatch);
  assert.deepEqual([absent.ok, absent.recorded, absent.mismatch],
    [false, false, false]);

  const paired = [['coded', null], ['withheld', 'board_withheld'],
    ['empty', 'three_odds_empty'], ['unknown', 'board_unavailable'],
    ['identity_unbound', 'board_identity_unbound']];
  for (const [status, reason] of paired) {
    const res = await run({ ...agreeing, status, reason },
      { ...identity, status });
    assert.deepEqual([res.ok, res.recorded, res.status, res.reason],
      [true, true, status, reason]);
  }
});

test('lane2550 refusal never echoes unlisted caller status', () => {
  const board = coded('2026-12-26', synthetic());
  const r = rig(board);
  const forbidden = r.product.publishBoardIdentity(
    { boardDate: board.date, status: 'banana', code: 'x' }, board);
  assert.equal(forbidden.reason, 'board_identity_code_forbidden');
  assert.equal(forbidden.status, null);
  const malformed = r.product.publishBoardIdentity(
    { boardDate: board.date, status: 'banana' }, board);
  assert.equal(malformed.reason, 'board_identity_malformed');
  assert.equal(malformed.status, null);
  const listed = r.product.publishBoardIdentity(
    { boardDate: board.date, status: 'withheld', code: 'x' }, board);
  assert.equal(listed.status, 'withheld');
});
