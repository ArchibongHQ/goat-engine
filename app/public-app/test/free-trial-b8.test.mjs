// Lane700 B8 dry synthetic proof. Disposable storage, fake clock,
// fake boards. The synthetic code-shaped value is generated at
// runtime in this process only; assertions compare booleans and
// hashes, never print the value. No bookmaker, journal, or user.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, unlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHash, randomBytes } from 'node:crypto';
import { createProduct } from '../product.mjs';
import { createApp } from '../server.mjs';
import { boardForTier } from '../board-feed.mjs';
import { createLocalDb } from '../local-services.mjs';

const synthetic = () => randomBytes(4).toString('hex').toUpperCase();
const legs = (outcome = 'Over 1.5') => [
  { eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome },
  { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' },
];
const at = (date) => Date.parse(`${date}T10:00:00+01:00`);
const coded = (date, code, gen = `gen-${date}`, legSet = legs()) => ({
  status: 'published', date, generationId: gen,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: legSet, combinedOdds: 3.1 },
  slips: [{ category: 'three_odds_enhanced', name: '3.0 Odds Enhanced',
    code, legs: legSet, combinedOdds: 3.1 }],
});
const withheld = (date) => ({ status: 'withheld', date, freeTrialSlip: null, slips: [] });
const empty = (date) => ({ status: 'published', date, generationId: `gen-${date}`,
  freeTrialSlip: { category: 'three_odds', code: null, legs: [], combinedOdds: null }, slips: [] });
const unknown = (date) => ({ status: 'unknown', date, freeTrialSlip: null, slips: [] });
const unbound = (date, code) => ({ status: 'published', date, generationId: `gen-${date}`,
  freeTrialSlip: { category: 'three_odds', code, legs: 2, combinedOdds: 3.1 }, slips: [] });

function rig(startBoard, db = createLocalDb({})) {
  let nowMs = at(startBoard.date);
  let board = startBoard;
  const product = createProduct({ db, prices: {}, now: () => nowMs,
    getBoard: () => board });
  return { db, product,
    setBoard(b) { board = b; nowMs = at(b.date); },
    // Lane759: the rig clock is independent of board date. Tests
    // that mean a board published on its own date advance the
    // clock explicitly through publish or record; date guard tests
    // set the clock apart from the board date on purpose.
    setClock(date) { nowMs = at(date); },
    setBoardOnly(b) { board = b; },
    publish(b) { nowMs = at(b.date); board = b;
      return product.publishBoardDay(b); },
    record(b) { nowMs = at(b.date); board = b;
      return product.recordBoardDay(b); },
    start(user = 'u1') { return product.startTrial(user); },
    startAt(b, clockDate, user = 'u1') { board = b; nowMs = at(clockDate);
      return product.startTrial(user); },
    claim(b, user = 'u1', opts) { nowMs = at(b.date); board = b;
      return product.claimFreeTrialCode(user, b, opts); },
    claimAt(b, clockDate, user = 'u1', opts) { nowMs = at(clockDate);
      board = b; return product.claimFreeTrialCode(user, b, opts); } };
}

test('B8 start coded reveals once, second claim never reshows', () => {
  const code = synthetic();
  const r = rig(coded('2026-12-26', code));
  assert.equal(r.start().ok, true);
  const first = r.claim(coded('2026-12-26', code));
  assert.equal(first.state, 'revealed');
  assert.ok(first.slip.code === code);
  const again = r.claim(coded('2026-12-26', code));
  assert.ok(again.slip === null);
  assert.deepEqual([again.state, again.reason],
    ['already-revealed', 'already_revealed']);
  assert.ok(!JSON.stringify(r.db.data).includes(code));
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.category, 'three_odds');
  assert.equal(claim.legCount, 2);
  assert.ok(/^[0-9a-f]{64}$/.test(claim.legIdentityHash));
  assert.ok(/^[0-9a-f]{64}$/.test(claim.codeHash));
  assert.equal(claim.carryoverUsed, false);
});

test('B8 coded first day missed gets no second coded day', () => {
  const code = synthetic();
  const r = rig(coded('2026-12-26', code));
  r.start();
  const late = r.claim(coded('2026-12-27', synthetic()));
  assert.ok(late.slip === null);
  assert.deepEqual([late.state, late.reason],
    ['trial_expired', 'coded_day_expired']);
});

test('B8 withheld then empty then coded reveals with carryover', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.claim(withheld('2026-12-26')).reason, 'board_withheld');
  assert.equal(r.claim(empty('2026-12-27')).reason, 'three_odds_empty');
  const got = r.claim(coded('2026-12-28', code));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims[0].carryoverUsed, true);
});

test('B8 skipped sole coded day expires, long recorded gap does not', () => {
  const r = rig(withheld('2026-12-26'));
  r.start();
  r.record(coded('2026-12-27', synthetic()));
  const late = r.claim(coded('2026-12-28', synthetic()));
  assert.equal(late.reason, 'coded_day_expired');
  const code = synthetic();
  const r2 = rig(unknown('2026-12-26'));
  r2.start();
  for (const d of ['2026-12-27', '2026-12-28', '2026-12-29', '2026-12-30'])
    r2.record(withheld(d));
  const got = r2.claim(coded('2026-12-31', code));
  assert.equal(got.state, 'revealed');
  assert.equal(r2.product.trialActive('u1'), false);
});

test('B8 same-date replacement is the same coded day', () => {
  const code = synthetic();
  const r = rig(empty('2026-12-26'));
  r.start();
  const got = r.claim(coded('2026-12-26', code, 'gen-replacement'));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
  const r2 = rig(coded('2026-12-26', synthetic(), 'gen-a'));
  r2.start();
  assert.equal(r2.claim(coded('2026-12-27', synthetic(), 'gen-b')).reason,
    'coded_day_expired');
});

test('B8 Enhanced and other categories refuse by name, consume nothing', () => {
  const code = synthetic();
  const r = rig(coded('2026-12-26', code));
  r.start();
  const enh = r.claim(coded('2026-12-26', code), 'u1',
    { requestedCategory: 'three_odds_enhanced' });
  assert.ok(enh.slip === null);
  assert.deepEqual([enh.state, enh.reason],
    ['category_not_free_trial', 'enhanced_not_free_trial']);
  const other = r.claim(coded('2026-12-26', code), 'u1',
    { requestedCategory: 'steady_5' });
  assert.equal(other.reason, 'category_not_free_trial');
  assert.equal(r.claim(coded('2026-12-26', code)).state, 'revealed');
});

test('B8 unavailable and identity-unbound days consume nothing', () => {
  const code = synthetic();
  const r = rig(unknown('2026-12-26'));
  r.start();
  assert.equal(r.claim(unknown('2026-12-26')).reason, 'board_unavailable');
  assert.equal(r.claim(unbound('2026-12-27', synthetic())).reason,
    'board_identity_unbound');
  assert.equal(r.claim(coded('2026-12-28', code)).state, 'revealed');
});

test('B8 leg swap and code swap against registry refuse mismatch', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  r.record(coded('2026-12-27', code, 'gen-x'));
  const legSwap = r.claim(coded('2026-12-27', code, 'gen-x', legs('Over 2.5')));
  assert.equal(legSwap.reason, 'board_identity_mismatch');
  const codeSwap = r.claim(coded('2026-12-27', synthetic(), 'gen-x'));
  assert.equal(codeSwap.reason, 'board_identity_mismatch');
  assert.equal(r.claim(coded('2026-12-27', code, 'gen-x')).state, 'revealed');
});

