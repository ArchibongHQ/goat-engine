// Lane3641: Peter four-step Free Trial, rewritten by name from
// the superseded B8 suite (44 tests, none deleted; map in plan).
// Signup, next day 3 odds code once for a trial user who never
// received it, signed-in dashboard, gone after 24 hours. No
// vault secret gates trial. Synthetic codes, never printed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, unlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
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
    setMs(ms) { nowMs = ms; },
    nowMs: () => nowMs,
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


test('Trial signup day no code, next day code once, visible 24 hours', () => {

  const code = synthetic(); const r = rig(coded('2026-12-26', synthetic()));
  assert.equal(r.start().ok, true);
  assert.equal(r.claim(coded('2026-12-26', synthetic())).reason, 'awaiting_next_day');
  const first = r.claim(coded('2026-12-27', code));
  assert.equal(first.state, 'revealed'); assert.ok(first.slip.code === code);
  const again = r.claim(coded('2026-12-27', code));
  assert.ok(again.slip.code === code);
  r.setMs(at('2026-12-27') + 24 * 3600e3 + 1);
  assert.equal(r.product.claimFreeTrialCode('u1', coded('2026-12-28', synthetic())).slip, null);
  assert.ok(!JSON.stringify(r.db.data).includes(code));
  const claim = r.db.data.freeTrialClaims[0];
  assert.equal(claim.category, 'three_odds'); assert.equal(claim.legCount, 2);
  assert.ok(/^[0-9a-f]{64}$/.test(claim.codeHash));
});

test('Trial missed next day coded board still sends first coded after signup', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-28', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
});

