// Placeholder census helper shapes: a placeholder success completed
// through a same-file helper call must count the same as the plain
// shape. Before this, a helper writing ok true onto its parameter,
// called on a placeholder base, escaped every scan, because no scan
// read the call as the field assignment it performs, so one helper
// hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-helper-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('placeholder base completed by a helper writing ok true counts once', () => {
  const actual = scanOne([
    'function markOk(target) { target.ok = true; }',
    "const result = { mode: 'local-placeholder', reason: 'not_configured' };",
    'markOk(result);',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('success base completed by an arrow helper writing the mode counts once', () => {
  const actual = scanOne([
    "const markMode = (target) => { target.mode = 'local-placeholder'; };",
    'const result = { ok: true };',
    'markMode(result);',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('helper value passed as an argument counts, honest value does not', () => {
  const actual = scanOne([
    'function setOk(target, value) { target.ok = value; }',
    "const queued = { source: 'local_placeholder' };",
    'setOk(queued, true);',
    "const honest = { mode: 'local-placeholder', reason: 'not_configured' };",
    'setOk(honest, false);',
    'export const send = () => queued;',
    'export const check = () => honest;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('helper writing several fields through an alias counts once', () => {
  const actual = scanOne([
    'function complete(target) {',
    '  target.queued = true;',
    "  target.source = 'local_placeholder';",
    '}',
    'const result = {};',
    'const alias = result;',
    'complete(alias);',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('helper never called, and a call named in a comment, count nothing', () => {
  const actual = scanOne([
    'function markOk(target) { target.ok = true; }',
    "function complete(target) { target.queued = true; target.source = 'local_placeholder'; }",
    "const result = { mode: 'local-placeholder', ok: false, reason: 'not_configured' };",
    '// markOk(result) would complete it, but nothing calls the helper.',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('helper writing sent false stays honest, queued true still counts', () => {
  const actual = scanOne([
    'function markSent(target) { target.ok = true; target.sent = false; }',
    "const honest = { mode: 'local-placeholder' };",
    'markSent(honest);',
    'function markQueued(target) { target.queued = true; target.sent = false; }',
    "const queued = { source: 'local_placeholder' };",
    'markQueued(queued);',
    'export const send = () => honest;',
    'export const queue = () => queued;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('helper call guarded by the local mock opt-in does not count', () => {
  const actual = scanOne([
    "function markMock(target) { target.mode = 'mock'; }",
    "const result = { status: 'success' };",
    'if (localMock()) markMock(result);',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('helper defined after the call still counts for a declaration', () => {
  const actual = scanOne([
    "const result = { mode: 'local-placeholder', reason: 'not_configured' };",
    'markOk(result);',
    'function markOk(target) { target.ok = true; }',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});