test('B8 missing registry history refuses, later empty cannot cure', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const gap = r.claim(coded('2026-12-28', code));
  assert.equal(gap.reason, 'coded_day_history_unavailable');
  // Lane752: the coded 28th is now the latest recorded day, so a
  // late empty record for the skipped 27th is out of order. It
  // records nothing and cannot cure the gap, because the skipped
  // day may in truth have been the coded day that was missed.
  const late = r.product.recordBoardDay(empty('2026-12-27'));
  assert.equal(late.ok, false);
  assert.equal(late.reason, 'board_publication_out_of_order');
  assert.equal(r.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  const again = r.claim(coded('2026-12-28', code));
  assert.ok(again.slip === null);
  assert.equal(again.reason, 'coded_day_history_unavailable');
  assert.equal(r.db.data.freeTrialClaims.length, 0);
});

test('B8 persistence failure rolls back, unknown commit never reshows', () => {
  const code = synthetic();
  const base = createLocalDb({});
  let calls = 0;
  const db = { get data() { return base.data; }, save: () => base.save(),
    audit: (...a) => base.audit(...a),
    transact(fn) { calls += 1;
      if (calls === 3) { const e = new Error('unknown');
        e.code = 'claim_outcome_unknown'; throw e; }
      return base.transact(fn); } };
  const r = rig(coded('2026-12-26', code), db);
  r.start();
  const failed = r.claim(coded('2026-12-26', code));
  assert.ok(failed.slip === null);
  assert.deepEqual([failed.state, failed.reason],
    ['claim_failed', 'claim_outcome_unknown']);
  const retry = r.claim(coded('2026-12-26', code));
  assert.ok(retry.slip === null);
  assert.ok(['claim_outcome_unknown', 'already_revealed',
    'claim_conflict_already_revealed'].includes(retry.reason));
  assert.equal(base.data.freeTrialClaims.length, 0);
});

test('B8 migration dry counts, idempotent, legacy and tombstone rules', () => {
  const db = createLocalDb({});
  db.data.trials = [];
  db.data.trials.push(
    { userId: 'revealed', startedAt: at('2026-12-20'), expiresAt: at('2026-12-21'),
      boardDate: '2026-12-20', freeTrialCodeRevealedAt: at('2026-12-20'),
      freeTrialCodeBoardDate: '2026-12-20' },
    { userId: 'passed', startedAt: at('2026-12-20'), expiresAt: at('2026-12-21'),
      boardDate: '2026-12-20', freeTrialCodeRevealedAt: null,
      freeTrialCodeBoardDate: null },
    { userId: 'waiting', startedAt: at('2026-12-25'), expiresAt: at('2026-12-26'),
      boardDate: '2026-12-25', freeTrialCodeRevealedAt: null,
      freeTrialCodeBoardDate: null },
    { userId: 'nohistory', startedAt: at('2026-12-20'), expiresAt: at('2026-12-21'),
      boardDate: '2026-12-20', freeTrialCodeRevealedAt: null,
      freeTrialCodeBoardDate: null });
  db.data.users = [{ id: 'gone', trialUsedBeforeDeletion: true }];
  db.data.identityTombstones = [{ hash: 'keep-me', trialUsed: true }];
  let nowMs = at('2026-12-26');
  const product = createProduct({ db, prices: {}, now: () => nowMs,
    getBoard: () => withheld('2026-12-26') });
  product.recordBoardDay(coded('2026-12-20', synthetic()));
  product.recordBoardDay(withheld('2026-12-25'));
  product.recordBoardDay(withheld('2026-12-26'));
  // passed and nohistory share a start date; history exists, so both
  // see the passed coded day. Remove that ambiguity by checking the
  // combined counts only.
  const dry = product.migrateFreeTrials({ dryRun: true });
  assert.equal(dry.counts.legacyRevealed, 1);
  assert.equal(dry.counts.expiredPassedCoded, 2);
  assert.equal(dry.counts.awaitingCodedDay, 1);
  assert.equal(db.data.trials[0].freeTrialCode, undefined);
  const done = product.migrateFreeTrials({});
  assert.deepEqual(done.counts, dry.counts);
  const again = product.migrateFreeTrials({});
  assert.equal(again.counts.unchangedVersion2, 4);
  assert.equal(db.data.identityTombstones[0].hash, 'keep-me');
  assert.equal(product.startTrial('gone').reason, 'trial_already_used');
  const legacy = product.claimFreeTrialCode('revealed', coded('2026-12-26', synthetic()));
  assert.equal(legacy.reason, 'already_revealed');
  const passed = product.claimFreeTrialCode('passed', coded('2026-12-26', synthetic()));
  assert.equal(passed.reason, 'coded_day_expired');
  nowMs = at('2026-12-27');
  const waiting = product.claimFreeTrialCode('waiting', coded('2026-12-27', synthetic()));
  assert.equal(waiting.state, 'revealed');
});

test('B8 trial view prints plain state with no code or hash', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  const view = r.start().trial;
  assert.equal(view.freeTrialCode.state, 'awaiting_coded_day');
  assert.ok(!JSON.stringify(view).includes(code));
  assert.ok(!/Hash/.test(JSON.stringify(view)));
  assert.match(view.note, /one coded/i);
});

