import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  allowanceBar, assignWorkerReview, buildAgentsConsole,
  createHerdrClient, dispatchRepairViaHerdr, injectedAgentsProof,
  MODEL_ROUTES, WINDOW_BUDGET_SHARES,
} from '../herdr-agents.mjs';
import { checkPermission, SECTIONS } from '../notification-rbac.mjs';
import { createApp } from '../server.mjs';

test('allowance bars show percent used and reset label like the screenshot', () => {
  const now = Date.parse('2026-12-21T08:42:00Z');
  const session = allowanceBar({ used: 40, limit: 100,
    resetsAt: '2026-12-21T09:57:00Z', now });
  assert.equal(session.percentUsed, 40);
  assert.equal(session.resetLabel, '1h 15m');
  const weekly = allowanceBar({ percentUsed: 100,
    resetsAt: '2026-12-22T18:42:00Z', now });
  assert.equal(weekly.state, 'exhausted');
  assert.equal(weekly.resetLabel, '1d 10h');
  assert.equal(allowanceBar({}).state, 'unknown');
});

test('agents console is honest when Herdr and Token Pass are absent', () => {
  const view = buildAgentsConsole({});
  assert.equal(view.herdr.state, 'not_installed_or_not_running');
  assert.equal(view.tokenPass.state, 'not_purchased');
  assert.equal(view.tokensToday, null);
  assert.equal(view.notifications.pushChannel, 'slack_only');
  assert.match(view.notifications.sound, /per individual user/);
  assert.equal(Object.values(WINDOW_BUDGET_SHARES)
    .reduce((sum, share) => sum + share, 0), 100);
  assert.equal(MODEL_ROUTES.subscriber_chat.model, 'helium');
  assert.equal(MODEL_ROUTES.arbiter_fact_check.model, 'glm-5.3');
});

test('agents console joins plans, bars, tokens, and blocked state', () => {
  const view = buildAgentsConsole({
    herdr: { state: 'running', version: 'proof' },
    agents: [
      { name: 'gemini-main', kind: 'gemini', state: 'blocked',
        plan: 'Main · Ultra', tokensToday: 100,
        session: { percentUsed: 100 }, weekly: { percentUsed: 90 } },
      { name: 'claude-main', kind: 'claude', state: 'working',
        plan: 'Main · Max 20x', tokensToday: 200 },
      { name: 'codex-main', kind: 'codex', state: 'idle',
        plan: 'Pro 100', tokensToday: 300 },
    ],
    tokenPass: { state: 'active', windowPercentUsed: 20,
      monthlyPercentUsed: 35 },
    now: Date.parse('2026-12-21T08:42:00Z'),
  });
  assert.equal(view.tokensToday, 600);
  assert.equal(view.counts.blocked, 1);
  assert.equal(view.agents[0].needsPeter, true);
  assert.equal(view.tokenPass.sessionWindow.percentUsed, 20);
  assert.equal(view.tokenPass.monthly.percentUsed, 35);
});

test('worker and reviewer pairing is independent with simplicity follow-up', () => {
  const pairing = assignWorkerReview({ taskClass: 'coding',
    task: 'Fix the joining fault.' });
  assert.equal(pairing.workerKind, 'agy');
  assert.equal(pairing.reviewerKind, 'codex');
  assert.equal(pairing.independent, true);
  assert.equal(pairing.simplicityFollowUp, true);
  assert.equal(pairing.reviewRequired, true);
  assert.match(pairing.workerPrompt, /Is this as simple as it can be/);
  assert.match(pairing.reviewerPrompt, /review this work/);
  assert.ok(pairing.instructions.length <= 8);
});

test('repair dispatch opens worker and reviewer panes through Herdr', async () => {
  const calls = [];
  const client = {
    createWorkspace: async () => ({ ok: true, result: {
      workspace: { workspace_id: 'w1' },
      root_pane: { pane_id: 'w1:p1' } } }),
    splitPane: async () => ({ ok: true, result: {
      pane: { pane_id: 'w1:p2' } } }),
    startAgent: async (args) => { calls.push(['start', args]);
      return { ok: true, result: {} }; },
    promptAgent: async (args) => { calls.push(['prompt', args]);
      return { ok: true, result: {} }; },
  };
  const notes = [];
  const result = await dispatchRepairViaHerdr(
    { trigger: 'gate_failure', breakClass: 'joining_plumbing_code',
      action: 'fix_joining_plumbing', target: 'joining-fault',
      task: 'Fix the joining fault.' },
    { client, cwd: '/tmp', notify: async (note) => notes.push(note) });
  assert.equal(result.ok, true);
  assert.equal(result.stage, 'dispatched');
  assert.deepEqual(calls.filter(([name]) => name === 'start')
    .map(([, args]) => args.kind), ['agy', 'codex']);
  assert.equal(notes[0].channel, 'slack');
  assert.equal(notes[0].section, 'agents');
});

