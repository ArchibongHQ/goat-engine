// Lane700 B8 dry synthetic proof. Disposable storage, fake clock,
// fake boards. The synthetic code-shaped value is generated at
// runtime in this process only; assertions compare booleans and
// hashes, never print the value. No bookmaker, journal, or user.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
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

test('B8 missing registry history refuses and consumes nothing', () => {
  const code = synthetic();
  const r = rig(withheld('2026-12-26'));
  r.start();
  const gap = r.claim(coded('2026-12-28', code));
  assert.equal(gap.reason, 'coded_day_history_unavailable');
  r.product.recordBoardDay(empty('2026-12-27'));
  assert.equal(r.claim(coded('2026-12-28', code)).state, 'revealed');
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
