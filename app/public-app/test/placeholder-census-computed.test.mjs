// Placeholder census computed shapes: a placeholder success written
// with a computed key must count the same as the plain shape. Before
// this, a placeholder base completed through a joined, template or
// named key escaped every scan, because no scan read the computed
// spelling as the outcome field it names, so one computed key hid a
// reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanOne(source) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-computed-'));
  mkdirSync(join(root, 'feature'), { recursive: true });
  writeFileSync(join(root, 'feature', 'send.mjs'), source);
  return scanPlaceholderSuccess(root);
}

test('placeholder base completed through a joined computed key counts once', () => {
  const actual = scanOne([
    "const result = { mode: 'local-placeholder', reason: 'not_configured' };",
    "result['o' + 'k'] = true;",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('success base completed through a template computed key counts once', () => {
  const actual = scanOne([
    'const result = { ok: true };',
    "result[`mo` + 'de'] = 'local-placeholder';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('named computed key counts in an assignment and a literal', () => {
  const actual = scanOne([
    "const okField = 'ok';",
    "const queued = { source: 'local_placeholder' };",
    "queued['que' + 'ued'] = true;",
    "export const send = () => ({ [okField]: true, mode: 'local-placeholder' });",
    'export const queue = () => queued;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('computed keys in a multiline literal count once', () => {
  const actual = scanOne([
    'export const send = () => ({',
    "  ['o' + 'k']: true,",
    "  [`mode`]: 'local-placeholder',",
    "  reason: 'not_configured',",
    '});',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('computed mock and queued splits count', () => {
  const actual = scanOne([
    "const verify = { mode: 'mock' };",
    "verify['sta' + 'tus'] = 'success';",
    "const queued = { ['source']: 'local_placeholder' };",
    "queued[`queued`] = true;",
    'export const check = () => verify;',
    'export const queue = () => queued;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('honest computed shapes do not count', () => {
  const actual = scanOne([
    "const refused = { mode: 'local-placeholder' };",
    "refused['o' + 'k'] = false;",
    "const unsent = { ['ok']: true, mode: 'local-placeholder', ['sent']: false };",
    "let field = 'ok';",
    "field = 'note';",
    "export const send = () => ({ [field]: true, mode: 'local-placeholder' });",
    "export const other = () => ({ ['note']: true, mode: 'local-placeholder' });",
    "// const prose = { ['ok']: true, mode: 'local-placeholder' };",
    'export const keep = () => refused;',
    'export const keepUnsent = () => unsent;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('mock computed shape guarded by the local mock opt-in does not count', () => {
  const actual = scanOne([
    "export const check = () => (localMock() ? { ['ok']: true, ['mode']: 'mock' } : { ok: false });",
    "const verify = { mode: 'mock' };",
    "if (localMock()) verify['sta' + 'tus'] = 'success';",
    'export const keep = () => verify;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, {});
});

test('a literal already counting is not counted again through a computed key', () => {
  const actual = scanOne([
    'const result = {',
    '  ok: true,',
    "  mode: 'local-placeholder',",
    '};',
    "result['rea' + 'son'] = 'not_configured';",
    'export const send = () => result;',
    '',
  ].join('\n'));
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});
