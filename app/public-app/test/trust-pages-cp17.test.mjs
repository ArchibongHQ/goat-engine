// CP-17, 18 Dec 2026: responsible play and trust pages reachable
// in two taps, draft legal text labelled draft, no invented help
// line. Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';
import { trustIndex, TRUST_PAGES } from '../trust-pages.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const get = async (path) => {
  const r = await fetch(base + path);
  return { status: r.status, type: r.headers.get('content-type'), text: await r.text() };
};

test('trust index lists every CP-17 page with the 18+ gate', async () => {
  const r = await get('/api/trust');
  assert.equal(r.status, 200);
  const body = JSON.parse(r.text);
  assert.equal(body.ageGate, '18+ only');
  assert.equal(body.legalStatus, 'draft, lawyer later');
  assert.deepEqual(body.pages.map((p) => p.path),
    ['/responsible-play', '/terms', '/privacy', '/refunds', '/cancel']);
  assert.equal(body.helpLine, null);
  assert.match(body.helpLineNote, /none is verified/i);
  assert.deepEqual(trustIndex().pages.length, TRUST_PAGES.length);
});

test('every trust page serves public HTML, draft labelled, 18+ shown', async () => {
  for (const path of ['/trust', '/responsible-play', '/terms', '/privacy', '/refunds']) {
    const r = await get(path);
    assert.equal(r.status, 200, path);
    assert.match(r.type, /text\/html/);
    assert.match(r.text, /18\+ only/);
    assert.match(r.text, /Draft text/);
    assert.match(r.text, /lawyer reviews/i);
    assert.doesNotMatch(r.text, /guaranteed winnings|safe bet/i);
  }
});

test('responsible play names warning signs and self-exclusion, invents no number', async () => {
  const r = await get('/responsible-play');
  assert.match(r.text, /Chasing losses/);
  assert.match(r.text, /self-exclude/i);
  assert.match(r.text, /cannot be lifted early/);
  assert.match(r.text, /No help line number is published yet/);
  assert.doesNotMatch(r.text, /\b0\d{10}\b|\b0800\b/);
});

test('terms, privacy and refunds carry the decided rules', async () => {
  const terms = await get('/terms');
  assert.match(terms.text, /not a bookmaker/);
  assert.match(terms.text, /No auto-renew unless you agree/);
  const privacy = await get('/privacy');
  assert.match(privacy.text, /kept for 2 years/);
  assert.match(privacy.text, /No card details touch our servers/);
  const refunds = await get('/refunds');
  assert.match(refunds.text, /no refunds/i);
  assert.match(refunds.text, /Betting losses\. These are never refunded/);
  assert.match(refunds.text, /href="\/cancel"/);
});

test('two taps: home nav links trust, trust page links every page', async () => {
  const home = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(home, /href="\/trust"/);
  assert.match(home, /href="\/responsible-play"/);
  const trust = await get('/trust');
  for (const p of TRUST_PAGES) assert.match(trust.text, new RegExp(`href="${p.path}"`));
});

test('trust pages refuse writes and need no account', async () => {
  const r = await fetch(base + '/terms', { method: 'POST', body: '{}',
    headers: { 'content-type': 'application/json' } });
  assert.notEqual(r.status, 200);
  await r.text();
});
