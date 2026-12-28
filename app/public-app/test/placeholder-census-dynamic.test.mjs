// Placeholder census dynamic import shapes: a placeholder success
// split across a dynamic import must count the same as the plain
// shape. Before this, a base object or a completing helper loaded
// with await import or import then was unseen, because the imported
// scan only followed static imports, so loading the placeholder
// half dynamically hid a reintroduced placeholder success.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { scanPlaceholderSuccess } from '../placeholder-census.mjs';

function scanFiles(files) {
  const root = mkdtempSync(join(tmpdir(), 'placeholder-dynamic-'));
  for (const [name, source] of Object.entries(files)) {
    const path = join(root, name);
    mkdirSync(join(path, '..'), { recursive: true });
    writeFileSync(path, source);
  }
  return scanPlaceholderSuccess(root);
}

const BASE = "export const base = { mode: 'local-placeholder' };\n";

test('spreading a destructured dynamic base beside ok true counts once', () => {
  const actual = scanFiles({
    'feature/base.mjs': BASE,
    'feature/send.mjs': [
      "const { base } = await import('./base.mjs');",
      'export const send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('renamed and default dynamic bases count the same way', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      "const base = { source: 'local_placeholder' };",
      'export { base };',
      'export default base;',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "const { base: renamed, default: fallback } = await import('./base');",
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
      "const shapes = await import('./base.mjs');",
      'export const send = () => ({ ...shapes.base, ok: true });',
      "const result = { mode: 'local-placeholder' };",
      'shapes.complete(result);',
      'export const retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('calling a renamed dynamic helper that writes ok true counts once', () => {
  const actual = scanFiles({
    'feature/helper.mjs':
      'export const complete = (result) => { result.ok = true; };\n',
    'feature/send.mjs': [
      "const loading = import('./helper.mjs');",
      'const { complete: finish } = await loading;',
      "const result = { mode: 'local-placeholder' };",
      'finish(result);',
      'export const send = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('deleting sent on a dynamic base counts once', () => {
  const actual = scanFiles({
    'feature/base.mjs':
      "export const base = { ok: true, mode: 'local-placeholder', sent: false };\n",
    'feature/send.mjs': [
      "const shapes = await import('./base.mjs');",
      'const { base } = shapes;',
      'delete base.sent;',
      'export const send = () => base;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('completing inside a then callback counts once each', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      BASE.trim(),
      'export function complete(result) { result.ok = true; }',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "export const send = () => import('./base.mjs')",
      '  .then(({ base }) => ({ ...base, ok: true }));',
      "export const retry = () => import('./base.mjs').then((shapes) => {",
      "  const result = { mode: 'local-placeholder' };",
      '  shapes.complete(result);',
      '  return result;',
      '});',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('a parenthesized awaited member counts spread and helper', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      BASE.trim(),
      'export function complete(result) { result.ok = true; }',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "export const send = async () => ({ ...(await import('./base.mjs')).base, ok: true });",
      "const result = { mode: 'local-placeholder' };",
      "export const retry = async () => (await import('./base.mjs')).complete(result);",
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 2 });
});

test('a dynamic re-export through a middle file counts once', () => {
  const actual = scanFiles({
    'feature/base.mjs': BASE,
    'feature/middle.mjs': [
      "const { base } = await import('./base.mjs');",
      'export { base };',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "import { base } from './middle.mjs';",
      'export const send = () => ({ ...base, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, { 'feature/send.mjs': 1 });
});

test('honest dynamic shapes count nothing', () => {
  const actual = scanFiles({
    'feature/base.mjs': [
      "export const base = { ok: true, mode: 'local-placeholder', sent: false };",
      'export function refuse(result) { result.ok = false; }',
      '',
    ].join('\n'),
    'feature/send.mjs': [
      "const { base, refuse } = await import('./base.mjs');",
      'export const send = () => ({ ...base });',
      "const result = { mode: 'local-placeholder' };",
      'refuse(result);',
      'export const retry = () => result;',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});

test('missing, computed and commented dynamic imports count nothing', () => {
  const actual = scanFiles({
    'feature/base.mjs': BASE,
    'feature/send.mjs': [
      "const { base } = await import('./missing.mjs');",
      "const { other } = await import('some-package');",
      "const path = './base.mjs';",
      'const { base: computed } = await import(path);',
      "// const { hidden } = await import('./base.mjs');",
      'export const send = () => ({ ...base, ...other, ...computed, ok: true });',
      '',
    ].join('\n'),
  });
  assert.deepEqual(actual, {});
});
