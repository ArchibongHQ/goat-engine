import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMappingTable, lookupMapping } from '../src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../src/adapter.js';
import { createConversionService, createQuotaLedger } from '../src/service.js';

const table = () => createMappingTable({
  version: 1,
  entries: [
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] },
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: 'over-under-2.5', targetMarket: 'total-goals-2.5', equivalence: 'equivalent', flags: ['market-name-differs'] },
    { sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja', sourceMarket: 'asian-handicap-0', targetMarket: 'draw-no-bet', equivalence: 'none', flags: ['not-equivalent'] },
  ],
});

test('mapping lookup: exact, equivalent flagged, none refused, unknown refused', () => {
  const t = table();
  assert.equal(lookupMapping(t, 'sportybet-ng', 'bet9ja', '1x2').ok, true);
  const eq = lookupMapping(t, 'sportybet-ng', 'bet9ja', 'over-under-2.5');
  assert.equal(eq.ok, true);
  assert.ok(eq.flags.includes('equivalent-market'));
  assert.ok(eq.flags.includes('market-name-differs'));
  assert.equal(lookupMapping(t, 'sportybet-ng', 'bet9ja', 'asian-handicap-0').ok, false);
  assert.equal(lookupMapping(t, 'sportybet-ng', 'bet9ja', 'corners-9.5').ok, false);
});

test('mapping table validation rejects duplicates and bad equivalence', () => {
  assert.throws(() => createMappingTable({ version: 1, entries: [
    { sourceBookmaker: 'a', targetBookmaker: 'b', sourceMarket: 'm', targetMarket: 'm', equivalence: 'exact', flags: [] },
    { sourceBookmaker: 'a', targetBookmaker: 'b', sourceMarket: 'm', targetMarket: 'm', equivalence: 'exact', flags: [] },
  ] }));
  assert.throws(() => createMappingTable({ version: 1, entries: [
    { sourceBookmaker: 'a', targetBookmaker: 'b', sourceMarket: 'm', targetMarket: 'm', equivalence: 'close-enough', flags: [] },
  ] }));
});

test('adapter registry: logged-out local stub only, credentials rejected', () => {
  const reg = createAdapterRegistry();
  reg.register(createLocalStubAdapter({ bookmaker: 'bet9ja', availableMarkets: ['1x2'] }));
  assert.ok(reg.get('bet9ja'));
  assert.throws(() => reg.register({ bookmaker: 'x', kind: 'live', authMode: 'logged-out', convertLeg: async () => ({}) }));
  assert.throws(() => reg.register(createLocalStubAdapter({ bookmaker: 'y', availableMarkets: [], credentials: { user: 'u' } })));
  assert.throws(() => reg.register({ bookmaker: 'z', kind: 'local-stub', authMode: 'logged-in', convertLeg: async () => ({}) }));
});

function service({ quota = 5, available = ['1x2', 'total-goals-2.5'] } = {}) {
  const ledger = createQuotaLedger({ 'user-1': quota });
  const reg = createAdapterRegistry();
  reg.register(createLocalStubAdapter({ bookmaker: 'bet9ja', availableMarkets: available }));
  const sleeps = [];
  const svc = createConversionService({
    mappingTable: table(), registry: reg, quotaLedger: ledger,
    sleeper: async (ms) => { sleeps.push(ms); },
    minDelayMs: 800,
  });
  return { svc, ledger, sleeps };
}

const req = (legs, key = 'attempt-1') => ({
  userId: 'user-1', idempotencyKey: key,
  sourceBookmaker: 'sportybet-ng', targetBookmaker: 'bet9ja',
  authMode: 'logged-out', legs,
});

test('complete conversion: flagged, quota charged once, human pace sleeps between legs', async () => {
  const { svc, ledger, sleeps } = service();
  const r = await svc.convert(req([
    { fixtureId: 'f1', market: '1x2', selection: 'home' },
    { fixtureId: 'f2', market: 'over-under-2.5', selection: 'over' },
  ]));
  assert.equal(r.status, 'complete');
  assert.equal(r.quotaCharged, 1);
  assert.equal(ledger.balance('user-1'), 4);
  assert.ok(r.legs[1].flags.includes('equivalent-market'));
  assert.ok(r.flags.includes('odds-may-differ'));
  assert.deepEqual(sleeps, [800]);
  assert.equal(r.code, null); // local stub never fabricates a booking code
});

test('partial conversion still charges quota (any attempt)', async () => {
  const { svc, ledger } = service({ available: ['1x2'] });
  const r = await svc.convert(req([
    { fixtureId: 'f1', market: '1x2', selection: 'home' },
    { fixtureId: 'f2', market: 'over-under-2.5', selection: 'over' },
  ]));
  assert.equal(r.status, 'partial');
  assert.equal(r.quotaCharged, 1);
  assert.equal(ledger.balance('user-1'), 4);
  assert.ok(r.legs[1].flags.includes('market-unavailable'));
});

test('failed conversion (no equivalent market) still charges quota', async () => {
  const { svc, ledger } = service();
  const r = await svc.convert(req([{ fixtureId: 'f1', market: 'asian-handicap-0', selection: 'home' }]));
  assert.equal(r.status, 'failed');
  assert.equal(r.quotaCharged, 1);
  assert.equal(ledger.balance('user-1'), 4);
  assert.ok(r.legs[0].flags.includes('not-equivalent'));
});

test('quota exhausted: refused before attempt, no charge, no conversion', async () => {
  const { svc, ledger } = service({ quota: 0 });
  const r = await svc.convert(req([{ fixtureId: 'f1', market: '1x2', selection: 'home' }]));
  assert.equal(r.status, 'quota-exhausted');
  assert.equal(r.quotaCharged, 0);
  assert.equal(ledger.balance('user-1'), 0);
});

test('idempotent retry of same attempt does not double-charge', async () => {
  const { svc, ledger } = service();
  const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'home' }];
  const a = await svc.convert(req(legs, 'same-key'));
  const b = await svc.convert(req(legs, 'same-key'));
  assert.equal(a.quotaCharged, 1);
  assert.equal(b.quotaCharged, 0);
  assert.equal(b.idempotentReplay, true);
  assert.equal(ledger.balance('user-1'), 4);
});

test('logged-in or credentialled requests rejected, quota untouched', async () => {
  const { svc, ledger } = service();
  await assert.rejects(() => svc.convert({ ...req([{ fixtureId: 'f1', market: '1x2', selection: 'home' }]), authMode: 'logged-in' }));
  await assert.rejects(() => svc.convert({ ...req([{ fixtureId: 'f1', market: '1x2', selection: 'home' }]), credentials: { password: 'x' } }));
  assert.equal(ledger.balance('user-1'), 5);
});

test('unknown target bookmaker: failed attempt, quota charged, flagged', async () => {
  const { svc, ledger } = service();
  const r = await svc.convert({ ...req([{ fixtureId: 'f1', market: '1x2', selection: 'home' }]), targetBookmaker: 'unknown-book' });
  assert.equal(r.status, 'failed');
  assert.equal(r.quotaCharged, 1);
  assert.ok(r.flags.includes('adapter-not-available'));
  assert.equal(ledger.balance('user-1'), 4);
});
