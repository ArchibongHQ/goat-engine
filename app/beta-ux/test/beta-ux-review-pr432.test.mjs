import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import * as core from '../ux-core.mjs';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const css = readFileSync(new URL('../tokens.css', import.meta.url), 'utf8');
const swSource = readFileSync(new URL('../service-worker.js', import.meta.url), 'utf8');

// --- consent unticked and checkout gate ---
test('review432: no checkbox is pre-ticked in any attribute order, marketing stays optional', () => {
  for (const m of html.matchAll(/<input[^>]*type="checkbox"[^>]*>|<input[^>]*\bchecked\b[^>]*>/g)) {
    assert.ok(!/\bchecked\b/.test(m[0]), m[0]);
  }
  assert.equal(typeof core.canCheckout, 'function', 'checkout gate must exist in core, not copy only');
  const ok = { 'age-18': true, terms: true, beta: true, marketing: false };
  assert.equal(core.canCheckout({ consent: ok, country: 'NG' }), true);
  assert.equal(core.canCheckout({ consent: { ...ok, marketing: true }, country: 'NG' }), true);
  for (const id of ['age-18', 'terms', 'beta']) {
    assert.equal(core.canCheckout({ consent: { ...ok, [id]: false }, country: 'NG' }), false, id);
  }
  assert.equal(core.canCheckout({ consent: ok, country: 'GH' }), false, 'waitlist country cannot check out');
  assert.equal(core.canCheckout(), false);
  assert.equal(core.canCheckout({ consent: null, country: null }), false);
  assert.match(html, /id="pay-button"[^>]*\bdisabled\b/, 'pay starts disabled until consent and country pass');
});

// --- pending payment grants nothing ---
test('review432: only a confirmed payment grants a pass', () => {
  assert.equal(typeof core.paymentGrantsPass, 'function');
  assert.equal(core.paymentGrantsPass('confirmed'), true);
  for (const s of ['pending', 'processing', 'failed', 'refunded', 'unknown', '', null, undefined, 1, true]) {
    assert.equal(core.paymentGrantsPass(s), false, String(s));
  }
  assert.match(html, /pass turns on only after the payment provider confirms/i);
});

// --- share card leak ---
test('review432: share card strips account data embedded in pick text and never throws', () => {
  const card = core.shareCard({ pick: 'Win for person@example.com user u12345 balance 5000 ref PAY-998877' });
  const s = JSON.stringify(card);
  assert.ok(!s.includes('person@example.com'), s);
  assert.ok(!/u12345|PAY-998877|5000/.test(s), s);
  assert.equal(core.shareCard().pick, 'Shared pick');
  assert.equal(core.shareCard(null).pick, 'Shared pick');
  assert.equal(core.shareCard({ pick: { label: { email: 'a@b.c' } } }).pick, 'Shared pick');
  assert.equal(core.shareCard({ pick: 'Arsenal over 1.5 goals' }).pick, 'Arsenal over 1.5 goals');
});

// --- country normalise ---
test('review432: country normalisation is explicit and fails closed, select matches core list', () => {
  assert.equal(typeof core.normalizeCountryCode, 'function');
  assert.equal(core.normalizeCountryCode(' ng '), 'NG');
  assert.equal(core.normalizeCountryCode('Ng'), 'NG');
  for (const bad of ['NGA', 'N G', '', null, undefined, 123, ['NG'], { toString: () => 'NG' }]) {
    assert.equal(core.normalizeCountryCode(bad), null, String(bad));
    assert.equal(core.isCountryAllowed(bad), false, String(bad));
  }
  const options = [...html.matchAll(/<option value="([A-Z]{2})">/g)].map(m => m[1]);
  assert.deepEqual(options.sort(), core.COUNTRIES.map(c => c.code).sort());
});

