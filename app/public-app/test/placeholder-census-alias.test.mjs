// Placeholder census alias shapes: a placeholder success completed
// through a second name for the same object must count the same as
// the flat shape. Before this, a placeholder base aliased and then
// given ok true through the alias escaped every scan, because the
// literal sat under one name and the completing field under another,
// so one alias hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-alias-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('placeholder base completed through an alias counts once', () => {
  const actual = scanOne([
    "const result = { mode: 'local-placeholder', reason: 'not_configured' };",
    'const alias = result;',
    'alias.ok = true;',
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('success base completed through an alias counts once', () => {
  const actual = scanOne([
    'const result = { ok: true };',
    'const alias = result;',
    "alias.mode = 'local-placeholder';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('alias chain and split across both names count once', () => {
  const actual = scanOne([
    'const result = buildResult();',
    'const first = result;',
    'const second = first;',
    'second.ok = true;',
    "result['source'] = 'local_placeholder';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('queued and mock splits through an alias count', () => {
  const actual = scanOne([
    "const queued = { source: 'local_placeholder' };",
    'const queueAlias = queued;',
    'queueAlias.queued = true;',
    "const verify = { mode: 'mock' };",
    'const verifyAlias = verify;',
    "verifyAlias.status = 'success';",
    'export const queue = () => queued;',
    'export const check = () => verify;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('spreading an alias of a remembered base counts once', () => {
  const actual = scanOne([
    "const base = { mode: 'local-placeholder' };",
    'const alias = base;',
    'export const send = () => ({ ...alias, ok: true });',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest alias shapes do not count', () => {
  const actual = scanOne([
    "const refused = { mode: 'local-placeholder' };",
    'const refusedAlias = refused;',
    'refusedAlias.ok = false;',
    "let broken = { mode: 'local-placeholder' };",
    'let brokenAlias = broken;',
    "brokenAlias = { mode: 'live' };",
    'brokenAlias.ok = true;',
    "const unsent = { mode: 'local-placeholder', sent: false };",
    'const unsentAlias = unsent;',
    'unsentAlias.ok = true;',
    '// const proseAlias = refused; proseAlias.ok = true;',
    'export const send = () => refused;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('alias pointed at a different object follows the latest assignment', () => {
  const actual = scanOne([
    "const placeholderBase = { mode: 'local-placeholder' };",
    "const liveBase = { mode: 'live' };",
    'let alias = placeholderBase;',
    'alias = liveBase;',
    'alias.ok = true;',
    'export const send = () => alias;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('mock alias mutation guarded by the local mock opt-in does not count', () => {
  const actual = scanOne([
    "const verify = { mode: 'mock' };",
    'const alias = verify;',
    "if (localMock()) alias.status = 'success';",
    'export const check = () => verify;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('a literal already counting is not counted again through an alias', () => {
  const actual = scanOne([
    'const result = {',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '};',
    'const alias = result;',
    "alias.reason = 'not_configured';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});
