// B24 dashboard gaps, 18 Dec 2026 WAT. Settings fields for default
// bookmaker, country and language save and prefill. Code Hub entries
// survive a public app restart through the shared local store, carry
// a copy button, and reach the admin moderation queue as real entries
// with report and decision history. A reject hides the code in public.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp as createAdmin } from '../server.mjs';
import { createApp as createPublic } from '../../public-app/server.mjs';

const PASSWORD = 'local-admin-placeholder';
const dir = mkdtempSync(join(tmpdir(), 'dashboard-gaps-'));
const dbPath = join(dir, 'local-db.json');
const listen = async (s) => {
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${s.address().port}`;
};
let pub, adm, pubBase, admBase, userToken;
before(async () => {
  pub = createPublic({ env: {}, dbPath });
  pubBase = await listen(pub);
  adm = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: dbPath } });
  admBase = await listen(adm);
});
after(() => { pub.close(); adm.close(); });

const call = (base) => async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base() + path, {
    method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
const pubCall = call(() => pubBase);
const admCall = call(() => admBase);

test('settings fields exist, save, and prefill from the dashboard', async () => {
  // Test-change-reason: the CSP split (B26) moved page script from
  // index.html to app.js, so read both. Same assertions.
  const html = readFileSync(new URL('../../public-app/index.html', import.meta.url), 'utf8')
    + readFileSync(new URL('../../public-app/app.js', import.meta.url), 'utf8');
  for (const id of ['dashBookmaker', 'dashCountry', 'dashLanguage'])
    assert.ok(html.includes(`id="${id}"`), id);
  assert.match(html, /defaultBookmaker:bookmaker\|\|null/); assert.match(html, /const bookmaker=\$\('dashBookmaker'\)\.value/);
  assert.match(html, /country:country\|\|null/); assert.match(html, /const country=\$\('dashCountry'\)\.value/);
  assert.match(html, /language:\$\('dashLanguage'\)\.value/);
  assert.match(html, /\$\('dashBookmaker'\)\.value=d\.settings\.defaultBookmaker/);
  assert.match(html, /\$\('dashCountry'\)\.value=d\.settings\.country/);
  assert.match(html, /\$\('dashLanguage'\)\.value=d\.settings\.language/);
  assert.match(html, /\$\('chBookmaker'\)\.value=d\.settings\.defaultBookmaker/);

  const reg = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'gaps@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  userToken = reg.body.token;
  const saved = await pubCall('/api/dashboard/settings', { method: 'POST', token: userToken,
    body: { displayName: 'Gap Tester', notifications: true, dailySpendLimitNaira: null,
      defaultBookmaker: 'Bet9ja', country: 'NG', language: 'pidgin' } });
  assert.equal(saved.status, 200, JSON.stringify(saved.body));
  const dash = await pubCall('/api/dashboard', { token: userToken });
  assert.equal(dash.body.settings.defaultBookmaker, 'Bet9ja');
  assert.equal(dash.body.settings.country, 'NG');
  assert.equal(dash.body.settings.language, 'pidgin');
});

test('code hub survives restart, has copy button, moderates for real', async () => {
  // Test-change-reason: the CSP split (B26) moved page script from
  // index.html to app.js, so read both. Same assertions.
  const html = readFileSync(new URL('../../public-app/index.html', import.meta.url), 'utf8')
    + readFileSync(new URL('../../public-app/app.js', import.meta.url), 'utf8');
  assert.match(html, /data-copy="\$\{esc\(e\.code\)\}">Copy code/);

  const ok = await pubCall('/api/code-hub', { method: 'POST', token: userToken,
    body: { bookmaker: 'Bet9ja', category: '3-odds', code: 'GAP123', legs: 3, totalOdds: 3.1 } });
  assert.equal(ok.status, 201, JSON.stringify(ok.body));
  const entryId = ok.body.entry.id;
  const rep = await pubCall('/api/code-hub/report', { method: 'POST', token: userToken,
    body: { id: entryId, reason: 'spam' } });
  assert.equal(rep.status, 200, JSON.stringify(rep.body));

  // Restart the public app on the same store: the entry must remain.
  await new Promise((r) => pub.close(r));
  pub = createPublic({ env: {}, dbPath });
  pubBase = await listen(pub);
  let list = await pubCall('/api/code-hub');
  const listed = list.body.entries.find((e) => e.id === entryId);
  assert.ok(listed, 'entry survived restart');
  assert.equal(listed.code, 'GAP123');
  assert.equal(listed.submitterId, undefined, 'public list hides submitter');
  assert.equal(listed.reports, undefined, 'public list hides reports');

  // Admin sees the real entry with detail and report history.
  const login = await admCall('/api/auth/login', { method: 'POST',
    body: { username: 'operator', password: PASSWORD } });
  const operator = login.body.token;
  const queue = await admCall('/api/code-hub', { token: operator });
  assert.equal(queue.body.joined, true);
  const item = queue.body.queue.find((q) => q.id === entryId);
  assert.ok(item, 'real entry in admin queue');
  assert.equal(item.placeholder, undefined);
  assert.equal(item.status, 'pending');
  assert.equal(item.detail.code, 'GAP123');
  assert.equal(item.detail.bookmaker, 'Bet9ja');
  assert.equal(item.detail.category, '3-odds');
  assert.equal(item.detail.reports.length, 1);
  assert.equal(item.detail.reports[0].reason, 'spam');
  assert.deepEqual(item.detail.moderationHistory, []);

  const rejected = await admCall(`/api/code-hub/moderation/${entryId}`, {
    method: 'POST', token: operator,
    body: { decision: 'reject', reason: 'reported spam code, checked by hand' } });
  assert.equal(rejected.status, 200, JSON.stringify(rejected.body));
  assert.equal(rejected.body.item.detail.moderationHistory.length, 1);
  assert.equal(rejected.body.item.detail.moderationHistory[0].decision, 'reject');
  assert.equal(rejected.body.item.detail.moderationHistory[0].reason,
    'reported spam code, checked by hand');

  const again = await admCall(`/api/code-hub/moderation/${entryId}`, {
    method: 'POST', token: operator,
    body: { decision: 'approve', reason: 'second decision must fail' } });
  assert.equal(again.status, 409);

  // The decision reaches the public list without a restart.
  list = await pubCall('/api/code-hub');
  assert.equal(list.body.entries.find((e) => e.id === entryId), undefined,
    'rejected code hidden in public');
});
