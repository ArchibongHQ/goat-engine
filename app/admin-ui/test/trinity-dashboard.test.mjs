import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import {
  CHAT_ROUTE_PERMISSION, ALLOWANCE_READ_PERMISSION,
  createTrinityDashboard,
} from '../trinity-dashboard.mjs';

const PASSWORD = 'local-admin-placeholder';
const OWNER = { id: 'owner-1', role: 'owner', permissions: [] };
const ADMIN_ASSIGNED = {
  id: 'admin-1', role: 'admin',
  permissions: [CHAT_ROUTE_PERMISSION, ALLOWANCE_READ_PERMISSION],
};
const ADMIN_UNASSIGNED = { id: 'admin-2', role: 'admin', permissions: [] };
const OPERATOR = {
  id: 'operator-1', role: 'operator',
  permissions: [CHAT_ROUTE_PERMISSION, ALLOWANCE_READ_PERMISSION],
};

function harness(overrides = {}) {
  const auditEntries = [];
  const dashboard = createTrinityDashboard({
    now: () => new Date('2026-12-21T12:00:00.000Z'),
    audit: ({ actor, action, target, reason, detail }) => {
      const entry = {
        id: `audit-${auditEntries.length + 1}`,
        actor: actor.id, role: actor.role, action, target, reason, detail,
      };
      auditEntries.push(entry);
      return entry;
    },
    allowance: {
      totalUnits: 100, boardReserveUnits: 40,
      periodStart: '2026-12-11T12:00:00.000Z',
      periodEnd: '2027-01-10T12:00:00.000Z',
    },
    sectionMembers: [
      { id: 'owner-1', role: 'owner', sections: [] },
      { id: 'admin-1', role: 'admin', sections: ['trinity'] },
      { id: 'admin-2', role: 'admin', sections: ['accounts'] },
    ],
    ...overrides,
  });
  return { dashboard, auditEntries };
}

test('Gemini is the default subscriber chat route for testing until launch', () => {
  const { dashboard } = harness();
  assert.equal(dashboard.chatRoute(), 'gemini');
  const view = dashboard.view(OWNER);
  assert.equal(view.ok, true);
  assert.deepEqual(view.chatRoutes.map((route) => route.id),
    ['gemini', 'token-pass', 'hybrid']);
  assert.deepEqual(view.operators.map((operator) => operator.internalName),
    ['Oracle the Father', 'GOAT the Son', 'Arbiter the Holy Ghost']);
});

test('the owner switches the chat route and every change writes an audit entry', () => {
  const { dashboard, auditEntries } = harness();
  const first = dashboard.setChatRoute(OWNER, 'token-pass', 'Launch route chosen by the owner.');
  assert.equal(first.ok, true);
  assert.equal(first.before, 'gemini');
  assert.equal(dashboard.chatRoute(), 'token-pass');
  const second = dashboard.setChatRoute(OWNER, 'hybrid', 'Hard questions only from now on.');
  assert.equal(second.ok, true);
  assert.equal(dashboard.chatRoute(), 'hybrid');
  assert.equal(auditEntries.length, 2);
  assert.deepEqual(auditEntries.map((entry) => entry.action),
    ['trinity.chat_route_change', 'trinity.chat_route_change']);
  assert.deepEqual(auditEntries.map((entry) => [entry.detail.from, entry.detail.to]),
    [['gemini', 'token-pass'], ['token-pass', 'hybrid']]);
  assert.ok(auditEntries.every((entry) => entry.actor === 'owner-1' && entry.reason));
});

test('an assigned admin may switch, and a non-owner without the permission is refused', () => {
  const { dashboard, auditEntries } = harness();
  const assigned = dashboard.setChatRoute(ADMIN_ASSIGNED, 'hybrid', 'Assigned admin change.');
  assert.equal(assigned.ok, true);
  const refused = dashboard.setChatRoute(ADMIN_UNASSIGNED, 'token-pass', 'Trying without assignment.');
  assert.equal(refused.ok, false);
  assert.equal(refused.error, 'forbidden');
  assert.equal(refused.need, CHAT_ROUTE_PERMISSION);
  assert.equal(dashboard.chatRoute(), 'hybrid');
  const operatorRefused = dashboard.setChatRoute(OPERATOR, 'gemini', 'Operator trying.');
  assert.equal(operatorRefused.ok, false);
  assert.equal(dashboard.chatRoute(), 'hybrid');
  assert.equal(auditEntries.filter(
    (entry) => entry.action === 'trinity.chat_route_change_refused').length, 2);
});