test('B8 two processes claim once against one disposable store', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-'));
  const path = join(dir, 'db.json');
  const code = synthetic();
  const db = createLocalDb({ path });
  const r = rig(coded('2026-12-26', code), db);
  r.start();
  // Single-writer law: the parent releases the writer lock before
  // the claim processes race. One reveals; the other is refused at
  // open while the winner holds the writer lock, or reads
  // already-revealed if it opens after the winner exits. Never two
  // reveals, never a second journal row.
  db.close();
  const here = new URL('.', import.meta.url).pathname;
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(join(here, '..', 'product.mjs'))};
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
let db;
try { db = createLocalDb({ path: process.env.B8_DB }); }
catch (e) {
  console.log(JSON.stringify({ state: 'error', reason: e.code || 'error',
    slipPresent: false }));
  process.exit(0);
}
const board = { status: 'published', date: '2026-12-26', generationId: 'gen-2026-12-26',
  freeTrialSlip: { category: 'three_odds', code: process.env.B8_CODE,
    legs: [{ eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
      { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' }],
    combinedOdds: 3.1 }, slips: [] };
const product = createProduct({ db, prices: {},
  now: () => Date.parse('2026-12-26T10:00:00+01:00'), getBoard: () => board });
const r = product.claimFreeTrialCode('u1', board);
console.log(JSON.stringify({ state: r.state, reason: r.reason || null,
  slipPresent: Boolean(r.slip) }));
`);
  const run = () => new Promise((resolve, reject) => {
    execFile(process.execPath, [child],
      { env: { ...process.env, B8_DB: path, B8_CODE: code } },
      (err, stdout) => err ? reject(err) : resolve(JSON.parse(stdout)));
  });
  const results = await Promise.all([run(), run()]);
  assert.equal(results.filter((x) => x.state === 'revealed').length, 1);
  for (const x of results.filter((y) => y.state !== 'revealed'))
    assert.ok(x.state === 'already-revealed'
      || (x.state === 'error' && x.reason === 'local_db_locked'),
    JSON.stringify(x));
  assert.equal(results.filter((x) => x.slipPresent).length, 1);
  const after = createLocalDb({ path });
  assert.equal(after.data.freeTrialClaims.length, 1);
  assert.equal(after.data.audit
    .filter((a) => a.action === 'trial.free_trial_code_revealed').length, 1);
  assert.ok(!JSON.stringify(after.data).includes(code));
});

// Lane721: bound identity must agree with the slip and the registry
// before reveal. Served slip shape: legs already stripped to a count.
const b8Hash = (kind, value) => createHash('sha256')
  .update(`free-trial-b8:${kind}:${value}`).digest('hex');
const boundBoard = (date, code, mutate = () => {}) => {
  const tuples = legs().map((l) => [l.eventId, l.market, l.specifier, l.outcome])
    .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
  const board = { status: 'published', date, generationId: `gen-${date}`,
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
      legs: 2, combinedOdds: 3.1 },
    freeTrialClaim: { category: 'three_odds', boardDate: date,
      generationId: `gen-${date}`,
      legIdentityHash: b8Hash('legs', JSON.stringify(tuples)),
      codeHash: b8Hash('code', code), legCount: 2, combinedOdds: 3.1 },
    slips: [] };
  mutate(board);
  return board;
};

test('B8 bound identity mismatch refuses by name, state byte-identical', () => {
  const cases = [
    ['code hash', (b) => { b.freeTrialClaim.codeHash = b8Hash('code', synthetic()); }],
    ['leg count', (b) => { b.freeTrialClaim.legCount = 99; }],
    ['combined odds', (b) => { b.freeTrialClaim.combinedOdds = 9.9; }],
    ['category', (b) => { b.freeTrialClaim.category = 'three_odds_enhanced'; }],
    ['date', (b) => { b.freeTrialClaim.boardDate = '2026-12-25'; }],
    ['generation', (b) => { b.freeTrialClaim.generationId = 'gen-other'; }],
  ];
  for (const [name, mutate] of cases) {
    const code = synthetic();
    const r = rig(withheld('2026-12-26'));
    r.start();
    const before = JSON.stringify(r.db.data);
    const got = r.claim(boundBoard('2026-12-27', code, mutate));
    assert.ok(got.slip === null, name);
    assert.equal(got.reason, 'board_identity_mismatch', name);
    assert.equal(JSON.stringify(r.db.data), before, name);
  }
  // Control: the unmutated bound board reveals, journal matches slip.
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const got = r.claim(boundBoard('2026-12-27', code));
  assert.equal(got.state, 'revealed');
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.codeHash, b8Hash('code', code));
  assert.equal(claim.legCount, 2);
  assert.equal(claim.combinedOdds, 3.1);
});

test('B8 registry identity mismatch refuses, state byte-identical', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  r.record(boundBoard('2026-12-27', code));
  const before = JSON.stringify(r.db.data);
  // Slip and bound identity agree with each other at new odds, but
  // the registry row for this generation recorded different odds.
  const got = r.claim(boundBoard('2026-12-27', code, (b) => {
    b.freeTrialSlip.combinedOdds = 4.2;
    b.freeTrialClaim.combinedOdds = 4.2;
  }));
  assert.ok(got.slip === null);
  assert.equal(got.reason, 'board_identity_mismatch');
  assert.equal(JSON.stringify(r.db.data), before);
});

test('B8 lock replacement survives old release, ownership loss fails closed', () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  const db = createLocalDb({ path });
  assert.throws(() => db.transact((data) => {
    data.audit.push({ id: 1, action: 'probe', detail: {}, at: 'x' });
    // A stealer replaced the lock during the transaction.
    unlinkSync(`${path}.lock`);
    writeFileSync(`${path}.lock`, JSON.stringify(
      { pid: process.pid, token: 'replacement-owner', heartbeatAt: Date.now() }));
    return { commit: true };
  }), (e) => e.code === 'claim_outcome_unknown');
  assert.equal(existsSync(`${path}.lock`), true);
  assert.match(readFileSync(`${path}.lock`, 'utf8'), /replacement-owner/);
  assert.equal(existsSync(path), false);
});

test('B8 live slow lock owner is never stolen', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  const sleeper = spawn(process.execPath, ['-e', 'setTimeout(() => {}, 5000)']);
  try {
    writeFileSync(`${path}.lock`, JSON.stringify(
      { pid: sleeper.pid, token: 'live-owner', heartbeatAt: Date.now() - 60000 }));
    const old = new Date(Date.now() - 60000);
    utimesSync(`${path}.lock`, old, old);
    const db = createLocalDb({ path, lockWaitMs: 300 });
    let ran = false;
    assert.throws(() => db.transact(() => { ran = true; return { commit: true }; }),
      (e) => e.code === 'claim_persistence_failed');
    assert.equal(ran, false);
    assert.match(readFileSync(`${path}.lock`, 'utf8'), /live-owner/);
  } finally { sleeper.kill(); }
});

test('B8 dead lock owner is recovered and the steal is recorded', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  const dead = spawn(process.execPath, ['-e', '']);
  const deadPid = dead.pid;
  await new Promise((resolve) => dead.on('exit', resolve));
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: deadPid, token: 'dead-owner', heartbeatAt: Date.now() }));
  const db = createLocalDb({ path, lockWaitMs: 2000 });
  const result = db.transact((data) => {
    data.audit.push({ id: 1, action: 'probe', detail: {}, at: 'x' });
    return { commit: true, ok: true };
  });
  assert.equal(result.ok, true);
  assert.equal(existsSync(`${path}.lock`), false);
  const steals = readFileSync(`${path}.lock-steals.log`, 'utf8');
  assert.match(steals, new RegExp(`"stolenPid":${deadPid}`));
});

// Lane742: a steal that cannot be recorded must fail by name inside
// the wait bound, never spin. The child process carries a hard
// timeout so a regression fails fast instead of hanging the suite.
const deadPid = async () => {
  const dead = spawn(process.execPath, ['-e', '']);
  const pid = dead.pid;
  await new Promise((resolve) => dead.on('exit', resolve));
  return pid;
};
const transactChild = (dir, path, lockWaitMs) => new Promise((resolve) => {
  const here = new URL('.', import.meta.url).pathname;
  // Module hook swaps node:fs for local-services only and counts
  // each exact sidecar append and lock read attempt before the
  // real call throws. The retry count is the bound under test,
  // not wall time, which also carries child startup and
  // scheduling delay on a busy machine.
  writeFileSync(join(dir, 'fs-wrapper.mjs'), `
import * as real from 'fs';
export const appendFileSync = (p, ...rest) => {
  if (String(p) === process.env.B8_DB + '.lock-steals.log')
    real.appendFileSync(process.env.B8_ATTEMPTS, 'append\\n');
  return real.appendFileSync(p, ...rest);
};
export const closeSync = real.closeSync;
export const existsSync = real.existsSync;
export const fsyncSync = real.fsyncSync;
export const fstatSync = real.fstatSync;
export const linkSync = real.linkSync;
export const lstatSync = real.lstatSync;
export const mkdirSync = real.mkdirSync;
export const openSync = real.openSync;
export const readFileSync = (p, ...rest) => {
  if (String(p) === process.env.B8_DB + '.lock')
    real.appendFileSync(process.env.B8_ATTEMPTS, 'read\\n');
  return real.readFileSync(p, ...rest);
};
export const readlinkSync = real.readlinkSync;
export const realpathSync = real.realpathSync;
export const renameSync = real.renameSync;
export const statSync = real.statSync;
export const utimesSync = real.utimesSync;
export const writeSync = real.writeSync;
export const unlinkSync = real.unlinkSync;
`);
  writeFileSync(join(dir, 'hooks.mjs'), `
export async function resolve(specifier, context, next) {
  if (specifier === 'node:fs'
    && context.parentURL?.includes('local-services')) {
    return { url: new URL('./fs-wrapper.mjs', import.meta.url).href,
      shortCircuit: true };
  }
  return next(specifier, context);
}
`);
  const child = join(dir, 'transact.mjs');
  writeFileSync(child, `
import { register } from 'node:module';
register('./hooks.mjs', import.meta.url);
const { createLocalDb } = await import(
  ${JSON.stringify(join(here, '..', 'local-services.mjs'))});
const db = createLocalDb({ path: process.env.B8_DB,
  lockWaitMs: Number(process.env.B8_WAIT) });
try {
  db.transact((data) => {
    data.audit.push({ id: 1, action: 'probe', detail: {}, at: 'x' });
    return { commit: true };
  });
  console.log(JSON.stringify({ ok: true }));
} catch (e) {
  console.log(JSON.stringify({ ok: false, code: e.code || null,
    detail: e.detail || null }));
}
`);
  const attemptsPath = join(dir, 'attempts.log');
  execFile(process.execPath, [child],
    // The hard timeout only stops a true hang. It is generous
    // because child startup on a loaded machine is not part of
    // the lock wait bound asserted by attempt count below.
    { timeout: 30000, killSignal: 'SIGKILL',
      env: { ...process.env, B8_DB: path, B8_WAIT: String(lockWaitMs),
        B8_ATTEMPTS: attemptsPath } },
    (err, stdout) => {
      const lines = existsSync(attemptsPath)
        ? readFileSync(attemptsPath, 'utf8').trim().split('\n')
          .filter(Boolean)
        : [];
      resolve({ err,
        attempts: {
          append: lines.filter((line) => line === 'append').length,
          read: lines.filter((line) => line === 'read').length,
        },
        out: stdout ? JSON.parse(stdout) : null });
    });
});

test('B8 unwritable steal sidecar fails by name inside the wait bound', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  // A directory at the sidecar path makes every steal append throw.
  mkdirSync(`${path}.lock-steals.log`);
  const { err, attempts, out } = await transactChild(dir, path, 300);
  assert.equal(err, null, 'child must return, not be killed by timeout');
  // A 300ms wait with a 25ms pause between retries allows about
  // thirteen attempts. Starvation can only lower the count, since
  // the deadline is checked before each pause. Twenty is a safe
  // ceiling that still catches a spin or an ignored deadline.
  assert.ok(attempts.append >= 1 && attempts.append <= 20,
    `append attempts ${attempts.append} inside retry bound`);
  assert.equal(out.ok, false);
  assert.equal(out.code, 'claim_persistence_failed');
  assert.equal(out.detail?.sidecar, 'append_failed');
  assert.equal(out.detail?.lock, 'dead_owner');
  assert.equal(existsSync(path), false, 'nothing written');
  assert.equal(existsSync(`${path}.lock`), true, 'unrecorded steal never happens');
});

test('B8 unreadable lock path fails by name inside the wait bound', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  // A directory at the lock path makes every lock read throw.
  mkdirSync(`${path}.lock`);
  const { err, attempts, out } = await transactChild(dir, path, 300);
  assert.equal(err, null, 'child must return, not be killed by timeout');
  assert.ok(attempts.read >= 1 && attempts.read <= 20,
    `read attempts ${attempts.read} inside retry bound`);
  assert.equal(out.ok, false);
  assert.equal(out.code, 'claim_persistence_failed');
  assert.equal(out.detail?.lock, 'unreadable');
  assert.equal(existsSync(path), false, 'nothing written');
});

test('B8 steal unlink failure after recorded append fails inside bound', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  // Module hook swaps node:fs for local-services only, so the
  // sidecar append succeeds and only the exact claim lock unlink
  // throws. Permission bits cannot simulate this because tests
  // run as root. Each blocked unlink is counted: the retry count
  // is the bound under test, not wall time, which also carries
  // child startup and scheduling delay on a busy machine.
  writeFileSync(join(dir, 'fs-wrapper.mjs'), `
import * as real from 'fs';
export const appendFileSync = real.appendFileSync;
export const closeSync = real.closeSync;
export const existsSync = real.existsSync;
export const fsyncSync = real.fsyncSync;
export const fstatSync = real.fstatSync;
export const linkSync = real.linkSync;
export const lstatSync = real.lstatSync;
export const mkdirSync = real.mkdirSync;
export const openSync = real.openSync;
export const readFileSync = real.readFileSync;
export const readlinkSync = real.readlinkSync;
export const realpathSync = real.realpathSync;
export const renameSync = real.renameSync;
export const statSync = real.statSync;
export const utimesSync = real.utimesSync;
export const writeSync = real.writeSync;
export const unlinkSync = (p) => {
  if (String(p) === process.env.B8_DB + '.lock') {
    real.appendFileSync(process.env.B8_UNLINK_ATTEMPTS, 'x\\n');
    const e = new Error('unlink blocked by probe'); e.code = 'EPERM';
    throw e;
  }
  return real.unlinkSync(p);
};
`);
  writeFileSync(join(dir, 'hooks.mjs'), `
export async function resolve(specifier, context, next) {
  if (specifier === 'node:fs'
    && context.parentURL?.includes('local-services')) {
    return { url: new URL('./fs-wrapper.mjs', import.meta.url).href,
      shortCircuit: true };
  }
  return next(specifier, context);
}
`);
  const here = new URL('.', import.meta.url).pathname;
  const child = join(dir, 'transact-unlink.mjs');
  writeFileSync(child, `
import { register } from 'node:module';
register('./hooks.mjs', import.meta.url);
const { createLocalDb } = await import(
  ${JSON.stringify(join(here, '..', 'local-services.mjs'))});
const db = createLocalDb({ path: process.env.B8_DB, lockWaitMs: 300 });
try {
  db.transact((data) => {
    data.audit.push({ id: 1, action: 'probe', detail: {}, at: 'x' });
    return { commit: true };
  });
  console.log(JSON.stringify({ ok: true }));
} catch (e) {
  console.log(JSON.stringify({ ok: false, code: e.code || null,
    detail: e.detail || null }));
}
`);
  const attemptsPath = join(dir, 'unlink-attempts.log');
  const { err, out } = await new Promise((resolve) => {
    execFile(process.execPath, [child],
      // The hard timeout only stops a true hang. It is generous
      // because child startup on a loaded machine is not part of
      // the 300ms lock wait bound asserted by attempt count below.
      { timeout: 30000, killSignal: 'SIGKILL',
        env: { ...process.env, B8_DB: path,
          B8_UNLINK_ATTEMPTS: attemptsPath } },
      (error, stdout) => resolve({ err: error,
        out: stdout ? JSON.parse(stdout) : null }));
  });
  assert.equal(err, null, 'child must return, not be killed by timeout');
  // A 300ms wait with a 25ms pause between retries allows about
  // thirteen attempts. Starvation can only lower the count, since
  // the deadline is checked before each pause. Twenty is a safe
  // ceiling that still catches a spin or an ignored deadline.
  const attempts = readFileSync(attemptsPath, 'utf8')
    .trim().split('\n').filter(Boolean).length;
  assert.ok(attempts >= 1 && attempts <= 20,
    `unlink attempts ${attempts} inside retry bound`);
  assert.equal(out.ok, false);
  assert.equal(out.code, 'claim_persistence_failed');
  assert.equal(out.detail?.sidecar, 'unlink_failed');
  assert.equal(out.detail?.lock, 'dead_owner');
  assert.equal(existsSync(path), false, 'nothing written');
  assert.equal(existsSync(`${path}.lock`), true, 'lock remains, steal recorded');
  const steals = readFileSync(`${path}.lock-steals.log`, 'utf8')
    .trim().split('\n').filter(Boolean);
  assert.equal(steals.length, 1, 'recorded once, retries do not spam sidecar');
});

test('B8 two stealers on a dead lock reveal once, never twice', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-'));
  const path = join(dir, 'db.json');
  const code = synthetic();
  const db = createLocalDb({ path });
  const r = rig(coded('2026-12-26', code), db);
  r.start();
  db.close();
  // Both claim processes must first steal this dead-owner lock.
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  const here = new URL('.', import.meta.url).pathname;
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(join(here, '..', 'product.mjs'))};
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
let db;
try { db = createLocalDb({ path: process.env.B8_DB }); }
catch (e) {
  console.log(JSON.stringify({ state: 'error', reason: e.code || 'error',
    slipPresent: false }));
  process.exit(0);
}
const board = { status: 'published', date: '2026-12-26', generationId: 'gen-2026-12-26',
  freeTrialSlip: { category: 'three_odds', code: process.env.B8_CODE,
    legs: [{ eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
      { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' }],
    combinedOdds: 3.1 }, slips: [] };
const product = createProduct({ db, prices: {},
  now: () => Date.parse('2026-12-26T10:00:00+01:00'), getBoard: () => board });
const r = product.claimFreeTrialCode('u1', board);
console.log(JSON.stringify({ state: r.state, reason: r.reason || null,
  slipPresent: Boolean(r.slip) }));
`);
  const run = () => new Promise((resolve, reject) => {
    execFile(process.execPath, [child], { timeout: 15000,
      env: { ...process.env, B8_DB: path, B8_CODE: code } },
      (err, stdout) => err ? reject(err) : resolve(JSON.parse(stdout)));
  });
  const results = await Promise.all([run(), run()]);
  assert.equal(results.filter((x) => x.state === 'revealed').length, 1);
  for (const x of results.filter((y) => y.state !== 'revealed'))
    assert.ok(x.state === 'already-revealed'
      || (x.state === 'error' && x.reason === 'local_db_locked'),
    JSON.stringify(x));
  assert.equal(results.filter((x) => x.slipPresent).length, 1);
  const after = createLocalDb({ path });
  assert.equal(after.data.freeTrialClaims.length, 1);
  assert.equal(after.data.audit
    .filter((a) => a.action === 'trial.free_trial_code_revealed').length, 1);
  assert.ok(!JSON.stringify(after.data).includes(code));
});

