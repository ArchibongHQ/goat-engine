// Admin announcements persist (slice EF, 19 Dec 2026): publish and
// expire write the shared store file before audit, so subscribers see
// the change on the next request and a restart loses nothing. Rules
// from DT-ANNOUNCEMENTS-2026-12-19. Localhost proof only, BUILT.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(path) {
  // Test-change-reason: main now gates non-owner publishing behind
  // external_sharing and requires announcements:view on reads, so this
  // fixture enables external sharing as the other admin test fixtures
  // do and its read probes use operator, which holds announcements:view.
  const server = createApp({
    seed: { restrictions: { external_sharing: true } },
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_ANNOUNCEMENTS_PATH: path } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (p, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + p, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = async (role) => {
    const r = await call('/api/auth/login',
      { method: 'POST', body: { username: role, password: PASSWORD } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r.body.token;
  };
  const steppedAdmin = async () => {
    const t = await login('admin');
    const r = await call('/api/auth/step-up',
      { method: 'POST', token: t, body: { password: PASSWORD } });
    assert.equal(r.status, 200);
    return t;
  };
  return { server, call, login, steppedAdmin, close: () => server.close() };
}

const tmpPath = () => join(mkdtempSync(join(tmpdir(), 'goat-ann-admin-')),
  'announcements.json');
const publish = (app, token, over = {}) => app.call('/api/announcements', {
  method: 'POST', token,
  body: { title: 'Service note', text: 'Operator words.',
    reason: 'announcement publish', ...over },
});

test('publish survives an admin restart and carries no seededLocal label', async () => {
  const path = tmpPath();
  const app = await start(path);
  let id;
  try {
    const admin = await app.steppedAdmin();
    const made = await publish(app, admin);
    assert.equal(made.status, 201, JSON.stringify(made.body));
    id = made.body.announcement.id;
    assert.match(id, /^ann-/);
    assert.equal(made.body.announcement.seededLocal, undefined);
    assert.equal(made.body.announcement.readOnly, true);
    const stored = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal(stored.announcements.length, 1);
    assert.equal(stored.announcements[0].body, 'Operator words.');
    assert.equal(stored.announcements[0].audience, 'all');
    assert.ok(stored.announcements[0].createdBy);
  } finally { app.close(); }
  const app2 = await start(path);
  try {
    const viewer = await app2.login('operator');
    const list = await app2.call('/api/announcements', { token: viewer });
    assert.equal(list.body.announcements.length, 1);
    assert.equal(list.body.announcements[0].id, id);
    assert.equal(list.body.fallbackActive, false);
  } finally { app2.close(); }
});

test('failed file write answers 503 with audit untouched', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-ann-admin-'));
  const blocker = join(dir, 'blocker');
  writeFileSync(blocker, 'a file, not a folder');
  const app = await start(join(blocker, 'announcements.json'));
  try {
    const admin = await app.steppedAdmin();
    const before = app.server.adminState.audit.length;
    const made = await publish(app, admin);
    assert.equal(made.status, 503, JSON.stringify(made.body));
    assert.equal(app.server.adminState.audit.length, before);
  } finally { app.close(); }
});

test('past expiresAt, beta audience and unknown tier answer 422', async () => {
  const app = await start(tmpPath());
  try {
    const admin = await app.steppedAdmin();
    const past = await publish(app, admin,
      { expiresAt: '2020-01-01T00:00:00.000Z' });
    assert.equal(past.status, 422);
    const beta = await publish(app, admin, { audience: 'beta' });
    assert.equal(beta.status, 422);
    assert.equal(beta.body.error, 'audience_not_available');
    const trial = await publish(app, admin, { audience: 'tier:free-trial' });
    assert.equal(trial.status, 422);
    const unknown = await publish(app, admin, { audience: 'tier:nope' });
    assert.equal(unknown.status, 422);
    const ok = await publish(app, admin, { audience: 'tier:jjc',
      expiresAt: '2999-01-01T00:00:00.000Z' });
    assert.equal(ok.status, 201, JSON.stringify(ok.body));
  } finally { app.close(); }
});

test('expire stamps the record, double expire is harmless, unknown id is 404', async () => {
  const path = tmpPath();
  const app = await start(path);
  try {
    const admin = await app.steppedAdmin();
    const made = await publish(app, admin);
    const id = made.body.announcement.id;
    const expire = () => app.call(`/api/announcements/${id}/expire`,
      { method: 'POST', token: admin, body: { reason: 'no longer true' } });
    const first = await expire();
    assert.equal(first.status, 200, JSON.stringify(first.body));
    const stored = JSON.parse(readFileSync(path, 'utf8'));
    assert.ok(stored.announcements[0].expiredAt);
    const second = await expire();
    assert.equal(second.status, 200);
    const missing = await app.call('/api/announcements/ann-nope/expire',
      { method: 'POST', token: admin, body: { reason: 'probe' } });
    assert.equal(missing.status, 404);
    const viewer = await app.login('operator');
    const list = await app.call('/api/announcements', { token: viewer });
    assert.equal(list.body.announcements[0].state, 'expired');
  } finally { app.close(); }
});

test('create and expire against a corrupt file answer 503 and leave bytes unchanged', async () => {
  const path = tmpPath();
  writeFileSync(path, '{corrupt bytes');
  const app = await start(path);
  try {
    const admin = await app.steppedAdmin();
    const made = await publish(app, admin);
    assert.equal(made.status, 503, JSON.stringify(made.body));
    const expired = await app.call('/api/announcements/ann-1/expire',
      { method: 'POST', token: admin, body: { reason: 'probe' } });
    assert.equal(expired.status, 503);
    assert.equal(readFileSync(path, 'utf8'), '{corrupt bytes');
    const viewer = await app.login('operator');
    const list = await app.call('/api/announcements', { token: viewer });
    assert.equal(list.body.alert, 'store_corrupt');
  } finally { app.close(); }
});

test('admin GET labels live, scheduled-expiry, expired and fallbackActive', async () => {
  const path = tmpPath();
  const app = await start(path);
  try {
    const viewer = await app.login('operator');
    const empty = await app.call('/api/announcements', { token: viewer });
    assert.equal(empty.body.fallbackActive, true);
    assert.deepEqual(empty.body.announcements, []);
    const admin = await app.steppedAdmin();
    await publish(app, admin, { title: 'Plain live' });
    await publish(app, admin, { title: 'Timed',
      expiresAt: '2999-01-01T00:00:00.000Z' });
    const gone = await publish(app, admin, { title: 'Gone soon' });
    await app.call(`/api/announcements/${gone.body.announcement.id}/expire`,
      { method: 'POST', token: admin, body: { reason: 'done' } });
    const list = await app.call('/api/announcements', { token: viewer });
    const byTitle = Object.fromEntries(
      list.body.announcements.map((a) => [a.title, a.state]));
    assert.deepEqual(byTitle, {
      'Plain live': 'live', Timed: 'scheduled-expiry', 'Gone soon': 'expired' });
    assert.equal(list.body.fallbackActive, false);
  } finally { app.close(); }
});
