// Ops partials proof, 17 Dec 2026: Q117 UI link, Q51 settings
// conversation export/delete, Q82 alert dispatcher drill, Q49 local
// screenshot fixtures, Q101 release notes prep.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { createApp } from '../public-app/server.mjs';
import { createAlertDispatcher } from '../qqueue/infra-obs/src/alerts.mjs';
import { runScreenshotFixtures, FIXTURES } from '../chat-agent/src/screenshot-fixtures.mjs';
import { releaseNotes } from '../../scripts/release-notes.mjs';

async function withServer(fn) {
  const server = createApp({ now: () => new Date('2026-12-17T12:00:00Z') });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base, server); } finally { server.close(); }
}
const post = (base, path, body, token) => fetch(base + path, {
  method: 'POST',
  headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
  body: JSON.stringify(body || {}),
});

test('Q117 explainer page serves and slip UI links long odds to it', async () => {
  await withServer(async (base) => {
    const page = await fetch(base + '/explainer/accumulator-variance');
    assert.equal(page.status, 200);
    assert.match(await page.text(), /Why long accumulators rarely land/);
    // Test-change-reason: the CSP split (B26) moved page script from
    // index.html to /app.js, so read both served surfaces. Same
    // assertions, plus the page must load the script that holds them.
    const html = await (await fetch(base + '/')).text()
      + await (await fetch(base + '/app.js')).text();
    assert.match(html, /<script src="\/app\.js" defer><\/script>/);
    assert.match(html, /explainerLink/);
    assert.match(html, /\/explainer\/accumulator-variance/);
    assert.match(html, /combinedOdds>=10\|\|s\.lottery|lottery\|\|.*combinedOdds/);
  });
});

test('Q51 settings surface exports and deletes stored conversations honestly', async () => {
  await withServer(async (base, server) => {
    const reg = await post(base, '/api/auth/register',
      { email: 'q51@example.com', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
    assert.equal(reg.status, 201);
    const { token, user } = await reg.json();
    const db = server.goat.db;
    db.data.chatJobs = db.data.chatJobs || [];
    db.data.chatJobs.push({ id: 'job-q51', userId: user.id, channel: 'web', message: 'hello', status: 'answered', reply: 'hi', enqueuedAt: Date.now() });
    db.data.chatJobs.push({ id: 'job-other', userId: 'someone-else', channel: 'web', message: 'keep', status: 'answered', reply: 'keep', enqueuedAt: Date.now() });
    const auth = { authorization: `Bearer ${token}` };
    const exp = await (await fetch(base + '/api/dashboard/conversations/export', { headers: auth })).json();
    assert.equal(exp.conversations.length, 1);
    assert.match(exp.disclosure, /AI/);
    const del = await (await fetch(base + '/api/dashboard/conversations', { method: 'DELETE', headers: auth })).json();
    assert.deepEqual({ deleted: del.deleted, count: del.count }, { deleted: true, count: 1 });
    const again = await (await fetch(base + '/api/dashboard/conversations', { method: 'DELETE', headers: auth })).json();
    assert.deepEqual({ deleted: again.deleted, count: again.count }, { deleted: false, count: 0 });
    assert.equal(db.data.chatJobs.length, 1, 'other user conversation untouched');
    assert.equal((await fetch(base + '/api/dashboard/conversations', { method: 'DELETE' })).status, 401);
    const html = await (await fetch(base + '/')).text();
    assert.match(html, /Delete my conversations/);
    assert.match(html, /Export my conversations/);
  });
});

test('Q82 dispatcher routes by severity to local sink, pages nobody, acks tracked', async () => {
  const dir = mkdtempSync(join(process.cwd(), '.alerts-test-'));
  const sink = join(dir, 'alerts.jsonl');
  const sent = [];
  const d = createAlertDispatcher({ sinkPath: sink, channels: {}, fetchImpl: async (...a) => { sent.push(a); return { ok: true }; } });
  const sev1 = await d.dispatch({ severity: 'sev-1', title: 'board missing', runbook: 'docs/RUNBOOKS.md#board-missing' });
  assert.equal(sev1.delivered, false, 'no channel wired means no page sent');
  assert.equal(sev1.recorded, true);
  assert.deepEqual(sev1.wouldRouteTo, ['phone', 'telegram']);
  const sev3 = await d.dispatch({ severity: 'sev-3', title: 'digest', runbook: 'docs/RUNBOOKS.md' });
  assert.deepEqual(sev3.wouldRouteTo, ['daily-digest']);
  assert.equal(sent.length, 0, 'drill sends nothing external');
  const rows = readFileSync(sink, 'utf8').trim().split('\n').map((l) => JSON.parse(l));
  assert.equal(rows.length, 2);
  const ack = d.ack(sev1.id, 'operator');
  assert.equal(ack.acked, true);
  assert.equal(d.ack('missing-id', 'operator').acked, false);
  await assert.rejects(() => d.dispatch({ severity: 'sev-9', title: 'x', runbook: 'r' }), /severity/);
  await assert.rejects(() => d.dispatch({ severity: 'sev-2', title: 'x' }), /runbook/);
  rmSync(dir, { recursive: true, force: true });
});

test('Q49 local fixtures run the vision contract end to end, image never kept', async () => {
  assert.ok(FIXTURES.length >= 3);
  const results = await runScreenshotFixtures();
  for (const r of results) {
    assert.equal(r.imageDeleted, true, r.name);
    assert.ok(r.imageHash, r.name);
    assert.equal(JSON.stringify(r).includes('imageBytes'), false);
  }
  const clean = results.find((r) => r.name === 'clean-slip');
  assert.equal(clean.ok, true);
  assert.ok(clean.confirmCard.legs.length >= 2);
  const blurry = results.find((r) => r.name === 'blurry-leg');
  assert.equal(blurry.ok, true);
  assert.ok(blurry.confirmCard.legs.some((l) => l.needsReview));
  const junk = results.find((r) => r.name === 'not-a-slip');
  assert.equal(junk.ok, false);
});

test('Q101 release notes group conventional commits, ignore merges', () => {
  const notes = releaseNotes({ version: 'v0.1.0', date: '2026-12-17', commits: [
    'feat(chat): grounded answers', 'fix(ops): alert sink', 'docs: readme',
    'Merge pull request #562 from x', 'chore: tidy', 'random subject',
  ] });
  assert.match(notes, /## v0\.1\.0 - 2026-12-17/);
  assert.match(notes, /### Features\n- grounded answers \(chat\)/);
  assert.match(notes, /### Fixes\n- alert sink \(ops\)/);
  assert.equal(notes.includes('Merge pull request'), false);
  assert.match(notes, /### Other\n- random subject/);
});