test('the allowance view maths cover percent, burn splits, fallbacks, and judgement cost', () => {
  const { dashboard } = harness({
    usage: [
      {
        at: '2026-12-15T12:00:00.000Z', job: 'arbiter-judgement',
        model: 'kimi-k3.1-pro', operator: 'arbiter', section: 'trinity',
        units: 20, fallback: false, verifiedJudgements: 10, judgementUnits: 20,
      },
      {
        at: '2026-12-18T12:00:00.000Z', job: 'subscriber-chat',
        model: 'deepseek-v4.1-flash', operator: 'goat', section: 'trinity',
        units: 10, fallback: true,
      },
      {
        at: '2026-12-20T12:00:00.000Z', job: 'report-writing',
        model: 'deepseek-v4.1-flash', operator: 'oracle', section: 'reports',
        units: 5, fallback: true,
      },
      { at: 'not a date', job: 'broken', units: 999 },
    ],
  });
  const allowance = dashboard.view(OWNER).allowance;
  assert.equal(allowance.usedUnits, 35);
  assert.equal(allowance.percentUsed, 35);
  assert.equal(allowance.remainingUnits, 65);
  assert.equal(allowance.chatUsedUnits, 10);
  assert.equal(allowance.fallbackCount, 2);
  assert.equal(allowance.verifiedJudgements, 10);
  assert.equal(allowance.costPerVerifiedJudgementUnits, 2);
  assert.equal(allowance.invalidUsageEventCount, 1);
  assert.deepEqual(allowance.burnByJob[0], { name: 'arbiter-judgement', units: 20 });
  assert.deepEqual(allowance.burnByModel[0], { name: 'kimi-k3.1-pro', units: 20 });
  assert.deepEqual(allowance.burnByOperator.map((row) => row.name),
    ['arbiter', 'goat', 'oracle']);
  assert.deepEqual(allowance.burnBySection,
    [{ name: 'trinity', units: 30 }, { name: 'reports', units: 5 }]);
});

test('projected exhaustion walks the remaining allowance forward at the burn rate', () => {
  const { dashboard } = harness({
    usage: [{
      at: '2026-12-20T12:00:00.000Z', job: 'arbiter-judgement',
      model: 'kimi-k3.1-pro', operator: 'arbiter', section: 'trinity', units: 50,
    }],
  });
  const allowance = dashboard.view(OWNER).allowance;
  // Ten days of the period have elapsed and half the allowance is used,
  // so the burn rate is five units a day and the remaining fifty units
  // last ten more days, landing on 31 December 2026 at midday UTC.
  assert.equal(allowance.burnUnitsPerDay, 5);
  assert.equal(allowance.projectedExhaustionAt, '2026-12-31T12:00:00.000Z');
});

test('no burn yet means the projected exhaustion date stays honestly unknown', () => {
  const { dashboard } = harness();
  const allowance = dashboard.view(OWNER).allowance;
  assert.equal(allowance.percentUsed, 0);
  assert.equal(allowance.projectedExhaustionAt, null);
  assert.equal(allowance.costPerVerifiedJudgementUnits, null);
});

test('chat never borrows the board reserve under any route', () => {
  const { dashboard } = harness({
    usage: [{
      at: '2026-12-20T12:00:00.000Z', job: 'subscriber-chat',
      model: 'deepseek-v4.1-flash', operator: 'goat', section: 'trinity', units: 55,
    }],
  });
  // Fifty five units are used, forty five remain, and forty of those are
  // the board reserve, so chat headroom is five units under every route.
  assert.equal(dashboard.view(OWNER).allowance.chatHeadroomUnits, 5);
  dashboard.setChatRoute(OWNER, 'token-pass', 'Testing the reserve guard.');
  assert.equal(dashboard.checkChatSpend({ units: 5 }).ok, true);
  const refused = dashboard.checkChatSpend({ units: 6 });
  assert.equal(refused.ok, false);
  assert.equal(refused.error, 'board_reserve_protected');
  dashboard.setChatRoute(OWNER, 'hybrid', 'Testing the hybrid guard.');
  assert.equal(dashboard.checkChatSpend({ units: 500, hardQuestion: false }).ok, true);
  assert.equal(dashboard.checkChatSpend({ units: 6, hardQuestion: true }).ok, false);
  dashboard.setChatRoute(OWNER, 'gemini', 'Back to the testing route.');
  const gemini = dashboard.checkChatSpend({ units: 500 });
  assert.equal(gemini.ok, true);
  assert.equal(gemini.spendsTokenPass, false);
});

