// CP-27, 18 Dec 2026: bookmaker finder and help guides. Facts
// are as supplied with a source and a checked date, never fetched
// or invented. Unknown facts stay unknown and never pass a filter.
// Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { bookmakerFinder } from '../product.mjs';
import { policyFor } from '../rate-limit.mjs';

const PROFILES = [
  { bookmaker: 'SportyBet', ussd: '*347#', minStakeNaira: 100,
    app: true, licence: 'Example licence A',
    source: 'https://example.com/sportybet-facts',
    checkedAt: '2026-12-18' },
  { bookmaker: 'Bet9ja', ussd: false, minStakeNaira: 50,
    app: true, licence: 'Example licence B',
    source: 'https://example.com/bet9ja-facts',
    checkedAt: '2026-12-18' },
  { bookmaker: 'BetKing', ussd: true, minStakeNaira: 500,
    app: false, licence: 'Example licence A',
    source: 'https://example.com/betking-facts',
    checkedAt: '2026-12-18' },
];

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const post = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('finder: filters by USSD, stake, app and licence together', () => {
  const r = bookmakerFinder({ profiles: PROFILES, filters: {
    ussd: true, maxMinStakeNaira: 100, app: true,
    licence: 'example licence a' } });
  assert.equal(r.ok, true);
  assert.deepEqual(r.matched.map((b) => b.name), ['SportyBet']);
  assert.equal(r.matched[0].ussd, '*347#');
  assert.equal(r.matched[0].source,
    'https://example.com/sportybet-facts');
  assert.equal(r.matched[0].checkedAt, '2026-12-18');
  const bet9ja = r.excluded.find((b) => b.name === 'Bet9ja');
  assert.ok(bet9ja.reasons.includes('ussd_mismatch'));
  assert.ok(bet9ja.reasons.includes('licence_mismatch'));
  const betking = r.excluded.find((b) => b.name === 'BetKing');
  assert.ok(betking.reasons.includes('min_stake_above_filter'));
  assert.ok(betking.reasons.includes('app_mismatch'));
  // A listed bookmaker with no supplied profile is named, with
  // unknown reasons, never dropped in silence.
  const betway = r.excluded.find((b) => b.name === 'Betway');
  assert.ok(betway.reasons.includes('ussd_unknown'));
  assert.ok(betway.reasons.includes('min_stake_unknown'));
  assert.equal(r.counts.listed, 8);
  assert.equal(r.counts.matched, 1);
  assert.equal(r.counts.excluded, 7);
  assert.match(r.label, /as supplied/i);
  assert.match(r.label, /not verified/i);
});

test('finder: no filter lists every bookmaker, unknown stays unknown', () => {
  const r = bookmakerFinder({});
  assert.equal(r.ok, true);
  assert.equal(r.matched.length, 8);
  assert.equal(r.excluded.length, 0);
  for (const b of r.matched) {
    assert.equal(b.ussd, null);
    assert.equal(b.minStakeNaira, null);
    assert.equal(b.app, null);
    assert.equal(b.licence, null);
    assert.equal(b.factStatus, 'not_verified_here');
  }
  assert.match(r.lines.join('\n'), /not verified here/i);
});

test('finder: withdrawal and customer care guides ship with the result', () => {
  const r = bookmakerFinder({ profiles: PROFILES });
  assert.ok(r.guides.withdrawal.length >= 4);
  assert.ok(r.guides.customerCare.length >= 4);
  const text = [...r.guides.withdrawal,
    ...r.guides.customerCare].join('\n');
  assert.match(text, /official/i);
  assert.match(text, /reference/i);
  assert.match(text, /never share.*password|never share.*one-time/i);
  // No contact is invented: the guides carry no phone or email.
  assert.doesNotMatch(text, /[\w.]+@[\w.]+/);
  assert.doesNotMatch(text, /\b0\d{10}\b/);
});

test('finder: a claimed fact without source and date refuses whole', () => {
  const noSource = structuredClone(PROFILES);
  delete noSource[0].source;
  assert.equal(bookmakerFinder({ profiles: noSource }).reason,
    'source_required');
  const noDate = structuredClone(PROFILES);
  delete noDate[0].checkedAt;
  assert.equal(bookmakerFinder({ profiles: noDate }).reason,
    'checked_at_required');
  const badSource = structuredClone(PROFILES);
  badSource[0].source = 'http://example.com/facts';
  assert.equal(bookmakerFinder({ profiles: badSource }).reason,
    'source_must_be_https');
  const future = structuredClone(PROFILES);
  future[0].checkedAt = '2999-01-01';
  assert.equal(bookmakerFinder({ profiles: future }).reason,
    'checked_at_invalid');
});

test('finder: bad inputs refuse whole, nothing drops in silence', () => {
  assert.equal(bookmakerFinder({ extra: 1 }).reason, 'unknown_fields');
  assert.equal(bookmakerFinder({ filters: { colour: 'blue' } }).reason,
    'unknown_filter_fields');
  const unknown = structuredClone(PROFILES);
  unknown[0].bookmaker = 'NoSuchBook';
  assert.equal(bookmakerFinder({ profiles: unknown }).reason,
    'unknown_bookmaker');
  const dup = structuredClone(PROFILES);
  dup[1].bookmaker = 'SportyBet';
  assert.equal(bookmakerFinder({ profiles: dup }).reason,
    'duplicate_bookmaker');
  const badStake = structuredClone(PROFILES);
  badStake[0].minStakeNaira = 0;
  assert.equal(bookmakerFinder({ profiles: badStake }).reason,
    'min_stake_invalid');
  const badUssd = structuredClone(PROFILES);
  badUssd[0].ussd = 'call us';
  assert.equal(bookmakerFinder({ profiles: badUssd }).reason,
    'ussd_invalid');
  assert.equal(bookmakerFinder({
    filters: { maxMinStakeNaira: -5 } }).reason, 'filter_invalid');
  assert.equal(bookmakerFinder({
    profiles: [{ bookmaker: 'SportyBet', nickname: 'x' }] }).reason,
    'unknown_profile_fields');
});

test('finder: routes serve data and page, POST in the guest bucket', async () => {
  const r = await post('/api/bookmakers/finder', {
    profiles: PROFILES, filters: { app: true } });
  assert.equal(r.status, 200);
  assert.deepEqual(r.body.matched.map((b) => b.name),
    ['SportyBet', 'Bet9ja']);
  const bad = await post('/api/bookmakers/finder', { extra: 1 });
  assert.equal(bad.status, 422);
  assert.equal(policyFor('POST', '/api/bookmakers/finder').name,
    'guest');
  const data = await (await fetch(base + '/api/bookmakers/finder')).json();
  assert.equal(data.ok, true);
  assert.equal(data.matched.length, 8);
  const page = await (await fetch(base + '/bookmakers/finder')).text();
  assert.match(page, /Bookmaker finder/);
  assert.match(page, /not verified here/i);
  assert.match(page, /Withdrawal/);
  assert.match(page, /Customer care/);
});
