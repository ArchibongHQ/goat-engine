// Durable audit store: file-backed hash chain survives restart, tamper is
// detected, a corrupt file fails closed, concurrent appends keep one chain.
// Default stays in-memory. The Neon seam fails closed until it is wired.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync, appendFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  createMemoryAuditStore, createFileAuditStore, createNeonAuditStore,
  verifyAuditChain, AuditStoreCorruptError,
} from '../audit-store.mjs';
import { createApp } from '../server.mjs';

const tmpFile = () => join(mkdtempSync(join(tmpdir(), 'goat-audit-')), 'audit.jsonl');
const fields = (n) => ({
  at: `2026-12-16T08:00:0${n}.000Z`, actor: 'local-admin', role: 'admin',
  action: 'kill_switch.toggle', target: 'feature:payments',
  reason: `probe ${n}`, detail: { n },
});

test('file audit chain survives restart and continues from the last hash', () => {
  const path = tmpFile();
  const first = createFileAuditStore(path);
  const a = first.append(fields(1));
  const b = first.append(fields(2));
  assert.equal(a.prevHash, 'genesis');
  assert.equal(b.prevHash, a.hash);

  const reopened = createFileAuditStore(path); // process restart
  assert.deepEqual(reopened.entries().map((e) => e.id), [a.id, b.id]);
  assert.equal(reopened.verify().ok, true);
  const c = reopened.append(fields(3));
  assert.equal(c.prevHash, b.hash);
  assert.equal(verifyAuditChain(createFileAuditStore(path).entries()).ok, true);
});

test('tampering with the file is detected and appends then fail closed', () => {
  const path = tmpFile();
  const store = createFileAuditStore(path);
  store.append(fields(1));
  store.append(fields(2));
  const lines = readFileSync(path, 'utf8').trim().split('\n');
  const forged = JSON.parse(lines[0]);
  forged.reason = 'rewritten history';
  writeFileSync(path, [JSON.stringify(forged), lines[1]].join('\n') + '\n');

  assert.equal(store.verify().ok, false, 'verify re-reads disk and sees the forgery');
  assert.throws(() => store.append(fields(3)), AuditStoreCorruptError);
  assert.throws(() => createFileAuditStore(path), AuditStoreCorruptError);
  assert.equal(readFileSync(path, 'utf8').trim().split('\n').length, 2, 'no partial append');
});

test('corrupt file fails closed: garbage, truncated tail, broken link', () => {
  const garbage = tmpFile();
  writeFileSync(garbage, 'not json\n');
  assert.throws(() => createFileAuditStore(garbage), AuditStoreCorruptError);

  const truncated = tmpFile();
  const store = createFileAuditStore(truncated);
  store.append(fields(1));
  appendFileSync(truncated, '{"id":"audit-2","prevHash":"x'); // crash mid-write
  assert.throws(() => createFileAuditStore(truncated), AuditStoreCorruptError);
  assert.throws(() => store.append(fields(2)), AuditStoreCorruptError);

  const unlinked = tmpFile();
  const s2 = createFileAuditStore(unlinked);
  const e1 = s2.append(fields(1));
  const e2 = s2.append(fields(2));
  writeFileSync(unlinked, [JSON.stringify(e2), JSON.stringify(e1)].join('\n') + '\n');
  assert.throws(() => createFileAuditStore(unlinked), AuditStoreCorruptError);
});

test('concurrent appends from two store instances keep one chain', async () => {
  const path = tmpFile();
  const a = createFileAuditStore(path);
  const b = createFileAuditStore(path);
  const jobs = [];
  for (let i = 0; i < 40; i++) {
    const store = i % 2 ? a : b;
    jobs.push(Promise.resolve().then(() => store.append(fields(i % 10))));
  }
  const entries = await Promise.all(jobs);
  assert.equal(new Set(entries.map((e) => e.id)).size, 40, 'ids unique');
  assert.equal(new Set(entries.map((e) => e.prevHash)).size, 40, 'no fork: one child per hash');
  const all = createFileAuditStore(path).entries();
  assert.equal(all.length, 40);
  assert.equal(verifyAuditChain(all).ok, true);
});

test('memory store is the unchanged default shape', () => {
  const store = createMemoryAuditStore();
  assert.equal(store.kind, 'memory');
  const e = store.append(fields(1));
  assert.equal(e.id, 'audit-1');
  assert.equal(e.reference, e.target);
  assert.ok(Object.isFrozen(e));
  assert.equal(store.verify().ok, true);
  assert.equal(createMemoryAuditStore().entries().length, 0, 'memory does not survive');
});

test('Neon seam fails closed, never silently falls back to memory', () => {
  assert.throws(() => createNeonAuditStore(), /query/);
  const neon = createNeonAuditStore({ query: async () => [] });
  assert.equal(neon.kind, 'neon');
  assert.throws(() => neon.append(fields(1)), /not wired/);
  assert.throws(() => neon.entries(), /not wired/);
});

test('admin app with a file store keeps its audit log across restarts', async () => {
  const path = tmpFile();
  const boot = async () => {
    const server = createApp({ auditStore: createFileAuditStore(path), env: { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder', GOAT_CONFIRMATION_KEY: 'test-only-fake-confirmation-key' } });
    await new Promise((r) => server.listen(0, '127.0.0.1', r));
    return { server, base: `http://127.0.0.1:${server.address().port}` };
  };
  const call = async (base, p, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + p, {
      method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const adminToken = async (base) => {
    const login = await call(base, '/api/auth/login', {
      method: 'POST', body: { username: 'admin', password: 'local-admin-placeholder' },
    });
    assert.equal(login.status, 200);
    const step = await call(base, '/api/auth/step-up', {
      method: 'POST', token: login.body.token, body: { password: 'local-admin-placeholder' },
    });
    assert.equal(step.status, 200);
    return login.body.token;
  };

  const one = await boot();
  try {
    const token = await adminToken(one.base);
    // Test-change-reason: Q48 toggle needs an issued confirmation token.
    const issued = await call(one.base, '/api/kill-switches/feature%3Apayments/confirm', {
      method: 'POST', token, body: { engaged: true, reason: 'durable audit probe' },
    });
    const toggle = await call(one.base, '/api/kill-switches/feature%3Apayments', {
      method: 'POST', token, body: { engaged: true, reason: 'durable audit probe', confirmationToken: issued.body.confirmationToken },
    });
    assert.equal(toggle.status, 200, JSON.stringify(toggle.body));
  } finally { one.server.close(); }

  const two = await boot(); // restart on the same file
  try {
    const token = await adminToken(two.base);
    const audit = await call(two.base, '/api/audit', { token });
    assert.equal(audit.status, 200);
    assert.ok(audit.body.entries.some((e) => e.reason === 'durable audit probe'),
      'pre-restart entry still readable');
    assert.equal(audit.body.chain.ok, true);
    const verify = await call(two.base, '/api/audit/verify', { token });
    assert.equal(verify.body.ok, true);
  } finally { two.server.close(); }
});
