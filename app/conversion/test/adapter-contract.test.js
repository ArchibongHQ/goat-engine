import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  ADAPTER_CAPABILITIES,
  createAdapterRegistry,
  createLocalStubAdapter,
  validateAdapterContract,
} from '../src/adapter.js';

test('CP-31 stub declares every contract method and honest capability flags', async () => {
  const adapter = createLocalStubAdapter({
    bookmaker: 'bet9ja',
    availableMarkets: ['1x2'],
    events: [
      { fixtureId: 'f1', home: 'Arsenal', away: 'Chelsea' },
      { fixtureId: 'f2', home: 'Liverpool', away: 'Everton' },
    ],
  });
  assert.deepEqual(Object.keys(adapter.capabilities).sort(), [...ADAPTER_CAPABILITIES].sort());
  for (const name of ADAPTER_CAPABILITIES) assert.equal(typeof adapter[name], 'function', name);
  assert.equal(adapter.capabilities.convertLeg, true);
  assert.equal(adapter.capabilities.searchEvents, true);
  assert.equal(adapter.capabilities.status, true);
  // No live route exists, so code handling must say so, never invent a code.
  assert.equal(adapter.capabilities.loadCode, false);
  assert.equal(adapter.capabilities.readSlip, false);
  assert.equal(adapter.capabilities.bookCode, false);
  for (const name of ['loadCode', 'readSlip', 'bookCode']) {
    const out = await adapter[name]({ code: 'ABC123', legs: [] });
    assert.equal(out.ok, false, name);
    assert.equal(out.code, null, name);
    assert.ok(out.flags.includes('capability-not-available'), name);
  }
  const found = await adapter.searchEvents({ query: 'arsenal' });
  assert.equal(found.ok, true);
  assert.deepEqual(found.events.map((e) => e.fixtureId), ['f1']);
  const status = await adapter.status();
  assert.equal(status.ok, true);
  assert.equal(status.live, false);
  assert.equal(validateAdapterContract(adapter).ok, true);
});

test('CP-31 search with no local catalogue is unavailable, not an empty live result', async () => {
  const adapter = createLocalStubAdapter({ bookmaker: 'betking', availableMarkets: [] });
  assert.equal(adapter.capabilities.searchEvents, false);
  const out = await adapter.searchEvents({ query: 'arsenal' });
  assert.equal(out.ok, false);
  assert.deepEqual(out.events, []);
  assert.ok(out.flags.includes('capability-not-available'));
});

test('CP-31 contract check names missing methods and bad capability flags', () => {
  const bare = { bookmaker: 'x', kind: 'local-stub', authMode: 'logged-out', convertLeg: async () => ({ ok: true, flags: [] }) };
  const check = validateAdapterContract(bare);
  assert.equal(check.ok, false);
  assert.ok(check.missing.includes('loadCode'));
  assert.ok(check.missing.includes('capabilities'));
  const lying = {
    ...createLocalStubAdapter({ bookmaker: 'y', availableMarkets: [] }),
    capabilities: { loadCode: true, readSlip: false, searchEvents: false, bookCode: false, status: true, convertLeg: true, teleport: true },
  };
  const bad = validateAdapterContract(lying);
  assert.equal(bad.ok, false);
  assert.ok(bad.errors.some((e) => e.includes('teleport')));
});

test('CP-31 registry capability table: new bookmaker needs no core change, legacy adapter normalised honestly', async () => {
  const reg = createAdapterRegistry();
  reg.register(createLocalStubAdapter({ bookmaker: 'bet9ja', availableMarkets: ['1x2'] }));
  reg.register({ bookmaker: 'slowbet', kind: 'local-stub', authMode: 'logged-out',
    convertLeg: async () => ({ ok: true, flags: [] }) });
  const table = reg.capabilityTable();
  assert.deepEqual(table.map((r) => r.bookmaker), ['bet9ja', 'slowbet']);
  assert.equal(table[0].capabilities.convertLeg, true);
  assert.equal(table[0].capabilities.bookCode, false);
  assert.equal(table[1].capabilities.convertLeg, true);
  assert.equal(table[1].capabilities.loadCode, false);
  assert.equal(table[1].live, false);
  const legacy = reg.get('slowbet');
  const out = await legacy.bookCode({ legs: [] });
  assert.equal(out.ok, false);
  assert.equal(out.code, null);
  assert.throws(() => reg.register({
    ...createLocalStubAdapter({ bookmaker: 'z', availableMarkets: [] }),
    capabilities: { loadCode: 'yes', readSlip: false, searchEvents: false, bookCode: false, status: true, convertLeg: true },
  }), /capabilities\.loadCode/);
});
