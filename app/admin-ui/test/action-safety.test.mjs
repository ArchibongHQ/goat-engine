// Admin action safety: proves the inline admin UI from index.html against
// a real createApp server. No browser is needed: the single inline script
// runs in node:vm with a small fake DOM, and fetch is wrapped to count
// posts and hold a request in flight for the double-click test.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import vm from 'node:vm';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const HTML = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const SCRIPT_MATCH = HTML.match(/<script>([\s\S]*?)<\/script>/);
assert.ok(SCRIPT_MATCH, 'index.html carries one inline script');
const SCRIPT = SCRIPT_MATCH[1];
const realFetch = globalThis.fetch;

function decodeText(html) {
  return String(html).replace(/<[^>]*>/g, '').replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").trim();
}

function makeButton(attrText, inner) {
  const btn = {
    _attrs: {}, _className: '', textContent: decodeText(inner), disabled: false,
    dataset: {},
  };
  const attrRe = /([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*"([^"]*)")?/g;
  let m;
  while ((m = attrRe.exec(attrText))) {
    btn._attrs[m[1]] = m[2] ?? '';
    if (m[1] === 'class') btn._className = m[2] ?? '';
    if (m[1] === 'disabled') btn.disabled = true;
    if (m[1].startsWith('data-')) {
      const key = m[1].slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      btn.dataset[key] = m[2] ?? '';
    }
  }
  btn.classList = {
    contains: (c) => btn._className.split(/\s+/).includes(c),
    add: (c) => { if (!btn.classList.contains(c)) btn._className = (btn._className + ' ' + c).trim(); },
    remove: (c) => { btn._className = btn._className.split(/\s+/).filter((x) => x !== c).join(' '); },
    toggle: (c, force) => { const on = force === undefined ? !btn.classList.contains(c) : Boolean(force); if (on) btn.classList.add(c); else btn.classList.remove(c); },
  };
  btn.setAttribute = (name, value) => { btn._attrs[name] = String(value); };
  btn.getAttribute = (name) => btn._attrs[name] ?? null;
  btn.addEventListener = () => {};
  btn.closest = (sel) => (sel === 'button' ? btn : null);
  return btn;
}

