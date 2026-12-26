// Lane1166 Free Trial adapter seven kill cases, synthetic only.
// A kill is simulated by throwing from the injected step after
// its side effect lands, then judging only durable state: the
// signed set, the coded-day registry, the serving pointer, the
// claim journal, and the reveal count. The runner result of a
// killed run is never trusted as proof. Each case names exactly
// two lawful end states and asserts the observed state is one of
// them. Pointer moved with identity unrecorded and a reveal that
// lands without a registry row is red. Reveal count above one is
// red. Synthetic code and secret values are asserted absent by
// boolean from every surface the harness touches, never printed.
// If any case goes red and is repaired, rerun this whole file
// from case one; a repaired case alone is never a pass.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createProduct } from '../product.mjs';
import { createLocalDb } from '../local-services.mjs';
import { completeGeneration } from '../publish-board-identity.mjs';

const SECRET = 'synthetic-secret-lane1166';
const DATE = '2026-12-26';
const at = (date) => Date.parse(`${date}T10:00:00+01:00`);
const legs = () => [
  { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5',
    outcome: 'Over 1.5' },
];
const coded = (code, gen = `gen-${DATE}`) => ({
  status: 'published', date: DATE, generationId: gen,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: legs(), combinedOdds: 3.1 },
  slips: [],
});
const withheldBefore = { status: 'withheld', date: '2026-12-25',
  freeTrialSlip: null, slips: [] };

class Kill extends Error {}

// One synthetic world: real product registry and claim path,
// injected signing and pointer steps, pointer held in memory.
function world({ db = createLocalDb({}) } = {}) {
  let board = withheldBefore;
  let nowMs = at('2026-12-25');
  const pointer = { generationId: null };
  const signed = [];
  const surfaces = [];
  const product = createProduct({ db, prices: {},
    now: () => nowMs, getBoard: () => board });
  product.startTrial('u1');
  nowMs = at(DATE);
  const registryRows = () => (db.data.codedDayRegistry || [])
    .filter((r) => r.boardDate === DATE);
  const state = () => ({
    signed: signed.length,
    recorded: registryRows().length,
    pointer: pointer.generationId,
    journal: (db.data.freeTrialClaims || []).length,
  });
  // Red law, checked in every case: a reveal may never land
  // while the identity is unrecorded, and never more than once.
  const assertNotRed = (reveals) => {
    assert.ok(reveals <= 1, 'reveal count above one is red');
    assert.ok(!(pointer.generationId && !registryRows().length
      && reveals > 0),
    'pointer moved, identity unrecorded, reveal landed is red');
  };
  const assertClean = (codes) => {
    const blob = surfaces.join('\n')
      + JSON.stringify(db.data);
    for (const code of codes) {
      assert.equal(blob.includes(code), false,
        'code value absent by boolean');
    }
    assert.equal(blob.includes(SECRET), false,
      'secret value absent by boolean');
  };
  const claim = (b) => {
    board = b;
    const result = product.claimFreeTrialCode('u1', b);
    surfaces.push(JSON.stringify({ state: result.state,
      reason: result.reason, slip: Boolean(result.slip) }));
    return result;
  };
  // killAt names the step that dies after its side effect:
  // signing, publication, pointer, or null for a clean run.
  // publishMode: registry (real product entry), record-failure
  // (injected), or wire (default path with fake fetch, secret
  // given or unset).
  const run = async (boards, { killAt = null,
    publishMode = 'registry', secret = SECRET } = {}) => {
    const byGen = new Map(boards.map((b) => [b.generationId, b]));
    let fetches = 0;
    const result = await completeGeneration({
      boards,
      signBundle: async (b) => {
        signed.push(b.generationId);
        if (killAt === 'signing') throw new Kill('signing');
        return { signedFor: b.generationId };
      },
      moveServingPointer: async (b) => {
        pointer.generationId = b.generationId;
        board = b;
        if (killAt === 'pointer') throw new Kill('pointer');
      },
      ...(publishMode === 'wire'
        ? { url: 'https://example.invalid/internal/board-identity',
          secret,
          fetchImpl: async (url, init) => {
            fetches += 1;
            surfaces.push(init.body);
            const identity = JSON.parse(init.body);
            const outcome = product.publishBoardIdentity(identity,
              byGen.get(identity.generationId));
            return { status: outcome.ok ? 200 : 409,
              json: async () => outcome };
          } }
        : { publishIdentity: async (identity) => {
          surfaces.push(JSON.stringify(identity));
          if (publishMode === 'record-failure') {
            return { ok: false, recorded: false,
              reason: 'board_record_failed' };
          }
          const outcome = product.publishBoardIdentity(identity,
            byGen.get(identity.generationId));
          if (killAt === 'publication') throw new Kill('publication');
          return outcome;
        } }),
    });
    surfaces.push(JSON.stringify(result));
    return { result, fetches };
  };
  return { db, product, pointer, signed, surfaces, state, claim,
    run, assertNotRed, assertClean,
    setBoard(b) { board = b; } };
}

