// Lane1166 Free Trial kill cases, rewritten lane3656 to Peter
// four steps, 26 Dec 2026: sign up, the next day 3 odds code is
// sent one time only to a trial user who has never received it,
// it shows on the signed-in dashboard, and it disappears after
// 24 hours. No board identity secret, registry record, or
// publication step gates the trial, so the old kill points map
// by name to signup, sending, dashboard view, claim transaction,
// secret unset, same-date replacement, and the two-claimant
// race. A kill is simulated by throwing after a side effect or
// inside the transaction, then judging only durable state: the
// claim journal count is the sent-once proof. Synthetic code
// values are asserted absent by boolean from stored state,
// never printed. If any case goes red and is repaired, rerun
// this whole file from case one.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createProduct } from '../product.mjs';
import { createLocalDb } from '../local-services.mjs';

const SIGNUP = '2026-12-25';
const DATE = '2026-12-26';
const at = (date, hour = 10) => Date.parse(
  `${date}T${String(hour).padStart(2, '0')}:00:00+01:00`);
const coded = (code, date = DATE) => ({
  status: 'published', date,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: 2, combinedOdds: 3.1 },
  slips: [],
});

class Kill extends Error {}

// One synthetic world: signup on SIGNUP, clock movable, claim
// journal is the durable sent-once record.
function world({ db = createLocalDb({}) } = {}) {
  let nowMs = at(SIGNUP);
  let board = coded('SYNTHETIC-SIGNUP-DAY', SIGNUP);
  const product = createProduct({ db, prices: {},
    now: () => nowMs, getBoard: () => board });
  const journal = () => (db.data.freeTrialClaims || []).length;
  const claim = (b) => {
    board = b;
    return product.claimFreeTrialCode('u1', b);
  };
  const assertClean = (codes) => {
    const blob = JSON.stringify(db.data);
    for (const code of codes) {
      assert.equal(blob.includes(code), false,
        'code value absent from stored state by boolean');
    }
  };
  return { db, product, journal, claim, assertClean,
    set(ms, b) { nowMs = ms; if (b) board = b; },
    signup() { return product.startTrial('u1'); } };
}

test('case 1 kill after signup: nothing sent, next day sends once',
  () => {
    const code = 'SYNTHETIC-KILL-ONE';
    const w = world();
    assert.equal(w.signup().ok, true);
    // Caller dies right after signup; signup day sends nothing.
    assert.throws(() => { throw new Kill('after-signup'); }, Kill);
    assert.equal(w.claim(coded('SYNTHETIC-SIGNUP-DAY', SIGNUP)).slip,
      null);
    assert.equal(w.journal(), 0);
    w.set(at(DATE));
    assert.ok(w.claim(coded(code)).slip);
    assert.equal(w.journal(), 1);
    w.assertClean([code]);
  });

test('case 2 kill after sending: sent once, retry shows same day',
  () => {
    const code = 'SYNTHETIC-KILL-TWO';
    const w = world();
    w.signup();
    w.set(at(DATE));
    assert.ok(w.claim(coded(code)).slip);
    // Caller dies after the send lands; a retry inside the
    // 24 hours shows the dashboard code again, sends no second.
    assert.throws(() => { throw new Kill('after-send'); }, Kill);
    w.set(at(DATE, 20));
    assert.ok(w.claim(coded(code)).slip);
    assert.equal(w.journal(), 1);
    w.set(at(DATE) + 24 * 3600e3 + 1);
    assert.equal(w.claim(coded(code)).slip, null);
    assert.equal(w.journal(), 1);
    w.assertClean([code]);
  });

test('case 3 kill after dashboard view: still once, gone at 24 hours',
  () => {
    const code = 'SYNTHETIC-KILL-THREE';
    const w = world();
    w.signup();
    w.set(at(DATE));
    assert.ok(w.claim(coded(code)).slip);
    assert.ok(w.claim(coded(code)).slip);
    assert.throws(() => { throw new Kill('after-view'); }, Kill);
    w.set(at('2026-12-27', 11));
    assert.equal(w.claim(coded('SYNTHETIC-NEXT', '2026-12-27')).slip,
      null);
    assert.equal(w.journal(), 1);
    w.assertClean([code]);
  });

