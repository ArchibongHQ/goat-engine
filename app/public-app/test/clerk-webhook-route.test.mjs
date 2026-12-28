// Clerk webhook HTTP route: Svix-signed user lifecycle events sync
// the local store. The webhook never creates a local account (first
// sight needs the 18+ declaration through clerk-session), never
// grants entitlement, and deletion reuses the dashboard cascade so
// tombstones and sessions go with the user.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createApp } from '../server.mjs';

const SECRET = `whsec_${Buffer.from('lane4474-test-signing-key').toString('base64')}`;
const NOW = Date.parse('2026-12-28T04:05:00Z');

function signed(event, { id = 'msg_1', secret = SECRET, ts = Math.floor(NOW / 1000) } = {}) {
  const payload = JSON.stringify(event);
  const key = Buffer.from(secret.slice(6), 'base64');
  const sig = createHmac('sha256', key).update(`${id}.${ts}.${payload}`).digest('base64');
  return { payload, headers: { 'content-type': 'application/json',
    'svix-id': id, 'svix-timestamp': String(ts), 'svix-signature': `v1,${sig}` } };
}

async function withServer(env, fn) {
  const server = createApp({ now: () => new Date(NOW), env });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const post = async ({ payload, headers }) => {
    const r = await fetch(`${base}/api/auth/clerk-webhook`,
      { method: 'POST', headers, body: payload });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try { await fn(post, server.goat.db); } finally { server.close(); }
}

const seedClerkUser = (db, clerkId = 'user_clerk_9') => {
  const user = { id: 'usr_seed9', clerkId, authProvider: 'clerk', email: null,
    password: null, roles: ['viewer'], clerkTier: null,
    createdAt: new Date(NOW).toISOString(), paused: false, excluded: false,
    telegramId: null, emailConfirmedAt: null, legalVersion: null };
  db.data.users.push(user);
  db.data.sessions.push({ tokenHash: 'seedhash', userId: user.id,
    issuedAt: NOW, lastSeenAt: NOW, expiresAt: NOW + 3600e3 });
  return user;
};

test('missing signing secret fails closed, nothing applied', async () => {
  await withServer({}, async (post, db) => {
    seedClerkUser(db);
    const r = await post(signed({ type: 'user.deleted', data: { id: 'user_clerk_9' } }));
    assert.equal(r.status, 503);
    assert.equal(db.data.users.length, 1);
  });
});

test('bad signature is refused and changes nothing', async () => {
  await withServer({ CLERK_WEBHOOK_SECRET: SECRET }, async (post, db) => {
    seedClerkUser(db);
    const bad = signed({ type: 'user.deleted', data: { id: 'user_clerk_9' } },
      { secret: `whsec_${Buffer.from('wrong-key').toString('base64')}` });
    const r = await post(bad);
    assert.equal(r.status, 401);
    assert.equal(db.data.users.length, 1);
    assert.equal(db.data.sessions.length, 1);
  });
});

test('user.created for an unknown identity creates no local account', async () => {
  await withServer({ CLERK_WEBHOOK_SECRET: SECRET }, async (post, db) => {
    const r = await post(signed({ type: 'user.created',
      data: { id: 'user_new', external_accounts: [{ provider: 'google' }],
        public_metadata: { tier: 'odogwu' } } }));
    assert.equal(r.status, 200);
    assert.equal(db.data.users.length, 0);
    assert.equal((db.data.entitlements || []).length, 0);
  });
});

test('user.updated syncs clerkTier on the existing user, replay deduped', async () => {
  await withServer({ CLERK_WEBHOOK_SECRET: SECRET }, async (post, db) => {
    const user = seedClerkUser(db);
    const ev = { type: 'user.updated', data: { id: 'user_clerk_9',
      external_accounts: [{ provider: 'google' }],
      public_metadata: { tier: 'jjc' } } };
    const r = await post(signed(ev, { id: 'msg_upd' }));
    assert.equal(r.status, 200);
    assert.equal(user.clerkTier, 'jjc');
    assert.equal((db.data.entitlements || []).length, 0);
    const replay = await post(signed({ ...ev,
      data: { ...ev.data, public_metadata: { tier: 'odogwu' } } }, { id: 'msg_upd' }));
    assert.equal(replay.status, 200);
    assert.equal(replay.body.deduped, true);
    assert.equal(user.clerkTier, 'jjc');
  });
});

test('user.deleted removes user and sessions, tombstone kept', async () => {
  await withServer({ CLERK_WEBHOOK_SECRET: SECRET }, async (post, db) => {
    seedClerkUser(db);
    const r = await post(signed({ type: 'user.deleted', data: { id: 'user_clerk_9' } },
      { id: 'msg_del' }));
    assert.equal(r.status, 200);
    assert.equal(db.data.users.length, 0);
    assert.equal(db.data.sessions.length, 0);
    assert.equal((db.data.identityTombstones || [])
      .some((t) => t.kind === 'clerk'), true);
  });
});

test('password-only user is ignored, never synced', async () => {
  await withServer({ CLERK_WEBHOOK_SECRET: SECRET }, async (post, db) => {
    const user = seedClerkUser(db);
    const r = await post(signed({ type: 'user.updated', data: { id: 'user_clerk_9',
      password_enabled: true, external_accounts: [],
      public_metadata: { tier: 'odogwu' } } }, { id: 'msg_pw' }));
    assert.equal(r.status, 200);
    assert.equal(r.body.ignored, 'social_login_required');
    assert.equal(user.clerkTier, null);
  });
});
