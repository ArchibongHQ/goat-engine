// Placeholder census mutation shapes: a placeholder success built by
// assigning fields after the object exists must count the same as the
// flat shape. Before this, a base holding the placeholder mode with
// ok true assigned afterwards escaped every scan, because neither
// half alone held the whole shape, so mutation alone hid a
// reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-mutation-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('placeholder base completed by ok assignment counts once', () => {
  const actual = scanOne([
    "const result = { mode: 'local-placeholder', reason: 'not_configured' };",
    'result.ok = true;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('success base completed by placeholder assignment counts once', () => {
  const actual = scanOne([
    'const result = { ok: true };',
    "result.mode = 'local-placeholder';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('shape built by mutation alone counts, bracket form included', () => {
  const actual = scanOne([
    'const result = buildResult();',
    'result.ok = true;',
    "result['source'] = 'local_placeholder';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('queued and mock splits built by mutation count', () => {
  const actual = scanOne([
    "const queued = { source: 'local_placeholder' };",
    'queued.queued = true;',
    "const verify = { mode: 'mock' };",
    "verify.status = 'success';",
    'export const queue = () => queued;',
    'export const check = () => verify;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('placeholder reassign completed by mutation counts', () => {
  const actual = scanOne([
    "let result = { mode: 'real', ok: false };",
    "result = { mode: 'local-placeholder' };",
    'result.ok = true;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest mutation shapes do not count', () => {
  const actual = scanOne([
    "const refused = { mode: 'local-placeholder' };",
    'refused.ok = false;',
    "const overwritten = { mode: 'local-placeholder' };",
    "overwritten.mode = 'live';",
    'overwritten.ok = true;',
    "const unsent = { mode: 'local-placeholder', sent: false };",
    'unsent.ok = true;',
    "let reassigned = { mode: 'local-placeholder' };",
    "reassigned = { mode: 'live' };",
    'reassigned.ok = true;',
    '// commented.ok = true; beside mode local-placeholder in prose',
    'export const send = () => refused;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('mock mutation guarded by the local mock opt-in does not count', () => {
  const actual = scanOne([
    "const verify = { mode: 'mock' };",
    "if (localMock()) verify.status = 'success';",
    'export const check = () => verify;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('a literal already counting is not counted again by mutation', () => {
  const actual = scanOne([
    'const result = {',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '};',
    "result.reason = 'not_configured';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});