// --- service worker: private cache and stale label, run for real ---
function loadSw({ fetchImpl }) {
  const handlers = {};
  const store = new Map();
  const cache = {
    addAll: async () => {},
    put: async (key, res) => { store.set(typeof key === 'string' ? key : key.url, res); },
    match: async (key) => store.get(typeof key === 'string' ? key : key.url),
  };
  const sandbox = {
    URL, Response, console,
    fetch: fetchImpl,
    caches: {
      open: async () => cache,
      keys: async () => [...store.keys()],
      delete: async (k) => store.delete(k),
      match: async (key) => cache.match(key),
    },
    self: {
      location: { origin: 'https://goat.example' },
      addEventListener: (name, fn) => { handlers[name] = fn; },
      skipWaiting: () => {},
      clients: { claim: async () => {} },
    },
  };
  sandbox.self.caches = sandbox.caches;
  vm.createContext(sandbox);
  vm.runInContext(swSource, sandbox);
  const dispatch = async (request) => {
    let responded;
    handlers.fetch({ request, respondWith: (p) => { responded = p; } });
    return responded === undefined ? undefined : await responded;
  };
  return { dispatch, store };
}
const req = (url, init = {}) => new Request(url, init);

test('review432: SW does not cache private or no-store last reports', async () => {
  for (const cc of ['private, max-age=60', 'no-store']) {
    const { dispatch, store } = loadSw({
      fetchImpl: async () => new Response('secret report', { status: 200, headers: { 'Cache-Control': cc } }),
    });
    const res = await dispatch(req('https://goat.example/last-report.json'));
    assert.equal(await res.text(), 'secret report');
    assert.equal(store.size, 0, cc + ' response must not enter the cache');
  }
});

test('review432: SW ignores cross-origin and non-GET last-report requests', async () => {
  let fetched = 0;
  const { dispatch, store } = loadSw({
    fetchImpl: async () => { fetched += 1; return new Response('x', { status: 200 }); },
  });
  assert.equal(await dispatch(req('https://evil.example/last-report.json')), undefined, 'cross-origin not intercepted');
  assert.equal(await dispatch(req('https://goat.example/last-report.json', { method: 'POST' })), undefined, 'POST not intercepted');
  assert.equal(fetched, 0);
  assert.equal(store.size, 0);
});

test('review432: SW offline last report is labelled stale in the response itself', async () => {
  let online = true;
  const { dispatch } = loadSw({
    fetchImpl: async () => {
      if (!online) throw new Error('offline');
      return new Response('{"date":"2026-12-15"}', { status: 200, headers: { 'Cache-Control': 'public' } });
    },
  });
  await dispatch(req('https://goat.example/last-report.json'));
  online = false;
  const res = await dispatch(req('https://goat.example/last-report.json'));
  assert.equal(res.headers.get('x-goat-stale'), '1', 'cached report must carry a stale marker the UI can show');
  assert.match(await res.text(), /2026-12-15/);
  assert.match(html, /Offline: showing your last report\. It may be stale\./);
});

test('review432: SW cache version moved past v1 so old cached reports are purged on activate', () => {
  assert.ok(!/goat-beta-ux-v1/.test(swSource), 'bump cache name when cache rules change');
  assert.match(swSource, /caches\.delete/);
});

// --- checkbox target and motion pause ---
test('review432: checkbox label is the 44px target and pausing motion never hides content', () => {
  assert.match(css, /label:has\(>input\[type="checkbox"\]\)\{[^}]*min-height:var\(--target-min\)/);
  assert.match(css, /input\[type="checkbox"\]\{[^}]*width:1\.5rem/);
  const pausedReveal = css.match(/\[data-motion="paused"\] \.reveal\{([^}]*)\}/);
  assert.ok(pausedReveal, 'paused reveal rule exists');
  assert.match(pausedReveal[1], /opacity:1/, 'paused reveal must end visible, not frozen mid-fade');
  assert.ok(!/animation-play-state:paused/.test(pausedReveal[1]), 'play-state paused can freeze opacity at 0');
  assert.match(html, /id="motion-pause"[^>]*aria-pressed="false"/);
  assert.match(html, /data-motion="playing"/, 'motion rich default stays playing');
});

// --- claims policy ---
test('review432: claims policy binds numbers to proof and support times are targets, not promises', () => {
  assert.match(core.claimsPolicy(), /date range/i);
  assert.match(core.claimsPolicy(), /minimum sample/i);
  assert.match(core.claimsPolicy(), /permission log/i);
  assert.ok(!/within 4 hours|within 24 hours/i.test(html), 'unproven response-time promises');
  assert.ok(!/\b\d+(\.\d+)?%\s*(win|hit|success)/i.test(html), 'no bare win-rate claim');
  assert.ok(!/guaranteed (win|profit|return)/i.test(html.replace(/never guaranteed wins|no guaranteed wins/gi, '')));
  assert.ok(!html.includes('\u2014'), 'no em dash');
});