// Lane742: the journal leg hash is recomputed from slip legs or
// carried from a corroborating registry row, never copied from the
// bound identity alone. A wrong but well-formed bound hash beside a
// stripped slip must never reach the journal.
const wrongLegHash = () => b8Hash('legs', 'wrong-leg-set');

test('B8 wrong bound leg hash with legs present refuses, state identical', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const before = JSON.stringify(r.db.data);
  const got = r.claim(boundBoard('2026-12-27', code, (b) => {
    b.freeTrialSlip.legs = legs();
    b.freeTrialClaim.legIdentityHash = wrongLegHash();
  }));
  assert.ok(got.slip === null);
  assert.equal(got.reason, 'board_identity_mismatch');
  assert.equal(JSON.stringify(r.db.data), before);
});

test('B8 wrong bound leg hash, stripped slip, registry corroborates correct hash', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  // Registry row recorded from a legs-present board, so its leg
  // hash is recomputed proof, not bound-supplied.
  r.record(coded('2026-12-27', code));
  const before = JSON.stringify(r.db.data);
  const got = r.claim(boundBoard('2026-12-27', code, (b) => {
    b.freeTrialClaim.legIdentityHash = wrongLegHash();
  }));
  assert.ok(got.slip === null);
  assert.equal(got.reason, 'board_identity_mismatch');
  assert.equal(JSON.stringify(r.db.data), before);
});

