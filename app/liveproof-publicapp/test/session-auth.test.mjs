// Session-auth guard proof: Challenge, Code Hub and Rewards write routes
// reject body identity spoofing, derive identity from the verified
// session only, and fail closed on every unverified shape. The dispatch
// helper mirrors the coordinator wiring contract in session-auth.mjs:
// handler runs only on ok, and only ever sees auth.body.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createSessionAuthGuard, identityFieldFor, SESSION_GUARDED_WRITE_ROUTES } from '../session-auth.mjs';
import { createClients } from '../liveproof.mjs';
import { startFakeVendors, fakeEnv } from '../fake-vendors.mjs';

const ROUTES = [
  ['/api/challenge/submit', 'userId', { tier: 'odogwu', legs: [] }],
  ['/api/code-hub', 'submitterId', { bookmaker: 'SportyBet', category: '3-odds', code: 'ABC123' }],
  ['/api/code-hub/report', 'reporterId', { id: 'entry1', reason: 'spam' }],
  ['/api/rewards/earn', 'userId', { action: 'daily_checkin', idempotencyKey: 'k1' }],
  ['/api/rewards/redeem', 'userId', { itemId: 'chat_priority_pass', idempotencyKey: 'k2' }],
];
const clerkSession = { status: 'active', user_id: 'alice', expire_at: Date.now() + 3600e3 };
const guardWith = (verifySession) => createSessionAuthGuard({ verifySession });
const aliceGuard = () => guardWith(async (token) => (token === 'tok_alice' ? clerkSession : null));
const bearer = (token) => ({ authorization: `Bearer ${token}` });

test('route table covers exactly the five spoofable write routes', () => {
  assert.deepEqual(Object.keys(SESSION_GUARDED_WRITE_ROUTES).sort(), ROUTES.map(([p]) => `POST ${p}`).sort());
  for (const [path, field] of ROUTES) assert.equal(identityFieldFor('POST', path), field);
  assert.equal(identityFieldFor('GET', '/api/code-hub'), null);
  assert.equal(identityFieldFor('GET', '/api/rewards'), null);
  assert.equal(identityFieldFor('POST', '/api/challenge/submit?x=1'), 'userId');
  assert.equal(identityFieldFor('post', '/api/rewards/earn/'), 'userId');
});

test('every write route rejects a spoofed body identity, handler never runs', async () => {
  for (const [path, field, rest] of ROUTES) {
    const seen = [];
    const dispatch = async (headers, body) => {
      const auth = await aliceGuard().authorizeWrite({ method: 'POST', path, headers, body });
      if (!auth.ok) return auth;
      seen.push(auth.body);
      return auth;
    };
    const spoof = await dispatch(bearer('tok_alice'), { ...rest, [field]: 'victim' });
    assert.equal(spoof.ok, false, path);
    assert.equal(spoof.status, 403, path);
    assert.equal(spoof.error, 'identity_mismatch', path);
    // Alias smuggling: canonical field absent or matching, alias spoofed.
    for (const alias of ['userId', 'user_id', 'submitterId', 'reporter_id', 'ownerId']) {
      const r = await dispatch(bearer('tok_alice'), { ...rest, [alias]: 'victim' });
      assert.equal(r.status, 403, `${path} via ${alias}`);
    }
    // No session at all, body identity present: still rejected.
    const anon = await dispatch({}, { ...rest, [field]: 'victim' });
    assert.equal(anon.status, 401, path);
    assert.deepEqual(seen, [], `${path}: handler must not run on any rejection`);
  }
});

test('identity is derived from the verified session when body omits or matches it', async () => {
  for (const [path, field, rest] of ROUTES) {
    const body = { ...rest };
    const r = await aliceGuard().authorizeWrite({ method: 'POST', path, headers: bearer('tok_alice'), body });
    assert.equal(r.ok, true, path);
    assert.equal(r.userId, 'alice', path);
    assert.equal(r.body[field], 'alice', path);
    for (const [k, v] of Object.entries(rest)) assert.deepEqual(r.body[k], v, `${path} keeps ${k}`);
    assert.deepEqual(body, rest, `${path}: caller body not mutated`);
    const matching = await aliceGuard().authorizeWrite({ method: 'POST', path, headers: bearer('tok_alice'), body: { ...rest, [field]: 'alice', user_id: 'alice' } });
    assert.equal(matching.ok, true, path);
    assert.equal(matching.body[field], 'alice', path);
    assert.equal('user_id' in matching.body, false, `${path}: aliases stripped`);
  }
});

