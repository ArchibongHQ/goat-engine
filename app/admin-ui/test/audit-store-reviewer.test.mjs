// Reviewer pass (separate from the implementer tests): cross-process
// concurrency, env wiring, boot refusal on a corrupt log, and mutation
// blocking when the log is tampered with under a running server.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { createFileAuditStore, verifyAuditChain } from '../audit-store.mjs';
import { createApp } from '../server.mjs';

const run = promisify(execFile);
const tmpFile = () => join(mkdtempSync(join(tmpdir(), 'goat-audit-rev-')), 'audit.jsonl');
const PASSWORD = 'local-admin-placeholder';

test('reviewer: four processes appending at once still make one chain', async () => {
  const path = tmpFile();
  createFileAuditStore(path); // create empty log first
  const storeUrl = new URL('../audit-store.mjs', import.meta.url).href;
  const script = `
    import { createFileAuditStore } from ${JSON.stringify(storeUrl)};
    const store = createFileAuditStore(process.argv[1]);
    for (let i = 0; i < 15; i++) {
      store.append({ at: new Date().toISOString(), actor: 'proc-' + process.pid,
        role: 'admin', action: 'probe', target: 'x', reason: 'concurrent', detail: { i } });
    }`;
  await Promise.all(Array.from({ length: 4 }, () =>
    run(process.execPath, ['--input-type=module', '-e', script, path])));
  const entries = createFileAuditStore(path).entries();
  assert.equal(entries.length, 60);
  assert.equal(new Set(entries.map((e) => e.id)).size, 60);
  assert.equal(new Set(entries.map((e) => e.prevHash)).size, 60, 'no fork across processes');
  assert.equal(verifyAuditChain(entries).ok, true);
});

test('reviewer: ADMIN_AUDIT_LOG_PATH wires the file store; corrupt log refuses boot', async () => {
  const path = tmpFile();
  const server = createApp({ env: { ADMIN_AUDIT_LOG_PATH: path, ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_CONFIRMATION_KEY: 'test-only-fake-confirmation-key' } });
  assert.equal(server.auditStore.kind, 'file');
  server.close();
  writeFileSync(path, '{"id":"audit-1","hash":"x","prevHash":"genesis"}\n');
  assert.throws(() => createApp({ env: { ADMIN_AUDIT_LOG_PATH: path, ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_CONFIRMATION_KEY: 'test-only-fake-confirmation-key' } }),
    /audit log corrupt/, 'boot fails closed instead of starting a fresh chain');
});

test('reviewer: tamper under a running server blocks mutations, state unchanged', async () => {
  const path = tmpFile();
  const server = createApp({ auditStore: createFileAuditStore(path), env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_CONFIRMATION_KEY: 'test-only-fake-confirmation-key' } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (p, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + p, {
      method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  try {
    const login = await call('/api/auth/login', {
      method: 'POST', body: { username: 'admin', password: PASSWORD },
    });
    const token = login.body.token;
    await call('/api/auth/step-up', { method: 'POST', token, body: { password: PASSWORD } });
    // Test-change-reason: Q48 toggle needs an issued confirmation token.
    const issued = await call('/api/kill-switches/feature%3Apayments/confirm', {
      method: 'POST', token, body: { engaged: false, reason: 'reviewer probe' },
    });
    const okToggle = await call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token, body: { engaged: false, reason: 'reviewer probe', confirmationToken: issued.body.confirmationToken },
    });
    assert.equal(okToggle.status, 200);

    // Forge history on disk while the server runs.
    const lines = readFileSync(path, 'utf8').trim().split('\n');
    const forged = JSON.parse(lines[lines.length - 1]);
    forged.reason = 'never happened';
    lines[lines.length - 1] = JSON.stringify(forged);
    writeFileSync(path, lines.join('\n') + '\n');

    const verify = await call('/api/audit/verify', { token });
    assert.equal(verify.status, 503);
    assert.equal(verify.body.ok, false);

    const blocked = await call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token, body: { engaged: true, reason: 'should not run' },
    });
    assert.equal(blocked.status, 503);
    assert.equal(blocked.body.error, 'audit_store_corrupt');
    const switches = await call('/api/kill-switches', { token });
    assert.equal(switches.body.switches.find((x) => x.name === 'feature:payments').engaged, false,
      'blocked mutation did not change state');
  } finally { server.close(); }
});

test('reviewer: mobile layout cannot be pushed wide by tables', async () => {
  const { readFileSync } = await import('node:fs');
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.ok(html.includes('main > * { min-width:0; }'),
    'grid items may shrink below table min-content at 390px');
  assert.ok(html.includes('.tablewrap { max-width:100%; }'));
});