test('B8 stripped slip, no registry row, journal leg hash is null not bound', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const wrong = wrongLegHash();
  const got = r.claim(boundBoard('2026-12-27', code, (b) => {
    b.freeTrialClaim.legIdentityHash = wrong;
  }));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.legIdentityHash, null);
  assert.equal(claim.legIdentityHashLimit, 'leg_hash_unproven_stripped_slip');
  assert.ok(!JSON.stringify(r.db.data).includes(wrong),
    'bound-supplied wrong hash is stored nowhere');
  const registry = r.db.data.codedDayRegistry
    .find((x) => x.status === 'coded');
  assert.equal(registry.legIdentityHash, null);
});

test('B8 registry row without leg hash journals null with named limit', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  // Recording the stripped bound board leaves a registry row with
  // no proven leg hash.
  r.record(boundBoard('2026-12-27', code));
  const got = r.claim(boundBoard('2026-12-27', code));
  assert.equal(got.state, 'revealed');
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.legIdentityHash, null);
  assert.equal(claim.legIdentityHashLimit, 'registry_leg_hash_absent');
});

test('B8 bound, registry, and recomputed leg hash agreeing journals exact', () => {
  const code = synthetic();
  const tuples = legs().map((l) => [l.eventId, l.market, l.specifier, l.outcome])
    .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
  const exact = b8Hash('legs', JSON.stringify(tuples));
  const r = rig(withheld('2026-12-26'));
  r.start();
  r.record(coded('2026-12-27', code));
  const got = r.claim(boundBoard('2026-12-27', code));
  assert.equal(got.state, 'revealed');
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.legIdentityHash, exact);
  assert.equal(claim.legIdentityHashLimit, null);
});

// Lane752 publication wiring. publishBoardDay is the seam the board
// publication step calls after generation and before serving, and
// the serving entry calls before any trial reveal. Recording is in
// date order, idempotent on republication, and fail closed.
test('B8 publish records withheld empty unknown unbound, consumes nothing', () => {
  const r = rig(withheld('2026-12-26'));
  r.start();
  for (const b of [withheld('2026-12-26'), empty('2026-12-27'),
    unknown('2026-12-28'), unbound('2026-12-29', synthetic())]) {
    const pub = r.publish(b);
    assert.equal(pub.ok, true);
    assert.equal(pub.boardDate, b.date);
  }
  const rows = r.db.data.codedDayRegistry;
  assert.deepEqual(rows.map((x) => [x.boardDate, x.status]), [
    ['2026-12-26', 'withheld'], ['2026-12-27', 'empty'],
    ['2026-12-28', 'unknown'], ['2026-12-29', 'identity_unbound']]);
  const code = synthetic();
  const pub = r.publish(coded('2026-12-30', code));
  assert.equal(pub.ok, true);
  assert.equal(pub.status, 'coded');
  const got = r.claim(coded('2026-12-30', code));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
});

test('B8 publish is idempotent and replacement is same coded day', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const first = r.publish(coded('2026-12-27', code, 'gen-a'));
  const again = r.publish(coded('2026-12-27', code, 'gen-a'));
  assert.equal(first.ok, true);
  assert.equal(again.ok, true);
  assert.equal(again.recorded, false);
  assert.equal(r.db.data.codedDayRegistry
    .filter((x) => x.status === 'coded').length, 1);
  const code2 = synthetic();
  const repl = r.publish(coded('2026-12-27', code2, 'gen-b'));
  assert.equal(repl.ok, true);
  assert.equal(repl.recorded, true);
  assert.equal(r.db.data.codedDayRegistry
    .filter((x) => x.status === 'coded').length, 2);
  const got = r.claim(coded('2026-12-27', code2, 'gen-b'));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code2);
  // A later coded day is not a second reveal.
  assert.equal(r.publish(coded('2026-12-28', synthetic())).ok, true);
  const late = r.claim(coded('2026-12-28', synthetic()));
  assert.ok(late.slip === null);
});

test('B8 publish out of order refuses named and records nothing', () => {
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.publish(coded('2026-12-28', synthetic())).ok, true);
  const before = JSON.stringify(r.db.data.codedDayRegistry);
  for (const b of [empty('2026-12-27'), withheld('2026-12-27'),
    coded('2026-12-27', synthetic()), unknown('2026-12-25')]) {
    const pub = r.product.publishBoardDay(b);
    assert.equal(pub.ok, false);
    assert.equal(pub.reason, 'board_publication_out_of_order');
  }
  assert.equal(JSON.stringify(r.db.data.codedDayRegistry), before);
  // Exact republication of an already recorded earlier day is the
  // one idempotent exception, never a backfill.
  const r2 = rig(withheld('2026-12-26'));
  r2.start();
  const code = synthetic();
  r2.publish(coded('2026-12-27', code, 'gen-a'));
  r2.publish(withheld('2026-12-28'));
  const repub = r2.product.publishBoardDay(coded('2026-12-27', code, 'gen-a'));
  assert.equal(repub.ok, true);
  assert.equal(repub.recorded, false);
  const changed = r2.product.publishBoardDay(coded('2026-12-27', synthetic(), 'gen-a'));
  assert.equal(changed.ok, false);
  assert.equal(changed.reason, 'board_identity_mismatch');
});

