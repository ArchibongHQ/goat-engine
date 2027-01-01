// Dashboard featured first and signed bundle featured 12 tests.
// The signed payload allowlist carries featured 12 through the
// same cleaner as the served surface, deployed signed mode serves
// it to paid tiers, free trial stays empty by name, and the
// dashboard renders featured before adopted 51. Branch prep only:
// no merge, deploy or payment.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CATEGORY_DEFS, sanitizeBoardPayload, signBundle, tierReadModel,
} from '../board-product/src/index.js';
import {
  BOARD_CATEGORY_VERSION, boardForTier, loadBoard,
} from '../public-app/board-feed.mjs';
import { createDashboard } from '../public-app/dashboard.mjs';
import { createLocalDb } from '../public-app/local-services.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const DATE = '2026-12-24';
const NOW = new Date('2026-12-24T05:00:00Z');

const featuredRaw = {
  generation_id: 'g1', reload_records: [{ category: 'featured12_single_pick', code: 'ABC123', generation_id: 'g1', booking_reload_exact: true, legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1' }] }],
  slips: [
    { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
      sportybet_link: 'https://evil.example/ABC123',
      presentation_html: '<script>x</script>', combined_odds: 1.9,
      legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
        specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:1' }] },
    { key: 'double_pick', row_id: 'featured12_double_pick', section: 'featured12', slot: 4, source_key: 'double_pick', status: 'EMPTY', combined_odds: 1.8,
      shortfall_reason: 'No strict value today',
      legs: [{ fixture: 'C v D', market: 'BTTS', bookie_odds: 1.8 }] },
    { key: 'feeling_lucky_whatsapp', status: 'BOOKED',
      booking_code: 'TEST01',
      legs: [{ fixture: 'E v F', market: 'Over', bookie_odds: 2 }] },
  ],
  rejected_audit_log: [{ detail: 'must not sign' }], // rule-map: D36 effect=gate
};

function payload(extra = {}) {
  return {
    date: DATE, categoryVersion: BOARD_CATEGORY_VERSION,
    categories: CATEGORY_DEFS.map((c) => ({ category: c.category,
      name: c.name,
      status: c.category === 'steady_5' ? 'booked' : 'empty',
      code: c.category === 'steady_5' ? 'TEST02' : null,
      legs: c.category === 'steady_5' ? 5 : 0 })),
    codes: { date: DATE, codes: { steady_5: 'TEST02' },
      slips: [{ category: 'steady_5', code: 'TEST02', legs: 5,
        combined_odds: 5.1 }] },
    verdicts: { date: DATE, verdicts: [] },
    selections: [],
    ...extra,
  };
}

test('signed payload allowlist carries featured 12, hostile stripped', () => {
  for (const place of ['top', 'codes', 'verdicts']) {
    const raw = payload();
    if (place === 'top') raw.featured12 = featuredRaw;
    if (place === 'codes') raw.codes.featured12 = featuredRaw;
    if (place === 'verdicts') raw.verdicts.featured12 = featuredRaw;
    const clean = sanitizeBoardPayload(raw);
    // One canonical copy at the top level, whichever place the
    // input carried it in; nested copies never ride along.
    const featured = clean.featured12;
    assert.equal(clean.codes.featured12, undefined, place);
    assert.equal(clean.verdicts.featured12, undefined, place);
    assert.equal(featured.slips.length, 12, place);
    assert.equal(featured.slips[0].code, 'ABC123', place);
    assert.match(featured.slips[0].loadUrl,
      /sportybet\.com\/ng\/\?shareCode=ABC123/, place);
    assert.equal(featured.slips[0].legs.length, 1, place);
    const double = featured.slips.find((x) => x.key === 'double_pick');
    assert.deepEqual(double.legs, [], place);
    assert.equal(double.combinedOdds, null, place);
    // Slot 12 identity is Signed Final 4. This raw board carries
    // no Signed Final 4 row, only a hostile Feeling Lucky row,
    // so slot 12 is a named exception with no code and no link.
    // The placeholder identity does not survive as a served row.
    const slot12 = featured.slips.at(-1);
    assert.equal(slot12.key, 'signed_final_4', place);
    assert.equal(slot12.row_id, 'featured12_signed_final_4', place);
    assert.equal(slot12.section, 'featured12', place);
    assert.equal(slot12.slot, 12, place);
    assert.equal(slot12.source_key, 'signed_final_4', place);
    assert.equal(slot12.status, 'NAMED_EXCEPTION', place);
    assert.equal(slot12.code, null, place);
    assert.equal(slot12.loadUrl, null, place);
    assert.deepEqual(slot12.legs, [], place);
    const text = JSON.stringify(clean);
    assert.equal(text.includes('evil.example'), false, place);
    assert.equal(text.includes('must not sign'), false, place);
    assert.equal(text.includes('TEST01'), false, place);
  }
});

test('deployed signed bundle serves featured to paid, empty to free', () => {
  const keys = generateKeyPairSync('ed25519');
  const pub = keys.publicKey.export({ type: 'spki', format: 'pem' });
  const priv = keys.privateKey.export({ type: 'pkcs8', format: 'pem' });
  const signed = signBundle({
    privateKeyPem: priv, keyId: 'board-1', sequence: 7,
    issuedAt: '2026-12-24T04:30:00Z',
    expiresAt: '2026-12-25T00:00:00Z',
    payload: payload({ featured12: featuredRaw }),
  });
  assert.equal(signed.payload.featured12.slips[0].code, 'ABC123');
  const dir = mkdtempSync(join(tmpdir(), 'dash-featured-bundle-'));
  try {
    writeFileSync(join(dir, 'signed-bundle.json'),
      JSON.stringify(signed));
    const board = loadBoard({ dir, now: NOW,
      env: { GOAT_ENV: 'staging', BUNDLE_SIGNING_PUBLIC_KEY: pub,
        BUNDLE_SIGNING_KEY_ID: 'board-1' } });
    assert.equal(board.status, 'published');
    assert.equal(board.source, 'signed-bundle');
    assert.equal(board.featured12.slips.length, 12);
    assert.equal(board.featured12.slips[0].code, 'ABC123');
    assert.equal(board.featured12.slips[0].legs.length, 1);
    const paid = boardForTier(board, 'jjc');
    assert.equal(paid.featured12.slips[0].code, 'ABC123');
    const free = boardForTier(board, 'free-trial');
    assert.equal(free.featured12.reason, 'free_trial_summary');
    assert.ok(free.featured12.slips.every(
      (x) => x.code === null && x.legs.length === 0));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('dashboard service and card render featured before adopted 51', () => {
  const dir = mkdtempSync(join(tmpdir(), 'dash-featured-'));
  try {
    const db = createLocalDb({ path: join(dir, 'db.json') });
    db.data.users.push({ id: 'u1', email: 'local@example.invalid',
      createdAt: NOW.toISOString(), legalVersion: null, settings: {} });
    db.save();
    const board = { status: 'published', date: DATE, source: 'test',
      slips: [], fixtures: [], featured12: featuredRaw,
      counts: { fixtures: 0, selections: 0, noBets: 0,
        bookedSlips: 0 } };
    const dashboard = createDashboard({ db,
      payments: { entitlementFor: () => ({ tier: 'jjc' }) },
      now: () => NOW.getTime(),
      boardFor: (tier) => boardForTier(board, tier) });
    const view = dashboard.get('u1');
    assert.equal(view.featured12.slips.length, 12);
    assert.equal(view.featured12.slips[0].code, 'ABC123');
    assert.equal(view.reports.featured12.slips[0].code, 'ABC123');
    assert.equal(view.featured12.slips.at(-1).code, null);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  const html = readFileSync(
    join(HERE, '../public-app/index.html'), 'utf8');
  const js = readFileSync(join(HERE, '../public-app/app.js'), 'utf8');
  assert.ok(html.indexOf('id="dashFeatured"') >= 0); // rule-map: D36 effect=cap
  assert.ok(html.indexOf('id="dashFeatured"')
    < html.indexOf('id="dashSlips"'));
  assert.match(js, /featured12Cards\(d\.featured12\)/);
  assert.ok(js.indexOf("featured12Cards(d.featured12)")
    < js.indexOf("$('dashSlips').innerHTML"));
});

test('tier read model carries featured paid, empty named free', () => {
  const board = { ...payload({ featured12: featuredRaw }),
    selections: [] };
  const paid = tierReadModel(board, 'jjc',
    { now: NOW.toISOString() });
  assert.equal(paid.featured12.slips.length, 12);
  assert.equal(paid.featured12.slips[0].code, 'ABC123');
  const free = tierReadModel(board, 'free-trial',
    { now: NOW.toISOString() });
  assert.equal(free.featured12.reason, 'free_trial_summary');
  assert.ok(free.featured12.slips.every(
    (x) => x.code === null && x.legs.length === 0));
});

const featuredWithCode = (code) => ({ generation_id: 'g1', reload_records: [{ category: 'featured12_single_pick', code, generation_id: 'g1', booking_reload_exact: true, legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', specifier: '1.5', event_id: 'sr:match:1' }] }], slips: [
  { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'BOOKED', booking_code: code, booking_reload_exact: true, primary_state: 'bookable',
    combined_odds: 1.9,
    legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes',
      specifier: '1.5', bookie_odds: 1.9, event_id: 'sr:match:1' }] },
] });

test('conflicting featured copies resolve to one canonical code', () => {
  const raw = payload({ featured12: featuredWithCode('TEST03') });
  raw.codes.featured12 = featuredWithCode('TEST04');
  raw.verdicts.featured12 = featuredWithCode('TEST05');
  const clean = sanitizeBoardPayload(raw);
  assert.equal(clean.featured12.slips[0].code, 'TEST03');
  assert.equal(clean.codes.featured12, undefined);
  assert.equal(clean.verdicts.featured12, undefined);
  const paid = tierReadModel(
    { ...raw, selections: [] }, 'jjc', { now: NOW.toISOString() });
  assert.equal(paid.featured12.slips[0].code, 'TEST03');
});

test('empty featured container never shadows a booked copy', () => {
  const raw = payload({ featured12: {} });
  raw.codes.featured12 = featuredWithCode('TEST04');
  const clean = sanitizeBoardPayload(raw);
  assert.equal(clean.featured12.slips[0].code, 'TEST04');
  const raw2 = payload({ featured12: { slips: [] } });
  raw2.verdicts.featured12 = featuredWithCode('TEST05');
  assert.equal(sanitizeBoardPayload(raw2).featured12.slips[0].code,
    'TEST05');
});

test('dashboard service fences hand-made withheld and free boards', () => { // rule-map: D36 effect=gate
  const dir = mkdtempSync(join(tmpdir(), 'dash-featured-fence-')); // rule-map: D36 effect=gate
  try {
    const db = createLocalDb({ path: join(dir, 'db.json') });
    db.data.users.push({ id: 'u1', email: 'local@example.invalid',
      createdAt: NOW.toISOString(), legalVersion: null, settings: {} });
    db.save();
    const hostile = { status: 'withheld', date: DATE, slips: [],
      fixtures: [], counts: { fixtures: 0, selections: 0, noBets: 0,
        bookedSlips: 0 },
      featured12: { slips: [
        { key: 'feeling_lucky_whatsapp', status: 'BOOKED',
          booking_code: 'TEST01',
          sportybet_link: 'https://evil.example/TEST01',
          legs: [{ fixture: 'E v F', market: 'Over',
            bookie_odds: 2 }] },
        { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'BOOKED',
          booking_code: 'ABC123', booking_reload_exact: true,
          legs: [{ fixture: 'A v B', market: 'Over',
            bookie_odds: 1.9 }] },
      ] } };
    for (const tier of ['free-trial', 'jjc']) {
      const dashboard = createDashboard({ db,
        payments: { entitlementFor: () => ({ tier }) },
        now: () => NOW.getTime(), boardFor: () => hostile });
      const view = dashboard.get('u1');
      const text = JSON.stringify(view.featured12)
        + JSON.stringify(view.reports.featured12);
      assert.equal(text.includes('TEST01'), false, tier);
      assert.equal(text.includes('ABC123'), false, tier);
      assert.equal(text.includes('evil.example'), false, tier);
      assert.ok(view.featured12.slips.every(
        (x) => x.code === null && x.legs.length === 0), tier);
    }
    // Published board served to free trial is emptied by name too,
    // even when the provider hands the raw featured view through.
    const published = { ...hostile, status: 'published' };
    const freeDash = createDashboard({ db,
      payments: { entitlementFor: () => ({ tier: 'free-trial' }) },
      now: () => NOW.getTime(), boardFor: () => published });
    const freeView = freeDash.get('u1');
    assert.equal(freeView.featured12.reason, 'free_trial_summary');
    assert.ok(freeView.featured12.slips.every(
      (x) => x.code === null && x.legs.length === 0));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('dashboard unknown entitlement tier serves empty featured by name', () => {
  const dir = mkdtempSync(join(tmpdir(), 'dash-unknown-tier-'));
  try {
    const db = createLocalDb({ path: join(dir, 'db.json') });
    db.data.users.push({ id: 'u1', email: 'local@example.invalid',
      createdAt: NOW.toISOString(), legalVersion: null, settings: {} });
    db.save();
    const published = { status: 'published', date: DATE, slips: [],
      fixtures: [], counts: { fixtures: 0, selections: 0, noBets: 0,
        bookedSlips: 0 },
      featured12: { slips: [
        { key: 'single_pick', row_id: 'featured12_single_pick', section: 'featured12', slot: 1, source_key: 'single_pick', status: 'BOOKED', booking_code: 'ABC123', booking_reload_exact: true,
          sportybet_link: 'https://evil.example/ABC123',
          legs: [{ fixture: 'A v B', market: 'Over', outcome: 'Yes', bookie_odds: 1.9, event_id: 'sr:match:1' }] },
      ] } };
    // Unknown, empty and non-string tiers never throw and never
    // unlock: free summary, featured empty named unknown_tier at
    // top level and in reports, no hostile code or link.
    for (const tier of ['not-a-real-tier', 'constructor', '', 42, null]) {
      const seen = [];
      const dashboard = createDashboard({ db,
        payments: { entitlementFor: () => ({ tier }) },
        now: () => NOW.getTime(),
        boardFor: (providerTier) => { seen.push(providerTier); return published; } });
      const view = dashboard.get('u1');
      assert.equal(view.subscription.tier, 'free-trial', String(tier));
      assert.deepEqual(seen, ['free-trial'], String(tier));
      assert.equal(view.featured12.reason, 'unknown_tier', String(tier));
      assert.equal(view.reports.featured12.reason, 'unknown_tier', String(tier));
      assert.ok(view.featured12.slips.every(
        (x) => x.code === null && x.legs.length === 0), String(tier));
      const text = JSON.stringify(view.featured12)
        + JSON.stringify(view.reports.featured12);
      assert.equal(text.includes('ABC123'), false, String(tier));
      assert.equal(text.includes('evil.example'), false, String(tier));
    }
    // A recognised paid alias resolves to its canonical tier and
    // keeps paid featured access through the same fence.
    const aliasDash = createDashboard({ db,
      payments: { entitlementFor: () => ({ tier: 'Obong Owo' }) },
      now: () => NOW.getTime(), boardFor: () => published });
    const aliasView = aliasDash.get('u1');
    assert.equal(aliasView.subscription.tier, 'obong-owo');
    assert.notEqual(aliasView.featured12.reason, 'unknown_tier');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
