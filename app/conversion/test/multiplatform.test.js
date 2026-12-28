// Multiplatform anonymous booking adapters: failing-first tests.
// Discovery 27 Dec 2026: Betika, Helabet, Betwinner, 22bet verified
// anonymous codes. These tests use injected fake transports only.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  ONEXBET_BRANDS, buildSaveCouponPayload, createOnexbetAdapter,
  buildBetikaEncodePayload, createBetikaAdapter, PLATFORM_PROOF,
  parseGetCoupon, parseBetikaDecode,
} from '../src/multiplatform.js';

const leg = { fixtureId: 'Coventry City - Chelsea', market: '1X2', specifier: '', outcome: 'W2' };
const reloadLeg = { fixtureId: 'Coventry City - Chelsea', market: 'W2', specifier: 'type:3;param:0', outcome: 'W2' };
const resolved = { gameId: 779066182, type: 3, coef: 1.675, kind: 3, reloadLeg };

test('brand parameters match discovery guide', () => {
  assert.deepEqual(ONEXBET_BRANDS.Helabet, { base: 'https://helabet.ng', gr: 768, partner: 237 });
  assert.deepEqual(ONEXBET_BRANDS.Betwinner, { base: 'https://betwinner.ng', gr: 526, partner: 152 });
  assert.deepEqual(ONEXBET_BRANDS['22bet'], { base: 'https://22bet.ng', gr: 243, partner: 151 });
});

test('SaveCoupon payload carries Kind 3 and partner, refuses other kind', () => {
  const p = buildSaveCouponPayload(237, [resolved]);
  assert.equal(p.partner, 237);
  assert.equal(p.Events[0].Kind, 3);
  assert.equal(p.Events[0].GameId, 779066182);
  assert.throws(() => buildSaveCouponPayload(237, [{ ...resolved, kind: 1 }]), /Kind must be 3/);
  assert.throws(() => buildSaveCouponPayload(237, [{ ...resolved, kind: 0 }]), /Kind must be 3/);
});

test('onexbet create reload-verifies exact and returns code plus link', async () => {
  const calls = [];
  const transport = { async request(req) {
    calls.push(req);
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true, ErrorCode: 0 };
    return { Success: true, Value: { Events: [{ Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Coef: 1.675, Type: 3, Param: 0 }] } };
  } };
  const a = createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved });
  const r = await a.create([leg]);
  assert.equal(r.status, 'complete');
  assert.equal(r.code, 'HHZJL');
  assert.equal(r.link, 'https://helabet.ng/en?coupon-code=HHZJL');
  assert.equal(calls.length, 2);
});

test('onexbet refuses whole on unresolved leg before any request', async () => {
  let called = 0;
  const a = createOnexbetAdapter({ brand: '22bet', transport: { async request() { called++; } }, resolveLeg: async () => null });
  const r = await a.create([leg]);
  assert.equal(r.status, 'refused');
  assert.equal(r.code, null);
  assert.equal(called, 0);
});

test('onexbet refuses whole on partial reload, code withheld', async () => {
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [] } };
  } };
  const a = createOnexbetAdapter({ brand: 'Betwinner', transport, resolveLeg: async () => resolved });
  const r = await a.create([leg]);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.ok(r.flags.includes('code-withheld'));
});

test('betika payload and browser-page requirement named honestly', async () => {
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const p = buildBetikaEncodePayload([sel]);
  assert.equal(p.betslip[0].parent_match_id, '72221518');
  assert.equal(p.profile_id, null);
  const transport = { async request(req) {
    if (req.path.includes('encode')) return { code: 'KMLSec', link: 'https://betika.com/share/KMLSec' };
    return { data: [{ home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: '1' }] };
  } };
  const a = createBetikaAdapter({ transport, resolveLeg: async () => sel });
  assert.equal(a.requiresBrowserPage, true);
  const r = await a.create([leg]);
  assert.equal(r.status, 'complete');
  assert.equal(r.link, 'https://betika.com/share/KMLSec');
});

test('proof counts keep denominators separate, never blended', () => {
  assert.equal(PLATFORM_PROOF.provenGoatLive.length, 1);
  assert.deepEqual(PLATFORM_PROOF.verifiedAnonymousDiscovery, ['Betika', 'Helabet', 'Betwinner', '22bet']);
  assert.equal(PLATFORM_PROOF.observedLoggedOutTestsOnly.length, 7);
  assert.equal(PLATFORM_PROOF.localShapeOnly.length, 6);
});

test('onexbet specials reload must match type and line exactly', async () => {
  const special = { gameId: 779066182, type: 180, param: 4.5, coef: 1.9, kind: 3,
    reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: 'Shots on target over', specifier: 'type:180;param:4.5', outcome: 'Shots on target over' } };
  const mk = (ev) => ({ async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'SPEC1', Success: true };
    return { Success: true, Value: { Events: [ev] } };
  } });
  const base = { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'Shots on target over', Coef: 1.9, Type: 180, Param: 4.5 };
  const ok = createOnexbetAdapter({ brand: 'Helabet', transport: mk(base), resolveLeg: async () => special });
  assert.equal((await ok.create([leg])).status, 'complete');
  for (const ev of [{ ...base, Param: 5.5 }, { ...base, Type: 181 }, { Opp1: base.Opp1, Opp2: base.Opp2, MarketName: base.MarketName }]) {
    const a = createOnexbetAdapter({ brand: 'Helabet', transport: mk(ev), resolveLeg: async () => special });
    const r = await a.create([leg]);
    assert.equal(r.status, 'failed');
    assert.equal(r.code, null);
    assert.ok(r.flags.includes('code-withheld'));
  }
});

test('onexbet resolver identity mismatch refuses before any request', async () => {
  let called = 0;
  const bad = { ...resolved, reloadLeg: { ...reloadLeg, specifier: 'type:3;param:9' } };
  const a = createOnexbetAdapter({ brand: '22bet', transport: { async request() { called++; } }, resolveLeg: async () => bad });
  const r = await a.create([leg]);
  assert.equal(r.status, 'refused');
  assert.equal(called, 0);
});

