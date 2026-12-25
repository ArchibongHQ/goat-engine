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
    start(user = 'u1') { return product.startTrial(user); },
    claim(b, user = 'u1', opts) { nowMs = at(b.date); board = b;
      return product.claimFreeTrialCode(user, b, opts); } };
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
  r.product.recordBoardDay(coded('2026-12-27', synthetic()));
  const late = r.claim(coded('2026-12-28', synthetic()));
  assert.equal(late.reason, 'coded_day_expired');
  const code = synthetic();
  const r2 = rig(unknown('2026-12-26'));
  r2.start();
  for (const d of ['2026-12-27', '2026-12-28', '2026-12-29', '2026-12-30'])
    r2.product.recordBoardDay(withheld(d));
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
  r.product.recordBoardDay(coded('2026-12-27', code, 'gen-x'));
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
  const here = new URL('.', import.meta.url).pathname;
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(join(here, '..', 'product.mjs'))};
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
const db = createLocalDb({ path: process.env.B8_DB });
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
  assert.deepEqual(results.map((x) => x.state).sort(),
    ['already-revealed', 'revealed']);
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
  r.product.recordBoardDay(boundBoard('2026-12-27', code));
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
  const child = join(dir, 'transact.mjs');
  writeFileSync(child, `
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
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
  const started = Date.now();
  execFile(process.execPath, [child],
    { timeout: 5000, killSignal: 'SIGKILL',
      env: { ...process.env, B8_DB: path, B8_WAIT: String(lockWaitMs) } },
    (err, stdout) => resolve({ err, elapsedMs: Date.now() - started,
      out: stdout ? JSON.parse(stdout) : null }));
});

test('B8 unwritable steal sidecar fails by name inside the wait bound', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-lock-'));
  const path = join(dir, 'db.json');
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  // A directory at the sidecar path makes every steal append throw.
  mkdirSync(`${path}.lock-steals.log`);
  const { err, elapsedMs, out } = await transactChild(dir, path, 300);
  assert.equal(err, null, 'child must return, not be killed by timeout');
  assert.ok(elapsedMs < 4000, `elapsed ${elapsedMs}ms inside hard bound`);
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
  const { err, elapsedMs, out } = await transactChild(dir, path, 300);
  assert.equal(err, null, 'child must return, not be killed by timeout');
  assert.ok(elapsedMs < 4000, `elapsed ${elapsedMs}ms inside hard bound`);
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
  // sidecar append succeeds and only the lock unlink throws.
  // Permission bits cannot simulate this because tests run as root.
  writeFileSync(join(dir, 'fs-wrapper.mjs'), `
import * as real from 'fs';
export const appendFileSync = real.appendFileSync;
export const closeSync = real.closeSync;
export const existsSync = real.existsSync;
export const fsyncSync = real.fsyncSync;
export const fstatSync = real.fstatSync;
export const mkdirSync = real.mkdirSync;
export const openSync = real.openSync;
export const readFileSync = real.readFileSync;
export const renameSync = real.renameSync;
export const statSync = real.statSync;
export const writeSync = real.writeSync;
export const unlinkSync = (p) => {
  if (String(p).endsWith('.lock')) {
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
  const started = Date.now();
  const { err, out } = await new Promise((resolve) => {
    execFile(process.execPath, [child],
      { timeout: 5000, killSignal: 'SIGKILL',
        env: { ...process.env, B8_DB: path } },
      (error, stdout) => resolve({ err: error,
        out: stdout ? JSON.parse(stdout) : null }));
  });
  assert.equal(err, null, 'child must return, not be killed by timeout');
  assert.ok(Date.now() - started < 4000, 'elapsed inside hard bound');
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
  // Both claim processes must first steal this dead-owner lock.
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  const here = new URL('.', import.meta.url).pathname;
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(join(here, '..', 'product.mjs'))};
import { createLocalDb } from ${JSON.stringify(join(here, '..', 'local-services.mjs'))};
const db = createLocalDb({ path: process.env.B8_DB });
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
  assert.deepEqual(results.map((x) => x.state).sort(),
    ['already-revealed', 'revealed']);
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
  r.product.recordBoardDay(coded('2026-12-27', code));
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
  r.product.recordBoardDay(boundBoard('2026-12-27', code));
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
  r.product.recordBoardDay(coded('2026-12-27', code));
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
    const pub = r.product.publishBoardDay(b);
    assert.equal(pub.ok, true);
    assert.equal(pub.boardDate, b.date);
  }
  const rows = r.db.data.codedDayRegistry;
  assert.deepEqual(rows.map((x) => [x.boardDate, x.status]), [
    ['2026-12-26', 'withheld'], ['2026-12-27', 'empty'],
    ['2026-12-28', 'unknown'], ['2026-12-29', 'identity_unbound']]);
  const code = synthetic();
  const pub = r.product.publishBoardDay(coded('2026-12-30', code));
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
  const first = r.product.publishBoardDay(coded('2026-12-27', code, 'gen-a'));
  const again = r.product.publishBoardDay(coded('2026-12-27', code, 'gen-a'));
  assert.equal(first.ok, true);
  assert.equal(again.ok, true);
  assert.equal(again.recorded, false);
  assert.equal(r.db.data.codedDayRegistry
    .filter((x) => x.status === 'coded').length, 1);
  const code2 = synthetic();
  const repl = r.product.publishBoardDay(coded('2026-12-27', code2, 'gen-b'));
  assert.equal(repl.ok, true);
  assert.equal(repl.recorded, true);
  assert.equal(r.db.data.codedDayRegistry
    .filter((x) => x.status === 'coded').length, 2);
  const got = r.claim(coded('2026-12-27', code2, 'gen-b'));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code2);
  // A later coded day is not a second reveal.
  assert.equal(r.product.publishBoardDay(coded('2026-12-28', synthetic())).ok, true);
  const late = r.claim(coded('2026-12-28', synthetic()));
  assert.ok(late.slip === null);
});

test('B8 publish out of order refuses named and records nothing', () => {
  const r = rig(withheld('2026-12-26'));
  r.start();
  assert.equal(r.product.publishBoardDay(coded('2026-12-28', synthetic())).ok, true);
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
  r2.product.publishBoardDay(coded('2026-12-27', code, 'gen-a'));
  r2.product.publishBoardDay(withheld('2026-12-28'));
  const repub = r2.product.publishBoardDay(coded('2026-12-27', code, 'gen-a'));
  assert.equal(repub.ok, true);
  assert.equal(repub.recorded, false);
  const changed = r2.product.publishBoardDay(coded('2026-12-27', synthetic(), 'gen-a'));
  assert.equal(changed.ok, false);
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
  const pub = r.product.publishBoardDay(coded('2026-12-27', code));
  assert.equal(pub.ok, false);
  assert.equal(pub.reason, 'board_record_failed');
  assert.equal(base.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  // Crash between record and serve: recording succeeds, the serve
  // never happens, and the retry republishes without a second row
  // or a second reveal.
  fail = false;
  assert.equal(r.product.publishBoardDay(coded('2026-12-27', code)).ok, true);
  const retry = r.product.publishBoardDay(coded('2026-12-27', code));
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
  assert.equal(r.product.publishBoardDay(coded('2026-12-28', synthetic())).ok, true);
  const backfill = r.claim(coded('2026-12-27', synthetic()));
  assert.ok(backfill.slip === null);
  assert.equal(backfill.reason, 'board_publication_out_of_order');
  assert.equal(r.db.data.codedDayRegistry
    .some((x) => x.boardDate === '2026-12-27'), false);
  assert.equal(r.db.data.freeTrialClaims.length, 0);
});