test('fail closed: missing, malformed, unverified and broken sessions', async () => {
  const path = '/api/rewards/earn';
  const body = { action: 'daily_checkin', idempotencyKey: 'k1' };
  let calls = 0;
  const counting = guardWith(async () => { calls += 1; return clerkSession; });
  for (const headers of [{}, { authorization: '' }, { authorization: 'tok_alice' }, { authorization: 'Bearer' }, { authorization: 'Bearer a b' }, { authorization: ['Bearer tok_alice'] }, { authorization: 'Basic tok_alice' }]) {
    const r = await counting.authorizeWrite({ method: 'POST', path, headers, body });
    assert.equal(r.ok, false); assert.equal(r.status, 401);
  }
  assert.equal(calls, 0, 'verifier not called without a well-formed token');
  // No verifier wired at all.
  assert.equal((await createSessionAuthGuard({}).authorizeWrite({ method: 'POST', path, headers: bearer('x'), body })).status, 401);
  // Verifier outcomes that must never authorize.
  const badSessions = [null, undefined, false, true, {}, { status: 'revoked', user_id: 'alice' }, { status: 'expired', user_id: 'alice' }, { status: 'active' }, { status: 'active', user_id: '' }, { status: 'active', user_id: 42 }, { ok: false, userId: 'alice' }, { status: 'active', user_id: 'alice', expire_at: Date.now() - 1000 }, { status: 'active', user_id: 'alice', expire_at: 'not-a-date' }];
  for (const s of badSessions) {
    const r = await guardWith(async () => s).authorizeWrite({ method: 'POST', path, headers: bearer('x'), body });
    assert.equal(r.ok, false, JSON.stringify(s));
    assert.equal(r.status, 401, JSON.stringify(s));
  }
  // Verifier throws (vendor down): reject, never fall through.
  const down = await guardWith(async () => { throw new Error('vendor_http_503'); }).authorizeWrite({ method: 'POST', path, headers: bearer('x'), body });
  assert.deepEqual([down.ok, down.status, down.error], [false, 503, 'auth_unavailable']);
  // Non-object bodies reject before any identity work.
  for (const bad of [null, undefined, [], 'userId=victim', 42]) {
    const r = await aliceGuard().authorizeWrite({ method: 'POST', path, headers: bearer('tok_alice'), body: bad });
    assert.deepEqual([r.ok, r.status], [false, 400]);
  }
});

test('local auth user shape accepted, expiry in epoch seconds honoured', async () => {
  const local = guardWith(async () => ({ id: 'local_user_1', email: 'a@example.com' }));
  const r = await local.authorizeWrite({ method: 'POST', path: '/api/challenge/submit', headers: bearer('t'), body: { legs: [] } });
  assert.equal(r.body.userId, 'local_user_1');
  const soon = Math.floor(Date.now() / 1000) + 3600;
  const secGuard = guardWith(async () => ({ status: 'active', user_id: 'alice', expire_at: soon }));
  assert.equal((await secGuard.authorizeWrite({ method: 'POST', path: '/api/rewards/earn', headers: bearer('t'), body: {} })).ok, true);
  const pastGuard = guardWith(async () => ({ status: 'active', user_id: 'alice', expire_at: soon - 7200 }));
  assert.equal((await pastGuard.authorizeWrite({ method: 'POST', path: '/api/rewards/earn', headers: bearer('t'), body: {} })).status, 401);
});

test('unguarded routes pass through untouched, guarded flag says so', async () => {
  const r = await aliceGuard().authorizeWrite({ method: 'GET', path: '/api/code-hub', headers: {}, body: undefined });
  assert.deepEqual([r.ok, r.guarded], [true, false]);
});

test('real Clerk client path against fake vendor: session id wins over body', async () => {
  const fake = await startFakeVendors();
  try {
    const clients = createClients({ env: fakeEnv(fake.base) });
    const guard = guardWith((token) => clients.clerk.verifySession(token));
    const spoof = await guard.authorizeWrite({ method: 'POST', path: '/api/rewards/earn', headers: bearer('sess_fake_1'), body: { userId: 'victim', action: 'daily_checkin', idempotencyKey: 'k9' } });
    assert.equal(spoof.status, 403);
    const ok = await guard.authorizeWrite({ method: 'POST', path: '/api/rewards/earn', headers: bearer('sess_fake_1'), body: { action: 'daily_checkin', idempotencyKey: 'k9' } });
    assert.equal(ok.ok, true);
    assert.equal(ok.body.userId, 'user_fake_1');
  } finally {
    await fake.close();
  }
});