test('B8 publish record failure fails closed named, retry idempotent', () => {
  const code = synthetic();
  const base = createLocalDb({});
  let fail = false;
  const db = { get data() { return base.data; }, save: () => base.save(),
    audit: (...a) => base.audit(...a),
    transact(fn) { if (fail) throw new Error('store down');
      return base.transact(fn); } };
  const r = rig(withheld('2026-12-26'), db);
  r.start();
  fail = true;
  const pub = r.publish(coded('2026-12-27', code));
  assert.equal(pub.ok, false);
  assert.equal(pub.reason, 'board_record_failed');
  assert.equal(base.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  // Crash between record and serve: recording succeeds, the serve
  // never happens, and the retry republishes without a second row
  // or a second reveal.
  fail = false;
  assert.equal(r.publish(coded('2026-12-27', code)).ok, true);
  const retry = r.publish(coded('2026-12-27', code));
  assert.equal(retry.ok, true);
  assert.equal(retry.recorded, false);
  assert.equal(base.data.codedDayRegistry
    .filter((x) => x.status === 'coded').length, 1);
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
  assert.ok(r.claim(coded('2026-12-27', code)).slip === null);
  assert.equal(base.data.freeTrialClaims.length, 1);
});

test('B8 claim on an old board cannot backfill after a later day', () => {
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.publish(coded('2026-12-28', synthetic())).ok, true);
  const backfill = r.claim(coded('2026-12-27', synthetic()));
  assert.ok(backfill.slip === null);
  assert.deepEqual([backfill.state, backfill.reason],
    ['publication_out_of_order', 'board_publication_out_of_order']);
  assert.equal(r.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  assert.equal(r.db.data.freeTrialClaims.length, 0);
});

// Lane759 date guard. The rig clock is set apart from the board
// date in every test below, because the lane758 wedge and stale
// reveal both hid behind a rig clock that always matched the board.
test('B8 future publish refuses by name, today then publishes and reveals', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const before = JSON.stringify(r.db.data);
  for (const b of [coded('2026-12-27', synthetic()),
    coded('2027-12-26', synthetic()), withheld('2026-12-27')]) {
    const pub = r.product.publishBoardDay(b);
    assert.equal(pub.ok, false);
    assert.equal(pub.recorded, false);
    assert.equal(pub.reason, 'board_publication_future_date');
  }
  assert.equal(JSON.stringify(r.db.data), before);
  const latest = r.db.data.codedDayRegistry
    .reduce((m, x) => (x.boardDate > m ? x.boardDate : m), '');
  assert.equal(latest, '2026-12-26');
  // Today still publishes, starts, and reveals after the refusal.
  assert.equal(r.product.publishBoardDay(coded('2026-12-26', code)).ok, true);
  const got = r.claimAt(coded('2026-12-26', code), '2026-12-26');
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
  const r2 = rig(withheld('2026-12-26'));
  assert.equal(r2.product.publishBoardDay(
    coded('2026-12-27', synthetic())).reason,
  'board_publication_future_date');
  const started = r2.startAt(coded('2026-12-26', code), '2026-12-26');
  assert.equal(started.ok, true);
  assert.equal(started.trial.freeTrialCode.state, 'available');
  assert.equal(r2.db.data.trials[0].freeTrialCode.startedBoardDate,
    '2026-12-26');
  assert.equal(r2.claimAt(coded('2026-12-26', code), '2026-12-26').state,
    'revealed');
});

test('B8 future publish refuses even with complete history, retry after midnight', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.publish(withheld('2026-12-27')).ok, true);
  // History is complete through Lagos today, the 27th. The
  // complete-history exception is rejected: a misdated far board
  // would still poison latest and block the real tomorrow.
  r.setClock('2026-12-27');
  const early = r.product.publishBoardDay(coded('2026-12-28', code));
  assert.equal(early.ok, false);
  assert.equal(early.reason, 'board_publication_future_date');
  assert.equal(r.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-28'), false);
  // Tomorrow board generated tonight publishes after Lagos
  // midnight, and the retry is idempotent.
  r.setClock('2026-12-28');
  const pub = r.product.publishBoardDay(coded('2026-12-28', code));
  assert.equal(pub.ok, true);
  assert.equal(pub.recorded, true);
  const retry = r.product.publishBoardDay(coded('2026-12-28', code));
  assert.equal(retry.ok, true);
  assert.equal(retry.recorded, false);
  assert.equal(r.claimAt(coded('2026-12-28', code), '2026-12-28').state,
    'revealed');
});

test('B8 stale coded claim expires, journals nothing, state unchanged', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.publish(coded('2026-12-27', code)).ok, true);
  const before = JSON.stringify(r.db.data);
  const stale = r.claimAt(coded('2026-12-27', code), '2026-12-28');
  assert.ok(stale.slip === null);
  assert.deepEqual([stale.state, stale.reason],
    ['trial_expired', 'coded_day_expired']);
  assert.equal(JSON.stringify(r.db.data), before);
  assert.equal(r.db.data.freeTrialClaims.length, 0);
  // Unrecorded stale coded board: refusal records nothing either.
  const r2 = rig(withheld('2026-12-26'));
  r2.start();
  const before2 = JSON.stringify(r2.db.data);
  const stale2 = r2.claimAt(coded('2026-12-26', synthetic()), '2026-12-27');
  assert.ok(stale2.slip === null);
  assert.deepEqual([stale2.state, stale2.reason],
    ['trial_expired', 'coded_day_expired']);
  assert.equal(JSON.stringify(r2.db.data), before2);
  // Future coded claim refuses by name and records nothing.
  const future = r2.claimAt(coded('2026-12-28', synthetic()), '2026-12-27');
  assert.ok(future.slip === null);
  assert.equal(future.reason, 'board_publication_future_date');
  assert.equal(JSON.stringify(r2.db.data), before2);
  // Stale unavailable recording late in order keeps the named
  // lane752 downside: order is the only proof for unavailable days.
  const late = r2.claimAt(withheld('2026-12-27'), '2026-12-28');
  assert.ok(late.slip === null);
  assert.equal(late.reason, 'board_withheld');
  assert.equal(r2.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27' && x.status === 'withheld'),
  true);
});