test('onexbet hostile booking code shape withheld, error flag bounded', async () => {
  const mk = (saved) => ({ async request(req) {
    if (req.path.endsWith('SaveCoupon')) return saved;
    return { Success: true, Value: { Events: [{ Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 }] } };
  } });
  for (const code of ['A&coupon-code=OTHER#x', '../../evil?x=1', 'AB CD', '<script>ABC</script>', 'A'.repeat(65)]) {
    const a = createOnexbetAdapter({ brand: 'Helabet', transport: mk({ Value: code, Success: true }), resolveLeg: async () => resolved });
    const r = await a.create([leg]);
    assert.equal(r.status, 'failed', code);
    assert.equal(r.code, null);
    assert.equal(r.link, null);
  }
  const bad = createOnexbetAdapter({ brand: 'Helabet', transport: mk({ Success: false, ErrorCode: '<script>' + 'x'.repeat(500) }), resolveLeg: async () => resolved });
  const r = await bad.create([leg]);
  assert.equal(r.status, 'failed');
  assert.ok(r.flags.join(' ').length < 80);
  assert.ok(!r.flags.join(' ').includes('<'));
});

test('betika hostile booking code shape withheld', async () => {
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const transport = { async request(req) {
    if (req.path.includes('encode')) return { code: '../../evil?x=1' };
    return { data: [{ home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: '1' }] };
  } };
  const r = await createBetikaAdapter({ transport, resolveLeg: async () => sel }).create([leg]);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.equal(r.link, null);
});

test('resolver reload fixture must bind to requested leg before any request', async () => {
  let called = 0;
  const transport = { async request() { called++; } };
  const wrong = { ...resolved, reloadLeg: { ...reloadLeg, fixtureId: 'Arsenal - Liverpool' } };
  const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => wrong }).create([leg]);
  assert.equal(r1.status, 'refused');
  const selWrong = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Arsenal - Liverpool', market: '1', specifier: '', outcome: 'Chelsea' } };
  const r2 = await createBetikaAdapter({ transport, resolveLeg: async () => selWrong }).create([leg]);
  assert.equal(r2.status, 'refused');
  assert.equal(called, 0);
});

test('SaveCoupon payload refuses hostile numerics by name', () => {
  for (const bad of [
    { ...resolved, coef: Infinity }, { ...resolved, coef: NaN },
    { ...resolved, type: 0 }, { ...resolved, type: -5 }, { ...resolved, type: 1.5 },
    { ...resolved, param: '4.5' }, { ...resolved, param: Infinity }, { ...resolved, param: NaN },
  ]) {
    assert.throws(() => buildSaveCouponPayload(237, [bad]));
  }
  const ok = buildSaveCouponPayload(237, [{ ...resolved, type: 180, param: 4.5 }]);
  assert.equal(ok.Events[0].Param, 4.5);
});

test('duplicate reload leg is not exact in either adapter', async () => {
  const ev = { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 };
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [ev, ev] } };
  } };
  const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r1.status, 'failed');
  assert.equal(r1.code, null);
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const row = { home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: '1' };
  const bt = { async request(req) {
    if (req.path.includes('encode')) return { code: 'KMLSec' };
    return { data: [row, row] };
  } };
  const r2 = await createBetikaAdapter({ transport: bt, resolveLeg: async () => sel }).create([leg]);
  assert.equal(r2.status, 'failed');
  assert.equal(r2.code, null);
});

test('malformed reloadLeg refuses whole before any request in either adapter', async () => {
  for (const badReload of [
    { fixtureId: 'Coventry City - Chelsea' },
    { fixtureId: 'Coventry City - Chelsea', specifier: 'type:3;param:0' },
    { fixtureId: 'Coventry City - Chelsea', market: 'W2', specifier: 'type:3;param:0' },
    null,
  ]) {
    let called = 0;
    const transport = { async request() { called++; } };
    const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => ({ ...resolved, reloadLeg: badReload }) }).create([leg]);
    assert.equal(r1.status, 'refused', JSON.stringify(badReload));
    assert.equal(r1.code, null);
    const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: badReload };
    const r2 = await createBetikaAdapter({ transport, resolveLeg: async () => sel }).create([leg]);
    assert.equal(r2.status, 'refused', JSON.stringify(badReload));
    assert.equal(r2.code, null);
    assert.equal(called, 0);
  }
  // Duplicate identity across two legs, both adapters, zero requests.
  let called = 0;
  const transport = { async request() { called++; } };
  const same = { fixtureId: 'Coventry City - Chelsea', market: 'W2', specifier: 'type:3;param:0', outcome: 'W2' };
  const legSameFixture = { fixtureId: 'Coventry City - Chelsea', market: '1X2', specifier: '', outcome: 'W1' };
  const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => ({ ...resolved, reloadLeg: same }) }).create([leg, legSameFixture]);
  assert.equal(r1.status, 'refused');
  assert.ok(r1.flags.includes('leg-reload-identity-invalid'));
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: same };
  const r2 = await createBetikaAdapter({ transport, resolveLeg: async () => sel }).create([leg, legSameFixture]);
  assert.equal(r2.status, 'refused');
  assert.ok(r2.flags.includes('leg-reload-identity-invalid'));
  assert.equal(called, 0);
});

test('null reload rows fail withheld, never throw, in either adapter', async () => {
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [null] } };
  } };
  const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r1.status, 'failed');
  assert.equal(r1.code, null);
  assert.ok(r1.flags.includes('code-withheld'));
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const bt = { async request(req) {
    if (req.path.includes('encode')) return { code: 'KMLSec' };
    return { data: [null] };
  } };
  const r2 = await createBetikaAdapter({ transport: bt, resolveLeg: async () => sel }).create([leg]);
  assert.equal(r2.status, 'failed');
  assert.equal(r2.code, null);
  assert.ok(r2.flags.includes('code-withheld'));
});

