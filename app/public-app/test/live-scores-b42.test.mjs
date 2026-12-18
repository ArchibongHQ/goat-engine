// B42, 18 Dec 2026: live scores day one by Gemini grounded search
// (Decision 58, Promise 7). Localhost proof with fakes only: no
// network, no key, strict counts unchanged. Live proof still needs
// Peter deploy and keys.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createLiveScoreProvider } from '../live-scores-provider.mjs';
import { trackSlip } from '../live-tracking.mjs';
import { createApp } from '../server.mjs';

const T = Date.parse('2026-12-18T12:00:00Z');
const LEGS = [{ fixtureId: 'f1', home: 'Arsenal', away: 'Chelsea',
  market: '1x2', selection: 'home', email: 'a@example.com' }];
const ROW = { home: 'Arsenal', away: 'Chelsea', homeGoals: 2, awayGoals: 1,
  minute: 70, finished: false, sourceUrl: 'https://example.com/m1' };

test('no helper and no key: factory null, tracking honestly unavailable', async () => {
  assert.equal(createLiveScoreProvider({ env: {} }), null);
  assert.equal(createLiveScoreProvider({ env: { DEEPSEEK_API_KEY: 'x' } }), null,
    'DeepSeek alone never becomes the score source');
  const r = await trackSlip(LEGS, { provider: null });
  assert.equal(r.status, 'unavailable');
  assert.deepEqual(r.scores, []);
  assert.equal(r.legs[0].state, 'unknown');
  assert.equal(r.legs[0].score, null);
});

test('direct Gemini: google_search tool, team names only, sourced score ships', async () => {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url: String(url), body: JSON.parse(opts.body) });
    return { ok: true, json: async () => ({ candidates: [{
      content: { parts: [{ text: JSON.stringify([ROW]) }] },
      groundingMetadata: { groundingChunks: [
        { web: { uri: 'https://example.com/m1', title: 'Match centre' } }] },
    }] }) };
  };
  const provider = createLiveScoreProvider({
    env: { GEMINI_API_KEY: 'test-key' }, fetchImpl, now: () => T });
  const r = await trackSlip(LEGS, { provider });
  assert.equal(r.status, 'ai_search');
  assert.equal(r.licensedFeed, false);
  assert.equal(r.legs[0].state, 'live');
  assert.equal(r.legs[0].score.homeGoals, 2);
  assert.equal(r.legs[0].score.sourceUrl, 'https://example.com/m1');
  assert.equal(r.legs[0].score.observedAt, '2026-12-18T12:00:00.000Z');
  assert.deepEqual(calls[0].body.tools, [{ google_search: {} }]);
  const prompt = calls[0].body.contents[0].parts[0].text;
  assert.match(prompt, /Arsenal vs Chelsea/);
  assert.doesNotMatch(prompt, /example\.com|1x2|selection|f1/);
});

test('ungrounded reply drops every score, even a plausible one', async () => {
  const fetchImpl = async () => ({ ok: true, json: async () => ({
    candidates: [{ content: { parts: [{ text: JSON.stringify([ROW]) }] } }] }) });
  const provider = createLiveScoreProvider({
    env: { GEMINI_API_KEY: 'test-key' }, fetchImpl, now: () => T });
  assert.deepEqual(await provider(LEGS), []);
  const r = await trackSlip(LEGS, { provider });
  assert.equal(r.status, 'unavailable');
  assert.equal(r.legs[0].score, null);
});

test('helper route: grounded mode, sources required, failure unavailable', async () => {
  const seen = [];
  const ok = createLiveScoreProvider({
    env: { GEMINI_HELPER_PATH: '/helper.py' }, now: () => T,
    runHelperImpl: async (path, args) => {
      seen.push({ path, args });
      return { status: 200, model: 'm', text: JSON.stringify([ROW]),
        sources: [{ url: 'https://example.com/m1', title: 'Match centre' }] };
    } });
  const scores = await ok(LEGS);
  assert.equal(scores.length, 1);
  assert.equal(seen[0].args[0], 'grounded');
  assert.match(seen[0].args[2], /Arsenal vs Chelsea/);
  assert.doesNotMatch(seen[0].args[2], /example\.com/);

  const noSources = createLiveScoreProvider({
    env: { GEMINI_HELPER_PATH: '/helper.py' }, now: () => T,
    runHelperImpl: async () => ({ status: 200, text: JSON.stringify([ROW]), sources: [] }) });
  assert.deepEqual(await noSources(LEGS), []);

  const down = createLiveScoreProvider({
    env: { GEMINI_HELPER_PATH: '/helper.py', DEEPSEEK_API_KEY: 'x' }, now: () => T,
    runHelperImpl: async () => ({ status: 503, text: '', sources: [] }) });
  assert.deepEqual(await down(LEGS), [], 'vendor failure stays unavailable, no fallback score');
});

test('Gemini 500 with DeepSeek key: DeepSeek is never called for scores', async () => {
  const urls = [];
  const provider = createLiveScoreProvider({
    env: { GEMINI_API_KEY: 'test-key', DEEPSEEK_API_KEY: 'x' }, now: () => T,
    fetchImpl: async (url) => { urls.push(String(url)); return { ok: false, status: 500, json: async () => ({}) }; } });
  assert.deepEqual(await provider(LEGS), []);
  assert.equal(urls.length, 1);
  assert.doesNotMatch(urls[0], /deepseek/);
});

test('route: injected provider reaches POST /api/live-scores/track', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-b42-'));
  writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-18', codes: {}, slips: [] }));
  writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-18', verdicts: [] }));
  const seen = [];
  const server = createApp({ env: {}, boardDir: dir,
    liveScoreProvider: async (fixtures) => {
      seen.push(fixtures);
      return [{ ...ROW, observedAt: new Date().toISOString(), stale: false }];
    } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const reg = await (await fetch(`${base}/api/auth/register`, { method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ email: 'b42@example.com', password: 'password123',
        ageDeclared18: true, legalVersion: '2026-12-draft' }) })).json();
    const r = await (await fetch(`${base}/api/live-scores/track`, { method: 'POST',
      headers: { 'content-type': 'application/json',
        authorization: `Bearer ${reg.token}` },
      body: JSON.stringify({ legs: LEGS }) })).json();
    assert.equal(r.status, 'ai_search', JSON.stringify(r));
    assert.equal(r.legs[0].score.homeGoals, 2);
    assert.deepEqual(seen[0], [{ home: 'Arsenal', away: 'Chelsea' }],
      'provider sees team names only');
    const page = await (await fetch(`${base}/api/live-scores`)).json();
    assert.equal(page.licensedFeed, false);
    assert.deepEqual(page.scores, []);
  } finally { server.close(); }
});