test('B8 start on stale or future coded board carries over from today', () => {
  const code = synthetic();
  const stale = rig(coded('2026-12-26', synthetic()));
  const startedStale = stale.startAt(coded('2026-12-26', synthetic()),
    '2026-12-27');
  assert.equal(startedStale.ok, true);
  assert.equal(stale.db.data.trials[0].freeTrialCode.startedBoardDate,
    '2026-12-27');
  assert.equal(startedStale.trial.freeTrialCode.state,
    'awaiting_coded_day');
  assert.equal(startedStale.trial.freeTrialCode.carryoverPending, true);
  assert.equal(startedStale.trial.freeTrialCode.eligibleCodedBoardDate,
    null);
  const gotStale = stale.claimAt(coded('2026-12-28', code), '2026-12-28');
  assert.equal(gotStale.state, 'revealed');
  assert.ok(gotStale.slip.code === code);
  assert.equal(stale.db.data.freeTrialClaims[0].carryoverUsed, true);

  const future = rig(withheld('2026-12-26'));
  const startedFuture = future.startAt(coded('2026-12-27', code),
    '2026-12-26');
  assert.equal(startedFuture.ok, true);
  assert.equal(future.db.data.trials[0].freeTrialCode.startedBoardDate,
    '2026-12-26');
  assert.equal(startedFuture.trial.freeTrialCode.state,
    'awaiting_coded_day');
  assert.equal(startedFuture.trial.freeTrialCode.carryoverPending, true);
  assert.equal(startedFuture.trial.freeTrialCode.eligibleCodedBoardDate,
    null);
  assert.equal(future.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  const gotFuture = future.claimAt(coded('2026-12-27', code), '2026-12-27');
  assert.equal(gotFuture.state, 'revealed');
  assert.ok(gotFuture.slip.code === code);
});

test('B8 malformed slips fail closed by name, paid board stays readable', () => {
  const code = synthetic();
  const malformed = { status: 'published', date: '2026-12-26',
    generationId: 'gen-2026-12-26',
    freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
      legs: legs(), combinedOdds: 3.1 },
    slips: 'not-an-array', fixtures: [], counts: {} };
  const r = rig(withheld('2026-12-26'));
  r.start();
  const before = JSON.stringify(r.db.data);
  const pub = r.product.publishBoardDay(malformed);
  assert.equal(pub.ok, false);
  assert.equal(pub.recorded, false);
  assert.equal(pub.reason, 'board_malformed');
  const got = r.claimAt(malformed, '2026-12-26');
  assert.ok(got.slip === null);
  assert.equal(got.reason, 'board_malformed');
  assert.equal(JSON.stringify(r.db.data), before);
  assert.equal(r.db.data.freeTrialClaims.length, 0);
  // Paid view through the tier guard stays readable; trial view
  // carries no slip and the named malformed state.
  const paid = boardForTier(malformed, 'jjc');
  assert.equal(paid.access, 'full');
  assert.equal(Array.isArray(paid.slips), true);
  const trial = boardForTier(malformed, 'free-trial',
    { freeTrialSlip: null, freeTrialRevealState: 'board_malformed' });
  assert.equal(trial.freeTrialSlip, null);
  assert.equal(trial.freeTrialRevealState, 'board_malformed');
  assert.equal(JSON.stringify(trial).includes(code), false);
});

test('B8 exact republication is a read-only fast path, changed identity transacts', () => {
  const code = synthetic();
  const base = createLocalDb({});
  let transactCalls = 0;
  const db = { get data() { return base.data; }, save: () => base.save(),
    audit: (...a) => base.audit(...a),
    transact(fn) { transactCalls += 1; return base.transact(fn); } };
  const r = rig(withheld('2026-12-26'), db);
  r.start();
  assert.equal(r.product.publishBoardDay(coded('2026-12-26', code)).ok, true);
  const afterFirst = transactCalls;
  const again = r.product.publishBoardDay(coded('2026-12-26', code));
  assert.equal(again.ok, true);
  assert.equal(again.recorded, false);
  assert.equal(transactCalls, afterFirst,
    'exact republication runs no transaction and saves nothing');
  const changed = r.product.publishBoardDay(
    coded('2026-12-26', synthetic()));
  assert.equal(changed.ok, false);
  assert.equal(changed.reason, 'board_identity_mismatch');
  assert.ok(transactCalls > afterFirst);
});

test('B8 earlier-date mismatch names mismatch before out-of-order', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.publish(coded('2026-12-27', code, 'gen-a')).ok, true);
  assert.equal(r.publish(withheld('2026-12-28')).ok, true);
  r.setClock('2026-12-28');
  const bad = boundBoard('2026-12-27', code, (b) => {
    b.freeTrialClaim.codeHash = b8Hash('code', synthetic());
  });
  const pub = r.product.publishBoardDay(bad);
  assert.equal(pub.ok, false);
  assert.equal(pub.reason, 'board_identity_mismatch');
  const got = r.claimAt(bad, '2026-12-27');
  assert.ok(got.slip === null);
  assert.equal(got.reason, 'board_identity_mismatch');
  assert.equal(r.db.data.freeTrialClaims.length, 0);
});

test('B8 non-array B8 collections refuse named corruption, never silent reset', () => {
  for (const key of ['codedDayRegistry', 'trials', 'freeTrialClaims',
    'freeTrialClaimIntents', 'audit']) {
    const code = synthetic();
    const r = rig(withheld('2026-12-26'));
    r.start();
    r.db.data[key] = { corrupt: true };
    const pub = r.product.publishBoardDay(coded('2026-12-26', code));
    assert.equal(pub.ok, false, key);
    assert.equal(pub.reason, 'b8_store_corrupt', key);
    assert.deepEqual(r.db.data[key], { corrupt: true }, key);
    const got = r.claimAt(coded('2026-12-26', code), '2026-12-26');
    assert.ok(got.slip === null, key);
    assert.equal(got.reason, 'b8_store_corrupt', key);
    assert.deepEqual(r.db.data[key], { corrupt: true }, key);
    const started = r.startAt(withheld('2026-12-26'), '2026-12-26', 'u2');
    assert.equal(started.ok, false, key);
    assert.equal(started.reason, 'b8_store_corrupt', key);
    const migrated = r.product.migrateFreeTrials({});
    assert.equal(migrated.ok, false, key);
    assert.equal(migrated.reason, 'b8_store_corrupt', key);
    assert.deepEqual(r.db.data[key], { corrupt: true }, key);
  }
  // Missing key still initialises; only present non-array refuses.
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  delete r.db.data.codedDayRegistry;
  assert.equal(r.product.publishBoardDay(coded('2026-12-26', code)).ok,
    true);
  assert.equal(Array.isArray(r.db.data.codedDayRegistry), true);
});

// Lane759 low: server-level boardViewFor proof through createApp.
// The board on disk is dated tomorrow against the fixed Lagos
// clock, so publication refuses by name inside the serving entry.
// Trial slip stays null with the named reason, the board stays
// readable, the paid tier is unaffected, and the synthetic code is
// absent from the trial payload, asserted by boolean only.
test('B8 server board view future board blocks trial reveal, paid unaffected', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-server-'));
  const code = synthetic();
  const paidCode = synthetic();
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({
    date: '2026-12-27', generation_id: 'gen-2026-12-27',
    codes: { '3 odds': code, 'Steady 5': paidCode },
    slips: [
      { category: 'three_odds', display_name: '3 odds', code,
        status: 'booked', legs: 2, combined_odds: 3.1 },
      { category: 'steady_5', display_name: 'Steady 5', code: paidCode,
        status: 'booked', legs: 5, combined_odds: 5.2 },
    ],
  }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
    date: '2026-12-27', generation_id: 'gen-2026-12-27',
    verdicts: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L',
        kickoff_wat: '2026-12-27 20:00:00+01:00', verdict: 'SELECTION',
        market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70,
        lb_ev: 0.05, rationale: 'data backed' },
    ],
  }));
  const server = createApp({ env: {}, boardDir: dir,
    now: () => new Date(at('2026-12-26')) });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = async (path, body, headers = {}) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', ...headers },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = await post('/api/auth/register',
      { email: 'trial@example.com', password: 'password123',
        ageDeclared18: true, legalVersion: '2026-12-draft' });
    const trialToken = reg.body.token || reg.body.session?.token;
    assert.equal(typeof trialToken, 'string');
    const started = await post('/api/trial/start', {},
      { authorization: `Bearer ${trialToken}` });
    assert.equal(started.status, 201);
    assert.equal(started.body.trial.freeTrialCode.state,
      'awaiting_coded_day');
    assert.equal(started.body.trial.freeTrialCode.eligibleCodedBoardDate,
      null);
    const trialRes = await fetch(`${base}/api/board`,
      { headers: { authorization: `Bearer ${trialToken}` } });
    const trial = await trialRes.json();
    assert.equal(trialRes.status, 200);
    assert.equal(trial.status, 'published');
    assert.equal(trial.freeTrialSlip, null);
    assert.equal(trial.freeTrialRevealState,
      'board_publication_future_date');
    assert.deepEqual(trial.slips, []);
    assert.equal(JSON.stringify(trial).includes(code), false);
    // Paid control: same future board, full access, slips served.
    const paidReg = await post('/api/auth/register',
      { email: 'paid@example.com', password: 'password123',
        ageDeclared18: true, legalVersion: '2026-12-draft' });
    const paidToken = paidReg.body.token || paidReg.body.session?.token;
    const checkout = await post('/api/payments/checkout',
      { tier: 'odogwu', days: 1, provider: 'paystack' },
      { authorization: `Bearer ${paidToken}` });
    await post('/api/payments/simulate-success',
      { reference: checkout.body.checkout.reference });
    const paidRes = await fetch(`${base}/api/board`,
      { headers: { authorization: `Bearer ${paidToken}` } });
    const paid = await paidRes.json();
    assert.equal(paidRes.status, 200);
    assert.equal(paid.access, 'full');
    assert.equal(paid.slips.some((x) => x.category === 'steady_5'), true);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