test('SaveCoupon and GetCoupon Success must be exactly true', async () => {
  const ev = { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 };
  for (const success of ['false', 'true', 1, 'yes']) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: success };
      return { Success: true, Value: { Events: [ev] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', String(success));
    assert.equal(r.code, null);
    assert.equal(r.link, null);
  }
  // GetCoupon Success truthy string must not verify a reload either.
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: 'false', Value: { Events: [ev] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
});

test('brand allowlist refuses inherited keys and non-string brands', () => {
  const transport = { async request() {} };
  for (const brand of ['__proto__', 'constructor', 'toString', 'hasOwnProperty', 'Betway', Symbol('x'), { toString: () => 'Helabet' }, 42, null]) {
    assert.throws(
      () => createOnexbetAdapter({ brand, transport, resolveLeg: async () => resolved }),
      /unknown 1xBet-family brand/, String(typeof brand));
  }
  for (const brand of ['Helabet', 'Betwinner', '22bet']) {
    assert.equal(createOnexbetAdapter({ brand, transport, resolveLeg: async () => resolved }).bookmaker, brand);
  }
});

test('transport credential guard names token, apiKey, cookie and authorization', () => {
  for (const key of ['token', 'apiKey', 'cookie', 'authorization', 'credentials', 'password', 'session', 'stake']) {
    const transport = { async request() {}, [key]: 'x' };
    assert.throws(() => createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }), /must never carry/, key);
    assert.throws(() => createBetikaAdapter({ transport, resolveLeg: async () => null }), /must never carry/, key);
  }
});

test('hostile reload field types fail withheld, never throw after mint, onexbet', async () => {
  const throwing = { toString() { throw new Error('boom'); } };
  const getterRow = { Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 };
  Object.defineProperty(getterRow, 'Opp1', { get() { throw new Error('boom'); } });
  const rows = [
    { Opp1: Symbol('x'), Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    { Opp1: 'Coventry City', Opp2: throwing, MarketName: 'W2', Type: 3, Param: 0 },
    { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: Symbol('x'), Type: 3, Param: 0 },
    { Opp1: { toString: () => 'Coventry City' }, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    getterRow,
  ];
  for (const row of rows) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [row] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed');
    assert.equal(r.code, null);
    assert.ok(r.flags.includes('code-withheld'));
  }
  assert.deepEqual(parseGetCoupon({ Success: true, Value: { Events: [rows[0]] } }),
    [{ fixtureId: '', market: '', specifier: 'identity-missing', outcome: '' }]);
});

test('hostile reload field types fail withheld, never throw after mint, betika', async () => {
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const throwing = { toString() { throw new Error('boom'); } };
  const getterRow = { home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea' };
  Object.defineProperty(getterRow, 'valid', { get() { throw new Error('boom'); } });
  const rows = [
    { home_team: Symbol('x'), away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: '1' },
    { home_team: 'Coventry City', away_team: throwing, sub_type_id: '1', odd_key: 'Chelsea', valid: '1' },
    { home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: Symbol('x'), valid: '1' },
    { home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: { toString: () => '1' } },
    getterRow,
  ];
  for (const row of rows) {
    const transport = { async request(req) {
      if (req.path.includes('encode')) return { code: 'KMLSec' };
      return { data: [row] };
    } };
    const r = await createBetikaAdapter({ transport, resolveLeg: async () => sel }).create([leg]);
    assert.equal(r.status, 'failed');
    assert.equal(r.code, null);
    assert.ok(r.flags.includes('code-withheld'));
  }
  assert.deepEqual(parseBetikaDecode({ data: [rows[0]] }), []);
});

test('check leg echo is bounded and sanitised, no raw platform text', async () => {
  const evil = 'X'.repeat(50000) + '\nhttps://evil.example/steal';
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: evil, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.ok(JSON.stringify(r).length < 2000, JSON.stringify(r).length);
  assert.ok(!JSON.stringify(r).includes('evil.example'));
});

test('betika identity fields are bounded plain string or number only', () => {
  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1' };
  for (const bad of [
    { ...sel, oddKey: 'x'.repeat(100000) },
    { ...sel, oddKey: { toString: () => 'Chelsea' } },
    { ...sel, oddKey: Symbol('x') },
    { ...sel, outcomeId: { toString: () => '3' } },
    { ...sel, parentMatchId: 'x'.repeat(1000) },
    { ...sel, specialBetValue: { toString: () => '1.5' } },
    { ...sel, subTypeId: true },
  ]) {
    assert.throws(() => buildBetikaEncodePayload([bad]), /betika .* (required|bounded)/);
  }
  const ok = buildBetikaEncodePayload([{ ...sel, outcomeId: 3, parentMatchId: 72221518, subTypeId: 1 }]);
  assert.equal(ok.betslip[0].outcome_id, '3');
  assert.equal(ok.betslip[0].parent_match_id, '72221518');
});

test('check leg echo strips short hostile URL and format text, honest names unchanged', async () => {
  const hostiles = [
    'Evil\u202ehttps://evil.example.com/steal\u200b',
    't.me/evilchannel',
    '//evil.example.com/x',
    'user@evil.example.com',
    'bit.ly/abc123',
    'www.evil.example.com',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('t.me'), text);
    assert.ok(!text.includes('bit.ly'), text);
    assert.ok(!/[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]/.test(text), text);
  }
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'St. Johnstone', Opp2: '1,000 Rovers', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'St. Johnstone - 1,000 Rovers');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('array element getters fail withheld, never throw after mint, both adapters', async () => {
  const events = [{ Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 }];
  Object.defineProperty(events, '1', { get() { throw new Error('boom'); } });
  events.length = 2;
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: events } };
  } };
  const r1 = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r1.status, 'failed');
  assert.equal(r1.code, null);
  assert.ok(r1.flags.includes('code-withheld'));

  const sel = { oddKey: 'Chelsea', outcomeId: '3', specialBetValue: '', parentMatchId: '72221518', subTypeId: '1', reloadLeg: { fixtureId: 'Coventry City - Chelsea', market: '1', specifier: '', outcome: 'Chelsea' } };
  const data = [{ home_team: 'Coventry City', away_team: 'Chelsea', sub_type_id: '1', odd_key: 'Chelsea', valid: '1' }];
  Object.defineProperty(data, '1', { get() { throw new Error('boom'); } });
  data.length = 2;
  const bt = { async request(req) {
    if (req.path.includes('encode')) return { code: 'KMLSec' };
    return { data };
  } };
  const r2 = await createBetikaAdapter({ transport: bt, resolveLeg: async () => sel }).create([leg]);
  assert.equal(r2.status, 'failed');
  assert.equal(r2.code, null);
  assert.ok(r2.flags.includes('code-withheld'));
});

test('check echo volume is capped by count, counts still exact', async () => {
  const events = [{ Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 }];
  for (let i = 0; i < 5000; i++) {
    events.push({ Opp1: `Team ${i}`, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 });
  }
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: events } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.equal(r.check.reloaded, 5001);
  assert.equal(r.check.exact, 1);
  assert.equal(r.check.complete, false);
  assert.ok(r.check.extra.length <= 10, r.check.extra.length);
  assert.equal(r.check.extraCount, 5000);
  assert.ok(JSON.stringify(r).length < 5000, JSON.stringify(r).length);
});

