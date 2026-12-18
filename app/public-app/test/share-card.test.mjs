// CP-04: shareable slip image. One tap makes a clean PNG with the
// code, games and odds, fit for WhatsApp. Offline localhost proof
// only, stays BUILT. The code and odds are as supplied by the user
// and are labelled not verified here. No code is minted, no result
// or testimonial is invented, and account data cannot enter the card.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { normalizeShareCard, renderShareCardPng, SHARE_CARD_WIDTH } from '../share-card.mjs';
import { PUBLIC_ROUTES } from '../openapi.mjs';

const legs = [
  { game: 'Arsenal v Chelsea', market: 'Over/Under', selection: 'Over 2.5', odds: 1.85 },
  { game: 'Real Madrid v Girona', market: '1x2', selection: 'Home', odds: 1.5 },
];

test('card model carries code, games, odds and honest labels only', () => {
  const r = normalizeShareCard({ title: 'Weekend slip', bookmaker: 'SportyBet',
    code: 'ABC123', legs, email: 'person@example.com', balance: 5000 });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.card.code, 'ABC123');
  assert.equal(r.card.totalOdds, 2.78);
  const text = r.card.lines.join('\n');
  assert.match(text, /ABC123/);
  assert.match(text, /Arsenal v Chelsea/);
  assert.match(text, /Over 2\.5 @ 1\.85/);
  assert.match(text, /Total odds 2\.78/);
  assert.match(text, /as supplied\. Not verified here/);
  assert.match(text, /Picks can lose\. 18\+/);
  assert.ok(!text.includes('person@example.com'));
  assert.ok(!text.includes('5000'));
});

test('no code supplied is labelled, never invented', () => {
  const r = normalizeShareCard({ legs });
  assert.equal(r.ok, true);
  assert.equal(r.card.code, null);
  assert.match(r.card.lines.join('\n'), /No booking code supplied/);
});

test('account data inside leg text is stripped', () => {
  const r = normalizeShareCard({ legs: [{ game: 'Arsenal v Chelsea person@example.com token secretvalue',
    market: '1x2', selection: 'Home', odds: 1.5 }] });
  assert.equal(r.ok, true, JSON.stringify(r));
  const text = r.card.lines.join('\n');
  assert.ok(!text.includes('person@example.com'));
  assert.ok(!text.includes('secretvalue'));
});

test('bad slips are refused with a plain reason', () => {
  assert.equal(normalizeShareCard({ legs: [] }).reason, 'legs_required');
  assert.equal(normalizeShareCard({ legs: Array(21).fill(legs[0]) }).reason, 'too_many_legs');
  assert.equal(normalizeShareCard({ legs: [{ ...legs[0], odds: 1 }] }).reason, 'odds_required');
  assert.equal(normalizeShareCard({ legs: [{ ...legs[0], odds: '1.85' }] }).reason, 'odds_required');
  assert.equal(normalizeShareCard({ legs, code: 'bad code!' }).reason, 'code_invalid');
  assert.equal(normalizeShareCard({ legs, totalOdds: 9.99 }).reason, 'total_odds_mismatch');
  assert.equal(normalizeShareCard({ legs: [{ ...legs[0], userId: 'u1' }] }).reason, 'unknown_leg_fields');
  assert.equal(normalizeShareCard({ legs: [{ market: '1x2', selection: 'Home', odds: 1.5 }] }).reason, 'game_required');
});

test('render is a deterministic WhatsApp-sized PNG', () => {
  const card = normalizeShareCard({ title: 'Weekend slip', bookmaker: 'SportyBet', code: 'ABC123', legs }).card;
  const png = renderShareCardPng(card);
  assert.deepEqual([...png.subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10]);
  assert.equal(png.readUInt32BE(16), SHARE_CARD_WIDTH);
  assert.equal(SHARE_CARD_WIDTH, 1080);
  const height = png.readUInt32BE(20);
  assert.ok(height >= 600 && height <= 2400, `height ${height}`);
  assert.ok(png.length < 300000, `png bytes ${png.length}`);
  assert.ok(renderShareCardPng(card).equals(png), 'same card, same bytes');
  const other = normalizeShareCard({ bookmaker: 'SportyBet', code: 'TEST99', legs }).card;
  assert.ok(!renderShareCardPng(other).equals(png), 'code reaches the image');
});

const dir = mkdtempSync(join(tmpdir(), 'goat-share-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-17', codes: {}, slips: [] }));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-17', verdicts: [] }));
let server, base;
before(async () => {
  server = createApp({ env: {}, boardDir: dir, now: () => new Date('2026-12-17T21:30:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('one tap route returns a PNG with no account and stores nothing', async () => {
  const r = await fetch(`${base}/api/share-card`, { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ title: 'Weekend slip', bookmaker: 'SportyBet', code: 'ABC123', legs }) });
  assert.equal(r.status, 200);
  assert.equal(r.headers.get('content-type'), 'image/png');
  assert.match(r.headers.get('content-disposition') || '', /defter-share-card\.png/);
  assert.equal(r.headers.get('cache-control'), 'no-store');
  const png = Buffer.from(await r.arrayBuffer());
  assert.deepEqual([...png.subarray(0, 8)], [137, 80, 78, 71, 13, 10, 26, 10]);
  assert.equal(server.goat.db.counts().users, 0);
});

test('route refuses smuggled fields and bad slips as JSON', async () => {
  const smuggled = await fetch(`${base}/api/share-card`, { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ legs, tier: 'odogwu' }) });
  assert.equal(smuggled.status, 422);
  assert.equal((await smuggled.json()).error, 'unknown_fields');
  const bad = await fetch(`${base}/api/share-card`, { method: 'POST',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify({ legs: [] }) });
  assert.equal(bad.status, 422);
  assert.equal((await bad.json()).reason, 'legs_required');
});

test('home page has the one tap share card with honest copy', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8') + readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(html, /Make share card/);
  assert.match(html, /\/api\/share-card/);
  assert.match(html, /navigator\.share/);
  assert.match(html, /not verified here/i);
  assert.ok(PUBLIC_ROUTES.some((r) => r.method === 'POST' && r.path === '/api/share-card'));
});