// Lane774: an invalid calendar date is not a board day. Date.parse
// rolls overflow days forward, so shape plus parse alone let
// 2026-02-30 into the registry, where it sorted before the real
// 1 March coded day and expired every awaiting user. Publish and
// claim refuse board_unavailable, record and journal nothing, and
// leave the store byte-identical. The clock sits after each
// rollover target, so the future guard cannot be what refuses.
test('B8 invalid calendar dates refuse publish and claim, store identical', () => {
  const shapes = [
    ['2026-02-30', '2026-03-03'],
    ['2027-02-29', '2027-03-02'],
    ['2026-04-31', '2026-05-02'],
    ['2026-13-01', '2026-03-01'],
    ['2026-01-32', '2026-03-01'],
    ['2026-03-01T00:00:00Z', '2026-03-01'],
    [' 2026-03-01', '2026-03-01'],
  ];
  for (const [date, clock] of shapes) {
    const code = synthetic();
    const r = rig(withheld('2026-02-28'));
    assert.equal(r.startAt(withheld('2026-02-28'), '2026-02-28').ok,
      true, date);
    const before = JSON.stringify(r.db.data);
    r.setClock(clock);
    const pub = r.product.publishBoardDay(coded(date, code));
    assert.equal(pub.ok, false, date);
    assert.equal(pub.recorded, false, date);
    assert.equal(pub.reason, 'board_unavailable', date);
    assert.equal(pub.boardDate, null, date);
    assert.equal(JSON.stringify(r.db.data), before, date);
    const got = r.claimAt(coded(date, code), clock);
    assert.ok(got.slip === null, date);
    assert.equal(got.reason, 'board_unavailable', date);
    assert.equal(JSON.stringify(r.db.data), before, date);
    assert.equal(r.db.data.freeTrialClaims.length, 0, date);
    assert.equal(JSON.stringify(r.db.data).includes(code), false, date);
  }
});

// Lane774 poison sequence from lane768, then the real coded day
// reveals. A pre-existing invalid registry row, written before the
// fix, never enters the lexical latest or first-coded compares,
// so it can neither expire the user nor wedge publication.
test('B8 invalid coded publish cannot poison the real coded day', () => {
  const code = synthetic();
  const r = rig(withheld('2026-02-28'));
  assert.equal(r.startAt(withheld('2026-02-28'), '2026-02-28').ok, true);
  r.setClock('2026-03-01');
  const bad = r.product.publishBoardDay(coded('2026-02-30', synthetic()));
  assert.equal(bad.ok, false);
  assert.equal(bad.reason, 'board_unavailable');
  assert.equal(r.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-02-30'), false);
  assert.equal(r.product.publishBoardDay(coded('2026-03-01', code)).ok,
    true);
  const got = r.claimAt(coded('2026-03-01', code), '2026-03-01');
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);

  const code2 = synthetic();
  const r2 = rig(withheld('2026-02-28'));
  assert.equal(r2.startAt(withheld('2026-02-28'), '2026-02-28').ok, true);
  r2.db.data.codedDayRegistry.push({ boardDate: '2026-02-30',
    status: 'coded', category: 'three_odds', generationId: 'gen-bad',
    legIdentityHash: null, codeHash: 'x', legCount: 2,
    combinedOdds: 3.1, publishedAt: 0 });
  r2.db.data.codedDayRegistry.push({ boardDate: '2027-02-29',
    status: 'coded', category: 'three_odds', generationId: 'gen-bad-2',
    legIdentityHash: null, codeHash: 'y', legCount: 2,
    combinedOdds: 3.1, publishedAt: 0 });
  r2.setClock('2026-03-01');
  assert.equal(r2.product.publishBoardDay(coded('2026-03-01', code2)).ok,
    true);
  const got2 = r2.claimAt(coded('2026-03-01', code2), '2026-03-01');
  assert.equal(got2.state, 'revealed');
  assert.ok(got2.slip.code === code2);
});

// Lane774 leap control and stale invalid start. 2028 is a leap
// year, so 2028-02-29 is a real day: future refuses by the future
// guard, on the date it publishes and reveals. Start on a stale
// invalid coded board records nothing in the registry and starts
// carryover pending bound to Lagos today, never the impossible
// date. Legacy migration with an invalid boardDate falls back to
// the Lagos start day.
test('B8 leap day publishes on its date, invalid start records nothing', () => {
  const code = synthetic();
  const r = rig(withheld('2028-02-28'));
  assert.equal(r.startAt(withheld('2028-02-28'), '2028-02-28').ok, true);
  const early = r.product.publishBoardDay(coded('2028-02-29', code));
  assert.equal(early.ok, false);
  assert.equal(early.reason, 'board_publication_future_date');
  r.setClock('2028-02-29');
  assert.equal(r.product.publishBoardDay(coded('2028-02-29', code)).ok,
    true);
  const got = r.claimAt(coded('2028-02-29', code), '2028-02-29');
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);

  const r2 = rig(withheld('2026-02-28'));
  const started = r2.startAt(coded('2026-02-30', synthetic()),
    '2026-03-01');
  assert.equal(started.ok, true);
  assert.equal(started.trial.freeTrialCode.state, 'awaiting_coded_day');
  assert.equal(started.trial.freeTrialCode.carryoverPending, true);
  assert.equal(started.trial.freeTrialCode.eligibleCodedBoardDate, null);
  assert.equal(r2.db.data.codedDayRegistry.length, 0);
  assert.equal(r2.db.data.trials[0].boardDate, '2026-03-01');
  assert.equal(r2.db.data.trials[0].freeTrialCode.startedBoardDate,
    '2026-03-01');
  const code3 = synthetic();
  assert.equal(r2.product.publishBoardDay(coded('2026-03-01', code3)).ok,
    true);
  assert.equal(r2.claimAt(coded('2026-03-01', code3), '2026-03-01').state,
    'revealed');

  const db = createLocalDb({});
  const r3 = rig(withheld('2026-03-01'), db);
  r3.setClock('2026-03-01');
  assert.equal(r3.product.publishBoardDay(withheld('2026-03-01')).ok, true);
  db.data.trials = [{ userId: 'legacy-1', startedAt: at('2026-03-01'),
    expiresAt: at('2026-03-01') + 7 * 86400000,
    boardDate: '2026-02-30', freeTrialCodeRevealedAt: null,
    freeTrialCodeBoardDate: null }];
  const migrated = r3.product.migrateFreeTrials({});
  assert.equal(migrated.ok, true);
  assert.equal(migrated.counts.awaitingCodedDay, 1);
  assert.equal(db.data.trials[0].freeTrialCode.startedBoardDate,
    '2026-03-01');
});
