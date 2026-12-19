// Transport tests with a fake fetch. These prove the request shape
// learned from the public Betway bundles and the reply mapping.
// They prove no live route: the one live load tried on 19 Dec 2026
// answered with the load limit error (6000359), so a live exact
// reload is still owed before this route counts as proven.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createBetwayTransport, createBetKingTransport,
  BETWAY_LOAD_URL, BETWAY_SLIP_LINK_TEMPLATE,
} from '../src/betking-betway-transport.js';
import { createBetwayRoute } from '../src/betking-betway.js';

const reply = {
  isBuildABet: false,
  selections: [
    {
      sportEvent: { eventId: 12345, name: 'Arsenal v Chelsea' },
      market: { marketId: 7, displayName: '1X2' },
      outcome: { outcomeId: 99, displayName: 'Arsenal' },
      price: { priceDecimal: 2.1 },
    },
    {
      sportEvent: { eventId: 12346, name: 'Liverpool v City' },
      market: { marketId: 8, displayName: 'Total Goals' },
      outcome: { outcomeId: 100, displayName: 'Over', sbv: '2.5' },
      price: { priceDecimal: 1.85 },
    },
  ],
};

function fakeFetch(body, { ok = true, status = 200 } = {}) {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, opts });
    return { ok, status, json: async () => body };
  };
  return { fetchImpl, calls };
}

test('Betway load posts the captured request and maps exact legs', async () => {
  const { fetchImpl, calls } = fakeFetch(reply);
  const t = createBetwayTransport({ fetchImpl });
  const legs = await t.loadCode('bw79c06e6f');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, BETWAY_LOAD_URL);
  assert.equal(calls[0].opts.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].opts.body), {
    countryCode: 'NG', bookingCode: 'BW79C06E6F', cultureCode: 'en-US',
  });
  assert.equal('Authorization' in calls[0].opts.headers, false);
  assert.deepEqual(
    legs.map(({ fixtureId, market, specifier, outcome }) =>
      ({ fixtureId, market, specifier, outcome })),
    [
      { fixtureId: '12345', market: '1X2', specifier: '', outcome: 'Arsenal' },
      { fixtureId: '12346', market: 'Total Goals', specifier: '2.5', outcome: 'Over' },
    ]);
});

test('Betway load limit error stops the caller by name', async () => {
  const { fetchImpl } = fakeFetch(
    { errorCode: 6000359, errorMessage: 'BookABetLimitExceeded' },
    { ok: false, status: 400 });
  const t = createBetwayTransport({ fetchImpl });
  await assert.rejects(t.loadCode('BW79C06E6F'), /load limit reached/);
});

test('Betway load refuses bad codes, empty replies and build-a-bet slips', async () => {
  const { fetchImpl, calls } = fakeFetch(reply);
  const t = createBetwayTransport({ fetchImpl });
  await assert.rejects(t.loadCode('nope'), /invalid Betway booking code/);
  assert.equal(calls.length, 0);

  const empty = createBetwayTransport({
    fetchImpl: fakeFetch({ selections: [] }).fetchImpl,
  });
  await assert.rejects(empty.loadCode('BW79C06E6F'), /no selections/);

  const build = createBetwayTransport({
    fetchImpl: fakeFetch({ isBuildABet: true, selections: [{}] }).fetchImpl,
  });
  await assert.rejects(build.loadCode('BW79C06E6F'), /build-a-bet/);
});

test('Betway link template passes the route guard and fills the code', () => {
  const { fetchImpl } = fakeFetch(reply);
  const route = createBetwayRoute({
    transport: createBetwayTransport({ fetchImpl }),
    slipLinkTemplate: BETWAY_SLIP_LINK_TEMPLATE,
  });
  const r = route.linkFor({ code: 'BW79C06E6F' });
  assert.equal(r.status, 'link');
  assert.equal(
    r.link, 'https://www.betway.com.ng/sport/soccer/?bookingCode=BW79C06E6F');
});

test('BetKing transport refuses until a browser capture lands', () => {
  assert.throws(() => createBetKingTransport(), /not captured yet/);
});
