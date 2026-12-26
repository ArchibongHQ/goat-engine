// Lane3620: Peter four-step Free Trial. Signup, next day 3 odds
// code once for a trial user who never received it, shown on the
// signed-in dashboard, gone after 24 hours. No board identity
// secret gates this path. Synthetic codes only, never printed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { createProduct } from '../product.mjs';
import { createLocalDb } from '../local-services.mjs';

const synthetic = () => randomBytes(4).toString('hex').toUpperCase();
const at = (date, hour = 10) => Date.parse(`${date}T${String(hour).padStart(2, '0')}:00:00+01:00`);
// Deliberately no generationId and no leg identity tuples: the
// simple trial needs the signed-in account and the board slip,
// not a vault-signed board identity record.
const coded = (date, code) => ({
  status: 'published', date,
  freeTrialSlip: { category: 'three_odds', name: '3 odds', code,
    legs: 2, combinedOdds: 3.1 },
  slips: [],
});
const empty = (date) => ({ status: 'published', date,
  freeTrialSlip: { category: 'three_odds', code: null, legs: [],
    combinedOdds: null }, slips: [] });

function rig(startDate) {
  let nowMs = at(startDate);
  let board = empty(startDate);
  const db = createLocalDb({});
  const product = createProduct({ db, prices: {}, now: () => nowMs,
    getBoard: () => board });
  return { db, product,
    set(date, b, hour = 10) { nowMs = at(date, hour); board = b; },
    setMs(ms, b) { nowMs = ms; if (b) board = b; },
    nowMs: () => nowMs };
}

test('signup day shows no code, next day code shows once on dashboard', () => {
  const code = synthetic();
  const r = rig('2026-12-26');
  assert.equal(r.product.startTrial('u1').ok, true);
  r.set('2026-12-26', coded('2026-12-26', synthetic()));
  const sameDay = r.product.revealFreeTrialCode('u1', coded('2026-12-26', synthetic()));
  assert.equal(sameDay.slip, null);
  r.set('2026-12-27', coded('2026-12-27', code));
  const got = r.product.revealFreeTrialCode('u1', coded('2026-12-27', code));
  assert.equal(got.state, 'revealed');
  assert.ok(got.slip.code === code);
  // Still on the dashboard later the same day, within 24 hours.
  r.set('2026-12-27', coded('2026-12-27', code), 20);
  const again = r.product.revealFreeTrialCode('u1', coded('2026-12-27', code));
  assert.ok(again.slip.code === code);
  assert.ok(!JSON.stringify(r.db.data).includes(code));
});

test('code disappears after 24 hours and never comes back', () => {
  const code = synthetic();
  const r = rig('2026-12-26');
  r.product.startTrial('u1');
  r.set('2026-12-27', coded('2026-12-27', code));
  assert.ok(r.product.revealFreeTrialCode('u1', coded('2026-12-27', code)).slip);
  r.setMs(r.nowMs() + 24 * 3600e3 + 1, coded('2026-12-28', synthetic()));
  const gone = r.product.revealFreeTrialCode('u1', coded('2026-12-28', synthetic()));
  assert.equal(gone.slip, null);
  r.set('2026-12-29', coded('2026-12-29', synthetic()));
  assert.equal(r.product.revealFreeTrialCode('u1', coded('2026-12-29', synthetic())).slip, null);
});

test('next day with no code does not use it up, first coded day after sends it', () => {
  const code = synthetic();
  const r = rig('2026-12-26');
  r.product.startTrial('u1');
  r.set('2026-12-27', empty('2026-12-27'));
  assert.equal(r.product.revealFreeTrialCode('u1', empty('2026-12-27')).slip, null);
  r.set('2026-12-28', coded('2026-12-28', code));
  const got = r.product.revealFreeTrialCode('u1', coded('2026-12-28', code));
  assert.ok(got.slip.code === code);
});

test('a trial user who already received it gets no second code', () => {
  const r = rig('2026-12-26');
  r.product.startTrial('u1');
  assert.equal(r.product.startTrial('u1').ok, false);
  r.set('2026-12-27', coded('2026-12-27', synthetic()));
  assert.ok(r.product.revealFreeTrialCode('u1', coded('2026-12-27', synthetic())).slip);
  r.setMs(r.nowMs() + 25 * 3600e3, coded('2026-12-28', synthetic()));
  assert.equal(r.product.revealFreeTrialCode('u1', coded('2026-12-28', synthetic())).slip, null);
  const status = r.product.trialStatus('u1');
  assert.match(status.trial.note, /next day/i);
  assert.match(status.trial.note, /24 hours/i);
});