test('threshold alerts go to Slack only, with sound for this section only', () => {
  const { dashboard } = harness();
  const recorded = dashboard.recordUsage({
    at: '2026-12-21T11:00:00.000Z', job: 'arbiter-judgement',
    model: 'kimi-k3.1-pro', operator: 'arbiter', section: 'trinity', units: 76,
  });
  assert.equal(recorded.ok, true);
  assert.deepEqual(recorded.alerts.map((alert) => alert.thresholdPercent), [50, 75]);
  assert.ok(recorded.alerts.every((alert) => alert.channel === 'slack'));
  assert.deepEqual(recorded.alerts[0].soundRecipients, ['admin-1', 'owner-1']);
  const again = dashboard.recordUsage({
    at: '2026-12-21T11:30:00.000Z', job: 'report-writing',
    model: 'deepseek-v4.1-flash', operator: 'goat', section: 'reports', units: 1,
  });
  assert.deepEqual(again.alerts, []);
});

test('the allowance view refuses a non-owner without the assigned permission', () => {
  const { dashboard } = harness();
  assert.equal(dashboard.view(ADMIN_UNASSIGNED).ok, false);
  assert.equal(dashboard.view(OPERATOR).ok, false);
  assert.equal(dashboard.view(ADMIN_ASSIGNED).ok, true);
  assert.equal(dashboard.view(OWNER).ok, true);
});

test('server wiring: owner switch is audited and under-role callers are refused', async () => {
  const server = createApp({
    env: {
      ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
    seed: {
      trinityAllowance: {
        totalUnits: 100, boardReserveUnits: 40,
        periodStart: '2026-12-11T12:00:00.000Z',
        periodEnd: '2027-01-10T12:00:00.000Z',
      },
      trinityUsage: [{
        at: '2026-12-20T12:00:00.000Z', job: 'arbiter-judgement',
        model: 'kimi-k3.1-pro', operator: 'arbiter', section: 'trinity', units: 25,
      }],
    },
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
  try {
    const login = async (role) => {
      const result = await call('/api/auth/login', {
        method: 'POST', body: { username: role, password: PASSWORD },
      });
      assert.equal(result.status, 200, JSON.stringify(result.body));
      return result.body.token;
    };
    const viewer = await login('viewer');
    assert.equal((await call('/api/trinity', { token: viewer })).status, 403);
    const operator = await login('operator');
    assert.equal((await call('/api/trinity', { token: operator })).status, 403);
    const admin = await login('admin');
    const before = await call('/api/trinity', { token: admin });
    assert.equal(before.status, 200, JSON.stringify(before.body));
    assert.equal(before.body.chatRoute, 'gemini');
    assert.equal(before.body.allowance.percentUsed, 25);
    const noStepUp = await call('/api/trinity/chat-route', {
      method: 'POST', token: admin,
      body: { route: 'hybrid', reason: 'Trying without step-up.' },
    });
    assert.equal(noStepUp.status, 403);
    const stepUp = await call('/api/auth/step-up', {
      method: 'POST', token: admin, body: { password: PASSWORD },
    });
    assert.equal(stepUp.status, 200);
    const switched = await call('/api/trinity/chat-route', {
      method: 'POST', token: admin,
      body: { route: 'hybrid', reason: 'Owner switch from the dashboard.' },
    });
    assert.equal(switched.status, 200, JSON.stringify(switched.body));
    assert.equal(switched.body.chatRoute, 'hybrid');
    assert.ok(switched.body.auditId);
    const audit = await call('/api/audit?action=trinity.chat_route_change', { token: admin });
    assert.equal(audit.status, 200);
    assert.equal(audit.body.entries.length, 1);
    assert.equal(audit.body.entries[0].detail.from, 'gemini');
    assert.equal(audit.body.entries[0].detail.to, 'hybrid');
  } finally {
    server.close();
  }
});