test('check leg echo strips single label and IP host URL shapes, honest text unchanged', async () => {
  const hostiles = [
    'https://localhost/evil',
    'https://evil/steal',
    'market://details?id=evil',
    'http://127.0.0.1/evil',
    'http://[::1]/evil',
    '//127.0.0.1/evil',
    'www.127.0.0.1',
    '127.0.0.1/evil',
    '8.8.8.8',
    '[::1]/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('localhost'), text);
    assert.ok(!text.includes('127.0.0.1'), text);
    assert.ok(!text.includes('8.8.8.8'), text);
    assert.ok(!text.includes('::1'), text);
    assert.ok(!text.includes('market:'), text);
    assert.ok(!text.includes('www.'), text);
  }
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'St. Johnstone', Opp2: 'U.S. Soccer', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'St. Johnstone - U.S. Soccer');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
  assert.equal(r.check.extra[0].specifier, 'type:3;param:0');
  const timed = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Kickoff 15:00', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    ] } };
  } };
  const rt = await createOnexbetAdapter({ brand: 'Helabet', transport: timed, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(rt.check.extra[0].fixtureId, 'Kickoff 15:00 - Chelsea');
});

test('check leg echo strips scheme and host forms without double slash, honest text unchanged', async () => {
  const hostiles = [
    'http:localhost/evil',
    'https:/localhost/evil',
    'https:\\\\localhost\\evil',
    'user@localhost/evil',
    '[fe80::1%25eth0]/evil',
    '127.1/evil',
    'evil.a/evil',
    'user@[::1]/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('localhost'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('127.1'), text);
    assert.ok(!text.includes('user@'), text);
    assert.ok(!text.includes('::1'), text);
    assert.ok(!text.includes('http'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'A.B. Copenhagen', Opp2: 'Version 1.2.3', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'A.B. Copenhagen - Version 1.2.3');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
  assert.equal(r.check.extra[0].specifier, 'type:3;param:0');
  const timed = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Kickoff 15:00 Ratio 1:2 Param:0', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    ] } };
  } };
  const rt = await createOnexbetAdapter({ brand: 'Helabet', transport: timed, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(rt.check.extra[0].fixtureId, 'Kickoff 15:00 Ratio 1:2 Param:0 - Chelsea');
});

test('check leg echo strips backslash protocol-relative and numeric IP forms, honest text unchanged', async () => {
  const hostiles = [
    '\\\\localhost\\evil',
    '0x7f.1/evil',
    '2130706433/evil',
    '0x7f000001/evil',
    'user@2130706433/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('localhost'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('2130706433'), text);
    assert.ok(!text.includes('user@'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'Ratio 1:2', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Version 1.2.3 - Ratio 1:2');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
  assert.equal(r.check.extra[0].specifier, 'type:3;param:0');
});

test('check leg echo strips numeric hosts with a trailing dot, honest text unchanged', async () => {
  const hostiles = ['2130706433./evil','0x7f.1./evil','127.1./evil','127.0.0.1./evil','evil.a./evil','user@127.1./evil'];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('2130706433'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('user@'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'Attendance 12345', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Version 1.2.3 - Attendance 12345');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips backslash suffix and double trailing dot hosts, honest text unchanged', async () => {
  const hostiles = [
    '127.1\\evil', '127.1.\\evil', 'evil.a\\evil', 'evil.a.\\evil',
    '2130706433../evil', '127.1../evil', '0x7f.1../evil', '127.0.0.1../evil',
    'evil.a../evil', 'user@127.1\\evil', 'user@2130706433../evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('2130706433'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('user@'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'A.B. Copenhagen', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Version 1.2.3 - A.B. Copenhagen');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips fullwidth and residue host forms, honest text unchanged', async () => {
  const hostiles = [
    'ｅｖｉｌ.com/evil', '１２７.０.０.１/evil', '２１３０７０６４３３/evil',
    'ｅｖｉｌ.ａ/evil', 'ｅｖｉｌ．ｃｏｍ/evil',
    'evil.com\\evil', 'evil.com../evil', 'evil.com..\\evil',
    '[::1]\\evil', '[::1]../evil', 'user@evil\\evil', 'user@evil../evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('ｅｖｉｌ'), text);
    assert.ok(!text.includes('１２７'), text);
    assert.ok(!text.includes('２１３０７０６４３３'), text);
    assert.ok(!text.includes('user@'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'St. Johnstone', Opp2: 'U.S. Soccer', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'St. Johnstone - U.S. Soccer');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips dotted userinfo, bracketed and separator host forms, honest text unchanged', async () => {
  const hostiles = [
    'user.name@evil\\evil', 'user.name@evil/evil', 'user.name@evil../evil',
    'user.name@evil.a\\evil', 'a.b@[::1]\\evil', 'user.name@127.1\\evil',
    'user.name@evil.com\\evil',
    '[::ffff:127.0.0.1]/evil', '[::ffff:127.0.0.1]\\evil', '[v7.a]/evil',
    'evil.com-\\evil', 'evil.com_\\evil', 'evil.com~\\evil', '[::1]-\\evil',
    'user@evil-\\evil', 'user@evil_host\\evil', 'evil_host.com\\evil',
    'evil.com-../evil', '[::1]_/evil', 'user@evil~/evil',
    'evil.com⁄evil', 'evil.com∕evil', 'evil.com⧸evil',
    'evil.com∖evil', 'evil.com⧵evil',
    'evil。com/evil', 'evil｡com/evil', 'evil､com/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('host'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'St. Johnstone', Opp2: 'A.B. Copenhagen', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'St. Johnstone - A.B. Copenhagen');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips dot and slash lookalike, invisible, accented and C1 forms, honest text unchanged', async () => {
  const hostiles = [
    'evil\u2024com/evil', 'evil\u00b7com/evil', 'evil\u2027com/evil',
    'evil\u30fbcom/evil', 'evil\ufe52com/evil',
    'evil\u034f.com/evil', 'evil\u0301.com/evil', 'evil\u180e.com/evil',
    'evil\u115f.com/evil',
    'ev\u00edl.com/evil', 'evil.c\u00f6m/evil',
    '127.1\u29f6evil', '2130706433\u29f7evil', 'evil.a\u2571evil',
    '0x7f.1\u29f6evil',
    'evil.com+\\evil', 'evil.com=\\evil', 'evil.com;\\evil', 'evil.com,\\evil',
    'evil.com!\\evil', 'evil.com$\\evil', 'evil.com&\\evil', "evil.com'\\evil",
    'evil.com(\\evil', 'evil.com)\\evil', 'evil.com*\\evil', 'evil.com<\\evil',
    'evil.com>\\evil', 'evil.com|\\evil', 'evil.com^\\evil', 'evil.com`\\evil',
    'evil.com{\\evil', 'evil.com}\\evil', 'evil.com"\\evil',
    'evil.com\u2010\\evil', 'evil.com\u2011\\evil', 'evil.com\u2012\\evil',
    'evil.com\u2013\\evil', 'evil.com\u2014\\evil', 'evil.com\u2015\\evil',
    'evil.com\u2212\\evil', 'evil.com\u223c\\evil', 'evil.com\u2017\\evil',
    'evil.com\u2571evil', 'evil.com\u2572evil', 'evil.com\u29f6evil',
    'evil.com\u29f7evil', 'evil.com\u27cbevil', 'evil.com\u27cdevil',
    'evil\u0589com/evil', 'evil\u1362com/evil', 'evil\u1803com/evil',
    'evil\u104acom/evil', 'evil\u0701com/evil', 'evil\u16ebcom/evil',
    'evil..com\\evil', 'evil...com/evil', 'user.name@evil..com\\evil',
    'evil.com..\\evil', '[::1]..\\evil',
    'ev\u00efl.com/evil', '\u0435vil.com/evil', 'evil.c\u00f6m/evil',
    '[::ffff:127.0.0.1.5]/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('2130706433'), text);
  }
  const c1 = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Home\u009b31mred', Opp2: 'Away\u0085Town', MarketName: 'W2', Type: 3, Param: 0 },
    ] } };
  } };
  const rc = await createOnexbetAdapter({ brand: 'Helabet', transport: c1, resolveLeg: async () => resolved }).create([leg]);
  assert.ok(!/[\u0080-\u009f]/.test(JSON.stringify(rc.check.extra)), JSON.stringify(rc.check.extra));
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Atl\u00e9tico Madrid', Opp2: 'St. Johnstone', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Atl\u00e9tico Madrid - St. Johnstone');
  const honest2 = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '1. FC K\u00f6ln', Opp2: 'U.S. Soccer', MarketName: 'Over 1.5, Under 2.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r2 = await createOnexbetAdapter({ brand: 'Helabet', transport: honest2, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r2.check.extra[0].fixtureId, '1. FC K\u00f6ln - U.S. Soccer');
  assert.equal(r2.check.extra[0].market, 'Over 1.5, Under 2.5');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo input is bounded before the URL pattern, dotted repeat stays fast', async () => {
  const huge = 'a.'.repeat(5000);
  const hugeLeg = { fixtureId: huge, market: '1X2', specifier: '', outcome: 'W2' };
  const hugeResolved = { ...resolved, reloadLeg: { fixtureId: huge, market: 'W2', specifier: 'type:3;param:0', outcome: 'W2' } };
  const transport = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
    ] } };
  } };
  const started = Date.now();
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => hugeResolved }).create([hugeLeg]);
  const elapsed = Date.now() - started;
  assert.equal(r.status, 'failed');
  assert.equal(r.code, null);
  assert.ok(r.check.dropped[0].fixtureId.length <= 120, r.check.dropped[0].fixtureId);
  assert.ok(elapsed < 1000, `echo shaping took ${elapsed}ms`);
});