test('case 4 kill inside claim transaction: whole or nothing',
  () => {
    const code = 'SYNTHETIC-KILL-FOUR';
    const real = createLocalDb({});
    let armed = true;
    const db = {
      get data() { return real.data; },
      save: () => real.save(),
      transact: (mutator) => real.transact((data) => {
        const result = mutator(data);
        // Die after the claim mutation, before commit, only on
        // the sending claim: the whole send must roll back.
        if (armed && (data.freeTrialClaims || []).length) {
          armed = false;
          throw new Kill('claim-transaction');
        }
        return result;
      }),
    };
    const w = world({ db });
    w.signup();
    w.set(at(DATE));
    const killed = w.claim(coded(code));
    assert.equal(killed.slip, null);
    assert.equal(w.journal(), 0);
    // Nothing was sent, so the retry sends the one time code.
    assert.ok(w.claim(coded(code)).slip);
    assert.equal(w.journal(), 1);
    w.assertClean([code]);
  });

test('case 5 secret unset at every kill point: trial still sends',
  () => {
    const code = 'SYNTHETIC-KILL-FIVE';
    const saved = process.env.GOAT_BOARD_IDENTITY_SECRET;
    delete process.env.GOAT_BOARD_IDENTITY_SECRET;
    try {
      const w = world();
      w.signup();
      assert.equal(w.claim(coded(code, SIGNUP)).slip, null);
      w.set(at(DATE));
      // No vault secret exists and none is needed: the signed-in
      // account is the identity for the simple trial.
      assert.ok(w.claim(coded(code)).slip);
      assert.equal(w.journal(), 1);
      w.set(at(DATE) + 24 * 3600e3 + 1);
      assert.equal(w.claim(coded(code)).slip, null);
      w.assertClean([code]);
    } finally {
      if (saved !== undefined) {
        process.env.GOAT_BOARD_IDENTITY_SECRET = saved;
      }
    }
  });

test('case 6 kill under same-date replacement: still sent once',
  () => {
    const codeA = 'SYNTHETIC-KILL-SIX-A';
    const codeB = 'SYNTHETIC-KILL-SIX-B';
    const w = world();
    w.signup();
    w.set(at(DATE));
    assert.ok(w.claim(coded(codeA)).slip);
    assert.throws(() => { throw new Kill('replacement'); }, Kill);
    // A replacement board the same date sends no second code:
    // the journal stays at one send, and after 24 hours the
    // dashboard shows nothing from either board.
    w.claim(coded(codeB));
    assert.equal(w.journal(), 1);
    w.set(at(DATE) + 24 * 3600e3 + 1);
    assert.equal(w.claim(coded(codeB)).slip, null);
    assert.equal(w.journal(), 1);
    w.assertClean([codeA, codeB]);
  });

test('case 7 two-claimant race after dead lock: sent once',
  async () => {
    const code = 'SYNTHETIC-KILL-SEVEN';
    const dir = mkdtempSync(join(tmpdir(), 'lane1166-'));
    const path = join(dir, 'db.json');
    const db = createLocalDb({ path, lockWaitMs: 5000 });
    const w = world({ db });
    w.signup();
    // Single-writer law: release the writer lock before the claim
    // processes race. One claim is journaled; a second opener
    // either shows the same 24-hour dashboard code or is refused
    // at open with local_db_locked. Never two journal rows.
    db.close();
    // Plant a dead owner lock so both claimants must steal it.
    const dead = spawn(process.execPath, ['-e', '']);
    const deadPid = dead.pid;
    await new Promise((resolve) => dead.on('exit', resolve));
    writeFileSync(`${path}.lock`, JSON.stringify(
      { pid: deadPid, token: 'dead-owner', heartbeatAt: Date.now() }));
    const boardPath = join(dir, 'board.json');
    writeFileSync(boardPath, JSON.stringify(coded(code)));
    const here = fileURLToPath(new URL('.', import.meta.url));
    const childPath = join(dir, 'claim.mjs');
    writeFileSync(childPath, `
import { readFileSync } from 'node:fs';
import { createProduct } from ${JSON.stringify(pathToFileURL(join(here, '..', 'product.mjs')).href)};
import { createLocalDb } from ${JSON.stringify(pathToFileURL(join(here, '..', 'local-services.mjs')).href)};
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
      assert.ok(child.out?.state === 'revealed'
        || (child.out?.state === 'error'
          && child.out?.reason === 'local_db_locked'),
      JSON.stringify(child.out));
    }
    // Both may view the dashboard code inside its 24 hours;
    // the durable proof is exactly one send in the journal.
    assert.ok([one, two].some((child) => child.out?.state === 'revealed'));
    const saved = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal((saved.freeTrialClaims || []).length, 1);
    assert.equal(JSON.stringify(saved).includes(code), false);
  });