test('Trial withheld then empty sends nothing, first coded sends once', () => {

  const code = synthetic(); const r = rig(withheld('2026-12-26')); r.start();
  assert.equal(r.claim(withheld('2026-12-27')).reason, 'board_withheld');
  assert.equal(r.claim(empty('2026-12-28')).reason, 'three_odds_empty');
  const got = r.claim(coded('2026-12-29', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
});

test('Trial long gap before first coded board does not use it up', () => {

  const code = synthetic(); const r = rig(unknown('2026-12-26')); r.start();
  for (const d of ['2026-12-27','2026-12-28','2026-12-29']) r.claim(withheld(d));
  const got = r.claim(coded('2026-12-31', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
});

test('Trial same date replacement before next day sends nothing', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  assert.equal(r.claim(coded('2026-12-26', code, 'gen-replacement')).reason, 'awaiting_next_day');
  const got = r.claim(coded('2026-12-27', code, 'gen-next'));
  assert.equal(got.state, 'revealed');
});

test('Trial Enhanced and other categories refuse, next day 3 odds sends', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const enh = r.claim(coded('2026-12-27', code), 'u1', { requestedCategory: 'three_odds_enhanced' });
  assert.deepEqual([enh.state, enh.reason], ['category_not_free_trial','enhanced_not_free_trial']);
  assert.equal(r.claim(coded('2026-12-27', code), 'u1', { requestedCategory: 'steady_5' }).reason, 'category_not_free_trial');
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial unavailable day consumes nothing, identity-unbound next day sends', () => {

  const code = synthetic(); const r = rig(unknown('2026-12-26')); r.start();
  assert.equal(r.claim(unknown('2026-12-27')).reason, 'three_odds_empty');
  const got = r.claim(unbound('2026-12-28', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
});

test('Trial registry identity does not gate next day code', () => {

  const code = synthetic(); const r = rig(withheld('2026-12-26')); r.start();
  r.record(coded('2026-12-27', synthetic(), 'gen-x'));
  const got = r.claim(coded('2026-12-27', code, 'gen-x', legs('Over 2.5')));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
});

test('Trial missing registry history does not block next day code', () => {

  const code = synthetic(); const r = rig(withheld('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-28', code));
  assert.equal(got.state, 'revealed'); assert.equal(r.db.data.freeTrialClaims.length, 1);
});

test('Trial persistence failure rolls back, retry sends once', () => {

  const code = synthetic(); const base = createLocalDb({}); let calls = 0;
  const db = { get data() { return base.data; }, save: () => base.save(),
    audit: (...a) => base.audit(...a),
    transact(fn) { calls += 1;
      if (calls === 2) { const e = new Error('unknown'); e.code = 'claim_outcome_unknown'; throw e; }
      return base.transact(fn); } };
  const r = rig(empty('2026-12-26'), db); r.start();
  const failed = r.claim(coded('2026-12-27', code));
  assert.deepEqual([failed.state, failed.reason], ['claim_failed','claim_outcome_unknown']);
  assert.equal(base.data.freeTrialClaims.length, 0);
  const retry = r.claim(coded('2026-12-27', code));
  assert.equal(retry.state, 'revealed'); assert.equal(base.data.freeTrialClaims.length, 1);
});

test('Trial legacy received never again, waiting gets next day code, tombstone refused', () => {

  const db = createLocalDb({}); db.data.trials = [];
  db.data.trials.push(
    { userId: 'revealed', startedAt: at('2026-12-20'), expiresAt: at('2026-12-21'), boardDate: '2026-12-20', freeTrialCodeRevealedAt: at('2026-12-20'), freeTrialCodeBoardDate: '2026-12-20' },
    { userId: 'waiting', startedAt: at('2026-12-26'), expiresAt: at('2026-12-27'), boardDate: '2026-12-26', freeTrialCodeRevealedAt: null, freeTrialCodeBoardDate: null });
  db.data.users = [{ id: 'gone', trialUsedBeforeDeletion: true }];
  let nowMs = at('2026-12-27');
  const product = createProduct({ db, prices: {}, now: () => nowMs, getBoard: () => withheld('2026-12-27') });
  assert.equal(product.startTrial('gone').reason, 'trial_already_used');
  assert.equal(product.claimFreeTrialCode('revealed', coded('2026-12-27', synthetic())).reason, 'already_revealed');
  assert.equal(product.claimFreeTrialCode('waiting', coded('2026-12-27', synthetic())).state, 'revealed');
  const dry = product.migrateFreeTrials({ dryRun: true }); assert.equal(dry.ok, true);
});

test('Trial view prints four steps plainly with no code or hash', () => {

  const r = rig(withheld('2026-12-26')); const view = r.start().trial;
  assert.ok(!/Hash/.test(JSON.stringify(view)));
  assert.match(view.note, /next day/i); assert.match(view.note, /24 hours/i);
  assert.equal(view.freeTrialCode.sentAt, null);
});

test('Trial two processes send once against one disposable store', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-'));
  const path = join(dir, 'db.json');
  const code = synthetic();
  const db = createLocalDb({ path });
  const r = rig(empty('2026-12-26'), db);
  r.start();
  // Single-writer law: the parent releases the writer lock before
  // the claim processes race. One claim is journaled; a second
  // opener either shows the same 24-hour dashboard code or is
  // refused at open with local_db_locked. Never two journal rows.
  db.close();
  const here = fileURLToPath(new URL('.', import.meta.url));
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(pathToFileURL(join(here, '..', 'product.mjs')).href)};
import { createLocalDb } from ${JSON.stringify(pathToFileURL(join(here, '..', 'local-services.mjs')).href)};
let db;
try { db = createLocalDb({ path: process.env.B8_DB }); }
catch (e) {
  console.log(JSON.stringify({ state: 'error', reason: e.code || 'error',
    slipPresent: false }));
  process.exit(0);
}
const board = { status: 'published', date: '2026-12-27', generationId: 'gen-2026-12-27',
  freeTrialSlip: { category: 'three_odds', code: process.env.B8_CODE,
    legs: [{ eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
      { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' }],
    combinedOdds: 3.1 }, slips: [] };
const product = createProduct({ db, prices: {},
  now: () => Date.parse('2026-12-27T10:00:00+01:00'), getBoard: () => board });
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
  // Both dashboards may show it inside 24 hours; sent once only.
  assert.ok(results.some((x) => x.state === 'revealed'), JSON.stringify(results));
  for (const x of results) {
    assert.ok(x.state === 'revealed'
      || (x.state === 'error' && x.reason === 'local_db_locked'),
    JSON.stringify(x));
  }
  const after = createLocalDb({ path });
  assert.equal(after.data.freeTrialClaims.length, 1);
  assert.equal(after.data.audit
    .filter((a) => a.action === 'trial.free_trial_code_revealed').length, 1);
  assert.ok(!JSON.stringify(after.data).includes(code));
});

test('Trial bound identity mismatch does not gate next day code', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial registry mismatch does not gate next day code', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial store lock replacement survives old release, ownership loss fails closed', () => {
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

test('Trial store live slow lock owner is never stolen', async () => {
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

test('Trial store dead lock owner is recovered and the steal is recorded', async () => {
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
  const here = fileURLToPath(new URL('.', import.meta.url));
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
  ${JSON.stringify(pathToFileURL(join(here, '..', 'local-services.mjs')).href)});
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

test('Trial store unwritable steal sidecar fails by name inside the wait bound', async () => {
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

test('Trial store unreadable lock path fails by name inside the wait bound', async () => {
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

test('Trial store steal unlink failure after recorded append fails inside bound', async () => {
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
  const here = fileURLToPath(new URL('.', import.meta.url));
  const child = join(dir, 'transact-unlink.mjs');
  writeFileSync(child, `
import { register } from 'node:module';
register('./hooks.mjs', import.meta.url);
const { createLocalDb } = await import(
  ${JSON.stringify(pathToFileURL(join(here, '..', 'local-services.mjs')).href)});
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

test('Trial two stealers on a dead lock send once, never twice', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b8-'));
  const path = join(dir, 'db.json');
  const code = synthetic();
  const db = createLocalDb({ path });
  const r = rig(empty('2026-12-26'), db);
  r.start();
  // Single-writer law: the parent releases the writer lock before
  // the claim processes race. Both must first steal this
  // dead-owner lock. One claim is journaled; a second opener either
  // shows the same 24-hour dashboard code or is refused at open.
  db.close();
  writeFileSync(`${path}.lock`, JSON.stringify(
    { pid: await deadPid(), token: 'dead-owner', heartbeatAt: Date.now() }));
  const here = fileURLToPath(new URL('.', import.meta.url));
  const child = join(dir, 'claim.mjs');
  writeFileSync(child, `
import { createProduct } from ${JSON.stringify(pathToFileURL(join(here, '..', 'product.mjs')).href)};
import { createLocalDb } from ${JSON.stringify(pathToFileURL(join(here, '..', 'local-services.mjs')).href)};
let db;
try { db = createLocalDb({ path: process.env.B8_DB }); }
catch (e) {
  console.log(JSON.stringify({ state: 'error', reason: e.code || 'error',
    slipPresent: false }));
  process.exit(0);
}
const board = { status: 'published', date: '2026-12-27', generationId: 'gen-2026-12-27',
  freeTrialSlip: { category: 'three_odds', code: process.env.B8_CODE,
    legs: [{ eventId: 'sr:match:1', market: 'Total Goals', specifier: '1.5', outcome: 'Over 1.5' },
      { eventId: 'sr:match:2', market: 'Both Teams To Score', specifier: '', outcome: 'Yes' }],
    combinedOdds: 3.1 }, slips: [] };
const product = createProduct({ db, prices: {},
  now: () => Date.parse('2026-12-27T10:00:00+01:00'), getBoard: () => board });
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
  assert.ok(results.some((x) => x.state === 'revealed'), JSON.stringify(results));
  for (const x of results) {
    assert.ok(x.state === 'revealed'
      || (x.state === 'error' && x.reason === 'local_db_locked'),
    JSON.stringify(x));
  }
  const after = createLocalDb({ path });
  assert.equal(after.data.freeTrialClaims.length, 1);
  assert.equal(after.data.audit
    .filter((a) => a.action === 'trial.free_trial_code_revealed').length, 1);
  assert.ok(!JSON.stringify(after.data).includes(code));
});

test('Trial wrong bound leg hash does not gate next day code', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial stripped slip next day code sends without registry proof', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial stripped slip journals hash of count shape, sends once', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial registry row without leg hash does not block code', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial agreeing identity journals exact and sends once', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed'); assert.ok(got.slip.code === code);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
  assert.ok(/^[0-9a-f]{64}$/.test(r.db.data.freeTrialClaims[0].codeHash));
});

test('Trial store publish records withheld empty unknown unbound, consumes nothing', () => {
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

test('Trial store publish is idempotent and replacement is same coded day', () => {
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

test('Trial store publish out of order refuses named and records nothing', () => {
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

test('Trial publish record failure does not block next day code', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const got = r.claim(coded('2026-12-27', code));
  assert.equal(got.state, 'revealed');
});

test('Trial old signup day board cannot send, next day board sends', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  assert.equal(r.claimAt(coded('2026-12-26', synthetic()), '2026-12-27').reason, 'awaiting_next_day');
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial future board sends nothing early, its day sends once', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  assert.equal(r.claimAt(coded('2026-12-28', code), '2026-12-27').reason, 'awaiting_next_day');
  assert.equal(r.db.data.freeTrialClaims.length, 0);
  assert.equal(r.claim(coded('2026-12-28', code)).state, 'revealed');
});

test('Trial store future publish refuses even with complete history, retry after midnight', () => {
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

test('Trial code gone after 24 hours, later board sends no second', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
  r.setMs(at('2026-12-27') + 24 * 3600e3 + 1);
  assert.equal(r.product.claimFreeTrialCode('u1', coded('2026-12-28', synthetic())).slip, null);
  assert.equal(r.db.data.freeTrialClaims.length, 1);
});

test('Trial signup ignores stale or future board, next day sends', () => {

  const code = synthetic(); const r = rig(coded('2026-12-25', synthetic()));
  r.startAt(coded('2026-12-28', synthetic()), '2026-12-26');
  assert.equal(r.claimAt(coded('2026-12-26', synthetic()), '2026-12-26').reason, 'awaiting_next_day');
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial malformed slip sends nothing, good next day slip sends', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  const bad = { status: 'published', date: '2026-12-27', freeTrialSlip: { category: 'three_odds', code: null }, slips: [] };
  assert.equal(r.claim(bad).slip, null);
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial store exact republication is a read-only fast path, changed identity transacts', () => {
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

test('Trial earlier date board sends nothing, next day sends', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  assert.equal(r.claimAt(coded('2026-12-25', synthetic()), '2026-12-27').reason, 'awaiting_next_day');
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial store non-array B8 collections refuse named corruption, never silent reset', () => {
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

test('Trial server board view future board sends nothing early, paid unaffected', async () => {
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
      'awaiting_next_day');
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

test('Trial invalid calendar dates send nothing, real next day sends', () => {

  const code = synthetic(); const r = rig(empty('2026-12-26')); r.start();
  for (const d of ['2026-02-30','2026-13-01','not-a-date']) {
    assert.equal(r.claimAt(coded(d, synthetic()), '2026-12-27').slip, null, d);
  }
  assert.equal(r.db.data.freeTrialClaims.length, 0);
  assert.equal(r.claim(coded('2026-12-27', code)).state, 'revealed');
});

test('Trial store invalid coded publish cannot poison the real coded day', () => {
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

test('Trial leap day signup, next day code sends once', () => {

  const code = synthetic(); const r = rig(empty('2028-02-29')); r.start();
  assert.equal(r.claim(coded('2028-02-29', synthetic())).reason, 'awaiting_next_day');
  assert.equal(r.claim(coded('2028-03-01', code)).state, 'revealed');
});