test('check leg echo strips remaining dot slash lookalike, unicode digit, braille and bracket tail forms, honest text unchanged', async () => {
  const hostiles = [
    'evil\u2e31com/evil', 'evil\u2022com/evil', 'evil\u0387com/evil',
    '127.1\u29f9evil', 'evil.com\u29f9evil',
    'evil\u0661.com/evil', 'evil.c\u0661m/evil',
    'evil\u2800.com/evil',
    '[::ffff:127.0.0.1234]/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('1234'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'A.B. Copenhagen', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Version 1.2.3 - A.B. Copenhagen');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips punctuation separator host forms without a suffix character, honest text unchanged', async () => {
  const hostiles = [
    'evil.com+evil', 'evil.com;evil', '127.1+evil',
    'evil.a+evil', '[::1]+evil', '127.0.0.1+evil', 'user@evil+evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('user'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'St. Johnstone', Opp2: 'U.S. Soccer', MarketName: 'Over 1.5, Under 2.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'St. Johnstone - U.S. Soccer');
  assert.equal(r.check.extra[0].market, 'Over 1.5, Under 2.5');
  const odds = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Home +1.5', Opp2: 'Chelsea', MarketName: 'Odds 1.5+2.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r2 = await createOnexbetAdapter({ brand: 'Helabet', transport: odds, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r2.check.extra[0].fixtureId, 'Home +1.5 - Chelsea');
  assert.equal(r2.check.extra[0].market, 'Odds 1.5+2.5');
});

test('check leg echo strips script dot, final label charset and symbol suffix forms, honest text unchanged', async () => {
  const hostiles = [
    'evil\u02d9com/evil', 'evil\u0700com/evil', 'evil\u1361com/evil',
    'evil\u1808com/evil', 'evil\u1809com/evil', 'evil\u16edcom/evil',
    'evil\u2800com/evil', 'evil\ufffc.com/evil',
    'evil.c0m/evil', 'evil.com1/evil', 'evil.123/evil',
    'evil.c-m/evil', 'evil.c_m/evil', 'evil%2ecom/evil',
    "ev'il.com/evil", 'ev+il.com/evil',
    '127.1\u00f7evil', '127.1|evil', '123456|evil',
    'evil.a|evil', '0x7f000001|evil', 'evil.com|evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('123456'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'U.S. Soccer', MarketName: 'Ratio 1:2', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'Version 1.2.3 - U.S. Soccer');
  assert.equal(r.check.extra[0].market, 'Ratio 1:2');
  const clock = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Kickoff 15:00', Opp2: 'Chelsea', MarketName: 'Over 1.5, Under 2.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r2 = await createOnexbetAdapter({ brand: 'Helabet', transport: clock, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r2.check.extra[0].fixtureId, 'Kickoff 15:00 - Chelsea');
  assert.equal(r2.check.extra[0].market, 'Over 1.5, Under 2.5');
});

test('check leg echo strips percent separator, unicode digit numeric and hostile initial separator forms, honest text unchanged', async () => {
  const hostiles = [
    'evil.com%2fevil', 'evil.com%5cevil', 'evil.com%3a8080/evil',
    'evil.com%3fevil', 'evil.com%23evil',
    '127.1%2fevil', '123456%2fevil', 'evil.a%2fevil',
    'evil.123%2fevil', '127.1%5cevil',
    'evil%252ecom/evil', 'evil.com%252fevil', 'evil.com%25252fevil',
    '\u0661\u0662\u0663\u0664\u0665\u0666/evil',
    '\u0661\u0662\u0667.\u0661/evil',
    '\u0661\u0662\u0667.\u0660.\u0660.\u0661/evil',
    '[::ffff:127.0.0.\u0661\u0662\u0663\u0664]/evil',
    '123\u0664\u0665\u0666/evil',
    'a.b.c+evil', 'a.b.c/evil', 'user%40evil.com/evil',
    'user:secret%40evil.com/evil', 'user:secret%2540evil.com/evil',
    '[fe80::1%25eth0/evil]', '[fe80::1%eth0/evil]', '[fe80::1/evil]',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('\u0661'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('fe80'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'U.S.A.', Opp2: 'J.R.R. Tolkien', MarketName: 'A.B.C', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, 'U.S.A. - J.R.R. Tolkien');
  assert.equal(r.check.extra[0].market, 'A.B.C');
  const percent = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'Version 1.2.3', MarketName: 'Win 100%', Type: 3, Param: 0 },
    ] } };
  } };
  const r2 = await createOnexbetAdapter({ brand: 'Helabet', transport: percent, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r2.check.extra[0].fixtureId, '50% off [W2] - Version 1.2.3');
  assert.equal(r2.check.extra[0].market, 'Win 100%');
  const digits = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version \u0661.\u0662.\u0663', Opp2: 'Chelsea', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r3 = await createOnexbetAdapter({ brand: 'Helabet', transport: digits, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r3.check.extra[0].fixtureId, 'Version \u0661.\u0662.\u0663 - Chelsea');
  assert.equal(r3.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips encoded host, repeated at sign, bracket suffix and unicode hex forms, honest text unchanged', async () => {
  const hostiles = [
    'evil.a%2bevil', '123456%7cevil', 'evil.a%252bevil',
    'evil.a%3bevil', 'evil.a%7cevil', 'evil.a%3devil', 'evil.a%26evil',
    '[fe80::1#evil]', '[fe80::1?evil]', '[fe80::1+evil]', '[fe80::1:evil]',
    '0x\u0661\u0662\u0663\u0664\u0665\u0666/evil',
    '0xabcde\u0661/evil',
    '[fe80::\u0661]/evil',
    '[::ffff:\u0661.2.3.4]/evil',
    'user:secret@@evil.com/evil',
    'user:secret%40%40evil.com/evil',
    'user:secret@%65vil.com/evil',
    '%31%32%33%34%35%36/evil',
    '%31%32%37.1/evil',
    '%65vil.com/evil', 'evil%7ehost.com/evil', 'evil%25host.com/evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('\u0661'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'Version 1.2.3', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - Version 1.2.3');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips remaining percent encoded separator punctuation forms, honest percent unchanged', async () => {
  const hostiles = [
    'evil.a%21evil', 'evil.a%22evil', 'evil.a%24evil', 'evil.a%27evil',
    'evil.a%28evil', 'evil.a%29evil', 'evil.a%2aevil', 'evil.a%2cevil',
    'evil.a%3cevil', 'evil.a%3eevil', 'evil.a%5bevil', 'evil.a%5devil',
    'evil.a%5eevil', 'evil.a%60evil', 'evil.a%7bevil', 'evil.a%7devil',
    'evil.a%2521evil', 'evil.a%252521evil',
    '123456%21evil', 'evil.123%21evil', '127.1%21evil',
    '%5bfe80::1%5d/evil',
    'evil.a%20evil', 'evil.a%09evil', 'evil.a%00evil',
    'evil.a%0aevil', 'evil.a%0devil', 'evil.a%7fevil',
    '123456%20evil', '123456%09evil', '123456%00evil',
    '123456%0aevil', '123456%0devil', '123456%7fevil',
    'evil.a%2520evil', 'evil.123%20evil', '127.1%20evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: '50%20off', MarketName: 'Win 100%', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - 50%20off');
  assert.equal(r.check.extra[0].market, 'Win 100%');
});

test('check leg echo strips percent encoded whitespace and control separator forms complete, honest percent unchanged', async () => {
  const hostiles = [
    'evil.a%0bevil', 'evil.a%0cevil', 'evil.a%01evil', 'evil.a%08evil',
    'evil.a%0eevil', 'evil.a%1bevil', 'evil.a%1fevil', 'evil.a%02evil',
    'evil.a%03evil', 'evil.a%04evil', 'evil.a%05evil', 'evil.a%06evil',
    'evil.a%07evil', 'evil.a%0fevil', 'evil.a%10evil', 'evil.a%11evil',
    'evil.a%12evil', 'evil.a%13evil', 'evil.a%14evil', 'evil.a%15evil',
    'evil.a%16evil', 'evil.a%17evil', 'evil.a%18evil', 'evil.a%19evil',
    'evil.a%1aevil', 'evil.a%1cevil', 'evil.a%1devil', 'evil.a%1eevil',
    'evil.a%250bevil', 'evil.a%25250bevil',
    'evil.a.%20evil', 'evil.123.%20evil', '123456.%20evil',
    '0x7f000001.%20evil', 'evil.a.%09evil',
    'evil%2ea%20evil', 'evil%252ea%20evil',
    'evil.a%20/evil', 'evil.a%20?evil', 'evil.a%20!evil',
    'evil.a%20:evil', 'evil.a%20#evil', 'evil.a%20\\evil',
    'evil.a%201evil', 'evil.a%20_evil', 'evil.a%20-evil',
    '123456%201evil', '123456%20_evil', '123456%20-evil',
    'evil.123%201evil', '127.1%201evil', '[fe80::1]%201evil',
    'evil.a%25201evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('127'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'Version 1.2.3', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - Version 1.2.3');
  assert.equal(r.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips encoded whitespace fold host tail separator run and end forms, honest percent unchanged', async () => {
  const hostiles = [
    'user:secret@evil.%20evil', 'user@evil.%20evil', 'user@a.%20evil',
    'user@127.%20evil', 'user@12345.%20evil', 'user@evil..%20evil',
    'user@evil%2e%20evil', 'user:secret@evil%252e%20evil',
    'evil.a+%20evil', "evil.a'%20evil", 'evil.a~%20evil',
    'evil.123+%20evil', '123456+%20evil', '0x7f000001+%20evil',
    'evil.a!%20evil', 'evil.a!!%20evil', 'evil.a:%20evil',
    'evil.a@%20evil', 'evil.a.%21%20evil', 'evil.a..!%20evil',
    'evil.a%21%20evil', 'evil.a%2b%20evil', 'evil.a%27%20evil',
    'evil.a%7e%20evil', 'evil.a%2521%20evil',
    'evil.a%20', 'evil.a%0b', 'evil.a%20steal', 'evil.a%20 steal',
    'evil.a%20\u00a0steal', 'evil.a%20\u2003steal',
    'evil.a%20\tsteal', 'evil.a%20\u0001steal',
    '123456%20', '[fe80::1]%20', 'user:secret@evil.a%20',
    'evil.a!%20', 'user@evil.%20',
  ];
  for (const ch of '!"#$&\'()*+,-./:;<=>?@[\\]^_`{|}~') {
    hostiles.push(`evil.a${ch}%20evil`);
  }
  for (const code of ['21','22','23','24','26','27','28','29','2a','2b','2c','2d','2e','2f','3a','3b','3c','3d','3e','3f','40','5b','5c','5d','5e','5f','60','7b','7c','7d','7e']) {
    hostiles.push(`evil.a%${code}%20evil`);
  }
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'St. John%20Smith', MarketName: 'Win 100%', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - St. John%20Smith');
  assert.equal(r.check.extra[0].market, 'Win 100%');
  const dotted = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'J.R.R. Tolkien', MarketName: 'Over 1.5', Type: 3, Param: 0 },
    ] } };
  } };
  const r2 = await createOnexbetAdapter({ brand: 'Helabet', transport: dotted, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r2.check.extra[0].fixtureId, 'Version 1.2.3 - J.R.R. Tolkien');
  assert.equal(r2.check.extra[0].market, 'Over 1.5');
});

