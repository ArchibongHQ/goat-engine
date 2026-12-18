// CP-34 credit metering: reserve per target, failed target costs
// nothing, balance and charge on every receipt, charge order kept.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createCreditLedger } from '../src/credits.js';
import { createConversionService, createQuotaLedger } from '../src/service.js';
import { createMappingTable } from '../src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../src/adapter.js';

test('reserve then settle: failed target refunded, order and balance shown', () => {
  const ledger = createCreditLedger({ u1: 5 });
  const r = ledger.reserve({ userId: 'u1', idempotencyKey: 'k1', targets: [
    { targetBookmaker: 'Bet9ja', cost: 2 }, { targetBookmaker: 'BetKing', cost: 1 }] });
  assert.equal(r.status, 'reserved');
  assert.equal(r.balance, 2);
  assert.equal(r.reserved, 3);
  const s = ledger.settle(r.reservationId, [
    { targetBookmaker: 'BetKing', status: 'failed' },
    { targetBookmaker: 'Bet9ja', status: 'partial' }]);
  assert.equal(s.charged, 2);
  assert.equal(s.refunded, 1);
  assert.equal(s.balance, 3);
  assert.deepEqual(s.lines.map((l) => [l.targetBookmaker, l.outcome]),
    [['Bet9ja', 'charged'], ['BetKing', 'refunded']]);
  const again = ledger.settle(r.reservationId, [
    { targetBookmaker: 'Bet9ja', status: 'failed' }]);
  assert.deepEqual(again, s);
  assert.equal(ledger.balance('u1'), 3);
});

test('insufficient balance reserves nothing; replay and bad input fail closed', () => {
  const ledger = createCreditLedger({ u1: 1 });
  const r = ledger.reserve({ userId: 'u1', idempotencyKey: 'k1', targets: [
    { targetBookmaker: 'Bet9ja', cost: 2 }] });
  assert.equal(r.status, 'insufficient-credits');
  assert.equal(r.charged, 0);
  assert.equal(ledger.balance('u1'), 1);
  const ok = ledger.reserve({ userId: 'u1', idempotencyKey: 'k2', targets: [
    { targetBookmaker: 'Bet9ja', cost: 1 }] });
  const replay = ledger.reserve({ userId: 'u1', idempotencyKey: 'k2', targets: [
    { targetBookmaker: 'Bet9ja', cost: 1 }] });
  assert.equal(replay.reservationId, ok.reservationId);
  assert.equal(ledger.balance('u1'), 0);
  assert.throws(() => ledger.reserve({ userId: 'u1', idempotencyKey: 'k2', targets: [
    { targetBookmaker: 'BetKing', cost: 1 }] }), /idempotency/);
  assert.throws(() => createCreditLedger({ u1: -1 }), /balance/);
  assert.throws(() => ledger.reserve({ userId: 'u1', idempotencyKey: 'k3', targets: [
    { targetBookmaker: 'Bet9ja', cost: 0 }] }), /cost/);
  assert.throws(() => ledger.reserve({ userId: '', idempotencyKey: 'k3', targets: [
    { targetBookmaker: 'Bet9ja', cost: 1 }] }), /userId/);
  const unknown = ledger.settle(ok.reservationId, [
    { targetBookmaker: 'Bet9ja', status: 'mystery' }]);
  assert.equal(unknown.charged, 0);
  assert.equal(unknown.refunded, 1);
  assert.equal(unknown.lines[0].flag, 'unknown-status-refunded');
});

test('service wiring: failed conversion costs no credit, receipt on result', async () => {
  const registry = createAdapterRegistry();
  registry.register(createLocalStubAdapter(
    { bookmaker: 'Bet9ja', availableMarkets: ['1x2'] }));
  const credits = createCreditLedger({ u1: 3 });
  const service = createConversionService({
    mappingTable: createMappingTable({ version: 1, entries: [
      { sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja',
        sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] }] }),
    registry, quotaLedger: createQuotaLedger({ u1: 9 }), creditLedger: credits,
    sleeper: async () => {}, minDelayMs: 0 });
  const failed = await service.convert({ userId: 'u1', idempotencyKey: 'a1',
    sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', authMode: 'logged-out',
    legs: [{ fixtureId: 'f1', market: 'corners-9.5', selection: 'over' }] });
  assert.equal(failed.status, 'failed');
  assert.equal(failed.credits.charged, 0);
  assert.equal(failed.credits.refunded, 1);
  assert.equal(failed.credits.balance, 3);
  const ok = await service.convert({ userId: 'u1', idempotencyKey: 'a2',
    sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', authMode: 'logged-out',
    legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] });
  assert.equal(ok.status, 'complete');
  assert.equal(ok.credits.charged, 1);
  assert.equal(ok.credits.balance, 2);
  const broke = createCreditLedger({ u1: 0 });
  const service2 = createConversionService({
    mappingTable: createMappingTable({ version: 1, entries: [
      { sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja',
        sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] }] }),
    registry, quotaLedger: createQuotaLedger({ u1: 9 }), creditLedger: broke,
    sleeper: async () => {}, minDelayMs: 0 });
  const refused = await service2.convert({ userId: 'u1', idempotencyKey: 'a3',
    sourceBookmaker: 'SportyBet', targetBookmaker: 'Bet9ja', authMode: 'logged-out',
    legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] });
  assert.equal(refused.status, 'insufficient-credits');
  assert.equal(refused.credits.charged, 0);
  assert.equal(refused.credits.balance, 0);
});
