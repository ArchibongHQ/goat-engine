// Sentry global handler proof (lane 4509): a fatal failure outside
// any request handler must be captured once, redacted by the vendor
// capture path, and then the process must still exit with code 1.
// Nothing is swallowed, and a second fatal event cannot loop or
// spend capture quota.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { installGlobalErrorHandlers } from '../server.mjs';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function rig({ capture, timeoutMs = 1000 } = {}) {
  const signals = new EventEmitter();
  const calls = [];
  const logs = [];
  let exitCode = null;
  const server = {
    draining: false,
    close(cb) { calls.push('close'); cb(); },
    closeIdleConnections() { calls.push('idle'); },
    closeAllConnections() { calls.push('all'); },
  };
  installGlobalErrorHandlers(server, {
    capture,
    timeoutMs,
    signals,
    log: (line) => logs.push(line),
    exit: (code) => { exitCode = code; },
  });
  return { signals, calls, logs, server, exitCode: () => exitCode };
}

test('uncaught exception is captured once, drains, exits 1', async () => {
  const seen = [];
  const r = rig({
    capture: async (error, context) => {
      seen.push({ message: error.message, context });
      return { ok: true, captured: true, eventId: 'abc123' };
    },
  });
  r.signals.emit('uncaughtException', new Error('boom secret-value'), 'uncaughtException');
  await sleep(20);
  assert.equal(seen.length, 1);
  assert.equal(seen[0].message, 'boom secret-value');
  assert.deepEqual(seen[0].context, { route: 'global-handler', kind: 'uncaughtException' });
  assert.equal(r.server.draining, true);
  assert.ok(r.calls.includes('close'), 'listener must close');
  assert.equal(r.exitCode(), 1);
  assert.ok(r.logs.join('\n').includes('uncaughtException'));
  assert.ok(!r.logs.join('\n').includes('secret-value'),
    'log must never carry the error message');
});

test('unhandled rejection with a non-Error reason is wrapped and captured', async () => {
  const seen = [];
  const r = rig({
    capture: async (error, context) => {
      seen.push({ isError: error instanceof Error, message: error.message, context });
      return { ok: true, captured: true };
    },
  });
  r.signals.emit('unhandledRejection', 'plain string failure');
  await sleep(20);
  assert.equal(seen.length, 1);
  assert.equal(seen[0].isError, true);
  assert.equal(seen[0].message, 'plain string failure');
  assert.equal(seen[0].context.kind, 'unhandledRejection');
  assert.equal(r.exitCode(), 1);
});

test('second fatal event exits at once with no second capture', async () => {
  let captures = 0;
  const r = rig({
    capture: () => { captures += 1; return new Promise(() => {}); },
    timeoutMs: 300,
  });
  r.signals.emit('uncaughtException', new Error('first'));
  await sleep(20);
  assert.equal(r.exitCode(), null, 'first event waits for capture or deadline');
  r.signals.emit('unhandledRejection', new Error('second'));
  await sleep(20);
  assert.equal(captures, 1, 'capture once only');
  assert.equal(r.exitCode(), 1);
});

test('capture rejection still exits 1, failure not swallowed', async () => {
  const r = rig({
    capture: async () => { throw new Error('sentry unreachable'); },
  });
  r.signals.emit('uncaughtException', new Error('boom'));
  await sleep(20);
  assert.equal(r.exitCode(), 1);
  assert.ok(r.logs.join('\n').includes('captured=false'));
});

test('capture hang exits 1 by the deadline', async () => {
  const r = rig({
    capture: () => new Promise(() => {}),
    timeoutMs: 60,
  });
  const started = Date.now();
  r.signals.emit('unhandledRejection', new Error('boom'));
  await sleep(200);
  assert.equal(r.exitCode(), 1);
  assert.ok(Date.now() - started < 1000, 'deadline must bound the wait');
});