test('check leg echo strips credential separator format and digit segment encoded forms, honest unchanged', async () => {
  const hostiles = [
    // Credential single label trailing dot, separator run starting with a label character, plain and encoded.
    "user@evil.'%20evil", 'user@evil.+%20evil', 'user@evil.~%20evil',
    'user@evil.%%20evil', 'user@evil.-%20evil', 'user@evil._%20evil',
    "user@evil.'/evil", 'user@evil.+/evil', 'user@evil.~/evil',
    'user@evil.-/evil', 'user@evil._/evil', 'user@evil.%/evil',
    "user:secret@evil.'%20evil", "user@evil..'%20evil",
    // Invisible format character before or inside the encoded code, per host class.
    'evil.a\u200b%20evil', 'evil.a\u200c%20evil', 'evil.a\u200d%20evil',
    'evil.a\u00ad%20evil', 'evil.a\u2060%20evil', 'evil.a\ufeff%20evil',
    'evil.a\ue000%20evil', 'evil.a\u{e0041}%20evil',
    'evil.a!\u200b%20evil', 'evil.a\u200b!%20evil',
    'user:secret@evil.a\u200b%20evil', 'user:secret@evil.a\u200b%20',
    'user@evil\u200b.%20evil', 'user@evil.\u200b%20evil',
    'evil.a%2\u200b0evil', 'evil.a%\u200b20evil',
    '123456\u200b%20evil', '0x7f000001\u200b%20evil',
    'evil.123\u200b%20evil', '[fe80::1]\u200b%20evil',
    // Separator run digit led segment before the encoded code, per host class.
    'evil.a!1%20evil', 'evil.a+1%20evil', 'evil.a!123%20evil',
    'evil.a%21%31%20evil', 'evil.a!_1%20evil', 'evil.a!-1%20evil',
    'evil.a!1a%20evil', 'user@evil.a!1%20evil',
    '123456!1%20evil', 'evil.123!1%20evil', '0x7f000001!1%20evil',
    'evil.a!1%20', 'evil.a!1%20 steal', 'user@evil!1%20evil',
    "user@evil.'1%20evil", 'evil.a!1\u200b%20evil',
  ];
  for (const ch of "' +~%_-") {
    if (ch !== ' ') hostiles.push(`user@evil.${ch}%20evil`);
  }
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'St. John\u200b%20Smith', MarketName: 'Win 100%', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'J.R.R. Tolkien', MarketName: 'Over 1.5', Type: 3, Param: 0 },
      { Opp1: 'Home +1.5', Opp2: '1.5+2.5', MarketName: 'St.%20Johnstone', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - St. John%20Smith');
  assert.equal(r.check.extra[0].market, 'Win 100%');
  assert.equal(r.check.extra[1].fixtureId, 'Version 1.2.3 - J.R.R. Tolkien');
  assert.equal(r.check.extra[1].market, 'Over 1.5');
  assert.equal(r.check.extra[2].fixtureId, 'Home +1.5 - 1.5+2.5');
  assert.equal(r.check.extra[2].market, 'St.%20Johnstone');
});