test('forbidden repair refuses before any Herdr pane opens', async () => {
  let opened = false;
  const result = await dispatchRepairViaHerdr(
    { trigger: 'gate_failure', action: 'fix_joining_plumbing',
      touches: ['oracle_code'], target: 'oracle' },
    { client: { createWorkspace: async () => { opened = true;
      return { ok: true, result: {} }; } } });
  assert.equal(result.ok, false);
  assert.equal(result.needsPeterApproval, true);
  assert.equal(opened, false);
});

test('Herdr client uses argument arrays and never a shell', async () => {
  const seen = [];
  const client = createHerdrClient({
    binary: 'herdr-proof', session: 'goat',
    execFileImpl: (binary, args, options, callback) => {
      seen.push({ binary, args, options });
      callback(null, JSON.stringify({ result: { agents: [] } }), '');
    },
  });
  const listed = await client.listAgents();
  assert.equal(listed.ok, true);
  assert.deepEqual(seen[0].args, ['--session', 'goat', 'agent', 'list']);
  assert.equal(seen[0].options.shell, false);
  const refused = await client.startAgent({
    name: 'worker-proof', kind: 'not-a-kind', paneId: 'w1:p1' });
  assert.equal(refused.error, 'unsupported_agent_kind');
});

test('injected agents proof passes', async () => {
  const proof = await injectedAgentsProof();
  assert.equal(proof.ok, true);
  assert.equal(proof.refused.needsPeterApproval, true);
});

test('agents section sits inside role based access control', () => {
  assert.equal(SECTIONS.includes('agents'), true);
  assert.equal(checkPermission({ role: 'viewer', section: 'agents',
    action: 'view' }).ok, false);
  assert.equal(checkPermission({ role: 'support', section: 'agents',
    action: 'view' }).ok, false);
  assert.equal(checkPermission({ role: 'operator', section: 'agents',
    action: 'operate' }).ok, true);
  assert.equal(checkPermission({ role: 'operator', section: 'agents',
    action: 'administer' }).ok, false);
  for (const action of ['view', 'operate', 'administer', 'export']) {
    assert.equal(checkPermission({ role: 'owner', section: 'agents',
      action }).ok, true, action);
  }
  assert.equal(checkPermission({ role: 'admin', section: 'agents',
    action: 'operate' }).ok, true);
  assert.equal(checkPermission({ role: 'admin', section: 'agents',
    action: 'administer' }).ok, false);
});

test('dashboard page carries the dedicated agents section', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(page, /Agents and APIs/);
  assert.match(page, /Vercel Token Pass allowance/);
  assert.match(page, /Auto-repair dispatch board/);
  assert.match(page, /allowance-fill/);
  assert.equal(page.includes('\u2014'), false);
});

test('server gates agents view and dispatch by role and step-up', async () => {
  const calls = [];
  const fakeClient = {
    status: async () => ({ ok: true, result: { version: 'proof' } }),
    listAgents: async () => ({ ok: true, result: { agents: [
      { name: 'worker-proof', kind: 'agy', state: 'working',
        plan: 'proof plan', tokensToday: 10 }] } }),
    createWorkspace: async () => ({ ok: true, result: {
      workspace: { workspace_id: 'w1' },
      root_pane: { pane_id: 'w1:p1' } } }),
    splitPane: async () => ({ ok: true, result: {
      pane: { pane_id: 'w1:p2' } } }),
    startAgent: async (args) => { calls.push(args.kind);
      return { ok: true, result: {} }; },
    promptAgent: async () => ({ ok: true, result: {} }),
  };
  const server = createApp({ env: {
    ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
    herdrClient: fakeClient,
    herdrDispatchEnabled: true,
  } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: response.status,
      body: await response.json().catch(() => ({})) };
  };
  try {
    assert.equal((await call('/api/agents')).status, 401);
    const viewer = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'viewer' } });
    assert.equal((await call('/api/agents',
      { token: viewer.body.token })).status, 403);
    const operator = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'operator' } });
    const view = await call('/api/agents', { token: operator.body.token });
    assert.equal(view.status, 200);
    assert.equal(view.body.herdr.state, 'running');
    assert.equal(view.body.agents[0].kind, 'agy');
    const noStepUp = await call('/api/agents/dispatch-repair', {
      method: 'POST', token: operator.body.token,
      body: { trigger: 'gate_failure',
        breakClass: 'joining_plumbing_code',
        action: 'fix_joining_plumbing', target: 'proof',
        reason: 'dispatch proof repair' } });
    assert.equal(noStepUp.status, 403);
    await call('/api/auth/step-up', { method: 'POST',
      token: operator.body.token,
      body: { password: 'local-admin-placeholder' } });
    const dispatched = await call('/api/agents/dispatch-repair', {
      method: 'POST', token: operator.body.token,
      body: { trigger: 'gate_failure',
        breakClass: 'joining_plumbing_code',
        action: 'fix_joining_plumbing', target: 'proof',
        task: 'Fix the proof fault.',
        reason: 'dispatch proof repair' } });
    assert.equal(dispatched.status, 200);
    assert.equal(dispatched.body.stage, 'dispatched');
    assert.deepEqual(calls, ['agy', 'codex']);
  } finally {
    server.close();
  }
});
