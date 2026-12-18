// CP-28 loyalty redeem and balance, 18 Dec 2026 WAT. The catalogue
// was shown with no way to spend points and no balance read. Earn is
// capped at 300 points a Lagos day and the cheapest item costs
// 1,000, so the clock walks four days and the user signs in again
// each day, the way a real user would.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let clock = Date.parse('2026-12-14T09:00:00+01:00');
let server, base, token;
before(async () => {
  server = createApp({ now: () => new Date(clock) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', body, auth = true } = {}) => {
  const r = await fetch(base + path, {
    method,
    headers: { 'content-type': 'application/json',
      ...(auth && token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  return { status: r.status, body: await r.json() };
};
const signIn = async (email) => {
  const r = await call('/api/auth/login', { method: 'POST', auth: false,
    body: { email, password: 'password123' } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  token = r.body.token;
};

test('redeem and account refuse signed-out and spoofed callers', async () => {
  const reg = await call('/api/auth/register', { method: 'POST', auth: false,
    body: { email: 'redeem@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  token = reg.body.token;

  const anon = await call('/api/rewards/redeem', { method: 'POST', auth: false,
    body: { itemId: 'chat_priority_pass', idempotencyKey: 'anon-1' } });
  assert.equal(anon.status, 401);
  const anonAccount = await call('/api/rewards/account', { auth: false });
  assert.equal(anonAccount.status, 401);

  const spoof = await call('/api/rewards/redeem', { method: 'POST',
    body: { userId: 'someone-else', itemId: 'chat_priority_pass', idempotencyKey: 'spoof-1' } });
  assert.equal(spoof.status, 403);
  assert.equal(spoof.body.error, 'identity_mismatch');

  // Caller-set cost, cash item and unknown item all refuse, no debit.
  for (const [body, key] of [
    [{ itemId: 'chat_priority_pass', points: 1, idempotencyKey: 'cost-1' }, 'unknown_fields'],
    [{ itemId: 'cash_out', idempotencyKey: 'cash-1' }, 'FORBIDDEN_REDEMPTION'],
    [{ itemId: 'no_such_item', idempotencyKey: 'unknown-1' }, 'UNKNOWN_ITEM'],
    [{ itemId: 'chat_priority_pass' }, 'invalid_request'],
  ]) {
    const r = await call('/api/rewards/redeem', { method: 'POST', body });
    assert.equal(r.status, 422, JSON.stringify(r.body));
    assert.equal(r.body.error, key, JSON.stringify(r.body));
  }
  const poor = await call('/api/rewards/redeem', { method: 'POST',
    body: { itemId: 'chat_priority_pass', idempotencyKey: 'poor-1' } });
  assert.equal(poor.status, 402);
  assert.equal(poor.body.error, 'INSUFFICIENT_POINTS');

  const account = await call('/api/rewards/account');
  assert.equal(account.status, 200);
  assert.equal(account.body.balance, 0);
  assert.equal(account.body.availableBalance, 0);
  assert.ok(account.body.redeem.some((i) => i.id === 'chat_priority_pass'));
});

test('earn four days, redeem once, replay free, balance follows', async () => {
  // 50 + 3 x 50 + 100 = the 300 point daily cap, five earn events.
  const actions = ['daily_checkin', 'read_rationale', 'read_rationale',
    'read_rationale', 'challenge_submission'];
  for (let day = 0; day < 4; day += 1) {
    if (day > 0) {
      clock += 24 * 3600e3;
      await signIn('redeem@example.com');
    }
    for (const [i, action] of actions.entries()) {
      const r = await call('/api/rewards/earn', { method: 'POST',
        body: { action, idempotencyKey: `earn-${day}-${i}` } });
      assert.equal(r.status, 201, JSON.stringify(r.body));
    }
  }
  const before = await call('/api/rewards/account');
  assert.equal(before.body.balance, 1200);
  assert.equal(before.body.streak.days, 4);

  const ok = await call('/api/rewards/redeem', { method: 'POST',
    body: { itemId: 'chat_priority_pass', idempotencyKey: 'redeem-1' } });
  assert.equal(ok.status, 201, JSON.stringify(ok.body));
  assert.equal(ok.body.duplicate, false);
  assert.equal(ok.body.item.id, 'chat_priority_pass');
  assert.equal(ok.body.balanceAfter, 200);
  assert.match(ok.body.fulfilmentCode, /^LOY-[0-9A-F]{12}$/);

  const replay = await call('/api/rewards/redeem', { method: 'POST',
    body: { itemId: 'chat_priority_pass', idempotencyKey: 'redeem-1' } });
  assert.equal(replay.status, 200);
  assert.equal(replay.body.duplicate, true);
  assert.equal(replay.body.balanceAfter, 200);

  // Same item again inside its 30 day window refuses on the limit.
  const again = await call('/api/rewards/redeem', { method: 'POST',
    body: { itemId: 'chat_priority_pass', idempotencyKey: 'redeem-2' } });
  assert.equal(again.status, 422);
  assert.equal(again.body.error, 'REDEEM_LIMIT');

  const afterRedeem = await call('/api/rewards/account');
  assert.equal(afterRedeem.body.balance, 200);
  assert.equal(afterRedeem.body.availableBalance, 200);

  // A second account sees only its own empty balance.
  const other = await call('/api/auth/register', { method: 'POST', auth: false,
    body: { email: 'other@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  token = other.body.token;
  const isolated = await call('/api/rewards/account');
  assert.equal(isolated.body.balance, 0);
});