test('check leg echo strips repeated digit segment and digit tail encoded forms, honest unchanged', async () => {
  const hostiles = [
    // Second separator and digit segment before the encoded code, per separator.
    'evil.a!1!2%20evil', 'evil.a!1a!2%20evil', 'evil.a!1~2%20evil',
    'evil.a!1+2%20evil', 'evil.a!1:2%20evil', 'evil.a!1;2%20evil',
    'evil.a!1=2%20evil', 'evil.a!1&2%20evil', 'evil.a!1,2%20evil',
    'evil.a!1!2!3%20evil', 'evil.a!12!34a!5%20evil',
    'evil.a%21%31%21%32%20evil', 'evil.a!1!2%2520evil',
    'evil.a!1!2%0bevil', 'evil.a!1!2%20', 'evil.a!1!2%20 steal',
    // Dot led and mark led repeated groups.
    'evil.a!1.5%20evil', 'evil.a!1%2e5%20evil', 'evil.a!1.2.3%20evil',
    'evil.a!\u03011%20evil', 'evil.a!1!\u03012%20evil',
    'evil.a!\u03011!\u03012%20evil',
    // Digit led segment carrying a label character or further separator run inside or after it.
    "evil.a!1'%20evil", 'evil.a!1+%20evil', 'evil.a!1~%20evil',
    'evil.a!1.%20evil', 'evil.a!1!%20evil', 'evil.a!12!%20evil',
    'evil.a!1a!%20evil', 'evil.a!1,%20evil', 'evil.a!1:%20evil',
    'evil.a!1%%20evil', "evil.a!1'a%20evil", 'evil.a!1!a%20evil',
    "evil.a!1'%20", 'evil.a!1+%20 steal',
    // Repeated and tail forms per host class.
    '123456!1!2%20evil', '123456!1!%20evil',
    'evil.123!1!2%20evil', 'evil.123!1!%20evil',
    '0x7f000001!1!2%20evil', '0x7f000001!1!%20evil',
    'user:secret@evil.a!1!2%20evil', 'user@evil.a!1!%20evil',
    '[fe80::1]!1!2%20evil',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'St. Johnstone', MarketName: 'Win 100%', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'J.R.R. Tolkien', MarketName: 'Over 1.5', Type: 3, Param: 0 },
      { Opp1: 'Home +1.5', Opp2: '1.5+2.5', MarketName: 'St.%20Johnstone', Type: 3, Param: 0 },
      { Opp1: 'Ratio 1:2', Opp2: '15:00', MarketName: '50%20off', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - St. Johnstone');
  assert.equal(r.check.extra[0].market, 'Win 100%');
  assert.equal(r.check.extra[1].fixtureId, 'Version 1.2.3 - J.R.R. Tolkien');
  assert.equal(r.check.extra[1].market, 'Over 1.5');
  assert.equal(r.check.extra[2].fixtureId, 'Home +1.5 - 1.5+2.5');
  assert.equal(r.check.extra[2].market, 'St.%20Johnstone');
  assert.equal(r.check.extra[3].fixtureId, 'Ratio 1:2 - 15:00');
  assert.equal(r.check.extra[3].market, '50%20off');
});

test('check leg echo strips number class digit segment encoded forms, honest unchanged', async () => {
  const hostiles = [
    // Number-other character in the tail and leading the segment, suffix-required host.
    'evil.a!1\u0bf0%20evil', 'evil.a!\u0bf0%20evil', 'evil.a!\u0bf01%20evil',
    'evil.a!1\u0bf0!2%20evil', 'evil.a!1!\u0bf0%20evil',
    // Number-letter character in the tail and leading the segment.
    'evil.a!1\u3021%20evil', 'evil.a!\u3021%20evil', 'evil.a!\u30211%20evil',
    // Number class forms per host class.
    'user:secret@evil.a!1\u0bf0%20evil', 'user@evil.a!\u0bf0%20evil',
    '123456!1\u0bf0%20evil', '123456!\u3021%20evil',
    'evil.123!1\u0bf0%20evil', 'evil.123!\u3021%20evil',
    '0x7f000001!1\u0bf0%20evil', '0x7f000001!\u3021%20evil',
    '[fe80::1]!1\u0bf0%20evil', '[fe80::1]!\u3021%20evil',
    // Encoded code variants and suffix shapes.
    'evil.a!1\u3220%20evil', 'evil.a!\u3220%20evil',
    'evil.a!1\u0bf0%0bevil', 'evil.a!\u3021%2520evil',
    'evil.a!1\u0bf0%20', 'evil.a!\u3021%20 steal',
  ];
  for (const hostile of hostiles) {
    const transport = { async request(req) {
      if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
      return { Success: true, Value: { Events: [
        { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
        { Opp1: hostile, Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      ] } };
    } };
    const r = await createOnexbetAdapter({ brand: 'Helabet', transport, resolveLeg: async () => resolved }).create([leg]);
    assert.equal(r.status, 'failed', hostile);
    assert.equal(r.code, null);
    const text = JSON.stringify(r.check.extra);
    assert.ok(!text.includes('evil'), text);
    assert.ok(!text.includes('secret'), text);
    assert.ok(!text.includes('user'), text);
    assert.ok(!text.includes('fe80'), text);
    assert.ok(!text.includes('123456'), text);
    assert.ok(!text.includes('0x7f'), text);
    assert.ok(!text.includes('%'), text);
  }
  const honest = { async request(req) {
    if (req.path.endsWith('SaveCoupon')) return { Value: 'HHZJL', Success: true };
    return { Success: true, Value: { Events: [
      { Opp1: 'Coventry City', Opp2: 'Chelsea', MarketName: 'W2', Type: 3, Param: 0 },
      { Opp1: '50% off [W2]', Opp2: 'St. Johnstone', MarketName: 'Win 100%', Type: 3, Param: 0 },
      { Opp1: 'Version 1.2.3', Opp2: 'J.R.R. Tolkien', MarketName: 'Over 1.5', Type: 3, Param: 0 },
      { Opp1: 'Home +1.5', Opp2: '1.5+2.5', MarketName: 'St.%20Johnstone', Type: 3, Param: 0 },
      { Opp1: 'Ratio 1:2', Opp2: '15:00', MarketName: '50%20off', Type: 3, Param: 0 },
    ] } };
  } };
  const r = await createOnexbetAdapter({ brand: 'Helabet', transport: honest, resolveLeg: async () => resolved }).create([leg]);
  assert.equal(r.check.extra[0].fixtureId, '50% off [W2] - St. Johnstone');
  assert.equal(r.check.extra[0].market, 'Win 100%');
  assert.equal(r.check.extra[1].fixtureId, 'Version 1.2.3 - J.R.R. Tolkien');
  assert.equal(r.check.extra[1].market, 'Over 1.5');
  assert.equal(r.check.extra[2].fixtureId, 'Home +1.5 - 1.5+2.5');
  assert.equal(r.check.extra[2].market, 'St.%20Johnstone');
  assert.equal(r.check.extra[3].fixtureId, 'Ratio 1:2 - 15:00');
  assert.equal(r.check.extra[3].market, '50%20off');
});