// Exactly two lawful end states per case; observed must be one.
const assertLawful = (observed, lawfulA, lawfulB) => {
  const key = JSON.stringify(observed);
  assert.ok(key === JSON.stringify(lawfulA)
    || key === JSON.stringify(lawfulB),
  `observed ${key} is neither lawful end state`);
};

test('case 1 kill after signing: nothing recorded, pointer old',
  async () => {
    const code = 'SYNTHETIC-KILL-ONE';
    const w = world();
    const boards = [coded(code)];
    await w.run(boards, { killAt: 'signing' });
    assertLawful(w.state(),
      { signed: 1, recorded: 0, pointer: null, journal: 0 },
      { signed: 0, recorded: 0, pointer: null, journal: 0 });
    w.assertNotRed(0);
    const retry = await w.run(boards);
    assert.equal(retry.result.ok, true);
    const first = w.claim(boards[0]);
    const second = w.claim(boards[0]);
    const reveals = [first, second].filter((r) => r.slip).length;
    assert.equal(reveals, 1);
    w.assertNotRed(reveals);
    w.assertClean([code]);
  });

test('case 2 kill after publication: recorded once, retry exact',
  async () => {
    const code = 'SYNTHETIC-KILL-TWO';
    const w = world();
    const boards = [coded(code)];
    await w.run(boards, { killAt: 'publication' });
    assertLawful(w.state(),
      { signed: 1, recorded: 1, pointer: `gen-${DATE}`, journal: 0 },
      { signed: 1, recorded: 0, pointer: null, journal: 0 });
    const retry = await w.run(boards);
    assert.equal(retry.result.ok, true);
    assert.equal(w.state().recorded, 1);
    const reveals = [w.claim(boards[0]), w.claim(boards[0])]
      .filter((r) => r.slip).length;
    assert.equal(reveals, 1);
    w.assertNotRed(reveals);
    w.assertClean([code]);
  });

test('case 3 kill after pointer move: recorded, pointer new',
  async () => {
    const code = 'SYNTHETIC-KILL-THREE';
    const w = world();
    const boards = [coded(code)];
    await w.run(boards, { killAt: 'pointer' });
    assertLawful(w.state(),
      { signed: 1, recorded: 1, pointer: `gen-${DATE}`, journal: 0 },
      { signed: 1, recorded: 1, pointer: null, journal: 0 });
    const retry = await w.run(boards);
    assert.equal(retry.result.ok, true);
    const reveals = [w.claim(boards[0]), w.claim(boards[0])]
      .filter((r) => r.slip).length;
    assert.equal(reveals, 1);
    w.assertNotRed(reveals);
    w.assertClean([code]);
  });

