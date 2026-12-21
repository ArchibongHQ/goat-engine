import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');

async function start(seed = {}) {
  const server = createApp({
    now: () => new Date(NOW),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
    seed,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = await call('/api/auth/login', {
    method: 'POST', body: { username: 'admin', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call('/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return { server, call, token: login.body.token };
}

const seed = {
  users: [{ id: 'seed-user', tier: 'jjc', status: 'active', role: 'viewer' }],
  payments: [
    { id: 'pay-open', userId: 'seed-user', amount: 200, status: 'paid', reconciled: false },
    {
      id: 'pay-done', userId: 'seed-user', amount: 200, status: 'paid',
      reconciled: true, reconciledAt: '2026-12-20T00:00:00.000Z',
    },
    { id: 'pay-pending', userId: 'seed-user', amount: 200, status: 'pending', reconciled: false },
    { id: 'pay-success', userId: 'seed-user', amount: 200, status: 'success', reconciled: false },
    { id: 'pay-successful', userId: 'seed-user', amount: 200, status: 'successful', reconciled: false },
    {
      id: 'pay-credit', userId: 'seed-user', amount: 200,
      status: 'credit_recorded_local', reconciled: false,
      creditRecordedAt: '2026-12-20T00:00:00.000Z',
    },
  ],
};

test('reconciling a paid payment once works, and a second reconcile is refused as already decided', async () => {
  const app = await start(structuredClone(seed));
  try {
    const first = await app.call('/api/payments/pay-open/reconcile', {
      method: 'POST', token: app.token,
      body: { reason: 'provider record matches the checkout' },
    });
    assert.equal(first.status, 200, JSON.stringify(first.body));
    assert.equal(first.body.payment.reconciled, true);
    assert.equal(first.body.payment.reconciledAt, NOW.toISOString());
    const second = await app.call('/api/payments/pay-open/reconcile', {
      method: 'POST', token: app.token,
      body: { reason: 'reconcile the same payment again' },
    });
    assert.equal(second.status, 409, JSON.stringify(second.body));
    assert.equal(second.body.error, 'already_decided');
    assert.equal(second.body.reconciledAt, NOW.toISOString());
    const audit = await app.call('/api/audit?action=payment.reconcile', { token: app.token });
    assert.equal(audit.body.entries.length, 1);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a payment already reconciled before this session cannot be reconciled again', async () => {
  const app = await start(structuredClone(seed));
  try {
    const refused = await app.call('/api/payments/pay-done/reconcile', {
      method: 'POST', token: app.token,
      body: { reason: 'reconcile a settled payment again' },
    });
    assert.equal(refused.status, 409, JSON.stringify(refused.body));
    assert.equal(refused.body.error, 'already_decided');
    assert.equal(refused.body.reconciledAt, '2026-12-20T00:00:00.000Z');
    const payments = await app.call('/api/payments', { token: app.token });
    const done = payments.body.payments.find((p) => p.id === 'pay-done');
    assert.equal(done.reconciledAt, '2026-12-20T00:00:00.000Z');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a payment that is not paid cannot be marked reconciled', async () => {
  const app = await start(structuredClone(seed));
  try {
    for (const [id, status] of [['pay-pending', 'pending'], ['pay-credit', 'credit_recorded_local']]) {
      const refused = await app.call(`/api/payments/${id}/reconcile`, {
        method: 'POST', token: app.token,
        body: { reason: 'mark an unpaid payment reconciled' },
      });
      assert.equal(refused.status, 409, JSON.stringify(refused.body));
      assert.equal(refused.body.error, 'payment_not_reconcilable');
      assert.equal(refused.body.status, status);
    }
    const payments = await app.call('/api/payments', { token: app.token });
    for (const id of ['pay-pending', 'pay-credit']) {
      const payment = payments.body.payments.find((p) => p.id === id);
      assert.equal(payment.reconciled, false);
      assert.equal(payment.reconciledAt, undefined);
    }
    const audit = await app.call('/api/audit?action=payment.reconcile_denied', { token: app.token });
    assert.equal(audit.body.entries.length, 2);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a payment recorded with the success spelling of paid reconciles the same way', async () => {
  const app = await start(structuredClone(seed));
  try {
    const first = await app.call('/api/payments/pay-success/reconcile', {
      method: 'POST', token: app.token,
      body: { reason: 'provider record matches the checkout' },
    });
    assert.equal(first.status, 200, JSON.stringify(first.body));
    assert.equal(first.body.payment.reconciled, true);
    assert.equal(first.body.payment.reconciledAt, NOW.toISOString());
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('credit is recorded for every settled spelling of paid, and only once', async () => {
  const app = await start(structuredClone(seed));
  try {
    for (const id of ['pay-open', 'pay-success', 'pay-successful']) {
      const credited = await app.call(`/api/payments/${id}/refund`, {
        method: 'POST', token: app.token,
        body: { reason: 'record service credit for a settled payment' },
      });
      assert.equal(credited.status, 200, JSON.stringify(credited.body));
      assert.equal(credited.body.payment.status, 'credit_recorded_local');
      assert.equal(credited.body.payment.creditRecordedAt, NOW.toISOString());
      assert.equal(credited.body.moneyMoved, false);
      const second = await app.call(`/api/payments/${id}/refund`, {
        method: 'POST', token: app.token,
        body: { reason: 'record credit for the same payment again' },
      });
      assert.equal(second.status, 409, JSON.stringify(second.body));
      assert.equal(second.body.error, 'payment_not_creditable');
      assert.equal(second.body.status, 'credit_recorded_local');
    }
    const audit = await app.call('/api/audit?action=payment.credit_recorded', { token: app.token });
    assert.equal(audit.body.entries.length, 3);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a payment that is not settled cannot be credited', async () => {
  const app = await start(structuredClone(seed));
  try {
    for (const [id, status] of [['pay-pending', 'pending'], ['pay-credit', 'credit_recorded_local']]) {
      const refused = await app.call(`/api/payments/${id}/refund`, {
        method: 'POST', token: app.token,
        body: { reason: 'record credit for an unsettled payment' },
      });
      assert.equal(refused.status, 409, JSON.stringify(refused.body));
      assert.equal(refused.body.error, 'payment_not_creditable');
      assert.equal(refused.body.status, status);
    }
    const payments = await app.call('/api/payments', { token: app.token });
    const pending = payments.body.payments.find((p) => p.id === 'pay-pending');
    assert.equal(pending.status, 'pending');
    assert.equal(pending.creditRecordedAt, undefined);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