async function startWorld(seed = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-action-safety-'));
  const stateDir = join(dir, 'state');
  const runsDir = join(dir, 'runs');
  mkdirSync(stateDir);
  mkdirSync(runsDir);
  const server = createApp({
    seed,
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_ADMIN_STATE_DIR: stateDir,
      GOAT_DAILY_RUNS_DIR: runsDir,
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await realFetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = await call('/api/auth/login', { method: 'POST', body: { username: 'owner', password: PASSWORD } });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const token = login.body.token;
  const audit = async (action, reference) => {
    const query = new URLSearchParams();
    if (action) query.set('action', action);
    if (reference) query.set('reference', reference);
    const res = await call('/api/audit?' + query.toString(), { token });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    return res.body.entries;
  };
  return {
    base, token, call, audit,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

function makeUi(world, { postDelayMs = 0, failPosts = false } = {}) {
  const listeners = {};
  const posts = [];
  const fetches = [];
  const elements = new Map();
  const reasonEl = { value: '', focus() {} };
  const msgEl = { textContent: '' };
  let inFlight = 0;

  const ui = {
    confirmResult: false,
    confirmCalls: [],
    posts,
    fetches,
    reasonEl,
    msgEl,
  };

  const screenEl = (id) => {
    const key = 'screen-' + id;
    if (!elements.has(key)) {
      const cls = new Set();
      elements.set(key, {
        id: key,
        innerHTML: '',
        textContent: '',
        classList: {
          add: (c) => cls.add(c),
          remove: (c) => cls.delete(c),
          contains: (c) => cls.has(c),
          toggle: (c, force) => {
            const on = force === undefined ? !cls.has(c) : Boolean(force);
            if (on) cls.add(c); else cls.delete(c);
          },
        },
        querySelectorAll: () => [],
        querySelector: () => null,
        setAttribute: () => {},
      });
    }
    return elements.get(key);
  };

  const genericStub = (key) => {
    if (!elements.has(key)) {
      const cls = new Set();
      elements.set(key, {
        innerHTML: '', textContent: '', value: '',
        classList: {
          add: (c) => cls.add(c), remove: (c) => cls.delete(c),
          contains: (c) => cls.has(c),
          toggle: (c, force) => { const on = force === undefined ? !cls.has(c) : Boolean(force); if (on) cls.add(c); else cls.delete(c); },
        },
        addEventListener: () => {}, setAttribute: () => {}, focus() {},
        querySelectorAll: () => [],
      });
    }
    return elements.get(key);
  };

  const document = {
    body: genericStub('body'),
    addEventListener: (type, fn) => { (listeners[type] ||= []).push(fn); },
    querySelector: (sel) => {
      if (sel === '#reason') return reasonEl;
      if (sel === '#msg') return msgEl;
      if (sel === 'section.screen.active') return null;
      if (sel.startsWith('#screen-')) return screenEl(sel.slice(8));
      return genericStub(sel);
    },
    querySelectorAll: () => [],
  };

  const window = {
    confirm: (message) => {
      ui.confirmCalls.push(String(message));
      return ui.confirmResult;
    },
  };

  const wrappedFetch = async (path, init = {}) => {
    const method = (init.method || 'GET').toUpperCase();
    const record = {
      path: String(path), method,
      body: init.body ? JSON.parse(init.body) : undefined,
    };
    fetches.push(record);
    if (method === 'POST') posts.push(record);
    inFlight++;
    try {
      if (method === 'POST' && failPosts) throw new Error('forced post failure');
      if (method === 'POST' && postDelayMs > 0) {
        await new Promise((resolve) => setTimeout(resolve, postDelayMs));
      }
      const url = record.path.startsWith('http') ? record.path : world.base + record.path;
      return await realFetch(url, init);
    } finally {
      inFlight--;
    }
  };

  const ctx = vm.createContext({
    document, window, fetch: wrappedFetch,
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    CSS: { escape: (value) => String(value) },
    location: { reload() {} },
    setInterval, clearInterval, setTimeout, clearTimeout, console, TextDecoder,
  });
  vm.runInContext(SCRIPT, ctx, { filename: 'admin-ui-inline.js' });
  vm.runInContext(
    'token = ' + JSON.stringify(world.token) + '; account = { id: "owner", role: "owner" };',
    ctx,
  );

  ui.ctx = ctx;
  ui.setReason = (text) => { reasonEl.value = text; };

  ui.waitIdle = async () => {
    for (let i = 0; i < 300; i++) {
      await new Promise((resolve) => setTimeout(resolve, 5));
      if (inFlight === 0) {
        await new Promise((resolve) => setTimeout(resolve, 5));
        if (inFlight === 0) return;
      }
    }
    throw new Error('UI did not settle');
  };

  ui.loadScreen = async (id) => {
    await vm.runInContext('loadScreen(' + JSON.stringify(id) + ')', ctx);
    await ui.waitIdle();
  };

  ui.buttons = (id) => {
    const html = screenEl(id).innerHTML;
    const buttons = [];
    const re = /<button([^>]*)>([\s\S]*?)<\/button>/g;
    let m;
    while ((m = re.exec(html))) buttons.push(makeButton(m[1], m[2]));
    return buttons;
  };

  ui.findButton = (id, match) => {
    const found = ui.buttons(id).find(match);
    assert.ok(found, 'expected button not rendered on screen ' + id);
    return found;
  };

  ui.click = (btn) => {
    for (const fn of (listeners.click || [])) fn({ target: btn });
  };

  return ui;
}

test('cancel on the confirm step leaves state unchanged and sends no post', async () => {
  const world = await startWorld();
  try {
    const ui = makeUi(world);
    ui.setReason('rehearsal');
    ui.confirmResult = false;
    await ui.loadScreen('kill');
    const before = await world.audit('kill_switch.toggle', 'bundle:publish');
    const button = ui.findButton('kill', (b) => b.dataset.kill === 'bundle:publish');
    assert.equal(button.dataset.engaged, 'true');
    assert.equal(button.classList.contains('danger'), true);
    ui.click(button);
    await ui.waitIdle();

    assert.equal(ui.confirmCalls.length, 1, 'danger button must ask for confirmation');
    assert.match(ui.confirmCalls[0], /bundle:publish/, 'confirm step names the target');
    assert.equal(ui.posts.length, 0, 'cancel sends no post');
    const switches = await world.call('/api/kill-switches', { token: world.token });
    const current = switches.body.switches.find((s) => s.name === 'bundle:publish');
    assert.equal(current.engaged, false, 'switch state is unchanged');
    const after = await world.audit('kill_switch.toggle', 'bundle:publish');
    assert.equal(after.length, before.length, 'cancel writes no audit row');
  } finally {
    await world.close();
  }
});

test('confirm sends exactly one post and writes exactly one audit row', async () => {
  const world = await startWorld({
    payments: [{ id: 'p_paid', userId: 'u_alpha', amount: 500, status: 'paid', reconciled: true }],
  });
  try {
    const ui = makeUi(world);
    ui.setReason('credit rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('payments');
    const before = await world.audit('payment.credit_recorded', 'p_paid');
    const button = ui.findButton('payments', (b) => b.dataset.payRefund === 'p_paid');
    assert.equal(button.classList.contains('danger'), true);
    ui.click(button);
    await ui.waitIdle();

    assert.equal(ui.confirmCalls.length, 1);
    assert.match(ui.confirmCalls[0], /p_paid/, 'confirm step names the target payment');
    assert.equal(ui.posts.length, 1, 'confirm sends exactly one post');
    assert.equal(ui.posts[0].path, '/api/payments/p_paid/refund');
    const after = await world.audit('payment.credit_recorded', 'p_paid');
    assert.equal(after.length, before.length + 1, 'exactly one audit row is written');
    const payments = await world.call('/api/payments', { token: world.token });
    assert.equal(payments.body.payments.find((p) => p.id === 'p_paid').status, 'credit_recorded_local');
  } finally {
    await world.close();
  }
});

test('double click sends exactly one post while the request is in flight', async () => {
  const world = await startWorld();
  try {
    const ui = makeUi(world, { postDelayMs: 60 });
    ui.setReason('rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('kill');
    const before = await world.audit('kill_switch.toggle', 'provider:gemini');
    const button = ui.findButton('kill', (b) => b.dataset.kill === 'provider:gemini');
    ui.click(button);
    ui.click(button);
    await ui.waitIdle();

    assert.equal(ui.posts.length, 1, 'double click sends exactly one post');
    assert.equal(ui.posts[0].path, '/api/kill-switches/provider%3Agemini');
    const after = await world.audit('kill_switch.toggle', 'provider:gemini');
    assert.equal(after.length, before.length + 1, 'double click writes one audit row');
    const switches = await world.call('/api/kill-switches', { token: world.token });
    assert.equal(switches.body.switches.find((s) => s.name === 'provider:gemini').engaged, false);
  } finally {
    await world.close();
  }
});

test('suspend then restore on one user row both work from the screen', async () => {
  const world = await startWorld({
    users: [{ id: 'u_alpha', tier: 'jjc', status: 'active' }],
  });
  try {
    const ui = makeUi(world);
    ui.setReason('rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('users');

    const suspendBtn = ui.findButton('users', (b) => b.dataset.userSuspend === 'u_alpha');
    assert.equal(suspendBtn.textContent, 'Suspend');
    ui.click(suspendBtn);
    await ui.waitIdle();

    assert.equal(ui.posts.length, 1);
    assert.equal(ui.posts[0].path, '/api/users/u_alpha/suspend');
    assert.equal(ui.posts[0].body.suspended, true);
    let users = await world.call('/api/users', { token: world.token });
    assert.equal(users.body.users.find((u) => u.id === 'u_alpha').status, 'suspended');

    const restoreBtn = ui.findButton('users', (b) => b.dataset.userSuspend === 'u_alpha');
    assert.equal(restoreBtn.textContent, 'Restore access');
    ui.click(restoreBtn);
    await ui.waitIdle();

    assert.equal(ui.posts.length, 2);
    assert.equal(ui.posts[1].path, '/api/users/u_alpha/suspend');
    assert.equal(ui.posts[1].body.suspended, false);
    users = await world.call('/api/users', { token: world.token });
    assert.equal(users.body.users.find((u) => u.id === 'u_alpha').status, 'active');

    const audits = await world.audit('user.suspend_toggle', 'u_alpha');
    assert.equal(audits.length, 2, 'suspend and restore each audit once');
  } finally {
    await world.close();
  }
});

test('every settled payment status shows Record credit and successful records the credit', async () => {
  const world = await startWorld({
    payments: [
      { id: 'p_paid', userId: 'u_alpha', amount: 500, status: 'paid', reconciled: true },
      { id: 'p_success', userId: 'u_alpha', amount: 600, status: 'success', reconciled: true },
      { id: 'p_successful', userId: 'u_alpha', amount: 700, status: 'successful', reconciled: true },
      { id: 'p_pending', userId: 'u_alpha', amount: 800, status: 'pending', reconciled: true },
    ],
  });
  try {
    const ui = makeUi(world);
    ui.setReason('credit rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('payments');

    const creditIds = ui.buttons('payments')
      .filter((b) => b.dataset.payRefund)
      .map((b) => b.dataset.payRefund)
      .sort();
    assert.deepEqual(creditIds, ['p_paid', 'p_success', 'p_successful']);

    const before = await world.audit('payment.credit_recorded', 'p_successful');
    const button = ui.findButton('payments', (b) => b.dataset.payRefund === 'p_successful');
    assert.equal(button.textContent, 'Record credit');
    ui.click(button);
    await ui.waitIdle();

    assert.equal(ui.posts.length, 1);
    assert.equal(ui.posts[0].path, '/api/payments/p_successful/refund');
    const after = await world.audit('payment.credit_recorded', 'p_successful');
    assert.equal(after.length, before.length + 1);
    const payments = await world.call('/api/payments', { token: world.token });
    const credited = payments.body.payments.find((p) => p.id === 'p_successful');
    assert.equal(credited.status, 'credit_recorded_local');
  } finally {
    await world.close();
  }
});

test('kill switch Release asks first: cancel sends no post, confirm sends one', async () => {
  const world = await startWorld();
  try {
    const ui = makeUi(world);
    ui.setReason('rehearsal');
    await ui.loadScreen('kill');
    const before = await world.audit('kill_switch.toggle', 'provider:gemini');
    const button = ui.findButton('kill', (b) => b.dataset.kill === 'provider:gemini');
    assert.equal(button.dataset.engaged, 'false', 'switch starts engaged, button releases it');
    assert.equal(button.classList.contains('danger'), false, 'Release carries no danger class');
    assert.match(button.dataset.confirm, /Release kill switch provider:gemini/);

    ui.confirmResult = false;
    ui.click(button);
    await ui.waitIdle();
    assert.equal(ui.confirmCalls.length, 1, 'Release must ask for confirmation');
    assert.match(ui.confirmCalls[0], /provider:gemini/, 'confirm step names the target');
    assert.equal(ui.posts.length, 0, 'cancel on Release sends no post');
    let switches = await world.call('/api/kill-switches', { token: world.token });
    assert.equal(switches.body.switches.find((s) => s.name === 'provider:gemini').engaged, true,
      'cancel leaves the switch engaged');
    let after = await world.audit('kill_switch.toggle', 'provider:gemini');
    assert.equal(after.length, before.length, 'cancel writes no audit row');

    ui.confirmResult = true;
    ui.click(button);
    await ui.waitIdle();
    assert.equal(ui.confirmCalls.length, 2, 'confirm path asks once more');
    assert.equal(ui.posts.length, 1, 'confirm on Release sends exactly one post');
    after = await world.audit('kill_switch.toggle', 'provider:gemini');
    assert.equal(after.length, before.length + 1, 'confirm writes exactly one audit row');
    switches = await world.call('/api/kill-switches', { token: world.token });
    assert.equal(switches.body.switches.find((s) => s.name === 'provider:gemini').engaged, false);
    assert.equal(button.disabled, false, 'button re-enables after the post settles');
    assert.equal(button.getAttribute('aria-busy'), 'false');
  } finally {
    await world.close();
  }
});

test('regression gate post carries the same in-flight lock as act', async () => {
  const world = await startWorld();
  try {
    const ui = makeUi(world, { postDelayMs: 60 });
    ui.setReason('rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('evaluations');
    const button = ui.findButton('evaluations', (b) => b.dataset.evalGate);
    ui.click(button);
    assert.equal(button.disabled, true, 'gate button disables while in flight');
    assert.equal(button.getAttribute('aria-busy'), 'true', 'gate button is aria-busy while in flight');
    ui.click(button);
    await ui.waitIdle();
    assert.equal(ui.posts.length, 1, 'double click on the gate sends exactly one post');
    assert.equal(ui.posts[0].path, '/api/evaluations/regression-gate');
    assert.equal(button.disabled, false, 'gate button re-enables after success');
    assert.equal(button.getAttribute('aria-busy'), 'false');
  } finally {
    await world.close();
  }
});

test('action lock re-enables with aria-busy cleared after a failed post', async () => {
  const world = await startWorld();
  try {
    const ui = makeUi(world, { failPosts: true });
    ui.setReason('rehearsal');
    ui.confirmResult = true;
    await ui.loadScreen('evaluations');
    const gate = ui.findButton('evaluations', (b) => b.dataset.evalGate);
    ui.click(gate);
    await ui.waitIdle();
    assert.equal(gate.disabled, false, 'gate button re-enables after failure');
    assert.equal(gate.getAttribute('aria-busy'), 'false');

    await ui.loadScreen('kill');
    const release = ui.findButton('kill', (b) => b.dataset.kill === 'provider:gemini');
    ui.click(release);
    await ui.waitIdle();
    assert.equal(release.disabled, false, 'act button re-enables after failure');
    assert.equal(release.getAttribute('aria-busy'), 'false');
  } finally {
    await world.close();
  }
});