test('case 4 kill inside registry transaction: whole or nothing',
  async () => {
    const code = 'SYNTHETIC-KILL-FOUR';
    const real = createLocalDb({});
    let armed = true;
    const db = {
      get data() { return real.data; },
      save: () => real.save(),
      transact: (mutator) => real.transact((data) => {
        const result = mutator(data);
        // Die after the registry mutation, before commit: the
        // transaction must roll the whole record back.
        if (armed && (data.codedDayRegistry || [])
          .some((r) => r.boardDate === DATE)) {
          armed = false;
          throw new Kill('registry-transaction');
        }
        return result;
      }),
    };
    const w = world({ db });
    const boards = [coded(code)];
    const killed = await w.run(boards);
    assert.equal(killed.result.revealBlockedByRecordFailure, true);
    assertLawful(w.state(),
      { signed: 1, recorded: 0, pointer: `gen-${DATE}`, journal: 0 },
      { signed: 1, recorded: 1, pointer: `gen-${DATE}`, journal: 0 });
    // Pointer moved with identity unrecorded: a claim now must
    // either refuse, or record first and only then reveal. A
    // reveal landing with no registry row is red.
    const early = w.claim(boards[0]);
    w.assertNotRed(early.slip ? 1 : 0);
    if (!early.slip) {
      const retry = await w.run(boards);
      assert.equal(retry.result.ok, true);
      assert.equal(w.state().recorded, 1);
      const reveals = [w.claim(boards[0]), w.claim(boards[0])]
        .filter((r) => r.slip).length;
      assert.equal(reveals, 1);
      w.assertNotRed(reveals);
    }
    w.assertClean([code]);
  });

test('case 5 same kill points with secret unset: no fetch, blocked',
  async () => {
    for (const killAt of ['signing', 'publication', 'pointer']) {
      const code = `SYNTHETIC-KILL-FIVE-${killAt.toUpperCase()}`;
      const w = world();
      const boards = [coded(code)];
      // Publication on the wire path with secret unset refuses
      // before any fetch; signing and pointer kills bracket it.
      const killed = await w.run(boards, {
        killAt: killAt === 'publication' ? null : killAt,
        publishMode: 'wire', secret: '' });
      assert.equal(killed.fetches, 0);
      assert.equal(killed.result.revealBlockedByRecordFailure, true);
      assertLawful(w.state(),
        { signed: 1, recorded: 0,
          pointer: killAt === 'signing' ? null : `gen-${DATE}`,
          journal: 0 },
        { signed: 0, recorded: 0, pointer: null, journal: 0 });
      const early = w.claim(boards[0]);
      w.assertNotRed(early.slip ? 1 : 0);
      if (!early.slip) {
        const retry = await w.run(boards, { publishMode: 'wire' });
        assert.equal(retry.result.ok, true);
        assert.equal(w.state().recorded, 1);
        const reveals = [w.claim(boards[0]), w.claim(boards[0])]
          .filter((r) => r.slip).length;
        assert.equal(reveals, 1);
        w.assertNotRed(reveals);
      }
      w.assertClean([code]);
    }
  });

test('case 6 kill under same-date replacement: one coded day',
  async () => {
    const codeA = 'SYNTHETIC-KILL-SIX-A';
    const codeB = 'SYNTHETIC-KILL-SIX-B';
    const w = world();
    const boards = [coded(codeA, 'gen-a'), coded(codeB, 'gen-b')];
    // Die after the replacement identity records, before its
    // pointer move completes the run.
    let publishes = 0;
    const killed = await completeGeneration({
      boards,
      signBundle: async (b) => ({ signedFor: b.generationId }),
      moveServingPointer: async (b) => {
        w.pointer.generationId = b.generationId;
        w.setBoard(b);
      },
      publishIdentity: async (identity) => {
        w.surfaces.push(JSON.stringify(identity));
        const outcome = w.product.publishBoardIdentity(identity,
          boards.find((b) => b.generationId
            === identity.generationId));
        publishes += 1;
        if (publishes === 2) throw new Kill('replacement');
        return outcome;
      },
    });
    w.surfaces.push(JSON.stringify(killed));
    assertLawful(
      { recorded: w.state().recorded, pointer: w.pointer.generationId,
        journal: w.state().journal },
      { recorded: 2, pointer: 'gen-b', journal: 0 },
      { recorded: 1, pointer: 'gen-a', journal: 0 });
    const retry = await w.run(boards);
    assert.equal(retry.result.ok, true);
    assert.equal(w.state().recorded, 2);
    assert.equal(w.pointer.generationId, 'gen-b');
    const reveals = [w.claim(boards[1]), w.claim(boards[1]),
      w.claim(boards[0])].filter((r) => r.slip).length;
    assert.equal(reveals, 1);
    assert.equal(w.state().journal, 1);
    w.assertNotRed(reveals);
    w.assertClean([codeA, codeB]);
  });

