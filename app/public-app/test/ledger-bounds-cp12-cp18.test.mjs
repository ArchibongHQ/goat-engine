// CP-12 and CP-18 bounds, 18 Dec 2026. The ledger store is a
// local file the whole app reloads, so one account must not grow
// it without limit, and a long idempotency key must not be cut
// down into another key. Localhost proof only, stays BUILT.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createSubscriberLedger } from '../subscriber-ledger.mjs';

const make = () => {
  const db = { data: {}, audit() {}, save() {}, reloadCollection() {} };
  return { db, ledger: createSubscriberLedger({ db, now: () => 0 }) };
};
const good = { code: 'TEST-ONE', bookmaker: 'SportyBet',
  stakeNaira: 1000, combinedOdds: 2.5 };

test('bankroll: per user cap, replay at cap still works, other user unaffected', () => {
  const { db, ledger } = make();
  db.data.bankrollEntries = Array.from({ length: 1000 }, (_, i) => ({
    id: `bank-${i}`, userId: 'u1', status: 'open', stakeNaira: 1,
    idempotencyKey: i === 0 ? 'k-first' : null }));
  const over = ledger.addBankroll('u1', good);
  assert.equal(over.ok, false);
  assert.equal(over.reason, 'too_many_entries');
  assert.equal(db.data.bankrollEntries.length, 1000);
  const replay = ledger.addBankroll('u1', { ...good, idempotencyKey: 'k-first' });
  assert.equal(replay.ok, true);
  assert.equal(replay.replay, true);
  assert.equal(ledger.addBankroll('u2', good).ok, true);
});

test('bankroll: long or non-string idempotency key refused, never truncated', () => {
  const { db, ledger } = make();
  const long = 'k'.repeat(81);
  assert.equal(ledger.addBankroll('u1', { ...good, idempotencyKey: long }).reason,
    'invalid_idempotency_key');
  assert.equal(ledger.addBankroll('u1', { ...good, idempotencyKey: 42 }).reason,
    'invalid_idempotency_key');
  assert.equal(db.data.bankrollEntries.length, 0);
  const ok = ledger.addBankroll('u1', { ...good, idempotencyKey: 'k'.repeat(80) });
  assert.equal(ok.ok, true);
});

test('bankroll: stake that rounds to zero and non-string fields refused', () => {
  const { db, ledger } = make();
  assert.equal(ledger.addBankroll('u1', { ...good, stakeNaira: 0.001 }).reason,
    'invalid_stake');
  assert.equal(ledger.addBankroll('u1', { ...good, code: 12345 }).reason,
    'invalid_code');
  assert.equal(ledger.addBankroll('u1', { ...good, bookmaker: { name: 'x' } }).reason,
    'invalid_bookmaker');
  assert.equal(db.data.bankrollEntries.length, 0);
});

test('support reply: message cap per thread and overlong message refused whole', () => {
  const { db, ledger } = make();
  const thread = ledger.openSupportThread('u1',
    { tag: 'conversion', summary: 'Code converted wrong.' });
  const long = ledger.replySupportThread('u1',
    { reference: thread.reference, message: 'x'.repeat(1001) });
  assert.equal(long.ok, false);
  assert.equal(long.reason, 'message_too_long');
  assert.equal(db.data.supportThreads[0].messages.length, 1);
  db.data.supportThreads[0].messages = Array.from({ length: 200 },
    () => ({ from: 'user', text: 'hi', at: 'x' }));
  const over = ledger.replySupportThread('u1',
    { reference: thread.reference, message: 'one more' });
  assert.equal(over.ok, false);
  assert.equal(over.reason, 'too_many_messages');
  assert.equal(db.data.supportThreads[0].messages.length, 200);
});

test('support: open thread cap per user, closed threads free a slot, other user unaffected (B33)', () => {
  const { db, ledger } = make();
  const refs = [];
  for (let i = 0; i < 10; i += 1) {
    const t = ledger.openSupportThread('u1', { tag: 'account', summary: `Issue ${i}` });
    assert.match(t.reference, /^SUP-/);
    refs.push(t.reference);
  }
  const over = ledger.openSupportThread('u1', { tag: 'account', summary: 'One too many' });
  assert.equal(over.ok, false);
  assert.equal(over.reason, 'too_many_open_threads');
  assert.equal(over.limit, 10);
  assert.equal(over.openThreads, 10);
  assert.equal(db.data.supportThreads.filter((t) => t.userId === 'u1').length, 10);
  // Another user is not held by u1's cap.
  assert.match(ledger.openSupportThread('u2',
    { tag: 'account', summary: 'Mine still works' }).reference, /^SUP-/);
  // Closing one frees exactly one slot. Answered still counts open.
  db.data.supportThreads[0].status = 'answered';
  assert.equal(ledger.openSupportThread('u1',
    { tag: 'account', summary: 'Still full' }).reason, 'too_many_open_threads');
  ledger.satisfySupportThread('u1', { reference: refs[0], satisfied: true });
  assert.match(ledger.openSupportThread('u1',
    { tag: 'account', summary: 'Slot freed' }).reference, /^SUP-/);
  assert.equal(ledger.openSupportThread('u1',
    { tag: 'account', summary: 'Full again' }).reason, 'too_many_open_threads');
});
