// Placeholder census imported shapes: a placeholder success split
// across files must count the same as the plain shape. Before this,
// a base object or a completing helper defined in another file and
// imported was unseen, because every scan read one file at a time,
// so moving the placeholder half across an import hid a
// reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanFiles(files) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-imported-'));
  for (const [name, source] of Object.entries(files)) {
    const path = join(root, name);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, source);
  }
  return scanPlaceholderSuccess(root);
}

const BASE = "export const base = { mode: 'local-placeholder' };\n";

test('spreading an imported placeholder base beside ok true counts once', () => {
  const actual = scanFiles({
    'feature/base.mjs': BASE,
    'feature/send.mjs': [
      "import { base } from './base.mjs';",
      'export const send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('renamed and default imported bases count the same way', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      "const base = { source: 'local_placeholder' };",
      'export { base };',
      'export default base;',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "import fallback, { base as renamed } from './base';",
      'export const send = () => ({ ...renamed, ok: true });',
      'export const retry = () => Object.assign({}, fallback, { queued: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('namespace spread and namespace helper call count once each', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      BASE.trim(),
      'export function complete(result) { result.ok = true; }',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "import * as shapes from './base.mjs';",
      'export const send = () => ({ ...shapes.base, ok: true });',
      "const result = { mode: 'local-placeholder' };",
      'shapes.complete(result);',
      'export const retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('calling an imported helper that writes ok true counts once', () => {
  const actual = scanFiles({
    'feature/helper.mjs':
      'export const complete = (result) => { result.ok = true; };\n',
    'feature/send.mjs': [
      "import { complete } from './helper.mjs';",
      "const result = { mode: 'local-placeholder' };",
      'complete(result);',
      'export const send = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('mutating and deleting on an imported base count once', () => {
  const actual = scanFiles({
    'feature/base.mjs':
      "export const base = { ok: true, mode: 'local-placeholder', sent: false };\n",
    'feature/send.mjs': [
      "import { base } from './base.mjs';",
      'delete base.sent;',
      'export const send = () => base;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('a re-exported base counts through the middle file', () => {
  const actual = scanFiles({
    'feature/base.mjs': BASE,
    'feature/index.mjs': "export { base } from './base.mjs';\n",
    'feature/send.mjs': [
      "import { base } from './index.mjs';",
      'export const send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest imported shapes count nothing', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      "export const base = { ok: true, mode: 'local-placeholder', sent: false };",
      'export function refuse(result) { result.ok = false; }',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "import { base, refuse } from './base.mjs';",
      'export const send = () => ({ ...base });',
      "const result = { mode: 'local-placeholder' };",
      'refuse(result);',
      'export const retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});

test('missing and non-relative imports count nothing and never crash', () => {
  const actual = scanFiles({
    'feature/send.mjs': [
      "import { base } from './missing.mjs';",
      "import { other } from 'some-package';",
      '// import { hidden } from \'./base.mjs\';',
      'export const send = () => ({ ...base, ...other, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});