test('case 7 record failure plus two-stealer race: reveal once',
  async () => {
    const code = 'SYNTHETIC-KILL-SEVEN';
    const dir = mkdtempSync(join(tmpdir(), 'lane1166-'));
    const path = join(dir, 'db.json');
    const db = createLocalDb({ path, lockWaitMs: 5000 });
    const w = world({ db });
    const boards = [coded(code)];
    const failed = await w.run(boards,
      { publishMode: 'record-failure' });
    assert.equal(failed.result.revealBlockedByRecordFailure, true);
    assertLawful(w.state(),
      { signed: 1, recorded: 0, pointer: `gen-${DATE}`, journal: 0 },
      { signed: 1, recorded: 1, pointer: `gen-${DATE}`, journal: 0 });
    // Repair: publish for real, then plant a dead owner lock so
    // both claimants must steal it to claim.
    const repaired = await w.run(boards);
    assert.equal(repaired.result.ok, true);
    assert.equal(w.state().recorded, 1);
    // Single-writer law: release the writer lock before the claim
    // processes race, as in the B8 two-process tests.
    db.close();
    const dead = spawn(process.execPath, ['-e', '']);
    const deadPid = dead.pid;
    await new Promise((resolve) => dead.on('exit', resolve));
    writeFileSync(`${path}.lock`, JSON.stringify(
      { pid: deadPid, token: 'dead-owner', heartbeatAt: Date.now() }));
    const boardPath = join(dir, 'board.json');
    writeFileSync(boardPath, JSON.stringify(boards[0]));
    const here = new URL('.', import.meta.url).pathname;
    const childPath = join(dir, 'claim.mjs');
    writeFileSync(childPath, `
import { readFileSync } from 'node:fs';
import { createProduct } from ${JSON.stringify(join(here, '..', 'product.mjs'))};
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
const board = JSON.parse(readFileSync(process.env.BOARD, 'utf8'));
try {
const db = createLocalDb({ path: process.env.DB, lockWaitMs: 5000 });
const product = createProduct({ db, prices: {},
  now: () => Date.parse('${DATE}T10:00:00+01:00'),
  getBoard: () => board });
  const r = product.claimFreeTrialCode('u1', board);
  console.log(JSON.stringify({ state: r.state, reason: r.reason,
    slip: Boolean(r.slip) }));
} catch (e) {
  console.log(JSON.stringify({ state: 'error',
    reason: e.code || 'error', slip: false }));
}
`);
    const claimChild = () => new Promise((resolve) => {
      execFile(process.execPath, [childPath],
        { timeout: 10000, killSignal: 'SIGKILL',
          env: { ...process.env, DB: path, BOARD: boardPath } },
        (err, stdout) => resolve({ err, stdout,
          out: stdout ? JSON.parse(stdout) : null }));
    });
    const [one, two] = await Promise.all([claimChild(), claimChild()]);
    for (const child of [one, two]) {
      assert.equal(child.err, null);
      assert.equal(child.stdout.includes(code), false);
      assert.equal(child.stdout.includes(SECRET), false);
      w.surfaces.push(child.stdout);
    }
    const reveals = [one, two].filter((c) => c.out?.slip).length;
    assert.equal(reveals, 1);
    const saved = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal((saved.freeTrialClaims || []).length, 1);
    assert.equal(JSON.stringify(saved).includes(code), false);
    w.assertNotRed(reveals);
    w.assertClean([code]);
  });
